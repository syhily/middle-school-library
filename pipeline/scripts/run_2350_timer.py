#!/usr/bin/env python3
"""OS-level timer: sleeps until 23:50:00 local time today, then switches subagent pool to K3.2 Flash."""
import datetime
import subprocess
import sys
from pathlib import Path

now = datetime.datetime.now()
target = now.replace(hour=23, minute=50, second=0, microsecond=0)
if target <= now:
    # If somehow already past 23:50 tonight, switch immediately
    wait_s = 0
else:
    wait_s = (target - now).total_seconds()

import time
time.sleep(wait_s)
script = Path(__file__).resolve().parent / "switch_subagent_model.py"
log = Path(__file__).resolve().parents[1] / "switch_subagent_model.log"
with log.open("a", encoding="utf-8") as f:
    f.write(f"=== timer fired at {datetime.datetime.now().isoformat()} ===\n")
    p = subprocess.run([sys.executable, str(script)], stdout=f, stderr=subprocess.STDOUT)
    f.write(f"exit code: {p.returncode}\n")
