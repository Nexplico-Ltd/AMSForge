# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Build source-mapped project IR without ambiguous source-span lookups."""
from dataclasses import replace
import math
from amsforge.bridges.model import BridgeConfiguration
from amsforge.elaboration import ElaboratedDesign
from amsforge.frontend.analyzer import _analyze_expression, _classify_expression, _collect_symbols
from amsforge.frontend.semantic import Domain, ValueType
from amsforge.frontend.syntax import (
    ProcessKind, SyntaxAssignment, SyntaxContribution, SyntaxDelay, SyntaxIf,
    SyntaxCase, SyntaxReference, AssignmentKind, SyntaxCall, SyntaxBinary, SyntaxUnary, SyntaxLiteral, SyntaxConstruct,
)
from amsforge.ir.build import _Ids, _expression, _fail, IRBuildError
from amsforge.ir.extended import IROrigin, IRComputedDelay, IRDelayedUpdate
from amsforge.ir.model import (
    IRAnalogAssignment, IRBlockingAssignment, IRContribution, IRDeclaration, IRDelay, IREventCase,
    IREventCaseItem, IREventIf, IREventProcess, IREventTrigger, IRIf, IRModule,
    IRNonblockingAssignment, IRProcess, IRExpr,
)
from amsforge.ir.validate import validate_ir, IRValidationError


