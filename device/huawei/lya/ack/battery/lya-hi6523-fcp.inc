/* SPDX-License-Identifier: GPL-2.0-only */

#define HI6523_FCP_STATUS		0x20
#define HI6523_FCP_CONTROL		0x21
#define HI6523_FCP_COMMAND		0x24
#define HI6523_FCP_ADDRESS		0x27
#define HI6523_FCP_WRITE_DATA		0x28
#define HI6523_FCP_ISR1			0x39
#define HI6523_FCP_ISR2			0x3a
#define HI6523_FCP_DETECT		0x43
#define HI6523_FCP_ADAPTER_STATUS	0x45
#define HI6523_FCP_READ_DATA		0x47
#define HI6523_FCP_APPLE_DETECT		0xe1

#define HI6523_FCP_SLAVE_READY		(GENMASK(7, 6) | BIT(0))
#define HI6523_FCP_ENABLE		BIT(3)
#define HI6523_FCP_MASTER_RESET		BIT(2)
#define HI6523_FCP_SEND			BIT(0)
#define HI6523_FCP_DETECT_ENABLE	BIT(3)
#define HI6523_FCP_COMPARATOR_ENABLE	BIT(2)
#define HI6523_FCP_ADAPTER_DETECTED	BIT(0)
#define HI6523_FCP_APPLE_ENABLE		BIT(2)
#define HI6523_FCP_COMPLETE		BIT(7)
#define HI6523_FCP_ACK			BIT(6)
#define HI6523_FCP_NACK			BIT(4)
#define HI6523_FCP_CRC_PARITY_ERROR	BIT(3)
#define HI6523_FCP_RX_ERROR		(BIT(4) | BIT(3))
#define HI6523_FCP_READ_BYTE		0x0c
#define HI6523_FCP_WRITE_BYTE		0x0b

#define FCP_ADAPTER_VENDOR		0x04
#define FCP_ADAPTER_VOLTAGE_COUNT	0x21
#define FCP_ADAPTER_MAX_POWER		0x22
#define FCP_ADAPTER_OUTPUT_CONTROL	0x2b
#define FCP_ADAPTER_VOLTAGE_CONFIG	0x2c
#define FCP_ADAPTER_APPLY_VOLTAGE	BIT(0)
#define FCP_ADAPTER_FIRST_VOLTAGE	0x30
#define SCP_ADAPTER_TYPE0		0x7e
#define SCP_ADAPTER_TYPE1		0x80
#define SCP_ADAPTER_DIRECT_TYPE		0x81
#define SCP_ADAPTER_TYPE0_VALID		(BIT(7) | BIT(5) | BIT(4))
#define SCP_ADAPTER_LVC_DISABLED	BIT(2)
#define SCP_ADAPTER_SC			BIT(3)
#define SCP_ADAPTER_TYPE_B		BIT(4)
#define SCP_ADAPTER_MIN_VOUT		0x92
#define SCP_ADAPTER_MAX_IOUT_EXTEND	0x9c
#define SCP_ADAPTER_EXTEND_AT_MA		6000
#define SCP_ADAPTER_POWER_STATUS	0xa5
#define SCP_ADAPTER_POWER_DROP		BIT(0)
#define SCP_ADAPTER_DROP_DIVISOR		8
#define SCP_ADAPTER_VOUT_MSB		0xa8
#define SCP_ADAPTER_VOUT_SHORT		0xc8
#define SCP_ADAPTER_IOUT_SHORT		0xc9

struct lya_fcp_session {
	struct lya_hi6523_control_io io;
	int (*check_link)(void *context);
	void *link_context;
};

/* V200 dual-phase 9 V settings from both Huawei references. */
static const struct {
	u8 reg, mask, value;
} lya_fcp_profile[] = {
	{ 0xa0, GENMASK(4, 3), BIT(3) },
	{ 0x62, 0xff, 0x2c },
	{ 0x64, 0xff, 0x40 },
	{ 0x71, 0xff, 0x55 },
	{ 0x95, 0x07, 0x03 },
};

static int lya_fcp_read_local(struct lya_fcp_session *session, u8 reg, u8 *value)
{
	int ret = session->check_link(session->link_context);

	return ret ?: session->io.read(session->io.context, reg, value);
}

static int lya_fcp_wait(struct lya_fcp_session *session, u8 reg, u8 mask)
{
	int ret, poll;
	u8 value;

	poll = read_poll_timeout(lya_fcp_read_local, ret, ret || (value & mask) == mask,
				 100000, 2000000, false, session, reg, &value);
	return ret ?: poll;
}

