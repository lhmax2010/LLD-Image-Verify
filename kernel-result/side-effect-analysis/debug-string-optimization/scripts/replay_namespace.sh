#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
current=$PWD
prior=$(realpath ../../phase12_controlled_benchmark)
light=$(realpath ../lightweight-linkage)
exec bwrap --unshare-user --uid 1000 --gid 1000 --ro-bind /usr /usr \
  --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64 \
  --dev /dev --proc /proc --ro-bind /sys /sys --tmpfs /tmp \
  --bind "$current" /debugmerge --ro-bind "$light" /light --ro-bind "$prior" /phase12 \
  --ro-bind "$prior/work/tool-overlays/emul" /emul \
  --ro-bind "$prior/work/replay/home/abuild" /home/abuild \
  --ro-bind "$prior/work/sdk/boot" /boot \
  --clearenv --setenv LC_ALL C --setenv TZ UTC --setenv PATH /usr/bin:/bin \
  --setenv PYTHONDONTWRITEBYTECODE 1 \
  --setenv LD_LIBRARY_PATH /light/work/llvm-sdk/usr/lib/x86_64-linux-gnu:/light/work/llvm-sdk/usr/lib/llvm-22/lib \
  --chdir /boot/kernel/devel/kernel-devel-arm-rpi4 -- "$@"
