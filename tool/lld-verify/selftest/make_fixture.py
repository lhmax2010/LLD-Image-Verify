#!/usr/bin/env python3
"""Build a synthetic Tizen-like image + snapshot (Unified + Base) to test lld_verify.py."""
import gzip, hashlib, lzma, os, platform, shutil, struct, subprocess, sys, tarfile

T = os.path.abspath(sys.argv[1])
shutil.rmtree(T, ignore_errors=True)
B = f"{T}/build"; os.makedirs(B)


def sh(*a, **k):
    subprocess.run(a, check=True, **k)


open(f"{B}/a.c", "w").write("int f(int x){return x*3;}\n")
open(f"{B}/m.c", "w").write("#include <stdio.h>\nint main(){puts(\"hi\");return 0;}\n")
sh("clang", "-c", "-fPIC", "-O2", f"{B}/a.c", "-o", f"{B}/a.o")
sh("gcc", "-c", "-fPIC", "-O2", f"{B}/a.c", "-o", f"{B}/ag.o")
# good: clang + lld ; bad: gcc + bfd ; gold ; app (lld) ; rel (ld -r) ; other (bfd + fake rust-lld comment)
sh("clang", "-shared", "-fuse-ld=lld", "-Wl,--build-id", f"{B}/a.o", "-o", f"{B}/libgood.so")
sh("gcc", "-shared", "-fuse-ld=bfd", "-Wl,--build-id", f"{B}/ag.o", "-o", f"{B}/libbad.so")
sh("gcc", "-shared", "-fuse-ld=gold", "-Wl,--build-id", f"{B}/ag.o", "-o", f"{B}/libgold.so")
sh("clang", "-fuse-ld=lld", "-Wl,--build-id", f"{B}/m.c", "-o", f"{B}/app")
sh("ld", "-r", f"{B}/ag.o", "-o", f"{B}/mod.ko")
open(f"{B}/u.c", "w").write("int u(int x){return x+7;}\n")
sh("gcc", "-shared", "-fPIC", "-fuse-ld=bfd", "-Wl,--build-id", f"{B}/u.c", "-o", f"{B}/libunknown.so")
sh("gcc", "-shared", "-fuse-ld=bfd", "-Wl,--build-id", f"{B}/ag.o", "-o", f"{B}/tool.so")
open(f"{B}/rc", "wb").write(b"rustc version 1.90.0\0Linker: LLD 20.1.8 (/checkout/src/llvm-project/llvm abc)\0")
sh("objcopy", "--remove-section=.comment", "--add-section", f".comment={B}/rc",
   "--set-section-flags", ".comment=contents,readonly", f"{B}/tool.so", f"{B}/tool-other.so")
for name in ("libdebuglink-good.so", "libdebuglink-bad.so"):
    sh("clang", "-shared", "-fuse-ld=lld", "-Wl,--build-id=none", f"{B}/a.o", "-o", f"{B}/{name}")
    sh("objcopy", "--only-keep-debug", f"{B}/{name}", f"{B}/{name}.debug")


def buildid(p):
    out = subprocess.run(["readelf", "-n", p], capture_output=True, text=True).stdout
    return out.split("Build ID:")[1].split()[0]


def shipped(src, dst, keep_comment=False):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    a = ["strip", "--strip-all"] + ([] if keep_comment else ["-R", ".comment"]) + [src, "-o", dst]
    sh(*a)


