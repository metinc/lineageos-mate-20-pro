# Kernel-4.9 port: evidence and outstanding work

Status: 2026-11-07. This is an implementation map, not a claim that Android 17
boots on this Huawei kernel. No phone writes or kernel builds were performed
for this investigation. The existing working EMUI 9 kernel remains the baseline.

## Huawei baseline and reproducibility

The handoff and current ADB inspection agree on LYA-L29, EMUI 9.1.0.358,
Linux 4.9.148, VNDK 28 and vendor SELinux policy 28.0. The previously captured
runtime config is at the read-only evidence root:

`Mate20Pro-Diagnose-2026-11-06/LoaderLab/artifacts/android-usb-runtime-20261106-161210844/kernel-config.txt`

Its compressed original is `kernel-config.gz` in the same directory, with
recorded SHA256 `9c315e9752ed7452a03ba1ec2cff6007b8b5962126e03e0d981cc9d70ab07fba`.
The config enables BPF, BPF_SYSCALL, CGROUP_BPF, ION_HISI, ext4/F2FS encryption,
and the binder/hwbinder/vndbinder devices. BPF_JIT and CGROUP_PIDS are disabled.
These flags do not prove the newer BPF helper/verifier ABI exists.

The same config **enables EROFS**, including Huawei's old extensions. The Pixel
port's statement that its 4.9 kernel cannot mount EROFS must not be generalized
to this phone. Modern compressed EROFS/APEX compatibility is still unverified.
Use EXT4 for the initial system image as planned.

