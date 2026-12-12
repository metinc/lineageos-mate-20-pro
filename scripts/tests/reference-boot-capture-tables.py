"""Architectural 4-KiB table-walk oracle, independent of the GAS implementation.

Reads each descriptor only after checking that its entire table page lies
inside the measured Image allocation. No mock of the assembly is executed.
"""
MASK64 = (1 << 64)-1
ADDRESS_MASK = (1 << 48)-4096


def expected_extension(previous, captured, constants, image_lo, image_hi,
                       virtual_entry, read_memory):
    result = bytearray(previous)
    c = constants
    read_addresses = []

    def put(offset, value):
        result[offset:offset+8] = (value & MASK64).to_bytes(8, 'little')

    def chain(base, va, high):
        put(base+c['LYA_BCT_VA'], va)
        ttbr = captured['TTBR1' if high else 'TTBR0']
        put(base+c['LYA_BCT_TTBR'], ttbr)
        root_level = 0

        def finish(code, level=15):
            put(base+c['LYA_BCT_STATUS'], root_level*65536+level*256+c['LYA_BCT_'+code])

        if ttbr & 4094:
            finish('BAD_ALIGNMENT')
            return
        table = ttbr & ADDRESS_MASK
        put(base+c['LYA_BCT_ROOT_PA'], table)
        tcr = captured['TCR']
        if tcr & (1 << 59) or (tcr >> 32) & 7 > 5:
            finish('UNSUPPORTED_TCR')
            return
        if tcr & (1 << (23 if high else 7)):
            finish('WALK_DISABLED')
            return
        granule = (tcr >> (30 if high else 14)) & 3
        address_bits = 64-((tcr >> (16 if high else 0)) & 63)
        if granule != (2 if high else 0) or address_bits not in [39, 48]:
            finish('UNSUPPORTED_TCR')
            return
        root_level = 1 if address_bits == 39 else 0
        upper = va >> address_bits
        if upper != ((1 << (64-address_bits))-1 if high else 0):
            finish('NONCANONICAL')
            return
        for level in range(root_level, 4):
            if table % 4096:
                finish('BAD_ALIGNMENT', level)
                return
            if not image_lo <= table or table+4096 > image_hi:
                finish('OUT_OF_SPAN', level)
                return
            shift = 12+9*(3-level)
            descriptor_pa = table+8*((va >> shift) & 511)
            data = read_memory(descriptor_pa, 8)
            assert len(data) == 8
            descriptor = int.from_bytes(data, 'little')
            read_addresses.append(descriptor_pa)
            put(base+32+16*level, descriptor_pa)
            put(base+40+16*level, descriptor)
            kind = descriptor & 3
            if not kind & 1:
                finish('INVALID', level)
                return
            if level == 3:
                finish('PAGE' if kind == 3 else 'BAD_TYPE', level)
                return
            if kind == 1:
                finish('BAD_TYPE' if level == 0 else 'BLOCK', level)
                return
            if descriptor & ((3 << 48) | 4092):
                finish('UNSUPPORTED_DESC', level)
                return
            table = descriptor & ADDRESS_MASK
        raise AssertionError('A bounded architectural walk must terminate')

    put(c['LYA_BCT_SCHEMA'], c['LYA_BCT_VERSION'])
    put(c['LYA_BCT_IMAGE_LO'], image_lo)
    put(c['LYA_BCT_IMAGE_HI'], image_hi)
    put(c['LYA_BCT_COUNT'], 3)
    if captured['CURRENTEL'] != 4 or captured['SCTLR'] & 5:
        put(c['LYA_BCT_GLOBAL_STATUS'], c['LYA_BCT_BAD_CONTEXT'])
    elif not 0 <= image_lo < image_hi < 1 << 48:
        put(c['LYA_BCT_GLOBAL_STATUS'], c['LYA_BCT_BAD_IMAGE_SPAN'])
    else:
        put(c['LYA_BCT_GLOBAL_STATUS'], c['LYA_BCT_READY'])
        chain(c['LYA_BCT_MSR_CHAIN'], captured['MSR_ADDRESS'], False)
        chain(c['LYA_BCT_HIGH_CHAIN'], (virtual_entry+captured['X23']) & MASK64, True)
        chain(c['LYA_BCT_VBAR_CHAIN'], captured['VBAR'], bool(captured['VBAR'] >> 63))
    return bytes(result), read_addresses
