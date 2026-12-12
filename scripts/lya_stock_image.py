"""Read selected images and files from Huawei stock firmware on the host."""

import re
import shutil
import struct
import subprocess
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from zipfile import ZipFile, is_zipfile

from huawei_vendor_erofs import HuaweiVendor, read_exact

APP_MAGIC = b'\x55\xaa\x5a\xa5'
SPARSE_MAGIC = b'\x3a\xff\x26\xed'
BLOCK_SIZE = 4096


def copy_bytes(stream, output, size):
    with output.open('xb') as target:
        while size:
            data = stream.read(min(size, 4 * 1024**2))
            if not data:
                raise ValueError(f'Truncated stock partition {output.name}')
            target.write(data)
            size -= len(data)


def update_entries(stream):
    size = stream.seek(0, 2)
    stream.seek(0)
    beginning = stream.read(BLOCK_SIZE)
    offset = beginning.find(APP_MAGIC)
    if offset < 0 or any(beginning[:offset]):
        raise ValueError('Missing UPDATE.APP header')
    while offset < size:
        header = read_exact(stream, offset, 92)
        if header[:4] != APP_MAGIC:
            raise ValueError(f'Unexpected UPDATE.APP header at {offset:#x}')
        length = struct.unpack_from('<I', header, 4)[0]
        payload_size = struct.unpack_from('<I', header, 24)[0]
        name = header[60:92].split(b'\0', 1)[0].decode('ascii').strip().lower()
        begin = offset + length
        if length < 92 or begin + payload_size > size or not re.fullmatch(r'[a-z0-9_]+', name):
            raise ValueError(f'Invalid UPDATE.APP record at {offset:#x}')
        yield name, begin, payload_size
        offset = (begin + payload_size + 3) & ~3


def named_members(archive, name):
    return [member for member in archive.infolist() if not member.is_dir()
            and PurePosixPath(member.filename).name.lower() == name.lower()]


def zip_member(archive, member, output):
    with archive.open(member) as stream:
        copy_bytes(stream, output, member.file_size)
    return output


@contextmanager
def update_archive(source, scratch):
    with source.open('rb') as stream:
        if stream.read(4) == APP_MAGIC or source.suffix.lower() == '.app':
            yield source
            return
    if not is_zipfile(source):
        yield None
        return
    with ZipFile(source) as archive:
        members = named_members(archive, 'UPDATE.APP')
        if len(members) == 1:
            yield zip_member(archive, members[0], scratch / 'UPDATE.APP')
            return
        bases = named_members(archive, 'update_full_base.zip')
        if not members and len(bases) == 1:
            nested = zip_member(archive, bases[0], scratch / 'base.zip')
            with ZipFile(nested) as base:
                members = named_members(base, 'UPDATE.APP')
                if len(members) == 1:
                    app = zip_member(base, members[0], scratch / 'UPDATE.APP')
                    nested.unlink()
                    yield app
                    return
        if members or bases:
            raise ValueError('Specify a stock base archive containing one UPDATE.APP')
        yield None


