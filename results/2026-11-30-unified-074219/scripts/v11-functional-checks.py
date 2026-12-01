#!/usr/bin/env python3
"""Exercise v1.1 transfer, partition and cache behavior with local fixtures."""

import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tool/v1.1/lld_verify.py"
spec = importlib.util.spec_from_file_location("verifier", SCRIPT)
tool = importlib.util.module_from_spec(spec)
sys.dont_write_bytecode = True
spec.loader.exec_module(tool)
PAYLOAD = b"some checksummed repository bytes\n" * 100


class Server(BaseHTTPRequestHandler):
    requests = []

    def log_message(self, *_):
        pass

    def do_GET(self):
        target = self.headers.get("Range")
        self.requests.append((self.path, target))
        offset = int(target.split("=")[1].rstrip("-")) if target and self.path != "/ignore" else 0
        if offset == len(PAYLOAD):
            self.send_response(416)
            self.send_header("Content-Range", f"bytes */{len(PAYLOAD)}")
            self.end_headers()
            return
        self.send_response(206 if offset else 200)
        if offset:
            self.send_header("Content-Range", f"bytes {offset}-{len(PAYLOAD)-1}/{len(PAYLOAD)}")
        self.send_header("Content-Length", str(len(PAYLOAD) - offset))
        self.end_headers()
        self.wfile.write(PAYLOAD[offset:])


def transfers(work):
    with ThreadingHTTPServer(("127.0.0.1", 0), Server) as http:
        worker = threading.Thread(target=http.serve_forever, daemon=True)
        worker.start()
        try:
            client = tool.Fetcher(str(work / "cache"), retries=1)
            expected = ("sha256", hashlib.sha256(PAYLOAD).hexdigest())
            for name, size in (("resume", 501), ("ignore", 501), ("complete", len(PAYLOAD)), ("bad", 0)):
                url = f"http://127.0.0.1:{http.server_port}/{name}"
                part = Path(client.cache_path(url) + ".part")
                if size:
                    part.write_bytes(PAYLOAD[:size] if name != "ignore" else b"x" * size)
                if name == "bad":
                    try:
                        client.get(url, checksum=("sha256", "0" * 64))
                    except RuntimeError as error:
                        assert "checksum mismatch" in str(error)
                        assert not part.exists() and not Path(client.cache_path(url)).exists()
                    else:
                        raise AssertionError("invalid checksum was accepted")
                else:
                    assert Path(client.get(url, checksum=expected)).read_bytes() == PAYLOAD
                    assert not part.exists()
                    assert Server.requests[-1] == ("/" + name, f"bytes={size}-")
            print("HTTP 206 append, 200 replacement, verified 416 completion and checksum rejection passed")
        finally:
            http.shutdown()
            worker.join()


def invoke(image, work, out):
    return subprocess.run([sys.executable, str(SCRIPT), "--image", str(image), "--work", str(work),
                           "--out", str(out), "--no-buildlogs"], capture_output=True, text=True,
                          env=dict(os.environ, PATH="/nonexistent"), timeout=30)


def partitions(work):
    empty = work / "opaque.img"
    empty.write_bytes(b"not a filesystem")
    f2fs = work / "f2fs.img"
    f2fs.write_bytes(b"\0" * 1024 + b"\x10\x20\xf5\xf2" + b"\0" * 6000 + b"\x7fELF")
    for image, reason in ((empty, "unsupported partition"), (f2fs, "signature 7f454c46")):
        out = work / f"out-{image.stem}"
        result = invoke(image, work / image.stem, out)
        assert result.returncode == 0, result.stderr
        record, = json.loads((out / "summary.json").read_text())["partitions_not_scanned"]
        assert reason in record["reason"] and reason in (out / "summary.txt").read_text()
    fat = bytearray(512)
    fat[54:62] = b"FAT16   "
    fat[510:512] = b"\x55\xaa"
    boot = work / "boot.img"
    boot.write_bytes(fat)
    ramdisk = work / "ramdisk.img"
    ramdisk.write_bytes(b"\x1f\x8b")
    for image, package in ((boot, "mtools"), (ramdisk, "initramfs-tools-core")):
        result = invoke(image, work / image.stem, work / f"out-{image.stem}")
        assert result.returncode == 1 and f"install {package}" in result.stderr, result.stderr
    print("Unknown and F2FS partitions are recorded, and missing extraction tools are named")


def log_limits(work):
    source = work / "package.log"
    source.write_bytes(b"x" * 65535 + b"\n" + (b"x" * 65535 + b"\n") * 16 + b"export CC=clang\n")
    client = tool.Fetcher(str(work / "log-cache"))
    assert "truncated" in tool.sweep_log(client, str(source), 1, 60)
    assert tool.sweep_log(client, str(source), 2, 60)["cc_export"]
    assert tool.sweep_log(client, str(source), 2, 70)["cc_export"]
    assert len(list((work / "log-cache").glob("log-excerpts-v11-*.json"))) == 3
    print("Log byte limits and distinct cache entries for both options passed")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="v11-checks.", dir=str(ROOT / "scratch")) as temporary:
        work = Path(temporary)
        transfers(work)
        partitions(work)
        log_limits(work)
