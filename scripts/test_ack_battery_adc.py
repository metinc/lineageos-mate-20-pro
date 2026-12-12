#!/usr/bin/env python3
"""Exercise the actual fixed-channel ADC transport and existing-owner wrapper."""
import hashlib
import argparse
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess

from ack_battery_adc import prepare, verify_tree
from ack_compile_object import compile_object
from ack_coul_hardware import verify_tree as verify_coul_tree
from collect_lya_usb_reference import fdt_nodes
from test_ack_touch_hardware import canonical_touch

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'work/kernel-ack-6.18'
WORK=ROOT/'work/touch-battery-port/battery-adc'

STUBS=r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>
typedef uint32_t u32;
#include "lya-battery-adc-core.h"
static bool held,require_lock;
struct mutex { int unused; };
static void mutex_lock(struct mutex *m){assert(m&&!held);held=true;}
static void mutex_unlock(struct mutex *m){assert(m&&held);held=false;}
struct lya_usb_voltage {
 struct mutex mutex; bool adc_enabled; struct lya_adc_state adc_state;
 struct lya_uv_io io; void *dev;
};
#define dev_err_ratelimited(...) ((void)0)
enum fault { OK, TX_BUSY, RX_BUSY, BAD_TX_STATE, UNLOCK_FAIL, CLAIM_FAIL,
 RX_RACE_UNLOCK,RX_RACE_CLAIM,TX_TIMEOUT,TX_EARLY_IDLE,TX_RELEASE_FAIL,
 RX_TIMEOUT,RX_BAD_STATE,RX_BAD_SOURCE,RX_BAD_DEST,RX_BAD_HEADER,
 RX_BAD_CHANNEL,RX_ERROR_STATUS,RX_RANGE,RX_RELEASE_TIMEOUT,RX_SOURCE_TRANSITION };
