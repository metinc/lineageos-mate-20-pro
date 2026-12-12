#!/bin/bash
# Scoped IPv4 forwarding for the NetworkManager LYA diagnostic hotspot only.
set -Eeuo pipefail
if [[ $# != 1 || ! $1 =~ ^(start|stop|status)$ ]]; then
    echo "Usage: $0 {start|stop|status}" >&2; exit 2
fi
[[ $EUID == 0 ]] || { echo 'Root is required for these firewall rules.' >&2; exit 1; }
exec 9>/run/lya-ack-hotspot-forward.lock
/usr/bin/flock -n 9 || { echo 'Hotspot firewall operation already running.' >&2; exit 1; }

tag=lya-ack-hotspot
outbound=(-i wlan0 -o enp4s0 -s 10.42.17.0/24 -m comment --comment "$tag" -j ACCEPT)
inbound=(-i enp4s0 -o wlan0 -d 10.42.17.0/24 -m conntrack --ctstate ESTABLISHED,RELATED -m comment --comment "$tag" -j ACCEPT)
nat=(-s 10.42.17.0/24 -o enp4s0 -m comment --comment "$tag" -j MASQUERADE)
ipt() { /usr/bin/iptables -w 5 "$@"; }
remove_owned() {
    while ipt -C FORWARD "${outbound[@]}" 2>/dev/null; do ipt -D FORWARD "${outbound[@]}"; done
    while ipt -C FORWARD "${inbound[@]}" 2>/dev/null; do ipt -D FORWARD "${inbound[@]}"; done
    while ipt -t nat -C POSTROUTING "${nat[@]}" 2>/dev/null; do ipt -t nat -D POSTROUTING "${nat[@]}"; done
    return 0
}

case $1 in
    start)
        [[ $(</proc/sys/net/ipv4/ip_forward) == 1 ]] || {
            echo 'IPv4 forwarding must already be enabled by NetworkManager.' >&2; exit 1;
        }
        /usr/bin/ip -4 -o addr show dev wlan0 | /usr/bin/grep -Fq 'inet 10.42.17.1/24 ' || {
            echo 'Expected diagnostic hotspot address is not active.' >&2; exit 1;
        }
        info=$(/usr/bin/iw dev wlan0 info)
        [[ $info == *'type AP'* && $info == *'ssid LYA-ACK-Test-24'* ]] || {
            echo 'Expected diagnostic hotspot is not active.' >&2; exit 1;
        }
        /usr/bin/ip -4 route get 1.1.1.1 | /usr/bin/grep -Fq 'dev enp4s0 ' || {
            echo 'Expected Ethernet uplink is not active.' >&2; exit 1;
        }
        trap 'result=$?; trap - ERR; remove_owned; exit "$result"' ERR
        if ! ipt -C FORWARD "${outbound[@]}" 2>/dev/null; then ipt -I FORWARD 1 "${outbound[@]}"; fi
        if ! ipt -C FORWARD "${inbound[@]}" 2>/dev/null; then ipt -I FORWARD 1 "${inbound[@]}"; fi
        if ! ipt -t nat -C POSTROUTING "${nat[@]}" 2>/dev/null; then ipt -t nat -I POSTROUTING 1 "${nat[@]}"; fi
        trap - ERR
        echo 'Diagnostic hotspot forwarding installed.'
        ;;
    stop)
        remove_owned
        echo 'Diagnostic hotspot forwarding removed.'
        ;;
    status)
        printf 'IPv4 forwarding: '; /usr/bin/cat /proc/sys/net/ipv4/ip_forward
        ipt -S FORWARD | /usr/bin/sed -n '1p'
        ipt -S FORWARD | /usr/bin/grep -F -- "$tag" || true
        ipt -t nat -S POSTROUTING | /usr/bin/grep -F -- "$tag" || true
        /usr/bin/nft list table ip nm-shared-wlan0 2>/dev/null || true
        ;;
esac
