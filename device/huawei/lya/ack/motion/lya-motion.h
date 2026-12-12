/* SPDX-License-Identifier: GPL-2.0-only WITH Linux-syscall-note */
#ifndef LYA_MOTION_H
#define LYA_MOTION_H

#include <linux/ioctl.h>
#include <linux/types.h>

#define LYA_MOTION_ACCEL 1
#define LYA_MOTION_GYRO 2
#define LYA_MOTION_LIGHT 3
#define LYA_MOTION_PROXIMITY 4
#define LYA_MOTION_PRESSURE 5
#define LYA_MOTION_MAGNETOMETER 6
#define LYA_MOTION_STEP_COUNTER 7
#define LYA_MOTION_STEP_DETECTOR 8
#define LYA_MOTION_SIGNIFICANT 9
#define LYA_MOTION_SENSOR_COUNT LYA_MOTION_SIGNIFICANT

#define LYA_LIGHT_MIN_PERIOD_MS 350
#define LYA_LIGHT_MAX_PERIOD_MS 2000
#define LYA_PROXIMITY_MIN_PERIOD_MS 50
#define LYA_PROXIMITY_MAX_PERIOD_MS 500
#define LYA_PRESSURE_MIN_PERIOD_MS 20
#define LYA_PRESSURE_MAX_PERIOD_MS 1000
#define LYA_MAGNETOMETER_MIN_PERIOD_MS 10
#define LYA_MAGNETOMETER_MAX_PERIOD_MS 200
#define LYA_MOTION_EVENT_PERIOD_MS 200
#define LYA_STEP_COUNTER_MAX_PERIOD_MS 1000

struct lya_motion_stream {
	__u32 sensor;
	__u32 period_ms; /* zero disables the stream */
};

struct lya_motion_event {
	__s64 timestamp_ns;
	__u32 sensor;
	__s32 xyz[3];
	__s32 accuracy;
	__u32 flush;
};

#define LYA_MOTION_SET_STREAM _IOW('S', 1, struct lya_motion_stream)
#define LYA_MOTION_FLUSH _IOW('S', 2, __u32)
#define LYA_MOTION_GET_LIGHT _IOR('S', 3, __u32)
#define LYA_MOTION_GET_PROXIMITY _IOR('S', 4, __u32)
#define LYA_MOTION_GET_PRESSURE _IOR('S', 5, __u32)
#define LYA_MOTION_GET_MAGNETOMETER _IOR('S', 6, __u32)
#define LYA_MOTION_GET_STEP_EVENTS _IOR('S', 7, __u32)

#endif
