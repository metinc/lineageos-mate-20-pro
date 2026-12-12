// SPDX-License-Identifier: GPL-2.0-only
/* HI1103 WLAN-only diagnostic power sequencing, based on Huawei 4.14. */
#include <linux/clk.h>
#include <linux/delay.h>
#include <linux/errno.h>
#include <linux/gpio/consumer.h>

#include "lya-hi1103-power.h"

/* All GPIOs must be exclusively held and configured as outputs by the host. */
static void hi1103_pulse(struct gpio_desc *gpio)
{
	gpiod_set_value_cansleep(gpio, 0);
	msleep(10);
	gpiod_set_value_cansleep(gpio, 1);
	msleep(20);
}

int lya_hi1103_chip_on(struct lya_hi1103_power *p)
{
	int ret;

	if (!p || !p->chip_enable || !p->wlan_enable || !p->bfg_enable ||
	    !p->host_wakeup || !p->clk32k || p->chip_on)
		return -EINVAL;
	ret = clk_prepare_enable(p->clk32k);
	if (ret)
		return ret;
	gpiod_set_value_cansleep(p->host_wakeup, 0);
	hi1103_pulse(p->chip_enable);
	p->chip_on = true;
	return 0;
}

int lya_hi1103_wlan_on(struct lya_hi1103_power *p)
{
	if (!p || !p->chip_on || p->wlan_on)
		return -EINVAL;
	gpiod_set_value_cansleep(p->host_wakeup, 0);
	hi1103_pulse(p->wlan_enable);
	gpiod_set_value_cansleep(p->host_wakeup, 1);
	p->wlan_on = true;
	return 0;
}

int lya_hi1103_bfg_on(struct lya_hi1103_power *p)
{
	if (!p || !p->chip_on || p->bfg_on)
		return -EINVAL;
	hi1103_pulse(p->bfg_enable);
	p->bfg_on = true;
	return 0;
}

void lya_hi1103_wlan_off(struct lya_hi1103_power *p)
{
	if (!p || !p->wlan_on)
		return;
	gpiod_set_value_cansleep(p->wlan_enable, 0);
	p->wlan_on = false;
}

void lya_hi1103_chip_off(struct lya_hi1103_power *p)
{
	if (!p || !p->chip_on)
		return;
	lya_hi1103_wlan_off(p);
	if (p->bfg_on) {
		gpiod_set_value_cansleep(p->bfg_enable, 0);
		p->bfg_on = false;
	}
	gpiod_set_value_cansleep(p->chip_enable, 0);
	gpiod_set_value_cansleep(p->host_wakeup, 0);
	clk_disable_unprepare(p->clk32k);
	p->chip_on = false;
}
