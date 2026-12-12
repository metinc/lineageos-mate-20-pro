#!/usr/bin/env python3
"""Audit recorded real evdev contacts; does not inject input or prove UI success."""
import argparse
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--events', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    path, report = args.events.resolve(), args.report.resolve()
    assert path.is_relative_to(ROOT/'work') and report.is_relative_to(ROOT/'reports')
    raw = path.read_bytes()
    active, positions, contacts = {}, {}, []
    slot, frames, last_time = 0, 0, 0.0
    widths, x_values, y_values = [], [], []
    for line in raw.decode().splitlines():
        match = re.match(r'\[\s*([\d.]+)\]\s+(EV_\w+)\s+(\w+)\s+(\w+)', line)
        if not match:
            continue
        stamp, kind, code, value = match.groups()
        time = float(stamp)
        assert time >= last_time
        last_time = time
        if code == 'ABS_MT_SLOT':
            slot = int(value, 16)
            assert 0 <= slot < 10
        elif code == 'ABS_MT_TRACKING_ID':
            if value == 'ffffffff':
                if slot in active:
                    contact = active.pop(slot)
                    contact.update(up=time, end_xy=positions.get(slot, {}).copy())
                    contacts.append(contact)
            else:
                assert slot not in active
                active[slot] = {'slot':slot, 'tracking_id':int(value,16), 'down':time}
        elif code in ('ABS_MT_POSITION_X', 'ABS_MT_POSITION_Y'):
            x_axis = code.endswith('_X')
            number = int(value, 16)
            assert 0 <= number <= (1439 if x_axis else 3119)
            (x_values if x_axis else y_values).append(number)
            positions.setdefault(slot, {})['x' if x_axis else 'y'] = number
        elif code in ('ABS_MT_TOUCH_MAJOR', 'ABS_MT_TOUCH_MINOR'):
            widths.append(int(value,16))
        elif code == 'SYN_REPORT':
            frames += 1
            # A new ID precedes that frame's X/Y updates. Capture initial
            # coordinates at SYN, not stale coordinates from the prior ID.
            for index, contact in active.items():
                if 'start_xy' not in contact:
                    contact['start_xy'] = positions.get(index, {}).copy()
    assert contacts and not active and x_values and y_values
    assert all(contact['up'] >= contact['down'] for contact in contacts)
    data = {'status':'real_evdev_down_move_up_sequences_observed_ui_reliability_not_proven',
            'events':{'path':str(path.relative_to(ROOT)),'sha256':hashlib.sha256(raw).hexdigest()},
            'kernel_contact_sequences':len(contacts),
            'contact_count_is_not_a_count_of_intentional_human_gestures':True,
            'sync_frames':frames,'x_range':[min(x_values),max(x_values)],
            'y_range':[min(y_values),max(y_values)],
            'width_max_observed':max(widths),'declared_width_max':15,
            'width_packing_fix_required':max(widths)>15,
            'contact_samples':contacts[:3]+contacts[-3:],
            'input_injected_by_inspector':False,'android_ui_response_verified':False,
            'inspector_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    report.write_text(json.dumps(data,indent=2)+'\n')
    print('REAL_TOUCH_CONTACT_SEQUENCES',len(contacts),'SYNC_FRAMES',frames)


if __name__=='__main__':
    main()
