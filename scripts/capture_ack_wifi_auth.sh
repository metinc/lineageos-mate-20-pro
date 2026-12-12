#!/usr/bin/env bash
# Capture management exchange and AP beacons with an idle host Wi-Fi card.
# Run as root; the adapter must be down and is returned to managed/down state.
set -euo pipefail
umask 077
snaplen=512

if (( $# < 2 || $# > 4 )); then
    echo "Usage: sudo $0 <AP-BSSID> <duration-seconds> [6|36] [phone-MAC]" >&2
    exit 2
fi
bssid=$1
duration=$2
channel=${3:-36}
case "$channel" in
    6) frequency=2437 ;;
    36) frequency=5180 ;;
    *) echo "Only channels 6 and 36 are supported." >&2; exit 2 ;;
esac
station=${4:-}
if [[ -n $station && ! $station =~ ^([[:xdigit:]]{2}:){5}[[:xdigit:]]{2}$ ]]; then
    echo 'Invalid phone MAC.' >&2; exit 2;
fi
iface=wlan0
root=$(cd -- "$(dirname -- "$0")/.." && pwd -P)
out="$root/work/ack-wifi-auth-capture.pcap"

[[ $EUID == 0 ]] || { echo 'Root is required for monitor mode.' >&2; exit 1; }
[[ $bssid =~ ^([[:xdigit:]]{2}:){5}[[:xdigit:]]{2}$ ]] || { echo 'Invalid BSSID.' >&2; exit 2; }
[[ $duration =~ ^[0-9]+$ ]] && (( duration >= 10 && duration <= 300 )) || {
    echo 'Duration must be 10–300 seconds.' >&2; exit 2;
}
for tool in ip iw rfkill tcpdump timeout flock grep tee; do
    command -v "$tool" >/dev/null || { echo "Missing $tool." >&2; exit 1; }
done
[[ -d /sys/class/net/$iface ]] || { echo "Missing $iface." >&2; exit 1; }
exec 9>"$root/work/.ack-wifi-auth-capture.lock"
flock -n 9 || { echo 'Another authentication capture is already running.' >&2; exit 1; }
[[ $(cat "/sys/class/net/$iface/operstate") == down ]] || {
    echo "$iface must be unused and down before capture." >&2; exit 1;
}
[[ ! -e $out && ! -L $out && ! -e $out.adapter.txt && ! -L $out.adapter.txt ]] || { echo "Capture already exists: $out" >&2; exit 1; }
shopt -s nullglob
rfkill_nodes=("/sys/class/net/$iface/phy80211/"rfkill*)
[[ ${#rfkill_nodes[@]} == 1 ]] || { echo 'Expected one adapter RF-kill switch.' >&2; exit 1; }
rfkill_node=${rfkill_nodes[0]}
rfkill_id=${rfkill_node##*rfkill}
[[ $(cat "$rfkill_node/hard") == 0 ]] || { echo 'WLAN is hardware blocked.' >&2; exit 1; }
was_soft_blocked=$(cat "$rfkill_node/soft")

restore() {
    ip link set "$iface" down || true
    iw dev "$iface" set type managed || true
    if [[ $was_soft_blocked == 1 ]]; then
        rfkill block "$rfkill_id" || true
    fi
    if [[ -f $out && -n ${SUDO_UID:-} && -n ${SUDO_GID:-} ]]; then
        chown "$SUDO_UID:$SUDO_GID" "$out" || true
    fi
    if [[ -f $out.adapter.txt && -n ${SUDO_UID:-} && -n ${SUDO_GID:-} ]]; then
        chown "$SUDO_UID:$SUDO_GID" "$out.adapter.txt" || true
    fi
}
trap restore EXIT
if [[ $was_soft_blocked == 1 ]]; then
    rfkill unblock "$rfkill_id"
fi
ip link set "$iface" down
iw dev "$iface" set type monitor
if [[ -n $station ]]; then
    iw dev "$iface" set monitor control otherbss
    # Header-only phone data capture; retain complete short auth/ACK frames.
    snaplen=96
fi
ip link set "$iface" up
iw dev "$iface" set channel "$channel"
iw dev "$iface" info | tee "$out.adapter.txt"
iw dev "$iface" info | grep -q "channel $channel ($frequency MHz)" || {
    echo "Adapter did not select channel $channel." >&2; exit 1;
}
echo "Capturing AP beacons and management exchange for $bssid on channel $channel for $duration seconds."
echo "Output: $out"
capture_filter="type mgt and wlan addr3 $bssid and (subtype beacon or subtype auth or subtype assoc-req or subtype assoc-resp or subtype reassoc-req or subtype reassoc-resp or subtype deauth or subtype disassoc)"
if [[ -n $station ]]; then
    capture_filter="($capture_filter) or ((type mgt or type data) and (wlan addr1 $station or wlan addr2 $station)) or (type ctl subtype ack and wlan addr1 $station)"
fi
set +e
timeout --signal=INT "$duration" tcpdump -i "$iface" -U -n -s "$snaplen" -w "$out" \
    "$capture_filter"
status=$?
set -e
if [[ $status != 0 && $status != 124 ]]; then
    echo "Capture failed: tcpdump/timeout exit $status" >&2
    exit "$status"
fi
echo 'Capture ended; restoring adapter.'
