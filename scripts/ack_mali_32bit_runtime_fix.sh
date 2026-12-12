#!/system/bin/sh
# Temporary diagnostic only; execute in Android PID1's mount namespace.
set -eu
[ "$#" = 1 ]
[ "$(id -u)" = 0 ]
[ "$(cat /proc/sys/kernel/random/boot_id)" = "$1" ]
[ "$(getenforce)" = Permissive ]
[ "$(sha256sum /system/lib/libz.so)" = '0ede9abd8a6f934c783df2ce35e7a72c47899084cecf652baf03e69a610d12b6  /system/lib/libz.so' ]
[ ! -e /vendor/lib/libz.so ]
[ ! -e /data/local/tmp/lya-vendor-lib32 ]
mkdir /data/local/tmp/lya-vendor-lib32
cp -a /vendor/lib/. /data/local/tmp/lya-vendor-lib32/
cp /system/lib/libz.so /data/local/tmp/lya-vendor-lib32/libz.so
chmod 0644 /data/local/tmp/lya-vendor-lib32/libz.so
mount --bind /data/local/tmp/lya-vendor-lib32 /vendor/lib
echo TEMP_EXEC_LIB32_READY