R = f"{T}/root"; D = f"{T}/data"
shipped(f"{B}/libgood.so", f"{R}/usr/lib/libgood.so.1")
shipped(f"{B}/libbad.so", f"{R}/usr/lib/libbad.so.1")
shipped(f"{B}/libgold.so", f"{R}/usr/lib/libgold.so.1")
shipped(f"{B}/app", f"{R}/usr/bin/app")
shipped(f"{B}/libunknown.so", f"{R}/usr/lib/libunknown.so.1")
os.makedirs(f"{R}/usr/lib/modules/6.6/extra"); shutil.copy(f"{B}/mod.ko", f"{R}/usr/lib/modules/6.6/extra/mod.ko")
shipped(f"{B}/libbad.so", f"{R}/usr/lib/libbad-keep.so.1", keep_comment=True)   # .comment survives, no marker
shipped(f"{B}/tool-other.so", f"{D}/apps/x/lib/libtool.so", keep_comment=True)  # mounted at /opt
for name in ("libdebuglink-good.so", "libdebuglink-bad.so"):
    path = f"{R}/usr/lib/{name}"
    shipped(f"{B}/{name}", path)
    sh("objcopy", f"--add-gnu-debuglink={B}/{name}.debug", path)
    notes = subprocess.check_output(["readelf", "-n", path], text=True)
    assert "Build ID:" not in notes, path
with open(f"{B}/libdebuglink-bad.so.debug", "ab") as debug:
    debug.write(b"wrong CRC\n")
os.makedirs(f"{R}/etc"); open(f"{R}/etc/fstab", "w").write("LABEL=rootfs / ext4 defaults 0 0\nLABEL=system-data /opt ext4 defaults 0 2\n")
os.symlink("libgood.so.1", f"{R}/usr/lib/libgood.so")
open(f"{R}/usr/lib/notelf.txt", "w").write("x")

img = f"{T}/img"; os.makedirs(img)
sh("mke2fs", "-q", "-t", "ext4", "-L", "rootfs", "-d", R, f"{img}/rootfs.img", "16M")
sh("mke2fs", "-q", "-t", "ext4", "-L", "system-data", "-d", D, f"{img}/system-data.img", "8M")
open(f"{img}/boot.img", "wb").write(b"\xeb\x3c\x90MSDOS5.0" + b"\0" * 4096)
with tarfile.open(f"{T}/test-image_tizen-headed-armv7l.tar.gz", "w:gz") as t:
    for n in ("rootfs.img", "system-data.img", "boot.img"):
        t.add(f"{img}/{n}", arcname=n)


# ---- RPM + repodata writers
def cpio(entries):
    out = b""; ino = 1
    for name, mode, data in entries + [("TRAILER!!!", 0, b"")]:
        nb = name.encode() + b"\0"
        hdr = b"070701" + b"".join(b"%08X" % v for v in (ino, mode, 0, 0, 1, 0, len(data), 0, 0, 0, 0, len(nb), 0))
        out += hdr + nb; out += b"\0" * ((4 - len(out) % 4) % 4)
        out += data; out += b"\0" * ((4 - len(out) % 4) % 4); ino += 1
    return out


def rpm(path, entries, comp):
    lead = b"\xed\xab\xee\xdb" + b"\0" * 92
    hdr = b"\x8e\xad\xe8\x01" + b"\0" * 4 + struct.pack(">II", 0, 0)
    payload = cpio(entries)
    payload = gzip.compress(payload) if comp == "gz" else lzma.compress(payload)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "wb").write(lead + hdr + hdr + payload)


def repodata(base, pkgs):
    """pkgs: list of dict(name, arch, ver, rel, href, srpm, files)"""
    os.makedirs(f"{base}/repodata", exist_ok=True)
    pri = ['<?xml version="1.0"?><metadata xmlns="http://linux.duke.edu/metadata/common" xmlns:rpm="http://linux.duke.edu/metadata/rpm">']
    fl = ['<?xml version="1.0"?><filelists xmlns="http://linux.duke.edu/metadata/filelists">']
    for p in pkgs:
        pid = hashlib.sha256(p["href"].encode()).hexdigest()
        pri.append(f'<package type="rpm"><name>{p["name"]}</name><arch>{p["arch"]}</arch><version epoch="0" ver="{p["ver"]}" rel="{p["rel"]}"/>'
                   f'<checksum type="sha256" pkgid="YES">{pid}</checksum><location href="{p["href"]}"/>'
                   f'<format><rpm:sourcerpm>{p["srpm"]}</rpm:sourcerpm></format></package>')
        fl.append(f'<package pkgid="{pid}" name="{p["name"]}" arch="{p["arch"]}"><version epoch="0" ver="{p["ver"]}" rel="{p["rel"]}"/>'
                  + "".join(f"<file>{f}</file>" for f in p["files"]) + "</package>")
    pri.append("</metadata>"); fl.append("</filelists>")
    open(f"{base}/repodata/x-primary.xml.gz", "wb").write(gzip.compress("".join(pri).encode()))
    open(f"{base}/repodata/x-filelists.xml.xz", "wb").write(lzma.compress("".join(fl).encode()))
    open(f"{base}/repodata/repomd.xml", "w").write(
        '<?xml version="1.0"?><repomd xmlns="http://linux.duke.edu/metadata/repo">'
        '<data type="primary"><location href="repodata/x-primary.xml.gz"/></data>'
        '<data type="filelists"><location href="repodata/x-filelists.xml.xz"/></data></repomd>')


