#!/usr/bin/env python3
"""Exercise ACK's actual PCI D3 transition and lost-bridge handling."""
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
KERNEL = ROOT / 'work/kernel-ack-6.18/keymint-kernel'


def function(path, name):
    text = path.read_text()
    start = text.index('static ' + name)
    brace = text.index('{', start)
    depth = 1
    end = brace + 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[start:end]


transition = function(KERNEL / 'drivers/pci/pci.c', 'int __pci_set_power_state(')
bridge_resume = function(KERNEL / 'drivers/pci/pci-driver.c',
                         'void pci_pm_bridge_power_up_actions(')
host_source = ROOT / 'device/huawei/lya/ack/wifi/lya-pcie-host.c'
host_prepare = function(host_source, 'int lya_pcie_prepare(')
host_complete = function(host_source, 'void lya_pcie_complete(')
prefix = r'''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <errno.h>
typedef int pci_power_t;
enum {PCI_D0,PCI_D1,PCI_D2,PCI_D3hot,PCI_D3cold};
#define PCI_DEV_FLAGS_NO_D3 2
#define PCI_DEVFN(slot, fn) (((slot) << 3) | (fn))
#define PCI_VENDOR_ID_HUAWEI 0x19e5
struct device {void *drvdata;bool syscore;};
struct pci_dev;
struct pci_bus {struct pci_dev*child;};
struct pci_dev {
 pci_power_t current_state;
 unsigned int dev_flags, references;
 unsigned short vendor, device;
 struct pci_bus *subordinate;
 bool disconnected;
 struct device dev;
};
struct bridge {struct pci_bus *bus;};
struct lya_pcie_host {
 bool enumerated, enumerating, faulted;
 struct {bool ready;} init;
 struct {void *image;} root_state;
 struct {struct {struct {struct bridge *bridge;} pp;} pci;} dw;
 struct pci_dev *closed_pm_root, *closed_pm_endpoint;
};
static bool lya_host_lock;
static void mutex_lock(bool *lock) {assert(!*lock);*lock=true;}
static void mutex_unlock(bool *lock) {assert(*lock);*lock=false;}
static void *dev_get_drvdata(struct device *dev) {return dev->drvdata;}
static struct pci_dev *pci_get_slot(struct pci_bus *bus, unsigned int slot) {
 assert(slot==0 && lya_host_lock);
 if(bus->child)bus->child->references++;
 return bus->child;
}
static void pci_dev_put(struct pci_dev *dev) {
 if(dev) {assert(dev->references);dev->references--;}
}
static void dev_pm_syscore_device(struct device *dev, bool enabled) {dev->syscore=enabled;}
static bool accessible;
static unsigned int pmcsr_accesses,waits;
static bool pci_no_d1d2(struct pci_dev*d) {(void)d;return false;}
static int pci_set_full_power_state(struct pci_dev*d,bool locked) {
 (void)locked;pmcsr_accesses++;
 if(!accessible)return -EIO;
 d->current_state=PCI_D0;return 0;
}
static int pci_set_low_power_state(struct pci_dev*d,pci_power_t state,bool locked) {
 (void)locked;pmcsr_accesses++;
 if(!accessible) {d->current_state=PCI_D3cold;return -EIO;}
 d->current_state=state;return 0;
}
static int pci_platform_power_transition(struct pci_dev*d,pci_power_t state) {(void)d;(void)state;return -EOPNOTSUPP;}
static void __pci_bus_set_current_state(struct pci_bus*b,pci_power_t state,bool locked) {
 (void)locked;b->child->current_state=state;
}
static int pci_bridge_wait_for_secondary_bus(struct pci_dev*d,char*reason) {
 (void)d;(void)reason;waits++;return accessible?0:-ENOTTY;
}
static int pci_dev_set_disconnected(struct pci_dev*d,void*arg) {(void)arg;d->disconnected=true;return 0;}
static void pci_walk_bus(struct pci_bus*b,int(*fn)(struct pci_dev*,void*),void*arg) {fn(b->child,arg);}
static void pci_resume_bus(struct pci_bus*b) {(void)b;}
'''
suffix = r'''
static void test_closed_pm(void) {
 struct pci_dev endpoint={.vendor=PCI_VENDOR_ID_HUAWEI,.device=0x1103};
 struct pci_bus downstream={.child=&endpoint};
 struct pci_dev root={.vendor=PCI_VENDOR_ID_HUAWEI,.device=0x3680,.subordinate=&downstream};
 struct pci_bus primary={.child=&root};
 struct bridge bridge={.bus=&primary};
 struct lya_pcie_host host={.dw.pci.pp.bridge=&bridge};
 struct device parent={.drvdata=&host};

 assert(!lya_pcie_prepare(&parent) && !root.dev.syscore && !endpoint.dev.syscore);
 host.enumerated=true;host.init.ready=true;
 assert(!lya_pcie_prepare(&parent) && !root.dev.syscore && !endpoint.dev.syscore);
 lya_pcie_complete(&parent);
 host.init.ready=false;
 assert(lya_pcie_prepare(&parent)==-EIO);
 host.root_state.image=&host;host.enumerating=true;
 assert(lya_pcie_prepare(&parent)==-EBUSY);
 host.enumerating=false;host.faulted=true;
 assert(lya_pcie_prepare(&parent)==-EIO);
 host.faulted=false;downstream.child=NULL;
 assert(lya_pcie_prepare(&parent)==-ENODEV && !root.references);
 downstream.child=&endpoint;endpoint.device=0;
 assert(lya_pcie_prepare(&parent)==-ENODEV && !root.references && !endpoint.references);
 endpoint.device=0x1103;

 /* The initial failed resume can cache D3cold with or without NO_D3.
  * Skip the bus callbacks on consecutive sleeps while the link is down. */
 accessible=false;pmcsr_accesses=waits=0;root.current_state=PCI_D3cold;
 for(unsigned int cycle=0;cycle<3;cycle++) {
  assert(!lya_pcie_prepare(&parent));
  assert(root.dev.syscore && endpoint.dev.syscore);
  assert(root.references==1 && endpoint.references==1);
  if(!root.dev.syscore)pci_pm_bridge_power_up_actions(&root);
  assert(!waits && !endpoint.disconnected);
  lya_pcie_complete(&parent);
  assert(!root.dev.syscore && !endpoint.dev.syscore);
  assert(!root.references && !endpoint.references && !host.closed_pm_root);
 }
 host.init.ready=true;
 assert(!lya_pcie_prepare(&parent) && !root.dev.syscore && !endpoint.dev.syscore);
}
int main(void) {
 for(unsigned int native=0;native<2;native++) {
  struct pci_dev endpoint={.current_state=PCI_D0};
  struct pci_bus bus={.child=&endpoint};
  struct pci_dev root={.current_state=PCI_D0,.subordinate=&bus};
  accessible=false;pmcsr_accesses=waits=0;
  if(native)root.dev_flags|=PCI_DEV_FLAGS_NO_D3;
  int ret=__pci_set_power_state(&root,PCI_D3hot,false);
  bool skip_bus_pm=root.current_state==PCI_D0;
  pci_power_t prev=root.current_state;
  /* pci_pm_resume_noirq invokes this for a D3cold bridge unless bus PM
   * was skipped. That path disconnects an intentionally powered-off EP. */
  if(!skip_bus_pm && prev==PCI_D3cold)pci_pm_bridge_power_up_actions(&root);
  if(native) {
   assert(!ret && !pmcsr_accesses && !waits && !endpoint.disconnected);
   assert(root.current_state==PCI_D0 && skip_bus_pm);
   assert(!__pci_set_power_state(&root,PCI_D3cold,false) && !pmcsr_accesses);
  } else {
   assert(ret==-EIO && pmcsr_accesses==1 && waits==1 && endpoint.disconnected);
   assert(root.current_state==PCI_D3cold);
  }
 }
 test_closed_pm();
 return 0;
}
'''
assert 'root->dev_flags |= PCI_DEV_FLAGS_NO_D3;' in host_source.read_text()
assert 'host->faulted || host->enumerating || host->closed_pm_root' in host_source.read_text()
with tempfile.TemporaryDirectory(prefix='lya-pci-native-pm-') as td:
    path = Path(td)
    (path / 'test.c').write_text('\n'.join(
        (prefix, transition, bridge_resume, host_prepare, host_complete, suffix)))
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                    str(path / 'test.c'), '-o', str(path / 'test')], check=True)
    subprocess.run([str(path / 'test')], check=True)
print('ACK_PCIE_NATIVE_PM_CORE_HOST_PASS')
