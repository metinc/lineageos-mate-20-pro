"""Keep independently finalized LYA JIT programs in separate VM allocations."""


def patch_core(text):
    old = '#define BPF_PROG_CHUNK_SHIFT\t6\n'
    assert text.count(old) == 1
    text = text.replace(old, '''/* HHEE finalizes permissions for whole physical pages. Do not put a
 * later program's writable staging destination in an authorized code page.
 */
#ifdef CONFIG_HUAWEI_LYA_HHEE_JIT
#define BPF_PROG_CHUNK_SHIFT PAGE_SHIFT
#else
#define BPF_PROG_CHUNK_SHIFT\t6
#endif
''')
    old = '#ifdef PMD_SIZE\n'
    assert text.count(old) == 1
    text = text.replace(old, '''#ifdef CONFIG_HUAWEI_LYA_HHEE_JIT
/* A one-page pack has one slot. Freeing it tears down its VM mapping;
 * a live neighboring program cannot keep a freed protected slot around.
 * Larger programs use the existing dedicated-allocation path.
 */
#define BPF_PROG_PACK_SIZE PAGE_SIZE
#elif defined(PMD_SIZE)
''')
    old = '\tptr = bpf_arch_text_copy(ro_header, rw_header, rw_header->size);\n\n\tkvfree(rw_header);'
    assert text.count(old) == 1
    return text.replace(old, '''\tptr = bpf_arch_text_copy(ro_header, rw_header, rw_header->size);

#ifdef CONFIG_HUAWEI_LYA_HHEE_JIT
\t/* HHEE may reject a write while the EL1 text-copy helper reports
\t * success. Check the complete image before discarding trusted size.
\t * Never free or authorize using an unchanged BRK-filled RO header.
\t */
\tif (IS_ERR(ptr) || memcmp(ro_header, rw_header, rw_header->size)) {
\t\tu32 size = rw_header->size;
\t\tint error = IS_ERR(ptr) ? PTR_ERR(ptr) : -EIO;

\t\tpr_err("LYA_HHEE_JIT code copy readback failed: %d\\n", error);
\t\tbpf_prog_pack_free(ro_header, size);
\t\tbpf_jit_uncharge_modmem(size);
\t\tkvfree(rw_header);
\t\treturn error;
\t}
#endif
\tkvfree(rw_header);''')
