# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from dataclasses import asdict
import json

import pytest

from amsforge.project import load_project
from amsforge.elaboration import elaborate_project
from amsforge.frontend.syntax import SyntaxLiteral, SyntaxReference


def build(tmp_path, source, top="top"):
    (tmp_path / "source.vams").write_text(source)
    manifest = tmp_path / "project.json"
    manifest.write_text(json.dumps(dict(schema_version="1.0", top=top, sources=["source.vams"])))
    return elaborate_project(load_project(manifest))


def values(design):
    return {d.declarators[0].name: d.declarators[0].initializer.value
            for d in design.module.declarations if d.data_type == "integer" and
            isinstance(d.declarators[0].initializer, SyntaxLiteral)}


@pytest.mark.parametrize(("body", "diagnostic", "spelling"), [
    ("input bus; output out; electrical bus, out; integer a[1:0];",
     "array declarations are unsupported", "a[1:0]"),
    ("input bus; output out; electrical bus, out; analog begin V(out) <+ V(bus[0]); end",
     "indexed references are unsupported", "bus[0]"),
])
def test_project_reports_unsupported_indexed_construct(tmp_path, body, diagnostic, spelling):
    source = f"module top(bus, out); {body} endmodule"
    design = build(tmp_path, source)
    assert design.module is None
    (error,) = design.diagnostics
    assert error.message == diagnostic
    assert source[error.span.start.offset:error.span.end.offset] == spelling


@pytest.mark.parametrize(("body", "diagnostic", "spelling"), [
    ("electrical a; analog begin V(zz) <+ 1; end", "undefined symbol 'zz'", "zz"),
    ("electrical a; analog begin V(a, zz) <+ 1; end", "undefined symbol 'zz'", "zz"),
    ("electrical a; analog begin V(zz[0]) <+ 1; end", "indexed references are unsupported", "zz[0]"),
    ("integer n; initial zz = 1;", "undefined symbol 'zz'", "zz"),
])
def test_project_reports_undefined_write_target(tmp_path, body, diagnostic, spelling):
    source = f"module top; {body} endmodule"
    design = build(tmp_path, source)
    assert design.module is None
    (error,) = design.diagnostics
    assert error.message == diagnostic
    assert source[error.span.start.offset:error.span.end.offset] == spelling


def test_two_instances_have_distinct_state_and_overrides(tmp_path):
    source = """module child; parameter integer gain=1; integer state;
    initial state=gain; endmodule
    module top; child #(.gain(2)) a_b(); child #(.gain(3)) a(); endmodule"""
    design = build(tmp_path, source)
    assert design.diagnostics == ()
    assert len(design.module.processes) == 2
    one, two = (p.statements[0] for p in design.module.processes)
    assert one.target.name != two.target.name
    assert values(design)[one.value.name] == 2
    assert values(design)[two.value.name] == 3
    origins = [o for o in design.origins if o.original_symbol == "gain"]
    assert [o.instance_path for o in origins] == [("top", "a_b"), ("top", "a")]
    assert [source[o.override_span.start.offset:o.override_span.end.offset] for o in origins] == [".gain(2)", ".gain(3)"]
    assert asdict(build(tmp_path, source)) == asdict(design)


def test_event_input_alias_has_one_owner(tmp_path):
    source = """module child(i,o); input integer i; output integer o;
    always @(posedge i) o=1; endmodule
    module top; integer drive; integer seen;
    initial begin drive=0; #1 drive=1; end
    child u(.i(drive),.o(seen)); endmodule"""
    design = build(tmp_path, source)
    assert design.diagnostics == ()
    assert len(design.module.declarations) == 2
    initial, child = design.module.processes
    assert initial.statements[0].target.name == child.sensitivity[0].expression.name
    assert child.statements[0].target.name != initial.statements[0].target.name


def test_underscores_never_merge_unrelated_instance_state(tmp_path):
    source = """module leaf; integer c; initial c=1; endmodule
    module middle; integer b_c; initial b_c=2; leaf b(); endmodule
    module top; middle a(); leaf a_b(); endmodule"""
    design = build(tmp_path, source)
    assert design.diagnostics == ()
    assert len({p.statements[0].target.name for p in design.module.processes}) == 3


def test_parameter_specialization_supports_parent_and_forward_constants(tmp_path):
    source = """module child; parameter integer a=b+1; parameter integer b=1;
    integer result; initial result=a; endmodule
    module top; parameter integer k=3; child #(.b(k*2)) u(); endmodule"""
    design = build(tmp_path, source)
    assert design.diagnostics == ()
    assignment = design.module.processes[0].statements[0]
    assert values(design)[assignment.value.name] == 7


