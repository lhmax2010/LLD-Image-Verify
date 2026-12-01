#!/usr/bin/env python3
"""Inventory published Base snapshots and verify their ARMv7l LLVM identity."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import gzip
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urljoin
import xml.etree.ElementTree as ET

import requests


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "evidence" / "base-series"
PREFIX = "https://download.tizen.org/"
PATH = "/TIZEN/Tizen/Tizen-Base-Toolchain/"
MIRRORS = ("snapshots", "RBS", "archive/snapshots")
START = "20261119.042539"
PATTERN = r"tizen-base-toolchain_(2026\d{4}\.\d{6})"
UPSTREAM = "https://git.tizen.org/cgit/platform/upstream/llvm/plain/packaging/llvm.spec"


def obtain(url):
    try:
        with requests.get(url, timeout=(8, 25)) as response:
            return response.status_code, response.content, dict(response.headers)
    except requests.RequestException:
        return 0, b"", {}


def manifest_name(snapshot):
    return f"builddata/manifest/tizen-base-toolchain_{snapshot}_standard.xml"


def root_for(mirror, snapshot):
    return f"{PREFIX}{mirror}{PATH}tizen-base-toolchain_{snapshot}/"


def series_sources():
    domains = {}
    for mirror in MIRRORS:
        url = f"{PREFIX}{mirror}{PATH}"
        code, raw, _ = obtain(url)
        (OUT / (mirror.replace("/", "-") + "-index.html")).write_bytes(raw)
        if code == 200:
            for snapshot in set(re.findall(PATTERN, raw.decode(errors="replace"))):
                if snapshot >= START:
                    domains.setdefault(snapshot, []).append(mirror)
    with (OUT / "historical-rpm-lineage.csv").open(newline="") as stream:
        archived = {row["snapshot"].rsplit("_", 1)[-1]: row for row in csv.DictReader(stream)
                    if row["name"] == "llvm" and row["arch"] == "armv7l" and row["snapshot"].rsplit("_", 1)[-1] >= START}
    return domains, archived


def item(snapshot, mirrors, archived):
    record = {"snapshot": snapshot, "roots": [], "llvm": {}, "clang": {}, "libllvm": {}}
    for mirror in dict.fromkeys([*mirrors, *MIRRORS]):
        origin = root_for(mirror, snapshot)
        manifest = origin + manifest_name(snapshot)
        status, raw, _headers = obtain(manifest)
        record["roots"].append({"url": manifest, "status": status})
        if status != 200:
            continue
        manifest_xml = ET.fromstring(raw)
        llvm = manifest_xml.find('.//project[@name="platform/upstream/llvm"]')
        record.update(origin=origin, manifest_url=manifest,
                      manifest_llvm=llvm.get("revision", "") if llvm is not None else "")
        (OUT / f"{snapshot}-manifest.xml").write_bytes(raw)
        status, build, headers = obtain(origin + "build.xml")
        if status == 200:
            (OUT / f"{snapshot}-build.xml").write_bytes(build)
            record["build_xml_last_modified"] = headers.get("Last-Modified", "")
        repo = origin + "repos/standard/packages/"
        status, repomd, _ = obtain(repo + "repodata/repomd.xml")
        if status != 200:
            continue
        primary = ET.fromstring(repomd).find("{*}data[@type='primary']")
        href = primary.find("{*}location").get("href")
        url = urljoin(repo, href)
        status, meta, _ = obtain(url)
        if status != 200:
            continue
        checksum = primary.find("{*}checksum")
        assert hashlib.new(checksum.get("type"), meta).hexdigest() == checksum.text
        record.update(primary=url, primary_sha256=checksum.text)
        for entry in ET.fromstring(gzip.decompress(meta)).findall("{*}package"):
            name, arch = entry.findtext("{*}name"), entry.findtext("{*}arch")
            if name not in {"llvm", "clang", "libllvm", "libicu-data", "clang-accel-x86_64-armv7l"}:
                continue
            if arch != "armv7l" and not (name == "libicu-data" and arch == "noarch"):
                continue
            version = entry.find("{*}version").attrib
            record[name] = {"version": version["ver"], "release": version["rel"],
                            "vcs": version.get("vcs", ""), "sha256": entry.findtext("{*}checksum"),
                            "url": urljoin(repo, entry.find("{*}location").get("href"))}
        if record["llvm"]:
            log_url = origin + "builddata/buildlogs/standard/armv7l/succeeded/llvm.buildlog.txt"
            status, log, _headers = obtain(log_url)
            record["log_url"] = log_url
            record["log_status"] = status
            if status == 200:
                record["log_sha256"] = hashlib.sha256(log).hexdigest()
                entries = log.decode(errors="replace").splitlines()
                matches = []
                for index, line in enumerate(entries, 1):
                    if (index <= 8 or "Wrote:" in line and re.search(r"/(?:llvm|clang)-\d", line)
                            or re.search(r"-D(?:CLANG_DEFAULT_LINKER|ENABLE_LINKER_BUILD_ID)=", line)):
                        if len(line) > 5000:
                            terms = re.findall(r"-D(?:CLANG_DEFAULT_LINKER|ENABLE_LINKER_BUILD_ID)=\S+", line)
                            line = " ".join(terms) if terms else line[:5000]
                        matches.append(f"L{index}: {line}")
                record["cmake_default_linker"] = sorted(set(re.findall(r"-DCLANG_DEFAULT_LINKER=(\w+)", log.decode(errors="replace"))))
                record["cmake_build_id"] = sorted(set(re.findall(r"-DENABLE_LINKER_BUILD_ID=(\w+)", log.decode(errors="replace"))))
                (OUT / f"{snapshot}-llvm-log.txt").write_text(log_url + "\n" + "\n".join(matches) + "\n")
            return record
    if archived:
        name = archived["nevra"].split(":", 1)[-1].rsplit(".", 1)[0]
        version, release = name.rsplit("-", 1)
        record["llvm"] = {"version": version, "release": release, "vcs": archived["vcs"],
                          "url": archived["url"], "sha256": archived["digest"]}
        record["archived_only"] = True
    if not record["llvm"]:
        record["archived_only"] = True
    return record


def main(records_only):
    results_path = OUT / "catalog.json"
    if records_only:
        records = json.loads(results_path.read_text())
    else:
        domains, archived = series_sources()
        snapshots = sorted(domains.keys() | archived.keys(), reverse=True)
        with ThreadPoolExecutor(max_workers=3) as pool:
            records = list(pool.map(lambda snap: item(snap, domains.get(snap, []), archived.get(snap)), snapshots))
        records.sort(key=lambda row: row["snapshot"])
    revisions = {row["llvm"]["vcs"].split("#")[-1] for row in records if row["llvm"].get("vcs")}
    specs = {}
    for rev in sorted(revisions):
        url = f"{UPSTREAM}?id={rev}"
        previous = OUT / f"llvm-{rev}.spec"
        if previous.exists():
            status, raw = 200, previous.read_bytes()
        else:
            status, raw, _ = obtain(url)
            if status == 200:
                previous.write_bytes(raw)
        specs[rev] = {"url": url, "status": status}
        if status == 200:
            specs[rev]["sha256"] = hashlib.sha256(raw).hexdigest()
            specs[rev]["default_linker_lines"] = [
                f"L{i}: {line.strip()}" for i, line in enumerate(raw.decode(errors="replace").splitlines(), 1)
                if not line.lstrip().startswith("#") and "-DCLANG_DEFAULT_LINKER=" in line]
    for row in records:
        revision = row["llvm"].get("vcs", "").split("#")[-1]
        row["spec"] = specs.get(revision, {})
    results_path.write_text(json.dumps(records, indent=2) + "\n")
    for row in records:
        llvm = row["llvm"]
        print(row["snapshot"], llvm.get("vcs", "?").rsplit("#", 1)[-1][:12],
              llvm.get("release", "?"), row.get("cmake_default_linker", "no log"),
              row["spec"].get("default_linker_lines", "no spec"), row.get("origin", "archived"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--records-only", action="store_true")
    main(parser.parse_args().records_only)
