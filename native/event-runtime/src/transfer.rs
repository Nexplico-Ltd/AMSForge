// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
#[cfg(feature="python")]
use pyo3::prelude::*;
#[cfg(feature="python")]
use pyo3::types::PyBytes;

#[cfg_attr(feature="python",pyclass(frozen))]
pub struct NativeBatch {
    pub bytes: Vec<u8>,
    pub status: String,
    pub completed_dispatches: usize,
}
#[cfg(feature="python")]
#[pymethods]
impl NativeBatch {
    #[getter]
    fn status(&self) -> &str { &self.status }
    #[getter]
    fn completed_dispatches(&self) -> usize { self.completed_dispatches }

    #[getter]
    fn payload<'py>(&self, py: Python<'py>) -> Bound<'py, PyBytes> {
        PyBytes::new(py, &self.bytes)
    }
}
