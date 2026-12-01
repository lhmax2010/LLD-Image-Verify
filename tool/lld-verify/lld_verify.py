#!/usr/bin/env python3
r"""
lld_verify.py - Which ELF files in a Tizen image were linked by LLD, and which were not.

Evidence rules (strongest first):
  1. LLD always writes "Linker: LLD <version>" into .comment of every non-relocatable
     output. If the shipped file still has .comment, read it directly.
  2. Tizen packaging may strip .comment. Verify the debug RPM member by GNU
     Build ID or the mirrored debuglink path and exact CRC.
  3. A surviving .comment (shipped or debuginfo) that carries compiler idents but no
     linker marker => NOT linked by LLD (GNU ld.bfd leaves no marker; gold leaves
     .note.gnu.gold-version, mold writes "mold ..."). Reported as NOT-LLD.
  4. Kernel modules and other relocatable objects (ld -r) never get the LLD marker:
     RELOCATABLE, settle with the kernel build log (LLVM=1 / LD=ld.lld).
  5. No .comment anywhere and no debuginfo => UNKNOWN; the build-log sweep and a
     rebuild are the only ways to settle these.

Requires Python 3.8+, debugfs (e2fsprogs) for ext4, mcopy (mtools) for FAT
and unmkinitramfs (initramfs-tools-core) for ramdisk images. Zstd-compressed
RPMs require the zstandard module, zstd or rpm2cpio. See README.md for the
full command with the published package list and image mount manifest.

Example:
  python3 lld_verify.py \
    --snapshot https://download.tizen.org/RBS/TIZEN/Tizen/Tizen-Unified-Toolchain/tizen-unified-toolchain_20261130.074219 \
    --image    https://download.tizen.org/RBS/TIZEN/Tizen/Tizen-Unified-Toolchain/tizen-unified-toolchain_20261130.074219/images/standard/tizen-headed-armv7l/tizen-unified-toolchain_20261130.074219_tizen-headed-armv7l.tar.gz \
    --out out-headed-armv7l
"""
import sys

if sys.version_info < (3, 8):
    sys.exit("lld_verify requires Python 3.8 or newer")

import argparse
import bz2
import csv
import gzip
import hashlib
import http.client
import io
import json
import lzma
import mmap
import os
import re
import shutil
import socket
import struct
import subprocess
import tarfile
import threading
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
import zlib
from collections import Counter, OrderedDict, defaultdict
from concurrent.futures import ThreadPoolExecutor

VERSION = "1.1.1"


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", file=sys.stderr, flush=True)


