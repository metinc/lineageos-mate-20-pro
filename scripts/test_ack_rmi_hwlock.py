#!/usr/bin/env python3
"""Exercise the actual patched RMI transport under I2C/lock failures."""
import hashlib
import json
from pathlib import Path
import subprocess

from ack_rmi_hwlock import prepare
from ack_rmi_touch import prepare_i2c_touch_bus, prepare_read_retry

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'work/kernel-ack-6.18'
WORK = ROOT / 'work/touch-battery-port/rmi-hwlock'
PIN = json.loads((ROOT / 'config/kernel-ack.json').read_text())['commit']
NAME = 'drivers/input/rmi4/rmi_i2c.c'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def function(text, name):
    at = text.index('static ', text.index(name + '(') - 30)
    body = text.index('{', at)
    depth = 1
    end = body + 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[at:end]


HARNESS = r'''
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <stdio.h>
typedef uint8_t u8;
typedef uint16_t u16;
struct mutex { bool owned; };
struct hwspinlock { bool owned; };
struct device { int unused; };
struct i2c_client { struct device dev; int addr; };
struct rmi_transport_dev { int unused; };
struct rmi_i2c_xport {
 struct rmi_transport_dev xport;
 struct i2c_client *client;
 struct mutex page_mutex;
 struct hwspinlock *hwlock;
 int page;
 u8 *tx_buf;
 size_t tx_buf_size;
};
struct i2c_msg { int addr, flags; size_t len; u8 *buf; };
#define container_of(ptr,type,field) ((type *)((char *)(ptr)-__builtin_offsetof(type,field)))
#define GFP_KERNEL 0
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
#define I2C_M_RD 1
#define RMI_DEBUG_XPORT 0
#define rmi_dbg(...) ((void)0)
#define dev_err(...) ((void)0)
#define BUFFER_SIZE_INCREMENT 32
#define RMI_PAGE_SELECT_REGISTER 0xff
#define RMI_I2C_PAGE(addr) (((addr)>>8)&0xff)
static bool fail_lock, fail_alloc, guarded;
static unsigned int tries, releases, sends, transfers;
static int send_fail_at, transfer_result;
static bool lya_board;
static unsigned int nacks, sleeps;
static struct hwspinlock hw;
static void mutex_lock(struct mutex *m) { assert(!m->owned); m->owned=true; }
static void mutex_unlock(struct mutex *m) { assert(m->owned); m->owned=false; }
static int hwspin_lock_timeout_raw(struct hwspinlock *h, unsigned int timeout)
{ assert(timeout==1000 && !h->owned); tries++; if(fail_lock)return -ETIMEDOUT; h->owned=true; return 0; }
static void hwspin_unlock_raw(struct hwspinlock *h)
{ assert(h->owned); h->owned=false; releases++; }
static void *devm_kzalloc(struct device *d, size_t n, int flags)
{ (void)d;(void)flags;return fail_alloc?NULL:calloc(1,n); }
static void devm_kfree(struct device *d, void *p) { (void)d;free(p); }
static int i2c_master_send(struct i2c_client *c,const u8 *b,size_t n)
{ (void)c;(void)b;assert(!guarded||hw.owned); sends++;return (int)sends==send_fail_at?-EREMOTEIO:(int)n; }
static int i2c_transfer(void *adapter,struct i2c_msg *m,size_t n)
{
 (void)adapter;
 assert(!guarded || hw.owned);
 assert(n == 2 && m[1].flags == I2C_M_RD);
 if (++transfers <= nacks)
  return -EREMOTEIO;
 memset(m[1].buf, 0x5a, m[1].len);
 return transfer_result;
}
static bool of_machine_is_compatible(const char *name)
{
 assert(!strcmp(name, "huawei,lya"));
 return lya_board;
}
static void msleep(unsigned int ms)
{
 assert(ms == 25 && hw.owned);
 sleeps++;
}
'''

