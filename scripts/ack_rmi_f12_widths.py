"""Optional Synaptics protocol-2 width decoding; XY/pressure remain upstream."""
from ack_rmi_hwlock import replace_once


def prepare(source):
    text = source.decode()
    text = replace_once(text, '#include <linux/rmi.h>\n',
                        '#include <linux/rmi.h>\n#include <linux/of.h>\n')
    text = replace_once(text, '\tbool has_dribble;\n',
                        '\tbool has_dribble;\n\tbool packed_widths;\n')
    text = replace_once(text, '\t\tobj->wx = data1[6];\n\t\tobj->wy = data1[7];\n', '''\t\tif (f12->packed_widths) {
\t\t\t/* Protocol 2: byte6 is edge width, byte7 packs Wx/Wy. */
\t\t\tobj->wx = data1[7] & 0x0f;
\t\t\tobj->wy = data1[7] >> 4;
\t\t} else {
\t\t\tobj->wx = data1[6];
\t\t\tobj->wy = data1[7];
\t\t}
''')
    anchor = '\tf12->has_dribble = !!(buf & BIT(3));\n'
    text = replace_once(text, anchor, anchor + '\tf12->packed_widths = of_property_read_bool(fn->dev.of_node, "syna,packed-widths");\n')
    return text.encode()
