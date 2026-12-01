#!/usr/bin/env python3
"""Save checksummed numbered compiler, Rust and Kbuild excerpts from published logs."""

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
import sys
from urllib.error import HTTPError
from urllib.request import urlopen

BASE = "https://download.tizen.org/snapshots/TIZEN/Tizen/Tizen-Base-Toolchain/tizen-base-toolchain_20261127.134540"
UNIFIED = "https://download.tizen.org/RBS/TIZEN/Tizen/Tizen-Unified-Toolchain/tizen-unified-toolchain_20261130.074219"
PATTERNS = [
    ("default-cmake", r"CLANG_DEFAULT_LINKER|LLVM_ENABLE_PROJECTS"),
    ("config", r"clang[^\s]*\.cfg|/(?:etc|usr/lib)/rpm/.*macros"),
    ("toolchain", r"(?:keeping|installing|cumulate) (?:gcc|glibc|binutils|llvm|clang|clang-accel|rust)(?:[^ ]*)-\d"),
    ("flags", r"export (?:LDFLAGS|CC|CXX|RUSTFLAGS)=|--ld-path=|-fuse-ld="),
    ("final-link", r"(?:/ld\.lld(?: |$)|(?:ld\.bfd|gnu ld|gold|lld) [\d.]+|(?:gcc|clang|g\+\+|clang\+\+)\s+.*-shared\b)"),
    ("rust", r"running.*rustc|(?:-C|--codegen)(?:[ =])link(?:er|er-flavor|-self-contained|[-_]arg)\b|rust-lld|gnu-cc"),
    ("kbuild-control", r"(?:export LLVM=|\bLLVM=1\b|CONFIG_(?:LD_IS_LLD|LLD_VERSION|CC_IS_CLANG)|\bLD=\S*ld)"),
    ("kbuild-module", r"\bLD \[M\]\s+\S+\.ko(?:\s|$)"),
    ("rpm", r"Wrote: .*\.(?:src\.)?rpm"),
]
MATCHERS = [(label, re.compile(expr, re.I)) for label, expr in PATTERNS]

out = Path(sys.argv[1])
out.mkdir(exist_ok=True, parents=True)
jobs = []
for arch in ("armv7l", "aarch64"):
    jobs.extend((kind, arch, package) for kind, packages in (
        ("base", ("llvm", "glibc", "util-linux", "tiff", "elfutils")),
        ("unified", ("linux-rpi", "rust", "rust-regex", "pkgmgr-server", "dbus", "json-glib", "angle",
                     "u-boot-tools", "gbs")),
    ) for package in packages)


def collect(item):
    kind, arch, package = item
    root = BASE if kind == "base" else UNIFIED
    url = f"{root}/builddata/buildlogs/standard/{arch}/succeeded/{package}.buildlog.txt"
    outfile = out / f"{kind}-{arch}-{package}.txt"
    counts = {label: 0 for label, _ in MATCHERS}
    digest = hashlib.sha256()
    end = 0
    try:
        with urlopen(url, timeout=45) as source, outfile.open("w") as dest:
            dest.write(url + "\n")
            for end, raw in enumerate(source, 1):
                digest.update(raw)
                text = raw.decode("utf-8", "replace").rstrip()
                for label, pattern in MATCHERS:
                    if pattern.search(text):
                        counts[label] += 1
                        limit = 1000 if label == "kbuild-module" else 30
                        if counts[label] <= limit:
                            dest.write(f"L{end} [{label}] {text[:4200]}\n")
        return {"kind": kind, "arch": arch, "package": package, "url": url, "status": 200,
                "sha256": digest.hexdigest(), "lines": end, "matches": counts}
    except (HTTPError, OSError) as exc:
        return {"kind": kind, "arch": arch, "package": package, "url": url,
                "status": getattr(exc, "code", None), "error": str(exc)}


with ThreadPoolExecutor(max_workers=2) as pool:
    results = list(pool.map(collect, jobs))
(out / "log-receipts.json").write_text(json.dumps(results, indent=2) + "\n")
print(f"{sum(row['status'] == 200 for row in results)}/{len(jobs)} logs read in full")
