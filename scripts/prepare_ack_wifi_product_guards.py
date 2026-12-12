#!/usr/bin/env python3
"""Extend existing Mali-product guards to the combined Mali/Wi-Fi product."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "work/android"
OLD = "lineage_lya_ack_mali_gapps,$(TARGET_PRODUCT)"
NEW = "lineage_lya_ack_mali_gapps lineage_lya_ack_mali_wifi_gapps,$(TARGET_PRODUCT)"
SHARED = "lineage_lya_ack_mali%,$(TARGET_PRODUCT)"
FILES = {
    "device/phh/treble/base.mk": 3,
    "device/phh/treble/charger/Android.mk": 1,
    "vendor/hardware_overlay/overlay.mk": 1,
}


def main():
    changes = []
    for relative, count in FILES.items():
        path = ROOT / relative
        content = path.read_text()
        if content.count(SHARED) == count and OLD not in content and NEW not in content:
            continue
        if content.count(NEW) == count and content.count(OLD) == 0:
            continue
        if content.count(OLD) != count or NEW in content:
            raise SystemExit(f"Unexpected product guards in {path}")
        changes.append((path, content.replace(OLD, NEW)))
    for path, content in changes:
        path.write_text(content)
    print(f"Prepared LYA Wi-Fi product guards in {len(changes)} files")


if __name__ == "__main__":
    main()
