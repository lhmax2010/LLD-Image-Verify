#!/usr/bin/env python3
"""Run the published ARMv7l Clang and LLD in isolated userspace probe roots."""

import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from urllib.parse import urljoin
from urllib.request import urlopen
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "evidence/base-series"
WORK = ROOT / "scratch/base-series-probes"
TRIPLE = "armv7l-tizen-linux-gnueabi"
NAMES = {"clang", "llvm", "libllvm", "glibc", "libgcc", "libstdc++", "libxml2",
         "zlib", "libzstd1", "binutils", "binutils-libs", "libffi", "libncurses"}


def sha256(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def acquire(url, digest, name):
    path = WORK / f"{digest[:16]}-{name}"
    if not path.exists() or sha256(path) != digest:
        temporary = path.with_suffix(path.suffix + ".part")
        with urlopen(url, timeout=45) as source, temporary.open("wb") as dest:
            shutil.copyfileobj(source, dest, 1 << 20)
        assert sha256(temporary) == digest, url
        temporary.replace(path)
    return path


def extract(rpm, root, names):
    with subprocess.Popen(["rpm2cpio", rpm], stdout=subprocess.PIPE) as payload:
        subprocess.run(["cpio", "-idmu", "--quiet", "--no-absolute-filenames", *names],
                       cwd=root, stdin=payload.stdout, check=True)
        assert payload.wait() == 0


def probe(record, emulator):
    snapshot = record["snapshot"]
    root = WORK / snapshot
    root.mkdir(parents=True, exist_ok=True)
    repo = record["origin"] + "repos/standard/packages/"
    meta = acquire(record["primary"], record["primary_sha256"], "primary.xml.gz")
    packages = {}
    with gzip.open(meta, "rb") as source:
        for package in ET.parse(source).findall("{*}package"):
            name, arch = package.findtext("{*}name"), package.findtext("{*}arch")
            if arch == "armv7l" and name in NAMES:
                packages[name] = package
    receipt = OUT / f"{snapshot}-armv7l-inputs.json"
    previous = json.loads(receipt.read_text()) if receipt.exists() else {}
    inputs = {}
    for name, package in sorted(packages.items()):
        href = package.find("{*}location").get("href")
        url, digest = urljoin(repo, href), package.findtext("{*}checksum")
        inputs[name] = {"url": url, "sha256": digest, "vcs": package.find("{*}version").get("vcs")}
        if previous.get(name) != inputs[name] or not (root / "usr/bin/clang").exists():
            rpm = acquire(url, digest, Path(href).name)
            extract(rpm, root, ("./usr/bin/ld.lld", "./usr/bin/lld") if name == "llvm" else ())
    receipt.write_text(json.dumps(inputs, indent=2) + "\n")
    lib = root / "lib"
    if not lib.exists():
        lib.symlink_to("usr/lib")
    loader = lib / "ld-linux.so.3"
    if loader.is_symlink() and loader.readlink().is_absolute():
        equivalent = root / str(loader.readlink()).lstrip("/")
        loader.unlink()
        loader.symlink_to(os.path.relpath(equivalent, loader.parent))
    bindir = root / "usr/bin"
    driver = bindir / (TRIPLE + "-clang")
    options = []
    if not driver.is_file():
        driver = bindir / "clang"
        options = [f"--target={TRIPLE}"]
    common = [emulator, "-L", str(root), "-E",
              f"LD_LIBRARY_PATH={root}/usr/lib:{root}/lib", "-E", f"PATH={bindir}"]
    (root / "a.c").write_text("int main(void) { return 0; }\n")
    links = []
    with (OUT / f"{snapshot}-armv7l-driver.txt").open("w") as stream:
        for name in ("clang.cfg", "ld", "ld.lld"):
            path = bindir / name
            if path.is_file():
                print(f"{name} SHA256 {sha256(path)}", file=stream)
                if name.endswith(".cfg"):
                    print(path.read_text(), end="", file=stream)
        for flags in (["--version"], ["-c", "a.c", "-o", "a.o"], ["-###", "a.o", "-o", "a"],
                      ["--no-default-config", "-###", "a.o", "-o", "a"],
                      ["-fuse-ld=lld", "-###", "a.o", "-o", "a"]):
            command = common + [str(driver), *options, *flags]
            execution = subprocess.run(command, cwd=root, capture_output=True, text=True, timeout=240)
            print(json.dumps(command), execution.stdout, execution.stderr, f"exit={execution.returncode}",
                  sep="\n", file=stream, flush=True)
            execution.check_returncode()
            if "-###" in flags:
                matches = re.findall(r'^\s*"([^"]*/(?:ld(?:\.lld|\.bfd)?))"', execution.stderr, flags=re.M)
                assert len(matches) == 1, execution.stderr
                selected = Path(matches[0])
                links.append({"options": flags, "linker": selected.name,
                              "path": str(selected), "sha256": sha256(selected) if selected.is_file() else ""})
    print(snapshot, links[0]["linker"], flush=True)
    return links


if __name__ == "__main__":
    qemu = sys.argv[1]
    selected = sys.argv[2:]
    rows = {row["snapshot"]: row for row in json.loads((OUT / "catalog.json").read_text())}
    WORK.mkdir(parents=True, exist_ok=True)
    results = {}
    for name in selected:
        results[name] = probe(rows[name], qemu)
        (OUT / "armv7l-driver-results.json").write_text(json.dumps(results, indent=2) + "\n")