def dbgentries(srcbin, realpath):
    bid = buildid(srcbin)
    dpath = f"./usr/lib/debug{realpath}.debug"
    link = os.path.relpath(f"/usr/lib/debug{realpath}.debug", f"/usr/lib/debug/.build-id/{bid[:2]}")
    return bid, [(f"./usr/lib/debug/.build-id/{bid[:2]}/{bid[2:]}.debug", 0o120777, link.encode()),
                 (dpath, 0o100644, open(srcbin, "rb").read())], f"/usr/lib/debug/.build-id/{bid[:2]}/{bid[2:]}.debug"


U = f"{T}/snap/tizen-unified-toolchain_1"; BASE = f"{T}/snapbase/tizen-base-toolchain_1"
# unified packages: good, gold, app, unknown(no debuginfo), mod, libtool(other) ; base: bad
upk = [dict(name="good", arch="armv7l", ver="1", rel="1", href="armv7l/good-1-1.armv7l.rpm", srpm="good-1-1.src.rpm",
            files=["/usr/lib/libgood.so.1", "/usr/lib/libgood.so"]),
       dict(name="gold", arch="armv7l", ver="1", rel="1", href="armv7l/gold-1-1.armv7l.rpm", srpm="goldpkg-1-1.src.rpm",
            files=["/usr/lib/libgold.so.1"]),
       dict(name="app", arch="armv7l", ver="2", rel="0", href="armv7l/app-2-0.armv7l.rpm", srpm="app-2-0.src.rpm", files=["/usr/bin/app"]),
       dict(name="unk", arch="armv7l", ver="1", rel="1", href="armv7l/unk-1-1.armv7l.rpm", srpm="unk-1-1.src.rpm", files=["/usr/lib/libunknown.so.1"]),
       dict(name="kmod", arch="armv7l", ver="1", rel="1", href="armv7l/kmod-1-1.armv7l.rpm", srpm="linux-x-1-1.src.rpm",
            files=["/lib/modules/6.6/extra/mod.ko"]),   # filelists uses /lib: tests path variants
       dict(name="tool", arch="armv7l", ver="1", rel="1", href="armv7l/tool-1-1.armv7l.rpm", srpm="rust-tool-1-1.src.rpm", files=["/opt/apps/x/lib/libtool.so"])]
dpk = []
for name, src, real, comp, srpm in (("good-debuginfo", "libgood.so", "/usr/lib/libgood.so.1", "gz", "good-1-1.src.rpm"),
                                    ("gold-debuginfo", "libgold.so", "/usr/lib/libgold.so.1", "xz", "goldpkg-1-1.src.rpm"),
                                    ("app-debuginfo", "app", "/usr/bin/app", "gz", "app-2-0.src.rpm")):
    bid, ents, bpath = dbgentries(f"{B}/{src}", real)
    href = f"armv7l/{name}-1-1.armv7l.rpm"
    rpm(f"{U}/repos/standard/debug/{href}", ents, comp)
    dpk.append(dict(name=name, arch="armv7l", ver="1", rel="1", href=href, srpm=srpm, files=[bpath, ents[1][0][1:]]))
