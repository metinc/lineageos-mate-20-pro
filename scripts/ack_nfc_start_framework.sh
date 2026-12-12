#!/system/bin/sh
# Migrate a retained data image from a profile that advertised no NFC feature.
set -eu
[ "$#" = 1 ]
[ "$(id -u)" = 0 ]
[ "$(cat /proc/sys/kernel/random/boot_id)" = "$1" ]
for attempt in $(seq 1 30); do
    [ "$(getprop sys.boot_completed)" = 1 ] && break
    sleep 1
done
[ "$(getprop sys.boot_completed)" = 1 ]
pm list features | grep -qx feature:android.hardware.nfc.any
registered() { service check nfc | grep -q ': found$'; }
if ! registered; then
    if pm list packages --user 0 -d | grep -qx package:com.android.nfc; then
        pm default-state --user 0 com.android.nfc
    fi
    receiver=com.android.nfc/.NfcBootCompletedReceiver
    pm default-state --user 0 "$receiver"
    am broadcast --user 0 -a android.intent.action.BOOT_COMPLETED -n "$receiver"
fi
registered
echo ACK_NFC_FRAMEWORK_REGISTERED
