"""Add optional firmware-shared I2C ownership to pinned upstream RMI4.

Huawei's LYA TSKit serializes touch transfers with PCTRL hardware lock 28.
Use the public ACK hwspinlock API, retain page_mutex for local serialization,
and never disable interrupts while an I2C transaction may sleep.
"""


def replace_once(text, before, after):
    if text.count(before) != 1:
        raise ValueError('RMI4 source anchor changed: ' + repr(before[:100]))
    return text.replace(before, after)


def prepare(source):
    text = source.decode()
    text = replace_once(text, '#include <linux/i2c.h>\n',
                        '#include <linux/i2c.h>\n#include <linux/hwspinlock.h>\n')
    text = replace_once(text, '\tstruct mutex page_mutex;\n',
                        '\tstruct mutex page_mutex;\n\tstruct hwspinlock *hwlock;\n')
    anchor = '#define RMI_PAGE_SELECT_REGISTER 0xff\n'
    text = replace_once(text, anchor, '''/*
 * page_mutex serializes local callers. RAW keeps IRQs/preemption enabled while
 * I2C waits for completion; the remote owner is protected by the HW semaphore.
 * Bound firmware ownership waits rather than Huawei's 100-second busy loop.
 */
static int rmi_i2c_hwlock(struct rmi_i2c_xport *rmi_i2c)
{
\tif (!rmi_i2c->hwlock)
\t\treturn 0;
\treturn hwspin_lock_timeout_raw(rmi_i2c->hwlock, 1000);
}

static void rmi_i2c_hwunlock(struct rmi_i2c_xport *rmi_i2c)
{
\tif (rmi_i2c->hwlock)
\t\thwspin_unlock_raw(rmi_i2c->hwlock);
}

''' + anchor)
    # Patch each transfer separately so allocation failure never unlocks an
    # unacquired semaphore, while page-select and transfer errors always do.
    for name, following in (('write_block', 'read_block'),
                            ('read_block', None)):
        start = text.index('static int rmi_i2c_' + name + '(')
        end = text.index('static int rmi_i2c_' + following + '(', start) if following else text.index('static const struct rmi_transport_ops', start)
        block = text[start:end]
        anchor = '\tif (RMI_I2C_PAGE(addr) != rmi_i2c->page) {\n'
        block = replace_once(block, anchor, '''\tretval = rmi_i2c_hwlock(rmi_i2c);
\tif (retval)
\t\tgoto exit;

''' + anchor)
        block = replace_once(block, '\t\tif (retval)\n\t\t\tgoto exit;\n',
                             '\t\tif (retval)\n\t\t\tgoto exit_hwlock;\n')
        block = replace_once(block, '\nexit:\n', '\nexit_hwlock:\n\trmi_i2c_hwunlock(rmi_i2c);\nexit:\n')
        text = text[:start] + block + text[end:]
    anchor = '\trmi_i2c->supplies[0].supply = "vdd";\n'
    text = replace_once(text, anchor, '''\tif (of_find_property(client->dev.of_node, "hwlocks", NULL)) {
\t\tif (!IS_ENABLED(CONFIG_HWSPINLOCK))
\t\t\treturn -EOPNOTSUPP;
\t\terror = of_hwspin_lock_get_id(client->dev.of_node, 0);
\t\tif (error < 0)
\t\t\treturn dev_err_probe(&client->dev, error, "hardware lock unavailable\\n");
\t\trmi_i2c->hwlock = devm_hwspin_lock_request_specific(&client->dev, error);
\t\tif (IS_ERR(rmi_i2c->hwlock))
\t\t\treturn PTR_ERR(rmi_i2c->hwlock);
\t\tif (!rmi_i2c->hwlock)
\t\t\treturn -EBUSY;
\t}

''' + anchor)
    anchor = '\terror = rmi_set_page(rmi_i2c, 0);\n'
    text = replace_once(text, anchor, '''\tmutex_lock(&rmi_i2c->page_mutex);
\terror = rmi_i2c_hwlock(rmi_i2c);
\tif (!error) {
\t\terror = rmi_set_page(rmi_i2c, 0);
\t\trmi_i2c_hwunlock(rmi_i2c);
\t}
\tmutex_unlock(&rmi_i2c->page_mutex);
''')
    return text.encode()
