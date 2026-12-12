/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_BATTERY_ADC_CORE_H
#define LYA_BATTERY_ADC_CORE_H
#include "lya-usb-voltage-core.h"

/* Verified HiIPCV230 geometry and official Huawei ADC wire protocol.
 * Called under the EXISTING IPC owner's mutex, never a second MMIO mapping.
 * No generic mailbox/channel interface, PMCTRL writes or forced releases.
 */
#define LYA_ADC_TX (16U * 0x40)
#define LYA_ADC_RX 0U
#define LYA_ADC_SRC 0x00U
#define LYA_ADC_DSTATUS 0x0cU
#define LYA_ADC_MODE 0x10U
#define LYA_ADC_IMASK 0x14U
#define LYA_ADC_ICLR 0x18U
#define LYA_ADC_SEND 0x1cU
#define LYA_ADC_DATA 0x20U
#define LYA_ADC_SOURCE_STATE 0x20U
#define LYA_ADC_DEST_STATE 0x40U
#define LYA_ADC_STATE_MASK 0xf0U
#define LYA_ADC_REQUEST 0x000b020cU
#define LYA_ADC_REPLY 0x080b020cU
#define LYA_ADC_CHANNEL 10U
#define LYA_ADC_SYSTEM_H_CHANNEL 7U
#define LYA_ADC_TX_POLLS 300U
#define LYA_ADC_RX_POLLS 1500U
#define LYA_ADC_RELEASE_POLLS 50U

static inline bool lya_adc_board_ntc_channel(unsigned int channel)
{
	/* LYA's USB port, charger, system_h, RF board and infrared NTCs. */
	return channel == 3 || channel == 4 || channel == LYA_ADC_SYSTEM_H_CHANNEL ||
	       channel == 8 || channel == 12;
}

struct lya_adc_state {
	bool uncertain, reply_consumed;
	unsigned int pending_channel;
	u32 tx_mode, rx_mode, rx_header, rx_payload;
};

static inline u32 lya_adc_read_reg(const struct lya_uv_io *io, u32 base, u32 reg)
{
	return io->read(io->context, LYA_UV_IPC, base + reg);
}

static inline void lya_adc_write_reg(const struct lya_uv_io *io, u32 base, u32 reg, u32 value)
{
	io->write(io->context, LYA_UV_IPC, base + reg, value);
}

static inline bool lya_adc_is_idle(u32 mode)
{
	return (mode & LYA_ADC_STATE_MASK) == LYA_UV_IDLE;
}

static inline int lya_adc_release_tx(const struct lya_uv_io *io)
{
	if (lya_adc_read_reg(io, LYA_ADC_TX, LYA_ADC_SRC) != LYA_UV_AP)
		return -EBUSY;
	lya_adc_write_reg(io, LYA_ADC_TX, LYA_ADC_IMASK, ~0U);
	lya_adc_write_reg(io, LYA_ADC_TX, LYA_ADC_SRC, LYA_UV_AP);
	return lya_adc_is_idle(lya_adc_read_reg(io, LYA_ADC_TX, LYA_ADC_MODE)) ? 0 : -EIO;
}

static inline int lya_adc_decode(u32 header, u32 payload, unsigned int channel,
				int *value)
{
	if (header != LYA_ADC_REPLY || (payload & 0xff) != channel)
		return -EPROTO;
	if (payload & 0xff00)
		return -EIO;
	if ((payload >> 16) > 4095)
		return -ERANGE;
	*value = payload >> 16;
	return 0;
}

static inline int lya_adc_read_reply(const struct lya_uv_io *io,
				     struct lya_adc_state *state)
{
	if (lya_adc_read_reg(io, LYA_ADC_RX, LYA_ADC_SRC) != LYA_UV_LPM3 ||
	    lya_adc_read_reg(io, LYA_ADC_RX, LYA_ADC_DSTATUS) != LYA_UV_AP)
		return -EBUSY;
	state->rx_header = lya_adc_read_reg(io, LYA_ADC_RX, LYA_ADC_DATA);
	state->rx_payload = lya_adc_read_reg(io, LYA_ADC_RX, LYA_ADC_DATA + 4);
	if (state->rx_header != LYA_ADC_REPLY ||
	    (state->rx_payload & 0xff) != state->pending_channel)
		return -EPROTO;
	return 0;
}

