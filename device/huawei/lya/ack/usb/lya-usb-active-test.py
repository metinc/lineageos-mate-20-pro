#!/usr/bin/env python3
"""Fault-inject the production ABB ownership transaction without device access."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile


TEST = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "lya-usb-active-abb.h"

struct model {
    u32 votes;
    u8 pmic;
    bool locked, timeout, effect_on_error;
    unsigned operations, writes, locks, unlocks;
    uint64_t failures;
};
static bool fail(struct model *m) {
    assert(m->locked);
    return !!(m->failures & (1ULL << ++m->operations));
}
static int lock(void *p) {
    struct model *m = p;
    assert(!m->locked);
    m->locks++;
    if (m->timeout) return -ETIMEDOUT;
    m->locked = true;
    return 0;
}
static void unlock(void *p) {
    struct model *m = p;
    assert(m->locked);
    m->locked = false;
    m->unlocks++;
}
static u32 votes(void *p) {
    struct model *m = p;
    assert(m->locked);
    return m->votes;
}
static int set_votes(void *p, u32 v) {
    struct model *m = p;
    bool error = fail(m);
    assert((m->votes & ~1U) == (v & ~1U));
    m->writes++;
    if (!error || m->effect_on_error) m->votes = v;
    return error ? -EIO : 0;
}
static int pmic_read(void *p, u8 *v) {
    struct model *m = p;
    if (fail(m)) return -EREMOTEIO;
    *v = m->pmic;
    return 0;
}
static int pmic_write(void *p, u8 v) {
    struct model *m = p;
    bool error = fail(m);
    assert((m->pmic & ~1U) == (v & ~1U));
    m->writes++;
    if (!error || m->effect_on_error) m->pmic = v;
    return error ? -EREMOTEIO : 0;
}
static const struct lya_abb_io io = {
    .lock = lock, .unlock = unlock, .votes = votes, .set_votes = set_votes,
    .pmic_read = pmic_read, .pmic_write = pmic_write
};
static struct model initial(unsigned owner, unsigned enabled) {
    return (struct model){ .votes = 0xa5928000 | owner, .pmic = 0xa4 | enabled };
}
static void balanced(const struct model *m) {
    assert(!m->locked);
    assert(m->locks == m->unlocks + (m->timeout ? 1U : 0U));
    assert((m->votes & ~3U) == 0xa5928000);
    assert((m->pmic & ~1U) == 0xa4);
}
int main(void) {
    unsigned cases = 0;
    /* Every initial AP/LPM3 ownership and physical gate combination. */
    for (unsigned owner = 0; owner < 4; owner++) for (unsigned enabled = 0; enabled < 2; enabled++) {
        struct model m = initial(owner, enabled);
        struct lya_abb_state s = {0};
        int ret = lya_abb_acquire(&s, &io, &m);
        if (owner & 1) {
            assert(ret == -EBUSY && !s.held && !m.writes);
        } else if (owner == 2 && !enabled) {
            assert(ret == -EIO && !s.held && !m.writes);
        } else {
            assert(!ret && s.held && (m.votes & 1) && (m.pmic & 1));
            unsigned writes = m.writes;
            assert(!lya_abb_acquire(&s, &io, &m) && m.writes == writes);
            assert(!lya_abb_release(&s, &io, &m) && !s.held);
            assert(m.votes == (0xa5928000 | owner));
            assert(m.pmic == (0xa4 | enabled));
        }
        balanced(&m); cases++;
    }
    /* LPM3 enters or leaves while we hold the shared source. */
    for (unsigned inherited = 0; inherited < 2; inherited++) {
        struct model m = initial(inherited ? 2 : 0, inherited);
        struct lya_abb_state s = {0};
        assert(!lya_abb_acquire(&s, &io, &m));
        m.votes ^= 2;
        assert(!lya_abb_release(&s, &io, &m));
        assert((m.votes & 3) == (inherited ? 0U : 2U));
        assert((m.pmic & 1) == (inherited ? 0U : 1U));
        balanced(&m); cases++;
    }
    /* Lock timeout cannot produce a register/SMC operation. */
    for (unsigned releasing = 0; releasing < 2; releasing++) {
        struct model m = initial(0, 0);
        struct lya_abb_state s = {0};
        if (releasing) assert(!lya_abb_acquire(&s, &io, &m));
        m.timeout = true;
        unsigned operations = m.operations, writes = m.writes;
        int ret = releasing ? lya_abb_release(&s, &io, &m) : lya_abb_acquire(&s, &io, &m);
        assert(ret == -ETIMEDOUT && m.operations == operations && m.writes == writes);
        balanced(&m); cases++;
    }
    /* One or two failures cover primary writes and their rollback paths. */
    for (unsigned phase = 0; phase < 2; phase++)
    for (unsigned initial_state = 0; initial_state < 3; initial_state++)
    for (unsigned effect = 0; effect < 2; effect++)
    for (unsigned first = 1; first <= 8; first++)
    for (unsigned second = first; second <= 8; second++) {
        unsigned owner = initial_state == 2 ? 2 : 0;
        unsigned enabled = initial_state != 0;
        struct model m = initial(owner, enabled);
        struct lya_abb_state s = {0};
        if (phase) assert(!lya_abb_acquire(&s, &io, &m));
        m.operations = 0;
        m.failures = (1ULL << first) | (1ULL << second);
        m.effect_on_error = effect;
        int ret = phase ? lya_abb_release(&s, &io, &m) : lya_abb_acquire(&s, &io, &m);
        if (ret) {
            if (s.faulted) {
                unsigned operations = m.operations, writes = m.writes;
                assert(lya_abb_acquire(&s, &io, &m) == -EIO);
                assert(lya_abb_release(&s, &io, &m) == -EIO);
                assert(operations == m.operations && writes == m.writes);
            } else if (phase) {
                assert(s.held && (m.votes & 1) && (m.pmic & 1));
            } else {
                assert(!s.held && m.votes == (0xa5928000 | owner));
                assert(m.pmic == (0xa4 | enabled));
            }
        } else if (phase) {
            assert(!s.held && m.votes == (0xa5928000 | owner));
            assert(m.pmic == (0xa4 | enabled));
        } else {
            assert(s.held && (m.votes & 1) && (m.pmic & 1));
        }
        balanced(&m); cases++;
    }
    /* Losing our AP vote externally is an ownership fault, never a disable. */
    for (unsigned preparing = 0; preparing < 2; preparing++) {
        struct model m = initial(0, 0);
        struct lya_abb_state s = {0};
        assert(!lya_abb_acquire(&s, &io, &m));
        m.votes &= ~1U;
        unsigned writes = m.writes;
        int ret = preparing ? lya_abb_acquire(&s, &io, &m) : lya_abb_release(&s, &io, &m);
        assert(ret == -EIO && s.faulted);
        assert(m.writes == writes && (m.pmic & 1));
        balanced(&m); cases++;
    }
    printf("{\"transaction_cases\":%u}\n", cases);
    return 0;
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cc", default="cc")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    source_dir = Path(__file__).resolve().parent
    header = source_dir / "lya-usb-active-abb.h"
    driver = source_dir / "lya-usb-active-abb.c"
    with tempfile.TemporaryDirectory(prefix="lya-usb-abb-test-") as directory:
        temp = Path(directory)
        (temp / "linux").mkdir()
        (temp / "linux/types.h").write_text(
            "#include <stdint.h>\n#include <stdbool.h>\ntypedef uint32_t u32;\ntypedef uint8_t u8;\n"
        )
        (temp / "linux/errno.h").write_text(
            "#define EIO 5\n#define EBUSY 16\n#define ETIMEDOUT 110\n#define EREMOTEIO 121\n"
        )
        fixture = temp / "test.c"
        fixture.write_text(TEST)
        binary = temp / "test"
        subprocess.run(
            [args.cc, "-std=c11", "-Wall", "-Wextra", "-Werror", "-I", str(temp),
             "-I", str(source_dir), str(fixture), "-o", str(binary)], check=True
        )
        result = subprocess.run([str(binary)], capture_output=True, text=True, check=True)
    report = {
        "status": "passed_abb_transaction_fault_injection",
        **json.loads(result.stdout),
        "source_hashes": {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (header, driver, Path(__file__))
        },
        "scope": "Production transaction header compiled against mocked lock9/PMIC/SCTRL callbacks. Platform adapter requires separate ACK build/review; no hardware test.",
        "preserves_unrelated_register_bits": True,
        "covers_inherited_ap_refusal_and_lpm3_owner_changes": True,
        "covers_uncertain_write_effects_and_rollback_failures": True,
        "checks_every_callback_is_under_lock": True,
    }
    output = json.dumps(report, indent=2) + "\n"
    if args.report:
        args.report.write_text(output)
    print(output, end="")


if __name__ == "__main__":
    main()