def build_project_ir(design: ElaboratedDesign, config: BridgeConfiguration | None = None, *, _analysis_only=False) -> IRModule:
    if design.diagnostics:
        raise IRBuildError(design.diagnostics[0])
    if design.module is None:
        raise ValueError('elaborated design requires a module or diagnostics')
    module=design.module
    scope,found=_collect_symbols(module)
    if found:
        raise IRBuildError(found[0])
    symbols={s.name:s for s in scope.symbols}
    ids=_Ids()
    origin_map={id(o.node):o.origin_id for o in design.node_origins}

    def origin(node,fallback=None):
        result=origin_map.get(id(node),fallback)
        if result is None:
            _fail('missing elaboration origin',node.span,'origin')
        return result

    def attach(value,oid):
        return replace(value,origin_id=oid,operands=tuple(attach(v,oid) for v in value.operands))

    def expression(node,domain,oid):
        if isinstance(node,SyntaxCall) and node.function=='idtmod':
            if domain is not Domain.ANALOG or len(node.arguments)!=3 or any(
                    isinstance(child,SyntaxCall) and child.function=='idtmod'
                    for child in (node.arguments[0],)):
                _fail('unsupported idtmod form',node.span,'idtmod')
            frequency=expression(node.arguments[0],domain,oid)
            constants=[]
            for argument in node.arguments[1:]:
                if not isinstance(argument,SyntaxLiteral) or type(argument.value) not in (int,float):
                    _fail('idtmod initial phase and modulus must be constant literals',node.span,'idtmod')
                constants.append(expression(argument,domain,oid))
            if (frequency.value_type not in (ValueType.INTEGER,ValueType.REAL)
                    or not all(math.isfinite(float(x.literal_value)) for x in constants)
                    or constants[1].literal_value<=0):
                _fail('invalid idtmod frequency, initial phase, or modulus',node.span,'idtmod')
            return IRExpr(ids.take('e'),'idtmod',ValueType.REAL,node.span,
                          (frequency,*constants),origin_id=origin(node,oid))
        if isinstance(node,SyntaxCall) and node.function=='$ceil' and domain is Domain.EVENT:
            if len(node.arguments)!=1:
                _fail('$ceil requires exactly one numeric operand',node.span,'ceil')
            operand=expression(node.arguments[0],domain,oid)
            return IRExpr(ids.take('e'),'ceil',ValueType.INTEGER,node.span,(operand,),origin_id=origin(node,oid))
        if isinstance(node,SyntaxBinary) and domain is Domain.EVENT:
            left,right=(expression(v,domain,oid) for v in (node.left,node.right))
            if node.operator not in {'+','-','*','/','==','!=','<','<=','>','>=','&&','||','&','|','^','<<','>>'}:
                _fail('unsupported project event operator',node.span,'expression')
            if node.operator in {'&','|','^','<<','>>'} and any(v.value_type is not ValueType.INTEGER for v in (left,right)):
                _fail('bitwise operands must be integers',node.span,'expression')
            numeric={ValueType.INTEGER,ValueType.REAL}
            result=(ValueType.BOOLEAN if node.operator in {'==','!=','<','<=','>','>=','&&','||'} else ValueType.REAL if ValueType.REAL in (left.value_type,right.value_type) else ValueType.INTEGER)
            allowed=numeric|({ValueType.BOOLEAN} if node.operator in {'&&','||'} else set())
            if any(v.value_type not in allowed for v in (left,right)):
                _fail('event binary expression requires numeric operands',node.span,'expression')
            return IRExpr(ids.take('e'),'binary',result,node.span,(left,right),operator=node.operator,origin_id=origin(node,oid))
        diagnostics=[]
        semantic=_analyze_expression(node,scope,diagnostics)
        semantic=_classify_expression(semantic,domain,diagnostics)
        if diagnostics:
            raise IRBuildError(diagnostics[0])
        return attach(_expression(semantic,ids),origin(node,oid))

    def statements(items,domain,oid):
        result=[]
        for item in items:
            oid_item=origin(item,oid)
            if isinstance(item,SyntaxContribution) and domain is Domain.ANALOG:
                result.append(IRContribution(ids.take('s'),expression(item.target,domain,oid_item),
                              expression(item.value,domain,oid_item),item.span,oid_item))
            elif isinstance(item,SyntaxIf):
                cls=IRIf if domain is Domain.ANALOG else IREventIf
                result.append(cls(ids.take('s'),expression(item.condition,domain,oid_item),
                    statements(item.then_statements,domain,oid_item),statements(item.else_statements,domain,oid_item),item.span,oid_item))
            elif isinstance(item,SyntaxAssignment) and domain is Domain.ANALOG:
                if item.indices or item.delay is not None or item.kind is not AssignmentKind.BLOCKING:
                    _fail('unsupported analog assignment',item.span,'assignment')
                target=expression(item.target,domain,oid_item)
                value=expression(item.value,domain,oid_item)
                if target.kind!='reference' or symbols[target.symbol].value_type is not ValueType.REAL:
                    _fail('analog assignment requires a real local target',item.span,'assignment')
                result.append(IRAnalogAssignment(ids.take('s'),target,value,item.span,oid_item))
            elif isinstance(item,SyntaxDelay) and domain is Domain.EVENT:
                if item.literal_ticks is None:
                    result.append(IRComputedDelay(ids.take('s'),expression(item.duration,domain,oid_item),item.control_span,oid_item))
                else:
                    result.append(IRDelay(ids.take('s'),item.literal_ticks,item.control_span,oid_item))
                result.extend(statements(item.statements,domain,oid_item))
            elif isinstance(item,SyntaxAssignment) and domain is Domain.EVENT:
                if item.indices:
                    _fail('indexed assignments are unsupported',item.span,'assignment')
                if item.delay is not None:
                    if item.kind is not AssignmentKind.NONBLOCKING:
                        _fail('captured delays require nonblocking assignment',item.span,'assignment')
                    result.append(IRDelayedUpdate(ids.take('s'),expression(item.target,domain,oid_item),
                                  expression(item.value,domain,oid_item),expression(item.delay,domain,oid_item),item.span,oid_item))
                    continue
                cls=IRNonblockingAssignment if item.kind is AssignmentKind.NONBLOCKING else IRBlockingAssignment
                result.append(cls(ids.take('s'),expression(item.target,domain,oid_item),
                                  expression(item.value,domain,oid_item),item.span,oid_item))
            elif isinstance(item,SyntaxCase) and domain is Domain.EVENT:
                case_items=[]
                for arm in item.items:
                    arm_origin=origin(arm,oid_item)
                    case_items.append(IREventCaseItem(ids.take('s'),None if arm.labels is None else tuple(expression(v,domain,arm_origin) for v in arm.labels),statements(arm.statements,domain,arm_origin),arm.span,arm_origin))
                result.append(IREventCase(ids.take('s'),expression(item.expression,domain,oid_item),tuple(case_items),item.span,oid_item))
            else:
                _fail('unsupported project statement',item.span,'statement')
        return tuple(result)

    declarations=[]
    for declaration in module.declarations:
        for d in declaration.declarators:
            symbol=symbols[d.name]
            oid=origin(d,origin(declaration))
            initializer=expression(d.initializer,Domain.NONE,oid) if d.initializer is not None else None
            declarations.append(IRDeclaration(ids.take('d'),d.name,symbol.kind,symbol.value_type,
                                symbol.domain,d.span,initializer,symbol.port_direction,oid))
    from amsforge.frontend.cross_check import classify_cross_statement, check_cross_form
    from amsforge.ir.cross import IRCrossEvent, IRCrossState
    from amsforge.ir.extended_validate import walk_nodes
    from amsforge.runtime.event_values import initialize_state, evaluate_expression, convert_for_target
    constants_module=IRModule("1.11",module.name,(),tuple(declarations),(),module.span)
    constant_values=initialize_state(constants_module)
    declaration_map={d.name:d for d in declarations}
    cross_events,cross_states=[],[]
    analog,event=[],[]
    for process in module.processes:
        oid=origin(process)
        domain=Domain.ANALOG if process.kind is ProcessKind.ANALOG else Domain.EVENT
        source_items=[]
        for item in process.statements:
            if domain is Domain.ANALOG and classify_cross_statement(item):
                call=check_cross_form(item)
                monitored, direction_syntax=call.arguments
                threshold_ir=expression(monitored.right,Domain.EVENT,oid)
                direction_ir=expression(direction_syntax,Domain.EVENT,oid)
                for value in (threshold_ir,direction_ir):
                    if any(n.kind=="reference" and declaration_map[n.symbol].kind!="parameter" for n in walk_nodes(value)):
                        _fail("cross arguments must be immutable constants",value.span,"cross")
                threshold_value=evaluate_expression(threshold_ir,constant_values,declaration_map,extended=True)
                direction_value=evaluate_expression(direction_ir,constant_values,declaration_map,extended=True)
                if direction_ir.value_type is not ValueType.INTEGER or type(direction_value) is not int or direction_value not in (-1,0,1):
                    _fail("cross direction must be constant integer -1, 0 or +1",direction_ir.span,"cross")
                node=expression(monitored.left.arguments[0],Domain.ANALOG,oid)
                threshold=IRExpr(ids.take("e"),"literal",threshold_ir.value_type,threshold_ir.span,literal_value=threshold_value,origin_id=threshold_ir.origin_id)
                cross_oid=origin(call,oid)
                body=statements(item.statements,Domain.EVENT,origin(item,oid))
                p=IREventProcess(ids.take("p"),"cross",body,item.span,origin_id=origin(item,oid))
                event.append(p)
                cross_events.append(IRCrossEvent(ids.take("c"),node,threshold,direction_value,p.id,call.span,cross_oid,tuple(".".join((*a.instance_path,a.original_symbol)) for a in design.aliases if a.symbol==node.symbol)))
                owned={}
                for n in walk_nodes(body):
                    if isinstance(n,IRBlockingAssignment): owned.setdefault(n.target.symbol,n.span)
                for name,span in owned.items():
                    d=declaration_map[name]
                    initial=constant_values[name] if d.initializer is not None else (0 if d.value_type is ValueType.INTEGER else 0.0)
                    cross_states.append(IRCrossState(name,p.id,initial,span,p.origin_id))
            else:
                source_items.append(item)
        body=statements(tuple(source_items),domain,oid)
        if domain is Domain.ANALOG:
            if body: analog.append(IRProcess(ids.take('p'),body,process.span,oid))
        else:
            triggers=[]
            for term in process.sensitivity:
                if not isinstance(term.expression,SyntaxReference) or term.edge not in (None,'posedge','negedge'):
                    _fail('unsupported project trigger',term.span,'trigger')
                triggers.append(IREventTrigger(term.edge or "change",term.expression.name,term.span))
            event.append(IREventProcess(ids.take('p'),process.kind.value,body,process.span,None,oid,tuple(triggers)))
    bridges=()
    if config is not None:
        if config.module != module.name:
            _fail('bridge configuration module does not match project top',module.span,'bridge')
        aliases={'.'.join((*a.instance_path,a.original_symbol)):a.symbol for a in design.aliases}
        aliases.update({a.original_symbol:a.symbol for a in design.aliases if a.instance_path==(module.name,)})
        resolved=[]
        for b in config.bridges:
            if b.symbol not in aliases:
                _fail(f'unknown project bridge symbol {b.symbol}',module.span,'bridge')
            resolved.append(replace(b,symbol=aliases[b.symbol]))
        bridges=tuple(resolved)
    # Keep SourceSpan objects rather than recursively turning them into dictionaries.
    origins=tuple(IROrigin(o.id,o.instance_path,o.module_name,o.original_symbol,o.declaration_span,o.override_span) for o in design.origins)
    from amsforge.ir.extended_validate import walk_nodes
    version='1.11' if any(isinstance(s,IRAnalogAssignment) or isinstance(s,IRExpr) and s.kind=='idtmod'
                           for s in walk_nodes(tuple(analog))) else '1.10'
    writes={}
    for p in event:
        for n in walk_nodes(p.statements):
            if isinstance(n,(IRBlockingAssignment,IRNonblockingAssignment)):
                writes.setdefault(n.target.symbol,set()).add(p.id)
    if any(len(v)>1 for v in writes.values()) or any(
            isinstance(n,IRExpr) and n.operator in {'&','|','^','<<','>>'} for n in walk_nodes(tuple(event))):
        version='1.11'
    if cross_events:
        version="1.12"
        aliases={".".join((*a.instance_path,a.original_symbol)):a.symbol for a in design.aliases}
        if config is None and not _analysis_only:
            _fail("source cross execution requires explicit endpoint configuration",module.span,"cross")
        if config is not None:
            if config.schema_version!="1.1" or config.event_time_tolerance_seconds or config.settle_d2a_before_a2d:
                _fail("source cross requires configuration 1.1, zero grouping and arrival-first ordering",module.span,"cross")
            targets=[aliases.get(e.target) for e in config.cross_endpoints]
            if None in targets or len(set(targets))!=len(targets) or set(targets)!={c.node.symbol for c in cross_events}:
                _fail("cross endpoints must match all monitored electrical references",module.span,"cross")
    elif config is not None and config.cross_endpoints:
        _fail("unused source cross endpoints",module.span,"cross")
    built=IRModule(version,module.name,module.ports,tuple(declarations),tuple(analog),module.span,tuple(event),bridges,origins,tuple(cross_events),tuple(cross_states))
    try:
        if _analysis_only and version!="1.12":
            from amsforge.ir.extended_validate import validate_extended_ir
            validate_extended_ir(built,allow_unbound=True)
        else:
            validate_ir(built)
    except IRValidationError as error:
        _fail(str(error),error.span or module.span,'project IR')
    return built
