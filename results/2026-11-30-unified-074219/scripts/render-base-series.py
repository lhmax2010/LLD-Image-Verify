#!/usr/bin/env python3
"""Insert the Base series and the shipped GNU Build ID census into REPORT.md."""

import csv
from pathlib import Path
import json
import re


ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "evidence/base-series"
PROFILES = ("tizen-headed-armv7l", "tizen-headed-aarch64", "tizen-headless-armv7l",
            "tizen-headless-aarch64", "tizen-boot-armv7l-rpi", "tizen-boot-aarch64-rpi")


def table():
    catalog = json.loads((EVIDENCE / "catalog.json").read_text())
    probes = json.loads((EVIDENCE / "armv7l-driver-results.json").read_text())
    assert probes["20261130.133648"][0]["linker"] == "ld.lld"
    assert probes["20261127.122133"][0]["linker"] == "ld.lld"
    assert "/ld.lld\"" in (EVIDENCE / "archived-20261119-armv7l/clang-default.txt").read_text()

    fields = ("snapshot", "llvm_vcs", "manifest_llvm_vcs", "llvm_version", "rpm_release", "spec_passes_clang_default_linker",
              "logged_cmake_value", "armv7l_default", "driver_evidence", "rpm_metadata")
    result = []
    lines = ["| Base snapshot | ARMv7l LLVM VCS | RPM version-release | Spec passes LLD default | ARMv7l Clang default |",
             "| --- | --- | --- | --- | --- |"]
    for row in catalog:
        snapshot = row["snapshot"]
        llvm = row["llvm"]
        rev = llvm["vcs"].rsplit("#", 1)[-1]
        spec = row["spec"]
        assert spec["status"] == 200 and len(rev) == 40
        enables_lld = bool(spec.get("default_linker_lines"))
        cmake = row.get("cmake_default_linker")
        release = llvm["version"] + "-" + llvm["release"]
        if not row.get("archived_only"):
            assert row["clang"]["vcs"] == llvm["vcs"]
            assert "lld" in (cmake or []) or not enables_lld
        if snapshot in probes:
            linker = probes[snapshot][0]["linker"]
            proof = f"evidence/base-series/{snapshot}-armv7l-driver.txt"
        elif snapshot == "20261119.042539":
            linker = "ld.lld"
            proof = "evidence/base-series/archived-20261119-armv7l/clang-default.txt"
        elif snapshot == "20261127.134540":
            linker = "ld.bfd via ld"
            proof = "evidence/base-driver/armv7l-driver.txt"
        else:
            linker = "ld.lld expected" if enables_lld else "ld.bfd expected"
            proof = ""
        label = f"[{linker} probed]({proof})" if proof else linker
        spec_label = f"[{'Yes' if enables_lld else 'No'}](evidence/base-series/llvm-{rev}.spec)"
        if cmake is not None:
            spec_label += f", [log {'lld' if cmake else 'unset'}](evidence/base-series/{snapshot}-llvm-log.txt)"
        vlink = f"[§{rev[:12]}§](evidence/base-series/llvm-{rev}.spec)"
        lines.append(f"| {snapshot} | {vlink} | {release} | {spec_label} | {label} |")
        result.append((snapshot, rev, row.get("manifest_llvm", ""), llvm["version"], llvm["release"],
                       "yes" if enables_lld else "no",
                       "+".join(cmake) or "unset" if cmake is not None else "not available",
                       linker, proof, row.get("primary", llvm["url"])))
    with (EVIDENCE / "base-llvm-by-snapshot.csv").open("w", newline="") as stream:
        csv.writer(stream).writerows([fields, *result])
    return lines


def census():
    rows = []
    for profile in PROFILES:
        with (ROOT / "out" / profile / "files.csv").open(newline="") as stream:
            entries = list(csv.DictReader(stream))
        rows.append((profile, sum(not row["build_id"] for row in entries), len(entries)))
    rows.append(("Combined", sum(item[1] for item in rows), sum(item[2] for item in rows)))
    fields = ("image", "missing_gnu_build_id", "scanned_elf_instances", "share_percent")
    with (EVIDENCE / "shipped-build-id-counts.csv").open("w", newline="") as stream:
        csv.writer(stream).writerows([fields, *((img, missing, total, f"{100 * missing / total:.2f}")
                                             for img, missing, total in rows)])
    lines = ["| Image | Shipped ELF instances without a GNU Build ID | Share |", "| --- | ---: | ---: |"]
    lines.extend(f"| {img} | {missing:,} / {total:,} | {100 * missing / total:.2f}% |"
                 for img, missing, total in rows)
    return lines