static int lya_fcp_read_irq(struct lya_fcp_session *session)
{
	struct lya_hi6523 *charger = session->io.context;
	u8 irq[2];
	int ret = session->check_link(session->link_context);

	ret = ret ?: lya_charger_read_block(charger, HI6523_FCP_ISR1, irq, sizeof(irq));
	if (ret)
		return ret;
	if ((irq[0] & HI6523_FCP_CRC_PARITY_ERROR) || (irq[1] & HI6523_FCP_RX_ERROR))
		return -EBADMSG;
	if (irq[0] & HI6523_FCP_NACK)
		return -ENXIO;
	return (irq[0] & (HI6523_FCP_COMPLETE | HI6523_FCP_ACK)) ==
		(HI6523_FCP_COMPLETE | HI6523_FCP_ACK);
}

static int lya_fcp_adapter_transfer(struct lya_fcp_session *session, u8 address,
				   bool write, u8 *value)
{
	struct lya_hi6523_control_io *io = &session->io;
	u8 pending[2], control;
	int ret, poll;

	ret = session->check_link(session->link_context);
	ret = ret ?: lya_charger_read_block(io->context, HI6523_FCP_ISR1, pending,
					    sizeof(pending));
	if (ret)
		return ret;
	if (pending[0])
		ret = io->write(io->context, HI6523_FCP_ISR1, pending[0]);
	if (!ret && pending[1])
		ret = io->write(io->context, HI6523_FCP_ISR2, pending[1]);
	ret = ret ?: io->write(io->context, HI6523_FCP_COMMAND,
			       write ? HI6523_FCP_WRITE_BYTE : HI6523_FCP_READ_BYTE);
	ret = ret ?: io->write(io->context, HI6523_FCP_ADDRESS, address);
	if (!ret && write)
		ret = io->write(io->context, HI6523_FCP_WRITE_DATA, *value);
	ret = ret ?: lya_fcp_read_local(session, HI6523_FCP_CONTROL, &control);
	if (ret)
		return ret;
	if (!(control & HI6523_FCP_ENABLE))
		return -EPROTO;
	/* SEND is a strobe and IRQ1/2 are write-one-to-clear. */
	ret = io->write(io->context, HI6523_FCP_CONTROL, control | HI6523_FCP_SEND);
	if (ret)
		return ret;
	poll = read_poll_timeout(lya_fcp_read_irq, ret, ret, 12000, 120000, false, session);
	if (ret < 0 || poll)
		return ret < 0 ? ret : poll;
	return write ? 0 : lya_fcp_read_local(session, HI6523_FCP_READ_DATA, value);
}

static int lya_fcp_adapter_read(struct lya_fcp_session *session, u8 address, u8 *value)
{
	return lya_fcp_adapter_transfer(session, address, false, value);
}

static int lya_fcp_check_isolated(struct lya_fcp_session *session)
{
	u8 charge, hiz;
	int ret = lya_fcp_read_local(session, 0x90, &charge);

	ret = ret ?: lya_fcp_read_local(session, 0xa3, &hiz);
	if (ret)
		return ret;
	return (charge & BIT(5)) || !(hiz & BIT(0)) ? -EBUSY : 0;
}

#ifdef CONFIG_HUAWEI_LYA_SCP_AUTH
#include <linux/random.h>

#define SCP_AUTH_KEY_INDEX	0xce
#define SCP_AUTH_RELEASE	0xff
#define SCP_AUTH_FLAGS		0xcf
#define SCP_AUTH_ENABLED	BIT(7)
#define SCP_AUTH_COMPLETE	BIT(6)
#define SCP_AUTH_NONCE_HOST	0xa0
#define SCP_AUTH_NONCE_ADAPTER	0xa8
#define LYA_SCP_AUTH_KEY_SLOT	2

