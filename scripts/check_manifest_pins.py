#!/usr/bin/env python3
"""Recognize only additive manifest pins already matched by checked-out Git HEADs."""
from pathlib import Path
import re
import subprocess
import sys
import xml.etree.ElementTree as ET


def canonical(element):
    return (element.tag, sorted(element.attrib.items()), (element.text or "").strip(),
            [canonical(child) for child in element])


def verify(old_path, new_path, source):
    old, new = ET.parse(old_path).getroot(), ET.parse(new_path).getroot()
    old_pins = [node.attrib for node in old.findall("extend-project")]
    new_pins = [node.attrib for node in new.findall("extend-project")]
    for tree in (old, new):
        for node in list(tree.findall("extend-project")):
            tree.remove(node)
    if canonical(old) != canonical(new):
        return False, "Other manifest declarations changed; full sync required."
    if any(pin not in new_pins for pin in old_pins):
        return False, "Existing pins changed or were removed; full sync required."
    seen = set()
    for pin in new_pins:
        if set(pin) != {"name", "path", "revision"} or not re.fullmatch(r"[0-9a-f]{40}", pin["revision"]):
            return False, "Unrecognized pin declaration; full sync required."
        identity = (pin["name"], pin["path"])
        if identity in seen:
            return False, "Duplicate pin declaration; full sync required."
        seen.add(identity)
        directory = (Path(source) / pin["path"]).resolve()
        if not directory.is_relative_to(Path(source).resolve()):
            return False, "Pin path is outside the source tree."
        result = subprocess.run(["git", "-C", str(directory), "rev-parse", "HEAD"],
                                text=True, capture_output=True, timeout=15)
        if result.returncode or result.stdout.strip() != pin["revision"]:
            return False, f"Checkout does not match pin: {pin['path']}; full sync required."
    return True, "Only additive pins changed; all pinned checkout HEADs match."


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit("Usage: check_manifest_pins.py OLD NEW ANDROID_SOURCE")
    success, message = verify(*sys.argv[1:])
    print(message)
    raise SystemExit(0 if success else 1)
