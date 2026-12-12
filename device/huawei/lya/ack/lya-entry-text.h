/* SPDX-License-Identifier: GPL-2.0-only */
#ifdef CONFIG_HUAWEI_LYA_DIAG
/* Primary boot diagnostics: default MMU-off, mapped=1 after enable; x4..x18 scratch. */
.macro lya_entry_checkpoint row, text, mapped=0
    mrs x18, nzcv
    mov w4, #\row
    adrp x16, .Llya_message\@
    add x16, x16, :lo12:.Llya_message\@
    adr x17, .Llya_continue\@
    .if \mapped
    b lya_entry_text_mapped
    .else
    b lya_entry_text
    .endif
.Llya_continue\@:
    .pushsection .rodata,"a"
.Llya_message\@:
    .asciz "\text"
    .popsection
.endm
#else
.macro lya_entry_checkpoint row, text, mapped=0
.endm
#endif
