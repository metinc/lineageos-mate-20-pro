#!/usr/bin/env python3
"""Exercise the actual shell selector with synthetic sysfs enumeration."""
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/ack_select_display_node.sh'


def select(base):
    return subprocess.run(['sh', '-c', '. "$1"; lya_select_display_node "$2" /dev/dri',
                           'selector', str(SCRIPT), str(base)], text=True, capture_output=True)


with tempfile.TemporaryDirectory(prefix='lya-drm-select-') as tmp:
    root = Path(tmp)
    def card(name, driver):
        p = root / name / 'device'
        p.mkdir(parents=True)
        (p / 'driver').symlink_to('/sys/bus/platform/drivers/' + driver)
    card('card0', 'panfrost')
    card('card7', 'lya-boot-display')
    card('card7-connector', 'lya-boot-display')
    p = select(root)
    assert p.returncode == 0 and p.stdout.strip() == '/dev/dri/card7', (p.returncode, p.stdout, p.stderr)
    card('card12', 'lya-boot-display')
    assert select(root).returncode != 0
    (root / 'card12/device/driver').unlink()
    (root / 'card7/device/driver').unlink()
    assert select(root).returncode != 0
print('DISPLAY_NODE_SELECTION_GAPS_AND_AMBIGUITY_PASSED')
