#!/usr/bin/env python3
"""Exercise supervision locally using only synthetic workloads and private directories."""
import argparse
import csv
import ctypes
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import time

from verify_case import read_events, verify_bus, verify_process

SCENARIOS = (
    ("normal", "exit 0, CASE;PASS, no signals, drained"),
    ("nonzero", "exit 7, CASE;PASS cannot pass, no signals, drained"),
    ("timeout", "TERM at 20 s, no KILL when TERM drains scope, NON_PASS"),
    ("inherit", "orphan child retains session/PGID, is reaped, PASS"),
    ("ignore-term", "child ignores TERM, group KILL within 2 s, drained"),
    ("false-pass", "exit 0 with CASE;FAIL;TIMEOUT is NON_PASS"),
    ("disconnect", "observer dies with SIGHUP, watchdog still sends TERM/KILL and drains"),
    ("identity-fault", "identity guard refuses group signal, outcome blocked, fixture later exits on its own"),
)


def proc_state(pid):
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    except (FileNotFoundError, ProcessLookupError, PermissionError):
        return None


def group_members(pgid):
    members = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdecimal():
            continue
        state = proc_state(int(entry.name))
        if state and int(state[2]) == pgid:
            members.append(int(entry.name))
    return members


def launch(path, executable, fixture, scenario):
    path.mkdir(mode=0o700)
    command = [str(executable), "--host-fixture", str(path), str(fixture), scenario]
    if scenario != "disconnect":
        acknowledgement = subprocess.check_output(command, timeout=5, text=True)
    else:
        observer = subprocess.Popen(["sh", "-c", '"$@" && exec sleep 60', "observer", *command],
                                    stdout=subprocess.PIPE, start_new_session=True, text=True)
        with observer.stdout:
            acknowledgement = observer.stdout.readline()
        observer.send_signal(signal.SIGHUP)
        code = observer.wait(timeout=5)
        assert code == -signal.SIGHUP, code
        (path / "observer.json").write_text(json.dumps({"return_code": code, "signal": "SIGHUP"}) + "\n")
    (path / "acknowledgement.log").write_text(acknowledgement)
    return int(re.fullmatch(r"STARTED watchdog_pid=(\d+)\n", acknowledgement)[1])


def verify(path, name, watchdog, sentinel):
    events = read_events(path)
    status = verify_process(path, "hello")
    marks = {kind: data for kind, data in events if kind in ("START", "COMPLETE", "WATCHDOG_DRAINED")}
    identities = {data["role"]: data for kind, data in events if kind == "IDENTITY"}
    leader, runner = (identities[role] for role in ("group_leader", "runner"))
    assert int(leader["ppid"]) == watchdog and leader["pid"] == leader["pgid"] == leader["sid"]
    assert runner["ppid"] == leader["pid"] and runner["pgid"] == leader["pid"] == runner["sid"]
    assert int(runner["uid"]) == os.getuid()
    assert int(leader["start_ticks"]) > 0 and int(runner["start_ticks"]) > 0
    assert status["process_cleanup"] and "WATCHDOG_DRAINED" in marks
    assert not group_members(int(leader["pgid"])) and sentinel.poll() is None
    signals = [(data["signal"], data["boot_ms"]) for kind, data in events if kind == "SIGNAL"]
    sequence = [sig for sig, _ in signals]
    start_to_term = signals[0][1] - marks["START"]["boot_ms"] if signals else ""
    term_to_kill = signals[1][1] - signals[0][1] if len(signals) == 2 else ""
    if name in ("normal", "inherit"):
        assert status["process_verdict"] == "PASS" and status["exit_status"] == 0 and not sequence
    elif name == "nonzero":
        assert status["process_verdict"] == "NON_PASS" and status["exit_status"] == 7 and not sequence
    elif name == "false-pass":
        assert status["process_verdict"] == "NON_PASS" and status["exit_status"] == 0
        assert status["case_result"] == "FAIL;TIMEOUT" and status["timed_out"] and not sequence
    elif name == "identity-fault":
        assert status["outcome"] == "IDENTITY_OR_SIGNAL_BLOCKED" and not sequence
        assert status["process_verdict"] == "NON_PASS" and status["exit_status"] == 0
        assert any(kind == "SIGNAL_REFUSED" and data["reason"] == "identity_unconfirmed" for kind, data in events)
    else:
        assert status["outcome"] == "TIMEOUT" and status["exit_kind"] == "signal"
        assert status["exit_status"] == signal.SIGTERM and status["process_verdict"] == "NON_PASS"
        assert sequence == (["TERM"] if name == "timeout" else ["TERM", "KILL"])
        assert 20000 <= start_to_term <= 20200, start_to_term
        if term_to_kill != "":
            assert 0 < term_to_kill <= 2000, term_to_kill
    if name in ("inherit", "ignore-term", "disconnect"):
        child_pid, child_pgid, child_sid = re.search(r"^FIXTURE_CHILD pid=(\d+) pgid=(\d+) sid=(\d+)$",
                                                     (path / "stdout.log").read_text(), re.MULTILINE).groups()
        assert child_pgid == leader["pgid"] == child_sid and proc_state(int(child_pid)) is None
        descendants = [data for kind, data in events if kind == "EXIT" and data["pid"] == child_pid]
        if name == "inherit":
            assert len(descendants) == 1 and descendants[0]["role"] == "descendant"
            assert descendants[0]["status"] == "0"
        elif descendants:
            assert len(descendants) == 1 and descendants[0]["role"] in ("descendant", "adopted")
            assert descendants[0]["status"] == str(signal.SIGKILL)
        # With simultaneous leader/descendant death the watchdog may not receive an
        # individual wait status. The independent PID and group checks still apply.
    else:
        child_pgid = ""
    if name == "disconnect":
        assert json.loads((path / "observer.json").read_text())["return_code"] == -signal.SIGHUP
    exited, watchdog_status = os.waitpid(watchdog, 0)
    assert exited == watchdog and watchdog_status == 0 and proc_state(watchdog) is None
    return {
        "scenario": name, "validation": "PASS", "supervisor_outcome": status["outcome"],
        "case_output": status["case_result"], "process_verdict": status["process_verdict"],
        "exit_kind": status["exit_kind"], "exit_status": status["exit_status"],
        "signals": "/".join(sequence) or "NONE", "start_to_term_ms": start_to_term,
        "term_to_kill_ms": term_to_kill, "duration_ms": marks["COMPLETE"]["boot_ms"] - marks["START"]["boot_ms"],
        "runner_and_descendants_drained": "YES", "independent_group_empty": "YES",
        "outside_group_sentinel_unaffected": "YES",
        "child_in_group_confirmed": "YES" if child_pgid else "N/A",
    }


