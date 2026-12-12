#!/usr/bin/env python3
"""Compare the opt-in LYA modem control fragment with the working reference DT."""
import argparse
import hashlib
import json
from pathlib import Path
import struct

from collect_lya_usb_reference import fdt_nodes


def compatible_node(nodes, compatible):
    matches = [
        path for path, props in nodes.items()
        if compatible.encode() in props.get("compatible", b"").split(b"\0")
    ]
    if len(matches) != 1:
        raise ValueError(f"Expected one {compatible}, found {matches}")
    return matches[0]


def children(nodes, path):
    return [props for name, props in nodes.items() if name.rpartition("/")[0] == path]


def interrupt_controller(nodes, path):
    while "interrupt-parent" not in nodes[path]:
        path = path.rpartition("/")[0] or "/"
        if path == "/" and "interrupt-parent" not in nodes[path]:
            raise ValueError("Interrupt parent missing")
    handle = nodes[path]["interrupt-parent"]
    (controller,) = (
        props for props in nodes.values() if props.get("phandle") == handle
    )
    return {key: controller[key] for key in ("compatible", "reg", "#interrupt-cells")}


def channel_table(nodes, path):
    (region,) = children(nodes, path)
    (region_path,) = (name for name, props in nodes.items() if props is region)
    if region["ref"] != b"sddr\0":
        raise ValueError("Unexpected ICC region")
    records = []
    for props in children(nodes, region_path):
        if props.get("status", b"okay\0") not in (b"ok\0", b"okay\0"):
            continue
        records.append((props["ch_name"].decode().rstrip("\0"),
                        struct.unpack(">7I", props["cfg"]),
                        "unused" in props))
    return region["plus_size"], records


def fiq_layout(nodes, path):
    controller = nodes[path]
    registers = struct.unpack(">4I", controller["reg"])
    chip_type, = struct.unpack(">I", controller["chip_type"])
    columns = ("index", "fiq_enable_offset", "fiq_enable_bit", "fiq_clear_offset",
               "fiq_clear_bit", "fiq_status_offset", "fiq_status_bit")
    cores = sorted(tuple(struct.unpack(">I", props[key])[0] for key in columns)
                   for props in children(nodes, path))
    return {"register_cells": registers, "chip_type": chip_type, "cores": cores}


def modem_mailboxes(reference, staged, owner):
    controller = "/ipc@e896b000"
    if (reference[controller]["compatible"] != b"hisilicon,HiIPCV230\0" or
            reference[controller]["reg"] != struct.pack(">4I", 0, 0xe896b000, 0, 0x1000)):
        raise ValueError("Unexpected installed HiIPCV230 registers")
    if reference[controller]["capability"] != struct.pack(">I", 8):
        raise ValueError("Unexpected installed HiIPCV230 data bank size")
    props = staged[owner]
    ipc_index = props["reg-names"].rstrip(b"\0").split(b"\0").index(b"ipc")
    if props["reg"][16 * ipc_index:16 * (ipc_index + 1)] != reference[controller]["reg"]:
        raise ValueError("Modem reset must share the existing board mailbox mapping")
    routes = {}
    for index, name, destination in ((16, "lpm3", 3), (29, "hifi", 4)):
        entry = reference[f"{controller}/mailbox-{index}"]
        keys = ("index", "src_bit", "des_bit", "timeout", "used")
        route = {key: struct.unpack(">I", entry[key])[0] for key in keys}
        if tuple(route.values()) != (index, 0, destination, 300, 1) or (
            entry["func"] != struct.pack(">3I", 1, 1, 0)
        ):
            raise ValueError(f"Unexpected installed modem mailbox route for {name}")
        routes[name] = route
    return routes


