/* SPDX-License-Identifier: GPL-2.0 */
/* Pinned LYA boot diagnostic. Replaces the call to early_ioremap_init in
 * setup_arch, replays it first, then uses temporary Device mappings only.
 * Never invoke after normal memory/display initialization: logo RAM is freed.
 * External calls are linked directly to verified offsets in each kernel.
 */
typedef unsigned int u32;
typedef unsigned long u64;
typedef unsigned char u8;
extern void early_ioremap_init(void);
extern void *early_ioremap(u64 physical, u64 size);
extern void early_iounmap(void *address, u64 size);

#define PAGE 4096UL
#define LOGO 0x36500000UL
#define LOGO_END 0x3a400000UL
#define FRAME_SIZE (1440UL * 3120 * 4)
#define STRIDE (1440UL * 4)
#define CHUNK_SIZE (32UL * STRIDE)
#define READ(base, off) (*(volatile u32 *)((u8 *)(base) + (off)))

static void barrier(void)
{
    __asm__ volatile("dsb sy" ::: "memory");
}

static void record(void *log, char status)
{
    static const char text[] = "LYA_VISUAL_S4 status=X\n";
    READ(log, 0) = 0;
    READ(log, 4) = 0;
    READ(log, 8) = 0;
    for (unsigned i = 0; i < sizeof(text) - 1; i++)
        ((volatile u8 *)log)[12 + i] = i == 21 ? status : text[i];
    barrier();
    READ(log, 4) = sizeof(text) - 1;
    READ(log, 8) = sizeof(text) - 1;
    barrier();
    READ(log, 0) = 0x43474244;
    barrier();
}

void lya_mapped_checkpoint(void)
{
    void *log, *rdma = 0, *refresh = 0;
    void *chunks[4] = {0, 0, 0, 0};
    u64 base;
    unsigned mapped = 0;

    early_ioremap_init(); /* displaced original call, before any mapping */
    log = early_ioremap(0x2f860000UL, PAGE);
    if (!log)
        return;
    record(log, 'E');
    rdma = early_ioremap(0xe8650000UL, PAGE);
    if (!rdma)
        goto mapping_failed;
    base = READ(rdma, 0x60);
    if (READ(rdma, 0x1c) != 0x28 || READ(rdma, 0x64) != 360 ||
        READ(rdma, 0) || READ(rdma, 4) || READ(rdma, 8) != 359 ||
        READ(rdma, 12) != 3119 || READ(rdma, 0xd4) != 0xf001 ||
        READ(rdma, 0xd8) || (base & 15) || base < LOGO ||
        base > LOGO_END - FRAME_SIZE) {
        record(log, 'S');
        goto cleanup;
    }
    refresh = early_ioremap(0xe867d000UL, PAGE);
    if (!refresh)
        goto mapping_failed;
    /* Each allocation fits in a 256-KiB early-ioremap slot, including
     * page rounding. All seven slots are available immediately after init.
     * Obtain all mappings before writing any pixels, so allocation failure
     * cannot leave a partially modified rectangle.
     */
    for (; mapped < 4; mapped++) {
        chunks[mapped] = early_ioremap(base + (1024 + mapped * 32) * STRIDE,
                                      CHUNK_SIZE);
        if (!chunks[mapped])
            goto mapping_failed;
    }
    for (unsigned i = 0; i < 4; i++)
        for (unsigned y = 0; y < 32; y++)
            for (unsigned x = 160; x < 1280; x++)
                ((volatile u32 *)chunks[i])[y * 1440 + x] = 0xff00ffff;
    barrier();
    READ(refresh, 0x48) = READ(refresh, 0x48) | 1;
    barrier();
    READ(refresh, 0x24) = READ(refresh, 0x24) | 1;
    barrier();
    record(log, 'U');
    goto cleanup;

mapping_failed:
    record(log, 'F');
cleanup:
    while (mapped)
        early_iounmap(chunks[--mapped], CHUNK_SIZE);
    if (refresh)
        early_iounmap(refresh, PAGE);
    if (rdma)
        early_iounmap(rdma, PAGE);
    early_iounmap(log, PAGE);
}
