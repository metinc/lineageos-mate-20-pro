#!/usr/bin/env python3
"""Stage Huawei's HI110x tree and apply the first ACK API adaptations."""
import hashlib
import json
from pathlib import Path
import re
import shutil

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "work/reference/huawei-lya-harmony4/wifi-reference/Code_Opensource/kernel/drivers/connectivity/hi11xx/hi1105"
TARGET = ROOT / "work/wifi-hi1105-port"
MANIFEST = ROOT / "work/reference/huawei-lya-harmony4/wifi-reference/manifest.json"
PREFIX = "Code_Opensource/kernel/drivers/connectivity/hi11xx/hi1105/"
ARCHIVE_SHA = "3101918165557079aff31d3839b32f398cca5e1a7d481cc41cca4c7d741d9286"


def replace(data, old, new, count):
    if data.count(old) != count:
        raise ValueError(f"Expected {count} instances of {old!r}, found {data.count(old)}")
    return data.replace(old, new)


def adapt_legacy_timer(data):
    # Linux 4.15+ passes struct timer_list *, while Huawei callbacks accept
    # the original uintptr_t argument. A cast violates KCFI and loses arg.
    data = replace(data, b"typedef struct timer_list oal_timer_list_stru;",
                   b"typedef struct {\n    struct timer_list timer;\n"
                   b"    void (*callback)(uintptr_t);\n    uintptr_t arg;\n} oal_timer_list_stru;", 1)
    begin = data.index(b"OAL_STATIC OAL_INLINE void oal_timer_init(")
    end = data.index(b"/*\n * ", data.index(b"OAL_STATIC OAL_INLINE void oal_timer_start_on(", begin))
    new = b'''OAL_STATIC void lya_oal_timer_callback(struct timer_list *timer)
{
    oal_timer_list_stru *wrapper = container_of(timer, oal_timer_list_stru, timer);
    wrapper->callback(wrapper->arg);
}

OAL_STATIC OAL_INLINE void oal_timer_init(oal_timer_list_stru *t, uint32_t delay,
                                          oal_timer_func func, uintptr_t arg)
{
    t->callback = func;
    t->arg = arg;
    timer_setup(&t->timer, lya_oal_timer_callback, 0);
    t->timer.expires = jiffies + msecs_to_jiffies(delay);
}

OAL_STATIC OAL_INLINE int32_t oal_timer_delete(oal_timer_list_stru *t)
{
    return timer_delete(&t->timer);
}

OAL_STATIC OAL_INLINE int32_t oal_timer_delete_sync(oal_timer_list_stru *t)
{
    return timer_delete_sync(&t->timer);
}

OAL_STATIC OAL_INLINE void oal_timer_add(oal_timer_list_stru *t)
{
    add_timer(&t->timer);
}

OAL_STATIC OAL_INLINE int32_t oal_timer_start(oal_timer_list_stru *t, oal_uint delay)
{
    return mod_timer(&t->timer, jiffies + msecs_to_jiffies(delay));
}

OAL_STATIC OAL_INLINE void oal_timer_start_on(oal_timer_list_stru *t, oal_uint delay, int32_t cpu)
{
    t->timer.expires = jiffies + msecs_to_jiffies(delay);
    add_timer_on(&t->timer, cpu);
}

'''
    return data[:begin] + new + data[end:]


def adapt_pcie_read_guards(data):
    # A successful separate link check does not make a failed ring read valid.
    # Keep the last known-good host position and let the caller retry.
    for var, begin, end in (
        (b'rd', b'OAL_STATIC int32_t oal_pcie_h2d_message_buf_rd_update(',
         b'\nOAL_STATIC int32_t oal_pcie_h2d_message_buf_wr_update('),
        (b'wr', b'OAL_STATIC int32_t oal_pcie_d2h_message_buf_wr_update(',
         b'\n/* update rd pointer'),
        (b'rd', b'int32_t oal_pcie_ringbuf_read_rd(oal_pcie_res *pst_pci_res, pcie_comm_ringbuf_type type)\n{',
         b'\nint32_t oal_pcie_ringbuf_write(')):
        start = data.index(begin)
        stop = data.index(end, start + len(begin))
        part = data[start:stop]
        anchor = b'    if (oal_unlikely(' + var + b' == 0xFFFFFFFF)) {'
        end_if = part.index(b'\n    }', part.index(anchor)) + len(b'\n    }')
        part = part[:end_if] + b'\n    if (oal_unlikely(' + var + b' == 0xFFFFFFFF))\n        return -OAL_EAGAIN;' + part[end_if:]
        data = data[:start] + part + data[stop:]
    # Do not use the old free count if its refresh failed.
    data = replace(data, b'        oal_pcie_h2d_message_buf_rd_update(pst_pci_res);',
                   b'        if (oal_pcie_h2d_message_buf_rd_update(pst_pci_res) != OAL_SUCC) {\n'
                   b'            oal_spin_unlock(&pst_pci_res->st_message_res.h2d_res.lock);\n'
                   b'            return -OAL_EAGAIN;\n'
                   b'        }', 1)
    anchor = (b'    oal_pcie_io_trans((uintptr_t)(message), (uintptr_t)(pst_ringbuf_base->va + (unsigned long)real_rd),\n'
              b'                      pst_ringbuf->item_len);')
    data = replace(data, anchor, anchor +
                   b'\n    if (oal_unlikely(*message == 0xffffffffU)) {\n'
                   b'        uint32_t lya_i;\n'
                   b'        for (lya_i = 0; lya_i < 16 && *message == 0xffffffffU; lya_i++) {\n'
                   b'            udelay(10);\n'
                   b'            oal_pcie_io_trans((uintptr_t)message,\n'
                   b'                (uintptr_t)(pst_ringbuf_base->va + (unsigned long)real_rd),\n'
                   b'                pst_ringbuf->item_len);\n'
                   b'        }\n'
                   b'        if (*message == 0xffffffffU)\n'
                   b'            return 0; /* Do not consume an unreadable message. */\n'
                   b'    }', 1)
    return data


def adapt_pcie_message_ring(data):
    data = adapt_pcie_read_guards(data)
    marker = b'    pst_ringbuf = &pst_pci_res->st_ringbuf.st_d2h_msg;\n    pci_print_log(PCI_LOG_DBG, "oal_pcie_read_d2h_message ++");'
    guard = b'''    if (!pst_ringbuf->size || (pst_ringbuf->size & (pst_ringbuf->size - 1)) ||
        pst_ringbuf->item_len != sizeof(uint32_t) ||
        pst_ringbuf->wr - pst_ringbuf->rd > pst_ringbuf->size) {
        pci_print_log(PCI_LOG_ERR, "invalid d2h message ring: size=%u wr=%u rd=%u item=%u",
                      pst_ringbuf->size, pst_ringbuf->wr, pst_ringbuf->rd, pst_ringbuf->item_len);
        return -OAL_EINVAL;
    }
'''
    data = replace(data, marker, marker + b'\n\n' + guard.rstrip(b'\n'), 1)
    marker = b'        len = pcie_ringbuf_len(&pst_pci_res->st_ringbuf.st_d2h_msg);'
    indented = b''.join(b'    ' + line for line in guard.splitlines(keepends=True))
    return replace(data, marker, indented + marker, 1)


def adapt_legacy_scan_request(data):
    # EMUI 9 HI1103 firmware expects mac_scan_req_stru directly. The newer
    # HI1103 host wraps it in mac_scan_req_h2d_stru with a 32-bit scan_flag,
    # shifting every field on the wire. The old default build has ACS off and
    # ends with a callback pointer after ull_cookie; send a zero pointer.
    start = data.index(b'static uint32_t wlan_chip_scan_req_alloc_and_fill_netbuf_1103(')
    end = data.index(b'\n#define HMAC_PT_MCAST_PROTOCOL_LEN', start)
    part = data[start:end]
    marker = b'    dmac_tx_event_stru *scan_req_event = NULL;'
    declaration = b'''    mac_scan_req_h2d_stru *input = (mac_scan_req_h2d_stru *)params;
    const size_t prefix_len = offsetof(mac_scan_req_stru, ull_cookie) + sizeof(uint64_t);
    const size_t wire_len = offsetof(mac_scan_req_stru, p_fn_cb);
    uint8_t legacy_flags;

#ifdef _PRE_SUPPORT_ACS
#error "LYA legacy scan ABI requires the EMUI 9 HI1103 ACS-disabled layout"
#endif
    BUILD_BUG_ON(offsetof(mac_scan_req_stru, p_fn_cb) !=
                 offsetof(mac_scan_req_stru, ull_cookie) + sizeof(uint64_t) + sizeof(void *));
    if (!input)
        return OAL_FAIL;
    legacy_flags = (uint8_t)((input->scan_flag & 0x0f) | ((input->scan_flag >> 4) & 0x70));
'''
    part = replace(part, marker, marker + b'\n' + declaration.rstrip(b'\n'), 1)
    part = replace(part, b'(sizeof(mac_scan_req_h2d_stru)), OAL_NETBUF_PRIORITY_MID)',
                   b'wire_len, OAL_NETBUF_PRIORITY_MID)', 1)
    old = b'    ret = memcpy_s(netbuf_data, sizeof(mac_scan_req_h2d_stru), (uint8_t *)params, sizeof(mac_scan_req_h2d_stru));'
    new = (b'    ret = memset_s(netbuf_data, wire_len, 0, wire_len);\n'
           b'    ret |= memcpy_s(netbuf_data, wire_len, &input->st_scan_params, prefix_len);\n'
           b'    netbuf_data[offsetof(mac_scan_req_stru, uc_resv)] = legacy_flags;')
    part = replace(part, old, new, 1)
    part = replace(part, b'scan_req_event->us_frame_len = sizeof(mac_scan_req_h2d_stru);',
                   b'scan_req_event->us_frame_len = wire_len;', 1)
    return data[:start] + part + data[end:]


def adapt_scan_policy(data):
    # HI1103 firmware accepts one scan type for the entire channel list.
    # Respect explicit passive scans and never actively probe a NO_IR channel.
    anchor = b'#include "wal_linux_scan.h"'
    data = replace(data, anchor, anchor + b'\n#include "lya-hi1103-scan-policy.h"', 1)
    anchor = b'    pst_scan_param->en_scan_type = OAL_ACTIVE_SCAN; /* active scan */'
    return replace(data, anchor,
                   b'    pst_scan_param->en_scan_type = lya_hi1103_scan_passive(request) ?\n'
                   b'        OAL_PASSIVE_SCAN : OAL_ACTIVE_SCAN;', 1)


def adapt_wiphy_pcie_parent(data):
    # cfg80211 is a child of the actual transport: drain/disconnect it before
    # PCI suspend, and restore PCI before cfg80211 resumes or sends commands.
    data = replace(data, b'#include "oal_cfg80211.h"',
                   b'#include "oal_cfg80211.h"\n#include "pcie_linux.h"', 1)
    anchor = b'            pst_wiphy = pst_device->pst_wiphy;'
    binding = b'''
#ifdef _PRE_PLAT_FEATURE_HI110X_PCIE
            {
                oal_pci_dev_stru *pdev = oal_get_wifi_pcie_dev();

                if (!pdev) {
                    oal_wiphy_free(pst_wiphy);
                    pst_device->pst_wiphy = NULL;
                    return OAL_FAIL;
                }
                set_wiphy_dev(pst_wiphy, &pdev->dev);
            }
#endif
'''
    return replace(data, anchor, anchor + binding, 1)


def adapt_diagnostic_wifi_power(data):
    # Keep the verified always-awake behavior by default; allow a separately
    # controlled device test of the vendor transport sleep path.
    start = data.index(b'uint32_t wlan_pm_enable(void)')
    end = data.index(b'EXPORT_SYMBOL_GPL(wlan_pm_enable);', start)
    part = data[start:end]
    part = replace(part, b'    if (!g_wlan_host_pm_switch) {',
                   b'    extern bool lya_wifi_host_pm;\n'
                   b'    if (!READ_ONCE(lya_wifi_host_pm) || !g_wlan_host_pm_switch) {', 1)
    return data[:start] + part + data[end:]


def adapt_hcc_system_suspend():
    # The non-freezable HCC thread can resume firmware between the wiphy
    # quiesce and PCI suspend, including to service an old ring completion.
    # Leave work queued and keep the PCIe GPIO ACK path independent.
    header = TARGET / 'platform/inc/oal/oal_hcc_host_if.h'
    anchor = b'extern struct hcc_handler *hcc_get_110x_handler(void);'
    header.write_bytes(replace(header.read_bytes(), anchor, anchor +
                               b'\nbool lya_wlan_runtime_parked(void);'
                               b'\nvoid lya_wlan_tx_queued(void);', 1))
    host = TARGET / 'platform/oal/oal_hcc_host.c'
    data = host.read_bytes()
    anchor = b'    oal_netbuf_list_tail(&pst_hcc_queue->data_queue, netbuf);\n\n    hcc_sched_transfer(hcc);'
    data = replace(data, anchor, anchor.replace(b'    hcc_sched_transfer(hcc);',
                   b'    lya_wlan_tx_queued();\n    hcc_sched_transfer(hcc);'), 1)
    anchor = b'    hcc_tx_transfer_lock(hcc);\n#ifdef WIN32'
    data = replace(data, anchor,
                   b'    hcc_tx_transfer_lock(hcc);\n'
                   b'    if (lya_wlan_runtime_parked()) {\n'
                   b'        hcc_tx_transfer_unlock(hcc);\n'
                   b'        return 0;\n'
                   b'    }\n#ifdef WIN32', 1)
    anchor = b'                                             (hcc_thread_wait_event_cond_check(hcc) == OAL_TRUE));'
    data = replace(data, anchor,
                   b'                                             kthread_should_stop() ||\n'
                   b'                                             (!lya_wlan_runtime_parked() &&\n'
                   b'                                              hcc_thread_wait_event_cond_check(hcc) == OAL_TRUE));\n'
                   b'        if (kthread_should_stop())\n'
                   b'            continue;', 1)
    host.write_bytes(data)

    for variant, name in (('edma', 'pcie_edma_linux.c'), ('ete', 'ete_linux.c')):
        path = TARGET / f'platform/oal/pcie/{variant}/{name}'
        anchor = b'        hcc_tx_transfer_lock(hi_bus->bus_dev->hcc);\n'
        start = f'OAL_STATIC int32_t oal_pcie_{variant}_pending_signal_process('.encode()
        data = path.read_bytes()
        offset = data.index(start)
        end = data.index(b'\n}\n', offset)
        part = replace(data[offset:end], anchor, anchor +
                       b'        if (lya_wlan_runtime_parked()) {\n'
                       b'            hcc_tx_transfer_unlock(hi_bus->bus_dev->hcc);\n'
                       b'            return 0;\n'
                       b'        }\n', 1)
        path.write_bytes(data[:offset] + part + data[end:])


def adapt_diagnostic_station_power(data):
    start = data.index(b'static int32_t wal_cfg80211_set_power_mgmt(')
    end = data.index(b'\n#ifdef _PRE_WLAN_FEATURE_11R', start)
    part = data[start:end]
    part = replace(part, b'pst_sta_pm_open->uc_pm_enable = enabled;',
                   b'{\n        extern bool lya_wifi_station_pm;\n'
                   b'        pst_sta_pm_open->uc_pm_enable = READ_ONCE(lya_wifi_station_pm) && enabled;\n'
                   b'    }', 1)
    return data[:start] + part + data[end:]


