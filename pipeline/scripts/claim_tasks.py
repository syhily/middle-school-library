#!/usr/bin/env python3
"""Atomically claim next N available tasks from retypeset/queue/ for Swarm dispatch."""
import json
import sys
import time
from pathlib import Path

RT = Path(__file__).resolve().parents[1]
QDIR = RT / "queue"
CDIR = RT / "queue_claims"
CDIR.mkdir(exist_ok=True)


def is_task_done(task):
    p = Path(task["out_tex"])
    if not p.exists():
        return False
    s = p.read_text(encoding="utf-8", errors="replace")
    if ("PART_END>>>" not in s and "PART_END_P" not in s) or len(s) < 1200:
        return False
    wp = p.parent.parent / "build" / task["part"] / "wrapper.pdf"
    wlog = p.parent.parent / "build" / task["part"] / "wrapper.log"
    if wp.exists() and wp.stat().st_mtime >= p.stat().st_mtime - 2:
        if wlog.exists() and "\n!" not in wlog.read_text(encoding="utf-8", errors="replace"):
            return True
    return False


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "list"
    if mode == "done":
        for tid in sys.argv[2:]:
            cf = CDIR / f"{tid}.claim"
            info = json.loads(cf.read_text()) if cf.exists() else {}
            info["done"] = True
            info["done_at"] = time.time()
            cf.write_text(json.dumps(info))
        print("marked done:", sys.argv[2:])
        return

    if mode == "unclaim":
        for tid in sys.argv[2:]:
            cf = CDIR / f"{tid}.claim"
            if cf.exists():
                info = json.loads(cf.read_text())
                if not info.get("done"):
                    cf.unlink()
        print("unclaimed:", sys.argv[2:])
        return

    n = int(sys.argv[2]) if len(sys.argv) > 2 else 5
    books_filter = set(sys.argv[3].split(",")) if len(sys.argv) > 3 and sys.argv[3] != "*" else None
    now = time.time()
    # Read active_agent_map and filter out tasks belonging to agents that are still active per their wire.jsonl mtime
    active_am = {}
    am_p = RT / "active_agent_map.json"
    if am_p.exists():
        try:
            active_am = json.loads(am_p.read_text(encoding="utf-8"))
        except Exception:
            pass
    wire_root = Path.home() / ".kimi-code"
    import glob as _glob
    wire_files = {}
    for wf in _glob.glob(str(Path.home() / ".kimi-code" / "sessions" / "*" / "*" / "agents" / "*" / "wire.jsonl")):
        aid = wf.split("/agents/")[-1].split("/")[0]
        wire_files[aid] = wf
    available = []
    for qf in sorted(QDIR.glob("*.json")):
        task = json.loads(qf.read_text(encoding="utf-8"))
        tid = task["task_id"]
        if books_filter and task["book_id"] not in books_filter:
            continue
        if is_task_done(task):
            cfp = CDIR / f"{tid}.claim"
            info = json.loads(cfp.read_text()) if cfp.exists() else {}
            info["done"] = True
            cfp.write_text(json.dumps(info))
            continue
        # Skip if assigned to an agent that has been active in last 15 min
        for aid_chk, tid_chk in active_am.items():
            if tid_chk == tid and aid_chk in wire_files:
                if now - Path(wire_files[aid_chk]).stat().st_mtime < 900:
                    # Skip — task currently being worked on
                    available_in_use = True
                    break
        else:
            available_in_use = False
        if available_in_use:
            continue
        cf = CDIR / f"{tid}.claim"
        if cf.exists():
            try:
                info = json.loads(cf.read_text())
            except Exception:
                info = {}
            if info.get("done"):
                continue
            out_p = Path(task["out_tex"])
            out_active = out_p.exists() and (now - out_p.stat().st_mtime) < 1200
            claim_age = now - info.get("claimed_at", cf.stat().st_mtime)
            if out_active or claim_age < 120 * 60:
                continue
        available.append(task)
        if len(available) >= n:
            break

    if mode == "claim":
        for t in available:
            cf = CDIR / f"{t['task_id']}.claim"
            cf.write_text(json.dumps({"task_id": t["task_id"], "claimed_at": now, "done": False}))
    print(json.dumps(available, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
