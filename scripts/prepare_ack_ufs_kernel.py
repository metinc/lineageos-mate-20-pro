#!/usr/bin/env python3
"""Prepare an isolated pinned ACK checkout for UFS compile integration."""
import hashlib
import json
from pathlib import Path
import subprocess
import struct
from extract_ack_ufs_mphy_firmware import main as extract_firmware, OUTPUT as FW_DATA, SOURCE as FW_SOURCE
import tempfile

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'work/kernel-ack-6.18'
SOURCE=BASE/'ufs-kernel'
FILES=ROOT/'device/huawei/lya/ack/ufs'
MANIFEST=BASE/'ufs-port/kernel-inputs.json'


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    if subprocess.check_output(['git','-C',str(BASE/'common'),'status','--porcelain']):
        raise RuntimeError('Pristine common checkout has edits')
    # Kleaf checks every post fragment separately. Compose this profile first
    # so its two intentional overrides do not require disabling config checks.
    effective={}
    for name in ('lya_ufs_native.fragment','lya_ufs_android.fragment','lya_android_init.fragment'):
        for line in (FILES/name).read_text().splitlines():
            if line.startswith('CONFIG_'):
                key=line.split('=',1)[0]
            elif line.startswith('# CONFIG_') and line.endswith(' is not set'):
                key=line.split()[1]
            else:
                continue
            if key in effective and effective[key]!=line:
                assert key in ('CONFIG_CMDLINE','CONFIG_INITRAMFS_SOURCE'),key
            effective[key]=line
    (FILES/'lya_android_init_full.fragment').write_text(
        '# SPDX-License-Identifier: GPL-2.0-only\n'
        '# Generated from native, Android and init overlays by prepare_ack_ufs_kernel.py.\n'+
        '\n'.join(effective.values())+'\n')
    previous={'prepared_files':{}}
    if MANIFEST.exists():
        previous=json.loads(MANIFEST.read_text())
        for name,digest in previous['prepared_files'].items():
            if not (SOURCE/name).exists() or sha(SOURCE/name)!=digest:
                raise RuntimeError('Prepared UFS checkout changed: '+name)
    series=json.loads((ROOT/'patches/kernel-ack/series.json').read_text())
    pin=json.loads((ROOT/'config/kernel-ack.json').read_text())['commit']
    if series['base_commit']!=pin:
        raise RuntimeError('Series pin mismatch')
    if not SOURCE.exists():
        subprocess.run(['git','clone','--shared','--no-checkout',str(BASE/'common'),str(SOURCE)],check=True)
        subprocess.run(['git','-C',str(SOURCE),'checkout','--detach',pin],check=True)
    if subprocess.check_output(['git','-C',str(SOURCE),'rev-parse','HEAD'],text=True).strip()!=pin:
        raise RuntimeError('Unexpected UFS checkout revision')
    baseline={**series['expected_files'],**series['generated_files']}
    for name,digest in baseline.items():
        original=BASE/'lya-kernel'/name
        if sha(original)!=digest:
            raise RuntimeError('Existing reviewed source changed: '+name)
    # Reproducible exact file overlays; no pristine common file is changed.
    additions={}
    # Reuse the existing USB CCF nodes for UFS parents; keep the reviewed
    # USB-only checkout immutable and record these tracked overlays below.
    usb=ROOT/'device/huawei/lya/ack/usb'
    clock_inputs=[usb/name for name in ('lya-usb-gates.c','lya-usb-gates.h','lya-ufs-clock-core.h',
                                      'lya-cfc-clock-core.h','lya-usb-voltage.c',
                                      'lya-usb-voltage.h','lya-usb-voltage-core.h',
                                      'lya-modem-mailbox-owner.inc',
                                      'lya-ppll2-core.h','lya-dsi0-clocks-owner.inc','lya-dsi0-pctrl-owner.inc')]
    display=ROOT/'device/huawei/lya/ack/display'
    clock_inputs += [display/'lya-boe-pctrl.h', display/'lya-dsi-resources-core.h', display/'lya-dsi0-resources.h']
    additions['include/linux/lya-dsi0-resources.h']=(display/'lya-dsi0-resources.h').read_bytes()
    additions['drivers/soc/hisilicon/lya-usb-gates.c']=clock_inputs[0].read_bytes()
    additions['drivers/soc/hisilicon/lya-usb-gates.h']=clock_inputs[1].read_bytes()
    additions['include/linux/soc/hisilicon/lya-usb-gates.h']=clock_inputs[1].read_bytes()
    additions['drivers/soc/hisilicon/lya-ufs-clock-core.h']=clock_inputs[2].read_bytes()
    for p in clock_inputs[3:]:
        additions['drivers/soc/hisilicon/'+p.name]=p.read_bytes()
    additions['include/linux/soc/hisilicon/lya-usb-voltage.h']=(usb/'lya-usb-voltage.h').read_bytes()
    helper_inputs=[]
    for p in FILES.glob('*'):
        if p.suffix in {'.c','.h'} and '-test' not in p.name:
            helper_inputs.append(p)
            additions['drivers/ufs/host/'+p.name]=p.read_bytes()
    extract_firmware()
    words=struct.unpack('<6144H',FW_DATA.read_bytes())
    firmware=('/* Generated from the hash-pinned Huawei M-PHY source. */\n'
              'static const unsigned short lya_mphy_image[6144] = {\n'+
              ''.join('    '+','.join(f'0x{x:04x}' for x in words[i:i+12])+',\n'
                      for i in range(0,len(words),12))+'};\n')
    additions['drivers/ufs/host/lya-ufs-mphy-image.h']=firmware.encode()
    makefile=(BASE/'common/drivers/ufs/host/Makefile').read_bytes()
    makefile+=b'\nobj-$(CONFIG_HUAWEI_LYA_UFS_PREP) += lya-ufs-prep.o\nlya-ufs-prep-y := lya-ufs-sequence.o lya-ufs-mphy-fw.o lya-ufs-mphy-dme.o lya-ufs-mphy-ack.o lya-ufs-reset.o lya-ufs-soc-ack.o lya-ufs-pmic-ack.o lya-ufs-mphy-setup.o lya-ufs-link-ack.o lya-ufs-host-ack.o lya-ufs-vcc-ack.o\n'
    makefile+=b'obj-$(CONFIG_HUAWEI_LYA_UFS_NATIVE) += lya-ufs-platform.o\n'
    makefile+=b'obj-$(CONFIG_HUAWEI_LYA_UFS_PMIC_ADOPT) += lya-ufs-pmic-adopt.o\n'
    additions['drivers/ufs/host/Makefile']=makefile
    kconfig=(BASE/'common/drivers/ufs/host/Kconfig').read_bytes()
    kconfig+=b'\nconfig HUAWEI_LYA_UFS_PREP\n\tbool "LYA UFS preparatory helpers (no device registration)"\n\tdepends on ARM64 && SCSI_UFSHCD_PLATFORM && HUAWEI_LYA_USB_GATES && REGULATOR\n\thelp\n\t  Compile the experimental SoC and M-PHY helpers. No platform driver\n\t  or UFS DT node is registered by this option.\n'
    kconfig+=b'\nconfig HUAWEI_LYA_UFS_PMIC_ADOPT\n\tbool "LYA read-only USB/UFS supply adoption"\n\tdepends on ARM64 && OF && SPMI && REGULATOR\n\tselect REGMAP_SPMI\n'
    kconfig+=b'\nconfig HUAWEI_LYA_UFS_RESOURCE_STAGE\n\tbool "LYA shared supply runtime resource stage"\n\tdepends on HUAWEI_LYA_UFS_PMIC_ADOPT\n'
    kconfig+=b'\nconfig HUAWEI_LYA_UFS_NATIVE\n\tbool "LYA native experimental Kirin980 UFS driver"\n\tdepends on HUAWEI_LYA_UFS_PREP && HUAWEI_LYA_UFS_PMIC_ADOPT && SPMI\n\thelp\n\t  Register the cold-boot platform variant. Requires an explicitly opted-in\n\t  board node, exclusive supply and active PMIC; no runtime PM or HS yet.\n'
    kconfig+=b'\nconfig HUAWEI_LYA_UFS_NATIVE_STAGE\n\tbool "LYA native UFS with retained DRM trial"\n\tdepends on HUAWEI_LYA_UFS_NATIVE && DRM_LYA_BOOT_DISPLAY\n'
    additions['drivers/ufs/host/Kconfig']=kconfig
    dt_name='arch/arm64/boot/dts/hisilicon/kirin980-lya-ufs-resources.dts'
    additions[dt_name]=(FILES/'kirin980-lya-ufs-resources.dts').read_bytes()
    additions['arch/arm64/boot/dts/hisilicon/kirin980-lya-ufs-native.dts']=(FILES/'kirin980-lya-ufs-native.dts').read_bytes()
    dt_makefile='arch/arm64/boot/dts/hisilicon/Makefile'
    additions[dt_makefile]=(BASE/'lya-kernel'/dt_makefile).read_bytes()+b'\ndtb-$(CONFIG_HUAWEI_LYA_UFS_PMIC_ADOPT) += kirin980-lya-ufs-resources.dtb\ndtb-$(CONFIG_HUAWEI_LYA_UFS_NATIVE_STAGE) += kirin980-lya-ufs-native.dtb\n'
    arch_config='arch/arm64/Kconfig'
    arch_text=(BASE/'lya-kernel'/arch_config).read_text()
    marker='config BUILTIN_DTB_NAME\n\tstring\n'
    if arch_text.count(marker)!=1:
        raise RuntimeError('Unexpected built-in DT selection')
    additions[arch_config]=arch_text.replace(marker,marker+'\tdefault "hisilicon/kirin980-lya-ufs-resources" if HUAWEI_LYA_UFS_RESOURCE_STAGE\n').encode()
    # Built-in DT property backing must survive free_initmem(), for every
    # LYA profile built from this checkout. Preserve the reviewed USB tree.
    lifetime_patch=FILES/'0002-copy-built-in-device-tree.patch'
    setup_name='arch/arm64/kernel/setup.c'
    with tempfile.TemporaryDirectory(prefix='lya-dt-lifetime-') as tmp:
        dest=Path(tmp)/setup_name
        dest.parent.mkdir(parents=True)
        dest.write_bytes((BASE/'lya-kernel'/setup_name).read_bytes())
        subprocess.run(['git','apply',str(lifetime_patch)],cwd=tmp,check=True)
        additions[setup_name]=dest.read_bytes()
    regulator_patch=FILES/'0004-regulator-exclusive-status-error.patch'
    regulator_name='drivers/regulator/core.c'
    with tempfile.TemporaryDirectory(prefix='lya-regulator-core-') as tmp:
        dest=Path(tmp)/regulator_name;dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_bytes((BASE/'common'/regulator_name).read_bytes())
        subprocess.run(['git','apply',str(regulator_patch)],cwd=tmp,check=True)
        additions[regulator_name]=dest.read_bytes()
    allowed=set(baseline)|set(additions)|{'drivers/ufs/core/ufshcd.c','include/ufs/ufshcd.h'}
    # Migrate only the three previously manifested, unused misplaced copies.
    # Their hashes were checked above; never delete an unrecorded file.
    obsolete={f'drivers/clk/hisilicon/{name}' for name in
              ('lya-usb-gates.c','lya-usb-gates.h','lya-ufs-clock-core.h')}
    for name in obsolete & set(previous['prepared_files']):
        if name in allowed:
            raise RuntimeError('Obsolete overlay unexpectedly required: '+name)
        (SOURCE/name).unlink()
    changed=set(subprocess.check_output(['git','-C',str(SOURCE),'diff','--name-only'],text=True).splitlines())
    changed.update(subprocess.check_output(['git','-C',str(SOURCE),'ls-files','--others','--exclude-standard'],text=True).splitlines())
    if not changed<=allowed:
        raise RuntimeError('Unexpected UFS checkout edits: '+repr(changed-allowed))
    for name,digest in baseline.items():
        if name in additions:
            continue
        dest=SOURCE/name; original=BASE/'lya-kernel'/name
        if dest.exists() and sha(dest)!=digest:
            # Tracked stock files are copied only on the first preparation.
            if name in changed:
                raise RuntimeError('Modified reviewed baseline file: '+name)
        dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_bytes(original.read_bytes())
    for name,data in additions.items():
        dest=SOURCE/name
        # Tracked preparatory input updates must be reviewed in the parent repo.
        dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_bytes(data)
    core_patches=[FILES/name for name in
                  ('0001-pre-link-error-opt-in.patch','0003-hce-power-error-opt-in.patch')]
    # Deterministic application outside the parent Git tree: no silently
    # skipped git-format patch and no dependency on previous patch state.
    with tempfile.TemporaryDirectory(prefix='lya-ufs-core-') as tmp:
        staging=Path(tmp)
        core_names=('drivers/ufs/core/ufshcd.c','include/ufs/ufshcd.h')
        for name in core_names:
            dest=staging/name;dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_bytes((BASE/'common'/name).read_bytes())
        for patch in core_patches:
            subprocess.run(['git','apply',str(patch)],cwd=tmp,check=True)
        for name in core_names:
            (SOURCE/name).write_bytes((staging/name).read_bytes())
    target=BASE/'devices/huawei/lya/ufs'
    if not target.exists():
        target.symlink_to(FILES,target_is_directory=True)
    if target.resolve()!=FILES:
        raise RuntimeError('Unexpected target symlink')
    MANIFEST.parent.mkdir(parents=True,exist_ok=True)
    manifest={'ack_commit':pin,'prepared_files':{name:sha(SOURCE/name) for name in sorted(allowed)},
              'parent_inputs':{str(p.relative_to(ROOT)):sha(p) for p in
              [ROOT/'patches/kernel-ack/series.json',*core_patches,lifetime_patch,regulator_patch,FILES/'BUILD.bazel',FILES/'lya_ufs_compile.fragment',FILES/'lya_ufs_resources.fragment',FILES/'kirin980-lya-ufs-resources.dts',FILES/'kirin980-lya-ufs-native.dts',FILES/'lya_ufs_native.fragment',FILES/'lya_ufs_android.fragment',FILES/'lya_android_init.fragment',FILES/'lya_android_init_full.fragment',
               ROOT/'device/huawei/lya/ack/lya_early_defconfig',Path(__file__),*clock_inputs,*sorted(helper_inputs),FW_SOURCE,ROOT/'scripts/extract_ack_ufs_mphy_firmware.py']}}
    MANIFEST.write_text(json.dumps(manifest,indent=2)+'\n')
    print('ACK_UFS_COMPILE_CHECKOUT_PREPARED',len(baseline),'reviewed files',len(additions),'UFS overlays')


if __name__=='__main__':
    main()