static int lya_scp_authenticate_adapter(struct lya_fcp_session *session,
				       const struct lya_fcp_capabilities *caps,
				       int *restore_error)
{
	u8 challenge[LYA_SCP_AUTH_LENGTH];
	u8 key = LYA_SCP_AUTH_KEY_SLOT, release = SCP_AUTH_RELEASE;
	u8 flags;
	unsigned int i;
	int ret, cleanup, vbus;

	if (!caps->scp_switch_capacitor)
		return -EOPNOTSUPP;
	if (!lya_scp_auth_available())
		return -ENOTCONN;
	ret = lya_fcp_check_isolated(session);
	if (ret)
		return ret;

	get_random_bytes(challenge, 8);
	ret = lya_fcp_adapter_transfer(session, SCP_AUTH_KEY_INDEX, true, &key);
	ret = ret ?: lya_fcp_adapter_read(session, SCP_AUTH_FLAGS, &flags);
	if (!ret && !(flags & SCP_AUTH_ENABLED))
		ret = -EOPNOTSUPP;
	for (i = 0; !ret && i < 8; i++)
		ret = lya_fcp_adapter_transfer(session, SCP_AUTH_NONCE_HOST + i, true, &challenge[i]);
	for (i = 0; !ret && i < 3; i++) {
		ret = lya_fcp_adapter_read(session, SCP_AUTH_FLAGS, &flags);
		if (ret || (flags & SCP_AUTH_COMPLETE))
			break;
	}
	if (!ret && (flags & (SCP_AUTH_ENABLED | SCP_AUTH_COMPLETE)) !=
	    (SCP_AUTH_ENABLED | SCP_AUTH_COMPLETE))
		ret = -ETIMEDOUT;
	for (i = 8; !ret && i < LYA_SCP_AUTH_LENGTH - 1; i++)
		ret = lya_fcp_adapter_read(session, SCP_AUTH_NONCE_ADAPTER + i - 8, &challenge[i]);
	challenge[LYA_SCP_AUTH_LENGTH - 1] = key;

	/* Return the adapter to its control bank even after a failed challenge. */
	cleanup = lya_fcp_adapter_transfer(session, SCP_AUTH_KEY_INDEX, true, &release);
	if (cleanup == -ENOLINK && session->check_link(session->link_context) == -ENOLINK)
		cleanup = 0;
	*restore_error = cleanup;
	ret = ret ?: cleanup;
	ret = ret ?: lya_scp_auth_verify(challenge);
	memzero_explicit(challenge, sizeof(challenge));
	ret = ret ?: session->check_link(session->link_context);
	if (session->check_link(session->link_context) == 0) {
		cleanup = lya_charger_vbus_mv(session->io.context, &vbus);
		if (cleanup || vbus > 5500)
			*restore_error = *restore_error ?: (cleanup ?: -EOVERFLOW);
	}
	return ret ?: *restore_error;
}
#endif

static int lya_scp_read_capabilities(struct lya_fcp_session *session,
				    struct lya_fcp_capabilities *caps)
{
	bool low_voltage = false, switch_capacitor = false;
	int ret;

	/* SCP and FCP share the detector. A FCP-only adapter can NACK these. */
	ret = lya_fcp_adapter_read(session, SCP_ADAPTER_TYPE0, &caps->scp_type0);
	if (ret && ret != -ENXIO && ret != -ETIMEDOUT)
		return ret;
	if (!ret && (caps->scp_type0 & SCP_ADAPTER_TYPE0_VALID)) {
		switch_capacitor = !!(caps->scp_type0 & SCP_ADAPTER_SC);
		low_voltage = !(caps->scp_type0 & SCP_ADAPTER_LVC_DISABLED);
	}
	if (!switch_capacitor && !low_voltage) {
		ret = lya_fcp_adapter_read(session, SCP_ADAPTER_TYPE1, &caps->scp_type1);
		if (!ret)
			low_voltage = !!(caps->scp_type1 & SCP_ADAPTER_TYPE_B);
		else if (ret != -ENXIO && ret != -ETIMEDOUT)
			return ret;
	}
	if (!switch_capacitor && !low_voltage)
		return 0;
	ret = lya_fcp_adapter_read(session, SCP_ADAPTER_DIRECT_TYPE, &caps->scp_direct_type);
	if (ret == -ENXIO || ret == -ETIMEDOUT)
		return 0;
	if (ret)
		return ret;
	if (caps->scp_direct_type == SCP_ADAPTER_TYPE_B) {
		caps->scp_switch_capacitor = switch_capacitor;
		caps->scp_low_voltage = low_voltage;
	}
	return 0;
}

static unsigned int lya_scp_decode_limit(u8 value)
{
	static const unsigned int scale[] = { 1, 10, 100, 1000 };

	return (value & GENMASK(5, 0)) * scale[value >> 6];
}

