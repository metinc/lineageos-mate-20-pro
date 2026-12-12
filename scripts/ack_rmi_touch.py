"""LYA RMI reset sequencing and shared-bus read recovery."""
from ack_rmi_hwlock import prepare as prepare_hwlock, replace_once


def prepare_irq_handling(text):
    # A held level IRQ can repeatedly fail the same I2C status read.
    before = 'dev_err(dev, "Failed to read irqs, code=%d\\n", error);'
    after = 'dev_err_ratelimited(dev, "Failed to read irqs, code=%d\\n", error);'
    if before in text or after not in text:
        text = replace_once(text, before, after)
    before = '\tret = rmi_process_interrupt_requests(rmi_dev);\n'
    after = before + '''
\t/* IRQF_ONESHOT keeps the level IRQ masked during Huawei's I2C retry delay. */
\tif (ret == -EREMOTEIO && of_machine_is_compatible("huawei,lya"))
\t\tmsleep(25);
'''
    if after in text:
        return text
    return replace_once(text, before, after)


def prepare_read_retry(text):
    before = '\tretval = i2c_transfer(client->adapter, msgs, ARRAY_SIZE(msgs));\n'
    after = before + '''
\t/* Huawei TSKit keeps the firmware-shared semaphore across read retries. */
\tif (retval == -EREMOTEIO && rmi_i2c->hwlock &&
\t    of_machine_is_compatible("huawei,lya")) {
\t\tunsigned int attempt;

\t\tfor (attempt = 1; attempt < 3 && retval == -EREMOTEIO; attempt++) {
\t\t\tmsleep(25);
\t\t\tretval = i2c_transfer(client->adapter, msgs, ARRAY_SIZE(msgs));
\t\t}
\t}
'''
    if after in text:
        return text
    if '\trmi_i2c_hwunlock(rmi_i2c);\n' not in text:
        raise ValueError('Expected the firmware-shared RMI I2C transport')
    return replace_once(text, before, after)


def prepare_i2c_touch_bus(text):
    text = replace_once(text, '#include <linux/module.h>\n',
                        '#include <linux/module.h>\n#include <linux/of.h>\n')
    text = replace_once(text, '#include <linux/pm_runtime.h>\n',
                        '#include <linux/pm_runtime.h>\n#include <linux/property.h>\n')
    start = text.index('\ni2c_dw_xfer(struct i2c_adapter *adap,')
    end = text.index('\nstatic const struct i2c_algorithm i2c_dw_algo', start)
    xfer = text[start:end]
    xfer = replace_once(xfer, '\tint ret;\n', '''\tbool switch_pins = of_machine_is_compatible("huawei,lya") &&
\t\tdevice_property_match_string(dev->dev, "pinctrl-names", PINCTRL_STATE_IDLE) >= 0;
\tint ret;
''')
    xfer = replace_once(xfer, '\tret = i2c_dw_wait_bus_not_busy(dev);\n', '''\t/* Match EMUI's pin handoff while the RMI caller holds semaphore 28. */
\tif (switch_pins) {
\t\tret = pinctrl_select_default_state(dev->dev);
\t\tif (ret)
\t\t\tgoto done;
\t}

\tret = i2c_dw_wait_bus_not_busy(dev);
''')
    xfer = replace_once(xfer, 'done:\n\ti2c_dw_release_lock(dev);\n', '''done:
\tif (switch_pins)
\t\tpinctrl_pm_select_idle_state(dev->dev);
\ti2c_dw_release_lock(dev);
''')
    text = text[:start] + xfer + text[end:]

    anchor = 'static void i2c_dw_xfer_init(struct dw_i2c_dev *dev)\n'
    text = replace_once(text, anchor, '''static bool i2c_dw_lya_touch(struct dw_i2c_dev *dev)
{
\treturn of_device_is_compatible(dev->dev->of_node, "huawei,lya-touch-i2c");
}

static void i2c_dw_lya_touch_rx_fifo(struct dw_i2c_dev *dev)
{
\tunsigned int threshold = min_t(unsigned int, dev->rx_fifo_depth - 1, 15);
\tint i;

\t/* A block read needs its length byte before queuing further reads. */
\tfor (i = 0; i < dev->msgs_num; i++) {
\t\tif (dev->msgs[i].flags & I2C_M_RECV_LEN) {
\t\t\tthreshold = 0;
\t\t\tbreak;
\t\t}
\t}
\tregmap_write(dev->map, DW_IC_RX_TL, threshold);
}

''' + anchor)
    anchor = '\t/* If the slave address is ten bit address, enable 10BITADDR */\n'
    text = replace_once(text, anchor, '''\tif (i2c_dw_lya_touch(dev))
\t\ti2c_dw_lya_touch_rx_fifo(dev);

''' + anchor)
    anchor = '\tif (dev->msg_write_idx == dev->msgs_num)\n\t\tintr_mask &= ~DW_IC_INTR_TX_EMPTY;\n'
    text = replace_once(text, anchor, '''\t/* The next RX interrupt will refill TX when the receive FIFO has room. */
\tif (dev->msg_write_idx == dev->msgs_num ||
\t    (dev->rx_outstanding >= dev->rx_fifo_depth && i2c_dw_lya_touch(dev)))
\t\tintr_mask &= ~DW_IC_INTR_TX_EMPTY;
''')
    anchor = '\tif (stat & DW_IC_INTR_RX_FULL)\n\t\ti2c_dw_read(dev);\n'
    text = replace_once(text, anchor, '''\tif (stat & DW_IC_INTR_RX_FULL) {
\t\tbool refill = dev->rx_outstanding >= dev->rx_fifo_depth &&
\t\t\t      dev->msg_write_idx < dev->msgs_num && i2c_dw_lya_touch(dev);

\t\ti2c_dw_read(dev);
\t\tif (refill && !(stat & DW_IC_INTR_STOP_DET))
\t\t\tstat |= DW_IC_INTR_TX_EMPTY;
\t} else if ((stat & DW_IC_INTR_STOP_DET) && dev->rx_outstanding &&
\t\t   i2c_dw_lya_touch(dev)) {
\t\tunsigned int dummy;

\t\t/* Short reads can end below the watermark. Clear STOP after draining. */
\t\ti2c_dw_read(dev);
\t\tif (!dev->rx_outstanding)
\t\t\tregmap_read(dev->map, DW_IC_CLR_STOP_DET, &dummy);
\t}
''')
    return text


