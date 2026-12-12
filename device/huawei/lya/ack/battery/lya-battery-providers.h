/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_BATTERY_PROVIDERS_H
#define LYA_BATTERY_PROVIDERS_H
#include <linux/types.h>

struct device;
struct power_supply;

enum lya_fcp_mode {
	LYA_FCP_CAPABILITIES,
	LYA_FCP_VOLTAGE_TRIAL,
	LYA_FCP_CHARGE,
	LYA_SCP_AUTH_TRIAL,
	LYA_SCP_ISOLATION_TRIAL,
	LYA_SCP_LVC_TRIAL,
};

#define LYA_SCP_AUTH_LENGTH	33

bool lya_scp_auth_available(void);
int lya_scp_auth_verify(const u8 challenge[LYA_SCP_AUTH_LENGTH]);
int lya_scp_check_inhibits(struct device *consumer, int *vac_mv);

struct lya_scp_load_switch {
	u8 device_info, adc_control, charge_control;
	int vbus_mv, ibus_ma, vbat_mv, ibat_ma;
	int error;
};

int lya_scp_check_load_switch(struct device *consumer, struct lya_scp_load_switch *result,
			     int *restore_error);

struct lya_fcp_contract {
	u8 profile[5], apple;
	bool active;
};

struct lya_scp_limits {
	unsigned int min_mv, max_mv;
	unsigned int min_ma, max_ma;
	unsigned int usable_min_ma, usable_max_ma;
};

struct lya_fcp_capabilities {
	u16 voltage_mv[3];
	unsigned int fcp_max_power_mw;
	int trial_9v_mv, trial_5v_mv;
	int trial_lvc_start_mv, trial_lvc_mv;
	unsigned int trial_lvc_reported_mv;
	int normal_path_before_mv, normal_path_cutoff_mv, normal_path_restored_mv;
	int scp_vac_before_mv, scp_vac_cutoff_mv, scp_vac_restored_mv;
	int scp_vac_cutoff_error, scp_vac_restored_error;
	struct lya_scp_load_switch scp_load_switch;
	struct lya_scp_limits scp_limits;
	unsigned int scp_output_mv, scp_output_ma;
	int scp_limits_error, scp_output_error;
	u8 vendor, scp_type0, scp_type1, scp_direct_type;
	bool scp_low_voltage, scp_switch_capacitor;
};

/* Kernel classifier contract; epoch comes from the shared PMIC IRQ owner. */
int lya_battery_source_set(struct power_supply *usb, unsigned int usb_type, unsigned int epoch);
bool lya_battery_source_fcp_ready(struct power_supply *usb, unsigned int epoch);
int lya_battery_source_fcp_probe(struct power_supply *usb, unsigned int epoch, enum lya_fcp_mode mode,
				struct lya_fcp_capabilities *caps, int *restore_error);
int lya_battery_source_sleep(struct power_supply *usb, unsigned int epoch);
bool lya_battery_source_full_recheck(struct power_supply *usb, unsigned int epoch);
struct lya_coul_observer;
struct lya_hi6523;

struct lya_battery_sample {
	int voltage_uv, current_out_ua, net_out_uah;
	int saved_ocv_uv, saved_temperature_decic, temperature_millic;
	u64 charge_in_raw, charge_out_raw;
	u32 charge_seconds, load_seconds;
	u8 gauge_flags, ocv_level;
};

struct lya_coul_observer *devm_lya_battery_coul_get(struct device *consumer);
int lya_battery_coul_read(struct lya_coul_observer *coul, struct lya_battery_sample *sample);
int lya_battery_vbus_read(struct lya_coul_observer *coul, bool *present);
struct lya_hi6523 *devm_lya_battery_charger_get(struct device *consumer);
int lya_battery_charger_read(struct lya_hi6523 *charger, u8 *chip, u8 status[2]);
int lya_battery_charger_control(struct lya_hi6523 *charger, int current_ma,
		int input_ma, int voltage_mv, bool terminate);
int lya_battery_charger_fcp_control(struct lya_hi6523 *charger, int current_ma, int input_ma);
int lya_battery_charger_fcp_probe(struct lya_hi6523 *charger,
				int (*check_link)(void *context), void *context,
				enum lya_fcp_mode mode, struct lya_fcp_capabilities *caps,
				struct lya_fcp_contract *contract,
				int *restore_error);
int lya_battery_charger_fcp_stop(struct lya_hi6523 *charger, int (*check_link)(void *context),
				void *context, struct lya_fcp_contract *contract);

#endif