def packet_engines(reference, staged, provider):
    records = {}
    for name, index, mask, extra in (
        ("ipf", 10, 1 << 7, "rst_crg"),
        ("psam", 11, 1 << 8, "idle_ctrl"),
    ):
        compatible = f"hisilicon,{name}_balong_app"
        old = compatible_node(reference, compatible)
        new = compatible_node(staged, compatible)
        for key in ("reg", "interrupts", "clock-names", extra):
            if reference[old][key] != staged[new][key]:
                raise ValueError(f"{name} property differs from reference: {key}")
        if interrupt_controller(reference, old) != interrupt_controller(staged, new):
            raise ValueError(f"{name} interrupt controller differs from reference")
        if staged[new]["clocks"] != staged[provider]["phandle"] + struct.pack(">I", index):
            raise ValueError(f"{name} clock is not the expected shared provider output")
        handle = reference[old]["clocks"]
        (leaf,) = (props for props in reference.values() if props.get("phandle") == handle)
        if leaf["hisilicon,hi3xxx-clkgate"] != struct.pack(">2I", 0, mask):
            raise ValueError(f"{name} reference clock gate changed")
        (parent,) = (
            props for props in reference.values() if props.get("phandle") == leaf["clocks"]
        )
        if parent["clock-output-names"] != b"div_sysbus_pll\0":
            raise ValueError(f"{name} reference clock parent changed")
        records[name] = {"clock_index": index, "pericrg_gate_mask": mask}
    return records


def socp_resources(reference, staged, provider):
    compatible = "hisilicon,socp_balong_app"
    old = compatible_node(reference, compatible)
    new = compatible_node(staged, compatible)
    for key in ("reg", "interrupts", "dst_chan_cfg"):
        if reference[old][key] != staged[new][key]:
            raise ValueError(f"SOCP property differs from reference: {key}")
    if interrupt_controller(reference, old) != interrupt_controller(staged, new):
        raise ValueError("SOCP interrupt controller differs from reference")
    compressor = compatible_node(reference, "hisilicon,deflate_balong_app")
    if (reference[compressor]["interrupts"] != reference[old]["interrupts"] or
            interrupt_controller(reference, compressor) != interrupt_controller(reference, old)):
        raise ValueError("Installed SOCP and compressor must share the same IRQ")
    index = 12
    if (staged[new]["clocks"] != staged[provider]["phandle"] + struct.pack(">I", index) or
            staged[new]["clock-names"] != b"socp\0"):
        raise ValueError("SOCP must use the named modem gate on the shared provider")
    (gate,) = (props for props in reference.values()
               if props.get("clock-output-names") == b"clk_socp_acpu\0")
    offset, mask = struct.unpack(">2I", gate["hisilicon,hi3xxx-clkgate"])
    (parent,) = (props for props in reference.values() if props.get("phandle") == gate["clocks"])
    if (offset, mask) != (0x10, 1 << 28) or parent["clock-output-names"] != b"div_sysbus_pll\0":
        raise ValueError("Installed SOCP AP clock gate or parent changed")
    return {
        "register_cells": struct.unpack(">4I", staged[new]["reg"]),
        "interrupt_cells": struct.unpack(">3I", staged[new]["interrupts"]),
        "dst_chan_cfg": struct.unpack(">4I", staged[new]["dst_chan_cfg"]),
        "clock_index": index,
        "pericrg_gate_offset": offset,
        "pericrg_gate_mask": mask,
    }


