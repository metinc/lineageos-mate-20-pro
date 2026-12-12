"""Opt-in mailbox 14 GPU power interface on the existing IPC owner."""
from pathlib import Path

from ack_rmi_hwlock import replace_once

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / 'device/huawei/lya/ack/gpu/lya-gpu-power-core.h'
VOTE = ROOT / 'device/huawei/lya/ack/gpu/lya-gpu-vote.h'
API = '''
/* Fixed GPU enable/disable messages; callers must serialize power lifetime. */
struct lya_usb_voltage *devm_lya_gpu_power_get(struct device *consumer);
int lya_gpu_power_set(struct lya_usb_voltage *v, bool enable);
int lya_gpu_vote_min(struct lya_usb_voltage *v, unsigned int *result_khz);
'''
IMPLEMENTATION = '''
struct lya_usb_voltage *devm_lya_gpu_power_get(struct device *consumer)
{
\tstruct lya_usb_voltage *v = devm_lya_voltage_get(consumer, "hisilicon,gpu-power-owner");

\tif (IS_ERR(v))
\t\treturn v;
\treturn v->gpu_power_enabled ? v : ERR_PTR(-ENODEV);
}
EXPORT_SYMBOL_GPL(devm_lya_gpu_power_get);

int lya_gpu_power_set(struct lya_usb_voltage *v, bool enable)
{
\tint ret;

\tif (!v)
\t\treturn -EINVAL;
\tmutex_lock(&v->mutex);
\tif (!v->gpu_power_enabled || v->gpu_power_faulted) {
\t\tret = -EIO;
\t\tgoto out;
\t}
\tif (v->gpu_power_on == enable) {
\t\tret = 0;
\t\tgoto out;
\t}
\tret = lya_gpu_power_request(&v->io, &v->gpu_power_state, enable);
\tif (ret) {
\t\tv->gpu_power_faulted = true;
\t\tdev_err(v->dev, "GPU power request failed %d mode=%#x response=%#x status=%#x\\n",
\t\t\tret, v->gpu_power_state.mode, v->gpu_power_state.response,
\t\t\tv->gpu_power_state.status);
\t} else {
\t\tv->gpu_power_on = enable;
\t}
out:
\tmutex_unlock(&v->mutex);
\treturn ret;
}
EXPORT_SYMBOL_GPL(lya_gpu_power_set);

int lya_gpu_vote_min(struct lya_usb_voltage *v, unsigned int *result_khz)
{
\tu32 encoded, readback;
\tint ret;

\tif (!v || !result_khz)
\t\treturn -EINVAL;
\tret = lya_gpu_min_vote(LYA_GPU_SELECTED_KHZ, &encoded);
\tif (ret)
\t\treturn ret;
\tmutex_lock(&v->mutex);
\tif (!v->gpu_power_enabled || v->gpu_power_faulted) {
\t\tret = -EIO;
\t\tgoto out;
\t}
\twritel(encoded, v->pmctrl + LYA_GPU_VOTE_REG);
\treadback = readl(v->pmctrl + LYA_GPU_VOTE_REG);
\tif ((readback & 0xff) != (encoded & 0xff)) {
\t\tv->gpu_power_faulted = true;
\t\tret = -EIO;
\t\tgoto out;
\t}
\t*result_khz = lya_gpu_vote_result(readl(v->pmctrl + LYA_GPU_RESULT_REG));
out:
\tmutex_unlock(&v->mutex);
\treturn ret;
}
EXPORT_SYMBOL_GPL(lya_gpu_vote_min);
'''


def prepare(overlays):
    """Add the provider only; a board DT opt-in and consumer are still needed."""
    overlays['drivers/soc/hisilicon/lya-gpu-power-core.h'] = CORE.read_bytes()
    overlays['drivers/soc/hisilicon/lya-gpu-vote.h'] = VOTE.read_bytes()
    name = 'drivers/soc/hisilicon/lya-usb-voltage.c'
    text = replace_once(overlays[name].decode(), '#include "lya-usb-voltage.h"\n',
                        '#include "lya-usb-voltage.h"\n#include "lya-gpu-power-core.h"\n'
                        '#include "lya-gpu-vote.h"\n')
    text = replace_once(text, '\tbool cfc_failed;\n',
                        '\tbool cfc_failed;\n\tbool gpu_power_enabled;\n'
                        '\tbool gpu_power_faulted;\n\tbool gpu_power_on;\n'
                        '\tstruct lya_gpu_power_state gpu_power_state;\n')
    text = replace_once(text, 'static int lya_voltage_probe(struct platform_device *pdev)',
                        IMPLEMENTATION + '\nstatic int lya_voltage_probe(struct platform_device *pdev)')
    text = replace_once(text, '\tv->dev = dev;\n',
                        '\tv->dev = dev;\n\tv->gpu_power_enabled = '
                        'of_property_read_bool(dev->of_node, "huawei,enable-gpu-power");\n')
    overlays[name] = text.encode()
    for name in ('drivers/soc/hisilicon/lya-usb-voltage.h',
                 'include/linux/soc/hisilicon/lya-usb-voltage.h'):
        overlays[name] = replace_once(overlays[name].decode(), '\n#endif', API + '\n#endif').encode()
    return [Path(__file__).resolve(), ROOT / 'scripts/ack_rmi_hwlock.py', CORE, VOTE]
