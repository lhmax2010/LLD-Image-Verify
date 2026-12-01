#!/usr/bin/env python3
"""Read shipped source RPM specs for the linker exception inventory."""

from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
import gzip
import hashlib
from http.client import HTTPException
import json
import os
from pathlib import Path
import subprocess
import sys
from urllib.error import HTTPError
from urllib.parse import urljoin
from urllib.request import urlopen
from xml.etree import ElementTree

RUN = Path(__file__).resolve().parents[1]
BASE = "https://download.tizen.org/snapshots/TIZEN/Tizen/Tizen-Base-Toolchain/tizen-base-toolchain_20261127.134540"
UNIFIED = "https://download.tizen.org/RBS/TIZEN/Tizen/Tizen-Unified-Toolchain/tizen-unified-toolchain_20261130.074219"
LIMIT = int(os.environ.get("AUDIT_MAX_SRPM_MIB", "256")) << 20
cache = Path(sys.argv[1])
cache.mkdir(parents=True, exist_ok=True)
out = RUN / "evidence" / "specs"
out.mkdir(exist_ok=True)
receipt_folder = cache / "receipts"
receipt_folder.mkdir(exist_ok=True)
requests = {}
with (RUN / "out" / "file-exceptions.csv").open() as source:
    for row in csv.DictReader(source):
        if row["repo"] and row["sourcerpm"]:
            requests.setdefault((row["repo"], row["sourcerpm"]), set()).add(row["commit"])
old_specs = {}
older = RUN.parent / "2026-11-25-unified-linkers"
for step in ("recipes", "provenance", "strip-trials", "u-boot-trials"):
    stage = older / step
    index = stage / "sources.json"
    if not index.is_file():
        continue
    for item in json.loads(index.read_text()):
        paths = sorted((stage / "sources" / item["package"]).glob("*.spec"))
        if len(paths) == 1:
            old_specs[item["rpm"], item["vcs"].rsplit("#", 1)[-1]] = (item, paths[0])


def published_index(root, name):
    url = f"{root}/repos/standard/source/"
    with urlopen(urljoin(url, "repodata/repomd.xml"), timeout=30) as response:
        manifest = response.read()
    (out / f"{name}-repomd.xml").write_bytes(manifest)
    primary = ElementTree.fromstring(manifest).find('{*}data[@type="primary"]')
    checksum = primary.find("{*}checksum")
    href = primary.find("{*}location").get("href")
    with urlopen(urljoin(url, href), timeout=30) as response:
        content = response.read()
    if hashlib.new(checksum.get("type"), content).hexdigest() != checksum.text:
        raise ValueError(f"Primary metadata checksum mismatch: {url}")
    (out / f"{name}-primary.xml.gz").write_bytes(content)
    result = {}
    for pkg in ElementTree.fromstring(gzip.decompress(content)).findall("{*}package"):
        relative = pkg.find("{*}location").get("href")
        digest = pkg.find("{*}checksum")
        size = int(pkg.find("{*}size").get("package"))
        result[relative.rsplit("/", 1)[-1]] = (urljoin(url, relative), digest.get("type"), digest.text, size)
    return result


indexed = {}
for label, root in (("base", BASE), ("unified", UNIFIED)):
    try:
        indexed[label] = published_index(root, label)
    except (ValueError, OSError, HTTPException, ElementTree.ParseError) as error:
        print(f"{label} source index unavailable: {error}", flush=True)


