#!/usr/bin/env python3
"""Exercise real ext4 xattrs, symlinks, ownership and negative label checks."""
import argparse
import hashlib
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('binary', type=Path)
    args = parser.parse_args()
    binary = args.binary.resolve()
    with tempfile.TemporaryDirectory(prefix='ack-label-test-', dir=ROOT / 'work') as temp:
        work = Path(temp)
        tree = work / 'tree'
        (tree / 'system').mkdir(parents=True)
        (tree / 'system/file').write_bytes(b'preserve file content\n')
        (tree / 'system/link').symlink_to('/outside-image-must-not-be-followed')
        image = work / 'test.img'
        image.touch()
        with image.open('r+b') as stream:
            stream.truncate(16 * 1024 * 1024)
        subprocess.run(['mke2fs', '-q', '-F', '-t', 'ext4', '-d', str(tree), str(image)], check=True)
        cap = work / 'capability'
        cap.write_bytes(bytes.fromhex('0100000200040000000000000000000000000000'))
        commands = work / 'commands'
        commands.write_text('set_inode_field /system/file mode 0100751\n'
                            'set_inode_field /system/file uid 12345\n'
                            'set_inode_field /system/file gid 54321\n'
                            f'ea_set -f {cap} /system/file security.capability\n')
        subprocess.run(['debugfs', '-w', '-f', str(commands), str(image)], check=True, capture_output=True)
        contexts = work / 'contexts'
        contexts.write_text('/ u:object_r:rootfs:s0\n/lost\\+found u:object_r:rootfs:s0\n'
                            '/system(/.*)? u:object_r:system_file:s0\n'
                            '/system/link -l u:object_r:system_link:s0\n')
        def digest():
            with image.open('rb') as stream:
                return hashlib.file_digest(stream, 'sha256').hexdigest()
        def run(mode, fc=contexts):
            return subprocess.run([str(binary), mode, str(image), str(fc)], capture_output=True, text=True)
        before = digest()
        first = run('--check')
        assert first.returncode != 0 and 'label mismatch' in first.stderr
        assert digest() == before, 'Read-only rejection changed the image'
        applied = run('--apply')
        assert applied.returncode == 0, applied.stderr
        assert '\t100751\t12345\t54321\t/system/file\tu:object_r:system_file:s0\t' + cap.read_bytes().hex() in applied.stdout
        assert '\t/system/link\tu:object_r:system_link:s0\t' in applied.stdout
        after = digest()
        checked = run('--check')
        assert checked.returncode == 0 and 'changed=0' in checked.stderr, checked.stderr
        assert digest() == after
        assert applied.stdout == checked.stdout
        wrong = work / 'wrong-contexts'
        wrong.write_text(contexts.read_text().replace('system_file', 'wrong_type'))
        assert run('--check', wrong).returncode != 0
        missing = work / 'missing-contexts'
        missing.write_text('/ u:object_r:rootfs:s0\n')
        rejected = run('--check', missing)
        assert rejected.returncode != 0 and 'missing file context' in rejected.stderr
        assert digest() == after
        content = subprocess.run(['debugfs', '-R', 'cat /system/file', str(image)], capture_output=True, check=True)
        assert content.stdout == b'preserve file content\n'
        print('ACK_EXT4_LABEL_TESTS_PASSED: labels, symlink, content, mode, uid/gid, capability, read-only and negative cases')


if __name__ == '__main__':
    main()
