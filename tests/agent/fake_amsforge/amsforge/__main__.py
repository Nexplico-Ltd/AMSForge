# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""A fake 'python -m amsforge' that replays canned envelopes for the harness helper tests."""
import json
import os
import sys
import time

script = os.environ["FAKE_ENVELOPES"]
with open(os.environ["FAKE_ARGV_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps(sys.argv[1:]) + "\n")
with open(script, encoding="utf-8") as handle:
    entries = json.load(handle)
entry = entries.pop(0)
with open(script, "w", encoding="utf-8") as handle:
    json.dump(entries, handle)
behavior = entry.get("_behavior") if isinstance(entry, dict) else None
if behavior == "sleep":
    time.sleep(30)
elif behavior == "garbage":
    sys.stdout.write("this is not json\n")
    sys.stderr.write("boom\n")
elif behavior == "binary":
    sys.stdout.buffer.write(b"\xff\xfe\x00{")
elif behavior == "huge":
    sys.stdout.write("x" * 500000)
    sys.stderr.write("y" * 500000)
elif behavior == "empty":
    pass
elif behavior == "touch":  # change a locked file while the stage runs, then answer normally
    os.chmod(os.environ["FAKE_TOUCH"], 0o644)
    with open(os.environ["FAKE_TOUCH"], "a", encoding="utf-8") as handle:
        handle.write("\n* changed during the stage\n")
    entry.pop("_behavior")
    sys.stdout.write(json.dumps(entry))
else:
    sys.stdout.write(json.dumps(entry))
