// Compile the actual production helper against controlled lifecycle/I/O callbacks.
#include <csignal>
#include <cstdarg>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <sys/types.h>
#include <vector>

static unsigned assertions, cases;
#define CHECK(x) do { ++assertions; if (!(x)) { \
    std::fprintf(stderr, "check failed %s:%d: %s\n", __FILE__, __LINE__, #x); \
    std::abort(); } } while (0)
static constexpr const char* expected = "ff100000.dwc3";
static constexpr pid_t daemon_pid = 32;
static volatile sig_atomic_t stop_requested;
struct Mocks {
    bool alive = true, ready_default = true, write_sets_bound = true;
    int find_result = 1, write_result = 0, read_result = 0;
    std::string bound, available = expected, write_value = expected;
    std::vector<int> read_results;
    std::vector<bool> ready_results;
    std::vector<unsigned> write_ticks;
    unsigned reads = 0, lives = 0, readies = 0, finds = 0, writes = 0, logs = 0, tick = 0;
    unsigned stop_at_ready = 0, dead_at_ready = 0, stop_at_live = 0;
    bool stop_during_find = false, dead_during_find = false, stop_during_read = false;
} m;
static bool live(pid_t pid) {
    CHECK(pid == daemon_pid);
    ++m.lives;
    if (m.stop_at_live == m.lives) stop_requested = 1;
    return m.alive;
}
static int read_text(const char* path, char* out, size_t size) {
    CHECK(!std::strcmp(path, "/sys/kernel/config/usb_gadget/lya_ack/UDC"));
    CHECK(size == 128);
    int rc = m.reads < m.read_results.size() ? m.read_results[m.reads] : m.read_result;
    ++m.reads;
    if (m.stop_during_read) stop_requested = 1;
    if (rc) return rc;
    CHECK(m.bound.size() < size);
    std::strcpy(out, m.bound.c_str());
    return 0;
}
static bool ready(pid_t pid) {
    CHECK(pid == daemon_pid);
    bool value = m.readies < m.ready_results.size() ? m.ready_results[m.readies] : m.ready_default;
    ++m.readies;
    if (m.stop_at_ready == m.readies) stop_requested = 1;
    if (m.dead_at_ready == m.readies) m.alive = false;
    return value;
}
static int find_udc(char* out, size_t size) {
    ++m.finds;
    CHECK(size == 128 && m.available.size() < size);
    if (m.stop_during_find) stop_requested = 1;
    if (m.dead_during_find) m.alive = false;
    if (m.find_result > 0) std::strcpy(out, m.available.c_str());
    return m.find_result;
}
static int gadget_write(const char* key, const char* value) {
    CHECK(!std::strcmp(key, "UDC"));
    CHECK(!std::strcmp(value, expected));
    CHECK(!stop_requested && m.alive);
    ++m.writes;
    m.write_ticks.push_back(m.tick);
    if (m.write_sets_bound) m.bound = m.write_value;
    return m.write_result;
}
static void log_message(const char*, ...) { ++m.logs; }

#include "../rebind.h"

