#!/system/bin/sh
# Copy a hash-pinned archive from a read-only userdata mount to executable RAM.
set -eu
[ "$#" -ge 1 ] && [ "$#" -le 2 ]
boot_id=$1
version=${2:-v2}
case "$version" in
 v2) archive=gpu-diag-v2-2e94.tar.gz; digest=2e94b675a5b904039bf17c014c36887dea17f174afdab3e4334de06ff556c70a ;;
 v3) archive=gpu-diag-v3-8dfc.tar.gz; digest=8dfccc448746b648e89c4ac5309fd04aaf294e96ac867a63e49ce762678a2efe ;;
 *) exit 1 ;;
esac
tb() { /system/bin/toybox "$@"; }
[ "$(tb id -u)" = 0 ]
[ "$(tb cat /proc/sys/kernel/random/boot_id)" = "$boot_id" ]
[ "$(tb cat /proc/sys/kernel/tainted)" = 0 ]
[ "$(tb blockdev --getro /dev/sdd)" = 1 ]
[ "$(tb blockdev --getro /dev/sdd40)" = 1 ]
[ "$(tb blockdev --getro /dev/sdd42)" = 1 ]
[ "$(tb sha256sum /dev/sdd40)" = '8a541816a60aa78303e3351284b20371c2662b997d2be3dd24ddd6e043248689  /dev/sdd40' ]
[ "$(tb sha256sum /dev/sdd42)" = '47f221caf4cab1a2dfbe9fd77a22a5545735fd46a0564631eae9cb1a291fbf25  /dev/sdd42' ]
stage=/mnt/lya-gpu-diag-stage
dest=/tmp/lya-gpu-diag-$version
[ ! -e "$stage" ] && [ ! -e "$dest" ]
tb mkdir -p "$stage" "$dest/bin" "$dest/lib64"
mounted=0
cleanup() { if [ "$mounted" = 1 ]; then tb umount "$stage" || true; fi; }
trap cleanup EXIT
tb mount -t f2fs -o ro,norecovery,nosuid,nodev,noexec /dev/sdd67 "$stage"
mounted=1
src="$stage/unencrypted/lya-ack/$archive"
[ "$(tb sha256sum "$src" | tb cut -d ' ' -f 1)" = "$digest" ]
tb cp "$src" "$dest/archive.tar.gz"
tb umount "$stage"
mounted=0
[ "$(tb sha256sum "$dest/archive.tar.gz" | tb cut -d ' ' -f 1)" = "$digest" ]
tb gzip -dc "$dest/archive.tar.gz" | tb tar -xf - -C "$dest"
tb chmod 0755 "$dest/bin/linker64" "$dest/bin/gpu-scanout-test"
set +e
LD_LIBRARY_PATH="$dest/lib64" "$dest/bin/linker64" "$dest/bin/gpu-scanout-test" > "$dest/usage.txt" 2>&1
status=$?
set -e
[ "$status" = 64 ]
tb grep -F 'usage:' "$dest/usage.txt" >/dev/null
[ "$(tb cat /proc/sys/kernel/random/boot_id)" = "$boot_id" ]
echo GPU_DIAG_BUNDLE_STAGED_AND_EXECUTABLE
