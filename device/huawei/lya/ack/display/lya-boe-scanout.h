/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_BOE_SCANOUT_H
#define LYA_BOE_SCANOUT_H

/* Single advertised KMS mode. The DSI link, DSC and physical panel
 * retain their 1440 x 3120 timings in both builds. */
#ifndef LYA_BOE_FHD_SCANOUT
#define LYA_BOE_FHD_SCANOUT 0
#endif
#if LYA_BOE_FHD_SCANOUT
#define LYA_SCAN_WIDTH 1080U
#define LYA_SCAN_HEIGHT 2340U
#else
#define LYA_SCAN_WIDTH 1440U
#define LYA_SCAN_HEIGHT 3120U
#endif
#define LYA_SCAN_LAST_X (LYA_SCAN_WIDTH - 1U)
#define LYA_SCAN_LAST_Y (LYA_SCAN_HEIGHT - 1U)
#define LYA_SCAN_SIZE ((LYA_SCAN_LAST_Y << 16) | LYA_SCAN_LAST_X)
#define LYA_POST_INCREMENT ((LYA_SCAN_WIDTH << 16) / 1440U)

#endif
