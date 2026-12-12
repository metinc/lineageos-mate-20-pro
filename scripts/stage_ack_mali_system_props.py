#!/usr/bin/env python3
"""Stage system property replacements for the Mali test; do not edit an image."""
from pathlib import Path
import hashlib
import json

root=Path(__file__).resolve().parents[1]
base=root/'work/ack-graphics-system-v3/build.prop'
hashes=json.loads((root/'work/ack-graphics-system-v3/image-file-hashes.json').read_text())
content=base.read_bytes()
assert hashlib.sha256(content).hexdigest()==hashes['system/build.prop']['sha256']
lines=content.decode().splitlines()
assert lines.count('ro.hardware.egl=angle')==1
assert lines.count('ro.hardware.vulkan=pastel')==1
for prefix in ('drm.gpu.vendor_name=', 'debug.renderengine.backend='):
 assert not any(line.startswith(prefix) for line in lines)
lines[lines.index('ro.hardware.egl=angle')]='ro.hardware.egl=mesa'
lines += ['# LYA Mali bring-up: Vulkan remains separately selectable via Pastel.',
          'drm.gpu.vendor_name=panfrost','debug.renderengine.backend=skiaglthreaded']
out=root/'work/ack-mali-vendor-candidate/system-build.prop'
assert not out.exists()
out.write_text('\n'.join(lines)+'\n')
report=out.parent/'stage-report.json'
data=json.loads(report.read_text())
data['system_property_candidate']={'path':str(out.relative_to(root)),
 'sha256':hashlib.sha256(out.read_bytes()).hexdigest(),
 'based_on':str(base.relative_to(root)), 'not_applied_to_image':True}
report.write_text(json.dumps(data,indent=2)+'\n')
print('Staged Mesa, Panfrost and skiaglthreaded properties; no system image modified')
