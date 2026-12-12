#!/usr/bin/env python3
"""Check the real fixed charger configuration view, units and read failures."""
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT/'device/huawei/lya/ack/battery/lya-battery-charger-provider.inc'
WORK = ROOT/'work/ack-charger-configuration'
STUBS = r'''
#include <assert.h>
#include <errno.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/types.h>
#include "lya-hi6523-control.h"
typedef uint8_t u8;
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
struct device {void *data;};struct device_attribute {int unused;};
struct lya_hi6523 {int mutex;};
static int fail_at,calls;static u8 registers[256];
static void *dev_get_drvdata(struct device *d){return d->data;}
static void mutex_lock(int *p){assert(!*p);*p=1;}
static void mutex_unlock(int *p){assert(*p);*p=0;}
static int lya_charger_control_read(struct lya_hi6523 *c,u8 reg,u8 *value) {
 assert(c->mutex);assert(reg==4||reg==5||reg==0x60||reg==0x90||reg==0x91||reg==0x92||reg==0x94||reg==0xe9||reg==0xa3);
 if(++calls==fail_at)return -EIO;*value=registers[reg];return 0;
}
static int sysfs_emit(char *buf,const char *fmt,...) {
 va_list args;va_start(args,fmt);int n=vsnprintf(buf,4096,fmt,args);va_end(args);return n;
}
'''
MAIN = r'''
int main(void) {
 struct lya_hi6523 c={0};struct device d={&c};char buf[4096];int cases=0;
 registers[4]=2;registers[0x60]=0x8b;registers[0x90]=0x35;registers[0x91]=0xe3;
 registers[0x92]=0xc5;registers[0x94]=4;registers[0xe9]=2;registers[0xa3]=4;
 assert(configuration_show(&d,0,buf)>0&&calls==9&&!c.mutex);
 assert(!strcmp(buf,"revision=0x0200 input_code=2 charge_enabled=1 charge_ma=400 voltage_mv=4200 termination_enabled=1 watchdog_code=2 hiz=0\n"));cases++;
 registers[4]=3;registers[5]=0x10;registers[0x92]=0xe5;registers[0x90]=0x15;registers[0xa3]=5;
 calls=0;assert(configuration_show(&d,0,buf)>0&&strstr(buf,"revision=0x0310")&&strstr(buf,"voltage_mv=4400")&&strstr(buf,"charge_enabled=0")&&strstr(buf,"hiz=1"));cases++;
 registers[0x91]=24;
 calls=0;assert(configuration_show(&d,0,buf)>0&&strstr(buf,"charge_ma=3000 "));cases++;
 for(fail_at=1;fail_at<=9;fail_at++) {
  memset(buf,0x5a,sizeof(buf));char before[4096];memcpy(before,buf,sizeof(buf));calls=0;
  assert(configuration_show(&d,0,buf)==-EIO&&calls==fail_at&&!c.mutex&&!memcmp(before,buf,sizeof(buf)));cases++;
 }
 printf("CHARGER_CONFIGURATION_CASES=%d\n",cases);return 0;
}
'''


def main():
    WORK.mkdir(parents=True, exist_ok=True)
    test = WORK/'configuration.c'
    source = SOURCE.read_text()
    body = source[source.index('static ssize_t configuration_show'):source.index('\nstatic int lya_battery_charger_control_mode')]
    test.write_text(STUBS+body+MAIN)
    command = ['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-Wno-unused-parameter',
               '-Wno-misleading-indentation', '-fsanitize=address,undefined',
               '-fno-sanitize-recover=undefined', '-I' + str(SOURCE.parent), str(test), '-o', str(WORK/'configuration')]
    subprocess.run(command, check=True)
    result = subprocess.run([str(WORK/'configuration')], capture_output=True, text=True, check=True)
    assert result.stdout.strip() == 'CHARGER_CONFIGURATION_CASES=12'
    report = {'status': 'fixed_read_only_configuration_units_and_all_transfer_failures_passed',
              'hardware_tested': False, 'cases': 12, 'command': command, 'stdout': result.stdout,
              'inputs': {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
                         for p in (Path(__file__).resolve(), SOURCE, SOURCE.with_name('lya-hi6523-control.h'))}}
    (ROOT/'reports/ack-charger-configuration-host.json').write_text(json.dumps(report, indent=2)+'\n')
    print(result.stdout.strip())


if __name__ == '__main__':
    main()
