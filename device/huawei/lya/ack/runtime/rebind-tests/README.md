# USB rebind regression tests

Run from the repository root:

```sh
python3 device/huawei/lya/ack/runtime/rebind-tests/test_host.py
python3 device/huawei/lya/ack/runtime/rebind-tests/build_dummy.py
python3 device/huawei/lya/ack/runtime/rebind-tests/test_system.py
```

The host test compiles the production `../rebind.h` with ASan/UBSan and checks
32 lifecycle and ownership cases (8,138 assertions). `baseline-init.cpp` is the
frozen original supervisor, SHA-256
`ee07c1c366647aed371cf969b163b85a6fc020a1b5770b3fdf032211daa6585f`.
Removing the three rebind additions from production `../init.cpp` must recover
that exact baseline. Test executables and logs stay below
`work/kernel-ack-6.18/usb-rebind-reproducible/`.

The dummy builder stages the current production supervisor and helper unchanged,
uses the existing pinned Android recovery toolchain/libraries and static startup
wrapper, and builds this separate guest-only host client. It creates disposable
RSA credentials under the new work directory. Its archive is marked
`physical_device_allowed=false`; it is never a phone image. The original
`../test_usbfs.cpp`, frozen physical archive and prototype evidence remain intact.

The QEMU runner requires `qemu-system-aarch64` and the previously verified
`lya_runtime_test/Image` recorded in
`work/kernel-ack-6.18/usb-startup-userspace/qemu-startup-03.json` (SHA-256
`f753ce05057acc97d9f402f40c7375dac47b5e06470f56311e56dbf1eb912ea5`).
It runs with emulated dummy HCD, no network and no attached host USB device.
It requires six fresh RSA-authenticated root shells, five successful USB host
reset ioctls, five observed supervisor rebind counters and the complete 60-second
startup watchdog. Each session rejects invalid and untrusted signatures and
checks actual recovery properties and the inherited socket filter. The daemon
must keep the same PID and first launch attempt.

After each reset, the guest client observes the actual kernel rebind completion
counter and waits for descriptors, exact UDC binding and configured state to
remain ready for ten 100ms samples. A still-present usbfs address alone is not
readiness: the initial reproduced fixture failed with EPROTO while opening that
stale transport. That failed run and hash-verified source snapshots are retained
under `system-tests/20261110T191755Z/`; it was not a production-source change.
There are no automatic authentication or reset retries. Every test invocation
has a separate log/report directory, including failures.

Canonical summaries are `reports/kernel-ack-usb-rebind-repro-host-tests.json`
and `reports/kernel-ack-usb-rebind-repro-system-tests.json`. These tests establish
production-source behavior in QEMU; real Kirin reconnect behavior requires its
own device test.

Rebuild the production supervisor separately, without fixture keys or a CPIO:

```sh
python3 device/huawei/lya/ack/runtime/rebind-tests/build_production.py
python3 device/huawei/lya/ack/runtime/rebind-tests/build_production.py --frozen-source-paths
```

The default uses production source paths and produced ELF SHA-256
`b6d1a468fd67d1775d37055707200c27505a28cb9e14a01c96e391bbd46d1349`.
Every allocated ELF section is byte-identical to the frozen production ELF.
The complete hash differs because the compiler retains absolute source paths
in debug information. The optional second command checks the original prototype
sources against production, reads them at their original paths, and reproduces
the complete frozen ELF hash
`84dd545f6438b724ee374c3b350ebbe4b06e1a20bd3c09c563916a38a2f9694f`.
Both commands call the existing `compile_runtime(False)` with the same recovery
link environment. They write only under the new work directory; the frozen
builder input `work/kernel-ack-6.18/usb-rebind-prototype/build/production/init`
remains untouched. Rebuilding at different debug paths is not permission to
silently replace the frozen physical archive's ELF identity.
