#!/usr/bin/env python3
"""Document a build-ID lookup miss using cached published metadata and an RPM."""

import csv
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import xml.etree.ElementTree as ET
import zlib


ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "scratch" / "work" / "cache"
OUT = ROOT / "evidence" / "debug-layout"
UNIFIED = "https://download.tizen.org/RBS/TIZEN/Tizen/Tizen-Unified-Toolchain/tizen-unified-toolchain_20261130.074219"
BASE = "https://download.tizen.org/snapshots/TIZEN/Tizen/Tizen-Base-Toolchain/tizen-base-toolchain_20261127.134540"


def cache_file(url):
    return CACHE / f"{hashlib.sha1(url.encode()).hexdigest()[:16]}-{url.rsplit('/', 1)[-1][-80:]}"


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def extract(rpm, path, destination):
    with destination.open("wb") as output, subprocess.Popen(
        ["rpm2cpio", str(rpm)], stdout=subprocess.PIPE
    ) as payload:
        result = subprocess.run(["cpio", "--quiet", "-i", "--to-stdout", "." + path],
                                stdin=payload.stdout, stdout=output, check=True)
        payload.stdout.close()
        assert payload.wait() == result.returncode == 0


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    with (ROOT / "out/tizen-headed-armv7l/files.csv").open(newline="") as stream:
        sample = next(row for row in csv.DictReader(stream) if row["path"] == "/usr/bin/dbus-daemon")
    build_id = sample["build_id"]
    expected = f"/usr/lib/debug/.build-id/{build_id[:2]}/{build_id[2:]}.debug" if build_id else None
    actual = sample["debug_path"]
    metadata = []
    for release in (UNIFIED, BASE):
        repo = release + "/repos/standard/debug/"
        repomd = cache_file(repo + "repodata/repomd.xml")
        node = ET.parse(repomd).find("{*}data[@type='filelists']")
        href = node.find("{*}location").attrib["href"]
        checksum = node.find("{*}checksum").text
        filelists = cache_file(repo + href)
        assert checksum == sha(filelists)
        record = {"url": repo + href, "sha256": checksum, "packages": 0, "file_entries": 0,
                  "build_id_namespace_entries": 0, "expected_path_matches": [], "actual_path_matches": []}
        with gzip.open(filelists, "rb") as stream:
            for _, package in ET.iterparse(stream, events=("end",)):
                if package.tag != "{http://linux.duke.edu/metadata/filelists}package":
                    continue
                record["packages"] += 1
                for element in package.findall("{*}file"):
                    record["file_entries"] += 1
                    path = element.text or ""
                    record["build_id_namespace_entries"] += path.startswith("/usr/lib/debug/.build-id/")
                    if path in (expected, actual):
                        field = "expected_path_matches" if path == expected else "actual_path_matches"
                        record[field].append(package.attrib | {"path": path})
                package.clear()
        metadata.append(record)
    rpm = cache_file(sample["debug_rpm"])
    listing = subprocess.check_output(["rpm", "-qpl", str(rpm)], text=True).splitlines()
    (OUT / "rpm-files.txt").write_text("\n".join(listing) + "\n")
    temporary = ROOT / "scratch" / "dbus-daemon.debug.review"
    extract(rpm, actual, temporary)
    comment = subprocess.check_output(["readelf", "-p", ".comment", str(temporary)], text=True)
    note = subprocess.check_output(["readelf", "-n", str(temporary)], text=True)
    with temporary.open("rb") as stream:
        crc = 0
        while chunk := stream.read(1 << 20):
            crc = zlib.crc32(chunk, crc)
    assert f"{crc:08x}" == sample["debug_crc"]
    (OUT / "verified-member.txt").write_text(f"{actual}\n{note}\n{comment}")
    image_elf = (ROOT / "scratch/work/img0-tizen-unified-toolchain_20261130.074219_tizen-headed-armv7l"
                 / "fs/rootfs/usr/bin/dbus-daemon")
    assert sha(image_elf) == sample["sha256"]
    shipped_note = subprocess.check_output(["readelf", "-n", str(image_elf)], text=True)
    shipped_debuglink = subprocess.check_output(["readelf", "-x", ".gnu_debuglink", str(image_elf)], text=True)
    assert "Build ID:" not in shipped_note
    (OUT / "shipped-elf.txt").write_text(
        f"{sample['path']}\nSHA256: {sample['sha256']}\n"
        f"readelf -n output: {shipped_note or '(empty)'}\n{shipped_debuglink}")
    receipt = {
        "sample": sample, "expected_build_id_lookup": expected,
        "rpm_sha256": sha(rpm), "rpm_contains_expected_path": expected in listing,
        "rpm_contains_actual_path": actual in listing, "matched_member_sha256": sha(temporary),
        "rpm_build_id_namespace_entries": sum(item.startswith("/usr/lib/debug/.build-id/") for item in listing),
        "computed_member_crc32": f"{crc:08x}", "filelists": metadata,
    }
    assert any(record["actual_path_matches"] for record in metadata)
    assert any(match["pkgid"] == receipt["rpm_sha256"]
               for record in metadata for match in record["actual_path_matches"])
    (OUT / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
    temporary.unlink()


if __name__ == "__main__":
    main()
