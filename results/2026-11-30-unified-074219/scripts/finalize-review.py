#!/usr/bin/env python3
"""Render results and verify the local release review inputs."""
import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import re

RUN = Path(__file__).resolve().parents[1]
OUT = RUN / "out"
EVIDENCE = RUN / "evidence"
IMAGES = (
    "tizen-headed-armv7l", "tizen-headed-aarch64", "tizen-headless-armv7l",
    "tizen-headless-aarch64", "tizen-boot-armv7l-rpi", "tizen-boot-aarch64-rpi",
)


def rows(path):
    with path.open(newline="") as source:
        return list(csv.DictReader(source))


def checksums(profile):
    root = EVIDENCE / "new" / profile
    published = dict(reversed(line.split()) for line in (root / "SHA256SUMS").read_text().splitlines())
    name = (root / "tar-url.txt").read_text().strip().rsplit("/", 1)[-1]
    for file, published_name in (("manifest.json", "manifest.json"), ("packages", name.removesuffix(".tar.gz") + ".packages")):
        assert hashlib.sha256((root / file).read_bytes()).hexdigest() == published[published_name], (profile, file)
    assert f"{name}: OK" in (root / "verify-tar.log").read_text(), profile
    return published[name]


def format_counts(counts):
    return ", ".join(f"{name} {count:,}" for name, count in sorted(counts.items())) or "0"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--partial", action="store_true", help="Render only profiles with completed results.")
    args = parser.parse_args()
    summary = json.loads((OUT / "summary.json").read_text())
    profile_names = [name for name in IMAGES if name in summary["images"]]
    if not args.partial:
        assert set(profile_names) == set(IMAGES), profile_names
        assert summary["combined_consistency_checked"]
    if summary["combined_consistency_checked"]:
        source_rows = rows(OUT / "combined" / "packages.csv")
        assert len(rows(OUT / "combined" / "files.csv")) == summary["overall"]["instances"]
        assert sum(summary["source_package_verdicts"].values()) == sum(
            row["source_package"] != "(no rpm owner)" for row in source_rows)
    comparison = rows(OUT / "file-comparison.csv")
    assert len(comparison) == summary["overall"]["instances"]
    assert sum(summary["transitions"].values()) == len(comparison)
    table = [
        "| Profile | ELF instances | Unique SHA256 | Expected LLD | Other LLD | NOT-LLD deduction | UNKNOWN | ET_REL | Other |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    show = {"LLD", "LLD-OTHER", "NOT-LLD", "UNKNOWN", "RELOCATABLE"}
    for profile in (*profile_names, "Combined"):
        count = summary["images"][profile] if profile != "Combined" else summary["overall"]
        verdicts = count["verdicts"]
        assert sum(verdicts.values()) == count["instances"]
        expected = verdicts.get("LLD", 0)
        share = 100 * expected / count["instances"]
        table.append(
            f"| {profile} | {count['instances']:,} | {count['unique']:,} | {expected:,} ({share:.2f}%) | "
            f"{verdicts.get('LLD-OTHER', 0):,} | {verdicts.get('NOT-LLD', 0):,} | "
            f"{verdicts.get('UNKNOWN', 0):,} | {verdicts.get('RELOCATABLE', 0):,} | "
            f"{format_counts({k: v for k, v in verdicts.items() if k not in show})} |"
        )
    table += ["", "| Profile | Tarball SHA256 |", "| --- | --- |"]
    table += [f"| {profile} | `{checksums(profile)}` |" for profile in profile_names]
    for profile in profile_names:
        count = summary["images"][profile]
        assert len(rows(OUT / profile / "files.csv")) == count["instances"]
    status = ("The combined run and six individual runs agree on every ELF identity, verdict, and RPM owner."
              if summary["combined_consistency_checked"] else
              f"Individual scans are available for {len(profile_names)}/6 profiles. The combined run is pending.")
    if summary["combined_hint_differences"]:
        status += (f" The combined tool's global dominant-architecture and GCC-version hints differ from the per-image hints "
                   f"on {summary['combined_hint_differences']:,} observations. The exception review uses direct file and recipe evidence.")
    table += ["", status, "",
              f"Named source-package verdict counts on the combined run are {format_counts(summary['source_package_verdicts'])}. "
              f"The file inventory has {summary['unassigned_file_instances']:,} unassigned ELF instances. "
              "Per-image and combined counts include repeats across partitions and images. Unique counts use the ELF SHA256.",
              "[Combined inventory](out/combined/) · [Machine-readable counts and per-verdict unique SHA256 counts](out/summary.json)",
              "", "### Change since 20261120.082536", "",
              "| File-level result | Instances |", "| --- | ---: |"]
    table += [f"| {category} | {count:,} |" for category, count in sorted(summary["transitions"].items())]
    project_diff = rows(OUT / "source-project-diff.csv")
    change_sets = Counter()
    for row in project_diff:
        for key in json.loads(row["transitions"]):
            change_sets[key] += 1
    table += ["", "| Source-project and architecture change | Groups |", "| --- | ---: |"]
    table += [f"| {key} | {val:,} |" for key, val in sorted(change_sets.items())]
    table += [
        "",
        f"{summary['old_only_paths_in_scanned_images']:,} old paths have no current observation in the audited profiles. "
        "The transition is based on the same image, partition and path. An identical SHA256 carries forward the earlier positive evidence. "
        "A changed ELF with a compiler-only deduction remains a regression candidate. An explicit alternate linker marker supports a confirmed transition.",
        "[Source projects by transition](out/source-transitions.csv) · [Full source-project diff](out/source-project-diff.csv) · [File diff](out/file-comparison.csv) · [Historical LLD byte matches](out/same-byte-historical-lld.csv) · [Old-only rows](out/old-only-paths.csv)",
        "", "### Package exceptions and fixes", "",
    ]
    exceptions = rows(OUT / "exception-evidence.csv")
    groups = rows(OUT / "exception-packages.csv")
    causes = Counter(row["category"] for row in exceptions)
    recipes = json.loads((EVIDENCE / "specs" / "receipts.json").read_text())
    matched = sum(bool(row.get("matching_commit")) for row in recipes)
    saved = sum(bool(row.get("spec")) for row in recipes)
    assert sum(causes.values()) == len(exceptions)
    table += [
        f"The exception table contains {len(exceptions):,} instances in {len(groups):,} source-package and architecture groups. "
        f"By cause, it records {format_counts(causes)}. "
        f"Exact SHA256 matches to retained source-RPM members cover {summary['srpm_byte_match_instances']:,} instances.",
        f"The recipe pass saved {saved:,}/{len(recipes):,} specs, with {matched:,}/{len(recipes):,} matching the image manifest's source revision. "
        "The recipe receipts give the failure reason for unavailable specs.",
        "",
        "Each group lists the available numbered build-log lines, recipe or source evidence, and the proposed fix or the exact evidence that would settle the remaining attribution.",
        "[Per-package exception list](out/exception-packages.csv) · [Per-file evidence and closure](out/exception-evidence.csv) · [SRPM SHA256 proof](out/srpm-byte-matches.csv) · [Recipe acquisition receipts](evidence/specs/receipts.json)",
    ]
    report = RUN / "REPORT.md"
    text = report.read_text()
    replacement = "\n".join(["<!-- RESULTS-BEGIN -->", *table, "<!-- RESULTS-END -->"])
    if "<!-- RESULTS-BEGIN -->" in text:
        text = re.sub(r"<!-- RESULTS-BEGIN -->.*?<!-- RESULTS-END -->", lambda _: replacement, text, count=1, flags=re.S)
    else:
        placeholder = "<!-- Results are inserted from the final, combined run. -->"
        assert placeholder in text
        text = text.replace(placeholder, replacement)
    report.write_text(text)
    print(f"Report includes {len(profile_names)} profiles, {len(comparison):,} files and {len(groups):,} exception groups.")


if __name__ == "__main__":
    main()
