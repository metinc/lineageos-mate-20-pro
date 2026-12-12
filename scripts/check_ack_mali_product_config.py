#!/usr/bin/env python3
"""Validate evaluated Android product values, not just Makefile text."""
import hashlib
import json
import shlex
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DUMP = ROOT / 'work/ack-mali-product-dump.txt'
BASE_DUMP = ROOT / 'work/ack-base-product-dump.txt'
OUT = ROOT / 'reports/ack-mali-product-config-relay.json'


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def read_dump(path):
    return dict(token.split('=', 1) for line in path.read_text().splitlines()
                  for token in shlex.split(line))


def main():
    values = read_dump(DUMP)
    assert values['TARGET_PRODUCT'] == values['PRODUCT_NAME'] == 'lineage_lya_ack_mali_gapps'
    assert values['PRODUCT_BUILD_VENDOR_IMAGE'] == 'true'
    assert values['BUILDING_VENDOR_IMAGE'] == 'true'
    assert values['BOARD_VENDORIMAGE_FILE_SYSTEM_TYPE'] == 'ext4'
    assert values['BOARD_VENDORIMAGE_PARTITION_SIZE'] == '1115684864'
    system = values['PRODUCT_SYSTEM_PROPERTIES'].split()
    expected = ['ro.hardware.egl=mesa', 'ro.hardware.vulkan=pastel',
                'ro.surface_flinger.max_frame_buffer_acquired_buffers=4',
                'drm.gpu.vendor_name=panfrost', 'debug.renderengine.backend=skiaglthreaded',
                'debug.stagefright.c2inputsurface=-1']
    for prop in expected:
        key = prop.split('=', 1)[0] + '='
        assert [s for s in system if s.startswith(key)] == [prop], prop
    relay = 'traced.relay_producer_port='
    assert [s for s in values['PRODUCT_PRODUCT_PROPERTIES'].split()
            if s.startswith(relay)] == [relay]
    vendor = values['PRODUCT_VENDOR_PROPERTIES'].split()
    for prop in ('vendor.hwc.drm.device=/dev/dri/card%',
                 'vendor.hwc.drm.driver=lya-boot-display',
                 'vendor.hwc.drm.force_client_composition=1',
                 'ro.hardware.gralloc=minigbm',
                 'vendor.minigbm.drm_driver=lya-boot-display'):
        key = prop.split('=', 1)[0] + '='
        assert [s for s in vendor if s.startswith(key)] == [prop], prop
    packages = values['PRODUCT_PACKAGES'].split()
    for name in ('libgallium_dri_lya', 'libEGL_mesa_lya', 'libGLESv1_CM_mesa_lya',
                 'libGLESv2_mesa_lya', 'libEGL_angle', 'vulkan.pastel', 'gralloc.minigbm'):
        assert name in packages, name
    assert 'vendor/huawei/lya_mesa_generated' in values['PRODUCT_SOONG_NAMESPACES'].split()
    assert 'device/huawei/lya_ack_mali/sepolicy/vendor' in values['BOARD_VENDOR_SEPOLICY_DIRS'].split()
    copies = values['PRODUCT_COPY_FILES'].split()
    for source, dest in (('ueventd.rc', 'vendor/etc/ueventd.rc'),
                         ('init.lya-ack-graphics.rc', 'vendor/etc/init/init.lya-ack-graphics.rc')):
        matching = [s for s in copies if s.endswith(':' + dest)]
        assert matching == [f'device/huawei/lya_ack_mali/{source}:{dest}'], matching
    base = read_dump(BASE_DUMP)
    assert base['PRODUCT_NAME'] == 'lineage_lya_ack_gapps'
    assert [s for s in base['PRODUCT_PRODUCT_PROPERTIES'].split()
            if s.startswith(relay)] == [relay + 'vsock://-1:2010']
    base_system = base['PRODUCT_SYSTEM_PROPERTIES'].split()
    assert 'ro.hardware.egl=angle' in base_system
    assert 'ro.surface_flinger.max_frame_buffer_acquired_buffers=3' in base_system
    assert 'device/huawei/lya_ack_mali/sepolicy/vendor' not in base['BOARD_VENDOR_SEPOLICY_DIRS'].split()
    inputs = [DUMP, BASE_DUMP, Path(__file__).resolve(), ROOT / 'device/huawei/lya_ack/lineage_lya_ack_mali_gapps.mk',
              ROOT / 'device/huawei/lya_ack/lya_ack_graphics.mk',
              ROOT / 'device/huawei/lya_ack/lya_ack_mali.mk',
              ROOT / 'device/huawei/lya_ack/BoardConfig.mk',
              ROOT / 'patches/ack-graphics/008-avf-relay-mali-bringup.patch',
              ROOT / 'patches/ack-graphics/023-avf-relay-shared-ack-mali.patch']
    result = {'status': 'evaluated_mali_product_configuration_verified_not_image_built',
              'inputs': {str(p.relative_to(ROOT)): sha(p) for p in inputs},
              'system_properties': expected, 'product_relay_property': relay,
              'base_product_relay_property': relay + 'vsock://-1:2010',
              'vendor_image_size_bytes': 1115684864,
              'limitations': ['Property and module selection do not prove a complete bootable image.',
                              'Requires the experimental four-slot DSS kernel and staged Mesa artifacts.']}
    OUT.write_text(json.dumps(result, indent=2) + '\n')
    print('ACK_MALI_PRODUCT_CONFIGURATION_VERIFIED')


if __name__ == '__main__':
    main()
