#!/usr/bin/env python3
"""Run the exact published ARM Clang RPMs in private QEMU probe roots."""

import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import urljoin
from urllib.request import urlopen
import xml.etree.ElementTree as ET


def fetch(url, destination):
    if not destination.exists():
        temporary = destination.with_suffix(destination.suffix + ".part")
        with urlopen(url, timeout=60) as response, temporary.open("wb") as output:
            for block in iter(lambda: response.read(1 << 20), b""):
                output.write(block)
        temporary.replace(destination)
    return destination


base, scratch, evidence = sys.argv[1:]
scratch, evidence = Path(scratch), Path(evidence)
scratch.mkdir(parents=True, exist_ok=True)
evidence.mkdir(parents=True, exist_ok=True)
repo = base.rstrip("/") + "/repos/standard/packages/"
repomd = ET.parse(fetch(repo + "repodata/repomd.xml", scratch / "repomd.xml"))
primary = repomd.find(".//{*}data[@type='primary']")
metadata = fetch(urljoin(repo, primary.find("{*}location").get("href")), scratch / "primary.xml.gz")
assert hashlib.sha256(metadata.read_bytes()).hexdigest() == primary.findtext("{*}checksum")
names = {"clang", "llvm", "libllvm", "binutils", "binutils-libs", "glibc", "libgcc",
         "libstdc++", "libxml2", "zlib", "libzstd1", "rpm-build", "rpm"}
packages = {}
with gzip.open(metadata) as source:
    for package in ET.parse(source).findall("{*}package"):
        name, arch = package.findtext("{*}name"), package.findtext("{*}arch")
        if name in names:
            packages[name, arch] = package

for arch, libdir, qemu, triple in (
        ("armv7l", "lib", "qemu-arm-static", "armv7l-tizen-linux-gnueabi"),
        ("aarch64", "lib64", "qemu-arm64-static", "aarch64-tizen-linux-gnu")):
    root = scratch / (arch + "-native")
    root.mkdir(exist_ok=True)
    inputs = {}
    for name in sorted(names):
        package = packages.get((name, arch))
        if package is None:
            package = packages.get((name, "noarch"))
        if package is None:
            continue
        relative = package.find("{*}location").get("href")
        url = urljoin(repo, relative)
        rpm = fetch(url, scratch / Path(relative).name)
        digest = package.findtext("{*}checksum")
        with rpm.open("rb") as source:
            assert hashlib.file_digest(source, "sha256").hexdigest() == digest, rpm
        inputs[name] = {"url": url, "sha256": digest, "vcs": package.find("{*}version").get("vcs")}
        with subprocess.Popen(["rpm2cpio", rpm], stdout=subprocess.PIPE) as cpio:
            subprocess.run(["cpio", "-idmu", "--quiet", "--no-absolute-filenames"], cwd=root,
                           stdin=cpio.stdout, check=True)
            assert cpio.wait() == 0, rpm
    (evidence / f"{arch}-inputs.json").write_text(json.dumps(inputs, indent=2) + "\n")
    for name in ("lib", "lib64"):
        path = root / name
        if not path.exists() and not path.is_symlink() and (root / "usr" / name).is_dir():
            path.symlink_to("usr/" + name)
    loader_name = "ld-linux.so.3" if arch == "armv7l" else "ld-linux-aarch64.so.1"
    loader = root / "lib" / loader_name
    if loader.is_symlink() and loader.readlink().is_absolute():
        absolute = loader.readlink()
        guest_target = root / str(absolute).lstrip("/")
        if not guest_target.is_file():
            raise FileNotFoundError(guest_target)
        loader.unlink()
        loader.symlink_to(os.path.relpath(guest_target, loader.parent))
        (evidence / f"{arch}-loader-rebase.txt").write_text(
            f"{loader_name}: guest {absolute}; equivalent scratch symlink {loader.readlink()}\n")
    bindir = root / "usr/bin"
    definition_files = sorted(p for p in root.glob("usr/lib/rpm/**/*macros*") if p.is_file())
    linkers = ("clang.cfg", "clang++.cfg", triple + "-clang.cfg", triple + "-clang", "ld", "ld.lld", "ld.bfd")
    text = []
    for folder in (bindir, root / "usr" / triple / "bin"):
        for name in linkers:
            path = folder / name
            if path.is_symlink():
                text.append(f"{path.relative_to(root)} -> {path.readlink()}")
            if path.is_file():
                text.append(f"{path.relative_to(root)} SHA256 {hashlib.sha256(path.read_bytes()).hexdigest()}")
                if name.endswith(".cfg"):
                    text.append(path.read_text())
    for path in definition_files:
        for number, line in enumerate(path.read_text(errors="replace").splitlines(), 1):
            if re.search(r"fuse-ld|--ld-path|__global_ldflags|build_ldflags|rustflags|_toolchain|__cc ", line, re.I):
                text.append(f"{path.relative_to(root)}:{number}: {line}")
    (evidence / f"{arch}-configs-and-paths.txt").write_text("\n".join(text) + "\n")
    runner = [qemu, "-L", str(root), "-E", f"LD_LIBRARY_PATH={root}/usr/{libdir}",
              "-E", f"PATH={bindir}"]
    driver = bindir / (triple + "-clang")
    driver_arguments = []
    if not driver.is_file():
        driver = bindir / "clang"
        driver_arguments = [f"--target={triple}"]
    source = root / "a.c"
    source.write_text("int main(void) { return 0; }\n")
    obj = root / "a.o"
    commands = [
        runner + [driver, *driver_arguments, "--version"],
        runner + [driver, *driver_arguments, "-c", source, "-o", obj],
        runner + [driver, *driver_arguments, "-###", obj, "-o", root / "a"],
        runner + [driver, *driver_arguments, "--no-default-config", "-###", obj, "-o", root / "a"],
        runner + [driver, *driver_arguments, "-fuse-ld=lld", "-###", obj, "-o", root / "a"],
    ]
    with (evidence / f"{arch}-driver.txt").open("w") as out:
        for command in commands:
            command = list(map(str, command))
            print(json.dumps(command), file=out, flush=True)
            result = subprocess.run(command, stdout=out, stderr=out, cwd=root, timeout=90)
            print(f"exit={result.returncode}", file=out, flush=True)
            result.check_returncode()
    print(f"{arch}: {evidence / (arch + '-driver.txt')}", flush=True)
