#include <assert.h>
#include <stdbool.h>
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef uint32_t u32;
typedef int32_t s32;
typedef int8_t s8;
enum SVC_SECBOOT_IMG_TYPE { MODEM, DSP, MODEM_COLD_PATCH = 11, DSP_COLD_PATCH, SOC_MAX = 18 };
#define CAS 0xff
#define U32_MAX UINT32_MAX
#define ARRAY_SIZE(array) (sizeof(array) / sizeof(*(array)))
#define min_t(type, a, b) ((type)(a) < (type)(b) ? (type)(a) : (type)(b))
struct image_type_name { enum SVC_SECBOOT_IMG_TYPE etype; u32 run_addr, ddr_size; };
#define LOADM_FILE_NAME_LEN 256
#define VRL_SIZE 4
#define SECBOOT_BUFLEN 16
#define SEC_OK 0
static unsigned char buffer[SECBOOT_BUFLEN];
static unsigned char *SECBOOT_BUFFER = buffer;
static u32 g_images_size[SOC_MAX];
static const struct image_type_name modem_images_vendor[] = {
    { DSP, 0x29b00000, 64 }, { CAS, 0, 0 }, { SOC_MAX, 0, 0 },
};
#ifdef CONFIG_COLD_PATCH
#define DDR_MCORE_SIZE 256
enum { CCORE_PATCH, DSP_PATCH };
#define PUT_PATCH 1
static struct {
    struct { int patch_status; } modem_patch_info[2];
} g_cold_patch_info;
#endif
static const char *fault;
static int vrl, data_calls, verify_calls, read_calls, transferred;
static u32 transfer_position;
static int fails(const char *name) { return !strcmp(fault, name); }
#define sec_print_info(...) ((void)0)
#define sec_print_err(...) ((void)0)
static int get_file_name(char *name, const struct image_type_name *p, bool *secure)
{
    assert(p->etype == DSP && p->run_addr == modem_images_vendor[0].run_addr);
    strcpy(name, "phy.bin"); *secure = !fails("unsigned"); return 0;
}
static int get_file_size(const char *name)
{
    assert(!strcmp(name, "phy.bin"));
    if (fails("empty")) return 0;
    if (fails("stat-error")) return -ENOENT;
    if (fails("oversize")) return 1000;
    return 37;
}
static int read_file(const char *name, unsigned int offset, unsigned int size, void *buffer)
{
    assert(!strcmp(name, "phy.bin") && buffer == (char *)SECBOOT_BUFFER);
    read_calls++;
    if (!offset && !fails("unsigned")) {
        assert(size == VRL_SIZE && !data_calls);
        if (fails("vrl-zero")) return 0;
        if (fails("vrl-short")) return size - 1;
        if (fails("vrl-error")) return -ENOENT;
    } else {
        assert(offset == (unsigned int)transferred + (fails("unsigned") ? 0 : VRL_SIZE));
        if (fails("data-zero")) return 0;
        if (fails("data-short")) return size - 1;
        if (fails("data-error")) return -ENOENT;
    }
    memset(buffer, 0, size); return size;
}
static int trans_vrl_to_os(enum SVC_SECBOOT_IMG_TYPE type, void *buffer, unsigned int size)
{
    assert(type == DSP && buffer == SECBOOT_BUFFER && size == VRL_SIZE);
    vrl++; return fails("vrl-transfer") ? -22 : 0;
}
static int trans_data_to_os(enum SVC_SECBOOT_IMG_TYPE type, u32 addr, void *buffer, u32 offset, u32 size)
{
    enum SVC_SECBOOT_IMG_TYPE expected = DSP;
    if (fails("cas"))
        expected = CAS;
    if (fails("cold-transfer"))
        expected = MODEM;
    assert(type == expected && addr == modem_images_vendor[0].run_addr);
    assert(buffer == SECBOOT_BUFFER);
    assert(offset == transfer_position + (u32)transferred && size <= SECBOOT_BUFLEN);
    data_calls++;
    if (fails("data-transfer")) return -23;
    transferred += size; return 0;
}
static int verify_soc_image(enum SVC_SECBOOT_IMG_TYPE type, u32 addr)
{
    assert(type == DSP && addr == modem_images_vendor[0].run_addr && data_calls == 3);
    assert(transferred == (fails("unsigned") ? 37 : 33));
    verify_calls++; return fails("verify") ? -24 : 0;
}
#include "loader-image.inc"

