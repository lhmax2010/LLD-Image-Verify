#!/usr/bin/env python3
"""Replay the unit timing and static ELF dependency evidence for the board."""
import argparse
from collections import Counter, defaultdict, deque
import csv
from functools import lru_cache
import hashlib
from pathlib import Path
import re
from statistics import median
import subprocess

ROOT = Path(__file__).resolve().parents[1]
FOLLOWUP = ROOT / "evidence" / "followup"
OUT = ROOT / "out"
GROUPS = {
    "setup-mac-ip.service": (
        ("/usr/bin/setup-mac-ip.sh", "ExecStart", "/usr/bin/bash"),
        ("/usr/bin/connmanctl", "script helper", None),
        ("/usr/sbin/ip", "script helper", None),
        ("/usr/bin/grep", "script helper", None),
        ("/usr/bin/tr", "script helper", None),
        ("/usr/bin/sleep", "script helper", None),
        ("/usr/bin/logger", "script helper", None),
    ),
    "wifi-tethering-manager.service": (("/usr/bin/wifi-tethering-manager", "ExecStart", None),),
    "isu-user-generator": (
        ("/usr/libexec/isu-generator", "generator target", "/usr/bin/bash"),
        *((f"/usr/bin/{helper}", "possible script helper", None) for helper in (
            "awk", "basename", "cat", "chown", "cp", "date", "dlogsend", "grep",
            "mkdir", "mv", "readlink", "rm", "systemd-escape", "xargs"
        )),
    ),
    "connman.service (peer daemon)": (("/usr/bin/connmand", "ExecStart", None),),
}


def write_csv(path, fields, rows):
    with path.open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(fields)
        writer.writerows(rows)


def timing():
    log = (FOLLOWUP / "followup.txt").read_text()
    starts, failures, restarts = [], [], []
    for line in log.splitlines():
        match = re.match(r"^\[\s*([0-9.]+)\]", line)
        if not match:
            continue
        time = float(match[1])
        if "Starting Set MAC address and static IP on eth0 via ConnMan" in line:
            starts.append(time)
        elif "setup-mac-ip.service: Main process exited, code=exited, status=1/FAILURE" in line:
            failures.append(time)
        elif "setup-mac-ip.service: Scheduled restart job" in line:
            restarts.append(time)
    assert len(failures) == len(restarts) == len(starts) - 1
    assert all(start < fail < restart < following
               for start, fail, restart, following in zip(starts, failures, restarts, starts[1:]))
    deltas = [b - a for a, b in zip(failures, failures[1:])]
    write_csv(OUT / "ethernet-restarts.csv", (
        "attempt", "start_boot_seconds", "exit_1_boot_seconds", "restart_job_boot_seconds",
        "next_start_boot_seconds", "failure_to_restart_seconds",
    ), [(i, f"{start:.6f}", f"{fail:.6f}", f"{restart:.6f}", f"{following:.6f}", f"{restart - fail:.6f}")
        for i, (start, fail, restart, following) in enumerate(zip(starts, failures, restarts, starts[1:]), 1)])
    print(f"Ethernet starts={len(starts)} failures={len(failures)} restarts={len(restarts)}")
    print(f"Failure spacing min/median/max seconds={min(deltas):.3f}/{median(deltas):.3f}/{max(deltas):.3f}")
    print(f"Failure-to-restart min/median/max seconds="
          f"{min(b-a for a,b in zip(failures,restarts)):.3f}/"
          f"{median(b-a for a,b in zip(failures,restarts)):.3f}/"
          f"{max(b-a for a,b in zip(failures,restarts)):.3f}")


