#!/usr/bin/env python3
"""Interpret a supervisor receipt and compare read-only kdbusfs snapshots."""
import argparse
import json
from pathlib import Path
import re

CASES = ("hello", "message-basic", "sync-reply", "name-basics", "byebye")


def read_events(directory):
    events = []
    for line in (directory / "events.log").read_text().splitlines():
        utc, tick, name, *fields = line.split()
        events.append((name, {"utc_ms": int(utc.split("=")[1]), "boot_ms": int(tick.split("=")[1])}
                       | dict(field.split("=", 1) for field in fields)))
    return events


def verify_process(directory, case):
    outcome, drained = (directory / "completion").read_text().split()
    events = read_events(directory)
    exits = [data for event, data in events if event == "EXIT" and data["role"] == "runner"]
    complete = [(data["outcome"], data["drained"]) for event, data in events if event == "COMPLETE"]
    cleanup = drained == "1" and any(event == "WATCHDOG_DRAINED" for event, _ in events)
    streams = {which: (directory / f"{which}.log").read_text(errors="replace") for which in ("stdout", "stderr")}
    statuses = re.findall(rf"^{re.escape(case)};(PASS|FAIL(?:;TIMEOUT)?|UNKNOWN)\s*$",
                          streams["stdout"], re.MULTILINE)
    success_exit = len(exits) == 1 and exits[0]["kind"] == "exit" and exits[0]["status"] == "0"
    if complete != [(outcome, drained)]:
        raise ValueError("Completion file and event stream disagree")
    return {
        "case_result": statuses[0] if len(statuses) == 1 else "MISSING_OR_AMBIGUOUS",
        "process_cleanup": cleanup,
        "outcome": outcome,
        "exit_kind": exits[0]["kind"] if len(exits) == 1 else None,
        "exit_status": int(exits[0]["status"]) if len(exits) == 1 else None,
        "timed_out": outcome == "TIMEOUT" or statuses == ["FAIL;TIMEOUT"],
        "process_verdict": "PASS" if outcome == "COMPLETE" and cleanup and success_exit and statuses == ["PASS"] else "NON_PASS",
    }


def read_snapshot(path):
    lines = path.read_text().splitlines()
    if len(lines) < 3 or lines[-1] != "END":
        raise ValueError(f"Incomplete bus snapshot {path.name}")
    fields = [tuple(line.split("\t")) for line in lines[:-1]]
    if fields[0][0] != "UID" or fields[1][0] != "ROOT":
        raise ValueError(f"Invalid snapshot header {path.name}")
    owner = int(fields[0][1])
    identities, temporary = {}, {}
    for kind, name, *data in fields[2:]:
        if kind == "BUS" and len(data) == 2 and name not in identities:
            identities[name] = tuple(data)
        elif kind == "TEMP" and len(data) == 1 and name not in temporary:
            temporary[name] = data[0]
        else:
            raise ValueError(f"Invalid snapshot line {kind} {name}")
    return owner, fields[1][1], identities, temporary


def verify_bus(before, after, stderr):
    uid, root, buses, temporary = read_snapshot(before)
    post_uid, post_root, post_buses, post_temporary = read_snapshot(after)
    attempts = {f"{uid}-{name}" for name in re.findall(r"Creating bus with name >(test-bus-[a-z]{16}-[0-9]+)<", stderr)}
    base_present = {"0-system", f"{uid}-user"}.issubset(buses)
    existing_unchanged = base_present and (uid, root, buses) == (post_uid, post_root, post_buses)
    unique = len(attempts) == 1 and not attempts.intersection(temporary)
    released = unique and temporary == post_temporary and not attempts.intersection(post_temporary)
    return {"creation_log_names": sorted(attempts), "temporary_bus_released": released,
            "existing_buses_unchanged": existing_unchanged}


def verify_group(directory, process_snapshot):
    leaders = [data for event, data in read_events(directory)
               if event == "IDENTITY" and data["role"] == "group_leader"]
    if len(leaders) != 1:
        raise ValueError("Missing unique scope identity")
    lines = process_snapshot.read_text().splitlines()
    if len(lines) < 2 or lines[0].split() != ["PID", "PGID", "SID"] or lines[-1] != "END":
        raise ValueError("Incomplete post-test process snapshot")
    group, session = int(leaders[0]["pgid"]), int(leaders[0]["sid"])
    rows = [tuple(map(int, line.split())) for line in lines[1:-1]]
    if not rows:
        raise ValueError("Unexpected empty process inventory")
    return not any(pgid == group or sid == session for _, pgid, sid in rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("case", choices=CASES)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("process_snapshot", type=Path)
    args = parser.parse_args()
    status = verify_process(args.directory, args.case)
    status.update(verify_bus(args.before, args.after, (args.directory / "stderr.log").read_text(errors="replace")))
    status["independent_group_empty"] = verify_group(args.directory, args.process_snapshot)
    print(json.dumps(status, indent=2))
    return 0 if (status["process_verdict"] == "PASS" and status["temporary_bus_released"]
                 and status["existing_buses_unchanged"] and status["independent_group_empty"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