@pytest.mark.parametrize("source, message", [
    ('module top; missing u(); endmodule', 'unresolved module'),
    ('module top; top u(); endmodule', 'recursive'),
    ('module top; endmodule module top; endmodule', 'duplicate module'),
    ('module child(x); input integer x; endmodule module top; child u(); endmodule', 'missing connection'),
    ('module child; endmodule module top; integer y; child u(.x(y)); endmodule', 'unknown port'),
    ('module child(x); input integer x; endmodule module top; integer a; child u(.x(a),.x(a)); endmodule', 'duplicate connection'),
    ('module child(x); input integer x; endmodule module top; electrical a; child u(.x(a)); endmodule', 'type mismatch'),
    ('module child; parameter integer k=1; endmodule module top; child #(.z(1)) u(); endmodule', 'unknown parameter'),
    ('module child; parameter integer k=1; endmodule module top; child #(.k(1),.k(2)) u(); endmodule', 'duplicate override'),
    ('module top; parameter integer a=b; parameter integer b=a; endmodule', 'parameter cycle'),
    ('module top; parameter integer a=missing; endmodule', 'undefined symbol'),
    ('module top; parameter integer a=1.5; endmodule', 'integer parameter'),
    ('module top; parameter real a=1.0/0.0; endmodule', 'invalid constant'),
    ('module top; integer x; initial x=1; initial x=2; endmodule', 'multiple process writers'),
    ('module c(o); output integer o; initial o=1; endmodule module top; integer x; c a(.o(x)); c b(.o(x)); endmodule', 'multiple event drivers'),
    ('module c(i); input i; electrical i; analog begin V(i)<+1; end endmodule module top; electrical x; c u(.i(x)); endmodule', 'input port'),
    ('module top; integer x; initial x=missing; endmodule', 'undefined symbol'),
    ('module top; integer x; child u(); child u(); endmodule module child; endmodule', 'duplicate instance'),
    ('module top; endmodule module unused; integer x; initial x=missing; endmodule', 'undefined symbol'),
])
def test_invalid_hierarchy_is_source_located(tmp_path, source, message):
    design = build(tmp_path, source)
    assert design.module is None
    assert any(message in d.message for d in design.diagnostics)
    assert design.diagnostics[0].span.path == str(tmp_path / "source.vams")


def test_child_output_initializer_survives_parent_alias(tmp_path):
    design = build(tmp_path, '''module child(o); output integer o=0;
    always #1 o=1-o; endmodule
    module top; integer observed; child u(.o(observed)); endmodule''')
    assert design.diagnostics == ()
    alias = next(a for a in design.aliases if a.original_symbol == 'observed')
    assert values(design)[alias.symbol] == 0


@pytest.mark.parametrize('child', ['output integer o=0;', 'input integer o=0;'])
def test_alias_initializer_ownership_is_unambiguous(tmp_path, child):
    design = build(tmp_path, f'''module child(o); {child} endmodule
    module top; integer observed=0; child u(.o(observed)); endmodule''')
    assert design.module is None
    assert 'initializer' in design.diagnostics[0].message


def test_connected_aliases_preserve_port_views(tmp_path):
    from amsforge.frontend.syntax import PortDirection
    source = '''module child(i,o); input integer i; output integer o;
    initial o=1; endmodule
    module top; integer drive, seen; child u(.i(drive),.o(seen)); endmodule'''
    design = build(tmp_path, source)
    assert design.diagnostics == ()
    aliases = {(*a.instance_path, a.original_symbol): a for a in design.aliases}
    assert aliases['top', 'u', 'i'].symbol == aliases['top', 'drive'].symbol
    assert aliases['top', 'u', 'i'].port_direction is PortDirection.INPUT
    assert aliases['top', 'u', 'o'].port_direction is PortDirection.OUTPUT
    assert aliases['top', 'drive'].port_direction is None
    for key in [('top', 'u', 'i'), ('top', 'u', 'o')]:
        span = aliases[key].declaration_span
        assert source[span.start.offset:span.end.offset] == key[-1]


def test_canonical_representatives_ignore_flattened_indices(tmp_path):
    one = build(tmp_path, 'module top; integer state; initial state=1; endmodule')
    two = build(tmp_path, 'module top; integer earlier; integer state; initial state=1; endmodule')
    a = next(a for a in one.aliases if a.original_symbol == 'state')
    b = next(a for a in two.aliases if a.original_symbol == 'state')
    assert a.symbol != b.symbol
    assert dict(one.canonical_symbols)[a.symbol] == (('top',), 'state')
    assert dict(two.canonical_symbols)[b.symbol] == (('top',), 'state')


def test_probe_elaboration_metadata_is_immutable(tmp_path):
    from dataclasses import FrozenInstanceError
    design = build(tmp_path, 'module top; integer x; initial x=1; endmodule')
    assert design.canonical_symbols
    with pytest.raises(FrozenInstanceError):
        design.aliases[0].declaration_span = None


def test_child_input_port_accepts_a_current_load(tmp_path):
    design = build(tmp_path, '''module c(i); input i; electrical i; analog begin I(i)<+V(i)/1000.0; end endmodule
      module top(x); input x; electrical x; c u(.i(x)); endmodule''')
    assert not design.diagnostics
