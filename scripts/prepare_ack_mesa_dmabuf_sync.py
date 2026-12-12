#!/usr/bin/env python3
"""Apply the pinned diagnostic Mesa patch only to the isolated source copy."""
from pathlib import Path
import hashlib
import os
import subprocess

root = Path(__file__).resolve().parents[1]
tree = root / 'work/ack-mesa-host/mesa-source'
upstream = root / 'work/android/external/mesa3d'
patch = root / 'patches/mesa-android/0002-panfrost-imported-dmabuf-cpu-sync.patch'
files = {
    'src/gallium/drivers/panfrost/pan_resource.c': ('a111ee4edee0ec0e0e13951b3c65b553023b70ab3eb4b5f1694b070cd41b83d5', '2cf1fc27515763b48d0a49078c73787837e10d38eb5bfc27534f5594db5e30e5'),
    'src/gallium/drivers/panfrost/pan_resource.h': ('2e935dd303f52c20f65a73276a9dc9e2231a9e75adea08d24d9ba14228fbe113', '64dddc5905b6d70eb40345afe889c586b2388bef7b0ef34729f988c728abb324'),
}

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

assert subprocess.check_output(['git', '-C', str(upstream), 'rev-parse', 'HEAD'], text=True).strip() == '875160ed32cc5bc32777fa04870a0a57ed38c987'
for name, (original, _) in files.items():
    assert sha(upstream / name) == original, name
states = {name: sha(tree / name) for name in files}
if all(states[name] == patched for name, (_, patched) in files.items()):
    print('MESA_DMABUF_SYNC_ALREADY_PREPARED')
    raise SystemExit(0)
assert all(states[name] == original for name, (original, _) in files.items()), states
subprocess.run(['patch', '--dry-run', '-p1', '-i', str(patch)], cwd=tree, check=True)
for name in files:
    path = tree / name
    temp = path.with_name(path.name + '.lya-unlinked')
    temp.write_bytes(path.read_bytes())
    os.replace(temp, path)
subprocess.run(['patch', '-p1', '-i', str(patch)], cwd=tree, check=True)
for name, (_, patched) in files.items():
    assert sha(tree / name) == patched, name
    assert not os.path.samefile(tree / name, upstream / name), name
print('MESA_DMABUF_SYNC_PREPARED')
