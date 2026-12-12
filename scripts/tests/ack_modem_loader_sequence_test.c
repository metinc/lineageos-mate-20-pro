#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef uint32_t u32;
enum { MODEM = 0, DSP = 1, MODEM_COLD_PATCH = 11, DSP_COLD_PATCH = 12,
       MODEM_CERT = 13, DSP_PATCH = 2, CCORE_PATCH = 0 };
static int load_proc_lock, held, opened, closed, dsp, dsp_ok, dt, modem, cert;
static int resets, nv, recorded = -1;
static const char *fault;
static int fails(const char *name) { return !strcmp(fault, name); }
static bool modem_fails(void) { return fails("modem") || fails("modem-and-metadata-write"); }
static void mutex_lock(int *lock) { (void)lock; assert(!held); held = 1; }
static void mutex_unlock(int *lock) { (void)lock; assert(held); held = 0; }
static int TEEK_init(void) { assert(held); opened = !fails("tee"); return opened ? 0 : -10; }
static void TEEK_uninit(void) { assert(held && opened && !closed); closed++; opened = 0; }
static int ccpu_reset(int image) { assert(opened && image == MODEM); resets++; return fails("reset") ? -11 : 0; }
static int bsp_nvm_mreset_load(void) { assert(opened && resets == 1); nv++; return fails("nv") ? -12 : 0; }
#define sec_print_err(...) ((void)0)
#define bsp_err(...) ((void)0)
#define printk(...) ((void)0)
#define KERN_INFO ""
#if TEST_COLD
static int g_cold_patch_info, metadata_reads, metadata_writes, dsp_patch, modem_patch;
static u32 bsp_get_slice_value(void) { assert(held); return 1; }
static int bsp_nvem_cold_patch_read(int *info)
{
    assert(opened && nv && !dsp);
    metadata_reads++;
    if (fails("metadata-read"))
        return -17;
    *info = 17;
    return 0;
}

static int bsp_nvem_cold_patch_write(int *info)
{
    assert(held && closed && *info == 17);
    metadata_writes++;
    return fails("metadata-write") || fails("modem-and-metadata-write") ? -18 : 0;
}
static void load_modem_cold_patch_image(int image)
{
    assert(opened && nv);
    if (image == DSP_COLD_PATCH) { assert(!dsp); dsp_patch++; }
    else { assert(image == MODEM_COLD_PATCH && dsp_ok); modem_patch++; }
}
static void update_modem_cold_patch_status(int patch)
{
    if (patch == DSP_PATCH) assert(dsp_ok);
    else assert(patch == CCORE_PATCH && modem && !modem_fails());
}
static void record_cold_patch_splicing_ret_val(int patch, int error)
{
    assert(error == -13 || error == -15); recorded = patch;
}
#endif
static int load_image(int image, int addr, int size)
{
    assert(held && opened && !addr && !size);
    if (image == DSP) {
        assert(!modem && !dt && !cert); dsp++;
        dsp_ok = !fails("dsp"); return dsp_ok ? 0 : -13;
    }
    assert(dsp_ok);
    if (image == MODEM_CERT) {
        assert(TEST_CERT && !modem && dt == TEST_DT); cert++;
        return fails("cert") ? -16 : 0;
    }
    assert(image == MODEM && dt == TEST_DT && cert == TEST_CERT);
    modem++; return modem_fails() ? -15 : 0;
}
#if TEST_DT
static int load_and_verify_dtb_data(void)
{
    assert(dsp_ok && !modem && !cert); dt++; return fails("dt") ? -14 : 0;
}
#endif
#include "loader-sequence.inc"

int main(int argc, char **argv)
{
    assert(argc == 2); fault = argv[1];
    int ret = bsp_load_modem_images();
    assert(!held && !opened);
    if (fails("tee")) assert(ret == -10 && !resets && !nv && !closed && !dsp);
    else {
        assert(resets == 1 && closed == 1);
        if (fails("reset")) assert(ret == -11 && !nv && !dsp);
        else {
            assert(nv == 1);
            if (fails("nv")) assert(ret == -12 && !dsp);
            else if (fails("metadata-read")) assert(TEST_COLD && ret == -17 && !dsp);
            else {
                assert(dsp == 1);
                if (fails("dsp")) {
                    assert(ret == -13 && !dt && !modem && !cert);
                    assert(recorded == (TEST_COLD ? DSP_PATCH : -1));
                } else if (fails("dt")) assert(TEST_DT && ret == -14 && dt == 1 && !modem && !cert);
                else {
                    assert(modem == 1 && dt == TEST_DT && cert == TEST_CERT);
                    assert(ret == (modem_fails() ? -15 : fails("metadata-write") ? -18 : 0));
                    assert(recorded == (TEST_COLD && modem_fails() ? CCORE_PATCH : -1));
                }
            }
        }
    }
#if TEST_COLD
    assert(metadata_reads == (!fails("tee") && !fails("reset") && !fails("nv")));
    assert(metadata_writes == (metadata_reads && !fails("metadata-read")));
    assert(dsp_patch == metadata_writes);
    if (modem) assert(modem_patch == 1);
#endif
    printf("%s passed\n", fault);
    return 0;
}
