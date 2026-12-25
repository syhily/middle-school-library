#!/usr/bin/env python3
"""Switch subagent model pool to magpie/kimi/k3.2-flash (K3.2 Flash) in Kimi Code config.toml.

- Only touches [secondary_model] (subagents), leaves main agent default_model untouched.
- Follows safe flow: copy candidate -> validate with `kimi doctor config` -> timestamped backup -> overwrite.
"""
import shutil
import subprocess
import sys
import time
from pathlib import Path

KIMI_HOME = Path.home() / ".kimi-code"
CONFIG = KIMI_HOME / "config.toml"
KIMI_BIN = str(KIMI_HOME / "bin" / "kimi")
TARGET_ALIAS = "magpie/kimi/k3.2-flash"
FLAG_FILE = Path(__file__).resolve().parents[1] / "model_switched_to_k32.txt"


def build_section(text: str) -> str:
    lines = text.splitlines()
    # Locate existing [secondary_model] block up to next [table] header
    start = None
    end = len(lines)
    for i, ln in enumerate(lines):
        s = ln.strip()
        if s == "[secondary_model]":
            start = i
        elif start is not None and i > start and s.startswith("[") and s.endswith("]"):
            end = i
            break
    new_block = [
        "[secondary_model]",
        f'default_model = "{TARGET_ALIAS}"',
        "",
        "[secondary_model.models]",
        f'"{TARGET_ALIAS}" = ""',
    ]
    if start is None:
        # insert after top-level default_model or at top before first [table]
        insert_at = 0
        for i, ln in enumerate(lines):
            if ln.strip().startswith("[") and ln.strip().endswith("]"):
                insert_at = i
                break
            if ln.strip().startswith("default_model"):
                insert_at = i + 1
        return "\n".join(lines[:insert_at] + ["", ""] + new_block + [""] + lines[insert_at:]) + "\n"
    return "\n".join(lines[:start] + new_block + [""] + lines[end:]) + "\n"


def main():
    orig_text = CONFIG.read_text(encoding="utf-8")
    cand = KIMI_HOME / "config-new.toml"
    shutil.copy2(CONFIG, cand)
    new_text = build_section(orig_text)
    cand.write_text(new_text, encoding="utf-8")

    # Validate with kimi doctor
    proc = subprocess.run([KIMI_BIN, "doctor", "config", str(cand)], capture_output=True, text=True, timeout=60)
    print("kimi doctor rc=", proc.returncode)
    print(proc.stdout)
    print(proc.stderr)
    if proc.returncode != 0:
        cand.unlink(missing_ok=True)
        print("VALIDATION FAILED — leaving config.toml untouched")
        sys.exit(1)

    # Sanity completeness: preserve main agent's current default_model verbatim and all hooks/models
    import re as _re
    main_dm = _re.search(r"^default_model\s*=.*$", orig_text, _re.M)
    main_dm_new = _re.search(r"^default_model\s*=.*$", new_text, _re.M)
    if (main_dm.group(0) if main_dm else None) != (main_dm_new.group(0) if main_dm_new else None):
        cand.unlink(missing_ok=True)
        print("COMPLETENESS CHECK FAILED: main default_model changed")
        sys.exit(1)
    for key in ('[models."magpie/kimi/k3.2-flash"]', "[[hooks]]"):
        if key not in new_text:
            cand.unlink(missing_ok=True)
            print(f"COMPLETENESS CHECK FAILED: missing {key}")
            sys.exit(1)

    ts = time.strftime("%Y%m%d-%H%M%S")
    backup = KIMI_HOME / f"config.toml.{ts}.bak"
    shutil.copy2(CONFIG, backup)
    shutil.move(str(cand), str(CONFIG))
    FLAG_FILE.write_text(f"Switched subagent pool to {TARGET_ALIAS} at {ts}\n")
    print(f"OK: subagent pool switched to {TARGET_ALIAS} (backup: {backup})")


if __name__ == "__main__":
    main()