def prepare(source):
    text = prepare_hwlock(source).decode()
    text = replace_once(text, '#include <linux/hwspinlock.h>\n',
                        '#include <linux/hwspinlock.h>\n#include <linux/gpio/consumer.h>\n')
    text = replace_once(text, '\tstruct hwspinlock *hwlock;\n',
                        '\tstruct hwspinlock *hwlock;\n\tstruct gpio_desc *reset_gpio;\n')
    anchor = '#define RMI_PAGE_SELECT_REGISTER 0xff\n'
    text = replace_once(text, anchor, '''/* Huawei LYA: high 1ms, low 300us, high; then allow firmware startup. */
static int rmi_i2c_gpio_reset(struct rmi_i2c_xport *rmi_i2c)
{
\tint ret;

\tif (!rmi_i2c->reset_gpio)
\t\treturn 0;
\tmutex_lock(&rmi_i2c->page_mutex);
\tret = rmi_i2c_hwlock(rmi_i2c);
\tif (ret)
\t\tgoto exit;
\t/* Logical zero is physical high for the active-low reset GPIO. */
\tret = gpiod_direction_output(rmi_i2c->reset_gpio, 0);
\tif (!ret) {
\t\tusleep_range(1000, 1500);
\t\tgpiod_set_value_cansleep(rmi_i2c->reset_gpio, 1);
\t\tusleep_range(300, 500);
\t\tgpiod_set_value_cansleep(rmi_i2c->reset_gpio, 0);
\t\tmsleep(100);
\t\trmi_i2c->page = -1;
\t}
\trmi_i2c_hwunlock(rmi_i2c);
exit:
\tmutex_unlock(&rmi_i2c->page_mutex);
\treturn ret;
}

''' + anchor)
    anchor = '\trmi_i2c->supplies[0].supply = "vdd";\n'
    text = replace_once(text, anchor, '''\trmi_i2c->reset_gpio = devm_gpiod_get_optional(&client->dev, "reset", GPIOD_ASIS);
\tif (IS_ERR(rmi_i2c->reset_gpio))
\t\treturn dev_err_probe(&client->dev, PTR_ERR(rmi_i2c->reset_gpio), "reset GPIO unavailable\\n");

''' + anchor)
    anchor = '\tmutex_init(&rmi_i2c->page_mutex);\n'
    text = replace_once(text, anchor, anchor + '''
\terror = rmi_i2c_gpio_reset(rmi_i2c);
\tif (error)
\t\treturn error;
''')
    # Resume after a real supply cycle must invalidate the cached register page
    # and allow the same hardware startup as probe.
    start = text.index('static int rmi_i2c_resume(')
    end = text.index('static int rmi_i2c_runtime_suspend(', start)
    block = text[start:end]
    anchor = '\tmsleep(rmi_i2c->startup_delay);\n'
    block = replace_once(block, anchor, anchor + '''
\tret = rmi_i2c_gpio_reset(rmi_i2c);
\tif (ret) {
\t\tregulator_bulk_disable(ARRAY_SIZE(rmi_i2c->supplies), rmi_i2c->supplies);
\t\treturn ret;
\t}
''')
    return prepare_read_retry(text[:start] + block + text[end:]).encode()
