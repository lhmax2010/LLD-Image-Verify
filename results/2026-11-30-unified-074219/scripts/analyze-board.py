#!/usr/bin/env python3
"""Join read-only Raspberry Pi captures to the verified snapshot inventory."""

import csv
import json
import os
import re
from collections import Counter, defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BOARD = ROOT / "board"
HEADED = "tizen-headed-armv7l"
BOOT = "tizen-boot-armv7l-rpi"
PROFILES = (HEADED, BOOT)
LIVE = {"rootfs", "system-data", "hal", "modules"}
SHA256 = re.compile(r"^[0-9a-f]{64}$")
ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
STATS = {}


def lines(path):
    return path.read_text(encoding="utf-8", errors="replace").splitlines()


def rows(path):
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def output(name, fields, records):
    with (BOARD / name).open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(fields.split())
        writer.writerows(records)


def unescape(value):
    chars = {"t": "\t", "n": "\n", "r": "\r", "\\": "\\"}
    return re.sub(r"\\([tnr\\])", lambda match: chars[match[1]], value)


def sections(path):
    records = {}
    name = None
    for line in lines(path):
        if line.startswith("SECTION\t"):
            assert name is None, (path, name)
            name = line.split("\t")[1]
            body = []
        elif line.startswith("SECTION_END\t"):
            _, end, code = line.split("\t")
            assert end == name, (path, end, name)
            records[name] = (int(code), body)
            name = None
        elif name is not None:
            body.append(line)
    assert name is None, (path, name)
    return records


def parse_elfs():
    elfs = {}
    errors = []
    for line in lines(BOARD / "elf-scan.tsv"):
        kind, *fields = line.split("\t")
        if kind == "ELF":
            digest, raw_path = fields
            path = unescape(raw_path)
            assert path not in elfs and SHA256.fullmatch(digest), line
            elfs[path] = digest
        elif kind in {"FIND_ERROR", "UNREADABLE", "HASH_ERROR"}:
            errors.append((kind, unescape(fields[0])))
        elif kind == "ELF_COUNTS":
            tried, found, unreadable, hash_errors = map(int, fields)
        elif kind == "BOARD_ELF_END":
            scan_status = int(fields[0])
        elif kind != "BOARD_ELF_V1":
            raise ValueError(line)
    assert found == len(elfs)
    assert unreadable == sum(kind == "UNREADABLE" for kind, _ in errors)
    assert hash_errors == sum(kind == "HASH_ERROR" for kind, _ in errors)
    output("elf-access.csv", "kind detail", errors)
    STATS["scan"] = {
        "regular_paths_examined": tried, "readable_elf_paths": found,
        "unreadable_regular_paths": unreadable, "sha256_errors": hash_errors,
        "find_error_rows": sum(kind == "FIND_ERROR" for kind, _ in errors),
        "pipeline_exit": scan_status,
    }
    access = lines(BOARD / "find-access.txt")
    STATS["scan"]["separate_find_exit"] = int(access[-1].partition("=")[2])
    STATS["scan"]["separate_find_access_denials"] = sum(
        line.endswith(": Permission denied") for line in access[:-1])
    return elfs, {path for kind, path in errors if kind == "UNREADABLE"}


def package_comparison():
    board = defaultdict(set)
    for line in lines(BOARD / "rpm.tsv"):
        name, _epoch, version, release, arch, _source_rpm = line.split("\t")
        board[(name, arch)].add(f"{version}-{release}")
    expected = {}
    for profile in PROFILES:
        packages = defaultdict(set)
        for line in lines(ROOT / "evidence" / "new" / profile / "packages"):
            nevra, version_release, *_ = line.split()
            name, arch = nevra.rsplit(".", 1)
            packages[(name, arch)].add(version_release)
        expected[profile] = packages
    union = defaultdict(set)
    for packages in expected.values():
        for key, versions in packages.items():
            union[key].update(versions)
    records = []
    STATS["rpm"] = {}
    for label, packages in {**expected, "headed-and-boot-union": union}.items():
        statuses = Counter()
        for name, arch in sorted(board.keys() | packages.keys()):
            observed, published = board.get((name, arch), set()), packages.get((name, arch), set())
            if not observed:
                status = "image-only"
            elif not published:
                status = "board-only"
            elif observed & published:
                status = "matched" if observed <= published else "partially-matched"
            else:
                status = "different"
            statuses[status] += 1
            records.append((label, name, arch, "|".join(sorted(observed)),
                            "|".join(sorted(published)), status))
        STATS["rpm"][label] = {"board_name_arch": len(board), "image_name_arch": len(packages),
                               "status": dict(statuses)}
    output("rpm-comparison.csv", "comparison name arch board_version_release image_version_release status", records)


