#!/usr/bin/env python3
"""Tie each outside/unknown ELF to observed current build-log and recipe evidence."""

from collections import Counter, defaultdict
import csv
from functools import lru_cache
import json
from pathlib import Path
import re

RUN = Path(__file__).resolve().parents[1]
OUT = RUN / "out"
EVIDENCE = RUN / "evidence"


def read_table(path):
    with path.open() as source:
        return list(csv.DictReader(source))


def package_name(source):
    return re.sub(r"-[^-]+-[^-]+\.src\.rpm$", "", source)


combined = OUT / "combined/buildlog-evidence.csv"
logs = defaultdict(list)
log_tables = ([combined] if combined.exists() else []) + sorted(OUT.glob("tizen-*/buildlog-evidence.csv"))
seen = set()
for table in log_tables:
    for row in read_table(table):
        release = row["log_url"].split("/builddata/", 1)[0].rsplit("/", 1)[-1]
        key = tuple(row.values())
        if key not in seen:
            seen.add(key)
            logs[release, row["source_package"], row["arch"]].append(row)

spec_root = EVIDENCE / "specs"
receipts = spec_root / "receipts.json"
recipes = {(row["repo"], row["sourcerpm"]): row for row in json.loads(receipts.read_text())} if receipts.exists() else {}
link_patterns = {
    "force_gcc": r"(?:^|\s)%\s*(?:global|define)\s+_toolchain(?:_override)?\s+gcc\b|(?:^|\s)(?:export\s+)?(?:CC|CXX)=\S*(?:gcc|g\+\+)(?=\s|$|[\x27\x22])",
    "linker_override": r"-fuse-ld=(?:gold|bfd)\b|--ld-path=\S*/(?:ld\.bfd|ld\.gold)\b|\b(?:use_lld|is_clang)\s*=\s*false\b|\b(?:CMAKE_LINKER|LD)=\S*ld\.(?:bfd|gold)\b",
    "fortran": r"\bgfortran\b",
    "rust": r"%(?:rustc_|cargo)|\brustc\b",
    "kbuild": r"\bLLVM=1\b|\bLD=\S*ld\.lld\b",
}
compiled = {kind: re.compile(pattern, re.I) for kind, pattern in link_patterns.items()}


@lru_cache(maxsize=None)
def review_recipe(filename):
    if not filename:
        return ()
    spec = (spec_root / filename).read_text(errors="replace")
    return tuple(f"L{number}: {line.strip()}" for number, line in enumerate(spec.splitlines(), 1)
                 if not line.lstrip().startswith("#") and any(rx.search(line) for rx in compiled.values()))


@lru_cache(maxsize=None)
def review_log(repo, source, arch):
    package_logs = logs[repo, source, arch]
    candidates = [log for log in package_logs if log["kind"] not in {"none", "missing", "error"}]
    return package_logs, candidates, "\n".join(log["line"] for log in candidates)

modules = {}
for arch in ("armv7l", "aarch64"):
    path = EVIDENCE / "targeted-logs" / f"unified-{arch}-linux-rpi.txt"
    if path.is_file():
        lines = path.read_text().splitlines()
        llvm = next((line for line in lines if re.search(r"\+ (?:export )?LLVM=1\b", line)), "")
        if llvm:
            modules[arch, "rpi4-linux-kernel"] = (lines[0], llvm, {
                re.search(r"LD \[M\]\s+(\S+\.ko)", line).group(1): line
                for line in lines if re.search(r"LD \[M\]\s+(\S+\.ko)", line)
            })
    path = EVIDENCE / "targeted-logs" / f"unified-{arch}-linux-tizen-modules.txt"
    if path.is_file():
        lines = path.read_text().splitlines()
        start = next((i for i, line in enumerate(lines) if re.search(
            r"\+ make -C kernel KERNELDIR=/\S*/kernel-devel-arm(?:64)?-rpi4$", line)), None)
        if start is not None:
            llvm = next((line for line in reversed(lines[:start]) if " + export LLVM=1" in line), "")
            end = next(i for i in range(start + 1, len(lines)) if " + make -C kernel modules_install " in lines[i])
            if llvm:
                modules[arch, "linux-tizen-modules"] = (lines[0], f"{llvm} || {lines[start]}", {
                    re.search(r"LD \[M\]\s+\S+/kernel/(\S+\.ko)", line).group(1): line
                    for line in lines[start:end] if re.search(r"LD \[M\]\s+\S+/kernel/(\S+\.ko)", line)
                })

