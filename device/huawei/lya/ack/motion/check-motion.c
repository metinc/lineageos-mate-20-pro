// SPDX-License-Identifier: Apache-2.0
#include <android/looper.h>
#include <android/sensor.h>
#include <inttypes.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

static int64_t boottime_ns(void) {
    struct timespec now;
    clock_gettime(CLOCK_BOOTTIME, &now);
    return (int64_t)now.tv_sec * 1000000000 + now.tv_nsec;
}

int main(int argc, char **argv) {
    const bool light = argc == 3 && !strcmp(argv[1], "--light");
    const bool proximity = argc == 3 && !strcmp(argv[1], "--proximity");
    const bool pressure = argc == 3 && !strcmp(argv[1], "--pressure");
    const bool magnetometer = argc == 3 && !strcmp(argv[1], "--magnetometer");
    const bool steps = argc == 3 && !strcmp(argv[1], "--steps");
    const bool significant = argc == 3 && !strcmp(argv[1], "--significant-motion");
    const bool scalar = light || proximity || pressure;
    const bool single = scalar || magnetometer || significant;
    char *end;
    const long seconds = argc == 2 || single || steps ? strtol(argv[argc - 1], &end, 10) : 0;
    if (seconds < 1 || seconds > 60 || *end) {
        fprintf(stderr, "Usage: check-motion [--light|--proximity|--pressure|--magnetometer"
                        "|--steps|--significant-motion] <1–60 seconds>\n");
        return 2;
    }
    ASensorManager *manager = ASensorManager_getInstanceForPackage("com.android.shell");
    if (!manager) {
        fprintf(stderr, "Android SensorManager is unavailable\n");
        return 1;
    }
    ALooper *looper = ALooper_prepare(ALOOPER_PREPARE_ALLOW_NON_CALLBACKS);
    ASensorEventQueue *queue = ASensorManager_createEventQueue(manager, looper, 1, NULL, NULL);
    if (!queue) {
        fprintf(stderr, "Could not open Android sensor event queue\n");
        return 1;
    }
    const int types[] = {proximity ? ASENSOR_TYPE_PROXIMITY :
                         pressure ? ASENSOR_TYPE_PRESSURE :
                         magnetometer ? ASENSOR_TYPE_MAGNETIC_FIELD :
                         significant ? ASENSOR_TYPE_SIGNIFICANT_MOTION :
                         steps ? ASENSOR_TYPE_STEP_COUNTER :
                         light ? ASENSOR_TYPE_LIGHT : ASENSOR_TYPE_ACCELEROMETER,
                         steps ? ASENSOR_TYPE_STEP_DETECTOR : ASENSOR_TYPE_GYROSCOPE};
    const int sensor_count = single ? 1 : 2;
    const ASensor *sensors[2];
    for (int i = 0; i < sensor_count; i++) {
        sensors[i] = proximity || significant ?
            ASensorManager_getDefaultSensorEx(manager, types[i], true) :
            ASensorManager_getDefaultSensor(manager, types[i]);
        const int period = single && !significant && sensors[i] ? ASensor_getMinDelay(sensors[i]) : 20000;
        if (!sensors[i] || ASensorEventQueue_registerSensor(queue, sensors[i],
                period, 0) < 0) {
            fprintf(stderr, "Could not subscribe to Android sensor type %d\n", types[i]);
            ASensorManager_destroyEventQueue(manager, queue);
            return 1;
        }
        fprintf(stderr, "sampling %s\n", ASensor_getName(sensors[i]));
    }
    puts(proximity ? "type,sample_ns,read_ns,distance_cm" :
         pressure ? "type,sample_ns,read_ns,pressure_hpa" :
         steps || significant ? "type,sample_ns,read_ns,value" :
         light ? "type,sample_ns,read_ns,lux" : "type,sample_ns,read_ns,x,y,z,accuracy");
    fflush(stdout);
    const int64_t stop = boottime_ns() + seconds * 1000000000;
    unsigned counts[2] = {0, 0};
    uint64_t last_steps = 0;
    bool invalid = false;
    while (boottime_ns() < stop) {
        ASensorEvent samples[32];
        const int result = ALooper_pollOnce(100, NULL, NULL, NULL);
        if (result == ALOOPER_POLL_ERROR)
            return 1;
        if (result != 1)
            continue;
        const ssize_t count = ASensorEventQueue_getEvents(queue, samples, 32);
        if (count < 0)
            return 1;
        const int64_t now = boottime_ns();
        for (ssize_t i = 0; i < count; i++) {
            const ASensorEvent *event = &samples[i];
            if (steps || significant) {
                if (steps && event->type == ASENSOR_TYPE_STEP_COUNTER) {
                    const uint64_t value = event->u64.step_counter;
                    invalid |= value < last_steps;
                    last_steps = value;
                    counts[0]++;
                    printf("%d,%" PRId64 ",%" PRId64 ",%" PRIu64 "\n",
                           event->type, event->timestamp, now, value);
                } else if (event->type == types[significant ? 0 : 1]) {
                    counts[significant ? 0 : 1]++;
                    invalid |= event->data[0] != 1.0f;
                    printf("%d,%" PRId64 ",%" PRId64 ",%.1f\n",
                           event->type, event->timestamp, now, event->data[0]);
                }
                fflush(stdout);
                continue;
            }
            if (scalar) {
                if (event->type == types[0]) {
                    counts[0]++;
                    printf("%d,%lld,%lld,%.3f\n", event->type, (long long)event->timestamp,
                           (long long)now, proximity ? event->distance :
                           pressure ? event->pressure : event->light);
                    fflush(stdout);
                }
                continue;
            }
            if (event->type != types[0] && (single || event->type != types[1]))
                continue;
            counts[event->type == ASENSOR_TYPE_GYROSCOPE]++;
            printf("%d,%lld,%lld,%.7f,%.7f,%.7f,%d\n", event->type,
                   (long long)event->timestamp, (long long)now, event->vector.x,
                   event->vector.y, event->vector.z, event->vector.status);
        }
    }
    for (int i = 0; i < sensor_count; i++) ASensorEventQueue_disableSensor(queue, sensors[i]);
    ASensorManager_destroyEventQueue(manager, queue);
    if (significant) return !invalid && counts[0] == 1 ? 0 : 1;
    if (steps && invalid) return 1;
    return counts[0] && (single || counts[1]) ? 0 : 1;
}
