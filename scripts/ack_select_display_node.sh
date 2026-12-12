# Source this function; callers validate the returned device before chmod.
# Match the bound platform driver and fail closed on missing or ambiguous cards.
lya_select_display_node() {
    lya_class=$1
    lya_dev=$2
    lya_found=
    for lya_entry in "$lya_class"/card[0-9]*; do
        [ -d "$lya_entry" ] || continue
        lya_card=${lya_entry##*/}
        case "$lya_card" in card|card*[!0-9]*) continue ;; esac
        lya_driver=$(readlink "$lya_entry/device/driver" 2>/dev/null || true)
        [ "${lya_driver##*/}" = lya-boot-display ] || continue
        [ -z "$lya_found" ] || return 1
        lya_found=$lya_card
    done
    [ -n "$lya_found" ] || return 1
    printf '%s/%s\n' "$lya_dev" "$lya_found"
}