def bus_fixtures(directory, script):
    directory.mkdir(mode=0o700)
    root = directory / "mock-kdbusfs"
    root.mkdir()
    uid = os.getuid()
    for name in ("0-system", f"{uid}-user"):
        (root / name).mkdir()
        (root / name / "bus").touch()

    def save(name):
        path = directory / name
        path.write_bytes(subprocess.check_output(["sh", str(script), str(root)]))
        return path

    name = "test-bus-abcdefghijklmnop-1234"
    test_bus = root / f"{uid}-{name}"
    creation = f"Creating bus with name >{name}< on control fd 3 ...\n"
    before = save("before.out")
    test_bus.mkdir()
    present = verify_bus(before, save("residual.out"), creation)
    assert not present["temporary_bus_released"] and present["existing_buses_unchanged"]
    test_bus.rmdir()
    after = save("after.out")
    removed = verify_bus(before, after, creation)
    assert removed["temporary_bus_released"] and removed["existing_buses_unchanged"]
    no_creation = verify_bus(before, after, "")
    assert not no_creation["temporary_bus_released"]
    (root / "0-system").rename(directory / "retained-old-system")
    (root / "0-system").mkdir()
    (root / "0-system/bus").touch()
    replaced = verify_bus(before, save("replaced.out"), creation)
    assert replaced["temporary_bus_released"] and not replaced["existing_buses_unchanged"]
    return {"removed_test_node": "PASS", "residue_rejected": "PASS", "missing_creation_rejected": "PASS",
            "existing_bus_replacement_rejected": "PASS", "scope": "synthetic filesystem only"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("supervisor", type=Path)
    parser.add_argument("fixture", type=Path)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("results_csv", type=Path)
    args = parser.parse_args()
    args.evidence.mkdir(mode=0o700, exist_ok=False)
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(36, 1, 0, 0, 0) != 0:  # PR_SET_CHILD_SUBREAPER
        raise OSError(ctypes.get_errno(), "host harness could not adopt detached watchdogs")
    rows = []
    with subprocess.Popen(["sleep", "60"], start_new_session=True) as sentinel:
        try:
            watchdogs = {mode: launch(args.evidence / mode, args.supervisor.resolve(), args.fixture.resolve(), mode)
                         for mode, _ in SCENARIOS}
            deadline = time.monotonic() + 29
            while not all((args.evidence / mode / "completion").is_file() for mode in watchdogs):
                if time.monotonic() >= deadline:
                    raise TimeoutError("Missing detached completion. Inspect raw logs before retrying.")
                time.sleep(0.025)
            for mode, expectation in SCENARIOS:
                result = verify(args.evidence / mode, mode, watchdogs[mode], sentinel)
                rows.append({"scenario": mode, "expected": expectation} | result)
        finally:
            sentinel.terminate()
            sentinel.wait(timeout=5)
    with args.results_csv.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    bus_results = bus_fixtures(args.evidence / "bus-fixtures", Path(__file__).with_name("bus_snapshot.sh"))
    (args.evidence / "bus-results.json").write_text(json.dumps(bus_results, indent=2) + "\n")
    print(f"{len(rows)}/{len(SCENARIOS)} supervisor scenarios PASS; 4/4 synthetic bus checks PASS")


if __name__ == "__main__":
    main()
