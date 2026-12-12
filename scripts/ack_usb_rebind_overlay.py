#!/usr/bin/env python3
"""Apply guarded UDC suspend/rebind integration to the locked ACK source."""


def transform(text):
    changes = (
        ('#include <linux/workqueue.h>\n',
         '#include <linux/workqueue.h>\n#include <linux/pm.h>\n#include <linux/property.h>\n'),
        ('\tbool\t\t\t\tallow_connect;\n',
         '\tbool\t\t\t\tallow_connect;\n'
         '\tbool\t\t\t\trebind_after_suspend;\n'
         '\tbool\t\t\t\trebind_pending;\n'),
        ('static int gadget_bind_driver(struct device *dev)\n',
         '#include "udc-rebind-suspend.inc"\n\n'
         'static int gadget_bind_driver(struct device *dev)\n'),
        ('\tret = usb_udc_connect_control_locked(udc);\n'
         '\tif (ret)\n\t\tgoto err_connect_control;\n',
         '\tret = usb_udc_connect_control_locked(udc);\n'
         '\tif (ret)\n\t\tgoto err_connect_control;\n'
         '\tusb_udc_rebind_complete_locked(udc);\n'),
        ('\tdevice_initialize(&udc->dev);\n',
         '\t/* Preserve explicit controller policy across UDC replacement. */\n'
         '\tudc->rebind_after_suspend = device_property_read_bool(gadget->dev.parent,\n'
         '\t\t\t\t\t\t       "huawei,rebind-after-suspend");\n'
         '\tdevice_initialize(&udc->dev);\n'),
        ('\t&dev_attr_soft_connect.attr,\n',
         '\t&dev_attr_soft_connect.attr,\n'
         '\t&dev_attr_rebind_after_suspend.attr,\n'),
        ('\t.name = "gadget",\n',
         '\t.name = "gadget",\n'
         '\t.pm = pm_sleep_ptr(&gadget_rebind_pm_ops),\n'),
    )
    for before, after in changes:
        if text.count(before) != 1 or after in text:
            raise ValueError('Unexpected ACK UDC anchor: ' + repr(before))
        text = text.replace(before, after)
    return text
