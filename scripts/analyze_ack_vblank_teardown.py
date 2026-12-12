#!/usr/bin/env python3
"""Correlate a completed diagnostic flip, TE IRQs and a later DRM warning."""
import argparse
import hashlib
import json
import re
from pathlib import Path

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('trace',type=Path)
p.add_argument('dmesg',type=Path)
p.add_argument('--output',type=Path,required=True)
a=p.parse_args()
trace=a.trace.read_bytes();dmesg=a.dmesg.read_bytes()
lines=trace.decode(errors='replace').splitlines()
warning=re.search(r'\[\s*([\d.]+)\]\s+\[CRTC:\d+:[^]]+\] vblank wait timed out',dmesg.decode(errors='replace'))
assert warning,'No DRM vblank timeout found'
end=float(warning[1]);events=[]
for line in lines:
 m=re.search(r'\s(\d+\.\d+):\s*(.*)',line)
 if m: events.append((float(m[1]),m[2]))
completed=[(t,s) for t,s in events if t<end and 'lya_completed_event send' in s]
assert completed,'No completed direct pageflip found before warning'
start=completed[-1][0]
te=[t for t,s in events if start<t<end and (m:=re.search(r'lya_dss_irq events=([\da-f]+)',s)) and int(m[1],16)&0x1000]
drm=[(t,int(m[1])) for t,s in events if start<t<end and (m:=re.search(r'drm_vblank_event: crtc=0, seq=(\d+)',s))]
previous=[(t,int(m[1])) for t,s in events if t<=start and (m:=re.search(r'drm_vblank_event: crtc=0, seq=(\d+)',s))]
assert previous,'No earlier DRM vblank events: tracepoint may not be enabled'
result={'trace':str(a.trace),'trace_sha256':hashlib.sha256(trace).hexdigest(),'dmesg':str(a.dmesg),'dmesg_sha256':hashlib.sha256(dmesg).hexdigest(),'last_direct_completion_s':start,'warning_s':end,'prior_drm_vblank_event_s':previous[-1][0],'prior_drm_vblank_sequence':previous[-1][1],'te_irq_times_s':te,'drm_vblank_events_in_window':drm,'limitations':['Requires trace and kernel log to use comparable clock domains.', 'Absence of DRM trace events does not by itself identify the vblank enablement transition or prove DMA retirement.']}
a.output.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
