// SPDX-License-Identifier: GPL-2.0-only
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef uint8_t u8;
typedef uint32_t u32;
#define BIT(n) (1U << (n))
#define min_t(type, a, b) ((type)(a) < (type)(b) ? (type)(a) : (type)(b))
#define unlikely(value) (value)
#define dev_err(...) ((void)0)
#define I2C_M_RD 1
#define I2C_M_RECV_LEN BIT(10)
#define I2C_CLIENT_PEC BIT(2)
#define I2C_SMBUS_BLOCK_MAX 32
#define DW_IC_INTR_TX_ABRT BIT(0)
#define DW_IC_INTR_RX_FULL BIT(1)
#define DW_IC_INTR_TX_EMPTY BIT(2)
#define DW_IC_INTR_STOP_DET BIT(3)
#define DW_IC_INTR_MASTER_MASK 15
#define DW_IC_CON_RESTART_EN BIT(5)
#define DW_IC_DATA_CMD_DAT 0xff
#define DW_IC_ERR_TX_ABRT 1
#define STATUS_WRITE_IN_PROGRESS BIT(0)
#define STATUS_READ_IN_PROGRESS BIT(1)
#define STATUS_MASK 3
#define ACCESS_INTR_MASK BIT(0)

enum { DW_IC_RXFLR, DW_IC_TXFLR, DW_IC_RX_TL, DW_IC_DATA_CMD, DW_IC_CLR_STOP_DET };
struct device { const bool *of_node; };
struct i2c_msg { int addr, flags; u32 len; u8 *buf; };
struct dw_i2c_dev {
	struct device *dev;
	struct i2c_msg *msgs;
	void *map;
	unsigned int rx_fifo_depth, tx_fifo_depth, rx_outstanding, status, master_cfg;
	unsigned int tx_buf_len, rx_buf_len, flags, cmd_err, cmd_complete;
	int msgs_num, msg_write_idx, msg_read_idx, msg_err;
	u8 *tx_buf, *rx_buf;
};

static unsigned int rx_bytes, next_byte, threshold, mask, commands, stops, stop_clears;

static bool of_device_is_compatible(const bool *node, const char *compatible)
{
	assert(!strcmp(compatible, "huawei,lya-touch-i2c"));
	return *node;
}

static void regmap_read(void *map, unsigned int reg, unsigned int *value)
{
	(void)map;
	switch (reg) {
	case DW_IC_RXFLR: *value = rx_bytes; break;
	case DW_IC_TXFLR: *value = 0; break;
	case DW_IC_DATA_CMD: assert(rx_bytes); rx_bytes--; *value = next_byte++; break;
	case DW_IC_CLR_STOP_DET: stop_clears++; *value = 0; break;
	default: assert(false);
	}
}

static void regmap_write(void *map, unsigned int reg, unsigned int value)
{
	(void)map;
	if (reg == DW_IC_RX_TL) {
		threshold = value;
		return;
	}
	assert(reg == DW_IC_DATA_CMD);
	commands++;
	stops += !!(value & BIT(9));
}

static void __i2c_dw_write_intr_mask(struct dw_i2c_dev *dev, unsigned int value)
{
	(void)dev;
	mask = value;
}

static void __i2c_dw_read_intr_mask(struct dw_i2c_dev *dev, unsigned int *value)
{
	(void)dev;
	*value = mask;
}

static void complete(unsigned int *count) { ++*count; }

#include "master-functions.inc"

static struct dw_i2c_dev controller(struct device *device, struct i2c_msg *msg)
{
	rx_bytes = next_byte = mask = commands = stops = stop_clears = 0;
	return (struct dw_i2c_dev){
		.dev = device, .msgs = msg, .msgs_num = 1, .rx_fifo_depth = 16,
		.tx_fifo_depth = 16,
	};
}

