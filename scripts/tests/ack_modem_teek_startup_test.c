// SPDX-License-Identifier: GPL-2.0-only
#include <assert.h>
#include <errno.h>
#include <stdio.h>
#include <string.h>

struct device { int unused; };
static struct device client;
static const char node;
static const void *g_dev_node = &node;
static char trace[8];
static unsigned int steps;
static int startup_error, mailbox_error, irq_error;

#define tloge(...) ((void)0)

static void record(char step)
{
	assert(steps < sizeof(trace) - 1);
	trace[steps++] = step;
}

static int tc_ns_start_installed_exchange(void)
{
	record('S');
	return startup_error;
}

static int mailbox_mempool_init(void)
{
	record('M');
	return mailbox_error;
}

static int tz_spi_init(struct device *dev, const void *np)
{
	assert(dev == &client && np == &node);
	record('I');
	return irq_error;
}

static void init_cmd_monitor(void) { record('C'); }
static void mailbox_mempool_destroy(void) { record('Q'); }
static void lya_tc_exchange_stop(void) { record('X'); }

#include "client-startup.inc"

static void check_startup(int expected, const char *order)
{
	steps = 0;
	memset(trace, 0, sizeof(trace));
	assert(tc_teeos_init(&client) == expected);
	assert(strcmp(trace, order) == 0);
}

int main(void)
{
	startup_error = -ENODATA;
	check_startup(-ENODATA, "S");
	startup_error = 0;
	mailbox_error = -EIO;
	check_startup(-EIO, "SMX");
	mailbox_error = 0;
	irq_error = -EINVAL;
	check_startup(-EINVAL, "SMIQX");
	irq_error = 0;
	check_startup(0, "SMIC");
	puts("TRUSTEDCORE_CLIENT_STARTUP_ORDER_VERIFIED");
	return 0;
}