def compare_elfs(elfs, unreadable, images, canonical):
    records = []
    STATS["elf"] = {}
    for scope, population in (
        ("all-published-exact-path", images),
        ("all-published-verified-aliases", images),
        ("live-partitions-verified-aliases", [row for row in images if row["partition"] in LIVE]),
    ):
        path_key = (lambda path: path) if scope.endswith("exact-path") else canonical
        published = defaultdict(list)
        visible = defaultdict(dict)
        for row in population:
            published[path_key(row["path"])].append(row)
        for path, digest in elfs.items():
            visible[path_key(path)][path] = digest
        board_count, image_count = Counter(), Counter()
        for path, digest in sorted(elfs.items()):
            key = path_key(path)
            candidates = published[key]
            status = "board-only"
            if candidates:
                status = "matched" if any(row["sha256"] == digest for row in candidates) else "different"
            board_count[status] += 1
            records.append((scope, "board", status, key, path, digest, "", "", "", "", "", ""))
        for row in population:
            key = path_key(row["path"])
            candidates = visible[key]
            status = "image-only"
            if candidates:
                status = "matched" if row["sha256"] in candidates.values() else "different"
            image_count[status] += 1
            records.append((scope, "image", status, key, "|".join(sorted(candidates)),
                            "|".join(candidates[path] for path in sorted(candidates)), row["profile"],
                            row["partition"], row["path"], row["sha256"], row["verdict"],
                            "unreadable on board" if key in unreadable else ""))
        STATS["elf"][scope] = {"board_paths": len(elfs), "image_instances": len(population),
                               "board": dict(board_count), "image": dict(image_count)}
    output("elf-comparison.csv",
           "scope side status comparison_path board_path board_sha256 image partition image_path image_sha256 verdict visibility",
           records)


def modules(core, images, elfs, canonical):
    def module_name(path):
        return Path(path).name.split(".ko", 1)[0].replace("-", "_")

    by_name = defaultdict(list)
    for row in images:
        if row["profile"] == BOOT and row["partition"] == "modules" and row["verdict"] == "RELOCATABLE":
            by_name[module_name(row["path"])].append(row)
    kbuild = {row["path"]: row for row in rows(ROOT / "out" / "exception-evidence.csv")
              if row["image"] == BOOT and row["category"] == "kernel Kbuild"}
    records, counts = [], Counter()
    for line in core["modules"][1]:
        name = line.split()[0].replace("-", "_")
        choices = by_name[name]
        exact = [row for row in choices if elfs.get(canonical(row["path"])) == row["sha256"]]
        candidates = exact or choices
        status = "path-and-sha256" if exact else "name-only" if choices else "no-archived-candidate"
        counts[status] += 1
        for row in candidates or [{}]:
            path = row.get("path", "")
            local = canonical(path) if path else ""
            evidence = kbuild.get(path, {})
            records.append((name, status, line, local, elfs.get(local, ""), path, row.get("sha256", ""),
                            row.get("rpm", ""), row.get("sourcerpm", ""), row.get("verdict", ""),
                            evidence.get("build_log_url", ""), evidence.get("build_log_excerpt", "")))
    output("loaded-modules.csv",
           "module match proc_modules_entry board_path board_sha256 image_path image_sha256 rpm sourcerpm static_verdict build_log_url build_log_excerpt",
           records)
    STATS["modules"] = {"loaded": len(core["modules"][1]), "archived_modules": sum(map(len, by_name.values())),
                        "match": dict(counts), "exact_with_kbuild_log": sum(
                            record[1] == "path-and-sha256" and bool(record[-1]) for record in records)}


