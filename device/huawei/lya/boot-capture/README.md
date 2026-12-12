# Early boot capture components

These diagnostic components capture the same register layout in the working
Huawei 4.9 kernel and in ACK. They do not enable the MMU, change control
registers, call functions, access the stack, or touch peripheral registers.

## Assembly integration

Include `lya-boot-capture-asm.h` from `head.S`. Every hook must have dead
`x9`–`x11`; the macros preserve `x0`–`x8`, `x12`–`x30`, `SP`, and `NZCV`.
Arguments are assembler constants or labels:

```asm
lya_bc_snapshot LYA_BC_ENTRY, LYA_BC_ENTRY, mmu_enable_msr, lya_capture_entry
lya_bc_snapshot LYA_BC_POST_EL, LYA_BC_POST_EL, mmu_enable_msr, lya_capture_post_el
lya_bc_snapshot LYA_BC_PRE_ENABLE, LYA_BC_PRE_ENABLE, mmu_enable_msr, lya_capture_pre_enable
mmu_enable_msr:
    msr sctlr_el1, x0

/* At the first instruction of the virtual __primary_switched entry: */
lya_bc_virtual mmu_enable_msr, lya_capture_virtual

/* If KASLR disables and reenables translation: */
lya_bc_snapshot LYA_BC_PRE_KASLR, LYA_BC_PRE_KASLR, kaslr_enable_msr, lya_capture_pre_kaslr
kaslr_enable_msr:
    msr sctlr_el1, x19

/* Emit once, outside executable code: */
lya_bc_storage .mmuoff.data.write
```

For the planned shared `__enable_mmu` hook in ACK, use permanent `.data`
for storage and permanent text for any out-of-line helper. Init-only storage
must not be used for a shared resume hook.
Confirm in the linked image that the complete 14 KiB storage is initialized
`PROGBITS`, loaded by the image, and outside both BSS and freed init ranges. The storage is aligned to 2 KiB; each
slot owns a complete 2 KiB cache writeback granule.

The entry hook goes before boot argument preservation. The post-EL hook goes
immediately after `el2_setup` or `init_kernel_el`. Pre-enable hooks go immediately
before the actual `MSR SCTLR_EL1` instruction, after TTBR and TCR preparation.
The `target` argument labels that actual instruction, not a constant pool or
an expected encoding. Five loaded words at offsets −8, −4, 0, +4, +8 are recorded.
Every call emits global `<site>_begin` and `<site>_end` labels for emulator tests.

After enabling translation, do not access the records through a physical
identity-map address. Huawei 4.9 does not map this storage in its minimal idmap.
Capture only after branching to the virtual kernel entry. PC-relative references
then resolve through the virtual mapping and retain the kernel's KASLR offset.

## Storage and preservation

Slots 0–6 are entry, post-EL setup, pre-enable, first virtual entry, pre-KASLR
enable, final virtual entry, and ACK rejected-enable respectively. The explicit
snapshot macro accepts `slot, stage, target, site, mmuoff=1`; the stage must equal
the slot number. The virtual macro chooses slot 3 and then slot 5 without
changing flags. Already committed slots are not overwritten.

Each slot contains a leading guard, 50 little-endian 64-bit values starting at
byte 8, optional descriptor chains starting at byte 408, and a trailing guard at
byte 2040. `lya-boot-capture-layout.h` is the authoritative index definition.
MMFR2 and MMFR3 fields are reserved zeros: version 1 does not read these optional
registers. The 32-bit instruction words are zero-extended into 64-bit fields.
The captured `SP` and register values are observations and are never dereferenced.

Magic is committed last, after a `DMB SY`. For MMU-off writes with `SCTLR.C=0`,
the macro follows the kernel boot-argument write/barrier/invalidate convention
and invalidates only its private slot, followed by `DSB SY`. It skips that
invalidation when `SCTLR.C=1` to avoid discarding cached writes. These macros
assume the primary-CPU boot path; they are not concurrent tracing primitives.

Each virtual capture with `SCTLR.C=1` cleans its entire private slot to the point
of coherency with `DC CVAC`, followed by `DSB SY`, while the high virtual mapping
is valid. This preserves the first virtual snapshot when the KASLR path later
disables translation and caching without cleaning this additional storage.

An optional `LYA_BC_HAVE_EXTRA_CAPTURE` integration can define
`lya_bc_extra_capture slot, stage`. That helper runs before magic is committed,
must retain `x9` as the slot base, and has the same scratch/flag restrictions.
It may only write the bounded extension area. The reference integration enables
`lya-boot-capture-tables.h` before the assembly header. This reads at most four
descriptors per target for the SCTLR instruction, high virtual entry, and VBAR.
Every table page must lie inside runtime `_text.._end`; unsupported geometry,
invalid descriptors, and out-of-span pointers produce explicit status values.
No leaf backing memory is dereferenced. The saved extension ends at byte 735.
The C logger emits all extension words for the two pre-enable stages.

## C logging and validation

Include `lya-boot-capture-dump.h` in the setup translation unit and call
`lya_boot_capture_dump()` after `lya_early_console_init()`, once the ordinary C
stack and virtual mappings exist. The logger validates guards and the record
header and emits `LYA_BC` lines with every captured value. Unvisited stages are
explicitly identified; reserved fields are named as reserved.

Before a hardware run, test the actual linked image's capture sites, both
virtual passes, and the committed-record skip paths. Compare preserved GPRs,
SP, NZCV, recorded system registers, and loaded instruction words against the
emulator. Verify the guards and untouched extension space. Check the final
kernel configuration, release, signing material, module CRCs and module bytes
against the known-good reference when retaining the existing ramdisk/modules.

## Huawei 4.9 integration and reproduction

`reference-integration.patch` applies to the pinned working source, copied into
`work/kernel-reference-capture/kernel/source`. Copy the four shared headers to
`arch/arm64/kernel/` there. The separate source/output preserves the working
kernel's compiler plugins, RANDSTRUCT seed/options, module ABI and config.
`reports/kernel-reference-capture-build.json` records the build command.

The pre-enable hooks use direct `B` detours into permanent `.text` while translation
is off, then return directly to the original SCTLR writes. This retains the
old linker's 4-KiB maximum for `.idmap.text`. Permanent placement is required
because `__enable_mmu` also serves CPU resume/hotplug after `free_initmem()`; no post-enable execution depends
on the detour being identity-mapped. ELF checks verify both branch targets.

Run `python3 scripts/verify_reference_boot_capture.py --tables`, then
`python3 scripts/prepare_reference_boot_capture.py --package`. The packer
requires a matching successful emulation report and creates an immutable
artifact. It performs no flash or reboot. Decode a complete saved log using
`python3 scripts/decode_reference_boot_capture.py --dmesg LOG --output JSON`.

The tested entry contract is MMU/cache-off EL1. These checks do not establish
cached EL2-entry support or Huawei firmware/cache-coherency behavior. Capture
normal Android dmesg promptly: the 4084-byte persistent early console is too
small to retain this entire dump after a later failed boot and rollback.