def main():
    values = table()
    text = [
        "<!-- BASE-SERIES-BEGIN -->",
        "## Base LLVM revision by snapshot",
        "",
        "The table covers the 18 distinct downloadable Base snapshot IDs in the publication and RBS indexes "
        "within the requested interval, plus two retired snapshots from the archived RPM inventory. "
        "The Release is the published ARMv7l RPM release. An expected driver result is inferred from "
        "the exact spec and available ARMv7l CMake log. The four linked probe rows record actual driver output. "
        "[Publication index](evidence/base-series/snapshots-index.html) · "
        "[RBS index](evidence/base-series/RBS-index.html) · "
        "[Full revisions and package metadata](evidence/base-series/base-llvm-by-snapshot.csv)",
        "",
        *values,
        "",
        "The §20261130.105913§ manifest names §61ef5d31…§, while its published Clang and LLVM RPM metadata "
        "both name §660f674c…§ and the ARMv7l build log passes §CLANG_DEFAULT_LINKER=lld§. "
        "The table uses the RPM VCS and preserves the manifest revision in the CSV. "
        "[Manifest](evidence/base-series/20261130.105913-manifest.xml) · "
        "[RPM metadata receipt](evidence/base-series/catalog.json) · "
        "[ARMv7l LLVM log](evidence/base-series/20261130.105913-llvm-log.txt)",
        "",
        "Gerrit 362074 was merged into §tizen_base§ on **2026-11-19 at 04:14:00 UTC**. "
        "Base §20261127.134540§ carries the November 27 13:45:40 snapshot ID. Its published ARMv7l "
        "log records the actual §llvm.spec§ build start at **2026-11-28 04:58:13 UTC**, and the "
        "RPM write 6,985 seconds later. Its manifest pinned §61ef5d31…§, so the earlier Gerrit merge "
        "did not enter this build. [Gerrit merge event](evidence/base-series/gerrit-362074-merge.json) · "
        "[Published ARMv7l build clock](evidence/base-series/20261127.134540-llvm-log.txt)",
        "",
        "**Next Unified Base reference.** Use the published §tizen-base-toolchain_20261127.122133§ "
        "for the next LLD-default comparison. Its native ARMv7l Clang selects the matching §ld.lld§, "
        "and the manifest includes the elfutils and libtirpc compatibility revisions and split ICU data. "
        "Before counting rebuilt Unified packages, check that their actual accelerator driver also selects "
        "LLD and run the DBus positive control below. The newest RBS snapshot §20261130.133648§ likewise "
        "selects native LLD, but its x86_64 failure directory lists elfutils, libtirpc, keyutils, ncurses "
        "and zlib. To use that LLVM revision, rebuild Base with the affected recipes fixed and verify successful "
        "package output before starting Unified. [122133 manifest](evidence/base-series/20261127.122133-manifest.xml) · "
        "[122133 ARMv7l driver probe](evidence/base-series/20261127.122133-armv7l-driver.txt) · "
        "[133648 x86_64 failure index](evidence/base-series/20261130.133648-x86_64-failed-index.html)",
        "",
        "### Shipped ELF files without a GNU Build ID",
        "",
        *census(),
        "",
        "Counts are per shipped ELF observation in scanned partitions. To have this Clang toolchain "
        "request a GNU Build ID by default, configure LLVM's Clang build with §-DENABLE_LINKER_BUILD_ID=ON§. "
        "A recipe can request one with §-Wl,--build-id§ in §LDFLAGS§. Verify the rebuilt file with §readelf -n§. "
        "The Build ID does not identify the linker. "
        "[Clang's CMake setting](https://github.com/llvm/llvm-project/blob/llvmorg-22.1.8/clang/CMakeLists.txt) · "
        "[Per-image counts](evidence/base-series/shipped-build-id-counts.csv)",
        "<!-- BASE-SERIES-END -->",
    ]
    block = "\n".join(text).replace("§", chr(96))
    report = ROOT / "REPORT.md"
    current = report.read_text()
    if "<!-- BASE-SERIES-BEGIN -->" in current:
        current = re.sub(r"<!-- BASE-SERIES-BEGIN -->.*?<!-- BASE-SERIES-END -->", lambda *_: block,
                         current, flags=re.S)
    else:
        current = current.replace("## Inputs and verification method", block + "\n\n## Inputs and verification method", 1)
    report.write_text(current)


if __name__ == "__main__":
    main()