static int lya_scp_read_limits(struct lya_fcp_session *session, struct lya_scp_limits *result)
{
	struct lya_scp_limits limits;
	u8 raw[4], extend, status;
	unsigned int i, ratio;
	int ret;

	for (i = 0; i < ARRAY_SIZE(raw); i++) {
		ret = lya_fcp_adapter_read(session, SCP_ADAPTER_MIN_VOUT + i, &raw[i]);
		if (ret)
			return ret;
	}
	limits.min_mv = lya_scp_decode_limit(raw[0]);
	limits.max_mv = lya_scp_decode_limit(raw[1]);
	limits.min_ma = lya_scp_decode_limit(raw[2]);
	limits.max_ma = lya_scp_decode_limit(raw[3]);
	if (limits.max_ma >= SCP_ADAPTER_EXTEND_AT_MA) {
		ret = lya_fcp_adapter_read(session, SCP_ADAPTER_MAX_IOUT_EXTEND, &extend);
		if (!ret)
			limits.max_ma += extend * 10U;
		else if (ret != -ENXIO)
			return ret;
	}
	if (!limits.min_mv || limits.min_mv > limits.max_mv ||
	    !limits.max_ma || limits.min_ma > limits.max_ma)
		return -ERANGE;

	ret = lya_fcp_adapter_read(session, SCP_ADAPTER_POWER_STATUS, &status);
	if (ret)
		return ret;
	limits.usable_min_ma = limits.min_ma;
	limits.usable_max_ma = limits.max_ma;
	if (status & SCP_ADAPTER_POWER_DROP) {
		ratio = (status & GENMASK(3, 1)) >> 1;
		limits.usable_min_ma = limits.min_ma * ratio / SCP_ADAPTER_DROP_DIVISOR;
		limits.usable_max_ma = limits.max_ma * ratio / SCP_ADAPTER_DROP_DIVISOR;
		if (!limits.usable_max_ma)
			return -ERANGE;
	}
	*result = limits;
	return 0;
}

static int lya_scp_read_voltage(struct lya_fcp_session *session, bool sc, unsigned int *mv)
{
	u8 first, low, last;
	unsigned int i;
	int ret;

	if (!sc) {
		ret = lya_fcp_adapter_read(session, SCP_ADAPTER_VOUT_SHORT, &low);
		if (!ret)
			*mv = 3000U + low * 10U;
		return ret;
	}
	/* This Hi6523 transport reads one byte at a time. Reject a torn word. */
	for (i = 0; i < 3; i++) {
		ret = lya_fcp_adapter_read(session, SCP_ADAPTER_VOUT_MSB, &first);
		ret = ret ?: lya_fcp_adapter_read(session, SCP_ADAPTER_VOUT_MSB + 1, &low);
		ret = ret ?: lya_fcp_adapter_read(session, SCP_ADAPTER_VOUT_MSB, &last);
		if (ret)
			return ret;
		if (first == last) {
			*mv = first << 8 | low;
			return *mv ? 0 : -ENODATA;
		}
	}
	return -EAGAIN;
}

static void lya_scp_observe_adapter(struct lya_fcp_session *session,
				     struct lya_fcp_capabilities *caps)
{
	unsigned int mv;
	u8 ma;
	int ret;

	if (!caps->scp_switch_capacitor && !caps->scp_low_voltage)
		return;
	caps->scp_limits_error = lya_scp_read_limits(session, &caps->scp_limits);
	ret = lya_scp_read_voltage(session, caps->scp_switch_capacitor, &mv);
	ret = ret ?: lya_fcp_adapter_read(session, SCP_ADAPTER_IOUT_SHORT, &ma);
	caps->scp_output_error = ret;
	if (!ret) {
		caps->scp_output_mv = mv;
		caps->scp_output_ma = ma * 50U;
	}
}

static int lya_fcp_read_capabilities(struct lya_fcp_session *session,
				    struct lya_fcp_capabilities *caps)
{
	u8 count, voltage, power;
	unsigned int i;
	int ret;

	ret = lya_scp_read_capabilities(session, caps);
	if (ret)
		return ret;
	ret = lya_fcp_adapter_read(session, FCP_ADAPTER_VENDOR, &caps->vendor);
	if (ret)
		return ret == -ENXIO && (caps->scp_switch_capacitor || caps->scp_low_voltage) ? 0 : ret;
	ret = lya_fcp_adapter_read(session, FCP_ADAPTER_VOLTAGE_COUNT, &count);
	if (ret)
		return ret;
	if (count >= ARRAY_SIZE(caps->voltage_mv))
		return -EPROTO;
	for (i = 0; i <= count; i++) {
		ret = lya_fcp_adapter_read(session, FCP_ADAPTER_FIRST_VOLTAGE + i, &voltage);
		if (ret)
			return ret;
		if (voltage != 50 && voltage != 90 && voltage != 120)
			return -EPROTO;
		caps->voltage_mv[i] = voltage * 100;
	}
	ret = lya_fcp_adapter_read(session, FCP_ADAPTER_MAX_POWER, &power);
	if (ret)
		return ret;
	caps->fcp_max_power_mw = power * 500;
	return 0;
}

static int lya_fcp_set_voltage(struct lya_fcp_session *session, u8 voltage_code)
{
	u8 readback, apply = FCP_ADAPTER_APPLY_VOLTAGE;
	int ret;

	ret = lya_fcp_adapter_transfer(session, FCP_ADAPTER_VOLTAGE_CONFIG, true, &voltage_code);
	ret = ret ?: lya_fcp_adapter_read(session, FCP_ADAPTER_VOLTAGE_CONFIG, &readback);
	if (ret)
		return ret;
	if (readback != voltage_code)
		return -EIO;
	return lya_fcp_adapter_transfer(session, FCP_ADAPTER_OUTPUT_CONTROL, true, &apply);
}

