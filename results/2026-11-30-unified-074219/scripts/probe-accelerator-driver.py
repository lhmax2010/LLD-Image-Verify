#!/usr/bin/env python3
"""Extract the early host Clang member, verify its digest and test driver resolution."""

import hashlib
import importlib.util
import json
import lzma
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
from urllib.request import urlopen

run = Path(__file__).resolve().parents[1]
evidence = run / "evidence/accelerator"
scratch = Path(sys.argv[1])
scratch.mkdir(parents=True, exist_ok=True)
spec = importlib.util.spec_from_file_location("verifier", run / "tool/patched/lld_verify.py")
tool = importlib.util.module_from_spec(spec)
sys.dont_write_bytecode = True
spec.loader.exec_module(tool)
receipts = {arch: json.loads((evidence / f"{arch}-compare.json").read_text())
            for arch in ("armv7l", "aarch64")}
member = "/emul/usr/bin/clang-22"
expected = {data["files"][member]["current"]["file_digest"] for data in receipts.values()}
if len(expected) != 1:
    raise SystemExit("Accelerator host Clang differs between package architectures")
digest = expected.pop()
binary = scratch / "clang-22"
if not binary.is_file():
    url = receipts["armv7l"]["url"]
    with urlopen(url, timeout=90) as rpm:
        lead = rpm.read(96)
        assert lead.startswith(b"\xed\xab\xee\xdb")
        for alignment in (True, False):
            hdr = rpm.read(16)
            assert hdr[:3] == b"\x8e\xad\xe8"
            entries, size = struct.unpack(">II", hdr[8:])
            length = entries * 16 + size
            rpm.read(length + (-length % 8 if alignment else 0))
        with lzma.LZMAFile(rpm) as payload:
            for name, mode, size, reader in tool.cpio_entries(payload):
                if "/" + name.removeprefix("./").lstrip("/") == member:
                    pending = binary.with_suffix(".part")
                    with pending.open("wb") as output:
                        reader(output)
                    pending.chmod(0o755)
                    pending.replace(binary)
                    break
with binary.open("rb") as source:
    actual = hashlib.file_digest(source, "sha256").hexdigest()
if actual != digest:
    raise SystemExit(f"Accelerated Clang SHA256 mismatch: {actual}")

for arch, triple in (("armv7l", "armv7l-tizen-linux-gnueabi"), ("aarch64", "aarch64-tizen-linux-gnu")):
    bindir = scratch / arch
    bindir.mkdir(exist_ok=True)
    driver = bindir / (triple + "-clang")
    if not driver.is_symlink():
        driver.symlink_to(binary)
    native = Path(sys.argv[2]) / f"{arch}-native"
    # A dry run needs executable lookup paths. The actual ARM RPM linkers are
    # present here for path resolution, with no invocation by the host Clang.
    for name in ("ld", "ld.lld"):
        path = bindir / name
        if not path.is_symlink():
            path.symlink_to(native / "usr/bin" / name)
    for name in ("clang.cfg", triple + "-clang.cfg"):
        config = native / "usr/bin" / name
        if config.is_file():
            shutil.copyfile(config, bindir / name)
    prefix = ["/lib64/ld-linux-x86-64.so.2", "--argv0", str(driver), str(binary), "-B" + str(bindir)]
    with (evidence / f"{arch}-accelerated-driver.txt").open("w") as output:
        print("Digest verified against both 0.4-1.2 RPM member tables:", digest, file=output)
        for flags in ([], ["--no-default-config"], ["-fuse-ld=lld"]):
            argv = prefix + ["--target=" + triple, *flags, "-###", str(native / "a.o"), "-o", "a"]
            print(json.dumps(argv), file=output, flush=True)
            process = subprocess.run(argv, cwd=bindir, capture_output=True, text=True)
            print(process.stderr, f"exit={process.returncode}", file=output, flush=True)
            if process.returncode:
                raise SystemExit(f"Accelerated Clang invocation failed for {arch}")
            if not re.search(r'"[^"]*/ld(?:\.lld)?"', process.stderr):
                raise SystemExit(f"No linker identified in accelerated Clang dry run for {arch}")
    print(arch, "accelerated Clang driver dry run passed", flush=True)