def timer_resources(reference, staged):
    def hardware_timers(nodes):
        root = compatible_node(nodes, "hisilicon,timer_device")
        keys = ("request_id", "reg", "interrupts", "periphid", "clock-frequency",
                "sr_flag", "wakesrc", "need_adp_connect_isr", "timer_name")
        timers = {}
        for path, props in nodes.items():
            if (path.rpartition("/")[0] != root or
                    props.get("status", b"okay\0") not in (b"ok\0", b"okay\0")):
                continue
            identifier, = struct.unpack(">I", props["request_id"])
            if identifier in timers:
                raise ValueError(f"Duplicate modem timer ID {identifier}")
            properties = {key: props[key] for key in keys}
            timers[identifier] = (properties, interrupt_controller(nodes, path))
        return timers

    timers = hardware_timers(staged)
    if set(timers) != {0, 3, 7, 8} or timers != hardware_timers(reference):
        raise ValueError("AP modem timer resources differ from the installed DT")
    bus = staged[compatible_node(staged, "hisilicon,timer_device")]
    if (bus["ranges"] or bus["#address-cells"] != struct.pack(">I", 2) or
            bus["#size-cells"] != struct.pack(">I", 2)):
        raise ValueError("AP modem timer registers must translate without an offset")

    counter_keys = ("reg", "offset", "clock-frequency", "increase_count_flag", "need_map")
    counters = {}
    for name, keys in (
        ("timer_stamp", counter_keys),
        ("timer_slice", counter_keys),
        ("hrttimer_slice", (*counter_keys, "sr_flag")),
        ("softtimer_support_type", ("support_wake", "support_unwake",
                                   "wake-frequency", "unwake-frequency")),
    ):
        compatible = f"hisilicon,{name}"
        old = reference[compatible_node(reference, compatible)]
        new = staged[compatible_node(staged, compatible)]
        if (new.get("status", b"okay\0") not in (b"ok\0", b"okay\0") or
                any(old[key] != new[key] for key in keys)):
            raise ValueError(f"Modem {name} differs from the installed DT")
        counters[name] = {key: list(struct.unpack(f">{len(new[key]) // 4}I", new[key]))
                          for key in keys}
    hardware = {}
    for identifier, (props, _) in sorted(timers.items()):
        hardware[identifier] = {
            key: list(struct.unpack(f">{len(value) // 4}I", value))
            for key, value in props.items() if key != "timer_name"
        }
        hardware[identifier]["timer_name"] = props["timer_name"].rstrip(b"\0").decode()
    return {"hardware": hardware, "counters_and_capabilities": counters}


def hwadp_resources(reference, staged):
    def collect(tree):
        root = compatible_node(tree, "hisilicon,hardware_adapt")
        bus = tree[root]
        if (bus["ranges"] or bus["#address-cells"] != struct.pack(">I", 2) or
                bus["#size-cells"] != struct.pack(">I", 2)):
            raise ValueError("Hardware adapter registers must translate without an offset")
        records = {}
        for path, props in tree.items():
            parent, _, unit = path.rpartition("/")
            if parent != root:
                continue
            name = unit.split("@", 1)[0]
            if name in records:
                raise ValueError(f"Duplicate hardware adapter name: {name}")
            keys = ("reg", "ip_type") if "reg" in props else ("interrupts", "int_type")
            cells = {key: struct.unpack(f">{len(props[key]) // 4}I", props[key]) for key in keys}
            available = props.get("status", b"okay\0") in (b"ok\0", b"okay\0")
            controller = (interrupt_controller(tree, path)
                          if available and "interrupts" in cells else None)
            records[name] = (props["compatible"], available, cells, controller)
        return records

    actual = collect(staged)
    if actual != collect(reference):
        raise ValueError("Modem hardware adapter resources differ from the installed DT")
    return {
        "register_entries": sum(available and "reg" in cells for _, available, cells, _ in actual.values()),
        "irq_entries": sum(available and "interrupts" in cells for _, available, cells, _ in actual.values()),
        "disabled_entries": sum(not available for _, available, _, _ in actual.values()),
    }


