#include <assert.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>
#define BUILD_BUG_ON(x) _Static_assert(!(x), "layout")
typedef struct { uint16_t map; } mcs;
typedef struct {
    uint16_t max, basic;
    uint32_t capabilities;
    mcs st_tx_max_mcs_map, st_rx_max_mcs_map;
    uint32_t bit_rx_highest_rate : 13, bit_tx_highest_rate : 13,
             extra : 4, reserved : 2;
    uint8_t en_vht_capable, width, seg0, seg1;
} mac_vht_hdl_stru;
typedef struct {
    mac_vht_hdl_stru st_vht_hdl;
    struct { uint8_t uc_chan_center_freq_seg2; } st_ht_hdl;
    uint8_t lut_index;
} dmac_ctx_add_user_stru;
#include "lya-hi1103-legacy-user.h"
int main(void)
{
    const uint16_t values[] = { 0, 1, 17, 0x1fff };
    for (unsigned int r = 0; r < 4; r++) {
        for (unsigned int t = 0; t < 4; t++) {
            dmac_ctx_add_user_stru wire;
            memset(&wire, 0xff, sizeof(wire));
            wire.st_vht_hdl.bit_rx_highest_rate = values[r];
            wire.st_vht_hdl.bit_tx_highest_rate = values[t];
            lya_hi1103_legacy_user(&wire);
            const uint8_t *v = (const uint8_t *)&wire.st_vht_hdl;
            assert(v[7] == 0x3f);
            assert((v[12] | v[13] << 8) == values[r]);
            assert((v[14] | v[15] << 8) == values[t]);
            assert(!wire.st_ht_hdl.uc_chan_center_freq_seg2 && !wire.lut_index);
            assert(v[8] == 0xff && v[11] == 0xff && v[16] == 0xff);
        }
    }
    return 0;
}
