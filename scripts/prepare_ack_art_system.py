"""Derive a guarded system image with matching ART boot artifacts."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from zipfile import ZipFile

from check_image import Ext4, debug_quote
from prepare_ack_radio_extension import TELEPHONY_EXTENSION_PATH, TELEPHONY_JAR_PATH
from prepare_ack_radio_system import BASE, BASE_SHA
from prepare_ack_radio_vendor import logged, read_label
from prepare_ack_speaker_boot import ANDROID, HOST, ROOT, digest_key, prepare_handoff, sha

ART_PATH = re.compile(r'/system/framework/(arm64|arm)/boot(?:-[\w.-]+)?\.(?:art|oat|vdex)')
LABEL = b'u:object_r:system_file:s0\0'
CODEC_MODULE = 'com.android.media.swcodec'
CODEC_NAME = CODEC_MODULE + '.apex'
CODEC_PATH = '/system/apex/' + CODEC_NAME
PROVIDER_PATH = '/system/priv-app/DownloadProvider/DownloadProvider.apk'
BASE_PROVIDER_SHA = '4532e5876bf2eb18ac8d4057e852046dae507e3f7fdc78d5fc49d16cf5d7c3f7'
BASE_CODEC_SHA = '97df25ca8d514cd3c1b587209e4a390d060102595964c253810604f104fa4edb'
CODEC_LIBS = tuple(f'{abi}/libsfplugin_ccodec_utils.so' for abi in ('lib', 'lib64'))


def codec_apex(original, built, out):
    if sha(original) != BASE_CODEC_SHA:
        raise ValueError('Unexpected base software codec APEX')
    bin_dir = HOST / 'bin'
    extract = [bin_dir / 'deapexer', '--debugfs_path', bin_dir / 'debugfs_static',
               '--fsckerofs_path', bin_dir / 'fsck.erofs', 'extract']
    identity = ('apex_manifest.pb', 'apex_pubkey')
    build_info = out / 'codec-build-info.pb'
    assets = out / 'codec-assets'
    assets.mkdir()
    with ZipFile(original) as base, ZipFile(built) as update:
        if any(base.read(name) != update.read(name) for name in identity):
            raise ValueError('Built software codec APEX identity differs from the base')
        build_info.write_bytes(base.read('apex_build_info.pb'))
        (assets / 'NOTICE.html.gz').write_bytes(base.read('assets/NOTICE.html.gz'))
    tree = out / 'codec-base'
    replacement = out / 'codec-built'
    logged([*extract, original, tree], out / 'codec-base.log')
    logged([*extract, built, replacement], out / 'codec-built.log')
    for lib in CODEC_LIBS:
        shutil.copyfile(replacement / lib, tree / lib)
    manifest = out / 'codec-manifest.pb'
    (tree / 'apex_manifest.pb').rename(manifest)
    key = ANDROID / 'frameworks/av/apex'
    unsigned = out / (CODEC_NAME + '.unsigned')
    signed = out / CODEC_NAME
    subprocess.run([
        bin_dir / 'apexer', '--manifest', manifest, '--build_info', build_info, '--include_build_info',
        '--payload_type', 'image', '--key', key / (CODEC_MODULE + '.pem'),
        '--pubkey', key / (CODEC_MODULE + '.avbpubkey'), '--assets_dir', assets,
        '--payload_fs_type', 'ext4', tree, unsigned,
    ], check=True, cwd=ANDROID, env=os.environ | {
        'APEXER_TOOL_PATH': f'{bin_dir}:{ANDROID}/prebuilts/sdk/tools/linux/bin',
    })
    java = ANDROID / 'prebuilts/jdk/jdk21/linux-x86/bin/java'
    logged([java, f'-Djava.library.path={HOST}/lib64', '-jar', HOST / 'framework/signapk.jar',
            '--disable-v1', '-a', '4096', '--align-file-size', key / (CODEC_MODULE + '.x509.pem'),
            key / (CODEC_MODULE + '.pk8'), unsigned, signed], out / 'codec-sign.log')
    certificates = []
    for apex in (original, signed):
        cert = subprocess.check_output([bin_dir / 'apksigner', 'verify', '--min-sdk-version',
                                        '31', '--print-certs', apex], text=True)
        certificates.append(re.findall(r'certificate SHA-256 digest: ([0-9a-f]{64})', cert))
    if len(certificates[0]) != 1 or certificates[0] != certificates[1]:
        raise ValueError('Repacked software codec APEX signing certificate differs')
    payload = out / 'codec-payload.img'
    with ZipFile(original) as base, ZipFile(signed) as update:
        if any(base.read(name) != update.read(name) for name in
               (*identity, 'AndroidManifest.xml', 'assets/NOTICE.html.gz')):
            raise ValueError('Repacked software codec APEX identity differs')
        payload.write_bytes(update.read('apex_payload.img'))
    logged([bin_dir / 'avbtool', 'verify_image', '--image', payload,
            '--key', key / (CODEC_MODULE + '.pem')], out / 'codec-avb.log')
    (tree / 'apex_manifest.pb').write_bytes(manifest.read_bytes())
    verified = out / 'codec-readback'
    logged([*extract, signed, verified], out / 'codec-readback.log')
    expected = {p.relative_to(tree): sha(p) for p in tree.rglob('*') if p.is_file()}
    actual = {p.relative_to(verified): sha(p) for p in verified.rglob('*') if p.is_file()}
    if expected != actual:
        raise ValueError('Repacked software codec APEX payload differs from the selected files')
    for temporary in (tree, replacement, verified, assets):
        shutil.rmtree(temporary)
    for temporary in (unsigned, payload, manifest, build_info, original):
        temporary.unlink()
    return signed


def verify_provider(original, update):
    if sha(original) != BASE_PROVIDER_SHA:
        raise ValueError('Unexpected base DownloadProvider')
    signers = []
    for path in (original, update):
        info = subprocess.check_output([HOST / 'bin/apksigner', 'verify', '--min-sdk-version',
                                        '35', '--print-certs', path], text=True)
        signers.append(re.findall(r'certificate SHA-256 digest: ([0-9a-f]{64})', info))
    if len(signers[0]) != 1 or signers[0] != signers[1]:
        raise ValueError('DownloadProvider signer differs from the base system')
    with ZipFile(original) as base, ZipFile(update) as patch:
        names = set(base.namelist())
        if (names != set(patch.namelist()) or len(patch.namelist()) != len(names) or
                'classes.dex' not in names or any(base.read(n) != patch.read(n)
                                                   for n in names - {'classes.dex'})):
            raise ValueError('DownloadProvider update must preserve the manifest and resources')


def prepare(vendor, handoff, mounts, radio_manifest, art_manifest, cache, built_codec_apex=None,
            *, reuse_system=None, download_provider=None):
    if not art_manifest.resolve().is_relative_to(ROOT / 'work'):
        raise ValueError('ART manifest must be under work/')
    radio = json.loads(radio_manifest.read_text())
    art = json.loads(art_manifest.read_text())
    if (radio['base_system_sha256'] != BASE_SHA or sha(BASE) != BASE_SHA or
            radio['files'][TELEPHONY_EXTENSION_PATH]['sha256'] !=
            art['boot_classpath'][TELEPHONY_JAR_PATH]):
        raise ValueError('ART boot classpath differs from the active system or telephony overlay')
    files = dict(art['artifacts'])
    if not files or any(not ART_PATH.fullmatch(path) for path in files):
        raise ValueError('ART manifest contains unsupported paths')
    entries = {}
    for path, entry in files.items():
        source = (art_manifest.parent / entry['path']).resolve()
        if (not source.is_relative_to(art_manifest.parent.resolve()) or
                source.name != Path(path).name or sha(source) != entry['sha256']):
            raise ValueError(f'ART artifact changed: {path}')
        entries[path] = source

    cache.mkdir(exist_ok=True)
    inputs = {name: sha(path) for name, path in (
        ('system', BASE), ('vendor', vendor), ('handoff', handoff), ('mounts', mounts),
        ('radio_manifest', radio_manifest), ('art_manifest', art_manifest),
        ('preparer', Path(__file__)),
        ('handoff_preparer', Path(__file__).with_name('prepare_ack_speaker_boot.py')),
    )}
    if built_codec_apex is not None:
        built_codec_apex = built_codec_apex.resolve()
        if (not built_codec_apex.is_relative_to(ROOT / 'work') or
                built_codec_apex.name != CODEC_NAME):
            raise ValueError(f'Built codec APEX must be a {CODEC_NAME} under work/')
        inputs['built_codec_apex'] = sha(built_codec_apex)
    if download_provider is not None:
        download_provider = download_provider.resolve()
        if not download_provider.is_relative_to(ROOT / 'work'):
            raise ValueError('Choose a locally built DownloadProvider under work/')
        inputs['download_provider'] = sha(download_provider)
    edit_reused_provider = False
    parent = str(handoff.resolve().relative_to(ROOT))
    if reuse_system is not None:
        reuse_system = reuse_system.resolve()
        if (not reuse_system.is_relative_to(cache.resolve()) or
                not re.fullmatch(r's-art-[a-f0-9]{12}\.img', reuse_system.name)):
            raise ValueError('Choose a previously verified ART system under the ART cache')
        previous = json.loads(reuse_system.with_name('manifest.json').read_text())
        content_keys = ('system', 'radio_manifest', 'art_manifest', 'built_codec_apex')
        if any(previous['inputs'].get(name) != inputs.get(name) for name in content_keys):
            raise ValueError('The prepared ART system uses different system, ART, radio or codec inputs')
        previous_provider = previous['inputs'].get('download_provider')
        if previous_provider and previous_provider != inputs.get('download_provider'):
            raise ValueError('The reused system has a different DownloadProvider')
        edit_reused_provider = download_provider is not None and not previous_provider
        inputs['reused_system'] = sha(reuse_system)
        if (inputs['reused_system'] != previous['files'].get(reuse_system.name) or
                reuse_system.stat().st_size != BASE.stat().st_size):
            raise ValueError('The prepared ART system has changed')
    key = digest_key([parent, *inputs.values()])
    result = cache / key
    reuse_unchanged = reuse_system is not None and not edit_reused_provider
    system_name = reuse_system.name if reuse_unchanged else f's-art-{key[:12]}.img'
    names = (system_name, 'art-handoff.cpio', 'mounts.sh')
    if not result.exists():
        if not reuse_unchanged and shutil.disk_usage(cache).free < BASE.stat().st_size:
            raise ValueError('Insufficient space to derive the ART system image')
        with tempfile.TemporaryDirectory(dir=cache) as scratch:
            out = Path(scratch) / key
            out.mkdir()
            image = out / names[0]
            original = Ext4(BASE, out)
            for path, expected in art['boot_classpath'].items():
                if path == TELEPHONY_JAR_PATH or not path.startswith('/system/'):
                    continue
                if sha(original.dump(path, out / 'readback')) != expected:
                    raise ValueError(f'System boot classpath differs at {path}')
            (out / 'readback').unlink()
            if built_codec_apex is not None:
                if reuse_system:
                    updated_codec = reuse_system.with_name(CODEC_NAME)
                else:
                    base_codec = original.dump(CODEC_PATH, out / 'codec-original.apex')
                    updated_codec = codec_apex(base_codec, built_codec_apex, out)
                entries[CODEC_PATH] = updated_codec
                files[CODEC_PATH] = {'sha256': sha(updated_codec)}
            if download_provider is not None:
                base_provider = original.dump(PROVIDER_PATH, out / 'base-download-provider.apk')
                verify_provider(base_provider, download_provider)
                if edit_reused_provider:
                    reused = Ext4(reuse_system, out)
                    if sha(reused.dump(PROVIDER_PATH, out / 'readback')) != BASE_PROVIDER_SHA:
                        raise ValueError('Unexpected DownloadProvider in reused ART system')
                entries[PROVIDER_PATH] = download_provider
                files[PROVIDER_PATH] = {'sha256': inputs['download_provider']}
            context = out / 'label'
            context.write_bytes(LABEL)
            commands = []
            checks = {}
            for path, source in entries.items():
                previous = original.stat(path)
                if (not previous or previous['mode'] != 0o644 or
                        read_label(original, path, out / 'label-readback') != LABEL):
                    raise ValueError(f'Unexpected base system artifact at {path}')
                if not reuse_system or (edit_reused_provider and path == PROVIDER_PATH):
                    commands.extend((
                        f'rm {path}', f'write {debug_quote(str(source))} {path}',
                        f'set_inode_field {path} mode 0100644',
                        f'ea_set -f {debug_quote(str(context))} {path} security.selinux',
                    ))
                if path == PROVIDER_PATH or source.name in ('boot.art', 'boot-telephony-common.oat', CODEC_NAME):
                    checks['/mnt/lya-a17-system' + path] = files[path]['sha256']
            if reuse_system and built_codec_apex is not None:
                (out / CODEC_NAME).hardlink_to(updated_codec)
            if reuse_unchanged:
                image.hardlink_to(reuse_system)
            else:
                logged(['cp', '--reflink=auto', '--sparse=always', reuse_system or BASE, image], out / 'copy.log')
                batch = out / 'edits'
                batch.write_text('\n'.join(commands) + '\n')
                logged(['debugfs', '-w', '-f', batch, image], out / 'debugfs.log')
            logged(['e2fsck', '-fn', image], out / 'e2fsck.log')
            updated = Ext4(image, out)
            for path, entry in files.items():
                if (sha(updated.dump(path, out / 'readback')) != entry['sha256'] or
                        updated.stat(path)['mode'] != 0o644 or
                        read_label(updated, path, out / 'label-readback') != LABEL):
                    raise ValueError(f'System image readback failed at {path}')
            (out / 'readback').unlink()
            cpio, script = prepare_handoff(out, vendor, vendor, handoff, mounts, checks, {},
                                           system=(BASE, image))
            cpio = cpio.rename(out / names[1])
            (out / 'manifest.json').write_text(json.dumps({
                'inputs': inputs, 'parent_handoff_path': parent,
                'files': {path.name: sha(path) for path in (image, cpio, script)},
            }, indent=2) + '\n')
            out.rename(result)
    report = json.loads((result / 'manifest.json').read_text())
    if (report['inputs'] != inputs or report['parent_handoff_path'] != parent or
            set(report['files']) != set(names) or
            any(sha(result / name) != expected for name, expected in report['files'].items())):
        raise ValueError('ART system and handoff readback mismatch')
    return tuple(result / name for name in names), report


def verify_art_handoff(handoff):
    manifest = json.loads(handoff.with_name('manifest.json').read_text())
    parent = (ROOT / manifest['parent_handoff_path']).resolve()
    if (not parent.is_relative_to(ROOT / 'work') or parent.name == handoff.name or
            sha(parent) != manifest['inputs']['handoff'] or
            sha(handoff) != manifest['files'][handoff.name]):
        raise ValueError('ART handoff does not match its preparation manifest')
    return parent