CASES = r'''
static void check_read_retries(struct i2c_client *client)
{
 const struct {
  unsigned int nacks, transfers;
  bool lya, lock;
  int subsequent, result;
 } cases[] = {
  { 1, 2, true,  true,  2, 0 },
  { 2, 3, true,  true,  2, 0 },
  { 3, 3, true,  true,  2, -EREMOTEIO },
  { 1, 2, true,  true,  -EIO, -EIO },
  { 1, 1, false, true,  2, -EREMOTEIO },
  { 1, 1, true,  false, 2, -EREMOTEIO },
 };

 for (unsigned int i = 0; i < ARRAY_SIZE(cases); i++) {
  struct rmi_i2c_xport r = {
   .client = client, .hwlock = cases[i].lock ? &hw : NULL, .page = 1,
  };
  u8 buffer[8] = {0};

  lya_board = cases[i].lya;
  guarded = cases[i].lock;
  nacks = cases[i].nacks;
  transfer_result = cases[i].subsequent;
  fail_lock = false;
  tries = releases = transfers = sleeps = 0;

  assert(rmi_i2c_read_block(&r.xport, 0x123, buffer, sizeof(buffer)) == cases[i].result);
  assert(tries == guarded && releases == guarded && !hw.owned && !r.page_mutex.owned);
  assert(transfers == cases[i].transfers && sleeps == transfers - 1);
 }
}

int main(void)
{
 unsigned int count=0;
 struct i2c_client client={.addr=0x70};
 for (int optional=0; optional<2; optional++)
 for (int writing=0; writing<2; writing++)
 for (int page_change=0; page_change<2; page_change++)
 for (int fault=0; fault<6; fault++) {
  struct rmi_i2c_xport r={.client=&client,.hwlock=optional?&hw:NULL,.page=page_change?0:1};
  u8 buffer[8]={0};
  fail_lock=fault==1; fail_alloc=writing&&fault==2;
  guarded=optional; tries=releases=sends=transfers=0;
  send_fail_at=fault==3?1:-1; transfer_result=fault==4?-EIO:fault==5?1:2;
  int ret=writing?rmi_i2c_write_block(&r.xport,0x123,buffer,sizeof(buffer)):
                  rmi_i2c_read_block(&r.xport,0x123,buffer,sizeof(buffer));
  assert(!r.page_mutex.owned&&!hw.owned);
  if (fail_alloc) { assert(ret==-ENOMEM&&tries==0&&sends==0&&releases==0); }
  else if (optional&&fail_lock) { assert(ret==-ETIMEDOUT&&sends==0&&transfers==0&&releases==0); }
  else {
   assert(tries==(unsigned int)optional && releases==(unsigned int)optional);
   if (fault==3&&(page_change||writing)) assert(ret==-EREMOTEIO);
   else if (!writing&&fault>=4) assert(ret==-EIO);
   else { assert(ret==0); if(!writing)assert(buffer[0]==0x5a); }
  }
  free(r.tx_buf);count++;
 }
 check_read_retries(&client);
 printf("RMI_HWLOCK_CASES_PASSED=%u shared_read_retry_cases=6\n",count);
 return 0;
}
'''


def main():
    original = subprocess.check_output(['git', '-C', str(BASE / 'common'), 'show', PIN + ':' + NAME])
    patched = prepare_read_retry(prepare(original).decode()).encode()
    WORK.mkdir(parents=True, exist_ok=True)
    (WORK / 'rmi_i2c.c').write_bytes(patched)
    functions = '\n\n'.join(function(patched.decode(), name) for name in
                            ('rmi_i2c_hwlock', 'rmi_i2c_hwunlock', 'rmi_set_page',
                             'rmi_i2c_write_block', 'rmi_i2c_read_block'))
    # The real client contains an adapter; this is used by the actual read body.
    harness = HARNESS.replace('struct device dev; int addr;', 'struct device dev; int addr; void *adapter;')
    source = WORK / 'test.c'
    source.write_text(harness + '\n' + functions + '\n' + CASES)
    compiler = ['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-Wno-sign-compare', '-g',
                '-fsanitize=address,undefined', '-fno-omit-frame-pointer']
    command = compiler + [str(source), '-o', str(WORK / 'test')]
    subprocess.run(command, check=True)
    result = subprocess.run([str(WORK / 'test')], check=True, capture_output=True, text=True)
    assert result.stdout.strip() == 'RMI_HWLOCK_CASES_PASSED=48 shared_read_retry_cases=6'
    # A changed input must fail closed instead of silently skipping the patch.
    try:
        prepare(original.replace(b'struct mutex page_mutex;', b'struct mutex renamed_mutex;'))
    except ValueError:
        pass
    else:
        raise AssertionError('changed source accepted')
    master_original = subprocess.check_output([
        'git', '-C', str(BASE / 'common'), 'show',
        PIN + ':drivers/i2c/busses/i2c-designware-master.c',
    ])
    master = prepare_i2c_touch_bus(master_original.decode())
    (WORK / 'master-functions.inc').write_text('\n\n'.join(function(master, name) for name in
        ('i2c_dw_lya_touch', 'i2c_dw_lya_touch_rx_fifo', 'i2c_dw_xfer_msg',
         'i2c_dw_recv_len', 'i2c_dw_read', 'i2c_dw_process_transfer')))
    fifo_test = ROOT / 'scripts/tests/ack-touch-i2c-fifo-test.c'
    fifo_binary = WORK / 'fifo-test'
    subprocess.run(compiler + ['-I', str(WORK), str(fifo_test), '-o', str(fifo_binary)], check=True)
    fifo = subprocess.run([str(fifo_binary)], check=True, capture_output=True, text=True)
    assert fifo.stdout.strip() == 'LYA_I2C_FIFO_HOST_PASS'
    report = {
        'status': 'patched_upstream_rmi_transfer_functions_sanitized_host_tests_passed',
        'cases': 48, 'shared_read_retry_cases': 6, 'hardware_tested': False, 'kernel_link_tested': False,
        'ack_commit': PIN, 'original_sha256': digest(original),
        'patched_sha256': digest(patched), 'command': command,
        'stdout': result.stdout, 'changed_source_rejected': True,
        'touch_fifo': {'original_sha256': digest(master_original),
                       'patched_sha256': digest(master.encode()), 'stdout': fifo.stdout},
        'inputs': {str(path.relative_to(ROOT)): digest(path.read_bytes()) for path in
                   (Path(__file__).resolve(), ROOT / 'scripts/ack_rmi_hwlock.py',
                    ROOT / 'scripts/ack_rmi_touch.py', fifo_test)},
    }
    (ROOT / 'reports/kernel-ack-rmi-hwlock-host.json').write_text(json.dumps(report, indent=2) + '\n')
    print(result.stdout.strip())
    print(fifo.stdout.strip())


if __name__ == '__main__':
    main()
