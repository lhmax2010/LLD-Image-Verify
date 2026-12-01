#!/usr/bin/env python3
"""Compare image verdict, evidence and owner by ELF identity."""

import argparse
import csv


IDENTITY = ("image", "partition", "path", "sha256")
COMPARE = ("verdict", "evidence", "rpm", "rpm_arch", "sourcerpm", "repo")


def read_scan(path):
    with open(path, newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    records = {tuple(row[column] for column in IDENTITY): tuple(row[column] for column in COMPARE)
               for row in rows}
    if len(records) != len(rows):
        raise ValueError(f"duplicate ELF identity in {path}")
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before")
    parser.add_argument("after")
    parser.add_argument("output_diff")
    parser.add_argument("--expected-rows", type=int)
    args = parser.parse_args()
    before, after = map(read_scan, (args.before, args.after))
    diff = []
    for key in sorted(before.keys() | after.keys()):
        if key not in before:
            diff.append((*key, "added", "", "", repr(after[key])))
        elif key not in after:
            diff.append((*key, "missing", "", repr(before[key]), ""))
        elif before[key] != after[key]:
            for column, old, new in zip(COMPARE, before[key], after[key]):
                if old != new:
                    diff.append((*key, "changed", column, old, new))
    with open(args.output_diff, "w", newline="", encoding="utf-8") as output:
        writer = csv.writer(output)
        writer.writerow((*IDENTITY, "change", "field", "baseline", "v1.1"))
        writer.writerows(diff)
    print(f"Baseline rows: {len(before)}")
    print(f"v1.1 rows: {len(after)}")
    print("Compared fields: " + ", ".join(COMPARE))
    print(f"Row diff count: {len({row[:4] for row in diff})}")
    print(f"Field and membership differences: {len(diff)}")
    if diff or (args.expected_rows is not None and len(before) != args.expected_rows):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
