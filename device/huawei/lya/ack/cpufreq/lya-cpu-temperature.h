/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_CPU_TEMPERATURE_H
#define LYA_CPU_TEMPERATURE_H
struct device;
struct device *devm_lya_cpu_temperature_get(struct device *consumer);
int lya_cpu_temperature_read(struct device *dev, unsigned int id, int *temp);
int lya_gpu_temperature_read(struct device *dev, int *temp);
#endif
