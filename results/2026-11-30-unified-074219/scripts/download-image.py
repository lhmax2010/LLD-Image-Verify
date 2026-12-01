#!/usr/bin/env python3
"""Resume one archive with at most four concurrent verified HTTP ranges."""

from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
from pathlib import Path
import shutil
import sys
import time
from urllib.request import Request, urlopen
import re


def byte_range(start, end, destination):
    for attempt in range(4):
        try:
            request = Request(url, headers={"Range": f"bytes={start}-{end}", "Accept-Encoding": "identity"})
            pending = destination.with_suffix(".incomplete")
            with urlopen(request, timeout=45) as response:
                content_range = response.headers.get("Content-Range", "")
                matched = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", content_range)
                if response.status != 206 or not matched or tuple(map(int, matched.groups()[:2])) != (start, end):
                    raise OSError(f"Unexpected range response: {response.status} {content_range}")
                with pending.open("wb") as output:
                    shutil.copyfileobj(response, output, 1 << 20)
            if pending.stat().st_size != end - start + 1:
                raise OSError(f"Short range {start}-{end}")
            pending.replace(destination)
            return int(matched[3])
        except (OSError, ValueError):
            if attempt == 3:
                raise
            time.sleep(1 + 2 * attempt)


url, output, expected_sha = sys.argv[1:]
output = Path(output)
prefix = Path(str(output) + ".part")
chunks = Path(str(output) + ".ranges")
chunks.mkdir(exist_ok=True)
first_byte = chunks / "probe"
total = byte_range(0, 0, first_byte)
start = prefix.stat().st_size if prefix.is_file() else 0
if start > total:
    raise SystemExit(f"Existing partial file is larger than the snapshot archive: {prefix}")
boundaries = [(offset, min(offset + (4 << 20), total) - 1, chunks / str(offset))
              for offset in range(start, total, 4 << 20)]
print(f"{output.name}: {start}/{total} bytes already received, {len(boundaries)} ranges", flush=True)


def get(item):
    low, high, target = item
    if target.is_file() and target.stat().st_size == high - low + 1:
        return
    if byte_range(low, high, target) != total:
        raise ValueError("Archive size changed during download")


with ThreadPoolExecutor(max_workers=4) as pool:
    for count, future in enumerate(as_completed([pool.submit(get, item) for item in boundaries]), 1):
        future.result()
        if count % 20 == 0 or count == len(boundaries):
            print(f"{count}/{len(boundaries)} ranges complete", flush=True)

joined = output.with_suffix(".joining")
with joined.open("wb") as destination:
    sources = ([prefix] if prefix.is_file() else []) + [item[2] for item in boundaries]
    for part in sources:
        with part.open("rb") as source:
            shutil.copyfileobj(source, destination, 1 << 20)
with joined.open("rb") as source:
    actual = hashlib.file_digest(source, "sha256").hexdigest()
if actual != expected_sha:
    raise SystemExit(f"SHA256 mismatch: {output.name}, got {actual}, expected {expected_sha}")
joined.replace(output)
for part in [first_byte, *sources]:
    part.unlink()
chunks.rmdir()
print(f"{output.name}: SHA256 verified ({total} bytes)", flush=True)
