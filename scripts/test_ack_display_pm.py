#!/usr/bin/env python3
"""Compile real PM callbacks; verify snapshot ownership and hardware-fault gates."""
from pathlib import Path
import subprocess,tempfile
ROOT=Path(__file__).resolve().parents[1]
s=(ROOT/'device/huawei/lya/ack/display/lya-dss-pm.inc').read_text()
s=s[:s.index('static DEFINE_SIMPLE_DEV_PM_OPS')]
CODE=r'''
#include <assert.h>
#include <stdbool.h>
#include <errno.h>
#define READ_ONCE(x) (x)
#define dev_info(...) ((void)0)
struct drm_device {struct {void *suspend_state;} mode_config;};
struct lya_boot_display {struct {struct drm_device dev;} sysfb;bool faulted;};
struct device {struct lya_boot_display *data;};
static void *dev_get_drvdata(struct device *d) {return d->data;}
static unsigned int suspends,resumes;
static int suspend_error,resume_error;
static bool suspend_fault,resume_fault;
static struct lya_boot_display l;
static int snapshot;
static int drm_mode_config_helper_suspend(struct drm_device *d) {
 assert(!d->mode_config.suspend_state);suspends++;
 if(!suspend_error)d->mode_config.suspend_state=&snapshot;
 l.faulted=suspend_fault;return suspend_error;
}
static int drm_mode_config_helper_resume(struct drm_device *d) {
 assert(d->mode_config.suspend_state==&snapshot);resumes++;
 d->mode_config.suspend_state=0;l.faulted=resume_fault;return resume_error;
}
''' + s + r'''
int main(void) {
 struct device d={&l};struct drm_device *drm=&l.sysfb.dev;
 assert(lya_display_pm_resume(&d)==-EINVAL && !resumes);
 assert(!lya_display_pm_suspend(&d) && suspends==1 && drm->mode_config.suspend_state==&snapshot);
 assert(lya_display_pm_suspend(&d)==-EBUSY && suspends==1);
 assert(!lya_display_pm_resume(&d) && resumes==1 && !drm->mode_config.suspend_state);
 suspend_error=-EBUSY;assert(lya_display_pm_suspend(&d)==-EBUSY && !drm->mode_config.suspend_state);
 assert(lya_display_pm_resume(&d)==-EINVAL && resumes==1);
 suspend_error=0;suspend_fault=true;
 assert(lya_display_pm_suspend(&d)==-EIO && drm->mode_config.suspend_state==&snapshot);
 assert(lya_display_pm_resume(&d)==-EIO && resumes==1 && drm->mode_config.suspend_state==&snapshot);
 unsigned int calls=suspends;assert(lya_display_pm_suspend(&d)==-EIO && suspends==calls);
 /* Model a fresh device after reboot; never clear a live hardware fault to retry. */
 l=(struct lya_boot_display){0};suspend_fault=false;
 assert(!lya_display_pm_suspend(&d));resume_error=-ETIMEDOUT;
 assert(lya_display_pm_resume(&d)==-ETIMEDOUT && !drm->mode_config.suspend_state);
 assert(!lya_display_pm_suspend(&d));resume_error=0;resume_fault=true;
 assert(lya_display_pm_resume(&d)==-EIO && l.faulted && !drm->mode_config.suspend_state);
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='lya-display-pm-') as td:
 p=Path(td);(p/'test.c').write_text(CODE)
 subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror',str(p/'test.c'),'-o',str(p/'test')],check=True)
 subprocess.run([str(p/'test')],check=True)
print('ACK_DISPLAY_PM_HOST_PASS')
