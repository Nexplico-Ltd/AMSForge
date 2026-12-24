# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Write deterministic co-simulation outputs for container acceptance runs."""

from pathlib import Path
import json
import sys

from test_cosim import setup_runtime


def main(output_directory: str) -> None:
    output = Path(output_directory)
    output.mkdir(parents=True, exist_ok=True)
    coordinator, _ = setup_runtime()
    result = coordinator.run()
    (output / "synchronization.ndjson").write_bytes(result.synchronization_ndjson)
    (output / "events.ndjson").write_bytes(result.events_ndjson)
    (output / "assignments.ndjson").write_bytes(result.assignments_ndjson)
    state = {
        "final_time": {
            "numerator": result.final_time.numerator,
            "denominator": result.final_time.denominator,
        },
        "state": result.state,
    }
    (output / "state.json").write_text(
        json.dumps(state, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main(sys.argv[1])