int main(void)
{
	bool touch = true;
	struct device device = { .of_node = &touch };
	u8 data[32] = {0};
	struct i2c_msg msg = { .addr = 0x70, .flags = I2C_M_RD, .len = 24, .buf = data };
	struct dw_i2c_dev dev = controller(&device, &msg);

	i2c_dw_lya_touch_rx_fifo(&dev);
	assert(threshold == 15);
	dev.rx_fifo_depth = 8;
	i2c_dw_lya_touch_rx_fifo(&dev);
	assert(threshold == 7);
	msg.flags |= I2C_M_RECV_LEN;
	i2c_dw_lya_touch_rx_fifo(&dev);
	assert(threshold == 0);
	msg.flags = I2C_M_RD;

	/* A long read fills RX, pauses TX, resumes on RX_FULL and drains at STOP. */
	dev = controller(&device, &msg);
	i2c_dw_xfer_msg(&dev);
	assert(commands == 16 && !stops && !(mask & DW_IC_INTR_TX_EMPTY));
	rx_bytes = 16;
	i2c_dw_process_transfer(&dev, DW_IC_INTR_RX_FULL);
	assert(commands == 24 && stops == 1 && !dev.cmd_complete && !rx_bytes);
	rx_bytes = 8;
	i2c_dw_process_transfer(&dev, DW_IC_INTR_STOP_DET);
	assert(dev.cmd_complete == 1 && stop_clears == 1 && !dev.rx_outstanding);
	for (unsigned int i = 0; i < msg.len; i++)
		assert(data[i] == i);

	/* A short read can observe STOP before all receive data is visible. */
	msg.len = 2;
	dev = controller(&device, &msg);
	i2c_dw_xfer_msg(&dev);
	rx_bytes = 1;
	i2c_dw_process_transfer(&dev, DW_IC_INTR_STOP_DET);
	assert(!dev.cmd_complete && !stop_clears && dev.rx_outstanding == 1);
	rx_bytes = 1;
	i2c_dw_process_transfer(&dev, DW_IC_INTR_STOP_DET);
	assert(dev.cmd_complete == 1 && stop_clears == 1 && !dev.rx_outstanding);

	/* The SMBus length byte resumes transmission before the final STOP. */
	msg.flags = I2C_M_RD | I2C_M_RECV_LEN;
	msg.len = 1;
	dev = controller(&device, &msg);
	i2c_dw_xfer_msg(&dev);
	assert(commands == 1 && !stops && !(mask & DW_IC_INTR_TX_EMPTY));
	rx_bytes = 1;
	next_byte = 3;
	i2c_dw_process_transfer(&dev, DW_IC_INTR_RX_FULL);
	assert(msg.len == 4 && data[0] == 3 && (mask & DW_IC_INTR_TX_EMPTY));
	i2c_dw_process_transfer(&dev, DW_IC_INTR_TX_EMPTY);
	assert(commands == 4 && stops == 1);
	rx_bytes = 3;
	i2c_dw_process_transfer(&dev, DW_IC_INTR_STOP_DET);
	assert(dev.cmd_complete == 1 && stop_clears == 1 && !dev.rx_outstanding);

	dev = controller(&device, &msg);
	i2c_dw_xfer_msg(&dev);
	i2c_dw_process_transfer(&dev, DW_IC_INTR_TX_ABRT | DW_IC_INTR_STOP_DET);
	assert(dev.cmd_complete == 1 && !stop_clears && !mask && dev.cmd_err);

	/* Other controllers retain their mask and receive interrupt behavior. */
	touch = false;
	msg.len = 24;
	dev = controller(&device, &msg);
	i2c_dw_xfer_msg(&dev);
	assert(mask & DW_IC_INTR_TX_EMPTY);
	rx_bytes = 1;
	i2c_dw_process_transfer(&dev, DW_IC_INTR_STOP_DET);
	assert(rx_bytes == 1 && !dev.cmd_complete && !stop_clears);
	puts("LYA_I2C_FIFO_HOST_PASS");
	return 0;
}