static int lya_fcp_wait_voltage(struct lya_fcp_session *session, int target_mv, int tolerance_mv,
				int *measured)
{
	int sample, ret;

	for (int i = 0; i < 10; i++) {
		ret = session->check_link(session->link_context);
		if (ret)
			return ret;
		ret = lya_charger_vbus_mv(session->io.context, &sample);
		if (ret && ret != -ENODATA && ret != -ETIMEDOUT)
			return ret;
		if (!ret && abs(sample - target_mv) <= tolerance_mv) {
			ret = session->check_link(session->link_context);
			if (!ret)
				*measured = sample;
			return ret;
		}
		msleep(100);
	}
	return -ETIMEDOUT;
}

static int lya_fcp_reset_adapter(struct lya_fcp_session *session)
{
	u8 control;
	int ret;

	/* Stock uses a master reset pulse when returning the adapter to 5 V. */
	ret = session->check_link(session->link_context);
	ret = ret ?: lya_fcp_read_local(session, HI6523_FCP_CONTROL, &control);
	ret = ret ?: session->io.write(session->io.context, HI6523_FCP_CONTROL,
				      control | HI6523_FCP_ENABLE | HI6523_FCP_MASTER_RESET);
	if (ret)
		return ret;
	msleep(25);
	return 0;
}

static int lya_fcp_return_5v(struct lya_fcp_session *session, int *measured)
{
	int ret = lya_fcp_set_voltage(session, 50);

	if (ret == -ENOLINK)
		return ret;
	if (!ret) {
		ret = lya_fcp_wait_voltage(session, 5000, 500, measured);
		if (!ret || ret == -ENOLINK)
			return ret;
	}
	ret = lya_fcp_reset_adapter(session);
	return ret ?: lya_fcp_wait_voltage(session, 5000, 500, measured);
}

static int lya_fcp_restore_profile(struct lya_fcp_session *session,
				   const struct lya_fcp_contract *contract)
{
	int ret = 0, err;
	unsigned int i;

	for (i = 0; i < ARRAY_SIZE(lya_fcp_profile); i++) {
		err = lya_hi6523_control_bits(&session->io, lya_fcp_profile[i].reg,
					      lya_fcp_profile[i].mask,
					      contract->profile[i] & lya_fcp_profile[i].mask);
		ret = ret ?: err;
	}
	return ret;
}

static int lya_fcp_release_detector(struct lya_fcp_session *session, u8 apple)
{
	int ret, err;

	ret = lya_hi6523_control_bits(&session->io, HI6523_FCP_CONTROL,
				      HI6523_FCP_ENABLE | HI6523_FCP_MASTER_RESET | HI6523_FCP_SEND, 0);
	err = lya_hi6523_control_bits(&session->io, HI6523_FCP_DETECT,
				      HI6523_FCP_DETECT_ENABLE | HI6523_FCP_COMPARATOR_ENABLE, 0);
	ret = ret ?: err;
	err = lya_hi6523_control_bits(&session->io, HI6523_FCP_APPLE_DETECT,
				      HI6523_FCP_APPLE_ENABLE, apple & HI6523_FCP_APPLE_ENABLE);
	return ret ?: err;
}

static int lya_fcp_restore_5v(struct lya_fcp_session *session,
			     const struct lya_fcp_contract *contract, int *measured)
{
	int ret = lya_fcp_return_5v(session, measured);

	if (ret == -ENOLINK && session->check_link(session->link_context) == -ENOLINK)
		ret = 0;
	if (ret)
		return ret;
	return lya_fcp_restore_profile(session, contract);
}

static int lya_fcp_enter_9v(struct lya_fcp_session *session,
			   enum lya_fcp_mode mode, struct lya_fcp_capabilities *caps,
			   struct lya_fcp_contract *contract, int *restore_error)
{
	int ret;
	unsigned int i;