def runtime(process, images, canonical):
    def identity(device, inode):
        return (*[int(part, 16) for part in device.split(":")], int(inode))

    pid_names, samples, maps, exes, coverage = {}, {}, [], [], defaultdict(dict)
    collector = ""
    map_errors = []
    for line in process["processes"][1]:
        kind, *fields = line.split("\t")
        if kind == "COLLECTOR":
            collector = fields[0]
        elif kind == "PID":
            pid_names[fields[0]] = unescape(fields[1])
        elif kind == "STAT":
            file_type, raw_stat, digest, path = fields
            device, inode, *_ = map(int, raw_stat.split())
            samples[unescape(path)] = ((os.major(device), os.minor(device), inode), file_type, digest)
        elif kind == "MAP":
            pid, device, inode, _flags, _offset, path = fields
            maps.append((pid, identity(device, inode), unescape(path)))
            coverage[pid]["file_segments"] = coverage[pid].get("file_segments", 0) + 1
        elif kind == "EXE":
            exes.append((fields[0], unescape(fields[1])))
            coverage[fields[0]]["exe"] = "read"
        elif kind in {"MAPS_READ", "MAPS_FAIL", "EXE_FAIL"}:
            coverage[fields[0]]["exe" if kind == "EXE_FAIL" else "maps"] = fields[1] if len(fields) > 1 else "read"
        elif kind.startswith("/usr/bin/bash:") and "/maps:" in kind:
            map_errors.append(kind)
        elif kind != "STAT_FAIL":
            raise ValueError(line)
    output("process-visibility.csv", "pid comm is_collector exe maps matched_file_segments",
           ((pid, name, pid == collector, coverage[pid].get("exe", ""),
             coverage[pid].get("maps", ""), coverage[pid].get("file_segments", 0))
            for pid, name in sorted(pid_names.items(), key=lambda item: int(item[0]))))
    references = defaultdict(set)
    for pid, key, path in maps:
        references[key].add((pid, path, "maps"))
    for pid, path in exes:
        key = samples[path][0] if path in samples else ("", "", path)
        references[key].add((pid, path, "exe"))
    static = defaultdict(list)
    for row in images:
        if row["partition"] in LIVE:
            static[(canonical(row["path"]), row["sha256"])].append(row)
    records, counts, noncollector = [], Counter(), Counter()
    for key, uses in references.items():
        paths = sorted({path for _, path, _ in uses})
        known = [(path, samples[path]) for path in paths if path in samples and samples[path][0] == key]
        observed = {sample[1] for _, sample in known}
        hashes = {sample[2] for _, sample in known if SHA256.fullmatch(sample[2])}
        image_matches = [row for path, sample in known for row in static.get((canonical(path), sample[2]), ())]
        verdicts = {row["verdict"] for row in image_matches}
        if len(verdicts) == 1 and len(hashes) == 1:
            verdict = next(iter(verdicts))
            reason = "current board inode and SHA256 match published ELF"
        elif observed == {"NON_ELF"} and not any(origin == "exe" for _, _, origin in uses):
            verdict, reason = "NON-ELF", "mapped file header differs from ELF magic"
        elif "ELF" in observed or any(origin == "exe" for _, _, origin in uses):
            verdict, reason = "UNVERIFIED-ELF", "missing, conflicting or unmatched board SHA256 and image evidence"
        else:
            verdict, reason = "UNRESOLVED-MAPPING", "file type unknown or current path inode differs"
        owners = {row["rpm"] for row in image_matches if row["rpm"]}
        source_rpms = {row["sourcerpm"] for row in image_matches if row["sourcerpm"]}
        pids = sorted({pid for pid, _, _ in uses}, key=int)
        is_collector_only = pids == [collector]
        counts[verdict] += 1
        if not is_collector_only:
            noncollector[verdict] += 1
        records.append((":".join(map(str, key)), "|".join(paths), "|".join(sorted(hashes)),
                        verdict, "|".join(sorted(owners)), "|".join(sorted(source_rpms)),
                        "|".join(f"{pid}/{pid_names[pid]}" for pid in pids), is_collector_only, reason))
    records.sort(key=lambda record: record[1])
    fields = "device_and_inode paths board_sha256 verdict rpm sourcerpm pid_and_comm collector_only evidence"
    output("runtime-objects.csv", fields, records)
    output("runtime-outside-lld.csv", fields,
           (record for record in records if record[3] not in {"LLD", "NON-ELF"}))
    STATS["runtime"] = {
        "enumerated_pids": len(pid_names), "collector_pid": collector, "exe_read_pids": len(exes),
        "maps_opened_pids": sum(item.get("maps") == "read" for item in coverage.values()),
        "maps_with_file_segments_pids": len({pid for pid, _, _ in maps}),
        "file_backed_segments": len(maps), "unique_observed_file_objects": len(records),
        "map_access_messages": map_errors,
        "observed_verdicts": dict(counts), "noncollector_verdicts": dict(noncollector),
    }


