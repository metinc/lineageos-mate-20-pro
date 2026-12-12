# Initial LYA DRM/KMS output

`lya-boot-display.c` provides a fixed 1440×3120 DRM device with shmem GEM
buffers, a primary plane, atomic modesetting and linear XRGB8888 input.
The existing sysfb helpers convert input to opaque ARGB in the measured boot
framebuffer. The two guarded command-mode refresh writes follow each update.

This is an initial retained-firmware-pipeline driver, not a native DSI/panel
or GPU port. It does not program scanout addresses, resolution, clocks,
IOMMU, panel power or suspend/resume. The 60 Hz KMS mode is nominal and does
not demonstrate physical vblank timing. UFS and Android/Composer remain open.

The driver validates the logo reserved-memory range, both register windows,
RDMA format, pitch, coordinates and current framebuffer address. Subsequent
pipeline changes latch a fault and stop display accesses. The diagnostic
console remains until userspace presents its first visible frame. Failed
probe or buffer allocation therefore leaves boot logs available.

`lya-drm-demo.c` is a freestanding ARM64 userspace test. It requires `--show`
and verifies the exact DRM driver name before creating buffers. It presents
five frames via legacy SETCRTC through the atomic driver: RGB stripes, a
white border and a moving white rectangle. It maps only its own DRM buffers,
holds the last pattern for eight seconds, then releases resources. It does
not access device storage, physical memory, properties or reboot interfaces.
The development-host binary deliberately has mode 0644.

## Build and verification

The isolated `display-kernel` checkout overlays the exact reviewed UFS/USB
source manifest, including the verified built-in-DT lifetime correction.
The pristine ACK and existing working checkouts are not changed.

```sh
python3 scripts/prepare_ack_display_kernel.py
cd work/kernel-ack-6.18
tools/bazel build //devices/huawei/lya/display:lya_display --jobs=12 --make_jobs=12
cd ../..
python3 scripts/test_ack_boot_display.py
python3 scripts/build_ack_drm_demo.py
python3 scripts/test_ack_drm_demo.py
ASAN_OPTIONS=detect_leaks=0 python3 scripts/verify_ack_idmap.py --target lya_display
ASAN_OPTIONS=detect_leaks=0 python3 scripts/verify_ack_boot_map.py --target lya_display
python3 scripts/verify_ack_checkpoint_placement.py --target lya_display
python3 scripts/verify_ack_mmu.py --target lya_display
python3 scripts/prepare_ack_display_test.py
```

The full Kleaf build and all 22 early boot emulation cases passed. The image
matches the tested ELF/config and preserves the authenticated USB initramfs.
Only the display node and its logo-memory phandle are added to the prior DT.
The two pre-existing boot-capture section warnings remain visible in the log.

1,340 host cases compare actual working console guards/refresh bodies with
the new driver and check first-frame handoff/fault and unplug behavior. Another 36 cases
exercise the actual demo with mocked syscalls, including row padding, pixels,
driver rejection and failures at every syscall position. These tests do not
prove DRM allocation or visible output on the phone. The preparation report
keeps that hardware validation pending:
[kernel-ack-display-preparation.json](../../../../../reports/kernel-ack-display-preparation.json).


## Phone result, November 11

Kernel `326a059dc07f…`, runtime build ID
`d3aea98b981c3d439ed4f071aca4f5deef2355fa`, booted with root USB-ADB and a
registered `/dev/dri/card0` / DSI connector. The first demo attempt returned
EFAULT before buffer creation: its second GETCONNECTOR request reused the
returned encoder/property counts without corresponding buffers. The corrected
demo resets those query-only counts; its host model now reproduces that case.
No kernel reflash or reboot was needed for the corrected demo.

The corrected binary `e070a00e2885…` created two shmem dumb buffers (pitch
5760, allocation 17,973,248 bytes each) and presented five frames successfully.
Two inspected camera frames show the RGB stripes and the white rectangle at
different positions. The user independently confirmed both. After cleanup,
the DSI connector is still connected but disabled; the black screen is the
end of the test, not a lost USB connection. The same boot retains USB-ADB,
taint zero, no Oops and an unchanged full live DT.

[Device report and evidence hashes](../../../../../reports/kernel-ack-display-device.json)
records both attempts and the physical confirmation. This proves the first
DRM/KMS graphical output using the retained pipeline; it does not prove
Android/Composer, UFS, GPU acceleration, native panel power or suspend/resume.