	static_assert(ARRAY_SIZE(lya_fcp_profile) == ARRAY_SIZE(contract->profile));
	if (caps->voltage_mv[0] != 5000 ||
	    (caps->voltage_mv[1] != 9000 && caps->voltage_mv[2] != 9000))
		return -EOPNOTSUPP;
	ret = lya_fcp_check_isolated(session);
	if (ret)
		return ret;
	for (i = 0; i < ARRAY_SIZE(lya_fcp_profile); i++) {
		ret = lya_fcp_read_local(session, lya_fcp_profile[i].reg, &contract->profile[i]);
		if (ret)
			return ret;
	}
	for (i = 0; i < ARRAY_SIZE(lya_fcp_profile); i++) {
		ret = session->check_link(session->link_context);
		ret = ret ?: lya_hi6523_control_bits(&session->io, lya_fcp_profile[i].reg,
						    lya_fcp_profile[i].mask, lya_fcp_profile[i].value);
		if (ret) {
			*restore_error = lya_fcp_restore_profile(session, contract);
			return ret;
		}
	}
	ret = lya_fcp_set_voltage(session, 90);
	ret = ret ?: lya_fcp_wait_voltage(session, 9000, 500, &caps->trial_9v_mv);
	if (!ret && mode == LYA_FCP_CHARGE) {
		contract->active = true;
		return 0;
	}
	*restore_error = lya_fcp_restore_5v(session, contract, &caps->trial_5v_mv);
	if (!ret && !caps->trial_5v_mv && !*restore_error)
		ret = -ENOLINK;
	return ret ?: *restore_error;
}

#ifdef CONFIG_HUAWEI_LYA_SCP_HARDWARE
#include <linux/gpio/consumer.h>
#include <linux/pinctrl/consumer.h>

#define SCP_ADAPTER_CONTROL		0xa0
#define SCP_ADAPTER_OUTPUT_ENABLE	BIT(7)
#define SCP_ADAPTER_OUTPUT_MODE		BIT(6)
#define SCP_ADAPTER_RESET		BIT(5)
#define SCP_ADAPTER_VOLTAGE_LIMIT	0xb0
#define SCP_ADAPTER_CURRENT_LIMIT	0xb2
#define SCP_ADAPTER_LVC_VOLTAGE		0xca
#define SCP_ADAPTER_LVC_CURRENT		0xcb

static int lya_scp_write_checked(struct lya_fcp_session *session, u8 address, u8 value)
{
	u8 readback;
	int ret;

	ret = lya_fcp_adapter_transfer(session, address, true, &value);
	ret = ret ?: lya_fcp_adapter_read(session, address, &readback);
	return ret ?: (readback == value ? 0 : -EIO);
}

static int lya_scp_write_limit(struct lya_fcp_session *session, u8 address, u16 value)
{
	int ret = lya_scp_write_checked(session, address, value >> 8);

	return ret ?: lya_scp_write_checked(session, address + 1, value & 0xff);
}

static int lya_scp_try_lvc_voltage(struct lya_fcp_session *session,
				   struct lya_fcp_capabilities *caps, int *restore_error)
{
	const unsigned int target_mv = 4700, limit_mv = 5000, limit_ma = 1000;
	struct lya_hi6523 *charger = session->io.context;
	struct lya_scp_limits *limits = &caps->scp_limits;
	u8 control;
	int ret, restore;

	if (!caps->scp_low_voltage)
		return -EOPNOTSUPP;
	ret = lya_fcp_check_isolated(session);
	ret = ret ?: lya_scp_check_inhibits(&charger->client->dev, NULL);
	if (ret)
		return ret;
	ret = lya_scp_read_limits(session, limits);
	caps->scp_limits_error = ret;
	if (ret)
		return ret;
	if (limits->min_mv > target_mv || limits->max_mv < limit_mv ||
	    limits->usable_min_ma > limit_ma || limits->usable_max_ma < limit_ma)
		return -ERANGE;
	ret = lya_fcp_adapter_read(session, SCP_ADAPTER_CONTROL, &control);
	if (ret)
		return ret;
	if (control & (SCP_ADAPTER_OUTPUT_MODE | SCP_ADAPTER_RESET))
		return -EBUSY;

	/* Follow the stock low-voltage initialization with both power paths off. */
	ret = lya_scp_write_checked(session, SCP_ADAPTER_CONTROL,
				    control | SCP_ADAPTER_OUTPUT_MODE | SCP_ADAPTER_OUTPUT_ENABLE);
	ret = ret ?: lya_scp_write_limit(session, SCP_ADAPTER_VOLTAGE_LIMIT, limit_mv);
	ret = ret ?: lya_scp_write_limit(session, SCP_ADAPTER_CURRENT_LIMIT, limit_ma);
	ret = ret ?: lya_scp_write_checked(session, SCP_ADAPTER_LVC_CURRENT, limit_ma / 50);
	ret = ret ?: lya_scp_write_checked(session, SCP_ADAPTER_LVC_VOLTAGE,
					   (target_mv - 3000) / 10);
	ret = ret ?: lya_fcp_wait_voltage(session, target_mv, 100, &caps->trial_lvc_mv);
	if (!ret && caps->trial_lvc_start_mv - caps->trial_lvc_mv < 150)
		ret = -ERANGE;
	if (!ret) {
		ret = lya_scp_read_voltage(session, false, &caps->trial_lvc_reported_mv);
		if (!ret && abs((int)caps->trial_lvc_reported_mv - (int)target_mv) > 100)
			ret = -ERANGE;
	}