[Coconutat/android_kernel_huawei_kirin980](https://github.com/Coconutat/android_kernel_huawei_kirin980/tree/e8787d9a77f81aa0a4a65e7b6ff18b12322b553d)
at `e8787d9a77f81aa0a4a65e7b6ff18b12322b553d` is a useful source reference.
Its README identifies Huawei P30 EMUI 9.1 sources and kernel 4.9.148, and
contains `Mate20_kirin980_defconfig` and `Mate20_kirin980_mod_defconfig`.
It is already modified: the README lists changes to Huawei security code.
It is **not an authenticated, byte-reproducible source of this phone's stock
kernel**. Audit its history and compare its configuration to the saved runtime
config before selecting it as a production build base. Do not run its example
build script unchanged: it has a developer-specific compiler path, placeholder
defconfig, `-j256`, fixed boot header values, and reports success on build failure.

## Preserve the proven USB repair

`patches/kernel/0001-usb-hisi-clear-vregbypass-at-phy-init.patch` translates the
already tested binary change to the matching Huawei source. The original file
`drivers/usb/dwc3/hisi/dwc3-mar.c` at the commit above is byte-identical to the
saved evidence file; SHA256:
`a9542f4293d968d72031a43632974aeff22f27810e013aebdfba937ebd390713`.

The change makes `config_usbphy_power()` clear SCTRL offset `0x60c`, bit 12,
on every real PHY initialization. It replaces the old conditional SET based
on SCDEEPSLEEPED bit 7. The call remains after `usb3_phy_33v_enable()` and before
`dwc3_misc_ctrl_get()`. Existing power-state guards and other register bits
remain handled by the existing code. No unrelated PME_EN change is included.

The binary implementation restored ordinary USB in the recorded hardware
tests. The later tested image retained this fix and the PHY logger, with the
diagnostic speed cap removed; its recorded SHA256 is
`464ec8778cc6ea0736dafd82a38f1fc1096e56c544328b85b2ced91e61576bd6`.
Evidence: `LoaderLab/reports/usb-vreg-repair-result.txt`,
`usb-vreg-init-port-review.txt`, and `usb-speed-validation.txt`.

This source patch reproduces the repair's register policy, not the additional
diagnostic logger. It applies cleanly to the pinned source, but has not been
compiled or tested on hardware. Rebuilding from a different source/config is
a separate experiment from the original narrowly changed stock image.

## Android-17 platform changes with exact reference commits

The [Pixel 3a reference release](https://github.com/xbill9/android_kernel_google_msm-4.9/releases/tag/lineage-24.0-sargo-20261027)
reports an enforcing boot on its modified Qualcomm 4.9.337 kernel. Its images,
device/vendor trees, partition layout and Qualcomm HALs cannot be used on Kirin.
The following platform changes are concrete source references; their full diffs
were inspected on 2026-11-07:

| Repo under `github.com/xbill9/` | Commit | Relevant behavior |
|---|---|---|
| `android_system_core` | `5742820aad0e0c23dc295b22b655e986b87a7fc4` | Init joins a shared session keyring and creates the legacy fscrypt keyring. |
| `android_system_vold` | `fce7dadf6510b8ac728eca0f77672daa582e2bb8` | Detects missing FS_IOC_ADD_ENCRYPTION_KEY; reinstates version-1 fscrypt key insertion/eviction and cache dropping. |
| `android_system_bpf` | `72b37ef9d9dba32ddddcd6bb62970c4cb9f42523` | Makes the optional userdebug BPF ringbuffer test noncritical. Does not implement newer BPF support. |
| `android_packages_modules_Connectivity` | `5c298deab55ce7cfefec3b1cc9c79e9898f669e7` | Extends the 5.4 traffic-accounting programs to newer API levels; avoids unavailable ringbuffer consumers; relaxes one kernel-version guard. |
| `android_system_zygote` | `d6dadb5e56c821e8dd44b13725d9de6e3085c733` | Handles EINVAL for capabilities unknown to the running kernel when reducing a child's capability bounding set. |

All five use branch `lineage-24.0`. Commit IDs, rather than branch heads,
should be recorded when incorporating the changes. Core/vold must be treated
as a pair; Huawei fscrypt/keymaster behavior still needs validation.

**The Connectivity change assumes a 4.9 kernel with substantial backports
which is reported to its BPF loaders as 5.4.** Adding that version override to
the existing Huawei kernel would not supply the missing implementation. The
change also leaves later version guards in place; check the actual selected
platform release against the loader's API ranges.

## The kernel port is a substantial unresolved gate

The reference kernel is pinned at
`5a72ebfd04ec1d3199873ea8b7334c7bb251be1b`. Its
[backport-tools README](https://github.com/xbill9/android_kernel_google_msm-4.9/blob/5a72ebfd04ec1d3199873ea8b7334c7bb251be1b/backport-tools/README.md)
records two BPF series of 441 and 1,642 commits, plus further fixes. Its baseline
is LineageOS's Qualcomm 4.9.337, not Huawei's 4.9.148. Do not blindly replay the
Pixel's scripts or copy its BPF directory into the Huawei tree.

Audit at least these prerequisites against a selected Huawei kernel:

1. **MADV_WIPEONFORK** and prerequisite/fix commits: the reference names upstream
   `d2cd9ede6e19`, `df3735c5b40f`, `93949bb21b52`. Its absence caused Bionic-using
   processes to abort in the reference Android-16 bringup. The pinned Huawei
   `mm/madvise.c` and `include/uapi/linux/mman.h` have no MADV_WIPEONFORK token.
   This is source evidence, not a live syscall probe of the repaired binary.
2. **cpuset_v2_mode**: reference upstream commits `e1cba4b85daa`, `b8d1b8ee93df`,
   `e06b678e3b4e`, `b8eb5fd5bdb4`. The token is absent from the pinned Huawei
   `kernel/cpuset.c`. Inspect libprocessgroup's actual mount options and task
   profiles; supplying the config alone does not implement these semantics.
3. **SELinux policy parser**: the reference's `bf173c3ec796` handles newer netlink
   extended permissions in the old parser. Review the exact generated policy
   format and retained permissions before adopting that approach. This is
   distinct from supplying a valid userspace 28.0 compatibility mapping.
4. **BPF API, verifier, socket/cgroup lifetime and helpers**: establish actual
   required helpers/maps and tests for Huawei's selected configuration. One
   important Pixel integration fix is `e7a12e10fc29c0f2d7954bd49cf3b268c81473a1`,
   which retains a `cgroup_bpf` reference when cloning a socket. Its necessity
   depends on which backports are introduced. The source reference's tests
   do not certify a different vendor kernel.
5. **ION/gralloc and policy**: Android 17 removed platform ION labels/rules.
   Pixel source commits `2cbfb4ba20075d43eee94d851ac69ea7f30158aa` and
   `e2ca4b102f7b5aab29d048ea67a8aadce94027a5` in
   `xbill9/android_device_google_bonito` restore them. Restore only the relevant
   Huawei/platform policy paths, with the original 28.0 vendor policy included
   in a real compile check. Qualcomm's domain list is not a Huawei policy.
6. **Device nodes and binder**: verify that system-as-root init imports Huawei's
   ueventd rules, creates binder/hwbinder/vndbinder with the intended labels,
   and reaches the stock HALs. No validated Huawei-specific binder or ueventd
   patch was established in this investigation; do not describe them as fixed.

Kernel ABI changes can invalidate vendor modules. Inventory the phone's
actual modules and symbol/version dependencies before replacing the kernel.
The Qualcomm reference's `wlan.ko` workaround is not applicable to Huawei.

## Implementation order

Prepare the source-only platform build and restore the vendor-28 bridge first.
In parallel select/audit a Huawei source tree and reproduce a baseline build
using the saved config, preserving the USB fix and original image layout.
Then add required kernel interfaces in reviewable changes, test them, and
validate the paired platform image offline. A source sync or a successful
system-image compile must not be reported as a bootable port. The first phone
write remains gated on a complete, reviewed candidate and restore/log plan.