def sim_resources(reference, staged, slot):
    compatible = f"hisilicon-sim-hotplug{slot}"
    old, new = (tree[compatible_node(tree, compatible)] for tree in (reference, staged))
    keys = ("sim_id", "func_sel_state", "send_msg_to_cp", "hpd_interrupt_to_close_ldo",
            "hpd_debounce_wait_time", "send_card_out_msg_when_init", "det_normal_direction",
            "allocate_gpio", "shared_det_irq", "card_tray_style", "det_high_debounce_wait_time",
            "det_low_debounce_wait_time", "factory_send_msg_to_cp")
    for key in keys:
        if old[key] != new[key]:
            raise ValueError(f"Slot {slot + 1} property differs from the installed LYA DT: {key}")
    old_gpio, line, flags = struct.unpack(">3I", old["gpios"])
    (old_controller,) = (props for props in reference.values()
                        if props.get("phandle") == struct.pack(">I", old_gpio))
    gpio = staged["/gpio@fff0b000"]
    if (old_controller["reg"] != gpio["reg"] or (line, flags) != (7, 0) or
            new["gpios"] != gpio["phandle"] + struct.pack(">2I", line, flags)):
        raise ValueError(f"Slot {slot + 1} must use the stock GPIO22 tray detector")
    pmic = staged["/spmi/pmic@9"]
    irq_provider = staged[compatible_node(staged, "huawei,lya-pmic-powerkey")]
    irq = (11, 13)[slot]
    if (new["hisilicon,pmic"] != pmic["phandle"] or
            irq_provider["hisilicon,pmic"] != pmic["phandle"] or
            new["hisilicon,pmic-irqs"] != irq_provider["phandle"] or
            "interrupts" in new or old["interrupts"] != struct.pack(">2I", irq, 0) or
            new["sim_id"] != struct.pack(">I", slot)):
        raise ValueError(f"Slot {slot + 1} must use HPD index {irq} through the shared SID 9 PMIC owner")
    if (old["mux_sdsim"] != struct.pack(">I", slot) or new["mux_sdsim"] != bytes(4) or
            "hisilicon,slot2-disabled" in new or
            ("hisilicon,sim-only" in new) != (slot == 1)):
        raise ValueError(f"Unexpected Slot {slot + 1} mux configuration")
    if slot == 1:
        mux = staged["/pinctrl@ff37e000/sim2-pins"]
        pads = staged["/pinctrl@ff37e800/sim2-pads"]
        if (new["pinctrl-0"] != mux["phandle"] + pads["phandle"] or
                mux["pinctrl-single,pins"] != struct.pack(">12I", 0, 4, 4, 0, 8, 4, 12, 4, 16, 0, 20, 0)):
            raise ValueError("Slot 2 must select the stock SIM function on GPIO160, 162 and 163")
    return {"balong_slot": slot, "gpio": [22, line, flags], "spmi_sid": 9, "hpd_index": irq}


def ocp_resources(reference, staged):
    pmic_path = compatible_node(reference, "hisilicon-hisi-pmic-spmi")
    pmic = reference[pmic_path]
    maintenance_path = compatible_node(reference, "hisilicon-hisi-pmic-mntn-spmi")
    maintenance = reference[maintenance_path]
    registers = struct.unpack(">8I", maintenance["hisilicon,ocp-regs"])
    if (pmic["slave_id"] != struct.pack(">I", 9) or
            maintenance["interrupt-parent"] != pmic["phandle"] or
            maintenance["interrupts"] != struct.pack(">4I", 0, 0, 8, 0) or
            maintenance["interrupt-names"] != b"otmp\0ocp\0" or
            registers != tuple(range(0x2b5, 0x2bd))):
        raise ValueError("Installed HI6421v700 OCP interrupt or status banks differ")
    rails_path = compatible_node(reference, "hisilicon,pmic_ocp_modem")
    routes = []
    for rail, reg, bit, rail_id in (("ldo1", 0x2b6, 2, 1), ("ldo3", 0x2b6, 0, 2),
                                   ("ldo14", 0x2b8, 7, 5), ("ldo22", 0x2b8, 1, 6),
                                   ("ldo28", 0x2b9, 3, 7)):
        bank = reference[f"{maintenance_path}/OCP@{reg:X}"]
        names = bank["hisilicon,event-bit-name"].rstrip(b"\0").split(b"\0")
        if (names[bit] != rail.encode() or
                reference[f"{rails_path}/{rail}@{rail}"]["id"] != struct.pack(">I", rail_id)):
            raise ValueError(f"Installed modem OCP mapping differs for {rail}")
        routes.append({"rail": rail, "id": rail_id, "register": reg, "bit": bit})

    new = staged[compatible_node(staged, "huawei,lya-modem-ocp")]
    irq_provider = staged[compatible_node(staged, "huawei,lya-pmic-powerkey")]
    target = staged["/spmi/pmic@9"]
    if (target["reg"] != struct.pack(">2I", 9, 0) or
            new["hisilicon,pmic-irqs"] != irq_provider["phandle"] or
            irq_provider["hisilicon,pmic"] != target["phandle"] or "interrupts" in new):
        raise ValueError("Modem OCP must use the shared SID 9 IRQ owner")
    return {"spmi_sid": 9, "irq_index": 8, "rail_routes": routes}