class StockImages:
    def __init__(self, source, scratch, *, legacy=False, dump='dump.erofs', fsck='fsck.erofs'):
        self.source = source
        self.scratch = scratch
        self.legacy = legacy
        self.dump = dump
        self.fsck = fsck
        self.images = {}
        self.filesystems = {}
        self.scratch.mkdir()

    def load(self, partitions):
        if self.source.is_dir():
            for name in partitions | {'super'}:
                path = self.source / f'{name}.img'
                if path.is_file():
                    self.images[name] = path
            return
        with update_archive(self.source, self.scratch) as app:
            if app is not None:
                super_parts = []
                with app.open('rb') as stream:
                    for name, offset, size in update_entries(stream):
                        if name not in partitions | {'super'}:
                            continue
                        if name == 'super':
                            output = self.scratch / f'super-{len(super_parts)}.img'
                            super_parts.append(output)
                        else:
                            output = self.scratch / f'{name}.img'
                            self.images[name] = output
                        stream.seek(offset)
                        copy_bytes(stream, output, size)
                if app != self.source:
                    app.unlink()
                if len(super_parts) == 1:
                    self.images['super'] = super_parts[0]
                elif super_parts:
                    self.images['super'] = self.merge_sparse_super(super_parts)
                return
        if is_zipfile(self.source):
            with ZipFile(self.source) as archive:
                for name in partitions | {'super'}:
                    entries = named_members(archive, f'{name}.img')
                    if len(entries) > 1:
                        raise ValueError(f'Duplicate {name}.img in the stock archive')
                    if entries:
                        self.images[name] = zip_member(archive, entries[0], self.scratch / f'{name}.img')
        elif self.source.name.lower() == 'super.img':
            self.images['super'] = self.source
        else:
            raise ValueError('Expected UPDATE.APP, a stock ZIP, super.img or a directory of stock images')

    def merge_sparse_super(self, parts):
        # Huawei splits the image into sparse overlays with identical logical geometry.
        geometries = set()
        for part in parts:
            with part.open('rb') as stream:
                header = read_exact(stream, 0, 20)
            if header[:4] != SPARSE_MAGIC:
                raise ValueError('Repeated super records must be Android sparse images')
            geometries.add(struct.unpack_from('<II', header, 12))
        if len(geometries) != 1:
            raise ValueError('Repeated sparse super records have different logical geometry')
        merged = self.scratch / 'super.raw.img'
        subprocess.run(['simg2img', *parts, merged], check=True)
        for part in parts:
            part.unlink()
        return merged

    def raw(self, partition):
        path = self.images.get(partition)
        if path is None and (self.source / partition).is_dir():
            return None
        if path is None and partition != 'super' and 'super' in self.images:
            directory = self.scratch / 'logical'
            directory.mkdir(exist_ok=True)
            super_image = self.raw('super')
            for name in (partition, f'{partition}_a'):
                result = subprocess.run(['lpunpack', '-p', name, super_image, directory],
                                        capture_output=True, text=True)
                candidate = directory / f'{name}.img'
                if result.returncode == 0 and candidate.is_file() and candidate.stat().st_size:
                    path = candidate
                    break
            if path is not None:
                self.images[partition] = path
        if path is None:
            return None
        with path.open('rb') as stream:
            sparse = stream.read(4) == SPARSE_MAGIC
        if sparse:
            raw = self.scratch / f'{partition}.raw.img'
            subprocess.run(['simg2img', path, raw], check=True)
            if path.parent == self.scratch:
                path.unlink()
            self.images[partition] = raw
            path = raw
        return path

    def read(self, partition, relative):
        parts = PurePosixPath(relative)
        if parts.is_absolute() or '..' in parts.parts or not parts.parts:
            raise ValueError(f'Invalid stock path {relative}')
        tree = self.source / partition
        if tree.is_dir():
            return read_tree_file(tree, parts)
        image = self.raw(partition)
        if image is None:
            return None
        if self.legacy:
            result = subprocess.run([self.dump, f'--path=/{parts}', image],
                                    capture_output=True, text=True)
            match = re.search(r'^NID:\s+(\d+)', result.stdout, re.M)
            if not match:
                if 'read inode failed' in result.stderr:
                    return None
                raise ValueError(f'Cannot inspect {partition}/{parts}: {result.stderr.strip()}')
            if 'regular file' not in result.stdout:
                return None
            with image.open('rb') as stream:
                return HuaweiVendor(stream).read_inode(int(match[1]))[0]
        if partition not in self.filesystems:
            tree = self.scratch / f'{partition}-files'
            with image.open('rb') as stream:
                filesystem = read_exact(stream, 1024, 1024)
            if filesystem[:4] == b'\xe2\xe1\xf5\xe0':
                subprocess.run([self.fsck, f'--extract={tree}', '--no-preserve', image], check=True)
            elif filesystem[56:58] == b'\x53\xef':
                tree.mkdir()
                subprocess.run(['debugfs', '-R', f'rdump / "{tree}"', image], check=True)
            else:
                raise ValueError(f'Unknown filesystem in {partition}')
            self.filesystems[partition] = tree
        return read_tree_file(self.filesystems[partition], parts)


def read_tree_file(tree, relative):
    path = tree.joinpath(*relative.parts)
    if path.is_file() and path.resolve().is_relative_to(tree.resolve()):
        return path.read_bytes()
    return None
