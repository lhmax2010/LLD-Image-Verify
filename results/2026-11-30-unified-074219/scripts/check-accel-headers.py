#!/usr/bin/env python3
"""Compare the new accelerator's published RPM file digests with the cached prior RPM."""

import gzip
import json
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import urljoin
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

repo, primary, old, out = sys.argv[1:]
old, out = Path(old), Path(out)
out.mkdir(exist_ok=True, parents=True)
with gzip.open(primary) as source:
    packages = ET.parse(source).findall("{*}package")
query = "%{NAME}\t%{VERSION}-%{RELEASE}.%{ARCH}\t%{VCS}\t%{FILEDIGESTALGO}\n"
query += "[%{FILENAMES}\t%{FILEDIGESTS}\t%{FILELINKTOS}\n]"
pattern = re.compile(r"(?:/(?:clang(?:-\d+|\+\+)?|ld(?:\.lld|\.bfd)?|lld|[^/]+\.cfg)$"
                     r"|/(?:libLLVM|libclang-cpp)[^/]*\.so|(?:wrap|macro|config)(?:/|[^/]*)$)")


def header(path):
    result = subprocess.check_output(["rpm", "-qp", "--nosignature", "--nodigest", "--qf", query, path],
                                     stderr=subprocess.DEVNULL, text=True)
    lines = result.splitlines()
    records = {}
    for line in lines[1:]:
        name, digest, link = line.split("\t")
        if pattern.search(name):
            records[name] = {"file_digest": digest, "symlink": link}
    return lines[0], records


for arch in ("armv7l", "aarch64"):
    package = next(p for p in packages
                   if p.findtext("{*}name") == f"clang-accel-x86_64-{arch}" and p.findtext("{*}arch") == arch)
    url = urljoin(repo, package.find("{*}location").get("href"))
    hdr = out / f"{arch}-rpm.header"
    with urlopen(Request(url, headers={"Range": "bytes=0-4194303"}), timeout=60) as response:
        data = response.read(4194304)
        response_code = response.status
        hdr.write_bytes(data)
    current_id, current = header(hdr)
    earlier = next(old.glob(f"20261119.042539-clang-accel-x86_64-{arch}-*.{arch}.rpm"))
    old_id, old_members = header(earlier)
    diff = {}
    for filename in sorted(current.keys() | old_members.keys()):
        diff[filename] = {"current": current.get(filename), "previous": old_members.get(filename),
                          "identical": current.get(filename) == old_members.get(filename)}
    (out / f"{arch}-compare.json").write_text(json.dumps({
        "url": url, "http_status": response_code,
        "published_full_rpm_checksum": package.findtext("{*}checksum"),
        "header_read_bytes": len(data), "current_rpm": current_id, "previous_rpm": old_id,
        "files": diff,
    }, indent=2) + "\n")
    print(arch, current_id, {file: value["identical"] for file, value in diff.items()
                            if file.endswith(("/clang-22", "/ld.lld", ".cfg"))}, flush=True)
