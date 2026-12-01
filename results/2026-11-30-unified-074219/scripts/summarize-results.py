#!/usr/bin/env python3
"""Consolidate image counts and compare the same image/partition/path over time."""

from collections import Counter, defaultdict
import csv
import gzip
import json
from pathlib import Path
import re

RUN = Path(__file__).resolve().parents[1]
OUT = RUN / "out"
EVIDENCE = RUN / "evidence"
CALIBRATION = RUN / "calibration"
EXPLICIT_OTHER = {"LLD-OTHER", "GOLD", "OTHER", "MOLD", "GO-LINKER"}
OLD_OTHER = {"gnu-ld-confirmed", "other-linker-confirmed", "not-linked-by-our-toolchain",
             "not-lld-22.1.8"}


def read_csv(path):
    if path.suffix == ".gz":
        source = gzip.open(path, "rt")
    else:
        source = path.open()
    with source:
        return list(csv.DictReader(source))


def write_csv(path, fields, rows):
    with path.open("w", newline="") as output:
        writer = csv.DictWriter(output, fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def image_name(row):
    return "tizen-" + row["image"].split("_tizen-", 1)[-1].removeprefix("tizen-")


def path_key(row):
    return row["image"], row["partition"], row["path"]


def package_inventory(image):
    path = EVIDENCE / "new" / image / "packages"
    result = {}
    if path.is_file():
        for row in path.read_text().splitlines():
            columns = row.split()
            if len(columns) < 3:
                continue
            name, arch = columns[0].rsplit(".", 1)
            source, _, source_commit = columns[2].partition("#")
            result[f"{name}-{columns[1]}", arch] = source, source_commit
    return result


def stats(rows):
    counts = Counter(r["verdict"] for r in rows)
    unique = defaultdict(set)
    for row in rows:
        unique[row["verdict"]].add(row["sha256"])
    return {"instances": len(rows), "unique": len({r["sha256"] for r in rows}),
            "verdicts": dict(counts), "verdict_unique": {k: len(v) for k, v in unique.items()}}


old = read_csv(CALIBRATION / "earlier-evidence.csv.gz")
old = {path_key(row): row for row in old if row["sha256"]}
prebuilt = read_csv(CALIBRATION / "earlier-srpm-byte-matches.csv")
proofs = defaultdict(list)
for row in prebuilt:
    if row["byte_match"].lower() == "true" and row["source_member_sha256"] == row["image_sha256"]:
        proofs[row["path"], row["image_sha256"]].append(row)

combined = (OUT / "combined/files.csv").is_file()
hint_differences = 0
folders = sorted(path for path in OUT.glob("tizen-*") if (path / "files.csv").is_file())
inputs = [row for folder in folders for row in read_csv(folder / "files.csv")]
observations = read_csv(OUT / "combined/files.csv") if combined else inputs
if combined:
    def identity(row):
        return tuple(row[k] for k in ("image", "partition", "path", "sha256", "verdict", "rpm", "sourcerpm", "repo"))
    individual_keys = Counter(map(identity, inputs))
    combined_keys = Counter(map(identity, observations))
    if individual_keys != combined_keys:
        with (OUT / "combined-disagreement.csv").open("w", newline="") as output:
            writer = csv.writer(output)
            writer.writerow(["scope", "image", "partition", "path", "sha256", "verdict", "rpm", "sourcerpm", "repo", "count"])
            writer.writerows([scope, *key, count] for scope, delta in (
                ("individual", individual_keys - combined_keys), ("combined", combined_keys - individual_keys))
                for key, count in sorted(delta.items()))
        raise SystemExit("Combined and individual scans disagree. See out/combined-disagreement.csv.")
    individual_hints = Counter((identity(row), row["hints"]) for row in inputs)
    combined_hints = Counter((identity(row), row["hints"]) for row in observations)
    hint_differences = sum((individual_hints - combined_hints).values())

images = defaultdict(list)
for row in observations:
    row["image"] = image_name(row)
    images[row["image"]].append(row)
inventories = {image: package_inventory(image) for image in images}
exceptions = []
prebuilt_matches = []
changes = []
coverage = Counter()
same_byte_lld = []

for image, rows in images.items():
    for row in rows:
        name_release = re.sub(r"-\d+:(?=[^-]+-)", "-", row["rpm"], count=1)
        project, commit = inventories[image].get((name_release, row["rpm_arch"]), ("", ""))
        previous = old.get(path_key(row), {})
        row.update(project=project, commit=commit, old_sha256=previous.get("sha256", ""),
                   old_class=previous.get("evidence_class", ""),
                   old_project=previous.get("source", ""), old_commit=previous.get("source_commit", ""),
                   old_evidence_reference=previous.get("evidence_reference", ""))
        old_class, verdict = row["old_class"], row["verdict"]
        for proof in proofs[row["path"], row["sha256"]]:
            # A byte match proves payload provenance. It does not assign an RPM owner.
            if project and proof["source"] != project:
                continue
            prebuilt_matches.append(row | {
                "srpm_project": proof["source"], "srpm_commit": proof["source_commit"],
                "same_source_revision": bool(commit and commit == proof["source_commit"]),
                "source_rpm_url": proof["source_rpm_url"], "source_rpm_sha256": proof["source_rpm_sha256"],
                "source_member_sha256": proof["source_member_sha256"], "source_members": proof["source_members"],
            })
            row["exact_srpm_byte_match"] = proof["source"]
            break
        if verdict != "LLD":
            exceptions.append(row)
        same_sha = bool(previous) and row["sha256"] == row["old_sha256"]
        comments = previous.get("comments", "") + " | " + previous.get("debug_comments", "")
        earlier_markers = [comment for comment in comments.split(" | ") if comment.startswith("Linker: LLD ")]
        earlier_expected_lld = old_class == "lld-confirmed" and "Linker: LLD 22.1.8" in earlier_markers
        earlier_other_lld = bool(earlier_markers) and "Linker: LLD 22.1.8" not in earlier_markers
        row["old_lld_markers"] = " | ".join(earlier_markers)
        if same_sha and earlier_expected_lld and verdict != "LLD":
            same_byte_lld.append(row | {"historical_evidence_reference": previous["evidence_reference"]})
        if not previous:
            category = "new path"
        elif same_sha:
            category = "same SHA256"
            if earlier_expected_lld and verdict != "LLD":
                category = "same SHA256, historical expected LLD evidence differs"
            elif (old_class in OLD_OTHER or earlier_other_lld) and verdict in EXPLICIT_OTHER | {"NOT-LLD"}:
                category = "same SHA256, still outside expected LLD"
        elif (old_class in OLD_OTHER or earlier_other_lld) and verdict == "LLD":
            category = "gained expected LLD evidence"
        elif earlier_expected_lld and verdict in EXPLICIT_OTHER:
            category = "lost expected LLD, explicit alternative"
        elif earlier_expected_lld and verdict == "NOT-LLD":
            category = "potential regression, compiler-ident deduction"
        elif earlier_expected_lld and verdict == "UNKNOWN":
            category = "lost evidence, linker unresolved"
        elif (old_class in OLD_OTHER or earlier_other_lld) and verdict in EXPLICIT_OTHER | {"NOT-LLD"}:
            category = "still outside expected LLD"
        elif old_class == "lld-confirmed" and verdict in EXPLICIT_OTHER | {"NOT-LLD", "UNKNOWN"}:
            category = "historical LLD family, earlier version not established"
        elif old_class == "gnu-ld-like-layout" and verdict == "LLD":
            category = "gained LLD evidence, old linker indeterminate"
        else:
            category = "changed SHA256, no proven transition"
        row["transition"] = category
        coverage[category] += 1
        changes.append(row)

fields = ("image", "partition", "path", "sha256", "verdict", "linker", "evidence", "repo", "rpm",
          "rpm_arch", "sourcerpm", "project", "commit", "old_sha256", "old_class", "old_lld_markers", "old_project",
          "old_commit", "old_evidence_reference", "transition", "exact_srpm_byte_match", "debug_rpm", "debug_path")
write_csv(OUT / "file-comparison.csv", fields, changes)
write_csv(OUT / "file-exceptions.csv", fields, exceptions)
write_csv(OUT / "srpm-byte-matches.csv", fields + (
    "srpm_project", "srpm_commit", "same_source_revision", "source_rpm_url",
    "source_rpm_sha256", "source_member_sha256", "source_members"), prebuilt_matches)
write_csv(OUT / "same-byte-historical-lld.csv", fields + ("historical_evidence_reference",), same_byte_lld)

old_only = set(old) - {path_key(row) for row in observations}
write_csv(OUT / "old-only-paths.csv", ("image", "partition", "path", "sha256", "evidence_class", "source"),
          (old[key] for key in sorted(old_only) if key[0] in images))

projects = defaultdict(list)
for row in changes:
    if row["project"]:
        arch = "aarch64" if "aarch64" in row["image"] else "armv7l"
        projects[row["project"], arch].append(row)
project_rows = []
for (project, arch), rows in sorted(projects.items()):
    comparable = [r for r in rows if r["old_project"] and project in r["old_project"].split("|")]
    project_rows.append({
        "project": project, "arch": arch, "instances": len(rows), "commits": " ".join(sorted({r["commit"] for r in rows})),
        "comparable_same_source_instances": len(comparable),
        "current_verdicts": json.dumps(Counter(r["verdict"] for r in rows), sort_keys=True),
        "historical_classes_for_comparable_paths": json.dumps(Counter(r["old_class"] for r in comparable if r["old_class"]),
                                                             sort_keys=True),
        "transitions": json.dumps(Counter(r["transition"] for r in comparable), sort_keys=True),
        "paths_with_different_earlier_source": sum(bool(r["old_project"]) for r in rows) - len(comparable),
    })
write_csv(OUT / "source-project-diff.csv", (
    "project", "arch", "instances", "commits", "current_verdicts", "comparable_same_source_instances",
    "historical_classes_for_comparable_paths", "transitions", "paths_with_different_earlier_source"), project_rows)
interesting = {"gained expected LLD evidence", "gained LLD evidence, old linker indeterminate",
               "lost expected LLD, explicit alternative", "potential regression, compiler-ident deduction",
               "lost evidence, linker unresolved", "same SHA256, still outside expected LLD",
               "still outside expected LLD", "same SHA256, historical expected LLD evidence differs"}
write_csv(OUT / "source-transitions.csv", ("project", "arch", "transition", "instances", "commits", "current_verdicts"), (
    row | {"transition": state, "instances": count}
    for row in project_rows for state, count in sorted(json.loads(row["transitions"]).items()) if state in interesting
))

by_repo = defaultdict(list)
for row in observations:
    by_repo[row["repo"] or "(unattributed)"].append(row)
image_counts = {image: stats(rows) for image, rows in sorted(images.items())}
for image, counts in image_counts.items():
    counts["installed_rpms_in_package_list"] = len(inventories[image])

source_packages = read_csv(OUT / "combined/packages.csv") if combined else []
result = {
    "combined_consistency_checked": combined,
    "combined_hint_differences": hint_differences,
    "images": image_counts,
    "overall": stats(observations),
    "by_repo": {repo: stats(rows) for repo, rows in sorted(by_repo.items())},
    "unassigned_file_instances": sum(not row["rpm"] for row in observations),
    "source_package_verdicts": dict(Counter(row["package_verdict"] for row in source_packages
                                          if row["source_package"] != "(no rpm owner)")),
    "transitions": dict(coverage),
    "old_only_paths_in_scanned_images": sum(key[0] in images for key in old_only),
    "srpm_byte_match_instances": len(prebuilt_matches),
    "historical_exact_byte_lld_instances_outside_current_marker_bucket": len(same_byte_lld),
}
(OUT / "summary.json").write_text(json.dumps(result, indent=2) + "\n")
print(json.dumps(result, indent=2))