template<class F> static void test(const char* name, F fn) {
    m = Mocks{};
    stop_requested = 0;
    fn();
    ++cases;
    std::printf("PASS %s\n", name);
}
static int step(RebindState* state) { return supervise_binding(daemon_pid, expected, state); }
int main() {
    test("expected_binding_preserved_without_ready_even_not_attached", [] {
        RebindState s; m.bound=expected; m.ready_default=false;
        CHECK(step(&s)==0); CHECK(m.writes==0 && m.readies==0 && m.finds==0);
    });
    test("expected_binding_resets_lost_window_without_write", [] {
        RebindState s; s.announced=true; s.observations=300; s.cooldown=4; m.bound=expected;
        CHECK(step(&s)==1); CHECK(s.completed==1 && !s.announced && !s.observations && !s.cooldown);
        CHECK(m.writes==0);
    });
    test("not_ready_never_writes_or_discovers", [] {
        RebindState s; m.ready_default=false;
        CHECK(step(&s)==0); CHECK(m.writes==0 && m.finds==0 && s.observations==1 && s.announced);
    });
    test("empty_ready_exact_controller_binds_and_verifies", [] {
        RebindState s; CHECK(step(&s)==1);
        CHECK(m.writes==1 && m.reads==2 && m.readies==2 && m.finds==1);
        CHECK(s.completed==1 && !s.cooldown && !s.observations && !s.announced);
    });
    test("stable_binding_not_rewritten", [] {
        RebindState s; CHECK(step(&s)==1);
        for (unsigned i=0;i<100;++i) CHECK(step(&s)==0);
        CHECK(m.writes==1 && s.completed==1);
    });
    test("missing_controller_waits_without_writes", [] {
        RebindState s; m.find_result=0; CHECK(step(&s)==0); CHECK(m.writes==0);
    });
    test("controller_discovery_error_idles_without_cleanup", [] {
        RebindState s; m.find_result=-1; CHECK(step(&s)==-2); CHECK(m.writes==0);
    });
    test("different_available_controller_refused", [] {
        RebindState s; m.available="other.dwc3"; CHECK(step(&s)==-2); CHECK(m.writes==0);
    });
    test("different_existing_binding_refused", [] {
        RebindState s; m.bound="other.dwc3"; CHECK(step(&s)==-2);
        CHECK(m.writes==0 && m.finds==0 && m.readies==0);
    });
    test("read_error_does_not_enable_binding", [] {
        RebindState s; m.read_result=-1; CHECK(step(&s)==0);
        CHECK(m.writes==0 && m.readies==0 && m.finds==0 && s.cooldown==4);
    });
    test("sustained_read_errors_bounded_and_unknown_cleanup_refused", [] {
        RebindState s; m.read_result=-1;
        for (unsigned i=0;i<300;++i) CHECK(step(&s)==0);
        CHECK(step(&s)==-2); CHECK(m.writes==0 && s.observations==301);
    });
    test("sustained_not_ready_bounded_known_unbound_cleanup", [] {
        RebindState s; m.ready_default=false;
        for (unsigned i=0;i<300;++i) CHECK(step(&s)==0);
        CHECK(step(&s)==-1); CHECK(m.writes==0);
    });
    test("missing_controller_bounded", [] {
        RebindState s; m.find_result=0;
        for (unsigned i=0;i<300;++i) CHECK(step(&s)==0);
        CHECK(step(&s)==-1); CHECK(m.writes==0);
    });
    test("write_failures_rate_limited_and_bounded", [] {
        RebindState s; m.write_result=-1; m.write_sets_bound=false;
        for (m.tick=0;m.tick<300;++m.tick) CHECK(step(&s)==0);
        CHECK(step(&s)==-1); CHECK(m.writes==60);
        for (unsigned i=1;i<m.write_ticks.size();++i) CHECK(m.write_ticks[i]-m.write_ticks[i-1]>=5);
    });
    test("transient_write_failure_then_success", [] {
        RebindState s; m.write_result=-1; m.write_sets_bound=false;
        CHECK(step(&s)==0); CHECK(m.writes==1);
        m.write_result=0; m.write_sets_bound=true;
        for (unsigned i=0;i<4;++i) CHECK(step(&s)==0);
        CHECK(m.writes==1); CHECK(step(&s)==1); CHECK(m.writes==2);
    });
    test("uncertain_write_failure_recognizes_actual_bound_state", [] {
        RebindState s; m.write_result=-1;
        CHECK(step(&s)==0); CHECK(m.writes==1); CHECK(step(&s)==1); CHECK(m.writes==1);
    });
    test("write_success_readback_error_does_not_claim_success", [] {
        RebindState s; m.read_results={0,-1}; CHECK(step(&s)==0);
        CHECK(m.writes==1 && s.completed==0); CHECK(step(&s)==1); CHECK(m.writes==1);
    });
    test("write_success_empty_readback_retries_with_backoff", [] {
        RebindState s; m.write_sets_bound=false; CHECK(step(&s)==0);
        CHECK(s.completed==0 && m.writes==1);
        for (unsigned i=0;i<4;++i) CHECK(step(&s)==0);
        CHECK(m.writes==1); CHECK(step(&s)==0); CHECK(m.writes==2);
    });
    test("unexpected_readback_refuses_cleanup", [] {
        RebindState s; m.write_value="other.dwc3";
        CHECK(step(&s)==-2); CHECK(m.writes==1 && s.completed==0);
    });
    test("readiness_lost_before_bind", [] {
        RebindState s; m.ready_results={true,false}; CHECK(step(&s)==0); CHECK(m.writes==0);
    });
    test("stop_at_entry", [] {
        RebindState s; stop_requested=1; CHECK(step(&s)==-1); CHECK(m.reads==0 && m.writes==0);
    });
    test("dead_child_at_entry", [] {
        RebindState s; m.alive=false; CHECK(step(&s)==-1); CHECK(m.reads==0 && m.writes==0);
    });
    test("stop_during_binding_read", [] {
        RebindState s; m.stop_during_read=true; CHECK(step(&s)==0); CHECK(m.writes==0);
    });
    test("stop_during_controller_find", [] {
        RebindState s; m.stop_during_find=true; CHECK(step(&s)==0); CHECK(m.writes==0);
    });
    test("dead_child_during_controller_find", [] {
        RebindState s; m.dead_during_find=true; CHECK(step(&s)==-1); CHECK(m.writes==0);
    });
    test("stop_during_final_ready", [] {
        RebindState s; m.stop_at_ready=2; CHECK(step(&s)==-1); CHECK(m.writes==0);
    });
    test("dead_child_during_final_ready", [] {
        RebindState s; m.dead_at_ready=2; CHECK(step(&s)==-1); CHECK(m.writes==0);
    });
    test("stop_during_final_liveness_read", [] {
        RebindState s; m.stop_at_live=2; CHECK(step(&s)==-1); CHECK(m.writes==0);
    });
    test("existing_bound_recovery_observed_during_cooldown", [] {
        RebindState s; s.announced=true; s.observations=20; s.cooldown=3; m.bound=expected;
        CHECK(step(&s)==1); CHECK(m.writes==0 && !s.cooldown && !s.observations);
    });
    test("multiple_successful_reconnects_do_not_exhaust_window", [] {
        RebindState s;
        for (unsigned i=0;i<12;++i) {
            m.bound.clear(); CHECK(step(&s)==1);
            CHECK(!s.observations && !s.cooldown && s.completed==i+1);
        }
        CHECK(m.writes==12);
    });
    test("read_error_then_external_expected_binding_no_write", [] {
        RebindState s; m.read_results={-1,0}; CHECK(step(&s)==0); m.bound=expected;
        CHECK(step(&s)==1); CHECK(m.writes==0);
    });
    test("read_error_then_unknown_binding_refused_without_write", [] {
        RebindState s; m.read_results={-1,0}; CHECK(step(&s)==0); m.bound="other.dwc3";
        CHECK(step(&s)==-2); CHECK(m.writes==0);
    });
    std::printf("RESULT cases=%u assertions=%u\n", cases, assertions);
}
