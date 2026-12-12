// SPDX-License-Identifier: Apache-2.0
// Called once per existing 100ms supervision iteration. No wall-clock/sysfs waits here.
struct RebindState {
    unsigned observations = 0;
    unsigned cooldown = 0;
    unsigned completed = 0;
    bool announced = false;
};
static int binding_confirmed(RebindState* state) {
    bool recovered = state->announced;
    if (recovered) log_message("FunctionFS UDC binding restored; reconnect=%u", ++state->completed);
    state->observations = state->cooldown = 0;
    state->announced = false;
    return recovered ? 1 : 0;
}
// 0: bound/wait; 1: verified rebind; -1: normal cleanup; -2: idle without controller writes.
static int supervise_binding(pid_t child, const char* expected, RebindState* state) {
    if (stop_requested || !live(child)) return -1;
    char bound[128] = {};
    const char* path = "/sys/kernel/config/usb_gadget/lya_ack/UDC";
    bool readable = !read_text(path, bound, sizeof(bound));
    if (readable && !strcmp(bound, expected)) return binding_confirmed(state);
    if (readable && *bound) {
        log_message("unexpected UDC binding %s; refusing controller changes", bound);
        return -2;
    }
    if (!state->announced) {
        log_message("FunctionFS UDC binding lost/unreadable; waiting for descriptors and expected controller");
        state->announced = true;
    }
    if (++state->observations > 300) {
        log_message("FunctionFS rebind budget exhausted after 300 supervision intervals");
        return readable ? -1 : -2;
    }
    if (state->cooldown) { --state->cooldown; return 0; }
    if (!readable) { state->cooldown = 4; return 0; }
    if (!ready(child)) return 0;
    char available[128] = {};
    int found = find_udc(available, sizeof(available));
    if (found < 0 || (found > 0 && strcmp(available, expected))) {
        log_message("unexpected UDC set during rebind; refusing controller changes");
        return -2;
    }
    if (!found || stop_requested || !ready(child)) return 0;
    if (!live(child) || stop_requested) return -1;
    // ready->bind can race a daemon close; configfs owns that lifetime and reports failure.
    state->cooldown = 4; // At most one write per five 100ms supervision intervals.
    if (gadget_write("UDC", expected)) return 0;
    if (read_text(path, bound, sizeof(bound))) return 0;
    if (!strcmp(bound, expected)) return binding_confirmed(state);
    if (*bound) {
        log_message("unexpected UDC readback %s; refusing controller changes", bound);
        return -2;
    }
    return 0;
}
