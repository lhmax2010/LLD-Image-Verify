#!/usr/bin/env python3
"""Replay marker rules on archived observations when the original images have expired."""

from collections import Counter
import csv
import gzip
import importlib.util
from pathlib import Path
import sys

run = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("verifier", run / "tool/patched/lld_verify.py")
tool = importlib.util.module_from_spec(spec)
sys.dont_write_bytecode = True
spec.loader.exec_module(tool)


def markers(text):
    lines = [line for line in text.split(" | ") if line]
    marker = tool.linker_marker(lines)
    if marker:
        return ("LLD-OTHER" if marker[0] == "LLD" and marker[2] != "Linker: LLD 22.1.8"
                else marker[0])
    return ""


def classify(row, original):
    comments = row["comments"]
    evidence = row["evidence"]
    if ".note.go.buildid" in evidence:
        return "GO-LINKER", "shipped Go note"
    if ".note.gnu.gold-version" in evidence:
        return "GOLD", "shipped gold note"
    if verdict := markers(comments):
        return verdict, "shipped marker"
    if row["kind"] == "REL":
        return "RELOCATABLE", "ET_REL"
    if original and comments:
        return "NOT-LLD", "original rule used any surviving .comment"
    has_debug = row["build_id"] if original else (row["build_id"] or row["debug_crc"])
    if row["debug_matched"] == "yes" and has_debug:
        comment = row["debug_comments"]
        if verdict := markers(comment):
            return verdict, "archived matched debuginfo marker"
        if original and comment or tool.compiler_idents(comment.split(" | ")):
            return "NOT-LLD", "archived matched debuginfo compiler ident"
    if tool.compiler_idents(comments.split(" | ")):
        return "NOT-LLD", "shipped compiler ident only"
    if row["debug_crc"] and original:
        return "UNKNOWN", "original verifier ignored .gnu_debuglink CRC"
    return "UNKNOWN", "archived data have no decisive marker accepted by this rule"


def explain(replay, historical, evidence):
    if replay == "LLD" and historical == "lld-confirmed":
        return "agreement on LLD"
    if replay in {"NOT-LLD", "GOLD", "OTHER", "GO-LINKER", "LLD-OTHER"} and historical in {
            "gnu-ld-confirmed", "other-linker-confirmed", "not-lld-22.1.8",
            "not-linked-by-our-toolchain"}:
        return "agreement on exclusion of expected LLD"
    if replay == "LLD-OTHER" and historical == "lld-confirmed":
        return "historical LLD family label was broader; archived marker identifies a different LLD build"
    if historical == "gnu-ld-like-layout":
        return "historical layout alone cannot identify a linker; replay adds at most compiler-ident deduction"
    if historical == "lld-confirmed" and replay == "UNKNOWN":
        return "marker replay lacks evidence retained by the earlier audit, such as CRC or exact reproduction"
    if historical == "gnu-ld-confirmed" and replay == "UNKNOWN":
        return "historical GNU ld confirmation uses independent target link or replay evidence"
    if historical in {"not-linked-by-our-toolchain", "not-lld-22.1.8"} and replay == "UNKNOWN":
        return "historical exclusion uses evidence beyond accepted ELF markers, including source bytes"
    if replay == "RELOCATABLE":
        return "ELF type describes link mode, historical classification may add a Kbuild trace"
    if replay == "UNKNOWN":
        return "archived data do not prove the marker-based result"
    if historical in {"insufficient", "unresolved"}:
        return "compiler ident without linker marker suggests non-LLD; it does not settle the unresolved historical row"
    return "archived evidence and version-specific replay apply different verdict rules"


def adjudicate(replay, historical, replay_reason, patched):
    if historical == "NOT_IN_HISTORICAL_TABLE":
        return "No earlier classification for this exact observation"
    if historical == "lld-confirmed" and replay == "LLD-OTHER":
        return "Both identify LLD. Only the version-sensitive rule excludes this marker from expected LLD"
    if historical == "lld-confirmed" and replay in {"UNKNOWN", "NOT-LLD"}:
        if patched in {"LLD", "LLD-OTHER"}:
            return "Earlier classification supported by archived linker marker. This replay missed it: " + replay_reason
        return "Earlier audit had positive evidence. This archive replay alone cannot re-establish its exact version"
    if historical == "gnu-ld-confirmed" and replay in {"UNKNOWN", "NOT-LLD"}:
        return "Earlier direct GNU ld evidence determines linker identity. This rule adds no exact identity"
    if historical == "not-linked-by-our-toolchain":
        return "Earlier source-byte provenance determines scope. Linker label is a separate property"
    if historical in {"gnu-ld-like-layout", "unresolved", "insufficient"}:
        return "Neither the historical layout nor a compiler-only deduction identifies the exact linker"
    return "Compare the per-row evidence and each rule's stated meaning"


raw, compared, out = map(Path, sys.argv[1:])
opener = gzip.open if compared.suffix == ".gz" else open
with opener(compared, "rt") as source:
    historical = {(r["image"], r["partition"], r["path"], r["sha256"]): r
                  for r in csv.DictReader(source)}
counts = Counter()
fields = ("image", "partition", "path", "sha256", "historical", "archived_original_verdict",
          "archived_patched_verdict", "original_reason", "patched_reason", "assessment",
          "original_adjudication", "patched_adjudication", "historical_evidence_reference")
with gzip.open(raw, "rt") as source, (out / "archive-per-file.csv").open("w", newline="") as output:
    writer = csv.DictWriter(output, fieldnames=fields)
    writer.writeheader()
    for row in csv.DictReader(source, delimiter="\t"):
        if row["image"] not in {"tizen-headed-armv7l", "tizen-headed-aarch64"} or not row["sha256"]:
            continue
        identity = tuple(row[key] for key in fields[:4])
        previous = historical.get(identity, {})
        earlier = previous.get("evidence_class", "NOT_IN_HISTORICAL_TABLE")
        original, original_reason = classify(row, True)
        patched, patched_reason = classify(row, False)
        assessment = explain(patched, earlier, patched_reason)
        decisions = (adjudicate(original, earlier, original_reason, patched),
                     adjudicate(patched, earlier, patched_reason, patched))
        writer.writerow(dict(zip(fields, [*identity, earlier, original, patched,
                                          original_reason, patched_reason, assessment, *decisions,
                                          previous.get("evidence_reference", "")])))
        counts[row["image"], "original", original, earlier] += 1
        counts[row["image"], "patched", patched, earlier] += 1
with (out / "archive-agreement.csv").open("w", newline="") as output:
    writer = csv.writer(output)
    writer.writerow(["image", "rule_replay", "verdict", "historical_class", "count"])
    writer.writerows([*key, count] for key, count in sorted(counts.items()))
print(sum(counts.values()) // 2, "archived ELF observations; two rule replays per observation")
