// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! Optional Python API; native execution links the shared core directly.
use crate::{output,program,session,values,render,physical_time};
use crate::transfer;
use num_bigint::BigUint;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyBytes;
use transfer::NativeBatch;

#[pyclass]
struct Core {
    session: session::Session,
}
#[pymethods]
impl Core {
    #[new]
    #[pyo3(signature=(program, *, templates=None, watched=None, max_events_per_tick=BigUint::from(10000u32)))]
    fn new(
        program: &[u8],
        templates: Option<&[u8]>,
        watched: Option<Vec<String>>,
        max_events_per_tick: BigUint,
    ) -> PyResult<Self> {
        let rejected =
            |e: values::RuntimeError| PyValueError::new_err((e.category, e.message, e.span_index));
        let p = program::Program::parse(program).map_err(rejected)?;
        if p.schema=="1.12" {return Err(PyValueError::new_err("source cross requires an analog session"));}
        let templates = match templates {
            None => output::Templates::canonical(&p),
            Some(bytes) => {
                let set: output::TemplateSet = serde_json::from_slice(bytes).map_err(|e| {
                    rejected(program::program_error(
                        format!("invalid trace templates: {e}"),
                        0,
                    ))
                })?;
                output::Templates::build(&p, &set).map_err(rejected)?
            }
        };
        let session =
            session::Session::with_output(p, max_events_per_tick, templates, watched.as_deref())
                .map_err(rejected)?;
        Ok(Self { session })
    }
    fn initial_state<'py>(&self, py: Python<'py>) -> Bound<'py, PyBytes> {
        PyBytes::new(
            py,
            &serde_json::to_vec(&values::state_wire(
                &self.session.program,
                &self.session.state,
            ))
            .unwrap(),
        )
    }
    fn snapshot<'py>(&self, py: Python<'py>) -> Bound<'py, PyBytes> {
        PyBytes::new(py, &serde_json::to_vec(&self.session.snapshot()).unwrap())
    }
    fn next_time(&self) -> Option<BigUint> {
        self.session.next_time()
    }
    fn close(&mut self) {
        self.session.close();
    }
    #[pyo3(signature=(until_tick, *, max_dispatches=4096, max_records=1024, max_payload_bytes=1048576))]
    fn advance(
        &mut self,
        until_tick: BigUint,
        max_dispatches: usize,
        max_records: usize,
        max_payload_bytes: usize,
    ) -> PyResult<NativeBatch> {
        session::protected(&mut self.session, |s| {
            s.advance(until_tick, max_dispatches, max_records, max_payload_bytes)
        })
        .map_err(|e| PyValueError::new_err(e.message))
    }
}

#[pyclass]
struct PhysicalCore { session: session::Session }
fn physical_error(e: values::RuntimeError)->PyErr {
    if e.category=="physical-input" {PyValueError::new_err(e.message)}
    else {PyValueError::new_err((e.category,e.message,e.span_index))}
}
#[pymethods]
impl PhysicalCore {
    #[new]
    #[pyo3(signature=(program, *, templates=None, watched=None))]
    fn new(program:&[u8],templates:Option<&[u8]>,watched:Option<Vec<String>>)->PyResult<Self> {
        if templates.is_some() {return Err(PyValueError::new_err("physical sessions render canonical traces"));}
        let session=crate::physical_program::create_session(program,watched.as_deref()).map_err(physical_error)?;
        Ok(Self{session})
    }
    fn current_time(&self)->Vec<String>{self.session.physical_time().to_wire().to_vec()}
    fn initialize_external(&mut self,update:&[u8])->PyResult<()> {
        let update=serde_json::from_slice(update).map_err(|e|PyValueError::new_err(e.to_string()))?;
        session::protected(&mut self.session,|s|s.initialize_external(update)).map_err(physical_error)
    }
    fn commit_external_batch(&mut self,updates:&[u8],time:[String;2])->PyResult<()> {
        let updates=serde_json::from_slice(updates).map_err(|e|PyValueError::new_err(e.to_string()))?;
        let time=physical_time::PhysicalTime::from_wire(time).map_err(physical_error)?;
        session::protected(&mut self.session,|s|s.commit_external_batch(updates,time)).map_err(physical_error)
    }
    fn commit_sampled_real(&mut self,updates:&[u8],time:[String;2])->PyResult<()> {
        let updates=serde_json::from_slice(updates).map_err(|e|PyValueError::new_err(e.to_string()))?;
        let time=physical_time::PhysicalTime::from_wire(time).map_err(physical_error)?;
        session::protected(&mut self.session,|s|s.commit_sampled_real(updates,time)).map_err(physical_error)
    }
    #[pyo3(signature=(body_id, *, time, monitor_id, observation_id))]
    fn activate_cross(&mut self,body_id:&str,time:[String;2],monitor_id:&str,observation_id:BigUint)->PyResult<()> {
        let time=physical_time::PhysicalTime::from_wire(time).map_err(physical_error)?;
        session::protected(&mut self.session,|s|s.activate_cross(body_id,time,monitor_id,observation_id)).map_err(physical_error)
    }
    #[pyo3(signature=(*,max_records=1024,max_payload_bytes=1048576))]
    fn read_output(&mut self,max_records:usize,max_payload_bytes:usize)->PyResult<NativeBatch> {
        session::protected(&mut self.session,|s|s.read_output(max_records,max_payload_bytes)).map_err(physical_error)
    }
    fn next_time(&self)->Option<Vec<String>> {self.session.next_physical_time().map(|t|t.to_wire().to_vec())}
    fn snapshot<'py>(&self,py:Python<'py>)->Bound<'py,PyBytes> {
        PyBytes::new(py,&serde_json::to_vec(&self.session.snapshot()).unwrap())
    }
    fn close(&mut self) {self.session.close();}
    #[pyo3(signature=(time, *, max_dispatches=4096,max_records=1024,max_payload_bytes=1048576))]
    fn drain_at(&mut self,time:[String;2],max_dispatches:usize,max_records:usize,max_payload_bytes:usize)->PyResult<NativeBatch> {
        let time=physical_time::PhysicalTime::from_wire(time).map_err(physical_error)?;
        session::protected(&mut self.session,|s|s.drain_at(time,max_dispatches,max_records,max_payload_bytes)).map_err(physical_error)
    }
}

/// Private test hooks for differential checks of numeric rendering.
#[pyfunction]
fn _render_float(value: f64) -> PyResult<String> {
    if !value.is_finite() {
        return Err(PyValueError::new_err("nonfinite real"));
    }
    let mut out = Vec::new();
    render::push_float(&mut out, value);
    Ok(String::from_utf8(out).expect("ASCII"))
}
#[pyfunction]
fn _render_natural(value: BigUint) -> String {
    let mut out = Vec::new();
    render::push_biguint(&mut out, &value);
    String::from_utf8(out).expect("ASCII")
}
#[pymodule]
fn amsforge_rust_runtime(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add(
        "BUILD_IDENTITY",
        option_env!("AMSFORGE_RUST_BUILD_IDENTITY"),
    )?;
    m.add("PROTOCOL_VERSION", 4)?;
    m.add("__version__", env!("CARGO_PKG_VERSION"))?;
    m.add_function(wrap_pyfunction!(_render_float, m)?)?;
    m.add_function(wrap_pyfunction!(_render_natural, m)?)?;
    m.add_class::<Core>()?;
    m.add_class::<PhysicalCore>()?;
    m.add_class::<NativeBatch>()?;
    Ok(())
}
