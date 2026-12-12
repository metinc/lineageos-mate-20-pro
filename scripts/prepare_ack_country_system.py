#!/usr/bin/env python3
"""Build the Wi-Fi country overlay into a new persistent system-image copy."""
import hashlib
from pathlib import Path
import zipfile

from check_image import Ext4
import prepare_ack_pno_system as pno

ROOT = Path(__file__).resolve().parents[1]
EXISTING = ROOT / "work/ack-pno-system-v1/system.img"
EXPECTED = "4ca0c1b04eae78eb939c3657e6e6c93f80c52ee27500aa08a90d7bf277ac0e5f"
PRODUCT = ROOT / "work/android/out/gapps/target/product/lya"
OUT = ROOT / "work/ack-country-system-v2"
FRAMEWORK = "system/framework/framework-res.apk"
WIFI_RESOURCE = "priv-app/ServiceWifiResources@CP2A.260605.016/ServiceWifiResources.apk"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def main():
    if OUT.exists():
        raise SystemExit("Refusing to overwrite candidate")
    if pno.sha(EXISTING) != EXPECTED:
        raise SystemExit("Unexpected existing system image")
    scratch = ROOT / "work/ack-country-system-check"
    scratch.mkdir(exist_ok=True)
    image = Ext4(EXISTING, scratch)
    if sha(image.read("/" + FRAMEWORK, limit=64 * 1024**2)) != pno.sha(PRODUCT / FRAMEWORK):
        raise SystemExit("Framework resources differ from current system")
    apex = scratch / "wifi.apex"
    apex.write_bytes(image.read("/system/apex/com.android.wifi.apex", limit=64 * 1024**2))
    payload = scratch / "wifi-payload.img"
    with zipfile.ZipFile(apex) as archive:
        payload.write_bytes(archive.read("apex_payload.img"))
    embedded = Ext4(payload, scratch).read("/" + WIFI_RESOURCE)
    product_wifi = PRODUCT / "apex/com.android.wifi" / WIFI_RESOURCE
    if sha(embedded) != pno.sha(product_wifi):
        raise SystemExit("Wi-Fi resources differ from current system")
    pno.OUT = OUT
    pno.PRODUCT = PRODUCT
    pno.main()


if __name__ == "__main__":
    main()
