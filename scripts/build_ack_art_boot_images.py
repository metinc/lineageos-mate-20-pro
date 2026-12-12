#!/usr/bin/env python3
"""Rebuild ART boot images for an installed LYA boot classpath."""
import argparse
import json
from pathlib import Path
import subprocess

from prepare_ack_speaker_boot import ANDROID, OUT, ROOT, sha

BOOT = OUT / 'soong/dexpreopt_arm64'
GROUPS = ('dex_bootjars', 'dex_mainlinejars')
FRAMEWORK = BOOT / 'dex_bootjars_input/framework.jar'
ARTIFACT_SUFFIXES = ('.art', '.oat', '.vdex')


def build(bootclasspath, framework, output):
    if not output.is_relative_to(ROOT / 'work'):
        raise ValueError('Store rebuilt ART images under work/')
    files = {}
    for row in bootclasspath.read_text().splitlines():
        expected, remote = row.split()
        if remote in files:
            raise ValueError(f'Duplicate boot classpath entry: {remote}')
        inputs = [BOOT / f'{group}_input' / Path(remote).name for group in GROUPS]
        source, = [path for path in inputs if (ANDROID / path).is_file()]
        if sha(framework if source == FRAMEWORK else ANDROID / source) != expected:
            raise ValueError(f'Boot classpath input changed: {remote}')
        files[remote] = expected
    expected_classpath = {
        row.removeprefix('--dex-location=')
        for group in GROUPS
        for row in (ANDROID / BOOT / group / 'android/system/framework/arm64/boot.invocation')
        .read_text().splitlines()
        if row.startswith('--dex-location=')
    }
    if set(files) != expected_classpath:
        raise ValueError('Captured boot classpath differs from the preopt classpath')

    output.mkdir()
    copied_framework = output / 'framework.jar'
    copied_framework.write_bytes(framework.read_bytes())
    artifacts = {}
    for arch in ('arm64', 'arm'):
        for group in GROUPS:
            source = ANDROID / BOOT / group / 'android/system/framework' / arch
            destination = output / group / arch
            symbols = destination / 'symbols'
            symbols.mkdir(parents=True)
            renamed = {'--image': destination, '--oat-file': destination,
                       '--write-invocation-to': destination, '--oat-symbols': symbols}
            command = []
            for arg in (source / 'boot.invocation').read_text().splitlines():
                # The output component name depends on the input JAR basename.
                arg = arg.replace(str(FRAMEWORK), str(copied_framework))
                key, equal, value = arg.partition('=')
                if equal and key in renamed:
                    arg = f'{key}={renamed[key] / Path(value).name}'
                elif key == '--boot-image':
                    arg = f'{key}={output / GROUPS[0] / "boot.art"}'
                command.append(arg)
            log = output / f'{group}-{arch}.log'
            with log.open('wb') as stream:
                subprocess.run([*command, '-j24'], cwd=ANDROID, stdout=stream,
                               stderr=subprocess.STDOUT, check=True)
            expected = {p.name for p in source.glob('boot*') if p.suffix in ARTIFACT_SUFFIXES}
            produced = {p.name for p in destination.glob('boot*')
                        if p.suffix in ARTIFACT_SUFFIXES}
            if not expected or expected != produced:
                raise ValueError(f'Unexpected rebuilt ART artifact set for {group} {arch}')
            for name in sorted(produced):
                artifact = destination / name
                system_path = f'/system/framework/{arch}/{name}'
                if system_path in artifacts:
                    raise ValueError(f'Duplicate ART artifact: {system_path}')
                artifacts[system_path] = {
                    'path': str(artifact.relative_to(output)), 'sha256': sha(artifact),
                }
    manifest = output / 'manifest.json'
    manifest.write_text(json.dumps({'boot_classpath': files, 'artifacts': artifacts}, indent=2) + '\n')
    return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bootclasspath', type=Path, help='SHA-256 inventory of installed boot-classpath JARs')
    parser.add_argument('framework', type=Path, help='The exact framework.jar from the running system')
    parser.add_argument('output', type=Path, help='Fresh output directory under work/')
    args = parser.parse_args()
    print(build(args.bootclasspath, args.framework, args.output.resolve()))
