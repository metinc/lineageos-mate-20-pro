# SPDX-License-Identifier: GPL-2.0-only
# Inputs are staged by a separate preparation step; no automatic installation.
export HI1102_MAKE_FLAG := 1
export HI110X_DRIVER_SRC_PATH := $(src)/hi1105
export CONFIG_HI110X_KERNEL_MODULES_BUILD_SUPPORT := no
export CONFIG_LYA_DISABLE_WIFI_CPUFREQ_LOCK := y
export CONFIG_LOW_LATENCY_SWITCHING_NOT_SUPPORT := y

subdir-ccflags-y += -DCONFIG_ARCH_KIRIN_PCIE -DCONFIG_HI110X_SDIO_STD_CARD_SUPPORT
subdir-ccflags-y += -DCONFIG_HI1102_PLAT_HW_CHR -DCONFIG_LYA_WIFI_SNAPSHOT_NVE
subdir-ccflags-y += -I$(src)/include -I$(src)/hi1105/compat-include
subdir-ccflags-y += -Wno-error=missing-prototypes
ccflags-y += -I$(srctree)/drivers/pci/controller/dwc

obj-y += lya-pcie-host.o lya-pcie-dwc.o lya-pcie-bringup.o
obj-y += lya-pcie-power.o lya-pcie-refclk.o lya-pcie-phy.o
obj-y += lya-pcie-clocks.o lya-wifi-gpio-clocks.o lya-wifi-32k-clock.o lya-wifi-nve.o
obj-y += lya-wifi-cpu-topology.o securec/ hi1105/platform/ hi1105/wifi/
obj-$(CONFIG_SERIAL_AMBA_PL011) += lya-bfgx-uart-clock.o
