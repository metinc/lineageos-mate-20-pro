#!/usr/bin/env python3
"""Compile the real private root-state helper against modeled PCI-core PM."""
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
prefix = r'''
#include <assert.h>
#include <stdint.h>
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
typedef uint32_t u32;
typedef uint16_t u16;
#define PCI_VENDOR_ID 0
#define PCI_COMMAND 4
#define PCI_PRIMARY_BUS 0x18
#define PCI_COMMAND_IO 1
#define PCI_COMMAND_MEMORY 2
#define PCI_COMMAND_MASTER 4
#define PCI_D0 0
#define PCI_D3cold 4
#define kfree free
struct pci_saved_state {u32 config[16];};
struct pci_dev {u16 vendor,device;u32 live[16],working[16];bool powered,state_saved;int current_state;};
static bool fail_alloc,fail_load,fail_save,fail_read,bad_restore,fail_power,stuck_power;
static unsigned int restores,loads;
static int pci_read_config_dword(struct pci_dev*p,int reg,u32*v) {
 assert(reg==0 || reg==PCI_PRIMARY_BUS);
 if(!p->powered || fail_read) {*v=~0U;return 1;}
 *v=p->live[reg/4];return 0;
}
static int pci_read_config_word(struct pci_dev*p,int reg,u16*v) {
 assert(reg==PCI_COMMAND);
 if(!p->powered || fail_read) {*v=0xffff;return 1;}
 *v=p->live[reg/4]&0xffff;return 0;
}
static int pci_save_state(struct pci_dev*p) {
 if(fail_save)return -EIO;
 if(p->powered)memcpy(p->working,p->live,sizeof(p->live));
 else memset(p->working,0xff,sizeof(p->working));
 p->state_saved=true;return 0;
}
static struct pci_saved_state*pci_store_saved_state(struct pci_dev*p) {
 if(fail_alloc || !p->state_saved)return NULL;
 struct pci_saved_state*s=malloc(sizeof(*s));assert(s);
 memcpy(s->config,p->working,sizeof(s->config));return s;
}
static int pci_load_saved_state(struct pci_dev*p,struct pci_saved_state*s) {
 loads++;p->state_saved=false;if(fail_load)return -EINVAL;
 memcpy(p->working,s->config,sizeof(p->working));p->state_saved=true;return 0;
}
static int pci_set_power_state(struct pci_dev*p,int state) {
 assert(p->powered && p->state_saved && p->working[0]==0x366019e5 && state==PCI_D0);
 if(fail_power)return -EIO;
 if(!stuck_power)p->current_state=state;
 return 0;
}
static void pci_restore_state(struct pci_dev*p) {
 restores++;
 if(p->powered && p->state_saved)memcpy(p->live,p->working,sizeof(p->live));
 p->state_saved=false;
 if(bad_restore)p->live[PCI_PRIMARY_BUS/4]=0;
}
'''
suffix = r'''
static struct pci_dev root;
static struct lya_pcie_root_state state;
static void reset(void) {
 free(state.image);memset(&state,0,sizeof(state));
 root=(struct pci_dev){.vendor=0x19e5,.device=0x3660,.powered=true};
 root.live[0]=0x366019e5;root.live[1]=0x100006;root.live[6]=0x10100;
 fail_alloc=fail_load=fail_save=fail_read=bad_restore=fail_power=stuck_power=false;restores=loads=0;
}
int main(void) {
 reset();assert(lya_pcie_root_restore(&root,&state)==-EINVAL && !restores);
 assert(!lya_pcie_root_save(&root,&state));
 assert(state.image && state.buses==0x10100 && state.command==6);
 /* Generic system PM sees guarded, clock-gated DBI reads as all ones,
  * then consumes its working state on resume. The native image survives. */
 root.powered=false;assert(!pci_save_state(&root));pci_restore_state(&root);
 root.current_state=PCI_D3cold;
 assert(root.working[6]==~0U && !root.state_saved);
 root.powered=true;root.live[6]=0;root.live[1]=0;
 pci_restore_state(&root);assert(root.live[6]==0); /* Previous implementation. */
 assert(!lya_pcie_root_restore(&root,&state));
 assert(root.live[6]==0x10100 && root.live[1]==0x100006 && root.state_saved && root.current_state==PCI_D0);
 /* Even an unconsumed, corrupted working state cannot replace the image. */
 memset(root.working,0xff,sizeof(root.working));root.state_saved=true;
 root.live[6]=0;assert(!lya_pcie_root_restore(&root,&state));
 assert(root.live[6]==0x10100);
 /* A complete fresh save replaces an older image; allocation failure
  * preserves the previous authority and returns before native power-off. */
 struct pci_saved_state*old=state.image;root.live[6]=0x20200;
 fail_alloc=true;assert(lya_pcie_root_save(&root,&state)==-ENOMEM);
 assert(state.image==old && state.buses==0x10100);
 fail_alloc=false;assert(!lya_pcie_root_save(&root,&state));
 assert(state.buses==0x20200);
 reset();fail_read=true;assert(lya_pcie_root_save(&root,&state)==-EIO && !state.image);
 reset();root.live[0]=~0U;assert(lya_pcie_root_save(&root,&state)==-EIO && !state.image);
 reset();root.live[6]=~0U;assert(lya_pcie_root_save(&root,&state)==-EIO && !state.image);
 reset();fail_save=true;assert(lya_pcie_root_save(&root,&state)==-EIO && !state.image);
 reset();assert(!lya_pcie_root_save(&root,&state));fail_load=true;
 assert(lya_pcie_root_restore(&root,&state)==-EINVAL && !restores);
 reset();assert(!lya_pcie_root_save(&root,&state));bad_restore=true;
 assert(lya_pcie_root_restore(&root,&state)==-EIO && loads==1);
 reset();assert(!lya_pcie_root_save(&root,&state));fail_read=true;
 assert(lya_pcie_root_restore(&root,&state)==-EIO);
 reset();assert(!lya_pcie_root_save(&root,&state));root.current_state=PCI_D3cold;fail_power=true;
 assert(lya_pcie_root_restore(&root,&state)==-EIO && !restores);
 reset();assert(!lya_pcie_root_save(&root,&state));root.current_state=PCI_D3cold;stuck_power=true;
 assert(lya_pcie_root_restore(&root,&state)==-EIO && !restores);
 free(state.image);return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='lya-root-state-') as td:
    path = Path(td)
    (path / 'test.c').write_text(prefix + '\n#include "lya-pcie-root-state.h"\n' + suffix)
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                    '-I' + str(ROOT / 'device/huawei/lya/ack/wifi'),
                    str(path / 'test.c'), '-o', str(path / 'test')], check=True)
    subprocess.run([str(path / 'test')], check=True)
print('ACK_PCIE_PRIVATE_ROOT_STATE_HOST_PASS')
