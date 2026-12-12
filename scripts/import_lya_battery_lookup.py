#!/usr/bin/env python3
"""Import only the pinned Huawei OCV lookup; no hardware or gauge state code."""
import hashlib
import json
from pathlib import Path
import re

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'work/reference/huawei-lya-harmony4'
SOURCE=BASE/'selected/Code_Opensource/kernel/drivers/power/hisi/coul/coul_private_interface.c'
NAMES=('is_between','linear_interpolate','interpolate_single_lut',
       'get_pc_idx','interpolate_ocv','calc_scalingfactor','interpolate_scalingfactor',
       'calc_pc_by_ocv_not_exceed_bound',
       'calc_pc_between_temps','calc_pc_by_ocv','interpolate_pc_high_precision','interpolate_pc')


def function(text,name):
    match=re.search(r'^(?:static\s+)?(?:int|void|bool)\s+'+name+r'\([^;]*?\)\s*\{',text,re.M)
    assert match,name
    depth=1;end=match.end()
    while depth:
        depth+=(text[end]=='{')-(text[end]=='}');end+=1
    return text[match.start():end]


PREAMBLE='''/* SPDX-License-Identifier: GPL-2.0-only */
/*
 * OCV interpolation adapted from Huawei coul_private_interface.c.
 * Copyright (c) Huawei Technologies Co., Ltd. 2020-2020. All rights reserved.
 * Import/provenance: scripts/import_lya_battery_lookup.py, pinned HarmonyOS4.
 * Adaptation: private names/types, removed logging, validated public wrapper.
 * No measurement, SOC smoothing, FCC learning or charging-control code.
 */
#ifndef LYA_BATTERY_LOOKUP_H
#define LYA_BATTERY_LOOKUP_H
#include <linux/errno.h>
#include <linux/minmax.h>
#include <linux/stddef.h>
#include <linux/types.h>

struct lya_battery_ocv_lut {
 int rows, cols;
 int temp[6];
 int percent[29];
 int ocv[29][6];
};

struct lya_battery_fcc_lut {
 int cols;
 int x[11], y[11];
};

struct lya_battery_sf_lut {
 int rows, cols;
 int row_entries[6], percent[29];
 int sf[29][6];
};

struct lya_battery_charge_estimate {
 int ocv_permille;
 int nominal_fcc_uah;
 int remaining_uah;
};

'''

