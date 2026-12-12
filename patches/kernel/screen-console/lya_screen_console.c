/* SPDX-License-Identifier: GPL-2.0 */
/* Early text console for the pinned HWLYA/BOE command-mode framebuffer.
 * Dedicated fixmap slots survive early_ioremap_reset. Stop before Huawei
 * display initialization, and before any possible release of logo RAM.
 */
#include <linux/console.h>
#include <linux/init.h>
#include <linux/io.h>
#include <linux/kernel.h>
#include <linux/spinlock.h>
#include <linux/lya_screen_console.h>
#include <asm/fixmap.h>
#include "lya_screen_font.h"
#include "lya_screen_text.h"

#define LYA_LOGO_START 0x36500000UL
#define LYA_LOGO_END 0x3a400000UL
#define LYA_WIDTH 1440U
#define LYA_HEIGHT 3120U
#define LYA_STRIDE (LYA_WIDTH * 4U)
#define LYA_FRAME_SIZE (LYA_STRIDE * LYA_HEIGHT)
#define LYA_X 96U
#define LYA_TOP 336U
#define LYA_SCALE 3U
#define LYA_CELL_W 24U
#define LYA_CELL_H 48U
#define LYA_CHUNK_ROWS 16U

static DEFINE_RAW_SPINLOCK(lya_screen_lock);
static struct lya_text lya_text;
static void __iomem *lya_rdma, *lya_refresh;
static phys_addr_t lya_frame;
static bool lya_live, lya_registered;
/* Diagnostic-only latch: do not hand hardware away if output later stops. */
static bool lya_hold_display;

static bool lya_display_matches(void)
{
    u64 base = readl(lya_rdma + 0x60);
    return readl(lya_rdma + 0x1c) == 0x28 &&
        readl(lya_rdma + 0x64) == 360 &&
        !readl(lya_rdma) && !readl(lya_rdma + 4) &&
        readl(lya_rdma + 8) == 359 && readl(lya_rdma + 12) == 3119 &&
        readl(lya_rdma + 0xd4) == 0xf001 && !readl(lya_rdma + 0xd8) &&
        !(base & 15) && base >= LYA_LOGO_START &&
        base <= LYA_LOGO_END - LYA_FRAME_SIZE &&
        (!lya_frame || base == lya_frame);
}

/* All callers are serialized. No allocation, printk or early-ioremap calls. */
static u32 __iomem *lya_map_rows(unsigned int y, unsigned int rows,
                                unsigned int *pages)
{
    phys_addr_t address = lya_frame + (u64)y * LYA_STRIDE;
    unsigned int offset = address & ~PAGE_MASK;
    unsigned int i;
    *pages = DIV_ROUND_UP(offset + rows * LYA_STRIDE, PAGE_SIZE);
    if (y >= LYA_HEIGHT || rows > LYA_CHUNK_ROWS ||
        rows > LYA_HEIGHT - y || *pages > 32)
        return NULL;
    for (i = 0; i < *pages; i++)
        set_fixmap_io(FIX_LYA_SCREEN_BEGIN - i, (address & PAGE_MASK) + i * PAGE_SIZE);
    return (u32 __iomem *)(__fix_to_virt(FIX_LYA_SCREEN_BEGIN) + offset);
}

static void lya_unmap_rows(unsigned int pages)
{
    unsigned int i;
    dsb(sy);
    for (i = 0; i < pages; i++)
        clear_fixmap(FIX_LYA_SCREEN_BEGIN - i);
}

static void lya_flush_panel(void)
{
    dsb(sy);
    writel(readl(lya_refresh + 0x48) | 1, lya_refresh + 0x48);
    dsb(sy);
    writel(readl(lya_refresh + 0x24) | 1, lya_refresh + 0x24);
    dsb(sy);
}

static void lya_draw_text(unsigned int top, const char *s, unsigned int length,
                          u32 foreground, u32 background)
{
    unsigned int chunk, y, x, pages;
    for (chunk = 0; chunk < LYA_CELL_H; chunk += LYA_CHUNK_ROWS) {
        u32 __iomem *pixels = lya_map_rows(top + chunk, LYA_CHUNK_ROWS, &pages);
        if (!pixels) {
            lya_live = false;
            return;
        }
        for (y = 0; y < LYA_CHUNK_ROWS; y++) {
            unsigned int glyph_y = (chunk + y) / LYA_SCALE;
            for (x = 0; x < LYA_RENDER_COLS * LYA_CELL_W; x++) {
                unsigned int column = x / LYA_CELL_W;
                unsigned char ch = column < length ? s[column] : ' ';
                unsigned int bit = 7 - (x % LYA_CELL_W) / LYA_SCALE;
                if (ch < 32 || ch > 126)
                    ch = '?';
                __raw_writel((lya_screen_font[ch - 32][glyph_y] & (1U << bit)) ?
                             foreground : background,
                             pixels + y * LYA_WIDTH + LYA_X + x);
            }
        }
        lya_unmap_rows(pages);
    }
}