def libraries(image_root):
    cache = defaultdict(list)
    detail = (FOLLOWUP / "details" / "followup-details.txt").read_text()
    cache_text = detail.split("SECTION\tloader-cache\n", 1)[1].split("SECTION_END\t", 1)[0]
    for line in cache_text.splitlines():
        if match := re.match(r"\s*(\S+)\s+\(.*\) => (\S+)$", line):
            cache[match[1]].append(match[2])

    with (ROOT / "reference" / "files.csv").open(newline="") as f:
        image = {(r["path"], r["sha256"]): r for r in csv.DictReader(f) if r["partition"] == "rootfs"}
    with (OUT / "elf-comparison.csv").open(newline="") as f:
        board = {r["canonical_path"]: r["board_sha256"] for r in csv.DictReader(f)
                 if r["scope"] == "headed plus RPi boot" and r["side"] == "board"}
    with (OUT / "runtime-objects.csv").open(newline="") as f:
        mapped = {(p, r["sha256"]): r["verdict"] for r in csv.DictReader(f) if r["object_kind"] == "elf"
                  for p in r["observed_paths"].split(" | ")}

    @lru_cache(maxsize=None)
    def inspect(requested):
        local = (image_root / requested.lstrip("/")).resolve()
        if not local.is_relative_to(image_root) or not local.is_file():
            return requested, "", "", "", "unavailable in extracted image", "", []
        canonical = "/" + local.relative_to(image_root).as_posix()
        digest = hashlib.sha256(local.read_bytes()).hexdigest()
        assert board.get(canonical) == digest, (requested, canonical, board.get(canonical), digest)
        ref = image[canonical, digest]
        dump = subprocess.run(["readelf", "-W", "-l", "-d", str(local)],
                              check=True, text=True, capture_output=True).stdout
        assert "(RPATH)" not in dump, canonical
        runpath = re.search(r"\(RUNPATH\).*?\[([^\]]+)\]", dump)
        search_path = runpath[1].replace("${ORIGIN}", str(Path(canonical).parent)).replace(
            "$ORIGIN", str(Path(canonical).parent)).split(":") if runpath else []
        assert all(p.startswith("/") and "$" not in p for p in search_path), (canonical, search_path)
        dependencies = []
        if interp := re.search(r"Requesting program interpreter: ([^\]]+)\]", dump):
            dependencies.append(("PT_INTERP", interp[1], interp[1]))
        for soname in re.findall(r"\(NEEDED\).*?\[([^\]]+)\]", dump):
            locations = [f"{p.rstrip('/')}/{soname}" for p in search_path] + cache.get(soname, [])
            candidates = [p for p in locations if (image_root / p.lstrip("/")).is_file()]
            if not candidates:
                candidates = [f"/usr/lib/{soname}"] if (image_root / "usr/lib" / soname).is_file() else []
            if not candidates:
                raise ValueError(f"No loader-cache or default path result for {canonical}: {soname}")
            dependencies.append(("DT_NEEDED", soname, candidates[0]))
        status = mapped.get((canonical, digest), ref["verdict"])
        evidence = "runtime-objects.csv + files.csv" if (canonical, digest) in mapped else "files.csv"
        assert status == ref["verdict"], canonical
        return canonical, digest, status, ref["rpm"], evidence, ref["linker"], dependencies

    results = []
    for unit, entries in GROUPS.items():
        todo = deque()
        seen = set()
        verdicts = {}
        for path, role, interpreter in entries:
            if interpreter:
                results.append((unit, "", role, path, path, path, "", "shell script", "",
                                "not an ELF", "shebang from captured script", ""))
                todo.append((path, "shebang", interpreter, interpreter))
            else:
                todo.append(("", role, path, path))
        while todo:
            requester, relation, name, resolved = todo.popleft()
            canonical, digest, verdict, package, evidence, linker, deps = inspect(resolved)
            assert digest, (unit, requester, resolved)
            results.append((unit, requester, relation, name, resolved, canonical, digest,
                            "ELF", verdict, package, evidence, linker))
            verdicts[canonical] = verdict
            if canonical not in seen:
                seen.add(canonical)
                todo.extend((canonical, *dep) for dep in deps)
        print(f"{unit}: {len(verdicts)} unique ELF paths {dict(sorted(Counter(verdicts.values()).items()))}")
    write_csv(OUT / "unit-linker-verdicts.csv", (
        "group", "requester", "relation", "name", "resolved_path", "canonical_path", "sha256", "type",
        "verdict", "package", "evidence", "linker",
    ), results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rootfs", type=Path, help="extracted QB 1244989 headed ARMv7l rootfs")
    args = parser.parse_args()
    timing()
    libraries(args.rootfs.resolve())


if __name__ == "__main__":
    main()
