#!/usr/bin/env python3
"""Download and verify the published manifests, package lists and file inventories."""

from concurrent.futures import ThreadPoolExecutor
import hashlib
from pathlib import Path
import re
import sys
from urllib.request import urlopen


def get(url):
    with urlopen(url, timeout=30) as reply:
        return reply.read()


root = sys.argv[1].rstrip("/") + "/"
out = Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
snapshot = root.rstrip("/").rsplit("/", 1)[-1]
(out / "build.xml").write_bytes(get(root + "build.xml"))
(out / "manifest.xml").write_bytes(get(root + f"builddata/manifest/{snapshot}_standard.xml"))
index = root + "images/standard/"
images = sorted(set(re.findall(r'href="(tizen-[^/"]+)/"', get(index).decode())))
requested = set(sys.argv[3:])
if requested - set(images):
    raise SystemExit(f"Missing images in {index}: {sorted(requested - set(images))}")


def download(image):
    directory = out / image
    directory.mkdir(exist_ok=True)
    prefix = index + image + "/"
    sums = get(prefix + "SHA256SUMS")
    (directory / "SHA256SUMS").write_bytes(sums)
    published = {line.split()[1]: line.split()[0] for line in sums.decode().splitlines()}
    image_name = next(name for name in published if name.endswith(".tar.gz"))
    (directory / "tar-url.txt").write_text(prefix + image_name + "\n")
    for local, remote in (("manifest.json", "manifest.json"),
                          ("packages", image_name.removesuffix(".tar.gz") + ".packages"),
                          ("files", image_name.removesuffix(".tar.gz") + ".files")):
        if remote in published:
            content = get(prefix + remote)
            if hashlib.sha256(content).hexdigest() != published[remote]:
                raise ValueError(f"Checksum mismatch: {prefix}{remote}")
            (directory / local).write_bytes(content)
    print(image, published[image_name], flush=True)


with ThreadPoolExecutor(max_workers=2) as pool:
    list(pool.map(download, sorted(requested) if requested else images))