def fetch(task):
    (repo, source), commits = task
    root = BASE if "base-toolchain" in repo else UNIFIED
    url = f"{root}/repos/standard/source/{source}"
    record = {"repo": repo, "sourcerpm": source, "url": url, "image_commits": sorted(commits - {""})}
    if not source.endswith(".src.rpm") or "/" in source:
        return record | {"status": "invalid SRPM name"}
    label = "base" if root == BASE else "unified"
    identity = indexed.get(label, {}).get(source)
    if identity:
        url, algorithm, expected, size = identity
        record.update(url=url, published_checksum=expected, published_checksum_type=algorithm, published_size=size)
    rpm = cache / f"{label}-{source}"
    saved = receipt_folder / f"{label}-{source}.json"
    if saved.is_file():
        previous = json.loads(saved.read_text())
        previous_spec = out / previous.get("spec", "")
        cached_digest = previous.get("srpm_sha256")
        is_verified = identity and algorithm == "sha256" and cached_digest == expected
        if previous.get("spec") and previous_spec.is_file() and (not identity or is_verified):
            vcs = previous["vcs"]
            return previous | record | {"spec_sha256": hashlib.sha256(previous_spec.read_bytes()).hexdigest(),
                               "published_checksum_match": bool(is_verified),
                               "matching_commit": vcs.rsplit("#", 1)[-1] in commits}
    try:
        historical = [old_specs[source, commit] for commit in sorted(commits) if (source, commit) in old_specs]
        if len(historical) == 1 and not rpm.exists():
            item, source_spec = historical[0]
            filename = f"{label}-{source.removesuffix('.src.rpm')}.spec"
            content = source_spec.read_bytes()
            (out / filename).write_bytes(content)
            return record | {"status": "cached spec matches current source revision", "vcs": item["vcs"],
                             "spec": filename, "matching_commit": True, "spec_origin_url": item["url"],
                             "spec_origin_srpm_sha256": item["sha256"],
                             "spec_sha256": hashlib.sha256(content).hexdigest()}
        if not rpm.exists():
            if identity and size > LIMIT:
                return record | {"status": "outside per-SRPM size budget", "bytes": size}
            temporary = rpm.with_suffix(".part")
            if identity and algorithm == "sha256" and size >= 64 << 20:
                prefix = Path(str(rpm) + ".part")
                if temporary.exists() and not prefix.exists() and temporary.stat().st_size < size:
                    temporary.rename(prefix)
                helper = RUN / "scripts" / "download-image.py"
                subprocess.run([sys.executable, helper, url, rpm, expected], check=True, timeout=720)
        if not rpm.exists():
            temporary = rpm.with_suffix(".part")
            with urlopen(url, timeout=25) as response:
                length = int(response.headers.get("Content-Length", "0"))
                if length > LIMIT:
                    return record | {"status": "outside per-SRPM size budget", "bytes": length}
                total = 0
                with temporary.open("wb") as handle:
                    for block in iter(lambda: response.read(1 << 20), b""):
                        total += len(block)
                        if total > LIMIT:
                            break
                        handle.write(block)
                if total > LIMIT:
                    temporary.unlink()
                    return record | {"status": "outside per-SRPM size budget", "bytes": total}
                if length and total != length:
                    raise ValueError(f"short response: {total}/{length} bytes")
            temporary.replace(rpm)
        with rpm.open("rb") as contents:
            digest = hashlib.file_digest(contents, "sha256").hexdigest()
        if identity:
            if algorithm == "sha256":
                metadata_digest = digest
            else:
                with rpm.open("rb") as contents:
                    metadata_digest = hashlib.file_digest(contents, algorithm).hexdigest()
            if metadata_digest != expected:
                return record | {"status": "SRPM differs from published checksum", "actual_checksum": metadata_digest}
        vcs = subprocess.check_output(["rpm", "-qp", "--nosignature", "--qf", "%{VCS}", rpm],
                                      text=True, stderr=subprocess.DEVNULL)
        with subprocess.Popen(["rpm2cpio", rpm], stdout=subprocess.PIPE) as payload:
            recipe = subprocess.check_output(["cpio", "-i", "--to-stdout", "--quiet", "*.spec"],
                                             stdin=payload.stdout, stderr=subprocess.DEVNULL)
            if payload.wait() or not recipe:
                raise ValueError("SRPM spec member unavailable")
        filename = f"{label}-{source.removesuffix('.src.rpm')}.spec"
        (out / filename).write_bytes(recipe)
        return record | {"status": "spec saved", "srpm_sha256": digest, "vcs": vcs, "spec": filename,
                         "published_checksum_match": bool(identity),
                         "spec_sha256": hashlib.sha256(recipe).hexdigest(),
                         "matching_commit": bool(commits - {""}) and vcs.rsplit("#", 1)[-1] in commits}
    except HTTPError as exc:
        return record | {"status": f"HTTP {exc.code}"}
    except (HTTPException, OSError, ValueError, subprocess.SubprocessError) as exc:
        return record | {"status": f"{type(exc).__name__}: {exc}"}


evidence = []
with ThreadPoolExecutor(max_workers=1) as pool:
    futures = [pool.submit(fetch, item) for item in sorted(requests.items())]
    for future in as_completed(futures):
        row = future.result()
        evidence.append(row)
        label = "base" if "base-toolchain" in row["repo"] else "unified"
        if row.get("spec"):
            (receipt_folder / f"{label}-{row['sourcerpm']}.json").write_text(json.dumps(row) + "\n")
        if len(evidence) % 25 == 0:
            print(f"{len(evidence)}/{len(requests)} recipes checked", flush=True)
evidence.sort(key=lambda row: (row["repo"], row["sourcerpm"]))
(out / "receipts.json").write_text(json.dumps(evidence, indent=2) + "\n")
print(f"{sum(bool(row.get('spec')) for row in evidence)}/{len(evidence)} source RPM specs saved")