static int run_case(void)
{
    struct image_type_name selected;
    if (fails("override")) {
        assert(get_image(&selected, DSP, 0x10000000, 32) == 0);
        assert(selected.run_addr == 0x10000000 && selected.ddr_size == 32);
        assert(get_image(&selected, DSP, 0, 0) == 0);
        assert(selected.run_addr == modem_images_vendor[0].run_addr && selected.ddr_size == 64);
        assert(get_image(&selected, DSP, 0x10000000, 0) == -EINVAL);
        assert(get_image(&selected, DSP, U32_MAX, 2) == -EINVAL);
        assert(get_image(&selected, SOC_MAX, 0, 0) == -ENOENT);
        return 0;
    }
    if (fails("segments")) {
        assert(load_data_to_secos("phy.bin", 4, 0, &modem_images_vendor[0], true) == -EIO);
        assert(load_data_to_secos("phy.bin", U32_MAX - 1, 4, &modem_images_vendor[0], true) == -EFBIG);
        assert(!read_calls && !data_calls);
        return 0;
    }
    if (fails("no-buffer")) {
        SECBOOT_BUFFER = NULL;
        assert(load_image(DSP, 0, 0) == -ENOMEM && !read_calls);
        return 0;
    }
    if (fails("cas")) {
        assert(get_image(&selected, CAS, modem_images_vendor[0].run_addr, 64) == 0);
        assert(load_data_to_secos("phy.bin", VRL_SIZE, 33, &selected, true) == 0);
        assert(data_calls == 3 && transferred == 33);
        return 0;
    }
#ifdef CONFIG_COLD_PATCH
    if (fails("cold-transfer")) {
        selected = (struct image_type_name){ MODEM, modem_images_vendor[0].run_addr, 64 };
        g_cold_patch_info.modem_patch_info[CCORE_PATCH].patch_status = PUT_PATCH;
        g_images_size[MODEM_COLD_PATCH] = 16;
        transfer_position = 15;
        assert(load_data_to_secos("phy.bin", VRL_SIZE, 33, &selected, true) == 0);
        assert(data_calls == 3 && transferred == 33 && g_images_size[MODEM] == 33);
        return 0;
    }
    if (fails("cold-placement") || fails("cold-exact-fit") || fails("cold-overflow")) {
        u32 position = U32_MAX;
        selected = (struct image_type_name){ MODEM, 0x20000000, 64 };
        g_cold_patch_info.modem_patch_info[CCORE_PATCH].patch_status = PUT_PATCH;
        g_images_size[MODEM_COLD_PATCH] = 16;
        if (fails("cold-exact-fit"))
            assert(image_load_position(&selected, 48, &position) == 0 && position == 0);
        else if (fails("cold-overflow"))
            assert(image_load_position(&selected, 49, &position) == -EFBIG);
        else {
            assert(image_load_position(&selected, 32, &position) == 0 && position == 16);
            g_cold_patch_info.modem_patch_info[DSP_PATCH].patch_status = PUT_PATCH;
            g_images_size[DSP_COLD_PATCH] = 96;
            assert(image_load_position(&modem_images_vendor[0], 33, &position) == 0 && position == 127);
        }
        return 0;
    }
#endif
    int ret = load_image(DSP, 0, 0);
    if (fails("success") || fails("unsigned") || fails("verify")) {
        assert(ret == (fails("verify") ? -24 : 0) && verify_calls == 1);
        assert(vrl == !fails("unsigned"));
    } else {
        assert(ret < 0 && !verify_calls);
        if (fails("vrl-zero") || fails("vrl-short")) assert(ret == -EIO && !vrl && !data_calls);
        if (fails("data-zero") || fails("data-short")) assert(ret == -EIO && vrl == 1 && !data_calls);
        if (fails("empty")) assert(ret == -EIO && !data_calls);
        if (fails("vrl-error") || fails("data-error") || fails("stat-error")) assert(ret == -ENOENT);
        if (fails("vrl-transfer")) assert(ret == -22 && !data_calls);
        if (fails("data-transfer")) assert(ret == -23 && data_calls == 1);
        if (fails("oversize")) assert(ret == -ENOMEM && !data_calls);
    }
    assert(read_calls > 0);
    return 0;
}

int main(int argc, char **argv)
{
    assert(argc == 2);
    fault = argv[1];
    assert(run_case() == 0);
    printf("%s passed\n", fault);
    return 0;
}