def adapt_edma_ring_read_errors(data):
    # A PCIe all-ones read is not a usable aligned ring position. Never
    # publish it even when the separate PCI config-space link check succeeds.
    for var, begin, end in (
        (b'rd', b'OAL_STATIC int32_t oal_pcie_d2h_ringbuf_rd_update(oal_pcie_res *pst_pci_res)\n{',
         b'\nOAL_STATIC int32_t oal_pcie_h2d_ringbuf_write('),
        (b'value', b'OAL_STATIC int32_t oal_pcie_h2d_ringbuf_rd_update(',
         b'\n/*')):
        start = data.index(begin)
        stop = data.index(end, start + len(begin))
        part = data[start:stop]
        anchor = b'    if (oal_unlikely(' + var + b' == 0xFFFFFFFF)) {'
        end_if = part.index(b'\n    }', part.index(anchor)) + len(b'\n    }')
        part = part[:end_if] + b'\n    if (oal_unlikely(' + var + b' == 0xFFFFFFFF))\n        return -OAL_EAGAIN;' + part[end_if:]
        data = data[:start] + part + data[stop:]
    # Synchronization failures must not be mistaken for room or an idle ring.
    anchor = b'        oal_pcie_h2d_ringbuf_rd_update(pst_pci_res, qtype);'
    data = replace(data, anchor, b'        if (oal_pcie_h2d_ringbuf_rd_update(pst_pci_res, qtype) != OAL_SUCC)\n            return 0;', 2)
    anchor = b'        oal_pcie_d2h_ringbuf_rd_update(pst_pci_res);'
    if data.count(anchor) != 2:
        raise ValueError('Unexpected D2H ring-update callers')
    data = data.replace(anchor, b'        if (oal_pcie_d2h_ringbuf_rd_update(pst_pci_res) != OAL_SUCC)\n            return 0;', 1)
    data = replace(data, anchor, b'        if (oal_pcie_d2h_ringbuf_rd_update(pst_pci_res) != OAL_SUCC) {\n            *ret = -OAL_EAGAIN;\n            return 0;\n        }', 1)
    # A failed FIFO count must never be shifted into an enormous completion
    # count. Even if channel 0 was already consumed, bubble up an error to
    # the existing interrupt recovery path instead of silently continuing.
    for direction in (b'READ', b'WRITE'):
        for channel in (b'0', b'1'):
            anchor = (b'    trans_count = oal_readl(pst_pci_res->pst_pci_ctrl_base + '
                      b'PCIE_FIFO_REMOTE_' + direction + b'_FIFO' + channel + b'_DATA_OFF);')
            data = replace(data, anchor, anchor +
                           b'\n    if (oal_unlikely(trans_count == 0xffffffffU)) {\n'
                           b'        pci_print_log(PCI_LOG_ERR, "invalid EDMA FIFO count");\n'
                           b'        return OAL_FALSE;\n'
                           b'    }', 1)
            # These are address halves of DMA-aligned host buffers. A failed
            # BAR read must not be compared to or freed as a valid buffer.
            anchor = (b'\n    addr_high = oal_readl(pst_pci_res->pst_pci_ctrl_base + '
                      b'PCIE_FIFO_REMOTE_' + direction + b'_FIFO' + channel + b'_DATA_OFF + 8); // 8B offset')
            data = replace(data, anchor, anchor +
                           b'\n    if (oal_unlikely(addr_low == 0xffffffffU || addr_high == 0xffffffffU)) {\n'
                           b'        pci_print_log(PCI_LOG_ERR, "invalid EDMA FIFO address");\n'
                           b'        return OAL_FALSE;\n'
                           b'    }', 1)
    for direction, end in (
        (b'h2d', b'\nstatic uint32_t g_rx_addr_count_err_cnt'),
        (b'd2h', b'\nOAL_STATIC OAL_INLINE int32_t oal_pcie_transfer_done_input_check')):
        begin = b'OAL_STATIC void oal_pcie_' + direction + b'_transfer_done('
        start = data.index(begin)
        stop = data.index(end, start)
        part = data[start:stop]
        part = replace(part, begin, b'OAL_STATIC int32_t oal_pcie_' + direction + b'_transfer_done(', 1)
        # The first early return reports a bad FIFO; any other early return
        # retains its previous successful outcome.
        if part.count(b'        return;') != (1 if direction == b'h2d' else 2):
            raise ValueError('Unexpected EDMA transfer returns')
        part = part.replace(b'        return;', b'        return -OAL_EIO;', 1)
        part = part.replace(b'        return;', b'        return OAL_SUCC;')
        finish = (b'    oal_pcie_' + direction + b'_transfer_done_finish(pst_pci_res, flag' +
                  (b', i' if direction == b'h2d' else b'') + b');\n}')
        part = replace(part, finish, finish[:-2] + b'\n    return OAL_SUCC;\n}', 1)
        data = data[:start] + part + data[stop:]
        call = b'                oal_pcie_' + direction + b'_transfer_done(pst_pci_res);'
        data = replace(data, call,
                       b'                if (oal_pcie_' + direction + b'_transfer_done(pst_pci_res) != OAL_SUCC)\n'
                       b'                    return -OAL_EIO;', 1)
    old = (b'        if (oal_pcie_check_link_state(pst_pci_res) == OAL_FALSE) {\n'
           b'            return OAL_TRUE;\n        }')
    new = (b'        (void)oal_pcie_check_link_state(pst_pci_res);\n'
           b'        return OAL_TRUE; /* The original interrupt value is invalid. */')
    start = data.index(b'OAL_STATIC int32_t oal_pcie_transfer_check_linkdown(')
    stop = data.index(b'\nint32_t oal_pcie_transfer_done(', start)
    data = data[:start] + replace(data[start:stop], old, new, 1) + data[stop:]
    return data


def adapt_netdev_address(data, filename):
    # Modern netdev owns an address-list entry and a shadow copy. Writing
    # dev_addr directly leaves them inconsistent and triggers dev_addr_check.
    pattern = (rb'oal_set_mac_addr\(\(uint8_t \*\)oal_netdevice_mac_addr\(net_dev\), '
               rb'([^;\n]+)\);')
    expected = {'wal_linux_ioctl.c': 5, 'wal_linux_cfg80211.c': 1,
                'wal_linux_netdev_ops.c': 0}[filename]
    data, count = re.subn(pattern, rb'eth_hw_addr_set(net_dev, \1);', data)
    if count != expected:
        raise ValueError(f'Unexpected netdev address writes in {filename}: {count}')
    if filename == 'wal_linux_netdev_ops.c':
        data = replace(data,
            b'oal_set_mac_addr ((uint8_t *)(net_dev->dev_addr), (uint8_t *)(mac_addr->sa_data));',
            b'eth_hw_addr_set(net_dev, (uint8_t *)mac_addr->sa_data);', 1)
    return data


def adapt_regdomain(data, filename):
    if filename == 'wal_linux_cfg80211.c':
        # Preserve Huawei's initial restrictions, then use cfg80211's
        # self-managed mode for all post-registration country updates.
        anchor = b'            oal_wiphy_apply_custom_regulatory(pst_wiphy, &g_st_default_regdom);'
        return replace(data, anchor, anchor +
                       b'\n            pst_wiphy->regulatory_flags &= ~REGULATORY_CUSTOM_REG;'
                       b'\n            pst_wiphy->regulatory_flags |= REGULATORY_WIPHY_SELF_MANAGED;', 1)
    anchor = b'static void wal_regdom_to_kernel(mac_device_stru *pst_device, const oal_ieee80211_regdomain_stru *pst_regdom)'
    helper = b'''/* Called during ndo_open with RTNL held as well as from other contexts.
 * cfg80211 copies the domain and applies it under its own locks later. */
static int lya_wiphy_set_regdomain(struct wiphy *wiphy, const struct ieee80211_regdomain *regd)
{
    struct ieee80211_regdomain *copy;
    unsigned int i;
    int ret;

    if (!regd || !regd->n_reg_rules || regd->n_reg_rules > NL80211_MAX_SUPP_REG_RULES) {
        pr_err("lya-wifi: invalid regulatory rule count\\n");
        return -EINVAL;
    }
    copy = kmemdup(regd, struct_size(regd, reg_rules, regd->n_reg_rules), GFP_KERNEL);
    if (!copy) {
        pr_err("lya-wifi: cannot copy regulatory domain\\n");
        return -ENOMEM;
    }
    /* Old Huawei domains sometimes declare 160 MHz for an 80 MHz range.
     * New cfg80211 rejects that; clipping cannot expand the allowed range. */
    for (i = 0; i < copy->n_reg_rules; i++) {
        struct ieee80211_freq_range *f = &copy->reg_rules[i].freq_range;
        if (f->end_freq_khz > f->start_freq_khz &&
            f->max_bandwidth_khz > f->end_freq_khz - f->start_freq_khz)
            f->max_bandwidth_khz = f->end_freq_khz - f->start_freq_khz;
    }
    ret = regulatory_set_wiphy_regd(wiphy, copy);
    kfree(copy);
    if (ret)
        pr_err("lya-wifi: regulatory update rejected: %d\\n", ret);
    return ret;
}

'''
    data = replace(data, anchor, helper + anchor, 1)
    data = replace(data, b'oal_wiphy_apply_custom_regulatory(pst_device->pst_wiphy,',
                   b'lya_wiphy_set_regdomain(pst_device->pst_wiphy,', 3)
    data = replace(data, anchor,
                   b'static int wal_regdom_to_kernel(mac_device_stru *pst_device, const oal_ieee80211_regdomain_stru *pst_regdom)', 1)
    start = data.index(b'static int wal_regdom_to_kernel(')
    end = data.index(b'\nint32_t wal_regdomain_update(', start)
    part = data[start:end]
    part = replace(part, b'    int value = 0;\n', b'    int value = 0;\n    int ret;\n', 1)
    part = replace(part, b'            return;\n', b'            return -ENOMEM;\n', 1)
    part = replace(part, b'        lya_wiphy_set_regdomain(pst_device->pst_wiphy, regdom_to_kernel);',
                   b'        ret = lya_wiphy_set_regdomain(pst_device->pst_wiphy, regdom_to_kernel);', 1)
    part = replace(part, b'        lya_wiphy_set_regdomain(pst_device->pst_wiphy, pst_regdom);',
                   b'        ret = lya_wiphy_set_regdomain(pst_device->pst_wiphy, pst_regdom);', 1)
    part = replace(part, b'    }\n}\n', b'    }\n    return ret;\n}\n', 1)
    data = data[:start] + part + data[end:]
    # The old synchronous helper changed channel flags between these calls.
    # Clearing flags before an asynchronous update would temporarily loosen
    # restrictions, and copying them to orig_flags would persist that change.
    data = replace(data, b'        wal_cfg80211_reset_bands(uc_dev_id);\n', b'', 2)
    data = replace(data, b'        wal_cfg80211_save_bands(uc_dev_id);\n', b'', 2)
    # Validate before updating the remembered country or refreshing RF power
    # parameters. If that refresh fails, do not proceed to install a new
    # regulatory domain while the old country has already been restored.
    start = data.index(b'int32_t wal_regdomain_update(oal_net_device_stru *net_dev, int8_t *pc_country)\n{')
    end = data.index(b'\n#ifdef _PRE_WLAN_COUNTRYCODE_SELFSTUDY', start)
    part = data[start:end]
    valid_start = part.index(b'    if (!wal_is_alpha_upper(pc_country[0])')
    valid_end = part.index(b'\n    pst_regdom = wal_regdb_find_db(pc_country);', valid_start)
    validation = part[valid_start:valid_end]
    part = part[:valid_start] + part[valid_end:]
    marker = b'    mac_vap_stru *mac_vap = NULL;\n'
    part = replace(part, marker, marker + b'\n' + validation + b'\n', 1)
    part = replace(part,
                   b'            hwifi_set_country_code(old_pc_country, COUNTRY_CODE_LEN);\n',
                   b'            hwifi_set_country_code(old_pc_country, COUNTRY_CODE_LEN);\n'
                   b'            return -OAL_EFAIL;\n', 1)
    # A successful synchronous dispatch only guarantees a response was
    # delivered; the HMAC handler can still report an error in that response.
    part = replace(part, b'    oal_free(rsp_msg);\n\n    /*',
                   b'    if (!rsp_msg)\n'
                   b'        return -OAL_EFAIL;\n'
                   b'    ret = wal_check_and_release_msg_resp(rsp_msg);\n'
                   b'    if (ret != OAL_SUCC)\n'
                   b'        return -OAL_EFAIL;\n\n    /*', 1)
    part = replace(part, b'        wal_regdom_to_kernel(pst_device, pst_regdom);',
                   b'        ret = wal_regdom_to_kernel(pst_device, pst_regdom);\n'
                   b'        if (ret)\n'
                   b'            return ret;', 1)
    data = data[:start] + part + data[end:]
    return data


def adapt_p2p_registration(data):
    # Huawei returns its already-registered p2p0 netdev-backed wdev for a
    # P2P_DEVICE request. New nl80211 unconditionally registers that wdev as
    # a non-netdev device, corrupting wiphy's list on the second insertion.
    # Hide unsupported P2P modes and reject such requests during STA bring-up.
    marker = b'    if (wal_cfg80211_set_info_func(wiphy, &mac_device, name, type, params) != OAL_SUCC) {'
    guard = (b'    if (type == NL80211_IFTYPE_P2P_DEVICE || type == NL80211_IFTYPE_NAN ||\n'
             b'        type == NL80211_IFTYPE_PD)\n        return ERR_PTR(-EOPNOTSUPP);\n\n')
    data = replace(data, marker, guard + marker, 1)
    marker = b'            pst_wiphy->n_iface_combinations = oal_array_size(g_sta_p2p_iface_combinations);'
    data = replace(data, marker, marker +
                   b'\n            pst_wiphy->interface_modes &= ~(BIT(NL80211_IFTYPE_P2P_CLIENT) |'
                   b' BIT(NL80211_IFTYPE_P2P_GO) | BIT(NL80211_IFTYPE_P2P_DEVICE));'
                   b'\n            pst_wiphy->n_iface_combinations = 0;', 1)
    return data


def adapt_calibration_status(data):
    # Keep Huawei's initialization and waiter/cleanup behaviour intact, but
    # do not tell Android that the one-shot boot succeeded when the initial
    # power-on or calibration-completion wait failed. This does not implement
    # a retry or unwind the resources already initialized by Huawei's driver.
    data = replace(data, b'#define MAIN_WAL_WAIT_CALI_COMPLETE_TIME  15000',
                   b'#define MAIN_WAL_WAIT_CALI_COMPLETE_TIME  15000\n'
                   b'#ifdef CONFIG_LYA_HI1103_DIAGNOSTIC\n'
                   b'static int32_t lya_rf_cali_result = OAL_SUCC;\n'
                   b'#endif', 1)
    data = replace(data, b'        wlan_pm_open();',
                   b'#ifdef CONFIG_LYA_HI1103_DIAGNOSTIC\n'
                   b'        lya_rf_cali_result = wlan_pm_open();\n'
                   b'#else\n'
                   b'        wlan_pm_open();\n'
                   b'#endif', 1)
    data = replace(data, b'                MAIN_WAL_WAIT_CALI_COMPLETE_TIME);',
                   b'                MAIN_WAL_WAIT_CALI_COMPLETE_TIME);\n'
                   b'#ifdef CONFIG_LYA_HI1103_DIAGNOSTIC\n'
                   b'            if (lya_rf_cali_result == OAL_SUCC)\n'
                   b'                lya_rf_cali_result = OAL_FAIL;\n'
                   b'#endif', 1)
    data = replace(data, b'            g_wifi_init_ret = hi110x_host_main_init();',
                   b'            g_wifi_init_ret = hi110x_host_main_init();\n'
                   b'#ifdef CONFIG_LYA_HI1103_DIAGNOSTIC\n'
                   b'            if (g_wifi_init_ret == OAL_SUCC)\n'
                   b'                g_wifi_init_ret = lya_rf_cali_result;\n'
                   b'#endif', 1)
    return data


