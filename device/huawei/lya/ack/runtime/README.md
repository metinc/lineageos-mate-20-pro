# Authenticated diagnostic USB userspace

This is a separate RAM-only recovery shell, not Android userspace. It leaves the
existing screen and USB-observer initramfs untouched. PID1 never mounts phone
storage, resets ports, modifies controllers directly, or reboots automatically.

Build from the repository root:

```sh
python3 scripts/prepare_ack_usb_initramfs.py \
  --public-key $HOME/.android/adbkey.pub
```

The builder compiles `init.cpp`, `properties.cpp`, and the **unmodified**
`work/android/bionic/libc/system_properties/{prop_area,prop_info}.cpp` with the
Android tree's Clang. It links the pinned recovery libc and libselinux, stages
the already verified 19-file recovery closure, and emits a deterministic `newc`
archive and hash manifest under `artifacts/ack-usb-initramfs-<hash>/`. It changes
neither a kernel build input nor the phone. Only the explicitly supplied public
key is read; no private key is discovered, copied, or needed to build.

PID1 creates a genuine legacy Bionic property area with these AOSP classes.
The actual recovery libc supports this file through `ContextsPreSplit`; no
property structs, symbols, or readers are emulated. After publication, the writer
is unmapped and every property is reread through the real libc. This diagnostic
uses neither a property-service socket nor Android framework services. Both
`ro.adb.secure` and `ro.adb.secure.recovery` are `1`. The separate `ro.secure=0`
and `service.adb.root=1` settings request an intentional root shell **after host
RSA authentication**. Unknown host keys cannot be approved because no prompt
service exists. `/adb_keys` is a root-owned mode-0444 file in the archive.

The recovery adbd is unchanged. Its shell child unconditionally needs a genuine
SELinux process context. Therefore this profile requires SELinux in the kernel,
mounts selinuxfs, and checks the actual recovery libselinux `getcon()` before
starting adbd. PID1 loads no policy and makes no Android policy-enforcement
claim. The initial kernel SID suffices for the recovery shell's context check.

PID1 mounts configfs and FunctionFS, starts adbd, then waits for the **kernel's**
`functions/ffs.adb/ready` attribute and both bulk endpoint nodes. The ready flag
is set only after actual descriptor and string writes; there is no fabricated
`sys.usb.ffs.ready` property. Only then may it bind the exact configured UDC.
The daemon must still be alive at that point. The default UDC is
`ff100000.dwc3`; a separate `--udc dummy_udc.0` artifact supports isolated QEMU
tests. An unexpected or ambiguous UDC fails closed.

The temporary USB identity is `18d1:4ee7`, product
`Mate 20 Pro ACK authenticated diagnostic ADB`, serial
`$LYA_NATIVE_SERIAL`. This distinguishes the diagnostic system from EMUI.
The profile requests USB2 high speed and exposes only the ADB function.

adbd inherits a mandatory seccomp filter that permits socket creation only for
AF_UNIX. AF_INET, AF_INET6, AF_VSOCK and all other families are refused. This
also prevents upstream adbd's automatic TCP fallback when FunctionFS is absent.
The pinned ACK's SELinux configuration depends on INET, so INET must be compiled
in; the inherited filter remains the transport enforcement boundary. The kernel
profile additionally omits IPv6 and VSOCK. Failure to
install the filter prevents daemon execution. The filter remains inherited by
authenticated shell children. No control/listener descriptors or user
environment are passed to the daemon.

PID1 reaps children, unbinds the gadget before stopping a daemon, and permits
at most three startup attempts. It then remains alive and logs the failure;
it never falls back to an unauthenticated or network transport. The shell is
for diagnostics, with Toybox tools and RAM-only `/data/local/tmp`. Commands
such as `adb root`, property changes or `adb reboot` are not implemented by
a framework/property service.

Verification boundaries are explicit in the generated manifest. QEMU-user
verifies the genuine recovery-libc property reader, its root-owner and writable
permission checks, and the unchanged adbd version. Native socket-filter tests
exercise AF_UNIX acceptance, rejection of five other families, and fork/exec
inheritance.

The separate `--dummy-test` build has also passed a full AArch64 QEMU boot with
the isolated `lya_runtime_test` kernel. It uses dummy_hcd and a USBFS host client,
with no virtual network adapter. The real adbd wrote FunctionFS descriptors and
strings before binding, enumerated at high speed, rejected an invalid signature
and a valid signature from an unknown key, then accepted the trusted disposable
key. The authenticated shell returned UID 0, genuine SELinux context `kernel`,
both secure properties through recovery libc, and verified that the inherited
socket filter still rejects all tested non-UNIX families. No adbd code changed.

The dummy archive is explicitly marked `physical_device_allowed=false`; its
new disposable private keys and test client are never included in a production
archive. To attach a successful test report while building the phone artifact:

```sh
python3 scripts/prepare_ack_usb_initramfs.py \
  --public-key $HOME/.android/adbkey.pub \
  --verified-dummy-report work/kernel-ack-6.18/usb-userspace/qemu-dummy-04.json
```

This checks compiled source/library identities against the passed test. It
still does not establish the Mate 20 Pro controller/PHY path, actual cable
enumeration, or authentication with the real host key on the phone. Those
remain hardware integration tests controlled by the main kernel workflow.

The first physical trial successfully bound the Kirin clocks, PHY and generic
DWC3 driver, then stopped producing visible output after the kernel's `/init`
handoff. No PID1 startup log or authenticated USB session was obtained. The
reference Android system was restored and fully checked. See the
[device result](../../../../../reports/kernel-ack-usb2-runtime.json).
Two further frozen QEMU tests pass without boot DT randomness, including one
with no initial console TTY. Neither condition alone reproduces the phone
result. The next diagnostic needs logging before the dynamic PID1 and its base
mounts; this archive is retained unchanged as the tested hardware checkpoint.

`restart-bootloader.S` is a separate, fixed-command AArch64 helper for a future
authenticated ACK root shell. Its verifier builds and checks its static ELF
without executing it. It requests `RESTART2("bootloader")` directly, since this
PID1 has no Android property server. It is not included in this CPIO and has
not been run on the phone; a working Fastboot return is not claimed.


A separate syscall-first startup profile is now available through
`scripts/prepare_ack_usb_startup_initramfs.py`. It preserves this original
archive and byte-identical supervisor, relocates the supervisor to
`/sbin/lya-usb-init`, and inserts the static `early-init.c` bridge. Production
preparation requires the complete separate dummy startup proof. The observer
uses its own kmsg descriptor and emits bounded samples at 5/15/30/60 seconds;
proc reads can still block inside the kernel. The bridge never mounts proc
before Bionic exec, injects entropy, or changes the authentication boundary.

On the phone, the bridge enters PID1 successfully but the first clone is
followed by a wrong return to writable data (`PC=LR=FAR=0x204000`). The saved
parent FP/LR match the child's spills at identical virtual stack addresses.
The exact physical isolation mechanism remains unresolved. The reference
Android system is restored and verified. The full fault report and current
kernel work are documented in [ACK USB bring-up](../../../../../docs/kernel-ack-usb.md).
