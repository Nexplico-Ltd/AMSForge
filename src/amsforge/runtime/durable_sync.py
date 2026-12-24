# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Issue several file synchronizations together so they can share one journal commit."""
import contextvars
from functools import partial
import os
import threading


def run_concurrently(tasks) -> None:
    """Return only after every task finished; re-raise the first failure. Each task keeps the caller's context."""
    tasks=list(tasks)
    if len(tasks)<=1:
        for task in tasks:task()
        return
    errors=[None]*len(tasks)
    def run(index,task):
        try:task()
        except BaseException as error:errors[index]=error
    threads=[threading.Thread(target=contextvars.copy_context().run,args=(run,i,task)) for i,task in enumerate(tasks)]
    for thread in threads:thread.start()
    for thread in threads:thread.join()
    for error in errors:
        if error is not None:raise error


def fsync_concurrently(descriptors) -> None:
    """Return only after every descriptor is synchronized; re-raise the first failure."""
    run_concurrently(partial(os.fsync,fd) for fd in list(descriptors))