def hash_file(path, algorithm):
    digest = hashlib.new(algorithm)
    with open(path, "rb") as source:
        for block in iter(lambda: source.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


# --------------------------------------------------------------------------- fetch
class Fetcher:
    """Reads http(s) URLs (cached on disk) or local paths, so mirrors work too."""

    def __init__(self, cache_dir, retries=4, timeout=180):
        self.cache = cache_dir
        os.makedirs(cache_dir, exist_ok=True)
        self.retries = retries
        self.timeout = timeout
        self._locks = defaultdict(threading.Lock)
        self._guard = threading.Lock()

    @staticmethod
    def is_url(loc):
        return bool(re.match(r"^https?://", loc))

    @staticmethod
    def join(base, *parts):
        out = base.rstrip("/")
        for p in parts:
            out += "/" + p.strip("/")
        return out

    def _lock(self, key):
        with self._guard:
            return self._locks[key]

    def cache_path(self, loc):
        name = hashlib.sha1(loc.encode()).hexdigest()[:16] + "-" + os.path.basename(loc.rstrip("/"))[-80:]
        return os.path.join(self.cache, name)

    def get(self, loc, quiet=False, checksum=None):
        """Return a local file path for loc, or None if it does not exist (404)."""
        if not self.is_url(loc):
            return loc if os.path.exists(loc) else None
        dest = self.cache_path(loc)
        partial = dest + ".part"

        def verified(path):
            return checksum is None or hash_file(path, checksum[0]) == checksum[1]

        with self._lock(dest):
            if os.path.exists(dest):
                if verified(dest):
                    return dest
                log(f"cached checksum mismatch; redownloading {loc}")
                os.remove(dest)
            for attempt in range(1, self.retries + 1):
                try:
                    offset = os.path.getsize(partial) if os.path.exists(partial) else 0
                    if not quiet:
                        action = f"resume at byte {offset}" if offset else "download"
                        log(f"{action} {loc}")
                    try:
                        self._download(loc, partial, offset)
                    except urllib.error.HTTPError as exc:
                        with exc:
                            if exc.code == 404:
                                return None
                            if exc.code != 416 or not offset:
                                raise
                            if exc.headers.get("Content-Range") != f"bytes */{offset}":
                                os.remove(partial)
                                raise
                    if not verified(partial):
                        os.remove(partial)
                        raise ValueError("repository checksum mismatch")
                    os.replace(partial, dest)
                    return dest
                except (OSError, ValueError, http.client.HTTPException) as e:
                    err = e
                if attempt < self.retries:
                    time.sleep(2 * attempt)
            raise RuntimeError(f"cannot fetch {loc}: {err}")

    def _download(self, loc, partial, offset):
        headers = {"Accept-Encoding": "identity"}
        if offset:
            headers["Range"] = f"bytes={offset}-"
        request = urllib.request.Request(loc, headers=headers)
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            if response.status == 206:
                span = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", response.headers.get("Content-Range", ""))
                if not span:
                    raise ValueError("missing or malformed Content-Range")
                start, end, total = map(int, span.groups())
                if start != offset or not start <= end < total:
                    raise ValueError("unexpected Content-Range")
                mode = "ab"
                expected = end + 1
            elif response.status == 200:
                mode = "wb"
                length = response.headers.get("Content-Length")
                total = expected = int(length) if length is not None else None
            else:
                raise ValueError(f"unexpected HTTP status {response.status}")
            with open(partial, mode) as output:
                shutil.copyfileobj(response, output, 1 << 20)
            size = os.path.getsize(partial)
            if expected is not None and size != expected:
                if size > expected:
                    os.remove(partial)
                raise OSError(f"incomplete HTTP response ({size}/{expected} bytes)")
            if total is not None and size != total:
                raise OSError(f"partial HTTP range ({size}/{total} bytes)")

    def lines(self, loc, max_bytes=None, timeout=None):
        """Stream text lines without caching (build logs can be tens of MB)."""
        if not self.is_url(loc):
            if not os.path.exists(loc):
                return None
            fh = open(loc, "rb")
        else:
            try:
                fh = urllib.request.urlopen(loc, timeout=self.timeout if timeout is None else timeout)
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    return None
                raise

        def gen():
            n = 0
            with fh:
                for raw in fh:
                    n += len(raw)
                    yield raw.decode("utf-8", "replace").rstrip("\n")
                    if max_bytes and n > max_bytes:
                        return
        return gen()


def open_decompressed(path):
    with open(path, "rb") as f:
        head = f.read(6)
    if head[:2] == b"\x1f\x8b":
        return gzip.open(path, "rb")
    if head[:3] == b"BZh":
        return bz2.open(path, "rb")
    if head[:6] == b"\xfd7zXZ\x00":
        return lzma.open(path, "rb")
    if head[:4] == b"\x28\xb5\x2f\xfd":
        return zstd_stream(open(path, "rb"))
    return open(path, "rb")


def zstd_stream(raw):
    try:
        import zstandard  # type: ignore
        return zstandard.ZstdDecompressor().stream_reader(raw, read_across_frames=True)
    except ImportError:
        pass
    try:
        from compression import zstd  # Python 3.14+
        return zstd.ZstdFile(raw)
    except ImportError:
        pass
    if shutil.which("zstd"):
        p = subprocess.Popen(["zstd", "-dc"], stdin=raw, stdout=subprocess.PIPE)
        return p.stdout
    raise RuntimeError("zstd data: install python3-zstandard or the zstd CLI")


# --------------------------------------------------------------------------- ELF
ELF_TYPES = {1: "REL", 2: "EXEC", 3: "DYN", 4: "CORE"}
MACHINES = {3: "i386", 8: "mips", 20: "ppc", 21: "ppc64", 40: "arm", 62: "x86_64",
            183: "aarch64", 243: "riscv64", 137: "VideoCore", 93: "arc"}
WANTED = (".comment", ".note.gnu.build-id", ".note.gnu.gold-version", ".note.go.buildid", ".gnu_debuglink")


def parse_elf(path):
    """Minimal ELF reader: type, machine, .comment strings, build-id, gold/go notes."""
    with open(path, "rb") as f:
        ident = f.read(16)
        if len(ident) < 16 or ident[:4] != b"\x7fELF":
            return None
        cls, data = ident[4], ident[5]
        e = "<" if data == 1 else ">"
        if cls == 1:
            hdr = struct.unpack(e + "HHIIIIIHHHHHH", f.read(36))
            etype, mach, shoff, shentsize, shnum, shstrndx = hdr[0], hdr[1], hdr[5], hdr[10], hdr[11], hdr[12]
            shfmt, chfmt = e + "IIIIIIIIII", e + "III"
        elif cls == 2:
            hdr = struct.unpack(e + "HHIQQQIHHHHHH", f.read(48))
            etype, mach, shoff, shentsize, shnum, shstrndx = hdr[0], hdr[1], hdr[5], hdr[10], hdr[11], hdr[12]
            shfmt, chfmt = e + "IIQQQQIIQQ", e + "IIQQ"
        else:
            return None
        info = {"type": ELF_TYPES.get(etype, str(etype)), "machine": MACHINES.get(mach, str(mach)),
                "comments": [], "build_id": "", "gold": False, "go": False, "sections": 0,
                "debuglink": "", "debug_crc": ""}
        if not shoff:
            return info
        f.seek(shoff)
        first = struct.unpack(shfmt, f.read(shentsize)[:struct.calcsize(shfmt)])
        if shnum == 0:
            shnum = first[5]
        if shstrndx == 0xFFFF:
            shstrndx = first[6]
        if shnum > 65536 * 4:
            return info
        f.seek(shoff)
        secs = []
        for _ in range(shnum):
            secs.append(struct.unpack(shfmt, f.read(shentsize)[:struct.calcsize(shfmt)]))
        info["sections"] = len(secs)
        if shstrndx >= len(secs):
            return info
        st = secs[shstrndx]
        f.seek(st[4])
        strtab = f.read(st[5])

        def name_of(off):
            end = strtab.find(b"\0", off)
            return strtab[off:end if end >= 0 else None].decode("latin-1")

        for s in secs:
            nm = name_of(s[0])
            if nm not in WANTED:
                continue
            stype, sflags, soff, ssize = s[1], s[2], s[4], s[5]
            if nm == ".note.gnu.gold-version":
                info["gold"] = True
                continue
            if nm == ".note.go.buildid":
                info["go"] = True
                continue
            if stype == 8 or ssize == 0:  # SHT_NOBITS
                continue
            f.seek(soff)
            blob = f.read(min(ssize, 4 << 20))
            if sflags & 0x800:  # SHF_COMPRESSED
                chsz = struct.calcsize(chfmt)
                ctype = struct.unpack(chfmt, blob[:chsz])[0]
                if ctype != 1:
                    continue
                try:
                    blob = zlib.decompress(blob[chsz:])
                except zlib.error:
                    continue
            if nm == ".comment":
                seen = OrderedDict()
                for part in blob.split(b"\0"):
                    t = part.decode("utf-8", "replace").strip()
                    if t:
                        seen[t] = True
                info["comments"] = list(seen)
            elif nm == ".note.gnu.build-id" and len(blob) >= 12:
                namesz, descsz, ntype = struct.unpack(e + "III", blob[:12])
                off = 12 + ((namesz + 3) & ~3)
                info["build_id"] = blob[off:off + descsz].hex()
            elif nm == ".gnu_debuglink":
                end = blob.find(b"\0")
                offset = (end + 4) & ~3
                if end > 0 and offset + 4 <= len(blob):
                    info["debuglink"] = blob[:end].decode("utf-8", "replace")
                    info["debug_crc"] = f"{struct.unpack_from(e + 'I', blob, offset)[0]:08x}"
        return info


def linker_marker(comments):
    """Return (kind, version, raw) from .comment strings, or None."""
    for s in comments:
        m = re.match(r"Linker: (?:\S+ )?LLD (\S+)\s*(.*)", s)
        if m:
            return ("LLD", m.group(1), s)
    for s in comments:
        if s.startswith("Linker:"):
            return ("OTHER", s[7:].strip(), s)
        if re.match(r"mold \d", s):
            return ("MOLD", s.split()[1], s)
        if "MetaWare Linker" in s or "ARM Linker" in s:
            return ("OTHER", s, s)
    return None


def compiler_idents(comments):
    return [s for s in comments if re.match(r"^(GCC:|(?:.+ )?clang version |rustc version )", s)]


# --------------------------------------------------------------------------- RPM
def rpm_payload(path):
    """Return a file object over the RPM's decompressed cpio payload."""
    f = open(path, "rb")
    lead = f.read(96)
    if lead[:4] != b"\xed\xab\xee\xdb":
        raise ValueError(f"not an RPM: {path}")

    def header(pad):
        h = f.read(16)
        if h[:3] != b"\x8e\xad\xe8":
            raise ValueError(f"bad RPM header in {path}")
        nindex, hsize = struct.unpack(">II", h[8:16])
        f.seek(nindex * 16 + hsize, 1)
        if pad:
            f.seek((8 - (nindex * 16 + hsize) % 8) % 8, 1)

    header(True)   # signature
    header(False)  # main header
    start = f.tell()
    magic = f.read(6)
    f.seek(start)
    if magic[:2] == b"\x1f\x8b":
        return gzip.GzipFile(fileobj=f)
    if magic[:3] == b"BZh":
        return bz2.BZ2File(f)
    if magic[:6] == b"\xfd7zXZ\x00" or magic[:2] == b"\x5d\x00":
        return lzma.LZMAFile(f)
    if magic[:4] == b"\x28\xb5\x2f\xfd":
        try:
            return zstd_stream(f)
        except RuntimeError:
            if shutil.which("rpm2cpio"):
                f.close()
                return subprocess.Popen(["rpm2cpio", path], stdout=subprocess.PIPE).stdout
            raise
    if magic[:6] in (b"070701", b"070702"):
        return f
    raise ValueError(f"unknown RPM payload compression in {path}")


def cpio_entries(fh):
    """Yield (name, mode, data_reader) for a newc/crc cpio stream; reader must be consumed or skipped."""
    def readn(n):
        buf = b""
        while len(buf) < n:
            chunk = fh.read(n - len(buf))
            if not chunk:
                raise EOFError
            buf += chunk
        return buf
    pos = 0
    while True:
        try:
            hdr = readn(110)
        except EOFError:
            return
        pos += 110
        if hdr[:6] not in (b"070701", b"070702"):
            raise ValueError("bad cpio header")
        fields = [int(hdr[6 + 8 * i: 14 + 8 * i], 16) for i in range(13)]
        mode, fsize, nsize = fields[1], fields[6], fields[11]
        name = readn(nsize)[:-1].decode("utf-8", "replace")
        pos += nsize
        pad = (4 - pos % 4) % 4
        readn(pad)
        pos += pad
        if name == "TRAILER!!!":
            return
        state = {"read": False}

        def reader(destination=None, n=fsize, st=state):
            st["read"] = True
            if destination is not None:
                while n:
                    chunk = readn(min(n, 1 << 20))
                    destination.write(chunk)
                    n -= len(chunk)
                return
            return readn(n)
        yield name, mode, fsize, reader
        if not state["read"]:
            left = fsize
            while left:
                left -= len(readn(min(left, 1 << 20)))
        pos += fsize
        pad = (4 - pos % 4) % 4
        readn(pad)
        pos += pad


def extract_debug_files(rpm_path, wanted_paths, dest_dir):
    """Extract wanted .build-id paths (following symlinks to the real .debug) -> {path: local file}."""
    want = {p.lstrip("/"): p for p in wanted_paths}
    targets = {}  # archive path -> original wanted path
    found = {}
    for attempt in range(2):
        with rpm_payload(rpm_path) as fh:
            for name, mode, size, reader in cpio_entries(fh):
                n = name[2:] if name.startswith("./") else name.lstrip("/")
                kind = mode & 0o170000
                if n in want and kind == 0o120000:
                    link = reader().decode()
                    tgt = os.path.normpath(link.lstrip("/") if link.startswith("/") else os.path.join(os.path.dirname(n), link))
                    targets[tgt] = want[n]
                elif kind == 0o100000 and (n in want or n in targets) and size > 0:
                    orig = want.get(n) or targets[n]
                    key = rpm_path + "/" + orig
                    out = os.path.join(dest_dir, hashlib.sha1(key.encode()).hexdigest() + ".debug")
                    with open(out, "wb") as o:
                        reader(o)
                    found[orig] = out
        if len(found) == len(want) or not targets or attempt == 1:
            break
    return found


# --------------------------------------------------------------------------- repodata
class Repo:
    def __init__(self, fetcher, root, target, label):
        self.f = fetcher
        self.root = root
        self.label = label
        self.packages = Fetcher.join(root, "repos", target, "packages")
        self.debug = Fetcher.join(root, "repos", target, "debug")
        self.target = target

    def _md(self, base, kind):
        repomd = self.f.get(Fetcher.join(base, "repodata", "repomd.xml"), quiet=True)
        if not repomd:
            return None
        ns = {"r": "http://linux.duke.edu/metadata/repo"}
        for d in ET.parse(repomd).getroot().findall("r:data", ns):
            if d.get("type") == kind:
                return self.f.get(Fetcher.join(base, d.find("r:location", ns).get("href")))
        return None

    @staticmethod
    def _iter_packages(path):
        with open_decompressed(path) as fh:
            for ev, el in ET.iterparse(fh, events=("end",)):
                if el.tag.endswith("}package") or el.tag == "package":
                    yield el
                    el.clear()

    def owners(self, wanted_paths, debug=False, arch=None, installed=None):
        """Map wanted paths -> pkg info using filelists + primary (only matching pkgs kept)."""
        base = self.debug if debug else self.packages
        fl = self._md(base, "filelists")
        if not fl:
            return {}
        hits = defaultdict(list)
        for el in self._iter_packages(fl):
            pkgid = el.get("pkgid")
            if arch and el.get("arch") not in (arch, "noarch"):
                continue
            for c in el:
                if c.tag.endswith("file") and c.text in wanted_paths:
                    hits[c.text].append(pkgid)
        if not hits:
            return {}
        need = {pid for candidates in hits.values() for pid in candidates}
        pri = self._md(base, "primary")
        meta = {}
        for el in self._iter_packages(pri):
            pid = None
            info = {}
            for c in el:
                t = c.tag.split("}")[-1]
                if t == "checksum" and c.get("pkgid") == "YES":
                    pid = c.text
                    info["checksum"] = (c.get("type"), c.text)
                elif t == "name":
                    info["name"] = c.text
                elif t == "arch":
                    info["arch"] = c.text
                elif t == "version":
                    ep = c.get("epoch") or "0"
                    info["evr"] = (ep + ":" if ep != "0" else "") + f"{c.get('ver')}-{c.get('rel')}"
                elif t == "location":
                    info["href"] = c.get("href")
                elif t == "size":
                    info["size"] = int(c.get("package") or 0)
                elif t == "format":
                    for x in c:
                        if x.tag.endswith("sourcerpm"):
                            info["sourcerpm"] = x.text or ""
            if pid in need:
                info["repo"] = self.label
                info["root"] = self.root
                info["url"] = Fetcher.join(base, info.get("href", ""))
                meta[pid] = info
        result = {}
        for path, candidates in hits.items():
            choices = [meta[pid] for pid in dict.fromkeys(candidates) if pid in meta]
            if installed is not None:
                choices = [info for info in choices
                           if installed.get((info["name"], info["arch"])) == info["evr"].split(":")[-1]]
            if len(choices) == 1:
                result[path] = choices[0]
            elif debug and choices:
                result[path] = choices[0]
        return result


def base_from_build_xml(fetcher, root):
    bx = fetcher.get(Fetcher.join(root, "build.xml"), quiet=True)
    if not bx:
        return None
    try:
        r = ET.parse(bx).getroot()
    except ET.ParseError:
        return None
    for el in r.iter():
        if el.tag.endswith("base_id") and (el.text or "").strip():
            url = el.get("url") or ""
            return Fetcher.join(url, el.text.strip()) if url else None
    return None


# --------------------------------------------------------------------------- image
def ext4_label(img):
    with open(img, "rb") as f:
        f.seek(1024)
        sb = f.read(256)
    if len(sb) < 136 or sb[56:58] != b"\x53\xef":
        return None
    return sb[120:136].split(b"\0")[0].decode("latin-1")


def extract_image(src, work, fetcher, mounts=None):
    """Return extracted file trees and a list of partitions outside the scan."""
    if fetcher.is_url(src):
        url = src
        src = fetcher.get(url)
        if src is None:
            sys.exit(f"image not found: {url}")
    if os.path.isdir(src):
        return [("rootfs", src)], []
    parts = []
    skipped = []
    imgs = []

    def skip(partition, reason):
        log(f"warning: partition {partition} not scanned: {reason}")
        skipped.append({"partition": partition, "reason": reason})

    if not src.endswith(".img") and tarfile.is_tarfile(src):
        d = os.path.join(work, "imgs")
        os.makedirs(d, exist_ok=True)
        log(f"unpacking {os.path.basename(src)}")
        with tarfile.open(src) as t:
            for m in t:
                if m.isfile() and m.name.endswith(".img"):
                    out = os.path.join(d, os.path.basename(m.name))
                    if not os.path.exists(out):
                        with t.extractfile(m) as i, open(out + ".part", "wb") as o:
                            shutil.copyfileobj(i, o, 1 << 20)
                        os.replace(out + ".part", out)
                    imgs.append(out)
        if not imgs and mounts is None:
            skip(os.path.basename(src), "archive contains no .img partitions")
    else:
        imgs.append(src)
    def partition_name(img):
        name = os.path.basename(img)
        return name[:-4] if name.endswith(".img") else name

    if mounts is not None:
        missing = set(mounts) - {partition_name(img) for img in imgs}
        for partition in sorted(missing):
            skip(partition, "partition declared in the image manifest is missing from the archive")
    for img in sorted(imgs):
        partition = partition_name(img)
        label = ext4_label(img)
        if mounts is not None and partition not in mounts:
            skip(partition, "partition has no published mount mapping")
            continue
        with open(img, "rb") as source:
            head = source.read(5124)
        out = os.path.join(work, "fs", partition)
        if label is not None:
            cmd = ["debugfs", "-R", f'rdump / "{out}"', img]
            package = "e2fsprogs"
        elif head[510:512] == b"\x55\xaa" and (head[54:62].startswith(b"FAT") or head[82:90].startswith(b"FAT")):
            cmd = ["mcopy", "-s", "-i", img, "::*", out]
            package = "mtools"
        elif partition.startswith("ramdisk") and head.startswith(
                (b"070701", b"070702", b"\x1f\x8b", b"BZh", b"\xfd7zXZ\0",
                 b"\x28\xb5\x2f\xfd", b"\x02\x21\x4c\x18", b"\x04\x22\x4d\x18")):
            cmd = ["unmkinitramfs", img, out]
            package = "initramfs-tools-core"
        elif b"\x10\x20\xf5\xf2" in (head[1024:1028], head[5120:5124]):
            candidate = None
            with open(img, "rb") as file, mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as data:
                for signature in (b"\x7fELF", b"PK\x03\x04", b"!<arch>\n", b"\x1f\x8b\x08",
                                  b"\xfd7zXZ\x00", b"\x28\xb5\x2f\xfd"):
                    if data.find(signature) >= 0:
                        candidate = signature.hex()
                        break
            detail = f"candidate native or archive signature {candidate}" if candidate else "no recognized signature"
            skip(partition, f"F2FS contents were not inspected ({detail})")
            continue
        else:
            skip(partition, "unsupported partition format")
            continue
        if not os.path.isdir(out) or not os.listdir(out):
            if not shutil.which(cmd[0]):
                sys.exit(f"{cmd[0]} (install {package}) is required to extract partition {partition}")
            os.makedirs(out, exist_ok=True)
            log(f"extracting {partition} with {cmd[0]}")
            result = subprocess.run(cmd, capture_output=True, text=True)
            if result.returncode:
                raise RuntimeError(f"{cmd[0]} failed on {img}: {result.stderr[-3000:]}")
        parts.append((partition if mounts is not None else label or partition, out))
    return parts, skipped


def mount_map(parts):
    """Label -> mount point, from the rootfs /etc/fstab (LABEL=... lines)."""
    mp = {}
    for label, d in parts:
        fstab = os.path.join(d, "etc", "fstab")
        if os.path.isfile(fstab):
            for line in open(fstab, errors="replace"):
                a = line.split()
                if len(a) >= 2 and not a[0].startswith("#"):
                    if a[1] == "/":
                        mp[label] = "/"
                    if a[0].startswith("LABEL="):
                        mp[a[0][6:]] = a[1]
                    elif a[0].startswith("PARTLABEL="):
                        mp[a[0][10:]] = a[1]
            mp.setdefault(label, "/")
    return mp


def walk_elfs(parts, mounts):
    for label, d in parts:
        prefix = mounts.get(label)
        if prefix is None:
            prefix = "/" if len(parts) == 1 else "/" + label
            log(f"no fstab entry for partition '{label}', using prefix {prefix}")
        for dirpath, dirs, files in os.walk(d):
            for fn in files:
                p = os.path.join(dirpath, fn)
                if os.path.islink(p) or not os.path.isfile(p):
                    continue
                try:
                    with open(p, "rb") as fh:
                        if fh.read(4) != b"\x7fELF":
                            continue
                except OSError:
                    continue
                rel = os.path.relpath(p, d)
                ipath = os.path.normpath(os.path.join(prefix, rel))
                yield label, ipath, p


def path_variants(p):
    out = [p]
    for prefix in ("/mnt/initrd-recovery", "/mnt/initrd"):
        if p.startswith(prefix + "/"):
            out.append(p[len(prefix):])
            break
    for p in tuple(out):
        out.extend(usr_aliases(p))
    return list(dict.fromkeys(out))


def usr_aliases(p):
    out = []
    for a, b in (("/usr/lib/", "/lib/"), ("/usr/lib64/", "/lib64/"), ("/usr/bin/", "/bin/"), ("/usr/sbin/", "/sbin/")):
        if p.startswith(a):
            out.append(b + p[len(a):])
        elif p.startswith(b):
            out.append(a + p[len(b):])
    return out


# --------------------------------------------------------------------------- build logs
LOG_PATTERNS = [
    ("cc_export", re.compile(r"export CC=|\bCC=\S+-(gcc|clang)\b")),
    ("cmake_compiler", re.compile(r"compiler identification is")),
    ("meson_linker", re.compile(r"linker for the host machine")),
    ("fuse_ld", re.compile(r"-fuse-ld=\S+|--ld-path=\S+")),
    ("libtool_ld", re.compile(r"checking for ld used by")),
    ("gn_args", re.compile(r"\b(is_clang|use_lld|use_gold)\s*=\s*\w+")),
    ("kbuild", re.compile(r"\bLLVM=1\b|\bLD=\S*ld(\.lld|\.bfd)?\b|\bLD \[M\]")),
    ("gcc_link", re.compile(r"(?<!\S)\S+-g(cc|\+\+)\s.*\s-shared\b|collect2")),
    ("rustc_linker", re.compile(r"-C linker=|link-self-contained")),
    ("toolchain_root", re.compile(r"(keeping|installing|cumulate) (clang|llvm|clang-accel\S*|binutils|gcc|lld)-\d")),
]


def sweep_log(fetcher, url, max_mb, timeout, max_hits=3):
    key = hashlib.sha256(f"{url}\n{max_mb}\n{timeout}\n{max_hits}".encode()).hexdigest()
    cache = os.path.join(fetcher.cache, f"log-excerpts-v11-{key}.json")
    if os.path.isfile(cache):
        with open(cache, encoding="utf-8") as source:
            return json.load(source)
    hits = defaultdict(list)
    started = time.monotonic()
    size = 0
    i = 0
    timed_out = False
    # socket.timeout is only an alias of TimeoutError from Python 3.10 on.
    timeouts = (TimeoutError, socket.timeout)
    try:
        it = fetcher.lines(url, timeout=timeout)
        if it is None:
            hits = None
        else:
            try:
                for i, line in enumerate(it, 1):
                    size += len(line.encode("utf-8")) + 1
                    if size > max_mb << 20:
                        hits["truncated"].append(f"L{i}: excerpt scan reached {max_mb} MiB")
                        break
                    if time.monotonic() - started >= timeout:
                        hits["truncated"].append(f"L{i}: excerpt scan reached {timeout} s")
                        timed_out = True
                        break
                    for kind, rx in LOG_PATTERNS:
                        if len(hits[kind]) < max_hits and rx.search(line):
                            hits[kind].append(f"L{i}: {line.strip()[:240]}")
            finally:
                it.close()
    except timeouts:
        hits["truncated"].append(f"after L{i}: request timed out ({timeout} s limit)")
        timed_out = True
    except urllib.error.URLError as exc:
        if not isinstance(exc.reason, timeouts):
            raise
        hits["truncated"].append(f"after L{i}: request timed out ({timeout} s limit)")
        timed_out = True
    if timed_out:  # time limits depend on the network: do not cache, so a rerun can read further
        return hits
    temporary = cache + ".part"
    with open(temporary, "w", encoding="utf-8") as output:
        json.dump(hits, output)
    os.replace(temporary, cache)
    return hits


def toolchain_probe(fetcher, root, target, arch):
    url = Fetcher.join(root, "builddata", "buildlogs", target, arch, "succeeded", "llvm.buildlog.txt")
    it = fetcher.lines(url, max_bytes=8 << 20)
    if it is None:
        return None
    res = {"url": url, "release": "", "default_linker": "absent", "lines": []}
    for i, line in enumerate(it, 1):
        m = re.search(r"-DCLANG_DEFAULT_LINKER=(\S+)", line)
        if m:
            res["default_linker"] = m.group(1).strip("'\"")
            res["lines"].append(f"L{i}: {line.strip()[:200]}")
        m = re.search(r"Wrote: \S*/clang-(\d\S*?)\.[a-z0-9_]+\.rpm", line)
        if m:
            res["release"] = m.group(1)
        if "LLVM_ENABLE_PROJECTS" in line and len(res["lines"]) < 4:
            res["lines"].append(f"L{i}: {line.strip()[:200]}")
    return res


# --------------------------------------------------------------------------- main
ARCH_OF_MACHINE = {"aarch64": "aarch64", "arm": "armv7l", "x86_64": "x86_64", "i386": "i686", "riscv64": "riscv64"}
FOREIGN_RX = re.compile(r"Red Hat|Debian|Ubuntu|Linaro|crosstool|GCC: \(GNU\)")


def srpm_name(s):
    m = re.match(r"^(.*)-[^-]+-[^-]+\.src\.rpm$", s or "")
    return m.group(1) if m else (s or "")


def debug_paths(row):
    paths = []
    if row["build_id"]:
        bid = row["build_id"]
        paths.append(f"/usr/lib/debug/.build-id/{bid[:2]}/{bid[2:]}.debug")
    if row.get("debuglink"):
        name = os.path.basename(row["debuglink"])
        for path in path_variants(row["path"]):
            parent = os.path.dirname(path).rstrip("/")
            paths.append(f"/usr/lib/debug{parent}/{name}")
    return paths


def debug_keys(row):
    arch = ARCH_OF_MACHINE.get(row["machine"])
    for path in debug_paths(row):
        yield arch, path
        image_arch = row.get("target_arch")
        if image_arch and image_arch != arch and "/.build-id/" in path:
            yield image_arch, path


def match_debug(files, repos, fetcher, dbgdir, args):
    wanted = defaultdict(set)
    for r in files:
        if not r["verdict"]:
            for arch, path in debug_keys(r):
                wanted[arch].add(path)
    by_rpm = defaultdict(set)
    info_by_url = {}
    candidates = defaultdict(list)
    for repo in repos:
        for arch, paths in wanted.items():
            if not paths:
                continue
            log(f"debuginfo: reading {repo.label} {arch} for {len(paths)} candidate paths")
            for path, info in repo.owners(paths, debug=True, arch=arch).items():
                url = info["url"]
                by_rpm[url].add(path)
                info_by_url[url] = info
                candidates[arch, path].append(url)
    selected = {url: paths for url, paths in by_rpm.items()
                if not args.max_debug_rpm_mb or info_by_url[url].get("size", 0) <= args.max_debug_rpm_mb << 20}
    total = sum(info_by_url[url].get("size", 0) for url in selected)
    log(f"debuginfo: {len(selected)}/{len(by_rpm)} RPMs, {total / (1 << 30):.2f} GiB before cache")
    def job(item):
        url, paths = item
        result = {}
        try:
            local = fetcher.get(url, quiet=True, checksum=info_by_url[url]["checksum"])
            if not local:
                raise FileNotFoundError(url)
            extracted = extract_debug_files(local, paths, dbgdir)
            for path, debug in extracted.items():
                try:
                    parsed = parse_elf(debug)
                    if parsed is None:
                        continue
                    checksum = 0
                    with open(debug, "rb") as source:
                        for block in iter(lambda: source.read(1 << 20), b""):
                            checksum = zlib.crc32(block, checksum)
                    result[url, path] = parsed, f"{checksum:08x}"
                finally:
                    os.remove(debug)
            if Fetcher.is_url(url) and not args.keep_cache:
                os.remove(local)
        except Exception as exc:
            log(f"debuginfo failed {url}: {exc}")
        return result

    validated = {}
    with ThreadPoolExecutor(args.jobs) as executor:
        for number, records in enumerate(executor.map(job, selected.items()), 1):
            validated.update(records)
            if number % 100 == 0 or number == len(selected):
                log(f"debuginfo: {number}/{len(selected)} RPMs processed")
    for row in files:
        if row["verdict"]:
            continue
        for arch, path in debug_keys(row):
            for url in candidates[arch, path]:
                pair = validated.get((url, path))
                if pair is None:
                    continue
                parsed, crc = pair
                if row["build_id"] and row["build_id"] != parsed["build_id"]:
                    continue
                if row.get("debug_crc") and row["debug_crc"] != crc:
                    continue
                row["debug_rpm"] = url
                row["debug_path"] = path
                row["debug_comments"] = parsed["comments"]
                how = "debuglink CRC" if row.get("debug_crc") else "verified build-id"
                marker = linker_marker(parsed["comments"])
                if parsed["gold"]:
                    row["verdict"], row["linker"], row["evidence"] = "GOLD", "gold", f"debuginfo gold note ({how})"
                elif marker:
                    row["verdict"], row["linker"], row["evidence"] = marker[0], marker[2], f"debuginfo .comment ({how})"
                elif compiler_idents(parsed["comments"]):
                    row["verdict"], row["evidence"] = "NOT-LLD", f"debuginfo compiler ident only ({how})"
                if row["verdict"]:
                    break
            if row["verdict"]:
                break


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--image", action="append", required=True,
                    help="image .tar.gz/.tar, a partition .img, or an extracted rootfs dir (URL or path); repeatable")
    ap.add_argument("--snapshot", action="append", default=[],
                    help="snapshot root (URL or local mirror) holding repos/<target>/{packages,debug} and builddata/; repeatable")
    ap.add_argument("--package-list", action="append",
                    help="published .packages file, one per image in the same order")
    ap.add_argument("--image-manifest", action="append",
                    help="published MIC manifest.json, one per image in the same order")
    ap.add_argument("--no-base", action="store_true", help="do not add the Base snapshot named in build.xml")
    ap.add_argument("--target", default="standard")
    ap.add_argument("--expected-lld", default="", help="Tizen LLD version, e.g. 22.1.8 (default: most common)")
    ap.add_argument("--out", default="lld-verify-out")
    ap.add_argument("--work", default="lld-verify-work", help="cache + extracted images (several GB)")
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--no-debuginfo", action="store_true", help="skip debuginfo download (faster, more UNKNOWN)")
    ap.add_argument("--no-buildlogs", action="store_true", help="skip the build-log sweep")
    ap.add_argument("--log-max-mb", type=int, default=8, help="MiB read per package build log (default: 8)")
    ap.add_argument("--log-timeout", type=int, default=60, help="seconds per package log excerpt scan (default: 60)")
    ap.add_argument("--max-debug-rpm-mb", type=int, default=0,
                    help="skip debuginfo RPMs larger than this (0 = no limit); skipped files stay UNKNOWN")
    ap.add_argument("--keep-cache", action="store_true",
                    help="keep downloaded debuginfo RPMs (default: delete each after extracting its .debug files)")
    a = ap.parse_args()
    if a.log_max_mb < 1 or a.log_timeout < 1:
        ap.error("--log-max-mb and --log-timeout must be positive")
    if a.package_list and len(a.package_list) != len(a.image):
        ap.error("--package-list must be given once per --image")
    if a.image_manifest and len(a.image_manifest) != len(a.image):
        ap.error("--image-manifest must be given once per --image")

    os.makedirs(a.out, exist_ok=True)
    fetcher = Fetcher(os.path.join(a.work, "cache"))
    dbgdir = os.path.join(a.work, "debug")
    os.makedirs(dbgdir, exist_ok=True)

    # repos: given snapshots + their Base
    repos = []
    for i, root in enumerate(a.snapshot):
        repos.append(Repo(fetcher, root, a.target, os.path.basename(root.rstrip("/")) or f"repo{i}"))
        if not a.no_base:
            b = base_from_build_xml(fetcher, root)
            if b and b not in a.snapshot:
                log(f"Base for {repos[-1].label}: {b}")
                repos.append(Repo(fetcher, b, a.target, os.path.basename(b.rstrip("/"))))
    if not repos:
        log("no --snapshot given: owners, debuginfo and build logs will be unavailable")

    # 1. extract + walk
    files = []
    image_arches = {}
    installed = {}
    partitions_not_scanned = []
    for n, img in enumerate(a.image):
        iname = os.path.basename(img.rstrip("/"))
        for suf in (".tar.gz", ".tgz", ".tar", ".img"):
            if iname.endswith(suf):
                iname = iname[: -len(suf)]
        arch = re.search(r"(?:^|-)(armv7l|aarch64|x86_64|riscv64)(?:-|$)", iname)
        image_arches[iname] = arch.group(1) if arch else None
        if a.package_list:
            with open(a.package_list[n], encoding="utf-8") as package_list:
                fields = (row.split() for row in package_list)
                installed[iname] = {
                    tuple(parts[0].rsplit(".", 1)): parts[1]
                    for parts in fields if len(parts) >= 2 and "." in parts[0]
                }
        mounts = None
        if a.image_manifest:
            with open(a.image_manifest[n], encoding="utf-8") as image_manifest:
                mounts = {partition: mount for mount, partition
                          in json.load(image_manifest)["loop"]["partitions"].items()}
        parts, skipped = extract_image(img, os.path.join(a.work, f"img0-{iname[-60:]}"), fetcher, mounts)
        partitions_not_scanned.extend(dict(partition, image=iname) for partition in skipped)
        if mounts is None:
            mounts = mount_map(parts)
        cnt = 0
        for label, ipath, local in walk_elfs(parts, mounts):
            try:
                info = parse_elf(local)
            except Exception as e:
                info = {"type": "?", "machine": "?", "comments": [], "build_id": "", "gold": False,
                        "go": False, "error": str(e)}
            if info is None:
                continue
            h = hashlib.sha256()
            with open(local, "rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    h.update(chunk)
            files.append({"image": iname, "partition": label, "path": ipath, "local": local,
                          "target_arch": image_arches[iname],
                          "sha256": h.hexdigest(), **info})
            cnt += 1
        log(f"{iname}: {cnt} ELF files in {len(parts)} partition(s)")
    if not files:
        log("warning: no ELF files found in scanned partitions")

    # 2. owners
    wanted = defaultdict(set)
    for r in files:
        wanted[r["image"]].update(path_variants(r["path"]))
    owners = defaultdict(dict)
    for image, paths in wanted.items():
        for repo in repos:
            left = paths - owners[image].keys()
            if not left:
                break
            log(f"owners: reading {repo.label} filelists for {image}")
            owners[image].update(repo.owners(left, arch=image_arches[image], installed=installed.get(image)))
    for r in files:
        by_path = owners[r["image"]]
        r["owner"] = next((by_path[v] for v in path_variants(r["path"]) if v in by_path), None)

    # 3. classify from the shipped file
    for r in files:
        r["verdict"], r["linker"], r["evidence"], r["debug_rpm"] = "", "", "", ""
        if r.get("error"):
            r["verdict"], r["evidence"] = "UNREADABLE", r["error"]
        elif r["go"]:
            r["verdict"], r["evidence"] = "GO-LINKER", "shipped .note.go.buildid"
        elif r["gold"]:
            r["verdict"], r["linker"], r["evidence"] = "GOLD", "gold", "shipped .note.gnu.gold-version"
        else:
            m = linker_marker(r["comments"])
            if m:
                r["verdict"], r["linker"], r["evidence"] = m[0], m[2], "shipped .comment"
            elif r["type"] == "REL":
                r["verdict"], r["evidence"] = "RELOCATABLE", "ld -r output (kernel module/object): LLD writes no marker"
    # 4. Verify matching Build ID or .gnu_debuglink CRC before using debuginfo.
    if repos and not a.no_debuginfo:
        match_debug(files, repos, fetcher, dbgdir, a)
    for r in files:
        if not r["verdict"]:
            if compiler_idents(r["comments"]):
                r["verdict"], r["evidence"] = "NOT-LLD", "shipped compiler ident only (deduction)"
            else:
                has_key = bool(r["build_id"] or r.get("debuglink"))
                why = "no build-id or debuglink" if not has_key else "no verified debuginfo match"
                if a.no_debuginfo:
                    why = "debuginfo skipped"
                r["verdict"], r["evidence"] = "UNKNOWN", why

    # 5. split LLD into the expected (Tizen) build vs others (rust-lld, vendored toolchains)
    def lld_build(s):  # version, plus any "(...)" annotation that marks a vendored LLD (rust-lld, chromium)
        m = re.match(r"Linker: (?:\S+ )?LLD (\S+)\s*(.*)", s)
        return (m.group(1), m.group(2).strip()) if m else ("", "")
    lld_versions = Counter(lld_build(r["linker"]) for r in files if r["verdict"] == "LLD")
    plain = [v for v in lld_versions.most_common() if not v[0][1]]
    expected = a.expected_lld or (plain[0][0][0] if plain else "")
    for r in files:
        if r["verdict"] == "LLD" and lld_build(r["linker"]) != (expected, ""):
            r["verdict"] = "LLD-OTHER"
    mc = Counter(r["machine"] for r in files if r["type"] in ("EXEC", "DYN")) or Counter(r["machine"] for r in files)
    main_machine = mc.most_common(1)[0][0] if mc else ""
    gccv = Counter()
    for r in files:
        for s in r["comments"] + r.get("debug_comments", []):
            m = re.match(r"GCC: \(Tizen GCC (\d+\.\d+)", s)
            if m:
                gccv[m.group(1)] += 1
    main_gcc = gccv.most_common(1)[0][0] if gccv else ""
    for r in files:
        hints = []
        allc = r["comments"] + r.get("debug_comments", [])
        image_arch = image_arches[r["image"]]
        expected_machine = next((machine for machine, arch in ARCH_OF_MACHINE.items() if arch == image_arch),
                                main_machine)
        if r["machine"] != expected_machine:
            hints.append(f"foreign-arch:{r['machine']}")
        if any(FOREIGN_RX.search(s) for s in allc):
            hints.append("foreign-toolchain")
        old = {re.match(r"GCC: \(Tizen GCC (\d+\.\d+)", s).group(1) for s in allc
               if re.match(r"GCC: \(Tizen GCC (\d+\.\d+)", s)}
        if main_gcc and old and main_gcc not in old:
            hints.append("old-tizen-gcc")
        if not r["owner"]:
            hints.append("no-rpm-owner")
        r["hints"] = ";".join(hints)

    # 6. build-log sweep for packages with non-LLD / unknown files
    logrows = []
    bad = {"NOT-LLD", "GOLD", "UNKNOWN", "RELOCATABLE", "OTHER", "MOLD", "GO-LINKER", "LLD-OTHER"}
    if repos and not a.no_buildlogs:
        todo = OrderedDict()
        for r in files:
            if r["verdict"] in bad and r["owner"]:
                o = r["owner"]
                arch = o["arch"] if o["arch"] != "noarch" else (
                    image_arches[r["image"]] or ARCH_OF_MACHINE.get(main_machine, main_machine))
                key = (o["root"], arch, srpm_name(o.get("sourcerpm")))
                todo[key] = True
        log(f"build logs: sweeping {len(todo)} source package/arch logs")

        def ljob(key):
            root, arch, name = key
            url = Fetcher.join(root, "builddata", "buildlogs", a.target, arch, "succeeded", f"{name}.buildlog.txt")
            try:
                hits = sweep_log(fetcher, url, a.log_max_mb, a.log_timeout)
            except Exception as e:
                return [(name, arch, url, "error", str(e))]
            if hits is None:
                return [(name, arch, url, "missing", "no published build log")]
            rows = [(name, arch, url, k, v) for k, vs in hits.items() for v in vs]
            return rows or [(name, arch, url, "none", "no linker-related lines matched")]
        with ThreadPoolExecutor(a.jobs) as ex:
            for rows in ex.map(ljob, todo):
                logrows.extend(rows)

    # 7. toolchain probe (clang default linker in each Base llvm build)
    probes = []
    if files and repos and not a.no_buildlogs:
        arches = sorted({r["owner"]["arch"] for r in files if r["owner"] and r["owner"]["arch"] != "noarch"}
                        or {ARCH_OF_MACHINE.get(main_machine, main_machine)})
        for repo in repos:
            for arch in arches:
                try:
                    p = toolchain_probe(fetcher, repo.root, a.target, arch)
                except Exception as e:
                    p = {"url": repo.root, "release": "", "default_linker": f"error: {e}", "lines": []}
                if p:
                    probes.append((repo.label, arch, p))

    write_outputs(a, files, logrows, probes, expected, repos, image_arches, partitions_not_scanned)


def write_outputs(a, files, logrows, probes, expected, repos, images, partitions_not_scanned):
    cols = ["image", "partition", "path", "verdict", "linker", "evidence", "hints", "type", "machine",
            "rpm", "rpm_arch", "sourcerpm", "repo", "debug_rpm", "build_id", "sha256", "comments", "debug_comments", "debuglink", "debug_crc", "debug_path"]
    with open(os.path.join(a.out, "files.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(cols)
        for r in sorted(files, key=lambda x: (x["image"], x["path"])):
            o = r["owner"] or {}
            w.writerow([r["image"], r["partition"], r["path"], r["verdict"], r["linker"], r["evidence"], r["hints"],
                        r["type"], r["machine"], (o.get("name", "") + "-" + o.get("evr", "")) if o else "",
                        o.get("arch", ""), o.get("sourcerpm", ""), o.get("repo", ""), r["debug_rpm"], r["build_id"],
                        r["sha256"], " | ".join(r["comments"]), " | ".join(r.get("debug_comments", [])),
                        r.get("debuglink", ""), r.get("debug_crc", ""), r.get("debug_path", "")])

    order = ["LLD", "LLD-OTHER", "NOT-LLD", "GOLD", "MOLD", "OTHER", "GO-LINKER", "RELOCATABLE", "UNKNOWN", "UNREADABLE"]
    pk = defaultdict(lambda: {"c": Counter(), "rpms": set(), "repo": "", "hints": Counter(), "ex": {}})
    for r in files:
        o = r["owner"] or {}
        key = srpm_name(o.get("sourcerpm")) or "(no rpm owner)"
        e = pk[key]
        e["c"][r["verdict"]] += 1
        if o:
            e["rpms"].add(o["name"])
            e["repo"] = o["repo"]
        for h in filter(None, r["hints"].split(";")):
            e["hints"][h.split(":")[0]] += 1
        e["ex"].setdefault(r["verdict"], r["path"])

    def pverdict(c):
        nonlld = sum(c[k] for k in ("NOT-LLD", "GOLD", "MOLD", "OTHER", "GO-LINKER"))
        if nonlld and c["LLD"]:
            return "MIXED"
        if nonlld:
            return "NOT-LLD"
        if c["UNKNOWN"] or c["UNREADABLE"]:
            return "PARTLY-UNKNOWN" if c["LLD"] else "UNKNOWN"
        if c["RELOCATABLE"] and not c["LLD"]:
            return "RELOCATABLE-ONLY"
        if c["LLD-OTHER"] and not c["LLD"]:
            return "LLD-OTHER"
        return "LLD"
    prows = []
    for k, e in pk.items():
        prows.append([k, pverdict(e["c"]), e["repo"], sum(e["c"].values())] + [e["c"][v] for v in order] +
                     [";".join(f"{h}={n}" for h, n in e["hints"].items()), " ".join(sorted(e["rpms"])),
                      next((e["ex"][v] for v in order[1:] if v in e["ex"]), e["ex"].get("LLD", ""))])
    rank = {"NOT-LLD": 0, "MIXED": 1, "UNKNOWN": 2, "PARTLY-UNKNOWN": 3, "RELOCATABLE-ONLY": 4, "LLD-OTHER": 5, "LLD": 6}
    prows.sort(key=lambda x: (rank[x[1]], x[0]))
    with open(os.path.join(a.out, "packages.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["source_package", "package_verdict", "repo", "elf_files"] + order + ["hints", "binary_rpms", "example_non_lld_path"])
        w.writerows(prows)
    with open(os.path.join(a.out, "buildlog-evidence.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["source_package", "arch", "log_url", "kind", "line"])
        w.writerows(logrows)

    # summary (short enough to copy from a terminal)
    L = []
    L.append(f"lld_verify {VERSION}  images: {', '.join(sorted(images))}")
    L.append(f"repos: {', '.join(r.label for r in repos) or '(none)'}   expected Tizen LLD: {expected or '?'}")
    L.append("partitions not scanned:")
    if partitions_not_scanned:
        L.extend("  {image}: {partition}: {reason}".format(**row) for row in partitions_not_scanned)
    else:
        L.append("  (none)")
    for label, arch, p in probes:
        L.append(f"toolchain {label} {arch}: llvm Release {p['release'] or '?'}, CLANG_DEFAULT_LINKER(cmake)={p['default_linker']}")
    tot = Counter(r["verdict"] for r in files)
    uniq = Counter()
    seen = set()
    for r in files:
        if r["sha256"] not in seen:
            seen.add(r["sha256"])
            uniq[r["verdict"]] += 1
    L.append("")
    L.append(f"{'verdict':14s} {'instances':>9s} {'unique':>7s}")
    for v in order:
        if tot[v]:
            L.append(f"{v:14s} {tot[v]:9d} {uniq[v]:7d}")
    L.append(f"{'TOTAL':14s} {sum(tot.values()):9d} {sum(uniq.values()):7d}")
    for img in sorted({r["image"] for r in files}):
        c = Counter(r["verdict"] for r in files if r["image"] == img)
        n = sum(c.values())
        L.append(f"  {img}: LLD {c['LLD']}/{n} ({100.0 * c['LLD'] / n:.1f}%)  NOT-LLD {c['NOT-LLD'] + c['GOLD']}  "
                 f"UNKNOWN {c['UNKNOWN']}  RELOCATABLE {c['RELOCATABLE']}")
    pc = Counter(p[1] for p in prows)
    L.append("")
    L.append("source packages: " + ", ".join(f"{k} {pc[k]}" for k in rank if pc[k]))
    worst = [p for p in prows if p[1] in ("NOT-LLD", "MIXED")]
    if worst:
        L.append("")
        L.append("NOT-LLD / MIXED source packages (files not on LLD):")
        for p in worst[:60]:
            n_bad = p[4 + order.index("NOT-LLD")] + p[4 + order.index("GOLD")] + p[4 + order.index("OTHER")] + \
                p[4 + order.index("GO-LINKER")] + p[4 + order.index("MOLD")]
            L.append(f"  {p[0]:36s} {p[1]:7s} {n_bad:5d}  {p[-3][:40]}")
        if len(worst) > 60:
            L.append(f"  ... {len(worst) - 60} more in packages.csv")
    L.append("")
    L.append(f"outputs: {a.out}/files.csv  packages.csv  buildlog-evidence.csv")
    txt = "\n".join(L) + "\n"
    with open(os.path.join(a.out, "summary.txt"), "w") as fh:
        fh.write(txt)
    with open(os.path.join(a.out, "summary.json"), "w", encoding="utf-8") as fh:
        json.dump({"version": VERSION, "images": sorted(images), "expected_lld": expected,
                   "verdict_instances": dict(tot), "partitions_not_scanned": partitions_not_scanned},
                  fh, indent=2)
        fh.write("\n")
    print(txt)


if __name__ == "__main__":
    main()