static inline void lya_adc_ack_reply(const struct lya_uv_io *io,
				     struct lya_adc_state *state)
{
	unsigned int i;
	u32 mode;

	/* Only acknowledge a reply whose routing and channel were checked. */
	for (i = 0; i < 8; i++)
		lya_adc_write_reg(io, LYA_ADC_RX, LYA_ADC_DATA + 4 * i, 0);
	lya_adc_write_reg(io, LYA_ADC_RX, LYA_ADC_ICLR, LYA_UV_AP);
	mode = lya_adc_read_reg(io, LYA_ADC_RX, LYA_ADC_MODE);
	if ((mode & LYA_ADC_DEST_STATE) && !(mode & 1))
		lya_adc_write_reg(io, LYA_ADC_RX, LYA_ADC_SEND, LYA_UV_AP);
	state->reply_consumed = true;
}

/* A delayed reply has no sequence number. Drain only the pending request's
 * proven response and never use its sample for a subsequent caller.
 */
static inline bool lya_adc_recover(const struct lya_uv_io *io,
				   struct lya_adc_state *state)
{
	state->tx_mode = lya_adc_read_reg(io, LYA_ADC_TX, LYA_ADC_MODE);
	if ((state->tx_mode & LYA_ADC_STATE_MASK) == LYA_UV_ACK) {
		if (lya_adc_release_tx(io))
			return false;
	} else if (!lya_adc_is_idle(state->tx_mode)) {
		return false;
	}
	state->rx_mode = lya_adc_read_reg(io, LYA_ADC_RX, LYA_ADC_MODE);
	if (!state->reply_consumed) {
		if ((state->rx_mode & LYA_ADC_STATE_MASK) != LYA_ADC_DEST_STATE ||
		    lya_adc_read_reply(io, state))
			return false;
		lya_adc_ack_reply(io, state);
		state->rx_mode = lya_adc_read_reg(io, LYA_ADC_RX, LYA_ADC_MODE);
	}
	if (!lya_adc_is_idle(state->rx_mode))
		return false;
	state->uncertain = false;
	return true;
}