static void lya_draw_row(unsigned int row, const char *line,
                         unsigned int number, int latest)
{
    char text[LYA_RENDER_COLS];
    unsigned int i;
    if (!lya_live || row >= LYA_TEXT_ROWS)
        return;
    for (i = 5; i; i--) {
        text[i - 1] = '0' + number % 10;
        number /= 10;
    }
    text[5] = latest ? '>' : ' ';
    for (i = 0; i < LYA_TEXT_COLS; i++)
        text[i + 6] = line[i];
    lya_draw_text(LYA_TOP + row * LYA_CELL_H, text, sizeof(text),
                  latest ? 0xffffff00 : 0xffeeeeee,
                  latest ? 0xff101828 : 0xff000000);
}

static void lya_screen_write(struct console *console, const char *s, unsigned int n)
{
    unsigned long flags;
    if (!READ_ONCE(lya_live) || !raw_spin_trylock_irqsave(&lya_screen_lock, flags))
        return;
    if (!lya_display_matches()) {
        lya_live = false;
        goto out;
    }
    lya_text_feed(&lya_text, s, n, lya_draw_row);
    if (lya_live)
        lya_flush_panel();
out:
    raw_spin_unlock_irqrestore(&lya_screen_lock, flags);
}

static struct console lya_screen_console = {
    .name = "lyalcd",
    .write = lya_screen_write,
    .flags = CON_ENABLED | CON_PRINTBUFFER,
    .index = -1,
};

bool lya_screen_console_holds_display(void)
{
    return READ_ONCE(lya_hold_display);
}

void __init lya_screen_console_init(void)
{
    unsigned int row;
    BUILD_BUG_ON(PAGE_SIZE != 4096);
    BUILD_BUG_ON(LYA_X + LYA_RENDER_COLS * LYA_CELL_W > LYA_WIDTH);
    BUILD_BUG_ON(LYA_TOP + LYA_TEXT_ROWS * LYA_CELL_H > LYA_HEIGHT);
    if (lya_registered)
        return;
    set_fixmap_io(FIX_LYA_SCREEN_RDMA, 0xe8650000UL);
    set_fixmap_io(FIX_LYA_SCREEN_REFRESH, 0xe867d000UL);
    lya_rdma = (void __iomem *)__fix_to_virt(FIX_LYA_SCREEN_RDMA);
    lya_refresh = (void __iomem *)__fix_to_virt(FIX_LYA_SCREEN_REFRESH);
    if (!lya_display_matches()) {
        clear_fixmap(FIX_LYA_SCREEN_RDMA);
        clear_fixmap(FIX_LYA_SCREEN_REFRESH);
        pr_notice("LYA SCREEN: display guard rejected; text console disabled\n");
        return;
    }
    lya_frame = readl(lya_rdma + 0x60);
    lya_hold_display = true;
    lya_live = true;
    lya_text_init(&lya_text);
    lya_draw_text(96, "LYA EARLY KERNEL LOG", sizeof("LYA EARLY KERNEL LOG") - 1, 0xff00ffff, 0xff000000);
    lya_draw_text(144, "Yellow numbered row = newest; rows wrap", sizeof("Yellow numbered row = newest; rows wrap") - 1,
                  0xffffff00, 0xff000000);
    lya_draw_text(192, "DIAGNOSTIC: native display is held", sizeof("DIAGNOSTIC: native display is held") - 1,
                  0xffeeeeee, 0xff000000);
    for (row = 0; row < LYA_TEXT_ROWS; row++)
        lya_draw_text(LYA_TOP + row * LYA_CELL_H, "", 0, 0xffeeeeee, 0xff000000);
    lya_flush_panel();
    lya_registered = true;
    register_console(&lya_screen_console);
    pr_notice("LYA SCREEN: text console active before FDT scan\n");
}

void lya_screen_console_stop(void)
{
    unsigned long flags;
    if (!READ_ONCE(lya_registered))
        return;
    pr_notice("LYA SCREEN: stopping before Huawei display ownership\n");
    if (!xchg(&lya_registered, false))
        return;
    unregister_console(&lya_screen_console);
    raw_spin_lock_irqsave(&lya_screen_lock, flags);
    lya_live = false;
    clear_fixmap(FIX_LYA_SCREEN_RDMA);
    clear_fixmap(FIX_LYA_SCREEN_REFRESH);
    lya_rdma = lya_refresh = NULL;
    raw_spin_unlock_irqrestore(&lya_screen_lock, flags);
}
