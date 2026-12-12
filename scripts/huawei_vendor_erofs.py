"""Read compact regular inodes from a legacy Huawei EROFS image."""
import ctypes
import ctypes.util
import struct

BLOCK = 4096


def read_exact(stream, offset, length):
    stream.seek(offset)
    data = stream.read(length)
    if len(data) != length:
        raise ValueError('Truncated EROFS image')
    return data


class HuaweiVendor:
    """Read compact regular inodes from the verified stock vendor backup."""

    def __init__(self, stream):
        self.stream = stream
        sb = read_exact(stream, 1024, 128)
        if (struct.unpack_from('<I', sb)[0] != 0xe0f5e1e2 or sb[12] != 12
                or struct.unpack_from('<I', sb, 8)[0]
                or struct.unpack_from('<I', sb, 80)[0]):
            raise ValueError('Expected featureless 4 KiB Huawei EROFS')
        self.blocks, self.meta = struct.unpack_from('<II', sb, 36)
        library = ctypes.util.find_library('lz4')
        if not library:
            raise RuntimeError('liblz4 is required')
        self.lib = ctypes.CDLL(library)
        self.decompress = self.lib.LZ4_decompress_safe_partial
        self.decompress.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int,
                                    ctypes.c_int, ctypes.c_int]
        self.decompress.restype = ctypes.c_int

    def read_inode(self, nid):
        pos = self.meta * BLOCK + nid * 32
        inode = read_exact(self.stream, pos, 32)
        fmt, xattrs, mode, _, size, _, pblk = struct.unpack_from('<HHHHIII', inode)
        if fmt not in (0, 2, 4) or mode & 0o170000 != 0o100000:
            raise ValueError(f'Unsupported regular inode {nid} layout {fmt}')
        xattr_size = 12 + 4 * (xattrs - 1) if xattrs else 0
        pos += 32 + xattr_size
        if fmt == 2:
            return self.read_compressed(pos, size, pblk)
        if fmt == 0:
            return read_exact(self.stream, pblk * BLOCK, size), None
        flat_size = ((size - 1) // BLOCK) * BLOCK if size else 0
        inline_size = size - flat_size
        if pos % BLOCK + inline_size > BLOCK:
            raise ValueError(f'Inode {nid} has inline data across a block boundary')
        flat = read_exact(self.stream, pblk * BLOCK, flat_size) if flat_size else b''
        return flat + read_exact(self.stream, pos, inline_size), None

    def read_compressed(self, pos, size, stored_blocks):
        index_offset = ((pos + 7) // 8) * 8 + 16
        count = (size + BLOCK - 1) // BLOCK
        raw = read_exact(self.stream, index_offset, count * 8)
        heads, by_lcn, samples = [], {}, []
        for lcn, (advise, offset, pblk) in enumerate(struct.iter_unpack('<HHI', raw)):
            plain = advise == 0 and offset < BLOCK
            if not plain and advise & 15 != 3:
                raise ValueError('Unexpected cluster type in Huawei VLE inode')
            back = offset // BLOCK | (((advise >> 4) & 15) << 4)
            low = offset % BLOCK
            if not back:
                if pblk >= self.blocks:
                    raise ValueError('Cluster points outside the filesystem')
                head = (lcn * BLOCK + low, pblk, plain)
                heads.append(head)
                by_lcn[lcn] = head
            else:
                head = by_lcn.get(lcn - back)
                if head != ((lcn - back) * BLOCK + low, pblk, False):
                    raise ValueError('Cluster does not refer to a matching head')
            if len(samples) < 8:
                samples.append({'lcn': lcn, 'advise': advise, 'clusterofs': offset,
                                'head_distance': back, 'tail_distance': advise >> 8,
                                'pblk': pblk})
        if len(heads) != stored_blocks or (size and (not heads or heads[0][0] != 0)):
            raise ValueError('Compressed extents do not cover the file')

        result = bytearray()
        ends = [head[0] for head in heads[1:]] + [size]
        for (start, pblk, plain), end in zip(heads, ends):
            length = end - start
            if not 0 < length <= 1024 * 1024:
                raise ValueError('Invalid Huawei VLE extent length')
            data = read_exact(self.stream, pblk * BLOCK, BLOCK)
            if plain:
                if length > BLOCK:
                    raise ValueError('Plain cluster exceeds one block')
                result.extend(data[:length])
                continue
            src, dst = ctypes.create_string_buffer(data), ctypes.create_string_buffer(length)
            if self.decompress(src, dst, BLOCK, length, length) != length:
                raise ValueError('Huawei VLE extent did not decompress to the expected length')
            result.extend(dst.raw)
        return bytes(result), (index_offset, count, heads, samples)
