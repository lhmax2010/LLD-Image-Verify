export LC_ALL=C
for f in /proc/device-tree/model /sys/firmware/devicetree/base/model /etc/tizen-release /etc/info.ini /etc/os-release /etc/image-info /etc/tizen-build-id; do
  printf '\n=== %s ===\n' "$f"
  if [ -r "$f" ]; then
    case "$f" in */model) tr -d '\000' < "$f"; printf '\n';; *) cat "$f";; esac
  else
    printf 'unavailable\n'
  fi
done
printf '\n=== uname -a ===\n'; uname -a
printf '\n=== /proc/version ===\n'; cat /proc/version
printf '\n=== whoami and id ===\n'; whoami; id