struct fixture {
 enum fault fault; bool automatic,sent,claimed,released,rx_ack,irq_cleared;
 unsigned int channel;
 unsigned int writes,rx_writes,tx_reads,rx_reads,delays,zero_mask;
 u32 regs[1024];
};
static unsigned int fixture_channel(struct fixture *f)
{return f->channel ? f->channel : LYA_ADC_CHANNEL;}
static u32 read_reg(void *context,enum lya_uv_block block,unsigned int offset)
{
 struct fixture *f=context;assert(block==LYA_UV_IPC);
 assert(!require_lock||held);
 if(offset==LYA_UV_IPC_LOCK)return f->fault==UNLOCK_FAIL?1:0;
 if(offset==LYA_ADC_TX+LYA_ADC_MODE){
  if(!f->sent){
   if(f->fault==TX_BUSY)return 0x20;
   if(f->fault==BAD_TX_STATE)return 0x90;
   return f->claimed?0x20:LYA_UV_IDLE;
  }
  if(f->released)return LYA_UV_IDLE;
  f->tx_reads++;
  if(f->fault==TX_TIMEOUT)return 0x20;
  if(f->fault==TX_EARLY_IDLE)return LYA_UV_IDLE;
  return f->tx_reads>=3?LYA_UV_ACK:0x20;
 }
 if(offset==LYA_ADC_TX+LYA_ADC_SRC)return f->claimed?LYA_UV_AP:f->regs[offset/4];
 if(offset==LYA_ADC_RX+LYA_ADC_MODE){
  if(f->fault==RX_BUSY)return 0x40;
  if(f->fault==RX_RACE_UNLOCK&&f->writes)return 0x40;
  if(f->fault==RX_RACE_CLAIM&&f->claimed)return 0x40;
  if(!f->sent||!f->released)return LYA_UV_IDLE;
  if(f->rx_ack&&f->fault!=RX_RELEASE_TIMEOUT)return LYA_UV_IDLE;
  if(f->fault==RX_TIMEOUT)return LYA_UV_IDLE;
  if(f->fault==RX_BAD_STATE)return 0x80;
  f->rx_reads++;
  if(f->fault==RX_SOURCE_TRANSITION&&f->rx_reads==2)return LYA_ADC_SOURCE_STATE;
  if(f->rx_reads<3)return LYA_UV_IDLE;
  return 0x40|(f->automatic?1:0);
 }
 if(offset==LYA_ADC_RX+LYA_ADC_SRC)return f->fault==RX_BAD_SOURCE?4:LYA_UV_LPM3;
 if(offset==LYA_ADC_RX+LYA_ADC_DSTATUS)return f->fault==RX_BAD_DEST?2:LYA_UV_AP;
 if(offset==LYA_ADC_RX+LYA_ADC_DATA)return f->fault==RX_BAD_HEADER?0x12345678:LYA_ADC_REPLY;
 if(offset==LYA_ADC_RX+LYA_ADC_DATA+4){
  unsigned int channel=fixture_channel(f);
  if(f->fault==RX_BAD_CHANNEL)
   channel=channel==LYA_ADC_CHANNEL?LYA_ADC_SYSTEM_H_CHANNEL:LYA_ADC_CHANNEL;
  return ((f->fault==RX_RANGE?4096:1497)<<16)|
   (f->fault==RX_ERROR_STATUS?0x100:0)|channel;
 }
 assert(!"Unexpected ADC register read");return 0;
}
static void write_reg(void *context,enum lya_uv_block block,unsigned int offset,u32 value)
{
 struct fixture *f=context;assert(block==LYA_UV_IPC);assert(!require_lock||held);f->writes++;
 if(offset==LYA_UV_IPC_LOCK){assert(value==LYA_UV_IPC_KEY);return;}
 if(offset>=LYA_ADC_TX&&offset<LYA_ADC_TX+0x40){
  switch(offset-LYA_ADC_TX){
   case LYA_ADC_SRC:
    assert(value==LYA_UV_AP);
    if(!f->claimed&&!f->sent){
     if(f->fault==CLAIM_FAIL)f->regs[offset/4]=2;
     else f->claimed=true;
    }else{
     assert(f->claimed);
     if(f->fault!=TX_RELEASE_FAIL){f->claimed=false;f->released=f->sent;}
    }break;
   case LYA_ADC_IMASK:assert(value==~0U||value==~LYA_UV_LPM3);f->regs[offset/4]=value;break;
   case 0x04:assert(value==LYA_UV_LPM3);f->regs[offset/4]=value;break;
   case LYA_ADC_MODE:assert(value==1);f->regs[offset/4]=value;break;
   case LYA_ADC_DATA:assert(value==LYA_ADC_REQUEST);f->regs[offset/4]=value;break;
   case LYA_ADC_DATA+4:assert(value==fixture_channel(f));f->regs[offset/4]=value;break;
   case LYA_ADC_SEND:
    assert(value==LYA_UV_AP&&f->claimed&&!f->sent);
    assert(f->regs[(LYA_ADC_TX+LYA_ADC_IMASK)/4]==~LYA_UV_LPM3);
    assert(f->regs[(LYA_ADC_TX+0x04)/4]==LYA_UV_LPM3);
    assert(f->regs[(LYA_ADC_TX+LYA_ADC_MODE)/4]==1);
    assert(f->regs[(LYA_ADC_TX+LYA_ADC_DATA)/4]==LYA_ADC_REQUEST);
    assert(f->regs[(LYA_ADC_TX+LYA_ADC_DATA+4)/4]==fixture_channel(f));
    f->sent=true;break;
   default:assert(!"Unexpected ADC TX register write");
  }return;
 }
 assert(f->sent&&f->released);
 assert(f->fault!=RX_BAD_HEADER&&f->fault!=RX_BAD_CHANNEL&&
  f->fault!=RX_BAD_SOURCE&&f->fault!=RX_BAD_DEST);
 f->rx_writes++;
 if(offset>=0x20&&offset<=0x3c){assert(!(offset%4)&&value==0);f->zero_mask|=1U<<((offset-0x20)/4);return;}
 assert(f->zero_mask==0xff);
 if(offset==LYA_ADC_ICLR){assert(value==LYA_UV_AP);f->irq_cleared=true;if(f->automatic)f->rx_ack=true;return;}
 if(offset==LYA_ADC_SEND){assert(value==LYA_UV_AP&&!f->automatic&&f->irq_cleared);f->rx_ack=true;return;}
 assert(!"Unexpected ADC RX register write");
}
static void delay(void *context,unsigned int lo,unsigned int hi)
{struct fixture *f=context;assert(lo<=hi);f->delays++;assert(f->delays<2000);}
static struct lya_uv_io io_for(struct fixture *f)
{return(struct lya_uv_io){.context=f,.read=read_reg,.write=write_reg,.delay=delay};}
'''

MAIN=r'''
int main(void){
 unsigned int cases=0,decode_cases=0;
 const unsigned int channels[]={LYA_ADC_CHANNEL,3,4,LYA_ADC_SYSTEM_H_CHANNEL,8,12};
 const unsigned int channel_count=sizeof(channels)/sizeof(channels[0]);
 for(unsigned int i=0;i<channel_count;i++)for(int automatic=0;automatic<2;automatic++)
 for(enum fault fault=OK;fault<=RX_SOURCE_TRANSITION;fault++){
  struct fixture f={.fault=fault,.automatic=automatic,.channel=channels[i]};struct lya_uv_io io=io_for(&f);
  struct lya_adc_state state={0};int value=1234567;
  int ret=lya_adc_transaction(&io,&state,channels[i],&value);
  if(fault==OK||fault==RX_SOURCE_TRANSITION){assert(ret==0&&value==1497&&!state.uncertain&&f.rx_ack);}
  else{
   assert(ret<0&&value==1234567);
   if(fault==TX_BUSY||fault==RX_BUSY||fault==BAD_TX_STATE)assert(f.writes==0&&!state.uncertain);
   if(fault==UNLOCK_FAIL)assert(f.writes==3&&!state.uncertain);
   if(fault==CLAIM_FAIL||fault==RX_RACE_UNLOCK||fault==RX_RACE_CLAIM)assert(!f.sent&&!state.uncertain);
   if(fault==RX_RACE_CLAIM)assert(!f.claimed&&f.rx_writes==0);
   if(fault==RX_BAD_HEADER||fault==RX_BAD_CHANNEL||fault==RX_BAD_SOURCE||fault==RX_BAD_DEST)assert(f.rx_writes==0);
   if(fault==RX_ERROR_STATUS||fault==RX_RANGE)assert(f.rx_ack&&!state.uncertain);
   if(state.uncertain){
    unsigned int before=f.rx_writes;
    assert(lya_battery_adc_transaction(&io,&state,&value)==-EIO&&f.rx_writes==before);
   }
  }cases++;
 }
 for(unsigned int i=0;i<channel_count;i++)for(int automatic=0;automatic<2;automatic++){
  struct fixture f={.fault=RX_TIMEOUT,.automatic=automatic,.channel=channels[i]};
  struct lya_uv_io io=io_for(&f);
  struct lya_adc_state state={0};int value=999;
  assert(lya_adc_transaction(&io,&state,channels[i],&value)==-ETIMEDOUT);
  assert(state.uncertain&&!state.reply_consumed&&state.pending_channel==channels[i]);
  f.fault=RX_BAD_CHANNEL;f.rx_reads=3;
  assert(!lya_adc_recover(&io,&state)&&!f.rx_writes);
  f.fault=OK;
  assert(lya_adc_recover(&io,&state)&&state.reply_consumed&&f.rx_ack&&value==999);cases++;
  unsigned int next=channels[(i+1)%channel_count];
  f=(struct fixture){.automatic=automatic,.channel=next};
  assert(lya_adc_transaction(&io,&state,next,&value)==0&&value==1497);cases++;
  f=(struct fixture){.fault=RX_RELEASE_TIMEOUT,.automatic=automatic,.channel=channels[i]};
  value=999;
  assert(lya_adc_transaction(&io,&state,channels[i],&value)==-ETIMEDOUT);
  assert(state.reply_consumed&&state.uncertain&&f.rx_ack);
  unsigned int writes=f.rx_writes;
  f.fault=OK;
  assert(lya_adc_recover(&io,&state)&&f.rx_writes==writes&&value==999);cases++;
 }
 struct fixture unsupported={0};struct lya_uv_io invalid_io=io_for(&unsupported);
 struct lya_adc_state invalid_state={0};int invalid_value=999;
 assert(lya_adc_transaction(&invalid_io,&invalid_state,11,&invalid_value)==-EINVAL);
 assert(!unsupported.writes&&!invalid_state.uncertain&&invalid_value==999);cases++;
 for(unsigned int channel=0;channel<256;channel++)for(unsigned int status=0;status<256;status++)
 for(unsigned int i=0;i<6;i++){
  const unsigned int codes[]={0,1,1497,4095,4096,65535};int value=777;
  int ret=lya_adc_decode(LYA_ADC_REPLY,(codes[i]<<16)|(status<<8)|channel,LYA_ADC_CHANNEL,&value);
  if(channel==10&&status==0&&codes[i]<=4095)assert(ret==0&&value==(int)codes[i]);
  else assert(ret<0&&value==777);
  decode_cases++;
 }
 require_lock=true;
 for(int enabled=0;enabled<2;enabled++){
  struct fixture f={.automatic=true};struct lya_usb_voltage v={.adc_enabled=enabled,.io=io_for(&f)};int value=123;
  assert(lya_battery_adc_read(&v,&value)==(enabled?0:-ENODEV)&&!held);
  assert(enabled?value==1497:f.writes==0);cases++;
 }
 assert(lya_battery_adc_read(NULL,NULL)==-EINVAL);
 struct lya_usb_voltage v={0};assert(lya_battery_adc_read(&v,NULL)==-EINVAL&&!held);cases+=2;
 struct fixture failed={.fault=RX_TIMEOUT,.automatic=true};
 struct lya_usb_voltage failing={.adc_enabled=true,.io=io_for(&failed)};int unchanged=999;
 assert(lya_battery_adc_read(&failing,&unchanged)==-ETIMEDOUT&&!held&&unchanged==999);cases++;
 printf("ADC_TRANSPORT_CASES=%u ADC_DECODE_CASES=%u\n",cases,decode_cases);return 0;
}
'''


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def function(text, name):
    match=re.search(r'(?m)^(?:static\s+)?[A-Za-z_][\w \t*]*\b'+re.escape(name)+r'\([^;{]*\)\s*\{',text)
    assert match is not None,name
    depth=1;end=match.end()
    while depth:
        depth+=(text[end]=='{')-(text[end]=='}');end+=1
    return text[match.start():end]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--configuration',type=Path)
    args=parser.parse_args()
    WORK.mkdir(parents=True,exist_ok=True)
    manifest_path=BASE/'keymint-test-v35/kernel-inputs.json'
    manifest=json.loads(manifest_path.read_text())
    snapshot_path=BASE/'keymint-test-v35-device/snapshot-index.json';snapshot=json.loads(snapshot_path.read_text())
    original={}
    for name,digest in manifest['prepared_files'].items():
        if name.endswith(('.dts','.dtsi','.h','.c')) or name.endswith(('/Makefile','/Kconfig')):
            key=str(Path('work/kernel-ack-6.18/keymint-kernel')/name)
            if key not in snapshot:continue
            item=snapshot[key];path=ROOT/item['path'];assert sha(path)==digest==item['sha256']
            original[name]=path.read_bytes()
    overlays=dict(original)
    # Keep the frozen USB/DT baseline, but compile the maintained Coul client.
    # Its read-only charge-anchor extension must coexist with the ADC overlay.
    coul_inputs=[ROOT/'device/huawei/lya/ack/battery'/name for name in
                 ('lya-coul-observe.c','lya-coul-v700.h')]
    for path in coul_inputs:
        overlays['drivers/soc/hisilicon/'+path.name]=path.read_bytes()
    inputs=prepare(overlays)+coul_inputs
    reference_path=ROOT/'reports/lya-battery-adc-reference.json'
    reference=json.loads(reference_path.read_text())
    for name,digest in reference['inputs'].items():assert sha(ROOT/name)==digest,name
    core=overlays['drivers/soc/hisilicon/lya-battery-adc-core.h'].decode()
    for key,value in (('REQUEST',int(reference['request_header'],0)),
                      ('REPLY',int(reference['response_header'],0)),
                      ('CHANNEL',reference['battery_adc_channel'])):
        match=re.search(r'#define LYA_ADC_'+key+r'\s+(0x[0-9a-f]+|\d+)U\b',core)
        assert match and int(match.group(1),0)==value,key
    assert reference['reference_mailboxes']['16']['index']==16
    assert reference['reference_mailboxes']['0']['index']==0
    include=WORK/'include/linux';include.mkdir(parents=True,exist_ok=True)
    (include/'types.h').write_text('#include <stdint.h>\n#include <stdbool.h>\ntypedef uint32_t u32;\n')
    # Let libc and the real host Linux errno headers agree on all error codes.
    (include/'errno.h').unlink(missing_ok=True)
    for name in ('lya-battery-adc-core.h','lya-usb-voltage-core.h'):
        (WORK/name).write_bytes(overlays['drivers/soc/hisilicon/'+name])
    source=STUBS+function(overlays['drivers/soc/hisilicon/lya-usb-voltage.c'].decode(),'lya_battery_adc_read')+MAIN
    test=WORK/'test.c';test.write_text(source)
    command=['cc','-std=gnu11','-Wall','-Wextra','-Werror','-I'+str(WORK/'include'),'-I'+str(WORK),'-fsanitize=address,undefined','-fno-omit-frame-pointer','-g',str(test),'-o',str(WORK/'test')]
    subprocess.run(command,check=True)
    result=subprocess.run([str(WORK/'test')],capture_output=True,text=True,check=True)
    # Prove the existing owner functions are byte-for-byte unchanged.
    for name in ('lya_usb_voltage_enable','lya_usb_voltage_disable','lya_cfc_voltage_enable',
                 'lya_cfc_voltage_disable','lya_cfc_voltage_health','lya_voltage_read','lya_voltage_write',
                 'lya_voltage_lock','lya_voltage_unlock','lya_voltage_delay','devm_lya_voltage_get'):
        assert function(original['drivers/soc/hisilicon/lya-usb-voltage.c'].decode(),name)==function(overlays['drivers/soc/hisilicon/lya-usb-voltage.c'].decode(),name)
    assert overlays['drivers/soc/hisilicon/lya-usb-voltage.c'].count(b'devm_ioremap_resource(')==2
    assert b'ioremap' not in overlays['drivers/soc/hisilicon/lya-coul-observe.c']
    dt=WORK/'dt';dt.mkdir(exist_ok=True)
    for name,data in overlays.items():
        if name.endswith(('.dts','.dtsi')):(dt/Path(name).name).write_bytes(data)
    dtb=WORK/'battery-adc.dtb'
    proc=subprocess.run([shutil.which('dtc'),'-I','dts','-O','dtb','-i',str(dt),'-o',str(dtb),str(dt/'kirin980-lya-ufs-native.dts')],capture_output=True,text=True)
    (WORK/'dtc.log').write_text(proc.stdout+proc.stderr);assert proc.returncode==0,proc.stderr
    nodes=fdt_nodes(dtb.read_bytes());stripped=verify_tree(nodes)
    baseline=ROOT/'artifacts/kernel-ack-keymint-test-16fb87ba6e85/embedded.dtb'
    assert canonical_touch(stripped)==canonical_touch(fdt_nodes(baseline.read_bytes()))
    verify_coul_tree(stripped)
    rejected=0
    for prop in ('hisilicon,battery-adc','huawei,battery-temperature'):
        corrupt={name:dict(props) for name,props in nodes.items()}
        del corrupt['/coul-observer'][prop]
        try:verify_tree(corrupt)
        except (AssertionError,KeyError):rejected+=1
        else:raise AssertionError('Missing ADC property accepted')
    corrupt={name:dict(props) for name,props in nodes.items()}
    corrupt['/coul-observer']['hisilicon,battery-adc']=nodes['/spmi/pmic@9']['phandle']
    try:verify_tree(corrupt)
    except AssertionError:rejected+=1
    else:raise AssertionError('Wrong IPC supplier accepted')
    # Compile both actual patched ARM64 translation units, with the new public
    # API overriding only its include, without editing the running source tree.
    objects=WORK/'objects';objects.mkdir(exist_ok=True)
    overrides=WORK/'arm64-include'
    public=overrides/'linux/soc/hisilicon/lya-usb-voltage.h';public.parent.mkdir(parents=True,exist_ok=True)
    public.write_bytes(overlays['include/linux/soc/hisilicon/lya-usb-voltage.h'])
    for name,data in overlays.items():
        if name.startswith('drivers/soc/hisilicon/') and name.endswith('.h'):(objects/Path(name).name).write_bytes(data)
    compiled=[]
    for name in ('lya-usb-voltage.c','lya-coul-observe.c'):
        src=objects/name;src.write_bytes(overlays['drivers/soc/hisilicon/'+name])
        compiled.append(compile_object(src,src.with_suffix('.o'),'drivers/soc/hisilicon',
                                       configuration=args.configuration,include_overrides=(overrides,)))
    if args.configuration:
        inputs.append(args.configuration.resolve())
    inputs.extend((Path(__file__).resolve(),ROOT/'scripts/ack_compile_object.py',
                   ROOT/'scripts/ack_coul_hardware.py',ROOT/'scripts/test_ack_touch_hardware.py',manifest_path,snapshot_path,baseline,reference_path))
    report={'status':'actual_adc_transport_and_owner_wrapper_sanitized_and_arm64_dt_checked',
            'hardware_tested':False,'temperature_request_sent':False,'temperature_current_compensation_implemented':False,
            'transport_cases':294,'decode_cases':393216,'stdout':result.stdout,'command':command,
            'invalid_dt_variants_rejected':rejected,
            'original_usb_cfc_functions_unchanged':True,'no_second_mmio_owner':True,
            'dtb':{'path':str(dtb.relative_to(ROOT)),'sha256':sha(dtb)},'arm64_compiles':compiled,
            'inputs':{str(p.relative_to(ROOT)):sha(p) for p in inputs},
            'patched_sources':{name:hashlib.sha256(data).hexdigest() for name,data in overlays.items() if data!=original.get(name)}}
    assert result.stdout.strip()=='ADC_TRANSPORT_CASES=294 ADC_DECODE_CASES=393216'
    (ROOT/'reports/kernel-ack-battery-adc-host.json').write_text(json.dumps(report,indent=2)+'\n')
    print(result.stdout.strip());print('ADC_DT_DELTA_AND_TWO_ARM64_OBJECTS_CHECKED')


if __name__=='__main__':
    main()