WRAPPER='''
/* Validate before calling the inherited private helpers: bad/missing data
 * returns an error rather than their historical "100 percent" fallback.
 */
static inline int lya_battery_ocv_lut_valid(const struct lya_battery_ocv_lut *lut)
{
 int i,j;

 if (!lut || lut->rows < 2 || lut->rows > 29 || lut->cols < 2 || lut->cols > 6)
  return 0;
 if (lut->percent[0] != 100 || lut->percent[lut->rows-1] != 0)
  return 0;
 for (j=0;j<lut->cols;j++) {
  if (lut->temp[j] < -40 || lut->temp[j] > 125 ||
      (j && lut->temp[j] <= lut->temp[j-1]))
   return 0;
  for (i=0;i<lut->rows;i++) {
   if (lut->ocv[i][j] < 2500 || lut->ocv[i][j] > 5000 ||
       (i && lut->ocv[i][j] >= lut->ocv[i-1][j]))
    return 0;
  }
 }
 for (i=1;i<lut->rows;i++)
  if (lut->percent[i] < 0 || lut->percent[i] >= lut->percent[i-1])
   return 0;
 return 1;
}

/* Return per-mille charge at the SAVED OCV temperature, not terminal voltage.
 * Preserve Huawei's whole-Celsius and whole-millivolt lookup quantization.
 * This is an OCV-model lookup, not the final live/displayed battery capacity.
 */
static inline int lya_battery_ocv_permille(const struct lya_battery_ocv_lut *lut,
                                         int temperature_decic, int ocv_uv, int *pc)
{
 int value;

 if (!pc || !lya_battery_ocv_lut_valid(lut))
  return -EINVAL;
 if (temperature_decic < -400 || temperature_decic > 1250 ||
     ocv_uv < 2500000 || ocv_uv > 5000000)
  return -ERANGE;
 value=lya_lookup_interpolate_pc(lut,temperature_decic,ocv_uv/1000);
 if (value < 0 || value > 1000)
  return -ERANGE;
 *pc=value;
 return 0;
}

static inline int lya_battery_fcc_lut_valid(const struct lya_battery_fcc_lut *lut,
                                          int min_x, int max_x, int min_y, int max_y)
{
 int i;
 if (!lut || lut->cols < 2 || lut->cols > 11)
  return 0;
 for (i=0;i<lut->cols;i++)
  if (lut->x[i] < min_x || lut->x[i] > max_x ||
      lut->y[i] < min_y || lut->y[i] > max_y ||
      (i && lut->x[i] <= lut->x[i-1]))
   return 0;
 return 1;
}

/* Nominal temperature/age-adjusted FCC, before learned full/termination limits.
 * Cycle units match Huawei NV (hundredths of a full charge cycle).
 */
static inline int lya_battery_full_uah(const struct lya_battery_fcc_lut *temperature,
                                     const struct lya_battery_fcc_lut *age,
                                     int temperature_decic, int cycle_hundredths, int *uah)
{
 int fcc, scale;
 if (!uah || !lya_battery_fcc_lut_valid(temperature,-40,125,100,10000) ||
     !lya_battery_fcc_lut_valid(age,0,2000,1,100))
  return -EINVAL;
 if (temperature_decic < -400 || temperature_decic > 1250 ||
     cycle_hundredths < 0 || cycle_hundredths > 100000000)
  return -ERANGE;
 fcc=lya_lookup_interpolate_single_lut(temperature,temperature_decic/10);
 scale=lya_lookup_interpolate_single_lut(age,cycle_hundredths/100);
 *uah=(fcc*scale*1000)/100;
 return 0;
}

/* Current nominal FCC and saved-OCV temperature are deliberately separate.
 * Callers must establish that the saved OCV and counters share an anchor.
 * Output excludes unusable charge, learned termination limits and smoothing;
 * it must not be published directly as the Android display percentage.
 */
static inline int lya_battery_remaining_charge(const struct lya_battery_ocv_lut *ocv,
 const struct lya_battery_fcc_lut *temperature, const struct lya_battery_fcc_lut *age,
 int saved_temperature_decic, int saved_ocv_uv, int live_temperature_decic,
 int cycle_hundredths, int net_out_uah, struct lya_battery_charge_estimate *out)
{
 struct lya_battery_charge_estimate result;
 s64 remaining;
 int ret;

 if (!out)
  return -EINVAL;
 ret=lya_battery_ocv_permille(ocv,saved_temperature_decic,saved_ocv_uv,&result.ocv_permille);
 if (ret)
  return ret;
 ret=lya_battery_full_uah(temperature,age,live_temperature_decic,cycle_hundredths,
                          &result.nominal_fcc_uah);
 if (ret)
  return ret;
 /* Match Huawei calc_rm_chg_uah: divide nominal FCC before multiplying PC. */
 remaining=(s64)(result.nominal_fcc_uah/1000)*result.ocv_permille-net_out_uah;
 if (remaining < -2147483647LL-1 || remaining > 2147483647)
  return -ERANGE;
 result.remaining_uah=remaining;
 *out=result;
 return 0;
}

#endif
'''


def render():
    manifest=json.loads((BASE/'coul-selected-manifest.json').read_text())
    key=str(SOURCE.relative_to(BASE/'selected'))
    assert hashlib.sha256(SOURCE.read_bytes()).hexdigest()==manifest[key]['sha256']
    source=SOURCE.read_text();parts=[]
    for name in NAMES:
        text=function(source,name)
        text=re.sub(r'^(?:static\s+)?(int|void)\s+',r'static inline \1 ',text,count=1)
        text=re.sub(r'^[ \t]*coul_core_(?:info|err)\([^;]*;\n','',text,flags=re.M)
        text=text.replace('struct pc_temp_ocv_lut','struct lya_battery_ocv_lut')
        text=text.replace('struct single_row_lut','struct lya_battery_fcc_lut')
        text=text.replace('struct sf_lut','struct lya_battery_sf_lut')
        for old in NAMES:
            text=re.sub(r'\b'+old+r'\b','lya_lookup_'+old,text)
        for old,new in (('TENTH','10'),('PERCENT','100'),('PERMILLAGE','1000'),('SOC_FULL','100'),
                        ('DEFAULT_SCALING_FACTOR','100'),('PC_UPPER_LIMIT','1000'),('PC_LOWER_LIMIT','0')):
            text=re.sub(r'\b'+old+r'\b',new,text)
        parts.append(text)
    return PREAMBLE+'\n\n'.join(parts)+'\n'+WRAPPER


if __name__=='__main__':
    target=ROOT/'device/huawei/lya/ack/battery/lya-battery-lookup.h'
    target.write_text(render());print('PINNED_HUAWEI_OCV_LOOKUP_IMPORTED',target.relative_to(ROOT))
