#define __ASSEMBLY__ 1
#define LYA_BC_TABLES_LINKED_IMAGE_BASE 0xffffff8008080000
#include "lya-boot-capture-tables.h"
.text
.global _text, _start, _end, __primary_switched, table_entry, table_end, unused_entry, unused_end
_text:
_start:
__primary_switched:
table_entry:
    lya_bc_extra_capture LYA_BC_PRE_ENABLE, LYA_BC_PRE_ENABLE
table_end:
    b table_end
unused_entry:
    lya_bc_extra_capture LYA_BC_ENTRY, LYA_BC_ENTRY
unused_end:
    b unused_end
.ltorg
