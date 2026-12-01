#!/usr/bin/env python3
"""Check complete published package logs before attributing a default linker."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from collections import Counter, defaultdict
import csv
import gzip
import hashlib
import json
from pathlib import Path
import re
import threading
import time

import requests
from urllib3.exceptions import HTTPError as StreamError


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "out"
EVIDENCE = ROOT / "evidence" / "default-linker"
BASE = "https://download.tizen.org/RBS/TIZEN/Tizen/Tizen-Unified-Toolchain/tizen-unified-toolchain_20261130.074219"
PROBE = "{root}/builddata/buildlogs/standard/{arch}/succeeded/{source}.buildlog.txt"
STATUS = re.compile(r"(?:keeping|installing|cumulate)\s+")
TOOLCHAIN = re.compile(r"\b(?:clang-22\.1\.8-1\.7|clang-accel-x86_64-(?:armv7l|aarch64)-0\.4-1\.2)(?=\s|$)")
OTHER_CLANG = re.compile(r"\b(?:clang-\d[\w.\-]*|clang-accel-x86_64-(?:armv7l|aarch64)-[\w.\-]+)(?=\s|$)")
OVERRIDE = re.compile(r"(?:-fuse-ld|--ld-path)(?=[=\s'\";,]|$)|(?<![\w-])(?:LD|CMAKE_LINKER)\s*=\s*[^\s;]+")
ALT = re.compile(r"\b(?:use_lld|use_gold)\s*=\s*true\b|\b(?:linker for the host machine|checking for ld used by|linker identification is|CMAKE_LINKER_TYPE\s*=).*(?:\b(?:gold|mold|LLD)\b|\bld\.lld\b)|\bLLVM=1\b|(?:\s|/)(?:ld\.lld|ld\.gold|mold)(?=\s+(?:-|@))", re.I)
SELECT = re.compile(r"CLR_CMAKE_USE_LLD|CLR_CMAKE_LINKER|CMAKE_(?:EXE|SHARED)_LINKER_FLAGS|Linking CXX shared library lib(?:coreclr|mscordbi|mscordaccore|dbgshim|sos)\.so", re.I)
SRPM_OUTPUT = re.compile(r"\bWrote:\s+.*?([^/\s]+\.src\.rpm)(?:\s|$)")
CLANG = re.compile(r"\bclang version\b", re.I)
COMPILER = re.compile(r"\b(?:clang version|GCC:|rustc version|GNU C(?:\+\+)?)", re.I)
LINKER = re.compile(r"\bLinker:|\bGNU gold\b|\bGNU ld\b|\bMetaWare Linker\b", re.I)
LOCAL = threading.local()
BYTE_LIMIT = 128 << 20
SECONDS_LIMIT = 180
ALIASES = {
    "boot-animation-dali": "boot-animation",
    "capi-machine-learning-inference": "machine-learning-api",
    "dali3": "dali",
    "dali3-adaptor": "dali-adaptor",
    "dali3-csharp-binder": "dali-csharp-binder",
    "dali3-extension": "dali-extension",
    "dali3-toolkit": "dali-toolkit",
    "dali3-ui-foundation": "dali-ui",
    "dali3-widget-viewer": "widget-viewer-dali",
    "libcynara-creds-dbus": "libcynara-dbus",
    "lottie-player": "rlottie",
    "paho-mqtt-c": "paho.mqtt.c",
    "sync-service": "sync-manager",
    "system-plugin-backend-deviced-headed": "system-plugin-deviced-headed",
    "system-plugin-backend-resourced-generic": "system-plugin-resourced-generic",
    "vpnsvc-pkg": "capi-vpn-service",
}
DEFAULT = "toolchain default ld.bfd (CLANG_DEFAULT_LINKER unset)"
MESON = "package build log identifies ld.bfd 2.43"


def csv_rows(filename):
    with (OUT / filename).open(newline="", encoding="utf-8") as stream:
        yield from csv.DictReader(stream)


def key(row):
    return row["image"].split("_")[-1], row["partition"], row["path"], row["sha256"]


def paths():
    images = {key(row): row for row in csv_rows("combined/files.csv")}
    for exc in csv_rows("exception-evidence.csv"):
        if exc["category"] == "undetermined":
            yield exc, images[key(exc)]


def candidate(file):
    comment = file["debug_comments"]
    return (file["verdict"] == "NOT-LLD" and bool(file["debug_path"]) and
            bool(COMPILER.search(comment)) and not LINKER.search(comment))


def check(url, focus=False):
    if not hasattr(LOCAL, "session"):
        LOCAL.session = requests.Session()
        LOCAL.session.headers["Accept-Encoding"] = "identity"
    session = LOCAL.session
    record = {
        "url": url, "status": "unread", "http": None, "bytes": 0, "lines": 0,
        "sha256": "", "count": dict.fromkeys(("toolchain", "other_clang", "override", "alternate", "selection"), 0),
        "evidence": {}, "source_rpms_written": {}, "error": "",
    }

    def hit(kind, number, line, size=8):
        record["count"][kind] += 1
        evidence = record["evidence"].setdefault(kind, [])
        if len(evidence) < size:
            evidence.append([number, line.strip()[:3000 if focus else 900]])

    started = time.monotonic()
    digest = hashlib.sha256()
    try:
        with session.get(url, stream=True, timeout=(8, 17)) as response:
            record["http"] = response.status_code
            response.raise_for_status()
            if response.status_code != 200 or "text/html" in response.headers.get("Content-Type", ""):
                record["status"] = "unexpected-response"
                return record
            # Nginx serves these logs with identity encoding. Preserve exact bytes for receipt hashes.
            if response.headers.get("Content-Encoding", "identity") != "identity":
                record["status"] = "unexpected-encoding"
                return record
            response.raw.decode_content = False
            for number, raw in enumerate(response.raw, 1):
                record["bytes"] += len(raw)
                record["lines"] = number
                if record["bytes"] > BYTE_LIMIT or time.monotonic() - started > SECONDS_LIMIT:
                    record["status"] = "limit-reached"
                    return record
                digest.update(raw)
                line = raw.decode("utf-8", "replace").rstrip()
                if STATUS.search(line):
                    if TOOLCHAIN.search(line):
                        hit("toolchain", number, line)
                    elif OTHER_CLANG.search(line):
                        hit("other_clang", number, line)
                if "-ld" in line or "LD" in line or "--ld-path" in line or "LINKER" in line:
                    if OVERRIDE.search(line):
                        hit("override", number, line, 16 if focus else 8)
                if any(marker in line for marker in ("ld.", "lld", "LLD", "gold", "mold", "LLVM=1")) and ALT.search(line):
                    hit("alternate", number, line)
                if "Wrote:" in line and ".src.rpm" in line:
                    if match := SRPM_OUTPUT.search(line):
                        record["source_rpms_written"][match[1]] = number
                if focus and SELECT.search(line):
                    hit("selection", number, line, 48)
            expected = response.headers.get("Content-Length")
            if expected and int(expected) != record["bytes"]:
                record["status"] = "incomplete-length"
                return record
            record["status"] = "complete" if record["lines"] > 1 else "empty-log"
            record["sha256"] = digest.hexdigest()
    except (OSError, requests.RequestException, StreamError, ValueError) as exc:
        record["status"] = "http-error" if record["http"] not in {None, 200} else "read-error"
        record["error"] = str(exc)
    return record


def focus_jobs():
    return {PROBE.format(root=BASE, arch=arch, source=src) for arch in ("armv7l", "aarch64")
            for src in ("coreclr", "coreclr-diagnostics")}


def alternate_url(url):
    name = url.rsplit("/", 1)[-1].removesuffix(".buildlog.txt")
    return url.rsplit("/", 1)[0] + "/" + ALIASES[name] + ".buildlog.txt" if name in ALIASES else ""


def sweep():
    urls = {row["build_log_url"] for row, file in paths() if candidate(file) and row["build_log_url"]}
    urls.update(alternate_url(url) for url in list(urls) if alternate_url(url))
    focus = focus_jobs()
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    receipt = EVIDENCE / "log-review.jsonl"
    existing = {}
    if receipt.exists():
        with receipt.open(encoding="utf-8") as stream:
            for line in stream:
                result = json.loads(line)
                existing[result["url"]] = result["status"]
    ordered = sorted(focus) + sorted(urls - focus)
    jobs = [url for url in ordered if existing.get(url) not in {"complete", "http-error"}]
    def task(url):
        return check(url, url in focus)
    with receipt.open("a", encoding="utf-8", buffering=1) as stream, ThreadPoolExecutor(max_workers=4) as pool:
        for index, result in enumerate(pool.map(task, jobs), 1):
            stream.write(json.dumps(result, ensure_ascii=False) + "\n")
            if index <= 4 or index % 50 == 0:
                print(f"{index}/{len(jobs)} new logs scanned: {result['status']}", flush=True)


REMAINDER = {
    "no verified paired debuginfo": "Recover the exact paired debuginfo or expose the final link command.",
    "paired debuginfo lacks compiler idents": "Inspect the exact verbose final link command and its linker binary.",
    "paired debuginfo contains linker identification": "Resolve the visible linker evidence against the artifact and final link.",
    "no package build-log URL": "Recover the actual source RPM owner and its published architecture build log.",
    "published package log unavailable": "Retrieve the exact architecture build log from the build server.",
    "package log scan incomplete": "Read the complete exact package log and check linker controls.",
    "package log does not identify the shipped source RPM": "Locate the log for the exact source RPM version and architecture.",
    "explicit linker override logged": "Trace the override to the final link command for this ELF.",
    "alternative linker evidence logged": "Trace the alternative linker to the final link command for this ELF.",
    "no matching Clang or accelerator build-root version": "Recover the exact build-root install roster and replay its driver.",
    "paired debuginfo has compiler idents without Clang": "Identify which compiler driver performed the final link.",
}


def receipt_lines(result, kinds):
    return " || ".join(f"L{number} [{kind}] {line}" for kind in kinds
                       for number, line in result["evidence"].get(kind, []))


def classify_row(row, file, logs, excerpts):
    path = file["debug_path"]
    comment = file["debug_comments"]
    url = row["build_log_url"]
    result = logs.get(url, {})
    source_rpm = file["sourcerpm"]
    alias = logs.get(alternate_url(url), {}) if url else {}
    if result.get("status") != "complete" and alias.get("status") == "complete":
        if source_rpm in alias["source_rpms_written"]:
            result = alias
    status = result.get("status", "")
    counts = result.get("count", {})
    wrote = result.get("source_rpms_written", {}).get(source_rpm)
    compiler = [item["line"] for item in excerpts[result.get("url", url)] if item["kind"] == "cc_export"]
    meson = [item["line"] for item in excerpts[result.get("url", url)]
             if item["kind"] == "meson_linker" and "ld.bfd 2.43" in item["line"]]
    row.update(review_log_status=status, review_log_sha256=result.get("sha256", ""),
               review_log_lines=result.get("lines", ""), review_log_source_rpm_line=wrote or "",
               review_debug_rpm=file["debug_rpm"], review_debug_path=path, review_debug_comments=comment)
    if result.get("url"):
        row["build_log_url"] = result["url"]
    if result.get("evidence"):
        review_excerpt = receipt_lines(result, ("toolchain", "other_clang", "override", "alternate"))
        row["build_log_excerpt"] = review_excerpt or row["build_log_excerpt"]
    if not path:
        reason = "no verified paired debuginfo"
    elif not COMPILER.search(comment):
        reason = "paired debuginfo lacks compiler idents"
    elif LINKER.search(comment) or row["verdict"] != "NOT-LLD":
        reason = "paired debuginfo contains linker identification"
    elif not url:
        reason = "no package build-log URL"
    elif not status or status in {"http-error", "unexpected-response"}:
        reason = "published package log unavailable"
    elif status != "complete":
        reason = "package log scan incomplete"
    elif not wrote:
        reason = "package log does not identify the shipped source RPM"
    elif counts["override"] and row["source_package"] == "systemd" and len(meson) == 2 and not counts["alternate"]:
        reason = ""
        row["category"] = MESON
        row["assessment"] = ("Meson reports ld.bfd 2.43 for the C and C++ host compiler drivers. "
                             "The complete build log also includes LD=ld.")
        row["build_log_excerpt"] = " || ".join((row["build_log_excerpt"], *meson))
        row["closure_or_fix"] = ("Rebuild with the corrected Clang default and verify the Meson host linker, "
                                 "the reported LD setting and the ELF linker markers.")
    elif counts["override"]:
        reason = "explicit linker override logged"
    elif counts["alternate"]:
        reason = "alternative linker evidence logged"
    elif not counts["toolchain"]:
        reason = "no matching Clang or accelerator build-root version"
    elif not CLANG.search(comment) and not any("-clang" in line for line in compiler):
        reason = "paired debuginfo has compiler idents without Clang"
    else:
        reason = ""
        row["category"] = DEFAULT
        row["assessment"] = ("Inferred from verified compiler-only debuginfo, complete matching "
                             "source-RPM build log with the tested build-root toolchain, and zero explicit "
                             "linker controls or alternative linker selections found in that log.")
        if not CLANG.search(comment):
            row["build_log_excerpt"] = " || ".join((row["build_log_excerpt"], *compiler))
        row["closure_or_fix"] = ("Use a Base snapshot that contains the merged LLD-default LLVM spec, "
                                 "rebuild this source RPM, and verify the final linker and debuginfo marker.")
    row["undetermined_reason"] = reason
    if reason:
        row["closure_or_fix"] = REMAINDER[reason]


def write_csv(name, fields, data):
    with (OUT / name).open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fields)
        writer.writeheader()
        writer.writerows(data)


def source_name(srpm):
    return srpm.removesuffix(".src.rpm").rsplit("-", 2)[0] if srpm else ""


def tallies(counts):
    return "; ".join(f"{tag} ({count})" for tag, count in sorted(counts.items()))


def source_transitions(reviewed):
    calibration = ROOT / "calibration"
    current = defaultdict(Counter)
    old = defaultdict(Counter)
    reasons = defaultdict(Counter)
    projects = defaultdict(set)
    rpm_source = {}
    old_mapping_methods = Counter()
    old_snapshot = "tizen-unified-toolchain_20261120.082536"
    with gzip.open(calibration / "earlier-rpm-inventory.csv.gz", "rt", newline="") as stream:
        for item in csv.DictReader(stream):
            if item["kind"] == "packages" and item["source"]:
                rpm_source[item["url"]] = source_name(item["source"])
    for row in csv_rows("file-comparison.csv"):
        folder = row["image"]
        arch = "aarch64" if "aarch64" in folder else "armv7l"
        package = source_name(row["sourcerpm"]) or "(unattributed)"
        if row["project"] and row["sourcerpm"]:
            projects[row["project"]].add(package)
        group = (package, arch)
        current[group][row["verdict"]] += 1
        if row["verdict"] == "LLD":
            reasons[group][".NET Clang initialization selects LLD explicitly"] += 1
        elif item := reviewed.get(key(row)):
            if item["undetermined_reason"]:
                reason = "undetermined / " + item["undetermined_reason"]
            elif item["category"] == "build-system linker override" and row["verdict"] == "LLD-OTHER":
                reason = "Chromium toolchain LLD 22.0.0"
            else:
                reason = item["category"]
            reasons[group][reason] += 1
    with gzip.open(calibration / "earlier-evidence.csv.gz", "rt", newline="") as stream:
        for row in csv.DictReader(stream):
            if not row["sha256"] or row["snapshot"] != old_snapshot:
                continue
            package = rpm_source.get(row["runtime_rpm_url"])
            project = row["source"]
            if package:
                method = "exact archived RPM URL"
            elif len(projects[project]) == 1:
                package, = projects[project]
                method = "unique source RPM of matched project"
            elif project:
                package = project
                method = "historical project only"
            else:
                package = "(unattributed)"
                method = "unattributed"
            old_mapping_methods[method] += 1
            old[package, row["arch"]][row["evidence_class"]] += 1
    fields = ("package", "arch", "20261120_verdict", "current_verdict", "cause",
              "20261120_instances", "current_instances")
    transition = []
    for package, arch in sorted(old.keys() | current.keys()):
        previous, now = old[package, arch], current[package, arch]
        transition.append(dict(zip(fields, (
            package, arch, tallies(previous) or "not observed", tallies(now) or "not observed",
            tallies(reasons[package, arch]) or "no current observation", sum(previous.values()), sum(now.values()),
        ))))
    write_csv("source-package-transition.csv", fields, transition)
    return {"package_arch_rows": len(transition), "old_rpm_mapping": old_mapping_methods,
            "old_instances": sum(sum(bag.values()) for bag in old.values()),
            "current_instances": sum(sum(bag.values()) for bag in current.values())}


def classify():
    with (EVIDENCE / "log-review.jsonl").open(encoding="utf-8") as stream:
        logs = {record["url"]: record for record in map(json.loads, stream)}
    files = {key(row): row for row in csv_rows("combined/files.csv")}
    excerpts = defaultdict(list)
    for item in csv_rows("combined/buildlog-evidence.csv"):
        if item["kind"] in {"meson_linker", "cc_export"}:
            excerpts[item["log_url"]].append(item)
    extras = ("undetermined_reason", "review_log_status", "review_log_sha256",
              "review_log_lines", "review_log_source_rpm_line", "review_debug_rpm",
              "review_debug_path", "review_debug_comments")
    reviewed = {}
    groups = defaultdict(list)
    categories = Counter()
    remainder = Counter()
    original_undetermined = 0
    for row in csv_rows("exception-evidence.csv"):
        row.update(dict.fromkeys(extras, ""))
        if row["category"] == "undetermined":
            original_undetermined += 1
            classify_row(row, files[key(row)], logs, excerpts)
            if row["undetermined_reason"]:
                remainder[row["undetermined_reason"]] += 1
        reviewed[key(row)] = row
        groups[row["source_package"], row["arch"]].append(row)
        categories[row["category"]] += 1
    assert original_undetermined == 10259
    assert len(reviewed) == sum(categories.values()) == 11229
    assert categories[DEFAULT] + categories[MESON] + sum(remainder.values()) == original_undetermined
    file_fields = list(next(iter(reviewed.values())))
    write_csv("exception-evidence-reviewed.csv", file_fields, reviewed.values())
    fields = ("source_package", "arch", "verdict_counts", "cause_counts",
              "undetermined_reasons", "closure_or_fix")
    group_rows = [
        dict(zip(fields, (package, arch, tallies(Counter(row["verdict"] for row in records)),
                          tallies(Counter(row["category"] for row in records)),
                          tallies(Counter(row["undetermined_reason"] for row in records if row["undetermined_reason"])),
                          " || ".join(dict.fromkeys(row["closure_or_fix"] for row in records)))))
        for (package, arch), records in sorted(groups.items())
    ]
    write_csv("exception-packages-reviewed.csv", fields, group_rows)
    totals = {
        "reviewed_original_undetermined": original_undetermined,
        "all_exception_instances": len(reviewed),
        "exception_package_arch_groups": len(groups),
        "causes": categories, "remaining_undetermined": remainder,
        "log_status": Counter(result["status"] for result in logs.values()),
        "transitions": source_transitions(reviewed),
    }
    assert totals["transitions"]["old_instances"] == 10875, totals["transitions"]
    assert totals["transitions"]["current_instances"] == len(files) == 11273
    (EVIDENCE / "summary.json").write_text(json.dumps(totals, indent=2, sort_keys=True) + "\n")
    print(json.dumps(totals, indent=2, sort_keys=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--classify", action="store_true", help="Generate review tables from saved log receipts.")
    args = parser.parse_args()
    if args.classify:
        classify()
    else:
        sweep()