	/* Exit SCP mode and reset the adapter as in EMUI 9. Verify real VBUS. */
	lya_scp_write_checked(session, SCP_ADAPTER_CONTROL, control);
	restore = lya_fcp_reset_adapter(session);
	restore = restore ?: lya_fcp_wait_voltage(session, 5000, 150, &caps->trial_5v_mv);
	if (restore == -ENOLINK && session->check_link(session->link_context) == -ENOLINK)
		return ret ?: restore;
	*restore_error = restore;
	return restore ?: ret;
}

static int lya_scp_verify_gpio(struct gpio_desc *gpio, int expected)
{
	int value = gpiod_get_value_cansleep(gpio);

	return value < 0 ? value : value == expected ? 0 : -EIO;
}

static int lya_scp_isolate_normal_path(struct lya_fcp_session *session,
				       struct lya_fcp_capabilities *caps, int *restore_error)
{
	struct lya_hi6523 *charger = session->io.context;
	struct device *dev = &charger->client->dev;
	struct gpio_desc *cutoff, *reverse;
	struct pinctrl *pins;
	int ret, restore, readback;

	caps->scp_load_switch.error = -ENODATA;
	ret = lya_fcp_check_isolated(session);
	ret = ret ?: lya_scp_check_inhibits(dev, &caps->scp_vac_before_mv);
	if (ret)
		return ret;
	ret = session->check_link(session->link_context);
	if (ret)
		return ret;
	caps->scp_load_switch.error = lya_scp_check_load_switch(dev, &caps->scp_load_switch,
							       restore_error);
	if (*restore_error)
		return *restore_error;
	pins = pinctrl_get_select(dev, "scp-isolation");
	if (IS_ERR(pins))
		return PTR_ERR(pins);
	cutoff = gpiod_get(dev, "normal-path-cutoff", GPIOD_ASIS);
	if (IS_ERR(cutoff)) {
		ret = PTR_ERR(cutoff);
		goto put_pins;
	}
	reverse = gpiod_get(dev, "reverse-path-enable", GPIOD_ASIS);
	if (IS_ERR(reverse)) {
		ret = PTR_ERR(reverse);
		goto put_cutoff;
	}

	ret = lya_scp_verify_gpio(cutoff, 0);
	ret = ret ?: lya_scp_verify_gpio(reverse, 0);
	ret = ret ?: session->check_link(session->link_context);
	if (ret)
		goto put_reverse;
	ret = gpiod_direction_output(cutoff, 1);
	ret = ret ?: lya_scp_verify_gpio(cutoff, 1);
	if (!ret) {
		usleep_range(20000, 25000);
		ret = lya_charger_vbus_mv(charger, &caps->normal_path_cutoff_mv);
		caps->scp_vac_cutoff_error = lya_scp_check_inhibits(dev,
								    &caps->scp_vac_cutoff_mv);
	}

	/* Reconnect the normal path even if VBUS vanished during the pulse. */
	restore = gpiod_direction_output(cutoff, 0);
	restore = restore ?: lya_scp_verify_gpio(cutoff, 0);
	if (!restore) {
		usleep_range(20000, 25000);
		readback = lya_charger_vbus_mv(charger, &caps->normal_path_restored_mv);
		caps->scp_vac_restored_error = lya_scp_check_inhibits(dev,
								      &caps->scp_vac_restored_mv);
		if (caps->normal_path_restored_mv > 5500)
			restore = -EOVERFLOW;
		ret = ret ?: readback;
	}
	*restore_error = restore;
	ret = restore ?: ret ?: caps->scp_vac_cutoff_error ?: caps->scp_vac_restored_error ?:
		session->check_link(session->link_context);
put_reverse:
	gpiod_put(reverse);
put_cutoff:
	gpiod_put(cutoff);
put_pins:
	pinctrl_put(pins);
	return ret;
}
#endif

