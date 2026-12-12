/* Huawei Cadence engine logging adapter; failures remain visible. */
#ifndef LYA_SLIMBUS_DEBUG_H
#define LYA_SLIMBUS_DEBUG_H
#include <linux/printk.h>
#define slimbus_core_limit_err(...) pr_err_ratelimited("lya-slimbus: " __VA_ARGS__)
#endif
