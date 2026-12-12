# Isolated software KeyMint boot test

The physically observed Android 17 boot under ACK stalled in Keystore2
while waiting for Keymaster3/default and in Vold while waiting for
`android.security.maintenance`. Any later display or framework blockers
still needed investigation.

This separate test profile uses the AOSP C++ KeyMint v4 implementation
with `SecurityLevel::SOFTWARE`. The four Binder services perform real
software operations and report a software-backed keystore. The entry
point comes from the pinned local AOSP source. It adds a software test
message and requires all three startup conditions.

- `ro.debuggable=1`
- `ro.boot.init_rc=/system/etc/init/hw/init.lya-ack.rc`
- `ro.boot.lya_keymint_test=1`

The profile is for the ACK trial with volatile tmpfs `/data`. Huawei TEE
support, the use of personal keys, Android boot completion and the UI
remain separate acceptance criteria. The normal products omit the three
modules. Keep the test manifest out of those products because Keystore2
prefers the declared AIDL default over Huawei Keymaster3.

The service manager in this Android version searches device and framework
manifests. The test declaration therefore lives in a separate system_ext
framework manifest. The original vendor image retains its original
manifest. The AIDL versions match the C++ libraries in use: KeyMint 4,
RKP 3, SharedSecret 1 and SecureClock 1. The test omits the fake-latest
wrapper.

SELinux type declarations allow file contexts to resolve in every variant.
Startup and server permissions are granted only on eng and userdebug.
The domain remains enforcing. It uses the existing KeyMint server
assignment and adds the Clock and SharedSecret service registrations.
The profile adds no TEE device, arbitrary device nodes or permissive mode.

```sh
bash scripts/build_ack_keymint_test.sh
```

The command builds individual modules and runs policy checks on the host.
A device test still needs a separate image with all libraries and policy
files, the matching pinned handoff kernel and the existing rollback
checks. Verify the maintenance service, Vold progress, Android display
pipeline and UI on hardware.

The ARM64 module build, init and VINTF syntax, and policy components
including the neverallow check all pass. The full generic policy tests
still fail on existing issues, including PHH and fingerprint coredomain
assignments and an isolated app rule for `mtk_hal_mms_hwservice`. A
comparison kept the other build inputs fixed and used the system_ext CIL
and file contexts from unchanged image `2f69ba346cb1…`. It returned the
same diagnostics with the same counts. The new test domain added none.

```sh
python3 scripts/compare_ack_keymint_policy.py
python3 scripts/verify_ack_keymint_test.py
```

[Build report and limitations](../../../../../reports/kernel-ack-keymint-software-test-build.json).

The V3 device test confirmed Maintenance registration and Vold's
successful `earlyBootEnded` call with regular Android 17 USB ADB and
SELinux enforcing. APEXd continued unpacking CAPEX files until the
original 180-second watchdog returned to the reference system. The UI
and boot completion remained pending.

[V3 device report](../../../../../reports/kernel-ack-keymint-test-v3-device.json).

A separate 600-second candidate addresses this measured time limit. The
build copies the pinned watchdog, changing three occurrences of `180` to
`600` for the deadline and its descriptions. It leaves the original file
in place. Eight tests exercise the modified main function with the existing
syscall model. Only the expected absolute deadline changes. The UID,
parent, arguments, readiness and fixed recovery return path remain
byte-for-byte identical.

```sh
python3 scripts/build_ack_keymint_extended_watchdog.py
python3 scripts/prepare_ack_keymint_test_kernel.py \
  --work-dir work/kernel-ack-6.18/keymint-test-v4 \
  --image-report reports/kernel-ack-keymint-software-test-v3-image.json \
  --image-hashes work/keymint-software-test/image-v3/image-file-hashes.json \
  --report reports/kernel-ack-keymint-test-v4-kernel-inputs.json \
  --previous-inputs work/kernel-ack-6.18/keymint-test-v3/kernel-inputs.json \
  --extended-watchdog-report reports/kernel-ack-keymint-extended-watchdog.json
```

These host commands change only the supervisor and watchdog in the CPIO.
They use the existing V3 system image and drivers. Restore the reference
kernel and verify both partition hashes before every Android handoff.
Host tests of the longer watchdog leave full APEX activation on the phone
unverified.