records = []
for row in read_table(OUT / "file-exceptions.csv"):
    arch = "aarch64" if "aarch64" in row["image"] else "armv7l"
    source = package_name(row["sourcerpm"])
    package_logs, candidates, relevant = review_log(row["repo"], source, arch)
    recipe = recipes.get((row["repo"], row["sourcerpm"]), {})
    recipe_lines = review_recipe(recipe.get("spec", ""))
    recipe_text = "\n".join(recipe_lines)
    source_recipe_matches = recipe.get("matching_commit", False)
    verdict = row["verdict"]
    justification = row["evidence"]
    category = "undetermined"
    historical = ""
    if row.get("old_sha256") and row["sha256"] == row["old_sha256"] and row.get("old_class") in {
        "lld-confirmed", "gnu-ld-confirmed", "other-linker-confirmed", "not-linked-by-our-toolchain",
    }:
        historical = f"Exact historical ELF SHA256. {row['old_class']}. {row['old_evidence_reference']}"
    next_check = "Recover the exact runtime RPM and matching debuginfo, or record the verbose final link for this path before stripping."
    module = re.sub(r"\.(?:xz|gz|zst)$", "", row["path"])
    kernel_url, kernel_llvm, kernel_modules = modules.get((arch, source), ("", "", {}))
    evidence_url = package_logs[0]["log_url"] if package_logs else ""
    excerpt = " || ".join(dict.fromkeys(log["line"] for log in candidates[:18]))
    linked_modules = [(module_path, line) for module_path, line in kernel_modules.items()
                      if module.endswith("/" + module_path)]
    if row.get("exact_srpm_byte_match"):
        category = "prebuilt"
        justification = "Exact published image SHA256 equals an archived, hashed SRPM member; see srpm-byte-matches.csv."
        next_check = "Retain separately, or obtain the vendor source and rebuild if policy requires this payload to use Tizen LLD."
    elif verdict == "RELOCATABLE" and row["image"].startswith("tizen-boot-") and row["image"].endswith("-rpi") and len(linked_modules) == 1:
        category = "kernel Kbuild"
        module_path, line = linked_modules[0]
        justification = f"ET_REL. The current kernel recipe log exports LLVM=1 and shows LD [M] for {module_path} at {line.split()[0]}."
        evidence_url = kernel_url
        excerpt = " || ".join((kernel_llvm, line))
        next_check = "Keep the module out of the executable/DSO marker test and corroborate its loading on the matching board."
    elif verdict == "GOLD" or (verdict == "NOT-LLD" and compiled["linker_override"].search(relevant)):
        category = "build-system linker override"
        justification = "ELF gold note or current build-log linker override. See the retained numbered command."
        next_check = "Change the affected final-link configuration to the target Clang/LLD pair and compare exports and runtime behavior."
    elif verdict == "GO-LINKER":
        justification = "The supplied tool assigns GO-LINKER from the shipped Go build ID note. Verify the final link mode for this target."
        next_check = "If required, evaluate external-link mode for this target and verify the resulting ABI and runtime."
    elif verdict == "LLD-OTHER" and "chromium.googlesource.com/" in row["linker"]:
        category = "build-system linker override"
        justification = "Verified LLD marker embeds Chromium's LLVM repository and revision."
        next_check = "Keep vendor LLD and Tizen LLD counts separate; any switch requires Chromium GN toolchain and runtime validation."
    elif verdict == "LLD-OTHER" and (
            re.search(r"rust|/checkout/(?:src/)?(?:llvm-project|rust)", row["linker"], re.I)
            or (source == "rust" or source.startswith("rust-"))
            or any(log["kind"] == "rustc_linker" for log in candidates)):
        category = "Rust"
        justification = "Alternate LLD marker and Rust linker or toolchain evidence."
        next_check = "Capture rustc target linker flavor and path, then test the explicit Tizen LLD path with the exact same target flags."
    elif verdict == "NOT-LLD" and source_recipe_matches and compiled["force_gcc"].search(recipe_text) and (
            compiled["force_gcc"].search(relevant) or any(log["kind"] == "gcc_link" for log in candidates)):
        category = "recipe forces GCC"
        justification = "Published recipe selects GCC and the current build log confirms GCC selection or a GCC link command."
        next_check = "Test Clang for the affected C/C++ target, or retain the needed GCC frontend and validate its link with explicit LLD."
    elif verdict == "NOT-LLD" and source_recipe_matches and compiled["rust"].search(recipe_text) and (
            any(log["kind"] == "rustc_linker" for log in candidates) or source.startswith("rust-")):
        category = "Rust"
        justification = "Rust recipe and current Rust link evidence; compiler-only ELF signal does not identify the executable linker."
        next_check = "Capture the executed rustc linker with the exact target and re-run with a separate controlled Tizen LLD selection."
    elif verdict == "OTHER" and "MetaWare" in row["linker"]:
        justification = "Explicit MetaWare linker marker. No verified source-RPM member match for this file."
        next_check = "Acquire the exact source RPM and match the firmware member hash, or document a vendor provenance receipt."
    elif verdict == "UNKNOWN" and source == "toybox":
        focused = EVIDENCE / "targeted-logs" / f"base-{arch}-toybox.txt"
        if focused.is_file():
            lines = focused.read_text().splitlines()
            evidence_url = lines[0]
            excerpt = " || ".join(lines[2:])
            justification = "Current Base recipe log shows Clang selection and pre-stripped applets. The missing linker marker and the different build-root Clang release leave the exact linker open."
            next_check = "Build the exact Toybox source recipe in its logged build root, record the final command from scripts/make.sh and inspect the executable before it is stripped."
    elif verdict == "RELOCATABLE":
        next_check = "Match the module/object path and hash to an RPM, then capture its verbose ld -r or Kbuild link command."
    elif verdict == "NOT-LLD" and any(
            log["kind"] == "meson_linker" and re.search(r"ld\.bfd|GNU ld", log["line"], re.I)
            for log in candidates):
        justification = "Meson selected GNU ld.bfd for this build. The log does not show an override or the final link of this file."
        next_check = "Pin the project Clang/LLD defaults and repeat the target-specific verbose link and ELF check."
    elif (verdict == "NOT-LLD" and "unified-toolchain" in row["repo"]
          and any(log["kind"] == "cc_export" and "-clang" in log["line"] for log in candidates)
          and re.search(r"\b(?:clang-22\.1\.8-1\.7|clang-accel-x86_64-\S+-0\.4-1\.2)\b", relevant)):
        justification = "The current build log selects the probed Clang release. Its driver defaults to GNU ld.bfd. This file still lacks a target-specific final link line."
        next_check = "Compare the exact final link with the current and corrected Clang defaults and inspect the pre-strip ELF marker."
    elif verdict == "NOT-LLD" and "base-toolchain" in row["repo"] and re.search(r"clang", relevant, re.I):
        justification = "Compiler ident without linker marker. The probed Clang defaults to GNU ld. The package needs its exact build-root driver and final argv checked."
        next_check = "Replay this Base target with the published BuildRoot toolchain and record the final linker path and pre-strip marker."
    records.append(row | {
        "source_package": source or row["project"] or "(unattributed)", "arch": arch, "category": category,
        "assessment": justification, "closure_or_fix": next_check,
        "build_log_url": evidence_url, "build_log_excerpt": excerpt,
        "spec": recipe.get("spec", ""), "spec_vcs": recipe.get("vcs", ""),
        "spec_matching_commit": recipe.get("matching_commit", ""), "spec_excerpts": " || ".join(recipe_lines[:12]),
        "historical_same_bytes_proof": historical,
    })

columns = ("source_package", "project", "commit", "arch", "image", "partition", "path", "sha256", "verdict",
           "category", "assessment", "closure_or_fix", "build_log_url", "build_log_excerpt",
           "spec", "spec_vcs", "spec_matching_commit", "spec_excerpts", "historical_same_bytes_proof")
with (OUT / "exception-evidence.csv").open("w", newline="") as dest:
    writer = csv.DictWriter(dest, columns, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(records)

groups = defaultdict(list)
for record in records:
    groups[record["source_package"], record["arch"]].append(record)
with (OUT / "exception-packages.csv").open("w", newline="") as dest:
    writer = csv.writer(dest)
    writer.writerow(["source_package", "arch", "verdict_counts", "cause_counts", "closure_or_fix"])
    for (package, arch), rows in sorted(groups.items()):
        writer.writerow([package, arch, json.dumps(Counter(row["verdict"] for row in rows), sort_keys=True),
                         json.dumps(Counter(row["category"] for row in rows), sort_keys=True),
                         " || ".join(dict.fromkeys(row["closure_or_fix"] for row in rows))])
print(len(records), "exception instances in", len(groups), "source-package/architecture groups")