int lya_battery_charger_fcp_probe(struct lya_hi6523 *charger,
				int (*check_link)(void *context), void *context,
				enum lya_fcp_mode mode, struct lya_fcp_capabilities *caps,
				struct lya_fcp_contract *contract,
				int *restore_error)
{
	struct lya_fcp_session session = {
		.io = { charger, lya_charger_control_read, lya_charger_control_write },
		.check_link = check_link,
		.link_context = context,
	};
	const u8 detector = HI6523_FCP_DETECT_ENABLE | HI6523_FCP_COMPARATOR_ENABLE;
	struct lya_fcp_contract trial = {};
	u8 control, detect, apple;
	int ret, err, vbus;

	*restore_error = 0;
	if (mode != LYA_FCP_CHARGE)
		contract = &trial;
	memset(caps, 0, sizeof(*caps));
	mutex_lock(&charger->mutex);
	ret = lya_charger_vbus_mv(charger, &vbus);
	ret = ret ?: lya_fcp_read_local(&session, HI6523_FCP_CONTROL, &control);
	ret = ret ?: lya_fcp_read_local(&session, HI6523_FCP_DETECT, &detect);
	ret = ret ?: lya_fcp_read_local(&session, HI6523_FCP_APPLE_DETECT, &apple);
	if (ret)
		goto out;
	if (vbus > 5500 || (control & (HI6523_FCP_ENABLE | HI6523_FCP_MASTER_RESET |
				       HI6523_FCP_SEND)) || (detect & detector)) {
		*restore_error = -EBUSY;
		ret = -EBUSY;
		goto out;
	}
	if (vbus < 4500) {
		ret = -EAGAIN;
		goto out;
	}
	if (mode == LYA_SCP_LVC_TRIAL) {
		caps->trial_lvc_start_mv = vbus;
		if (vbus < 4850) {
			ret = -EAGAIN;
			goto out;
		}
	}
#ifdef CONFIG_HUAWEI_LYA_SCP_HARDWARE
	if (mode == LYA_SCP_ISOLATION_TRIAL) {
		caps->normal_path_before_mv = vbus;
		ret = lya_scp_isolate_normal_path(&session, caps, restore_error);
		goto out;
	}
#endif

	/* Both Huawei implementations enable detect before the comparator. */
	ret = lya_hi6523_control_bits(&session.io, HI6523_FCP_DETECT, detector,
				      HI6523_FCP_DETECT_ENABLE);
	ret = ret ?: lya_hi6523_control_bits(&session.io, HI6523_FCP_APPLE_DETECT,
					     HI6523_FCP_APPLE_ENABLE, 0);
	ret = ret ?: lya_hi6523_control_bits(&session.io, HI6523_FCP_DETECT, detector, detector);
	ret = ret ?: lya_fcp_wait(&session, HI6523_FCP_ADAPTER_STATUS, HI6523_FCP_ADAPTER_DETECTED);
	ret = ret ?: lya_hi6523_control_bits(&session.io, HI6523_FCP_CONTROL,
					     HI6523_FCP_ENABLE, HI6523_FCP_ENABLE);
	ret = ret ?: lya_fcp_wait(&session, HI6523_FCP_STATUS, HI6523_FCP_SLAVE_READY);
	if (!ret) {
		if (mode == LYA_SCP_AUTH_TRIAL || mode == LYA_SCP_LVC_TRIAL)
			ret = lya_scp_read_capabilities(&session, caps);
		else
			ret = lya_fcp_read_capabilities(&session, caps);
		if (mode == LYA_FCP_CAPABILITIES)
			lya_scp_observe_adapter(&session, caps);
	}
	if (!ret && mode == LYA_FCP_CHARGE && caps->fcp_max_power_mw < 8100)
		ret = -EOPNOTSUPP;
	if (!ret && (mode == LYA_FCP_VOLTAGE_TRIAL || mode == LYA_FCP_CHARGE))
		ret = lya_fcp_enter_9v(&session, mode, caps, contract, restore_error);
#ifdef CONFIG_HUAWEI_LYA_SCP_HARDWARE
	if (!ret && mode == LYA_SCP_LVC_TRIAL)
		ret = lya_scp_try_lvc_voltage(&session, caps, restore_error);
#endif
#ifdef CONFIG_HUAWEI_LYA_SCP_AUTH
	if (!ret && mode == LYA_SCP_AUTH_TRIAL) {
		ret = lya_scp_authenticate_adapter(&session, caps, restore_error);
		if (!ret)
			lya_scp_observe_adapter(&session, caps);
	}
#endif
	if (contract->active) {
		contract->apple = apple;
	} else {
		err = lya_fcp_release_detector(&session, apple);
		*restore_error = *restore_error ?: err;
	}
out:
	mutex_unlock(&charger->mutex);
	return ret;
}

/* The battery owner isolates the input before ending a retained contract. */
int lya_battery_charger_fcp_stop(struct lya_hi6523 *charger, int (*check_link)(void *context),
				void *context, struct lya_fcp_contract *contract)
{
	struct lya_fcp_session session = {
		.io = { charger, lya_charger_control_read, lya_charger_control_write },
		.check_link = check_link,
		.link_context = context,
	};
	int ret, err, measured = 0;

	mutex_lock(&charger->mutex);
	ret = lya_fcp_restore_5v(&session, contract, &measured);
	err = lya_fcp_release_detector(&session, contract->apple);
	contract->active = false;
	mutex_unlock(&charger->mutex);
	return ret ?: err;
}
