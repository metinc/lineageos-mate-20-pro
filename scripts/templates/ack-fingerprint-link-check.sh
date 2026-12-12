#!/system/bin/sh
# Runs inside the live TrustedCore guest's mount namespace.
set -eu
guest=$1
stock=$2
[ "$(readlink /proc/self/ns/mnt)" != "$(readlink /proc/1/ns/mnt)" ]
[ -c "$guest/dev/fingerprint" ]
[ "$(stat -f -c '%t' "$guest/sec_storage")" = ef53 ]
(cd "$stock"; sha256sum -c sha256sums >/dev/null)

runtime="$guest/lya-tee-runtime/biometric"
mkdir "$runtime"
cp -R "$stock/vendor" "$stock/legacy-vendor" "$runtime/"
config="$guest/linkerconfig/ld.config.txt"
{
    printf '%s\n' 'dir.lya-biometric = /lya-tee-runtime/biometric'
    cat "$config"
    cat <<'LINKER'

[lya-biometric]
namespace.default.isolated = false
namespace.default.search.paths = /apex/com.android.runtime/${LIB}/bionic:/lya-tee-runtime/biometric/legacy-vendor:/lya-tee-runtime/biometric/vendor/${LIB}:/lya-tee-runtime/legacy-vendor
LINKER
} > "$config.next"
chmod 0644 "$config.next"
mv "$config.next" "$config"

status=0
for elf in \
    vendor/bin/hw/vendor.huawei.hardware.biometrics.fingerprint@2.1-service \
    vendor/lib64/hw/udfingerprint.kirin980.so \
    vendor/bin/hw/android.hardware.gatekeeper@1.0-service \
    vendor/lib64/hw/android.hardware.gatekeeper@1.0-impl.so \
    vendor/lib64/hw/gatekeeper.kirin980.so; do
    printf 'Linking %s\n' "$elf"
    if ! chroot "$guest" /apex/com.android.runtime/bin/linker64 --list "/lya-tee-runtime/biometric/$elf"; then
        status=1
    fi
done
[ "$status" = 0 ]
echo STOCK_BIOMETRIC_LINK_CHECK_OK