def verify(reference, baseline, staged, packet=False, socp=False, timers=False, hwadp=False,
           sim=False, ocp=False, cfc=False):
    sysctrl = "hisilicon,sysctrl_app"
    ipc = "hisilicon,ipc_balong_app"
    icc = "hisilicon,icc_balong_app"
    ref_nodes = [compatible_node(reference, name) for name in (sysctrl, ipc, icc)]
    test_nodes = [compatible_node(staged, name) for name in (sysctrl, ipc, icc)]
    for i, keys in enumerate((("reg", "reg_sum"), ("reg", "interrupts"))):
        for key in keys:
            if reference[ref_nodes[i]][key] != staged[test_nodes[i]][key]:
                raise ValueError(f"Modem property differs from the reference: {key}")

    bridge = staged[test_nodes[0].rpartition("/")[0]]
    if bridge["ranges"] or (bridge["#address-cells"], bridge["#size-cells"]) != (
        staged["/"]["#address-cells"], staged["/"]["#size-cells"]
    ):
        raise ValueError("Modem controller MMIO must translate without an offset")
    fiq = "hisilicon,fiq"
    ref_fiq, test_fiq = (compatible_node(tree, fiq) for tree in (reference, staged))
    layout = fiq_layout(staged, test_fiq)
    if (test_fiq.rpartition("/")[0] != test_nodes[0].rpartition("/")[0] or
            layout != fiq_layout(reference, ref_fiq)):
        raise ValueError("Modem FIQ routing differs from the installed LYA DT")
    if interrupt_controller(reference, ref_nodes[1]) != interrupt_controller(staged, test_nodes[1]):
        raise ValueError("Modem IPC has a different interrupt controller")
    ipc_msg = "hisilicon,ipc_v230_app"
    msg_reference = reference[compatible_node(reference, ipc_msg)]
    msg_path = compatible_node(staged, ipc_msg)
    msg = staged[msg_path]
    if (msg_path.rpartition("/")[0] != test_nodes[1].rpartition("/")[0] or
            msg.get("status", b"okay\0") not in (b"ok\0", b"okay\0") or
            any(msg[key] != msg_reference[key] for key in ("reg", "src_id", "recv_mbx_id"))):
        raise ValueError("Modem IPC v230 mailbox differs from the installed LYA DT")
    reset = "hisilicon,cp_reset_app"
    ref_reset = compatible_node(reference, reset)
    test_reset = compatible_node(staged, reset)
    reset_word, = struct.unpack(">I", staged[test_reset]["scbakdata13"])
    if (reset_word != 0x440 or
            staged[test_reset]["scbakdata13"] != reference[ref_reset]["scbakdata13"]):
        raise ValueError("Modem reset backup register differs from the installed LYA DT")
    ref_trusted = compatible_node(reference, "trusted_core")
    test_trusted = compatible_node(staged, "trusted_core")
    irq = struct.unpack(">3I", staged[test_trusted]["interrupts"])
    if (irq != (0, 344, 4) or
            staged[test_trusted]["interrupts"] != reference[ref_trusted]["interrupts"] or
            interrupt_controller(reference, ref_trusted) != interrupt_controller(staged, test_trusted)):
        raise ValueError("TrustedCore notification must use the installed level-high GIC SPI")
    provider = (compatible_node(baseline, "hisilicon,kirin980-usb-ufs-clocks")
                if packet or socp or cfc else None)
    owner = compatible_node(baseline, "hisilicon,kirin980-usb-voltage")
    for path, props in baseline.items():
        expected = dict(props)
        if path == provider and (packet or socp):
            expected["hisilicon,enable-modem-clocks"] = b""
        if path == provider and cfc:
            expected["hisilicon,enable-cfc-clock"] = b""
        if path == owner:
            expected["huawei,enable-modem-reset-mailboxes"] = b""
        if expected != staged.get(path):
            raise ValueError(f"Baseline DT node changed: {path}")

    table = channel_table(reference, ref_nodes[2])
    if table != channel_table(staged, test_nodes[2]):
        raise ValueError("ICC channel content or order differs from the reference")
    report = {
        "sysctrl_register_cells": struct.unpack(">12I", staged[test_nodes[0]]["reg"]),
        "ipc_interrupt_cells": struct.unpack(">6I", staged[test_nodes[1]]["interrupts"]),
        "ipc_v230": {
            "register_cells": struct.unpack(">4I", msg["reg"]),
            "source_id": struct.unpack(">I", msg["src_id"])[0],
            "receive_mailbox": struct.unpack(">I", msg["recv_mbx_id"])[0],
        },
        "reset_scbakdata13_offset": reset_word,
        "fiq": layout,
        "modem_reset_mailboxes": modem_mailboxes(reference, staged, owner),
        "trustedcore_interrupt_cells": irq,
        "icc_channel_names_in_fifo_order": [name for name, _, _ in table[1]],
        "baseline_nodes_preserved": len(baseline),
    }
    if packet:
        report["packet_engines"] = packet_engines(reference, staged, provider)
    if socp:
        report["socp"] = socp_resources(reference, staged, provider)
    if timers:
        report["modem_timers"] = timer_resources(reference, staged)
    if hwadp:
        report["modem_hwadp"] = hwadp_resources(reference, staged)
    if sim:
        report["sim_slot1"] = sim_resources(reference, staged, 0)
        report["sim_slot2"] = sim_resources(reference, staged, 1)
    if ocp:
        report["modem_ocp"] = ocp_resources(reference, staged)
    if cfc:
        path = compatible_node(staged, "huawei,lya-trustedcore-cfc-cpu0")
        props = staged[path]
        registers = (0, 0xed840000, 0, 0x1000, 0, 0xed001000, 0, 0x1000,
                     0, 0xed002000, 0, 0x1000, 0, 0xec031000, 0, 0x1000)
        clock = staged[provider]["phandle"]
        if (props["reg"] != struct.pack(">16I", *registers) or
                props["reg-names"] != b"cpu0-etm\0cluster-funnel\0cluster-etf\0top-funnel\0" or
                props["clocks"] != clock + struct.pack(">I", 6) + clock + struct.pack(">I", 8) or
                props["clock-names"] != b"apb\0at\0" or
                props["hisilicon,tee-terminal-tmc"] != struct.pack(">I", 0xec036000) or
                props["status"] != b"okay\0"):
            raise ValueError("TrustedCore CFC differs from the standalone LYA board resources")
        report["trustedcore_cfc"] = {"register_cells": registers, "clock_indices": [6, 8]}
    if cfc:
        report["existing_node_delta"] = "Enable modem mailbox routes and optional modem and CFC clock outputs."
    elif packet or socp:
        report["existing_node_delta"] = "Enable modem mailbox routes and optional modem clock outputs."
    else:
        report["existing_node_delta"] = "Enable modem mailbox routes on the shared IPC owner."
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("reference", "baseline", "staged"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--packet", action="store_true", help="also verify IPF and PSAM")
    parser.add_argument("--socp", action="store_true", help="also verify SOCP resources")
    parser.add_argument("--timers", action="store_true", help="also verify modem timers and counters")
    parser.add_argument("--hwadp", action="store_true", help="also verify the hardware adapter table")
    parser.add_argument("--sim", action="store_true", help="also verify the Slot 1 tray and PMIC routing")
    parser.add_argument("--ocp", action="store_true", help="also verify the modem overcurrent routing")
    parser.add_argument("--cfc", action="store_true", help="also verify TrustedCore CFC resources")
    args = parser.parse_args()
    blobs = [path.read_bytes() for path in (args.reference, args.baseline, args.staged)]
    report = verify(*(fdt_nodes(blob) for blob in blobs), packet=args.packet, socp=args.socp,
                    timers=args.timers, hwadp=args.hwadp, sim=args.sim, ocp=args.ocp, cfc=args.cfc)
    report["dtb_sha256"] = {
        name: hashlib.sha256(blob).hexdigest()
        for name, blob in zip(("reference", "baseline", "staged"), blobs)
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
