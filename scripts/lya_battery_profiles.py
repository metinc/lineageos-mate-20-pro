"""Decode the actual LYA battery DT tables without selecting a default model."""
from pathlib import Path
import struct

from collect_lya_usb_reference import fdt_nodes

ROOT = Path(__file__).resolve().parents[1]
TEMPERATURES = [-20, -10, 0, 25, 40, 60]


def cells(raw):
    assert len(raw) % 4 == 0
    return list(struct.unpack('>' + str(len(raw) // 4) + 'i', raw))


def cdiv(value, divisor):
    """C's truncation toward zero, including negative interpolation slopes."""
    assert divisor != 0
    return (abs(value) // abs(divisor)) * (-1 if (value < 0) != (divisor < 0) else 1)


def linear(y0, x0, y1, x1, x):
    if y0 == y1 or x == x0:
        return y0
    if x1 == x0 or x == x1:
        return y1
    return y0 + cdiv((y1 - y0) * (x - x0), x1 - x0)


def interpolate(xs, ys, value):
    assert len(xs) == len(ys) and len(xs) >= 2
    assert all(a < b for a, b in zip(xs, xs[1:]))
    if value <= xs[0]:
        return ys[0]
    if value >= xs[-1]:
        return ys[-1]
    for i in range(1, len(xs)):
        if value <= xs[i]:
            return linear(ys[i-1], xs[i-1], ys[i], xs[i], value)
    raise AssertionError('Unreachable interpolation bracket')


def profiles(path=None):
    path = path or ROOT/'work/touch-battery-reference/live.dtb'
    nodes = fdt_nodes(path.read_bytes())
    handles = {cells(p['phandle'])[0]: n for n,p in nodes.items() if 'phandle' in p}
    registry = nodes['/hisi_battery']
    result = []
    for index, handle in enumerate(cells(registry['batt_name'])):
        name = handles[handle];p = nodes[name]
        assert p['identify_type'] == b'id_sn\0'
        rows, = cells(p['pc_temp_ocv_rows']);cols, = cells(p['pc_temp_ocv_cols'])
        assert rows == 29 and cols == 6
        # Both official parsers read rows-1 percentages into a zeroed allocation.
        percentages = cells(p['pc_temp_ocv_percent'])
        assert len(percentages) == rows-1
        percentages += [0]
        assert percentages[0] == 100 and all(a>b for a,b in zip(percentages,percentages[1:]))
        raw = cells(p['pc_temp_ocv_ocv']);assert len(raw) == rows*cols
        ocv = [raw[i*cols:(i+1)*cols] for i in range(rows)]
        assert all(2500 <= v <= 5000 for row in ocv for v in row)
        assert all(ocv[i][j] > ocv[i+1][j] for i in range(rows-1) for j in range(cols))
        fcc = cells(p['fcc_temp']);assert len(fcc) == cols
        sf_x = cells(p['fcc_sf_x']);sf_y = cells(p['fcc_sf_y'])
        assert len(sf_x) == len(sf_y) == cells(p['fcc_sf_cols'])[0] == 11
        assert all(a<b for a,b in zip(sf_x,sf_x[1:]))
        assert cells(p['pc_sf_rows']) == cells(p['pc_sf_cols']) == [1]
        assert cells(p['pc_sf_sf']) == [100]
        rrows, = cells(p['rbatt_sf_rows']);rcols, = cells(p['rbatt_sf_cols'])
        rpercent=cells(p['rbatt_sf_percent']);rvalues=cells(p['rbatt_sf_sf'])
        assert rrows==28 and rcols==6 and len(rpercent)==28 and len(rvalues)==168
        assert all(a>b for a,b in zip(rpercent,rpercent[1:]))
        assert all(1<=v<=100000 for v in rvalues)
        rdefault,=cells(p['default_rbatt_mohm'])
        rdelta=cells(p.get('delta_rbatt_mohm',bytes(4)))[0]
        result.append(dict(index=index, path=name, type=p['id_sn'].rstrip(b'\0').decode(),
                           brand=p['batt_brand'].rstrip(b'\0').decode(),
                           temperature_c=TEMPERATURES, fcc_mah=fcc,
                           age_cycles=sf_x, age_percent=sf_y,
                           ocv_percent=percentages, ocv_mv=ocv,
                           resistance_percent=rpercent,
                           resistance_sf=[rvalues[i*rcols:(i+1)*rcols] for i in range(rrows)],
                           default_rbatt_milliohm=rdefault,delta_rbatt_milliohm=rdelta))
    return result


def c_initializer(profile):
    """Constant model data for the maintained lookup's isolated host harness."""
    def array(values):
        return '{' + ','.join(map(str,values)) + '}'
    return '{.rows=29,.cols=6,.temp='+array(profile['temperature_c'])+ \
        ',.percent='+array(profile['ocv_percent'])+',.ocv={'+ \
        ','.join(array(row) for row in profile['ocv_mv'])+'}}'


def c_resistance_initializer(profile):
    def array(values):return '{'+','.join(map(str,values))+'}'
    return '{.rows=28,.cols=6,.row_entries='+array(profile['temperature_c'])+ \
        ',.percent='+array(profile['resistance_percent'])+',.sf={'+ \
        ','.join(array(row) for row in profile['resistance_sf'])+'}}'
