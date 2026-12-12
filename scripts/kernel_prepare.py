#!/usr/bin/env python3
"""Fetch pinned research inputs and apply only the reviewed USB source patch."""
import hashlib
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "work/kernel"
SOURCE_REV = "e8787d9a77f81aa0a4a65e7b6ff18b12322b553d"
TOOLCHAIN_REV = "5f0aa27de21fbc608e48def3647cdcaef0422820"
USB_FILE = "drivers/usb/dwc3/hisi/dwc3-mar.c"
USB_ORIGINAL = "a9542f4293d968d72031a43632974aeff22f27810e013aebdfba937ebd390713"
USB_PATCHED = "1f815924424ecc68b30684ade06f871df0394e1a21f01d4d34f97815a98a5bda"


def run(*args, **kwargs):
    return subprocess.run(args, check=True, text=True, **kwargs)


def checkout(url, rev, target):
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        run("git", "init", str(target))
        run("git", "-C", str(target), "remote", "add", "origin", url)
        run("git", "-C", str(target), "fetch", "--depth=1", "origin", rev)
        run("git", "-C", str(target), "checkout", "--detach", "FETCH_HEAD")
    actual = run("git", "-C", str(target), "rev-parse", "HEAD", capture_output=True).stdout.strip()
    if actual != rev:
        raise SystemExit(f"Refusing to alter existing checkout {target}: {actual} != {rev}")


def main():
    source = BASE / "source"
    checkout("https://github.com/Coconutat/android_kernel_huawei_kirin980.git", SOURCE_REV, source)
    checkout("https://android.googlesource.com/platform/prebuilts/gcc/linux-x86/aarch64/aarch64-linux-android-4.9",
             TOOLCHAIN_REV, BASE / "toolchains/aarch64-linux-android-4.9")
    changed = run("git", "-C", str(source), "diff", "HEAD", "--name-only", capture_output=True).stdout.splitlines()
    if set(changed) - {USB_FILE}:
        raise SystemExit(f"Unexpected source changes: {changed}")
    digest = hashlib.sha256((source / USB_FILE).read_bytes()).hexdigest()
    patch = ROOT / "patches/kernel/0001-usb-hisi-clear-vregbypass-at-phy-init.patch"
    if digest == USB_ORIGINAL:
        run("git", "-C", str(source), "apply", "--check", str(patch))
        run("git", "-C", str(source), "apply", str(patch))
    elif digest != USB_PATCHED:
        raise SystemExit(f"Unexpected USB source hash: {digest}")
    if hashlib.sha256((source / USB_FILE).read_bytes()).hexdigest() != USB_PATCHED:
        raise SystemExit("USB patch result differs from reviewed source")
    print("Pinned source and cross-toolchain prepared. OEM compiler plugins remain separate requirements.")


if __name__ == "__main__":
    main()
