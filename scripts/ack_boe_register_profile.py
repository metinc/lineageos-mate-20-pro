"""Read the compiled registers from a BOE scanout profile for source comparisons."""
from pathlib import Path
import subprocess
import tempfile


def registers(header: Path, table: str, fhd: bool):
    source = f'''
#include <errno.h>
#include <stdio.h>
#include "{header.name}"
int main(void)
{{
    for (unsigned i = 0; i < sizeof({table}) / sizeof({table}[0]); i++)
        printf("%x %x\\n", {table}[i].offset, {table}[i].value);
    return 0;
}}
'''
    with tempfile.TemporaryDirectory() as tmp:
        binary = Path(tmp) / 'registers'
        subprocess.run(['cc', '-std=c11', '-Wall', '-Werror', '-x', 'c', '-',
                        '-I', str(header.parent), f'-DLYA_BOE_FHD_SCANOUT={int(fhd)}',
                        '-o', str(binary)], input=source, text=True, check=True)
        rows = subprocess.check_output([binary], text=True).splitlines()
    return [(int(offset, 16), 0xffffffff, int(value, 16))
            for offset, value in (line.split() for line in rows)]