def main():
    if TARGET.exists():
        raise SystemExit(f"Refusing to overwrite {TARGET}; remove it explicitly after preserving changes")
    manifest = json.loads(MANIFEST.read_text())
    if manifest["archive_sha256"] != ARCHIVE_SHA:
        raise SystemExit("Unexpected Huawei archive manifest")
    files = {name[len(PREFIX):]: digest for name, digest in manifest["files"].items()
             if name.startswith(PREFIX)}
    actual = {str(path.relative_to(SOURCE)): hashlib.sha256(path.read_bytes()).hexdigest()
              for path in SOURCE.rglob("*") if path.is_file()}
    if not files or files != actual:
        raise SystemExit("Huawei reference tree does not match its pinned manifest")
    shutil.copytree(SOURCE, TARGET)
    # ACK does not provide Huawei's private CPU-frequency request API. Allow
    # an explicit built-in diagnostic profile to omit that optional feature.
    config = TARGET / "platform/hi1105_comm_defconfig"
    data = config.read_bytes()
    old = b"""#Pangu not support, other products support
ifneq ($(CONFIG_PANGU_WIFI_DEVICE_HI110X), y)
ifeq ($(CONFIG_HI110X_KERNEL_MODULES_BUILD_SUPPORT), yes)
ifeq ($(TARGET_PRODUCT_PC), y)
COPTS +=-D_PRE_FEATURE_PLAT_LOCK_CPUFREQ
endif
else
COPTS +=-D_PRE_FEATURE_PLAT_LOCK_CPUFREQ
endif
endif
"""
    data = replace(data, old, b"ifneq ($(CONFIG_LYA_DISABLE_WIFI_CPUFREQ_LOCK), y)\n" + old + b"endif\n", 1)
    config.write_bytes(data)
    # The receive refill worker retries failures via its out-parameter. The
    # vendor code freed a buffer on DMA-map failure but left that value at
    # success, so the worker could silently stop refilling the receive ring.
    edma = TARGET / "platform/oal/pcie/edma/pcie_edma_host.c"
    data = edma.read_bytes()
    data = replace(data, b"            pst_pci_res->st_rx_res.stat.map_netbuf_failed++;\n",
                   b"            pst_pci_res->st_rx_res.stat.map_netbuf_failed++;\n"
                   b"            *ret = -OAL_EFAIL;\n", 1)
    edma.write_bytes(data)
    edma.write_bytes(adapt_edma_ring_read_errors(edma.read_bytes()))
    # A device reset may leave a stale producer/consumer position. Reject
    # impossible message-ring occupancy rather than walking stale entries and
    # delivering an unbounded stream of duplicate firmware notifications.
    pcie_host = TARGET / "platform/oal/pcie/pcie_host.c"
    data = adapt_pcie_message_ring(pcie_host.read_bytes())
    data = replace(data, b'#include "pcie_host.h"',
                   b'#include "pcie_host.h"\n#include "lya-pcie-read-stability.h"\n#include <linux/platform_drivers/pcie-kirin-api.h>\n#include <linux/delay.h>', 1)
    shutil.copyfile(ROOT / 'device/huawei/lya/ack/wifi/lya-pcie-read-stability.h',
                    TARGET / 'platform/oal/pcie/lya-pcie-read-stability.h')
    anchor = b'        declare_dft_trace_key_info("pcie_detect_linkdown", OAL_DFT_TRACE_EXCEP);'
    data = replace(data, anchor,
                   b'        {\n'
                   b'            extern bool lya_wifi_retry_transient;\n'
                   b'            struct lya_pcie_read_stability lya_state = { 0 };\n'
                   b'            uint32_t lya_sample, lya_i;\n'
                   b'            for (lya_i = 0; lya_i < 24; lya_i++) {\n'
                   b'                udelay(10);\n'
                   b'                oal_pcie_io_trans((uintptr_t)&lya_sample, addr_map.va, sizeof(lya_sample));\n'
                   b'                lya_pcie_read_sample(&lya_state, lya_sample);\n'
                   b'                if (lya_state.streak >= 8) break;\n'
                   b'            }\n'
                   b'            pci_print_log(PCI_LOG_INFO, "lya shared-memory retry diagnostic valid=%u streak=%u value=%08x", lya_state.valid, lya_state.streak, lya_state.value);\n'
                   b'            if (READ_ONCE(lya_wifi_retry_transient) && pst_pci_dev->vendor == 0x19e5 &&\n'
                   b'                pst_pci_dev->device == 0x1103 && lya_state.streak >= 8) {\n'
                   b'                pci_print_log(PCI_LOG_INFO, "lya transient link check recovered");\n'
                   b'                return OAL_TRUE;\n'
                   b'            }\n'
                   b'        }\n'
                   b'#ifdef CONFIG_ARCH_KIRIN_PCIE\n'
                   b'        kirin_pcie_diag_snapshot(pst_pci_dev, "bar-failure");\n'
                   b'#endif\n' + anchor, 1)
    pcie_host.write_bytes(data)
    scan_chip = TARGET / 'wifi/chip/1103/wlan_chip_1103.c'
    scan_chip.write_bytes(adapt_legacy_scan_request(scan_chip.read_bytes()))
    scan_wal = TARGET / 'wifi/wal/wal_linux_scan.c'
    scan_wal.write_bytes(adapt_scan_policy(scan_wal.read_bytes()))
    shutil.copyfile(ROOT / 'device/huawei/lya/ack/wifi/lya-hi1103-scan-policy.h',
                    TARGET / 'wifi/wal/lya-hi1103-scan-policy.h')
    # The legacy HI1103 firmware appends a 15-byte scan trailer; the newer
    # host expects 19 bytes with the current M2S build. Decode the old trailer
    # into the newer host structure and use its actual length in all parsers.
    scan = TARGET / 'wifi/hmac/hmac_scan.c'
    data = scan.read_bytes()
    data = replace(data, b'#include "hmac_scan.h"',
                   b'#include "hmac_scan.h"\n#include "lya-hi1103-scan-abi.h"', 1)
    data = replace(data, b'    mac_scanned_result_extend_info_stru *scan_result_extend_info = NULL;',
                   b'    mac_scanned_result_extend_info_stru lya_scan_info;\n'
                   b'    mac_scanned_result_extend_info_stru *scan_result_extend_info = NULL;', 1)
    data = replace(data, b'sizeof(mac_scanned_result_extend_info_stru)', b'lya_scan_tail_size()', 2)
    anchor = b'    scan_result_extend_info = (mac_scanned_result_extend_info_stru *)(mgmt_frame + frame_len);'
    data = replace(data, anchor, anchor +
                   b'\n    if (get_hi110x_subchip_type() == BOARD_VERSION_HI1103) {\n'
                   b'        lya_scan_decode_legacy(&lya_scan_info, mgmt_frame + frame_len);\n'
                   b'        scan_result_extend_info = &lya_scan_info;\n'
                   b'    }', 1)
    anchor = b'    mgmt_len = hmac_scan_check_adaptive11r_need_akm_suite(hmac_vap, netbuf, buf_len, &ext_len);'
    data = replace(data, anchor,
                   b'    if (buf_len < lya_scan_tail_size() + MAC_80211_FRAME_LEN) {\n'
                   b'        oal_netbuf_free(netbuf);\n'
                   b'        return OAL_FAIL;\n'
                   b'    }\n' + anchor, 1)
    # The 11ax multi-BSSID parser runs before the common result handler; check
    # the original netbuf before either parser subtracts the trailer length.
    begin = data.index(b'uint32_t hmac_scan_proc_scanned_bss(')
    end = data.index(b'\nOAL_STATIC void hmac_scan_print_scan_record_info(', begin)
    part = data[begin:end]
    anchor = b'#ifdef _PRE_WLAN_FEATURE_11AX\n    if (g_wlan_spec_cfg->feature_11ax_is_open) {'
    part = replace(part, anchor,
                   b'    if (oal_unlikely(bss_mgmt_netbuf == NULL))\n'
                   b'        return OAL_ERR_CODE_PTR_NULL;\n'
                   b'    if (dtx_event->us_frame_len > oal_netbuf_len(bss_mgmt_netbuf) ||\n'
                   b'        dtx_event->us_frame_len < lya_scan_tail_size() + MAC_80211_FRAME_LEN +\n'
                   b'            MAC_TIME_STAMP_LEN + MAC_BEACON_INTERVAL_LEN + MAC_CAP_INFO_LEN) {\n'
                   b'        oal_netbuf_free(bss_mgmt_netbuf);\n'
                   b'        return OAL_FAIL;\n'
                   b'    }\n\n' + anchor, 1)
    data = data[:begin] + part + data[end:]
    scan.write_bytes(data)
    shutil.copyfile(ROOT / 'device/huawei/lya/ack/wifi/lya-hi1103-scan-abi.h',
                    TARGET / 'wifi/hmac/lya-hi1103-scan-abi.h')
    for filename, count in (('hmac_11r.c', 2), ('hmac_11ax.c', 3)):
        path = TARGET / 'wifi/hmac' / filename
        data = path.read_bytes()
        first_include = b'#include "hmac_11r.h"' if filename == 'hmac_11r.c' else b'#include "hmac_scan.h"'
        data = replace(data, first_include, first_include + b'\n#include "lya-hi1103-scan-abi.h"', 1)
        data = replace(data, b'sizeof(mac_scanned_result_extend_info_stru)', b'lya_scan_tail_size()', count)
        path.write_bytes(data)
    # The 1103 transmit adapter copies a 19-byte control prefix directly to
    # firmware; newer fields at bytes 12–19 do not match EMUI 9's wire ABI.
    tx = TARGET / 'wifi/hmac/hmac_hcc_adapt.c'
    data = tx.read_bytes()
    data = replace(data, b'#include "hmac_hcc_adapt.h"',
                   b'#include "hmac_hcc_adapt.h"\n#include "lya-hi1103-legacy-tx.h"\n'
                   b'#include "lya-hi1103-legacy-ctx.h"\n#include "lya-hi1103-legacy-user.h"\n'
                   b'#include "lya-hi1103-legacy-join.h"', 1)
    data = replace(data, b'    pst_hdr->uc_nest_sub_type = pst_event_hdr->uc_sub_type;',
                   b'    pst_hdr->uc_nest_sub_type = lya_hi1103_legacy_ctx_subtype(\n'
                   b'        pst_event_hdr->en_type, pst_event_hdr->uc_sub_type);', 1)
    # Both add-user events carry this same structure. Translate a private copy,
    # leaving the live host event and user capability structures untouched.
    anchor = b'    return hmac_hcc_tx_event_payload_to_netbuf(pst_event_mem, sizeof(dmac_ctx_add_user_stru));'
    data = replace(data, anchor,
                   b'    dmac_ctx_add_user_stru wire;\n'
                   b'    if (oal_warn_on(pst_event_mem == NULL))\n'
                   b'        return OAL_ERR_CODE_PTR_NULL;\n'
                   b'    wire = *(dmac_ctx_add_user_stru *)frw_get_event_payload(pst_event_mem);\n'
                   b'    lya_hi1103_legacy_user(&wire);\n'
                   b'    return hmac_hcc_tx_event_buf_to_netbuf(pst_event_mem, (uint8_t *)&wire, sizeof(wire));', 2)
    # The newer join payload appends fields and reuses the legacy reserved
    # byte. Send the EMUI 9 HI1103 structure, preserving the host event.
    anchor = b'    return hmac_hcc_tx_event_payload_to_netbuf(pst_event_mem, sizeof(dmac_ctx_join_req_set_reg_stru));'
    data = replace(data, anchor,
                   b'    struct lya_hi1103_join_wire wire;\n'
                   b'    if (oal_warn_on(pst_event_mem == NULL))\n'
                   b'        return OAL_ERR_CODE_PTR_NULL;\n'
                   b'    if (!lya_hi1103_make_join_wire(&wire,\n'
                   b'        (dmac_ctx_join_req_set_reg_stru *)frw_get_event_payload(pst_event_mem)))\n'
                   b'        return OAL_FAIL;\n'
                   b'#ifdef CONFIG_LYA_HI1103_PACKET_TRACE\n'
                   b'    pr_info_ratelimited("lya-hi1103-join-wire: channel=%u band=%u bw=%u idx=%u rate=%*phN\\n",\n'
                   b'        wire.channel[0], wire.channel[1], wire.channel[2], wire.channel[3],\n'
                   b'        (int)sizeof(wire.min_rate), &wire.min_rate);\n'
                   b'#endif\n'
                   b'    return hmac_hcc_tx_event_buf_to_netbuf(pst_event_mem, (uint8_t *)&wire, sizeof(wire));', 1)
    # Keep the newer host's structures intact; translate only the final DMAC
    # payload. The older format has five DPN rows before extreme points/RF ID.
    cfg = TARGET / 'wifi/hmac/hmac_config.c'
    cfg_data = cfg.read_bytes()
    anchor = b'uint32_t hmac_config_set_cus_dyn_cali(mac_vap_stru *pst_mac_vap, uint16_t us_len, uint8_t *puc_param)'
    cfg_data = replace(cfg_data, anchor, b'#include "lya-hi1103-legacy-dyn-cali.h"\n\n' + anchor, 1)
    anchor = b'    ret = hmac_config_send_event(pst_mac_vap, WLAN_CFGID_SET_CUS_DYN_CALI_PARAM, us_len, puc_param);'
    cfg_data = replace(cfg_data, anchor,
        b'    struct lya_hi1103_dyn_cali_wire wire;\n'
        b'    if (puc_param == NULL || us_len != sizeof(mac_cus_dy_cali_param_stru))\n'
        b'        return OAL_FAIL;\n'
        b'    lya_hi1103_make_dyn_cali(&wire, (const mac_cus_dy_cali_param_stru *)puc_param);\n'
        b'#ifdef CONFIG_LYA_HI1103_PACKET_TRACE\n'
        b'    pr_info_ratelimited("lya-hi1103-dyn-cali: rf=%u host=%u wire=%u\\n",\n'
        b'        wire.rf_id, us_len, (unsigned int)sizeof(wire));\n'
        b'#endif\n'
        b'    ret = hmac_config_send_event(pst_mac_vap, WLAN_CFGID_SET_CUS_DYN_CALI_PARAM,\n'
        b'        sizeof(wire), (uint8_t *)&wire);', 1)
    cfg.write_bytes(cfg_data)
    shutil.copyfile(ROOT / 'device/huawei/lya/ack/wifi/lya-hi1103-legacy-dyn-cali.h',
                    TARGET / 'wifi/hmac/lya-hi1103-legacy-dyn-cali.h')
    # Distinguish the four-byte firmware status update from the host timeout
    # that later converts its cached auth byte to 5250 + status.
    status_path = TARGET / 'wifi/hmac/hmac_config.c'
    status_data = status_path.read_bytes()
    anchor = b'    pst_param = (mac_cfg_query_mngpkt_sendstat_stru *)puc_param;'
    status_data = replace(status_data, anchor,
        b'    if (puc_param == NULL || uc_len < sizeof(*pst_param))\n'
        b'        return OAL_FAIL;\n'
        b'#ifdef CONFIG_LYA_HI1103_PACKET_TRACE\n'
        b'    pr_info_ratelimited("lya-hi1103-sendstat: vap=%u len=%u raw=%*phN\\n",\n'
        b'        pst_mac_vap->uc_vap_id, uc_len, (int)sizeof(*pst_param), puc_param);\n'
        b'#endif\n' + anchor, 1)
    status_path.write_bytes(status_data)
    status_path = TARGET / 'wifi/hmac/hmac_mgmt_sta.c'
    status_data = status_path.read_bytes()
    anchor = b'        if (st_mngpkt_sendstat_info.uc_auth_req_st > 0) {'
    status_data = replace(status_data, anchor,
        b'#ifdef CONFIG_LYA_HI1103_PACKET_TRACE\n'
        b'        pr_info_ratelimited("lya-hi1103-auth-timeout: vap=%u state=%u cached_auth=%u base_status=%u\\n",\n'
        b'            pst_hmac_sta->st_vap_base_info.uc_vap_id,\n'
        b'            pst_hmac_sta->st_vap_base_info.en_vap_state,\n'
        b'            st_mngpkt_sendstat_info.uc_auth_req_st, st_auth_rsp.us_status_code);\n'
        b'#endif\n' + anchor, 1)
    status_data = replace(status_data, b'#include "hmac_degradation.h"',
        b'#include "hmac_degradation.h"\n#include "lya-hi1103-join-control.h"', 1)
    anchor = b'    ret = hmac_sta_update_join_req_params_update_mib_cap(pst_hmac_vap, pst_join_req, &st_cfg_mode);'
    status_data = replace(status_data, anchor,
        b'    lya_hi1103_limit_join(pst_join_req);\n' + anchor, 1)
    status_path.write_bytes(status_data)
    shutil.copyfile(ROOT / 'device/huawei/lya/ack/wifi/lya-hi1103-join-control.h',
                    TARGET / 'wifi/hmac/lya-hi1103-join-control.h')
    # The old reference optionally inserts a flow-control CRX subtype before
    # disconnect events. Log only metadata until the actual firmware's choice
    # is established; mapping speculatively could misroute a real disconnect.
    data = replace(data,
                   b'    pst_hmac_vap = (hmac_vap_stru *)mac_res_get_hmac_vap(pst_extend_hdr->vap_id);',
                   b'#ifdef CONFIG_LYA_HI1103_PACKET_TRACE\n'
                   b'    if (pst_extend_hdr->en_nest_type == FRW_EVENT_TYPE_WLAN_CRX &&\n'
                   b'        pst_extend_hdr->uc_nest_sub_type >= 8 &&\n'
                   b'        pst_extend_hdr->uc_nest_sub_type <= 12)\n'
                   b'        pr_info_ratelimited("lya-hi1103-crx: subtype=%u bytes=%u vap=%u\\n",\n'
                   b'            pst_extend_hdr->uc_nest_sub_type,\n'
                   b'            (unsigned int)oal_netbuf_len(pst_hcc_netbuf->pst_netbuf),\n'
                   b'            pst_extend_hdr->vap_id);\n'
                   b'#endif\n'
                   b'    pst_hmac_vap = (hmac_vap_stru *)mac_res_get_hmac_vap(pst_extend_hdr->vap_id);', 1)
    start = data.index(b'void hmac_adjust_netbuf_data(')
    end = data.index(b'\nvoid hmac_format_netbuf_header(', start)
    part = data[start:end]
    anchor = b'        l_ret += memcpy_s(puc_data_hdr, uc_cb_length, (uint8_t *)pst_tx_ctrl, uc_cb_length);'
    part = replace(part, anchor, anchor + b'\n        if (l_ret == EOK)\n'
                   b'            lya_hi1103_legacy_tx_cb(puc_data_hdr, pst_tx_ctrl);', 2)
    data = data[:start] + part + data[end:]
    # Observe the serialized management control prefix before ownership passes
    # to HCC. Do not dereference the skb after hcc_tx: it may already be freed.
    anchor_send = b'    hmac_hcc_tx_netbuf_auto(pst_hcc_event_mem, pst_netbuf, uc_cb_length + MAX_MAC_HEAD_LEN);'
    data = replace(data, anchor_send,
                   b'#ifdef CONFIG_LYA_HI1103_PACKET_TRACE\n'
                   b'    if (en_type == FRW_EVENT_TYPE_WLAN_CTX &&\n'
                   b'        uc_sub_type == DMAC_WLAN_CTX_EVENT_SUB_TYPE_MGMT &&\n'
                   b'        oal_netbuf_len(pst_netbuf) >= uc_cb_length + MAC_80211_FRAME_LEN)\n'
                   b'        pr_info_ratelimited("lya-hi1103-mgmt-wire: vap=%u bytes=%u cb=%*phN fc=%02x%02x\\n",\n'
                   b'            pst_event_hdr->uc_vap_id, (unsigned int)oal_netbuf_len(pst_netbuf),\n'
                   b'            (int)uc_cb_length, oal_netbuf_data(pst_netbuf),\n'
                   b'            oal_netbuf_data(pst_netbuf)[uc_cb_length],\n'
                   b'            oal_netbuf_data(pst_netbuf)[uc_cb_length + 1]);\n'
                   b'#endif\n' + anchor_send, 1)
    anchor_hcc = b'    ret = (uint32_t)hcc_tx(hcc_get_110x_handler(), pst_netbuf, &st_hcc_transfer_param);'
    data = replace(data, anchor_hcc, anchor_hcc +
                   b'\n#ifdef CONFIG_LYA_HI1103_PACKET_TRACE\n'
                   b'    if (pst_event_hdr->en_type == FRW_EVENT_TYPE_WLAN_CTX &&\n'
                   b'        pst_event_hdr->uc_sub_type == DMAC_WLAN_CTX_EVENT_SUB_TYPE_MGMT)\n'
                   b'        pr_info_ratelimited("lya-hi1103-mgmt-hcc: vap=%u hdr=%u queue=%u fc=%u raw_ret=%d\\n",\n'
                   b'            pst_event_hdr->uc_vap_id, hdr_len, queue_id, fc_type, (int32_t)ret);\n'
                   b'#endif', 1)
    tx.write_bytes(data)
    # Trace CPU-owned headers at DMA boundaries; never read a mapped buffer.
    trace_header = ROOT / 'device/huawei/lya/ack/wifi/lya-pcie-mgmt-trace.h'
    shutil.copyfile(trace_header, TARGET / 'platform/oal/pcie/lya-pcie-mgmt-trace.h')
    for rel, include in (('platform/oal/pcie/edma/pcie_edma_host.c', '../lya-pcie-mgmt-trace.h'),
                         ('platform/oal/pcie/pcie_host.c', 'lya-pcie-mgmt-trace.h')):
        path = TARGET / rel
        data = path.read_bytes()
        anchor = b'#include "plat_pm.h"'
        data = replace(data, anchor, anchor + b'\n#include "' + include.encode() + b'"', 1)
        if '/edma/' in rel:
            anchor = b'        pci_dma_addr = dma_map_single(&pst_pci_dev->dev, oal_netbuf_data(pst_netbuf),'
            # The first mapping supplies RX buffers; only instrument TX here.
            start = data.index(b'int32_t oal_pcie_send_netbuf_list(')
            data = data[:start] + replace(data[start:], anchor,
                b'        lya_pcie_trace_mgmt("map", pst_netbuf, qtype);\n' + anchor, 1)
            anchor = b'        oal_pcie_h2d_doorbell(pci_res);'
            data = replace(data, anchor, anchor +
                b'\n#ifdef CONFIG_LYA_HI1103_PACKET_TRACE\n'
                b'        pr_info_ratelimited("lya-pcie-tx-publish: queue=%u count=%d\\n", qtype, total_cnt);\n#endif', 1)
        else:
            anchor = b'    oal_pcie_unmap_tx_netbuf(pci_res, netbuf);'
            data = replace(data, anchor, anchor +
                b'\n    lya_pcie_trace_mgmt("reclaim", netbuf, -1);', 1)
        path.write_bytes(data)
    shutil.copyfile(ROOT / 'device/huawei/lya/ack/wifi/lya-hi1103-legacy-tx.h',
                    TARGET / 'wifi/hmac/lya-hi1103-legacy-tx.h')
    shutil.copyfile(ROOT / 'device/huawei/lya/ack/wifi/lya-hi1103-legacy-ctx.h',
                    TARGET / 'wifi/hmac/lya-hi1103-legacy-ctx.h')
    shutil.copyfile(ROOT / 'device/huawei/lya/ack/wifi/lya-hi1103-legacy-user.h',
                    TARGET / 'wifi/hmac/lya-hi1103-legacy-user.h')
    shutil.copyfile(ROOT / 'device/huawei/lya/ack/wifi/lya-hi1103-legacy-join.h',
                    TARGET / 'wifi/hmac/lya-hi1103-legacy-join.h')
    join_source = TARGET / 'wifi/hmac/hmac_mgmt_sta.c'
    data = join_source.read_bytes()
    data = replace(data, b'if (uc_min_rate_idx == 0x08) {',
                   b'if (uc_protocol == 1 && uc_min_rate_idx == WLAN_11AG_24M_BPS) {', 1)
    join_source.write_bytes(data)
    power = TARGET / 'platform/pm/plat_pm_wlan.c'
    power.write_bytes(adapt_diagnostic_wifi_power(power.read_bytes()))
    with power.open('ab') as output:
        output.write(b'\n#include "lya-wlan-suspend.inc"\n')
    shutil.copyfile(ROOT / 'device/huawei/lya/ack/wifi/lya-wlan-suspend.inc',
                    power.parent / 'lya-wlan-suspend.inc')
    adapt_hcc_system_suspend()
    cfg = TARGET / 'wifi/wal/wal_linux_cfg80211.c'
    data = adapt_diagnostic_station_power(cfg.read_bytes())
    # The vendor dump stub returns success without filling a station for every
    # index, so nl80211 clients receive an unbounded stream of empty entries.
    # The diagnostic port is station-only: enumerate its connected AP once,
    # using the same queried station data as get_station, then end the dump.
    start = data.index(b'OAL_STATIC int32_t wal_cfg80211_dump_station(')
    end = data.index(b'\n\nOAL_STATIC uint32_t wal_is_p2p_group_exist(', start)
    part = replace(data[start:end], b'    return OAL_SUCC;', b'''    mac_vap_stru *vap;

    if (!pst_wiphy || !pst_dev || !puc_mac || !pst_sta_info)
        return -OAL_EINVAL;
    if (int_index != 0)
        return -OAL_ENOENT;
    vap = oal_net_dev_priv(pst_dev);
    if (!vap || vap->en_vap_mode != WLAN_VAP_MODE_BSS_STA ||
        vap->en_vap_state != MAC_VAP_STATE_UP ||
        !is_valid_ether_addr(vap->auc_bssid))
        return -OAL_ENOENT;
    oal_set_mac_addr(puc_mac, vap->auc_bssid);
    return wal_cfg80211_get_station(pst_wiphy, pst_dev, puc_mac, pst_sta_info);''', 1)
    data = data[:start] + part + data[end:]
    # The old HI1103 station reply's rate structure has reserved bytes where
    # the newer firmware reports beacon RSSI and an additional RX bitrate.
    # Do not present those bytes as valid measurements to nl80211 clients.
    data = replace(data, b'    sta_info->filled |= BIT(NL80211_STA_INFO_RX_BITRATE);\n'
                   b'    sta_info->rxrate.legacy = stats->rxrate.legacy;',
                   b'    /* No RX bitrate in the EMUI 9 HI1103 station reply. */', 1)
    data = replace(data, b'    sta_info->filled |= BIT(NL80211_STA_INFO_BEACON_SIGNAL_AVG);\n'
                   b'    sta_info->rx_beacon_signal_avg = hmac_vap->beacon_rssi;',
                   b'    /* The legacy HI1103 beacon RSSI byte is reserved. */', 1)
    cfg.write_bytes(data)
    # The failing shared-memory address lies in HI1103 inbound region 1.
    # Read its seven control words over the existing GPIO-SSI error-dump
    # path, which remains usable when PCIe BAR memory is inaccessible.
    ssi = TARGET / 'platform/board/ssi_hi1103.c'
    data = ssi.read_bytes()
    marker = b'static ssi_reg_info g_hi1103_pcie_dma_ctrl_full ='
    data = replace(data, marker,
                   b'static ssi_reg_info g_lya_hi1103_pcie_iatu1 = { 0x40104300, 0x1c, SSI_RW_DWORD_MOD };\n' + marker, 1)
    marker = b'    &g_hi1103_pcie_dma_ctrl_full\n};'
    data = replace(data, marker, b'    &g_hi1103_pcie_dma_ctrl_full,\n'
                   b'    &g_lya_hi1103_pcie_iatu1\n};', 1)
    ssi.write_bytes(data)
    # SCHED_NORMAL accepts only sched_priority=0; the vendor's PCIe receive
    # worker passes MIN_NICE as its desired nice value, not an RT priority.
    # Passing -20 to sched_setscheduler fails with EINVAL on both kernels.
    bus = TARGET / "platform/oal/oal_hcc_bus.c"
    data = bus.read_bytes()
    data = replace(data,
                   b"    param.sched_priority = prio;\n    ret = sched_setscheduler(tsk, policy, &param);",
                   b"    param.sched_priority = policy == SCHED_NORMAL ? 0 : prio;\n"
                   b"    ret = sched_setscheduler(tsk, policy, &param);\n"
                   b"    if (!ret && policy == SCHED_NORMAL)\n"
                   b"        set_user_nice(tsk, prio);", 1)
    bus.write_bytes(data)
    # The EMUI 9 HI1103 firmware predates inserted customization enum IDs.
    # Translate the serialized TLVs rather than changing host-side enums.
    custom = TARGET / "wifi/chip/1103/hisi_customize_wifi_hi1103.c"
    data = custom.read_bytes()
    anchor = b"static int32_t hwifi_hcc_custom_get_data(uint16_t syn_id, oal_netbuf_stru *netbuf)"
    data = replace(data, anchor, b'#include "lya-hi1103-legacy-custom.h"\n\n' + anchor, 1)
    start = data.index(anchor)
    end = data.index(b"    return data_len;\n}", start)
    data = data[:end] + data[end:].replace(
        b"    return data_len;\n}",
        b"    if (syn_id == CUSTOM_CFGID_INI_ID || syn_id == CUSTOM_CFGID_PRIV_INI_ID)\n"
        b"        return lya_hi1103_legacy_custom(netbuf_data, data_len, syn_id == CUSTOM_CFGID_INI_ID);\n"
        b"    return data_len;\n}", 1)
    custom.write_bytes(data)
    shutil.copyfile(ROOT / "device/huawei/lya/ack/wifi/lya-hi1103-legacy-custom.h",
                    TARGET / "wifi/chip/1103/lya-hi1103-legacy-custom.h")
    # EMUI 9's DTS calibration message has five DPD words per RF chain;
    # the newer host has seven, shifting every following firmware field.
    data = custom.read_bytes()
    anchor = b'OAL_STATIC uint32_t hwifi_config_init_dts_cali(oal_net_device_stru *pst_cfg_net_dev)'
    data = replace(data, anchor, b'#include "lya-hi1103-legacy-dts-cali.h"\n\n' + anchor, 1)
    start = data.index(anchor)
    end = data.index(b'\n\nOAL_STATIC uint32_t hwifi_cfg_init_cus_5g_160m_dpn_cali', start)
    part = data[start:end]
    part = replace(part, b'    mac_cus_dts_cali_stru st_cus_cali;',
                   b'    mac_cus_dts_cali_stru st_cus_cali;\n'
                   b'    struct lya_hi1103_legacy_dts_cali legacy_cali;', 1)
    part = replace(part, b'    if (EOK != memcpy_s(st_write_msg.auc_value,',
                   b'    lya_hi1103_make_legacy_dts_cali(&legacy_cali, &st_cus_cali);\n'
                   b'    if (EOK != memcpy_s(st_write_msg.auc_value,', 1)
    part = replace(part, b'(int8_t *)&st_cus_cali, sizeof(mac_cus_dts_cali_stru)',
                   b'(int8_t *)&legacy_cali, sizeof(legacy_cali)', 1)
    part = replace(part, b'    offset += sizeof(mac_cus_dts_cali_stru);',
                   b'    offset += sizeof(legacy_cali);', 1)
    custom.write_bytes(data[:start] + part + data[end:])
    shutil.copyfile(ROOT / 'device/huawei/lya/ack/wifi/lya-hi1103-legacy-dts-cali.h',
                    TARGET / 'wifi/chip/1103/lya-hi1103-legacy-dts-cali.h')
    # The newer RF structure adds fields inside each FEM entry and new arrays;
    # the EMUI 9 HI1103 firmware consumes the original shorter wire layout.
    data = custom.read_bytes()
    anchor = b'OAL_STATIC void hwifi_config_init_ini_rf(oal_net_device_stru *pst_cfg_net_dev)'
    data = replace(data, anchor, b'#include "lya-hi1103-legacy-rf.h"\n\n' + anchor, 1)
    start = data.index(anchor)
    end = data.index(b'\n\nOAL_STATIC void hwifi_config_init_ini_log', start)
    part = data[start:end]
    part = replace(part, b'    uint16_t us_event_len = sizeof(mac_cfg_customize_rf);',
                   b'    mac_cfg_customize_rf host_rf;\n'
                   b'    struct lya_hi1103_legacy_rf legacy_rf;\n'
                   b'    uint16_t us_event_len = sizeof(legacy_rf);', 1)
    part = replace(part, b'    ret = hwifi_cfg_front_end(st_write_msg.auc_value);',
                   b'    ret = hwifi_cfg_front_end((uint8_t *)&host_rf);', 1)
    anchor_send = b'    ret = (uint32_t)wal_send_cfg_event(pst_cfg_net_dev, WAL_MSG_TYPE_WRITE,'
    part = replace(part, anchor_send,
                   b'    lya_hi1103_make_legacy_rf(&legacy_rf, &host_rf);\n'
                   b'    if (memcpy_s(st_write_msg.auc_value, sizeof(st_write_msg.auc_value),\n'
                   b'                 &legacy_rf, sizeof(legacy_rf)) != EOK)\n'
                   b'        return;\n' + anchor_send, 1)
    custom.write_bytes(data[:start] + part + data[end:])
    shutil.copyfile(ROOT / 'device/huawei/lya/ack/wifi/lya-hi1103-legacy-rf.h',
                    TARGET / 'wifi/chip/1103/lya-hi1103-legacy-rf.h')
    # The old HI1103 firmware expects the original single set of regulatory
    # limits and SAR values; the newer structure has inserted per-chain data.
    data = custom.read_bytes()
    anchor = b'uint32_t hwifi_config_init_nvram_main_1103(oal_net_device_stru *pst_cfg_net_dev)'
    data = replace(data, anchor, b'#include "lya-hi1103-legacy-nvram.h"\n\n' + anchor, 1)
    start = data.index(anchor)
    end = data.index(b'\n\nvoid hwifi_config_cpu_freq_ini_param_1103', start)
    part = data[start:end]
    part = replace(part, b'    uint16_t us_offset = sizeof(wlan_cust_nvram_params);',
                   b'    struct lya_hi1103_legacy_nvram legacy_nvram;\n'
                   b'    uint16_t us_offset = sizeof(legacy_nvram);', 1)
    part = replace(part, b'    WAL_WRITE_MSG_HDR_INIT(&st_write_msg, WLAN_CFGID_SET_CUS_NVRAM_PARAM, us_offset);',
                   b'    lya_hi1103_make_legacy_nvram(&legacy_nvram, hwifi_get_init_nvram_params());\n'
                   b'    WAL_WRITE_MSG_HDR_INIT(&st_write_msg, WLAN_CFGID_SET_CUS_NVRAM_PARAM, us_offset);', 1)
    part = replace(part, b'hwifi_get_nvram_params(), us_offset);', b'&legacy_nvram, us_offset);', 1)
    custom.write_bytes(data[:start] + part + data[end:])
    shutil.copyfile(ROOT / 'device/huawei/lya/ack/wifi/lya-hi1103-legacy-nvram.h',
                    TARGET / 'wifi/chip/1103/lya-hi1103-legacy-nvram.h')
    # The EMUI 9 HI1103 default configuration uses the 0x4a00 two-channel
    # stream. The newer HI1103 structure appended 216 bytes of ADC data per
    # channel and enlarged that stream to 0x4bb0. Keep its buffer allocation
    # sufficiently large, but restore the legacy stream and per-channel stride.
    cali_platform = TARGET / 'platform/pm/plat_cali.h'
    data = cali_platform.read_bytes()
    data = replace(data, b'#define RF_CALI_DATA_BUF_LEN             0x4bb0',
                   b'#define RF_CALI_DATA_BUF_LEN             0x4a00', 1)
    data = replace(data, b'#define OAL_DOUBLE_CALI_DATA_STRU_LEN (OAL_SINGLE_CALI_DATA_STRU_LEN)',
                   b'#define OAL_DOUBLE_CALI_DATA_STRU_LEN (RF_CALI_DATA_BUF_LEN + 8)', 1)
    cali_platform.write_bytes(data)
    cali_header = TARGET / 'wifi/hmac/hmac_cali_mgmt.h'
    data = cali_header.read_bytes()
    data = replace(data, b'    hi1103_adc_cali_param_stru st_adc_cali_data;\n} hi1103_cali_param_stru;',
                   b'} hi1103_cali_param_stru;', 1)
    cali_header.write_bytes(data)
    cali_impl = TARGET / 'wifi/hmac/hmac_cali_mgmt.c'
    data = cali_impl.read_bytes()
    anchor = b'uint32_t hmac_send_cali_data_1103(mac_vap_stru *pst_mac_vap, wlan_h2d_cali_data_type_enum_uint8 data_type)'
    start = data.index(anchor)
    end = data.index(b'\nuint32_t hmac_send_cali_data_1105(', start)
    part = data[start:end]
    part = replace(part, b'    pst_cali_data->en_need_close_fem_cali = g_en_need_close_fem_cali;\n',
                   b'    /* This byte is reserved in the legacy firmware layout. */\n'
                   b'    BUILD_BUG_ON(sizeof(hi1103_adc_cali_param_stru) != 216);\n'
                   b'    BUILD_BUG_ON(sizeof(hi1103_cali_param_stru) !=\n'
                   b'                 RF_SINGLE_CHAN_CALI_DATA_BUF_LEN);\n', 1)
    cali_impl.write_bytes(data[:start] + part + data[end:])
    # Huawei's factory self-calibration switch uses this existing control to
    # retain the configured refresh bit on every WLAN open. Test the same
    # behavior on LYA while reconnect-after-power-cycle remains unresolved.
    cali_custom = TARGET / 'wifi/customize/hisi_customize_wifi.c'
    data = cali_custom.read_bytes()
    data = replace(data,
                   b'oal_bool_enum_uint8 g_wlan_cal_intvl_enable = OAL_TRUE;',
                   b'oal_bool_enum_uint8 g_wlan_cal_intvl_enable = OAL_FALSE;', 1)
    cali_custom.write_bytes(data)
    for filename in ('wal_linux_ioctl.c', 'wal_linux_cfg80211.c', 'wal_linux_netdev_ops.c'):
        path = TARGET / 'wifi/wal' / filename
        path.write_bytes(adapt_netdev_address(path.read_bytes(), filename))
    for filename in ('wal_linux_ioctl.c', 'wal_linux_cfg80211.c'):
        path = TARGET / 'wifi/wal' / filename
        path.write_bytes(adapt_regdomain(path.read_bytes(), filename))
    path = TARGET / 'wifi/wal/wal_linux_cfg80211.c'
    path.write_bytes(adapt_p2p_registration(path.read_bytes()))
    # A second PCIe power-on currently produces repeated device-ready events
    # and a link failure on this board. Keep the first calibrated instance
    # powered only for diagnostics while investigating that lifecycle bug.
    wifi_main = TARGET / 'wifi/main/main.c'
    data = wifi_main.read_bytes()
    data = adapt_calibration_status(data)
    data = replace(data, b'        wlan_pm_close();',
                   b'#ifndef CONFIG_LYA_HI1103_DIAGNOSTIC\n'
                   b'        wlan_pm_close();\n'
                   b'#endif\n', 1)
    wifi_main.write_bytes(data)
    for name in ("linux/mtd/hisi_nve_interface.h", "huawei_platform/sensor/hw_comm_pmic.h"):
        archive_name = "Code_Opensource/kernel/include/" + name
        original = MANIFEST.parent / archive_name
        if hashlib.sha256(original.read_bytes()).hexdigest() != manifest["files"][archive_name]:
            raise SystemExit(f"Platform header hash mismatch: {name}")
        dest = TARGET / "compat-include" / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(original, dest)
    secure = TARGET / "common/inc/securec.h"
    data = secure.read_bytes()
    data = replace(data, b"#include <stdarg.h>",
                   b"#ifdef __KERNEL__\n#include <linux/stdarg.h>\n#else\n#include <stdarg.h>\n#endif", 1)
    secure.write_bytes(data)
    chr_source = TARGET / "common/chr_log/chr_devs.c"
    data = replace(chr_source.read_bytes(), b"#include <stdarg.h>", b"#include <linux/stdarg.h>", 1)
    chr_source.write_bytes(data)

    # This optional host workqueue wakes CPU0 every two seconds. Its feeder
    # freezes during s2idle while the timer can still report a false stall.
    # Select the vendor's disabled startup path independently of SSI logging.
    softwdt = TARGET / "platform/oal/oal_softwdt.c"
    data = replace(softwdt.read_bytes(),
                   b"#ifdef PLATFORM_SSI_FULL_LOG\nOAL_STATIC int32_t g_disable_wdt_flag = 0;\n"
                   b"#else\nOAL_STATIC int32_t g_disable_wdt_flag = 1;\n#endif\n",
                   b"OAL_STATIC int32_t g_disable_wdt_flag = 1;\n", 1)
    # The driver consults the flag only at init and exit. A live toggle
    # would leave teardown out of sync with workqueue ownership.
    data = replace(data, b"oal_debug_module_param(g_disable_wdt_flag, int, S_IRUGO | S_IWUSR);",
                   b"oal_debug_module_param(g_disable_wdt_flag, int, S_IRUGO);", 1)
    softwdt.write_bytes(data)

    util = TARGET / "platform/inc/oal/linux/arch/oal_util.h"
    data = util.read_bytes()
    data = replace(data, b"    random_ether_addr(addr);", b"    eth_random_addr(addr);", 1)
    data = replace(data, b"    mm_segment_t fs;\n", b"", 5)
    data = replace(data, b"    fs = get_fs();\n    set_fs(KERNEL_DS);\n", b"", 5)
    data = replace(data, b"    set_fs(fs);\n", b"", 5)
    data = replace(data,
                   b"    i_ret = file->f_op->write(file, pc_string, ul_length, &file->f_pos);\n\n    return file;",
                   b"    i_ret = kernel_write(file, pc_string, ul_length, &file->f_pos);\n\n    return i_ret < 0 ? NULL : file;", 1)
    util.write_bytes(data)

    # The target is ACK 6.18: retain nanosecond precision while replacing the
    # removed 32-bit timespec and timer deletion interfaces.
    data = util.read_bytes()
    data = replace(data, b"    struct timespec ts;", b"    struct timespec64 ts;", 1)
    data = replace(data, b"ktime_to_timespec(ktime_get_boottime())",
                   b"ktime_to_timespec64(ktime_get_boottime())", 1)
    util.write_bytes(data)
    schedule = TARGET / "platform/inc/oal/linux/arch/oal_schedule.h"
    data = adapt_legacy_timer(schedule.read_bytes())
    data = replace(data, b"    struct timespec ts = {0};", b"    struct timespec64 ts = {0};", 1)
    data = replace(data, b"    getnstimeofday(&ts);", b"    ktime_get_real_ts64(&ts);", 1)
    begin = data.index(b"OAL_STATIC OAL_INLINE void oal_wakeup_source_init(")
    end = data.index(b"\n\n#endif /* end of oal_schedule.h */", begin)
    replacement = b'''struct lya_wakeup_source {
    struct wakeup_source *source;
    const char *name;
};

OAL_STATIC OAL_INLINE void oal_wakeup_source_init(struct lya_wakeup_source *ws,
    const char *name)
{
    ws->name = name;
    ws->source = wakeup_source_register(NULL, name);
    WARN_ON_ONCE(!ws->source);
}

OAL_STATIC OAL_INLINE void oal_wakeup_source_trash(struct lya_wakeup_source *ws)
{
    if (!ws || !ws->source)
        return;
    wakeup_source_unregister(ws->source);
    ws->source = NULL;
}
'''
    data = data[:begin] + replacement + data[end:]
    schedule.write_bytes(data)
    # The WLAN PM watchdog already uses the modern timer API directly.
    # Keep that field native; the wrapper is for legacy OAL callers only.
    pm_header = TARGET / "platform/pm/plat_pm_wlan.h"
    data = replace(pm_header.read_bytes(), b"oal_timer_list_stru st_watchdog_timer;",
                   b"struct timer_list st_watchdog_timer;", 1)
    data = replace(data, b'extern struct wlan_pm_s *wlan_pm_get_drv(void);',
                   b'extern struct wlan_pm_s *wlan_pm_get_drv(void);\n'
                   b'int lya_wlan_suspend_quiesce(void);\n'
                   b'int lya_wlan_resume_wake(void);', 1)
    pm_header.write_bytes(data)

    wake = TARGET / "platform/inc/oal/oal_schedule.h"
    data = wake.read_bytes()
    data = replace(data, b"struct wakeup_source st_wakelock;", b"struct lya_wakeup_source st_wakelock;", 1)
    data = replace(data, b"__pm_stay_awake(&pst_wakelock->st_wakelock)",
                   b"__pm_stay_awake(pst_wakelock->st_wakelock.source)", 2)
    data = replace(data, b"__pm_relax(&pst_wakelock->st_wakelock)",
                   b"__pm_relax(pst_wakelock->st_wakelock.source)", 2)
    data = replace(data, b"__pm_wakeup_event(&pst_wakelock->st_wakelock,",
                   b"__pm_wakeup_event(pst_wakelock->st_wakelock.source,", 1)
    data = replace(data, b"return pst_wakelock->st_wakelock.active;",
                   b"return pst_wakelock->st_wakelock.source && pst_wakelock->st_wakelock.source->active;", 1)
    wake.write_bytes(data)
    pm = TARGET / "platform/pm/plat_pm.c"
    data = pm.read_bytes()
    data = replace(data, b"__pm_stay_awake(&pst_bfg_wake_lock->st_wakelock)",
                   b"__pm_stay_awake(pst_bfg_wake_lock->st_wakelock.source)", 1)
    data = replace(data, b"__pm_relax(&pst_bfg_wake_lock->st_wakelock)",
                   b"__pm_relax(pst_bfg_wake_lock->st_wakelock.source)", 1)
    data = replace(data, b"waitqueue_active(&pm_data->host_wkup_dev_comp.wait)",
                   b"swait_active(&pm_data->host_wkup_dev_comp.wait)", 1)
    data = replace(data, b"#ifdef ASYNCB_SUSPENDED\n    uint32_t loop_tty_resume_cnt = 0;\n#endif",
                   b"    uint32_t loop_tty_resume_cnt = 0;", 1)
    data = replace(data, b"from_timer(pm_data, t, bfg_timer)",
                   b"timer_container_of(pm_data, t, bfg_timer)", 1)
    data = replace(data, b"from_timer(pm_data, t, dev_ack_timer)",
                   b"timer_container_of(pm_data, t, dev_ack_timer)", 1)
    data = replace(data, b"del_timer_sync(&pm_data->bfg_timer)",
                   b"timer_delete_sync(&pm_data->bfg_timer)", 2)
    data = replace(data, b"del_timer_sync(&pm_data->dev_ack_timer)",
                   b"timer_delete_sync(&pm_data->dev_ack_timer)", 1)
    data = replace(data, b'#include "plat_pm.h"\n',
                   b'#include "plat_pm.h"\nvoid bfg_timer_expire(struct timer_list *t);\n', 1)
    pm.write_bytes(data)

    board = TARGET / "platform/board/board.c"
    data = board.read_bytes()
    # Keep explicit diagnostic transfer modes selected before platform init.
    # Normal modes 0/1 retain Huawei's CCI-dependent default selection.
    data = replace(data, b'    if (g_pcie_memcopy_type == -1) {',
                   b'#ifdef CONFIG_LYA_HI1103_DIAGNOSTIC\n'
                   b'    if (g_pcie_memcopy_type == 2 || g_pcie_memcopy_type == 3) {\n'
                   b'        ps_print_info("keep requested PCIe diagnostic copy mode %d\\n", g_pcie_memcopy_type);\n'
                   b'        return;\n'
                   b'    }\n'
                   b'#endif\n'
                   b'    if (g_pcie_memcopy_type == -1) {', 1)
    data = replace(data, b"    clk = devm_clk_get(dev, clk_name);\n    if (clk == NULL) {",
                   b"    clk = devm_clk_get(dev, clk_name);\n    if (IS_ERR_OR_NULL(clk)) {", 1)
    # The common clock's global state does not indicate whether this driver
    # owns a reference. Serialize our own acquisition and release instead.
    marker = b"int32_t enable_board_pmu_clk32k(void)\n{\n#ifdef _PRE_CONFIG_USE_DTS"
    data = replace(data, marker,
                   b"#ifdef _PRE_CONFIG_USE_DTS\n#include <linux/mutex.h>\n"
                   b"static DEFINE_MUTEX(lya_clk32k_lock);\n"
                   b"static bool lya_clk32k_owned;\n#endif\n" + marker, 1)
    old = b"""        if (!__clk_is_enabled(clk)) {
            ret = clk_prepare_enable(clk);
            if (unlikely(ret < 0)) {
                ps_print_err("enable 32K clk failed!!!\\n");
                chr_exception_report(CHR_PLATFORM_EXCEPTION_EVENTID, CHR_SYSTEM_PLAT, CHR_LAYER_DRV,
                    CHR_PLT_DRV_EVENT_CLK, CHR_PLAT_DRV_ERROR_32K_CLK_EN);
                return BOARD_FAIL;
            }
        }
"""
    new = b"""        mutex_lock(&lya_clk32k_lock);
        if (!lya_clk32k_owned) {
            ret = clk_prepare_enable(clk);
            if (unlikely(ret < 0)) {
                mutex_unlock(&lya_clk32k_lock);
                ps_print_err("enable 32K clk failed!!!\\n");
                chr_exception_report(CHR_PLATFORM_EXCEPTION_EVENTID, CHR_SYSTEM_PLAT, CHR_LAYER_DRV,
                    CHR_PLT_DRV_EVENT_CLK, CHR_PLAT_DRV_ERROR_32K_CLK_EN);
                return BOARD_FAIL;
            }
            lya_clk32k_owned = true;
        }
        mutex_unlock(&lya_clk32k_lock);
"""
    data = replace(data, old, new, 1)
    data = replace(data, b"        if (__clk_is_enabled(clk)) {\n            clk_disable_unprepare(clk);\n        }",
                   b"        mutex_lock(&lya_clk32k_lock);\n        if (lya_clk32k_owned) {\n"
                   b"            clk_disable_unprepare(clk);\n            lya_clk32k_owned = false;\n"
                   b"        }\n        mutex_unlock(&lya_clk32k_lock);", 1)
    data = replace(data, b'#include "board.h"\n',
                   b'#include "board.h"\nint32_t find_device_board_version(void);\n', 1)
    data = replace(data, b"STATIC int32_t hi110x_board_remove(struct platform_device *pdev)",
                   b"STATIC void hi110x_board_remove(struct platform_device *pdev)", 1)
    start = data.index(b"STATIC void hi110x_board_remove(")
    end = data.index(b"\n}", start)
    section = replace(data[start:end], b"    return BOARD_SUCC;", b"", 1)
    data = data[:start] + section + data[end:]
    board.write_bytes(data)

    # Abort the entire HI1103 power sequence when the reference clock cannot
    # be enabled; propagate that failure to each board and factory-test caller.
    header = TARGET / "platform/board/board_hi1103.h"
    data = header.read_bytes()
    data = replace(data, b"void hi1103_chip_power_on(void);",
                   b"int32_t hi1103_chip_power_on(void);", 1)
    header.write_bytes(data)
    for name in ("board_hi1103.c", "board_hi1103_kunpeng.c"):
        source = TARGET / "platform/board" / name
        data = source.read_bytes()
        data = replace(data, b"void hi1103_chip_power_on(void)\n{",
                       b"int32_t hi1103_chip_power_on(void)\n{", 1)
        data = replace(data, b'        ps_print_err("hi1103 enable 32k clk fail.\\n");\n    }',
                       b'        ps_print_err("hi1103 enable 32k clk fail.\\n");\n'
                       b'        return BOARD_FAIL;\n    }', 1)
        data = replace(data, b"    hi110x_post_to_power_on();\n}\n\nvoid hi1103_chip_power_off",
                       b"    hi110x_post_to_power_on();\n    return BOARD_SUCC;\n}\n\nvoid hi1103_chip_power_off", 1)
        data = replace(data, b"            hi1103_chip_power_on();",
                       b"            if (hi1103_chip_power_on() != BOARD_SUCC)\n                return BOARD_FAIL;", 2)
        data = replace(data, b"        hi1103_chip_power_on();",
                       b"        if (hi1103_chip_power_on() != BOARD_SUCC)\n            return BOARD_FAIL;", 1)
        data = replace(data, b"    hi1103_chip_power_on();",
                       b"    if (hi1103_chip_power_on() != BOARD_SUCC)\n        return BOARD_FAIL;", 1)
        for action in (b"HCC_BUS_POWER_UP", b"HCC_BUS_POWER_DOWN"):
            old = b"    ret = hcc_bus_power_action(hcc_get_current_110x_bus(), " + action + b");"
            new = (b"    /* With no bus, power_ctrl_register already ran the GPIO callback. */\n"
                   b"    if (!hcc_get_current_110x_bus())\n        return ret;\n" + old)
            data = replace(data, old, new, 1)
        source.write_bytes(data)
    wal = TARGET / "wifi/wal/wal_linux_atcmdsrv.c"
    data = wal.read_bytes()
    data = replace(data, b"        hi1103_chip_power_on();",
                   b"        if (hi1103_chip_power_on() != 0)\n            return -OAL_EFAIL;", 1)
    wal.write_bytes(data)

    wlan_pm = TARGET / "platform/pm/plat_pm_wlan.c"
    data = wlan_pm.read_bytes()
    data = replace(data, b"return del_timer(&pst_wlan_pm_info->st_watchdog_timer);",
                   b"return timer_delete(&pst_wlan_pm_info->st_watchdog_timer);", 1)
    data = replace(data, b"return del_timer_sync(&pst_wlan_pm_info->st_watchdog_timer);",
                   b"return timer_delete_sync(&pst_wlan_pm_info->st_watchdog_timer);", 1)
    data = replace(data, b"from_timer(pm_data, t, st_watchdog_timer)",
                   b"timer_container_of(pm_data, t, st_watchdog_timer)", 1)
    wlan_pm.write_bytes(data)

    net = TARGET / "platform/inc/oal/linux/arch/oal_net.h"
    data = net.read_bytes()
    data = replace(data, b"    const uint32_t ul_protocol_addr_len = 6;\n", b"", 1)
    data = replace(data, b"    const uint32_t ul_net_device_mac_addr_len = 6;\n", b"", 1)
    data = replace(data, b"    memcpy_s(pst_dev->dev_addr, ul_net_device_mac_addr_len, pst_mac->sa_data, ul_protocol_addr_len);",
                   b"    eth_hw_addr_set(pst_dev, pst_mac->sa_data);", 1)
    data = replace(data, b" netif_rx_ni(pst_netbuf)", b" netif_rx(pst_netbuf)", 4)
    data = replace(data, b"    netif_napi_add(dev, napi, poll, weight);",
                   b"    netif_napi_add_weight(dev, napi, poll, weight);", 1)
    data = replace(data, b"    return cpu_clock(UINT_MAX);",
                   b"    return ktime_get_ns();", 1)
    data = replace(data, b"    cfg.cb_mutex = NULL;\n", b"", 1)
    net.write_bytes(data)

    pci_header = TARGET / "platform/inc/oal/pcie_host.h"
    data = pci_header.read_bytes()
    data = replace(data, b"PCI_DMA_TODEVICE", b"DMA_TO_DEVICE", 1)
    data = replace(data, b"PCI_DMA_FROMDEVICE", b"DMA_FROM_DEVICE", 1)
    pci_header.write_bytes(data)

    pci_source = TARGET / "platform/oal/pcie/pcie_linux.c"
    data = pci_source.read_bytes()
    data = replace(data, b'    pci_print_log(PCI_LOG_INFO, "g_pcie_aspm_enable:%d", g_pcie_aspm_enable);',
                   b'    kirin_pcie_diag_root_bar_bypass(pst_pci_lres->pst_pcie_dev);\n'
                   b'    kirin_pcie_diag_snapshot(pst_pci_lres->pst_pcie_dev, "initialized");\n'
                   b'    if (pst_pci_lres->pst_pci_res && pst_pci_lres->pst_pci_res->pst_pci_ctrl_base) {\n'
                   b'        void *ctrl = pst_pci_lres->pst_pci_res->pst_pci_ctrl_base;\n'
                   b'        pci_print_log(PCI_LOG_INFO, "lya ep baseline lp=%08x status0=%08x cfg=%08x status2=%08x fifo=%08x",\n'
                   b'                      oal_readl(ctrl + PCIE_LOW_POWER_CFG_OFF), oal_readl(ctrl + PCIE_PCIE_STATUS0),\n'
                   b'                      oal_readl(ctrl + PCIE_CFG_OFF), oal_readl(ctrl + PCIE_STATUS2_OFF),\n'
                   b'                      oal_readl(ctrl + PCIE_MSG_FIFO_STATUS));\n'
                   b'    }\n'
                   b'    pci_print_log(PCI_LOG_INFO, "g_pcie_aspm_enable:%d", g_pcie_aspm_enable);', 1)
    start = b"OAL_STATIC void oal_pcie_init_dma_attr(oal_pci_dev_stru *pst_pci_dev)\n{"
    after = b"\n}\n\n/*"
    pos = data.index(start)
    end = data.index(after, pos)
    replacement = (start + b"\n    /* DMA API handles coherent and non-coherent devices. */\n"
                   b"    (void)pst_pci_dev;\n"
                   b"    g_hipci_sync_flush_cache_enable = 1;\n"
                   b"    g_hipci_sync_inv_cache_enable = 1;")
    data = data[:pos] + replacement + data[end:]
    data = replace(data, b"hi_bus->msg[message].cpu_time = cpu_clock(UINT_MAX);",
                   b"hi_bus->msg[message].cpu_time = ktime_get_ns();", 1)
    data = replace(data,
                   b"    hi_wlan_power_set(1);\n    return 0;\n}\n\nint32_t wlan_first_power_off_fail_callback",
                   b"    board_host_wakeup_dev_set(0);\n    return board_power_on(WLAN_POWER);\n}\n\nint32_t wlan_first_power_off_fail_callback", 1)
    prototypes = b'''#ifdef _PRE_PLAT_FEATURE_HI110X_PCIE
int32_t oal_pcie_enumerate(int32_t rc_idx);
irqreturn_t oal_pcie_intx_ete_isr(int irq, void *dev_id);
int32_t wlan_first_power_on_callback(void *data);
int32_t wlan_first_power_off_fail_callback(void *data);
int32_t wlan_first_power_off_callback(void *data);
int32_t oal_pcie_110x_init(void);
void oal_pcie_110x_exit(void);
'''
    data = replace(data, b"#ifdef _PRE_PLAT_FEATURE_HI110X_PCIE\n\n#undef THIS_FILE_ID",
                   prototypes + b"\n#undef THIS_FILE_ID", 1)
    pci_source.write_bytes(data)

    file_header = TARGET / "platform/inc/oal/linux/arch/oal_kernel_file.h"
    data = file_header.read_bytes()
    data = replace(data, b"#define OAL_KERNEL_DS KERNEL_DS\n", b"", 1)
    start = data.index(b"typedef mm_segment_t oal_mm_segment_t;")
    end = data.index(b"OAL_STATIC OAL_INLINE int oal_kernel_file_close", start)
    data = data[:start] + data[end:]
    file_header.write_bytes(data)
    file_source = TARGET / "platform/oal/oal_kernel_file.c"
    data = file_source.read_bytes()
    data = replace(data, b"    mm_segment_t fs;\n", b"", 1)
    data = replace(data, b"    fs = get_fs();\n    set_fs(KERNEL_DS);\n", b"", 1)
    data = replace(data, b"    set_fs(fs);\n", b"", 1)
    file_source.write_bytes(data)
    # Both files already use filp_open and kernel_{read,write} on ACK; no
    # address-limit override is required or available on modern arm64.
    for filename, declarations, resets in (
        ("platform/pm/plat_firmware.c", 3, 4),
        ("platform/oal/pcie/pcie_dbg.c", 4, 7),
    ):
        path = TARGET / filename
        data = path.read_bytes()
        data = replace(data, b"    mm_segment_t fs;\n", b"", declarations)
        data = replace(data, b"    fs = get_fs();\n    set_fs(KERNEL_DS);\n", b"", declarations)
        data = replace(data, b"set_fs(fs);", b"", resets)
        path.write_bytes(data)
    for name in ("hmac_csi.c", "hmac_mgmt_bss_comm.c"):
        path = TARGET / "wifi/hmac" / name
        data = path.read_bytes()
        data = replace(data, b"    oal_mm_segment_t old_fs;\n", b"", 1)
        data = replace(data, b"    old_fs = oal_get_fs();\n", b"", 1)
        data = replace(data, b"    oal_set_fs(old_fs);\n", b"", 1)
        path.write_bytes(data)
    hw = TARGET / "platform/inc/oal/linux/arch/oal_hardware.h"
    data = hw.read_bytes()
    data = replace(data, b"#define oal_ioremap_nocache(_cookie, _size) ioremap_nocache(_cookie, _size)",
                   b"#define oal_ioremap_nocache(_cookie, _size) ioremap(_cookie, _size)", 1)
    hw.write_bytes(data)
    for path in (TARGET / "platform/oal/pcie").rglob("*"):
        if path.suffix not in {".c", ".h"} or not path.is_file():
            continue
        data = path.read_bytes()
        changed = data.replace(b"PCI_DMA_TODEVICE", b"DMA_TO_DEVICE")
        changed = changed.replace(b"PCI_DMA_FROMDEVICE", b"DMA_FROM_DEVICE")
        changed = changed.replace(b"PCI_DMA_BIDIRECTIONAL", b"DMA_BIDIRECTIONAL")
        if changed != data:
            path.write_bytes(changed)

    # arm64's legacy timeval layout remains two native longs.  Keep the
    # vendor's microsecond fields while using the kernel's explicit ABI type.
    timeval_count = timex_count = rtc_count = 0
    for path in TARGET.rglob("*"):
        if path.suffix not in {".c", ".h"} or not path.is_file():
            continue
        data = path.read_bytes()
        timeval_count += data.count(b"struct timeval")
        timex_count += data.count(b"struct timex txc;")
        rtc_count += data.count(b"rtc_time_to_tm(")
        changed = data.replace(b"struct timeval", b"struct __kernel_old_timeval")
        changed = changed.replace(b"struct timex txc;",
                                  b"struct { struct __kernel_old_timeval time; } txc;")
        changed = changed.replace(b"rtc_time_to_tm(", b"rtc_time64_to_tm(")
        if changed != data:
            path.write_bytes(changed)
    if (timeval_count, timex_count, rtc_count) != (20, 3, 6):
        raise ValueError(f"Unexpected time interface counts: {timeval_count}, {timex_count}, {rtc_count}")

    # Current kernels no longer need address-limit switching for filp_open.
    # Stop retrying after success and validate the signed seek result before
    # exposing it as the vendor API's u32 length.
    fwutil = TARGET / "platform/pm/plat_firmware_util.c"
    data = fwutil.read_bytes()
    data = replace(data, b"    mm_segment_t fs;\n    int32_t i;\n\n    fs = get_fs();\n    set_fs(KERNEL_DS);",
                   b"    loff_t length;\n    int32_t i;", 1)
    data = replace(data, b"            continue;\n        }\n    }\n\n    if (*fp == NULL)",
                   b"            continue;\n        }\n        break;\n    }\n\n    if (*fp == NULL)", 1)
    data = replace(data, b"        set_fs(fs);\n", b"", 2)
    data = replace(data, b"    *file_len = vfs_llseek(*fp, 0, SEEK_END);\n    if (*file_len <= 0) {",
                   b"    length = vfs_llseek(*fp, 0, SEEK_END);\n    if (length <= 0 || length > U32_MAX) {", 1)
    data = replace(data, b"        filp_close(*fp, NULL);\n        return -EFAIL;",
                   b"        filp_close(*fp, NULL);\n        *fp = NULL;\n        return -EFAIL;", 1)
    data = replace(data, b"    /* \xe6\x81\xa2\xe5\xa4\x8dfp->f_pos\xe5\x88\xb0\xe6\x96\x87\xe4\xbb\xb6\xe5\xbc\x80\xe5\xa4\xb4 */\n    vfs_llseek(*fp, 0, SEEK_SET);\n    set_fs(fs);",
                   b"    if (vfs_llseek(*fp, 0, SEEK_SET) < 0) {\n        filp_close(*fp, NULL);\n        *fp = NULL;\n        return -EFAIL;\n    }\n    *file_len = (uint32_t)length;", 1)
    fwutil.write_bytes(data)
    ini = TARGET / "common/customize/hisi_ini.h"
    data = ini.read_bytes()
    data = replace(data, b"((file_dentry)->d_inode->i_ctime.tv_sec)",
                   b"inode_get_ctime_sec((file_dentry)->d_inode)", 1)
    ini.write_bytes(data)
    ini_source = TARGET / "common/customize/hisi_ini.c"
    data = ini_source.read_bytes()
    for signature in (b"int32_t write_conf_to_nvram(char *name, const char *pc_arr)",
                      b"int32_t write_conf_to_nvram(char *name, char *pc_arr)"):
        data = replace(data, signature + b"\n{", signature + b";\n\n" + signature + b"\n{", 1)
    ini_source.write_bytes(data)
    trace = TARGET / "platform/frw/frw_event_main.h"
    data = trace.read_bytes()
    data = replace(data, b'#include "frw_event_sched.h"',
                   b'#include <linux/sched/clock.h>\n#include "frw_event_sched.h"', 1)
    trace.write_bytes(data)
    hcc_test = TARGET / "platform/oal/oal_hcc_test.c"
    data = hcc_test.read_bytes()
    data = replace(data, b'#include "oal_hcc_host_if.h"',
                   b'#include <linux/panic_notifier.h>\n#include "oal_hcc_host_if.h"', 1)
    hcc_test.write_bytes(data)

    # Preserve the vendor interface while replacing removed in-kernel syscall
    # and address-limit usage. The backing partition has not been identified on
    # LYA: this source remains staged and must not be enabled on that basis.
    conn_nve = TARGET / "common/customize/hisi_conn_nve.c"
    data = conn_nve.read_bytes()
    start = data.index(b"int32_t hisi_conn_nve_read(uint32_t particion_id,")
    end = data.index(b"EXPORT_SYMBOL(hisi_conn_nve_setup_done);", start)
    data = data[:start] + b'''static int32_t lya_conn_nve_io(uint32_t particion_id, size_t offset,
                               size_t len, uint8_t *buf, bool write)
{
    struct file *file;
    loff_t pos;
    ssize_t count;
    int ret;

    ret = hisi_conn_nve_check(particion_id, len);
    if (ret)
        return ret;
    if (!buf || offset > g_hisi_conn_ptable[particion_id].len ||
        len > g_hisi_conn_ptable[particion_id].len - offset ||
        g_hisi_conn_ptable[particion_id].start > CONN_NVE_SIZE ||
        offset > CONN_NVE_SIZE - g_hisi_conn_ptable[particion_id].start ||
        len > CONN_NVE_SIZE - g_hisi_conn_ptable[particion_id].start - offset)
        return -EINVAL;
    file = filp_open(CONN_NVE_DEVICE_NAME, write ? O_RDWR : O_RDONLY, 0);
    if (IS_ERR(file))
        return PTR_ERR(file);
    pos = (loff_t)g_hisi_conn_ptable[particion_id].start + offset;
    count = write ? kernel_write(file, buf, len, &pos) :
                    kernel_read(file, buf, len, &pos);
    if (count < 0)
        ret = (int)count;
    else if (count != len)
        ret = -EIO;
    else
        ret = write ? vfs_fsync(file, 0) : 0;
    filp_close(file, NULL);
    return ret;
}

int32_t hisi_conn_nve_read(uint32_t particion_id, size_t offset, size_t len, uint8_t *buf)
{
    return lya_conn_nve_io(particion_id, offset, len, buf, false);
}

int32_t hisi_conn_nve_write(uint32_t particion_id, size_t offset, size_t len, uint8_t *buf)
{
    return lya_conn_nve_io(particion_id, offset, len, buf, true);
}
''' + data[end:]
    conn_nve.write_bytes(data)

    # Optional diagnostic snapshot must be loaded before ini_cfg_init can
    # request calibration. Device-managed release also covers failed probe.
    board = TARGET / "platform/board/board.c"
    data = board.read_bytes()
    anchor = b"STATIC int32_t hi110x_board_probe(struct platform_device *pdev)\n{\n    int ret;"
    replacement = b'''#ifdef CONFIG_LYA_WIFI_SNAPSHOT_NVE
#include "lya-wifi-nve.h"
static void lya_board_nve_release(void *unused)
{
    lya_wifi_nve_release();
}
#endif

STATIC int32_t hi110x_board_probe(struct platform_device *pdev)
{
    int ret;

#ifdef CONFIG_LYA_WIFI_SNAPSHOT_NVE
    ret = lya_wifi_nve_load(&pdev->dev);
    if (ret) {
        dev_err(&pdev->dev, "HI1103 NVE snapshot unavailable: %d\\n", ret);
        goto err_init;
    }
    ret = devm_add_action_or_reset(&pdev->dev, lya_board_nve_release, NULL);
    if (ret)
        goto err_init;
#endif'''
    data = replace(data, anchor, replacement, 1)
    board.write_bytes(data)
    shutil.copyfile(ROOT / "device/huawei/lya/ack/wifi/lya-wifi-nve.h",
                    board.parent / "lya-wifi-nve.h")

    # Without CONFIG_HWCONNECTIVITY the vendor fallback returns true for every
    # chip ID. Reuse its board-based detection instead, and export the selector
    # because the Wi-Fi and platform objects are distinct modules.
    oneimage = TARGET / "common/oneimage/oneimage.c"
    data = oneimage.read_bytes()
    old = b'''#else
int is_my_chip(void)
{
    return true;
}

int is_hisi_chiptype(int32_t chip)
{
    return true;
}
#endif
#endif
#endif'''
    new = b'''#else
static bool lya_hi110x_node_enabled(void)
{
#ifdef CONFIG_OF
    struct device_node *node = of_find_compatible_node(NULL, NULL, "hisilicon,hi110x");
    bool available = node && of_device_is_available(node);

    of_node_put(node);
    return available;
#else
    return false;
#endif
}

int is_my_chip(void)
{
    return lya_hi110x_node_enabled() && board_chiptype_init() == BOARD_SUCC;
}

int is_hisi_chiptype(int32_t chip)
{
    hi110x_board_info *bd_info;

    if (!lya_hi110x_node_enabled() || board_chiptype_init() != BOARD_SUCC)
        return false;
    bd_info = get_hi110x_board_info();
    return bd_info && chip == bd_info->chip_nr;
}
EXPORT_SYMBOL(is_hisi_chiptype);
#endif
#endif
#endif'''
    data = replace(data, old, new, 1)
    oneimage.write_bytes(data)

    # The vendor code passed twice the real number of int32_t entries to its
    # calibration parser. Limit it to the actual array to avoid overwrites.
    cust1103 = TARGET / "wifi/chip/1103/hisi_customize_wifi_hi1103.c"
    data = cust1103.read_bytes()
    data = replace(data, b"sizeof(l_nv_params) / sizeof(int16_t)", b"ARRAY_SIZE(l_nv_params)", 1)
    data = replace(data, b"sizeof(l_ini_params) / sizeof(int16_t)", b"ARRAY_SIZE(l_ini_params)", 1)
    data = replace(data, b"random_ether_addr(puc_buf)", b"eth_random_addr(puc_buf)", 5)
    # A missing optional INI value is handled by the fallback above.  Do not
    # carry that lookup failure into the subsequent, independent copy result:
    # doing so incorrectly reports a memcpy failure even when the copy works.
    data = replace(data,
                   b'    l_ret += memcpy_s(pst_g_cust_nv_params->auc_5g_iq_cali_lpf_params,',
                   b'    l_ret = memcpy_s(pst_g_cust_nv_params->auc_5g_iq_cali_lpf_params,', 1)
    cust1103.write_bytes(data)

    roam = TARGET / "wifi/hmac/hmac_roam_main.c"
    data = roam.read_bytes()
    data = replace(data, b'    roam_info->uc_enable = g_wlan_cust.uc_roam_switch;',
                   b'    {\n        extern bool lya_wifi_disable_roam;\n'
                   b'        roam_info->uc_enable = READ_ONCE(lya_wifi_disable_roam) ? 0 : g_wlan_cust.uc_roam_switch;\n'
                   b'        pr_info("lya-wifi: diagnostic roaming init enabled=%u\\n", roam_info->uc_enable);\n'
                   b'    }', 1)
    roam.write_bytes(data)

    vap = TARGET / "wifi/hmac/hmac_vap.c"
    data = vap.read_bytes()
    data = replace(data, b"    ret = memcpy_s(oal_netdevice_mac_addr(net_device), WLAN_MAC_ADDR_LEN, mac_addr, WLAN_MAC_ADDR_LEN);",
                   b"    eth_hw_addr_set(net_device, (const u8 *)mac_addr);\n    ret = EOK;", 1)
    vap.write_bytes(data)
    debug = TARGET / "wifi/wal/wal_linux_ioctl_debug.c"
    data = debug.read_bytes()
    data = replace(data, b"(c_value >= 'A') || (c_value <= 'F')",
                   b"(c_value >= 'A') && (c_value <= 'F')", 1)
    debug.write_bytes(data)
    for name, old, new in (
        ("wifi/wal/wal_linux_ioctl.c", b"wal_clear_ip_filter()", b"wal_clear_ip_filter(void)"),
        ("wifi/wal/wal_linux_ioctl.c", b"wal_unregister_ip_filter()", b"wal_unregister_ip_filter(void)"),
        ("wifi/hmac/hmac_tcp_ack_buf.c", b"hmac_tcp_ack_buf_init_para()", b"hmac_tcp_ack_buf_init_para(void)"),
    ):
        path = TARGET / name
        data = replace(path.read_bytes(), old + b"\n{", new + b"\n{", 1)
        path.write_bytes(data)
    dfx = TARGET / "wifi/hmac/hmac_dfx.c"
    data = dfx.read_bytes()
    data = replace(data, b"    pus_connect_code = hmac_chr_connect_code_get_pointer();\n    return;\n}",
                   b"    if (pus_connect_code)\n        *pus_connect_code = *hmac_chr_connect_code_get_pointer();\n    return;\n}", 1)
    dfx.write_bytes(data)
    # ACK does not export kallsyms_lookup_name. The vendor callback exposes
    # arbitrary named kernel memory; explicitly reject that optional debug
    # command instead of inventing symbol addresses or exporting internals.
    wal_base = TARGET / "wifi/wal/wal_config_base.c"
    data = wal_base.read_bytes()
    start = data.index(b"int32_t wal_recv_global_var_cmd(uint8_t *puc_buf, uint16_t us_len)\n{")
    end = data.index(b"\n\nint32_t wal_recv_reg_cmd(", start)
    data = data[:start] + b'''int32_t wal_recv_global_var_cmd(uint8_t *puc_buf, uint16_t us_len)
{
    if (!puc_buf)
        return OAL_ERR_CODE_PTR_NULL;
    return OAL_ERR_CODE_CONFIG_UNSUPPORT;
}''' + data[end:]
    wal_base.write_bytes(data)
    hmac_config = TARGET / "wifi/hmac/hmac_config.c"
    data = hmac_config.read_bytes()
    data = replace(data, b"    pm_qos_remove_request(g_pst_auto_ddr_freq);\n    g_ddr_qos_req_count--;",
                   b"#ifdef CONFIG_DEVFREQ_GOV_PM_QOS\n    pm_qos_remove_request(g_pst_auto_ddr_freq);\n    g_ddr_qos_req_count--;\n#endif", 1)
    hmac_config.write_bytes(data)
    # The cast to a whole nv_dpd_stru rvalue creates a ~324 KiB stack copy
    # for every indexed LUT access. Select the member of the original object.
    dpd = TARGET / "wifi/chip/1106/hisi_conn_nve_interface.h"
    data = dpd.read_bytes()
    data = replace(data, b"(((nv_dpd_stru)(pre)->dpd_cal_data).array",
                   b"((pre)->dpd_cal_data.array", 1)
    dpd.write_bytes(data)
    for name, count in (("bfgx/bfgx_exception_rst.c", 5), ("bfgx/bfgx_platform_msg_handle.c", 2)):
        path = TARGET / name
        data = replace(path.read_bytes(), b"del_timer_sync(", b"timer_delete_sync(", count)
        if name.endswith("bfgx_platform_msg_handle.c"):
            data = replace(data, b"tty->stopped,", b"READ_ONCE(tty->flow.stopped),", 1)
        else:
            data = replace(data, b"plat_get_excp_total_cnt()\n{", b"plat_get_excp_total_cnt(void)\n{", 1)
        path.write_bytes(data)
    uart = TARGET / "platform/driver/plat_uart.c"
    data = uart.read_bytes()
    data = replace(data, b"tty->stopped,", b"READ_ONCE(tty->flow.stopped),", 1)
    for fn in ("ps_tty_receive", "ps_me_tty_receive"):
        old = f"STATIC void {fn}(struct tty_struct *tty, const uint8_t *data, char *tty_flags, int32_t count)\n{{\n    struct ps_core_s *ps_core_d = NULL;".encode()
        new = f"STATIC void {fn}(struct tty_struct *tty, const uint8_t *data, const uint8_t *tty_flags, size_t count)\n{{\n    struct ps_core_s *ps_core_d = NULL;\n    if (count > INT_MAX)\n        return;".encode()
        data = replace(data, old, new, 1)
    data = replace(data, b"tty = tty_kopen(dev_no);", b"tty = tty_kopen_exclusive(dev_no);", 1)
    data = replace(data, b"PTR_RET(tty)", b"(int)PTR_ERR_OR_ZERO(tty)", 1)
    data = replace(data, b"        tty_unlock(tty);\n        return NULL;",
                   b"        tty_unlock(tty);\n        tty_kclose(tty);\n        return NULL;", 1)
    data = replace(data, b"    .magic = TTY_LDISC_MAGIC,\n    .name = \"n_ps\",",
                   b"    .num = N_HW_BFG,\n    .name = \"n_ps\",", 1)
    data = replace(data, b"    .magic = TTY_LDISC_MAGIC,\n    .name = \"n_ps_me\",",
                   b"    .num = N_HW_GNSS,\n    .name = \"n_ps_me\",", 1)
    data = replace(data, b"tty_register_ldisc(N_HW_BFG, &g_ps_ldisc_ops)", b"tty_register_ldisc(&g_ps_ldisc_ops)", 1)
    data = replace(data, b"tty_register_ldisc(N_HW_GNSS, &g_ps_me_ldisc_ops)", b"tty_register_ldisc(&g_ps_me_ldisc_ops)", 1)
    data = replace(data, b"        return tty_unregister_ldisc(N_HW_BFG);",
                   b"        tty_unregister_ldisc(&g_ps_ldisc_ops);\n        return OAL_SUCC;", 1)
    data = replace(data, b"        return tty_unregister_ldisc(N_HW_GNSS);",
                   b"        tty_unregister_ldisc(&g_ps_me_ldisc_ops);\n        return OAL_SUCC;", 1)
    uart.write_bytes(data)
    ssi = TARGET / "platform/board/ssi_common.c"
    data = ssi.read_bytes()
    data = replace(data, b"    mm_segment_t fs;\n", b"", 1)
    data = replace(data, b"    fs = get_fs();\n    set_fs(KERNEL_DS);\n", b"", 1)
    data = replace(data, b"    set_fs(fs);\n", b"", 1)
    data = replace(data, b"    if (buf_len == 0) {", b"    if (buf_len <= 0) {", 1)
    data = replace(data, b"    seg_nums = (pst_reg_info->len - 1 / buf_len) + 1;",
                   b"    seg_nums = DIV_ROUND_UP(pst_reg_info->len, buf_len);", 1)
    ssi.write_bytes(data)
    sdio = TARGET / "platform/oal/oal_sdio_host.c"
    data = sdio.read_bytes()
    data = replace(data, b"cpu_clock(UINT_MAX)", b"ktime_get_ns()", 2)
    data = replace(data, b"oal_sdio_init_module()\n{", b"oal_sdio_init_module(void)\n{", 1)
    sdio.write_bytes(data)
    for name, function, driver in (("bfgx/bfgx_dev.c", "ps_remove", "g_ps_platform_driver"),
                                   ("bfgx/bfgx_gnss.c", "ps_me_remove", "g_ps_me_platform_driver")):
        path = TARGET / name
        data = path.read_bytes()
        anchor = f"STATIC struct platform_driver {driver} = {{".encode()
        wrapper = (f"static void {function}_ack(struct platform_device *pdev)\n"
                   f"{{\n    (void){function}(pdev);\n}}\n\n").encode()
        data = replace(data, anchor, wrapper + anchor, 1)
        data = replace(data, f".remove = {function},".encode(), f".remove = {function}_ack,".encode(), 1)
        path.write_bytes(data)

    wal = TARGET / "wifi/wal/wal_linux_cfg80211.c"
    data = wal.read_bytes()
    data = adapt_wiphy_pcie_parent(data)
    data = replace(data, b'OAL_STATIC oal_cfg80211_ops_stru g_wal_cfg80211_ops = {',
                   b'''#include "lya-wlan-wowlan.inc"

OAL_STATIC oal_cfg80211_ops_stru g_wal_cfg80211_ops = {
    .suspend = lya_cfg80211_suspend,
    .resume = lya_cfg80211_resume,''', 1)
    data = replace(data,
                   b"#if (LINUX_VERSION_CODE >= KERNEL_VERSION(4, 12, 0))\nint32_t wal_cfg80211_change_virtual_intf(",
                   b"int32_t wal_cfg80211_change_virtual_intf(oal_wiphy_stru *, oal_net_device_stru *, enum nl80211_iftype, oal_vif_params_stru *);\n#if (LINUX_VERSION_CODE >= KERNEL_VERSION(4, 12, 0))\nint32_t wal_cfg80211_change_virtual_intf(", 1)
    data = replace(data,
                   b"wal_cfg80211_set_channel_cal_bw(oal_net_device_stru *netdev)",
                   b"wal_cfg80211_set_channel_cal_bw(oal_net_device_stru *netdev, const struct cfg80211_chan_def *chandef)", 1)
    data = replace(data, b"pst_netdev->ieee80211_ptr->preset_chandef.", b"chandef->", 4)
    data = replace(data, b"netdev->ieee80211_ptr->preset_chandef.", b"chandef->", 5)
    data = replace(data,
                   b"oal_net_device_stru *pst_netdev)\n{\n    mac_cfg_channel_param_stru *pst_channel_param = NULL;",
                   b"oal_net_device_stru *pst_netdev, const struct cfg80211_chan_def *chandef)\n{\n    mac_cfg_channel_param_stru *pst_channel_param = NULL;", 1)
    data = replace(data, b"wal_cfg80211_set_channel_cal_bw(pst_netdev)",
                   b"wal_cfg80211_set_channel_cal_bw(pst_netdev, chandef)", 1)
    data = replace(data, b"wal_cfg80211_set_channel_info(pst_wiphy, pst_netdev)",
                   b"wal_cfg80211_set_channel_info(pst_wiphy, pst_netdev, &pst_ap_settings->chandef)", 1)
    data = replace(data, b"    uc_vap_id = pst_mac_vap->uc_vap_id;\n\n    /*****************************************************************************\n        1.",
                   b"    uc_vap_id = pst_mac_vap->uc_vap_id;\n    if (!pst_ap_settings->chandef.chan)\n        return -OAL_EINVAL;\n\n    /*****************************************************************************\n        1.", 1)
    data = replace(data,
                   b"    oal_set_mac_addr((uint8_t *)oal_netdevice_mac_addr(pst_net_dev), auc_primary_mac_addr);\n    pst_net_dev->dev_addr[MAC_ADDR_0] |= 0x02;\n    pst_net_dev->dev_addr[MAC_ADDR_4] ^= 0x80;",
                   b"    auc_primary_mac_addr[MAC_ADDR_0] |= 0x02;\n    auc_primary_mac_addr[MAC_ADDR_4] ^= 0x80;\n    eth_hw_addr_set(pst_net_dev, auc_primary_mac_addr);", 1)
    data = replace(data, b"oal_wireless_dev_stru *pst_roc_wireless_dev, bool *pen_need_offchan)",
                   b"oal_wireless_dev_stru **pst_roc_wireless_dev, bool *pen_need_offchan)", 1)
    data = replace(data, b"        pst_roc_wireless_dev = oal_netdevice_wdev(pst_mac_device->st_p2p_info.pst_p2p_net_device);",
                   b"        *pst_roc_wireless_dev = oal_netdevice_wdev(pst_mac_device->st_p2p_info.pst_p2p_net_device);", 1)
    data = replace(data, b"                roc_wireless_dev, &need_offchan) == -OAL_EINVAL)",
                   b"                &roc_wireless_dev, &need_offchan) == -OAL_EINVAL)", 1)
    marker = b"OAL_STATIC oal_cfg80211_ops_stru g_wal_cfg80211_ops = {"
    data = replace(data, marker, b'#include "lya-cfg80211-adapters.inc"\n\n' + marker, 1)
    for field, old, new in (
        ("add_key", "wal_cfg80211_add_key", "lya_add_key"),
        ("get_key", "wal_cfg80211_get_key", "lya_get_key"),
        ("del_key", "wal_cfg80211_remove_key", "lya_del_key"),
        ("set_default_key", "wal_cfg80211_set_default_key", "lya_default_key"),
        ("set_default_mgmt_key", "wal_cfg80211_set_default_mgmt_key", "lya_default_mgmt_key"),
        ("set_wiphy_params", "wal_cfg80211_set_wiphy_params", "lya_wiphy_params"),
        ("change_beacon", "wal_cfg80211_change_beacon", "lya_change_beacon"),
        ("stop_ap", "wal_cfg80211_stop_ap", "lya_stop_ap"),
        ("add_station", "wal_cfg80211_add_station", "lya_add_station"),
        ("del_station", "wal_cfg80211_del_station", "lya_del_station"),
        ("change_station", "wal_cfg80211_change_station", "lya_change_station"),
        ("get_station", "wal_cfg80211_get_station", "lya_get_station"),
        ("dump_station", "wal_cfg80211_dump_station", "lya_dump_station"),
        ("remain_on_channel", "wal_cfg80211_remain_on_channel", "lya_remain_on_channel"),
        ("set_bitrate_mask", "wal_cfg80211_set_bitrate_mask", "lya_set_bitrate_mask"),
    ):
        data = replace(data, f".{field} = {old},".encode(), f".{field} = {new},".encode(), 1)
    data = replace(data, b".mgmt_frame_register = wal_cfg80211_mgmt_frame_register,",
                   b".update_mgmt_frame_registrations = lya_mgmt_registrations,", 1)
    wal.write_bytes(data)
    shutil.copyfile(ROOT / "device/huawei/lya/ack/wifi/lya-cfg80211-adapters.inc",
                    wal.parent / "lya-cfg80211-adapters.inc")

    # The target has a single (non-MLO) wireless link. ACK stores roam
    # parameters in link zero and requires wireless_dev for station events.
    cfg = TARGET / "platform/oal/oal_cfg80211.c"
    data = cfg.read_bytes()
    data = replace(data, b"    info.channel = pst_channel;\n    info.bssid = puc_bssid;",
                   b"    info.links[0].channel = pst_channel;\n    info.links[0].bssid = puc_bssid;", 1)
    data = replace(data,
                   b"    oal_kobject_uevent_env_sta_join(pst_net_device, puc_mac_addr);",
                   b"    if (!pst_net_device || !pst_net_device->ieee80211_ptr)\n        return OAL_FAIL;\n    oal_kobject_uevent_env_sta_join(pst_net_device, puc_mac_addr);", 1)
    data = replace(data,
                   b"    cfg80211_new_sta(pst_net_device, puc_mac_addr, pst_station_info, en_gfp);",
                   b"    cfg80211_new_sta(pst_net_device->ieee80211_ptr, puc_mac_addr, pst_station_info, en_gfp);", 1)
    data = replace(data,
                   b"    oal_kobject_uevent_env_sta_leave(pst_net_device, puc_mac_addr);",
                   b"    if (!pst_net_device || !pst_net_device->ieee80211_ptr)\n        return OAL_FAIL;\n    oal_kobject_uevent_env_sta_leave(pst_net_device, puc_mac_addr);", 1)
    data = replace(data,
                   b"    cfg80211_del_sta(pst_net_device, puc_mac_addr, en_gfp);",
                   b"    cfg80211_del_sta(pst_net_device->ieee80211_ptr, puc_mac_addr, en_gfp);", 1)
    data = replace(data, b"    cfg80211_ch_switch_notify(pst_netdev,\n                              pst_chandef);",
                   b"    cfg80211_ch_switch_notify(pst_netdev,\n                              pst_chandef, 0);", 1)
    cfg.write_bytes(data)

    # Huawei's split one-image build leaves these global definitions without
    # declarations in their own translation units; ACK treats that as error.
    prototypes_by_file = {
        "common/chr_log/chr_devs.c": ("chr_miscdevs_init", "chr_miscdevs_exit"),
        "wifi/wal/wal_linux_cfg80211.c": (
            "wal_cfg80211_open_wmm", "wal_parse_wpa_wpa2_ie", "wal_parse_wmm_ie",
            "wal_cfg80211_del_vap", "wal_cfg80211_set_default_mgmt_key",
            "wal_cfg80211_register_netdev",
            "wal_find_oldest_cookie", "wal_check_cookie_timeout", "wal_add_cookie_to_array",
            "wal_cfg80211_mgmt_frame_register", "wal_cfg80211_set_bitrate_mask", "wal_cfg80211_dump_survey"),
        "wifi/hmac/hmac_vap.c": ("hmac_vap_init_gas", "hmac_vap_init_hid2d_seqnum",
                                  "hmac_vap_update_sta_nums_of_protection_param", "hmac_search_txbf_cap_ie_ap"),
        "wifi/hmac/hmac_dfx.c": ("oam_cfg_get_all_item", "oam_cfg_init", "hmac_chr_del_ba_info_get_pointer"),
        "wifi/hmac/hmac_tcp_ack_buf.c": ("hmac_tcp_ack_buf_free", "hmac_tx_tcp_ack_buf_send"),
        "wifi/chip/1103/wlan_chip_1103.c": ("hwifi_cfg_host_global_init_dbdc_param",),
        "common/customize/hisi_ini.c": ("get_ini_file_name_from_dts",),
        "platform/oal/oal_hcc_test.c": ("hsdio_wakelock_info_print", "conn_test_wifi_chan_loop",
                                         "hcc_test_get_case", "hcc_test_kirin_noc_handler"),
        "platform/oal/oal_cfg80211.c": ("oal_cfg80211_notify_cac_event",),
        "platform/oal/pcie/chip/hi1103/pcie_pm_hi1103.c": (
            "oal_pcie_device_auxclk_init_hi1103", "oal_pcie_device_aspm_init_hi1103",
            "oal_pcie_device_aspm_ctrl_hi1103", "oal_pcie_device_phy_config_hi1103",
            "pcie_pm_chip_init_hi1103"),
        "platform/oal/pcie/chip/hi1103/pcie_chip_hi1103.c": ("oal_pcie_chip_info_init_hi1103",),
        "platform/oal/pcie/chip/hi1103/pcie_iatu_hi1103.c": (
            "oal_pcie_get_bar_region_info_hi1103", "oal_pcie_set_outbound_membar_hi1103"),
        "platform/oal/pcie/pcie_host.c": (
            "oal_pcie_memport_copy_test", "oal_pcie_iatu_outbound_dump_by_membar",
            "oal_pcie_get_current_bus", "oal_pcie_load_rx_buf_cache", "oal_pcie_trigger_message"),
        "platform/oal/oal_schedule.c": ("oal_print_all_wakelock_info",),
        "platform/oal/pcie/edma/pcie_edma_host.c": (
            "oal_pcie_h2d_ringbuf_is_empty", "oal_pcie_rx_ringbuf_build", "oal_device2host_init_handler"),
        "platform/pm/plat_pm_wlan.c": (
            "wlan_pm_allow_sleep_callback", "wlan_pm_disallow_sleep_callback", "wlan_pm_dts_init",
            "wlan_wait_device_reg_init", "set_wlan_mem_check_mdelay", "set_bfgx_mem_check_mdelay",
            "set_wlan_mem_check_memdump", "wlan_pm_state_set"),
        "platform/pm/plat_firmware.c": (
            "send_msg", "recv_expect_result", "firmware_uart_rate_set", "print_cfg_file_cmd"),
        "platform/board/board.c": (
            "get_board_dts_prop", "get_board_dts_gpio_prop", "check_hi110x_subsystem_support",
            "check_pmu_clk_share", "board_get_power_pinctrl", "board_power_gpio_init",
            "free_board_power_gpio", "free_board_ir_gpio", "free_board_wakeup_gpio",
            "free_board_wifi_tas_gpio", "board_wakeup_gpio_init", "board_wifi_tas_gpio_init",
            "board_ir_ctrl_init"),
        "platform/pm/plat_pm.c": (
            "bfgx_uart_get_baud_rate", "host_send_disallow_msg", "set_wlan_soc_test_mdelay",
            "set_bfgx_soc_test_mdelay", "set_wlan_soc_test_mode", "set_bfgx_soc_test_mode",
            "soc_test_help", "device_soc_test", "memcheck_bfgx_init", "memcheck_bfgx_exit",
            "memcheck_bfgx_is_succ", "bfg_wake_host_isr"),
    }
    for filename, functions in prototypes_by_file.items():
        path = TARGET / filename
        data = path.read_bytes()
        for function in functions:
            pattern = (rb"(?m)^([A-Za-z_][A-Za-z_0-9 *]*\b" + function.encode() +
                       rb"\([^;{}]*?\))\s*\n\{")
            matches = list(re.finditer(pattern, data))
            if len(matches) != 1:
                raise ValueError(f"Cannot identify exactly one definition: {filename}: {function}")
            match = matches[0]
            data = data[:match.start()] + match.group(1) + b";\n\n" + data[match.start():]
        path.write_bytes(data)
    from ack_wifi_disconnect_origin import apply as apply_disconnect_origin
    apply_disconnect_origin(TARGET)
    from prepare_ack_wlan_pm_activity import adapt as adapt_wlan_pm_activity
    adapt_wlan_pm_activity(TARGET, ROOT, replace)
    print(f"Staged initial ACK adaptations in {TARGET}")


if __name__ == "__main__":
    main()
