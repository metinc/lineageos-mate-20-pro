"""Use the LYA userdata partition directly with the matched standalone handoff."""
import re

from ack_rmi_hwlock import replace_once


PLATFORM_RC = '/system/etc/init/hw/init.lya-ack-platform.rc'
PARTITIONS = {
    'system': ('sdd63', 3741319168),
    'vendor': ('sdd60', 361287680),
    'radio': ('sdd64', 226492416),
}
PARTITION_BYTES = {'system': 3741319168, 'vendor': 1115684864, 'radio': 2474639360}


def platform_rc(text):
    direct_mount = '    mount f2fs /dev/block/sdd67 /data nodev nosuid noatime nodiscard,background_gc=off'
    if direct_mount in text and '    wait /dev/block/sdd67 5' in text:
        return text
    text = replace_once(text, '    wait /dev/block/loop2 5', '    wait /dev/block/sdd67 5')
    return replace_once(
        text, '    mount ext4 /dev/block/loop2 /data nodev nosuid noatime',
        direct_mount,
    )


def adapt_runtime(source, system_name, vendor_name, radio_name):
    paths = dict(zip((system_name, vendor_name, radio_name), PARTITIONS.values()))
    for name in ('android-handoff.h', 'radio-extension-id.h'):
        path = source / name
        text = path.read_text()
        for image, (node, _) in paths.items():
            path_expr = r'"/(?:mnt/lya-a17-stage/)?unencrypted/lya-ack/' + re.escape(image) + '"'
            text = re.sub(r'detached \? ' + path_expr + r'\s*:\s*' + path_expr,
                          f'"/dev/{node}"', text)
            text = re.sub(path_expr, f'"/dev/{node}"', text)
        path.write_text(text)

    path = source / 'persistent-data.h'
    text = path.read_text()
    start = text.index(' ||\n        !handoff_read_equals("/sys/class/block/loop2/ro"')
    end = text.index(' return false;', start)
    if '/mnt/lya-a17-stage/unencrypted/lya-ack/userdata.img' not in text[start:end]:
        raise ValueError('Unexpected userdata guard')
    path.write_text(text[:start] + ')' + text[end:])


def mount_setup(text, system_name, vendor_name, radio_name):
    paths = dict(zip((system_name, vendor_name, radio_name),
                     ('system', 'vendor', 'radio')))
    anchor = '[ "$(tb cat /sys/module/lya_gpu_diag_gate/parameters/armed)" = Y ]\n'
    verification = ''
    for name, (node, _) in PARTITIONS.items():
        # The GPT partition can be larger than its ext4 payload.
        logical = 'product' if name == 'radio' else name
        verification += f'''case "$(tb sed -n 's/^PARTNAME=//p' /sys/class/block/{node}/uevent)" in
    {logical}|{logical}_a) ;;
    *) exit 1 ;;
esac
[ "$(tb blockdev --getsize64 /dev/{node})" = {PARTITION_BYTES[name]} ]
'''
    text = replace_once(text, anchor, anchor + verification)
    for image, name in paths.items():
        loop = {'system': 'loop0', 'vendor': 'loop1', 'radio': 'loop3'}[name]
        node, size = PARTITIONS[name]
        start = text.index(f'file="$stage/unencrypted/lya-ack/{image}"\n')
        end = text.index(f'tb losetup -r /dev/{loop} "$file"\n', start)
        end += len(f'tb losetup -r /dev/{loop} "$file"\n')
        text = text[:start] + f'tb losetup -r -S {size} /dev/{loop} /dev/{node}\n' + text[end:]
    text = replace_once(text,
                        f'= "$stage/unencrypted/lya-ack/{radio_name}" ]',
                        '= /dev/sdd64 ]')
    anchor = 'mounted_stage=1\n'
    text = replace_once(text, anchor, anchor + '''
[ "$(tb cat "$stage/unencrypted/lya-ack/.partition-storage-v1")" = LYA_ANDROID17_PARTITION_DATA ]
''')
    start = text.index('file="$stage/unencrypted/lya-ack/userdata.img"\n')
    end = text.index('trap - EXIT\n', start)
    return text[:start] + text[end:]