PATTERNS = ("symbol lookup error", "version " + chr(96), "relocation", "cannot open shared object",
            "module verification", "Unknown symbol")


def smoke(core):
    records, severity_counts, keyword_counts = [], Counter(), Counter()
    for source in ("failed-units", "journal-errors", "kernel-log"):
        status, raw = core[source]
        for line_number, colored in enumerate(raw, 1):
            line = ANSI.sub("", colored)
            priority = re.match(r"^<([0-9]+)>", line) if source == "kernel-log" else None
            severity = int(priority[1]) % 8 if priority else None
            hits = [key for key in PATTERNS if key.casefold() in line.casefold()]
            keyword_counts.update(hits)
            if severity is not None:
                severity_counts[severity] += 1
            if status == 0 and (source != "kernel-log" or (severity is not None and severity <= 3) or hits):
                assessment = "Review the source message and the component it names"
                if "brcmf_sdio_htclk: HT Avail timeout" in line:
                    assessment = "Broadcom SDIO clock readiness timeout during device initialization"
                records.append((source, line_number, "" if severity is None else severity,
                                "|".join(hits), line, assessment))
    output("smoke-lines.csv", "source section_line kernel_severity keyword_hits exact_line_without_color assessment", records)
    STATS["smoke"] = {
        "failed_units_status": core["failed-units"][0], "failed_units_rows": len(core["failed-units"][1]),
        "journal_status": core["journal-errors"][0], "kernel_log_status": core["kernel-log"][0],
        "kernel_prioritized_records": sum(severity_counts.values()),
        "kernel_err_or_higher": sum(count for sev, count in severity_counts.items() if sev <= 3),
        "keyword_hits": {key: keyword_counts[key] for key in PATTERNS},
    }


def main():
    identity_text = (BOARD / "identity.txt").read_text(encoding="utf-8")
    assert "BUILD_ID=tizen-unified-toolchain_20261130.074219_tizen-headed-armv7l" in identity_text
    core = sections(BOARD / "runtime-core.txt")
    process = sections(BOARD / "runtime-processes.txt")
    assert core["boot-id-start"] == process["boot-id-end"] and core["boot-id-start"][0] == 0
    assert lines(BOARD / "runtime-processes.txt")[-1] == "BOARD_RUNTIME_END"
    assert core["modules"][0] == process["processes"][0] == 0
    aliases = [line.split("\t")[1:] for line in core["mounts"][1] if line.startswith("PATH\t")]
    aliases = sorted(((source, target) for source, target in aliases if source != target and target),
                     key=lambda item: len(item[0]), reverse=True)

    def canonical(path):
        for source, target in aliases:
            if path == source or path.startswith(f"{source}/"):
                return target + path[len(source):]
        return path

    images = [dict(row, profile=profile) for profile in PROFILES
              for row in rows(ROOT / "out" / profile / "files.csv")]
    elfs, unreadable = parse_elfs()
    STATS["boot_id"] = core["boot-id-start"][1][0]
    STATS["aliases"] = dict(aliases)
    package_comparison()
    compare_elfs(elfs, unreadable, images, canonical)
    modules(core, images, elfs, canonical)
    runtime(process, images, canonical)
    smoke(core)
    (BOARD / "summary.json").write_text(json.dumps(STATS, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