debug_arch = platform.machine()
for variant in ("good", "bad"):
    name = f"debuglink-{variant}"
    runtime_path = f"/usr/lib/lib{name}.so"
    debuginfo_path = f"/usr/lib/debug{runtime_path}.debug"
    debug_name = name + "-debuginfo"
    href = f"{debug_arch}/{debug_name}-1-1.{debug_arch}.rpm"
    with open(f"{B}/lib{name}.so.debug", "rb") as debug:
        rpm(f"{U}/repos/standard/debug/{href}", [("." + debuginfo_path, 0o100644, debug.read())], "gz")
    dpk.append(dict(name=debug_name, arch=debug_arch, ver="1", rel="1", href=href,
                    srpm=f"{name}-1-1.src.rpm", files=[debuginfo_path]))
    upk.append(dict(name=name, arch="armv7l", ver="1", rel="1", href=f"armv7l/{name}-1-1.armv7l.rpm",
                    srpm=f"{name}-1-1.src.rpm", files=[runtime_path]))
repodata(f"{U}/repos/standard/packages", upk)
repodata(f"{U}/repos/standard/debug", dpk)
os.makedirs(U, exist_ok=True)
open(f"{U}/build.xml", "w").write(f'<?xml version="1.0"?><build><id>tizen-unified-toolchain_1</id>'
                                  f'<base_id url="{T}/snapbase/">tizen-base-toolchain_1</base_id></build>')
L = f"{U}/builddata/buildlogs/standard/armv7l/succeeded"; os.makedirs(L)
open(f"{L}/goldpkg.buildlog.txt", "w").write("[ 1s] keeping clang-22.1.8-1.7\n[ 5s] + export CC=armv7l-tizen-linux-gnueabi-gcc CXX=armv7l-tizen-linux-gnueabi-g++\n[ 9s] g++ -shared -fuse-ld=gold -o libgold.so a.o\n")
open(f"{L}/unk.buildlog.txt", "w").write("[ 2s] checking for ld used by armv7l-tizen-linux-gnueabi-clang... /usr/bin/ld\n")
# base: bad (debuginfo in base)
repodata(f"{BASE}/repos/standard/packages", [dict(name="bad", arch="armv7l", ver="3", rel="1", href="armv7l/bad-3-1.armv7l.rpm",
                                                  srpm="badpkg-3-1.src.rpm", files=["/usr/lib/libbad.so.1", "/usr/lib/libbad-keep.so.1"])])
bid, ents, bpath = dbgentries(f"{B}/libbad.so", "/usr/lib/libbad.so.1")
# put the symlink AFTER the target to exercise the second pass
rpm(f"{BASE}/repos/standard/debug/armv7l/bad-debuginfo-3-1.armv7l.rpm", [ents[1], ents[0]], "xz")
repodata(f"{BASE}/repos/standard/debug", [dict(name="bad-debuginfo", arch="armv7l", ver="3", rel="1",
                                               href="armv7l/bad-debuginfo-3-1.armv7l.rpm", srpm="badpkg-3-1.src.rpm", files=[bpath])])
L = f"{BASE}/builddata/buildlogs/standard/armv7l/succeeded"; os.makedirs(L)
open(f"{L}/badpkg.buildlog.txt", "w").write("[ 3s] + export CC=armv7l-tizen-linux-gnueabi-clang\n[ 4s] checking for ld used by armv7l-tizen-linux-gnueabi-clang... /usr/bin/ld\n")
open(f"{L}/llvm.buildlog.txt", "w").write("[ 1s] cmake -DLLVM_ENABLE_PROJECTS=clang;lld -DLLVM_USE_LINKER=lld\n[ 99s] Wrote: /home/abuild/rpmbuild/RPMS/armv7l/clang-22.1.8-1.7.armv7l.rpm\n")
print("fixture ready:", T)