static inline int lya_adc_transaction(const struct lya_uv_io *io,
				      struct lya_adc_state *state,
				      unsigned int channel, int *value)
{
	unsigned int i;
	int ret, decoded, sample;

	if (channel != LYA_ADC_CHANNEL && !lya_adc_board_ntc_channel(channel))
		return -EINVAL;
	if (state->uncertain && !lya_adc_recover(io, state))
		return -EIO;
	state->tx_mode = lya_adc_read_reg(io, LYA_ADC_TX, LYA_ADC_MODE);
	state->rx_mode = lya_adc_read_reg(io, LYA_ADC_RX, LYA_ADC_MODE);
	if (!lya_adc_is_idle(state->tx_mode) || !lya_adc_is_idle(state->rx_mode))
		return -EBUSY;
	for (i = 0; i < 3; i++) {
		io->write(io->context, LYA_UV_IPC, LYA_UV_IPC_LOCK, LYA_UV_IPC_KEY);
		if (!io->read(io->context, LYA_UV_IPC, LYA_UV_IPC_LOCK))
			break;
		io->delay(io->context, 10, 10);
	}
	if (i == 3)
		return -ETIMEDOUT;
	/* Recheck after unlocking the shared hardware block. */
	if (!lya_adc_is_idle(lya_adc_read_reg(io, LYA_ADC_TX, LYA_ADC_MODE)) ||
	    !lya_adc_is_idle(lya_adc_read_reg(io, LYA_ADC_RX, LYA_ADC_MODE)))
		return -EBUSY;
	lya_adc_write_reg(io, LYA_ADC_TX, LYA_ADC_SRC, LYA_UV_AP);
	if (lya_adc_read_reg(io, LYA_ADC_TX, LYA_ADC_SRC) != LYA_UV_AP)
		return -EBUSY;
	if (!lya_adc_is_idle(lya_adc_read_reg(io, LYA_ADC_RX, LYA_ADC_MODE))) {
		ret = lya_adc_release_tx(io);
		return ret ? ret : -EBUSY;
	}
	lya_adc_write_reg(io, LYA_ADC_TX, LYA_ADC_IMASK, ~0U);
	lya_adc_write_reg(io, LYA_ADC_TX, LYA_ADC_IMASK, ~LYA_UV_LPM3);
	lya_adc_write_reg(io, LYA_ADC_TX, 0x04, LYA_UV_LPM3);
	lya_adc_write_reg(io, LYA_ADC_TX, LYA_ADC_MODE, 1);
	lya_adc_write_reg(io, LYA_ADC_TX, LYA_ADC_DATA, LYA_ADC_REQUEST);
	lya_adc_write_reg(io, LYA_ADC_TX, LYA_ADC_DATA + 4, channel);
	state->pending_channel = channel;
	state->reply_consumed = false;
	state->rx_header = 0;
	state->rx_payload = 0;
	state->uncertain = true;
	lya_adc_write_reg(io, LYA_ADC_TX, LYA_ADC_SEND, LYA_UV_AP);
	for (i = 0; i < LYA_ADC_TX_POLLS; i++) {
		state->tx_mode = lya_adc_read_reg(io, LYA_ADC_TX, LYA_ADC_MODE);
		if ((state->tx_mode & LYA_ADC_STATE_MASK) == LYA_UV_ACK)
			break;
		if (lya_adc_is_idle(state->tx_mode))
			return -EIO;
		io->delay(io->context, 1000, 1500);
	}
	if (i == LYA_ADC_TX_POLLS)
		return -ETIMEDOUT;
	ret = lya_adc_release_tx(io);
	if (ret)
		return ret;
	for (i = 0; i < LYA_ADC_RX_POLLS; i++) {
		state->rx_mode = lya_adc_read_reg(io, LYA_ADC_RX, LYA_ADC_MODE);
		if ((state->rx_mode & LYA_ADC_STATE_MASK) == LYA_ADC_DEST_STATE)
			break;
		if (!lya_adc_is_idle(state->rx_mode) &&
		    ((state->rx_mode & LYA_ADC_STATE_MASK) != LYA_ADC_SOURCE_STATE ||
		     lya_adc_read_reg(io, LYA_ADC_RX, LYA_ADC_SRC) != LYA_UV_LPM3))
			return -EBUSY;
		io->delay(io->context, 1000, 1500);
	}
	if (i == LYA_ADC_RX_POLLS)
		return -ETIMEDOUT;
	ret = lya_adc_read_reply(io, state);
	if (ret)
		return ret; /* Preserve unrelated messages, including their IRQ. */
	decoded = lya_adc_decode(state->rx_header, state->rx_payload, channel, &sample);
	lya_adc_ack_reply(io, state);
	for (i = 0; i < LYA_ADC_RELEASE_POLLS; i++) {
		if (lya_adc_is_idle(lya_adc_read_reg(io, LYA_ADC_RX, LYA_ADC_MODE)))
			break;
		io->delay(io->context, 1000, 1500);
	}
	if (i == LYA_ADC_RELEASE_POLLS)
		return -ETIMEDOUT;
	state->uncertain = false;
	if (!decoded)
		*value = sample;
	return decoded;
}

static inline int lya_battery_adc_transaction(const struct lya_uv_io *io,
					       struct lya_adc_state *state, int *value)
{
	return lya_adc_transaction(io, state, LYA_ADC_CHANNEL, value);
}
#endif
