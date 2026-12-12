static void reset(void)
{
    check(allocation==NULL && binary_pages==0);
    memset(&original,0,sizeof(original));memset(&clone,0,sizeof(clone));
    memset(&auxiliary,0,sizeof(auxiliary));memset(hvc_args,0,sizeof(hvc_args));
    original.len=8;original.pages=1;original.bpf_func=(void *)interpreter;original.aux=&auxiliary;
    clone=original;auxiliary.prog=&original;auxiliary.user=&user;user.pages=1;
    hhee_enabled=HHEE_ENABLE;hvc_result=0;ro_result=rw_result=0;
    do_clone=alloc_fail=offset_fail=0;bpf_jit_enable=1;during_compile=false;
    log_count=warning_count=0;event_count=0;events[0]=0;locally_readonly=false;
    binary_free_count=clone_free_count=offset_free_count=charge_released=0;generated_image=NULL;
}
static unsigned occurrences(char c)
{unsigned n=0;for(unsigned i=0;i<event_count;i++)n+=events[i]==c;return n;}
static void helper_cases(void)
{
#ifdef CONFIG_HISI_HHEE_TOKEN
    reset();check(hhee_lkm_text_update((void *)0x10000,2*PAGE_SIZE)==0);
    check(occurrences('H')==1 && hvc_args[1]==0x10000 && hvc_args[2]==2*PAGE_SIZE);
    reset();hvc_result=~0UL;check(hhee_lkm_text_update((void *)0x10000,PAGE_SIZE)==-EACCES);
    check(occurrences('H')==1 && log_count==1);
    reset();check(hhee_lkm_text_update(NULL,PAGE_SIZE)==-EINVAL);check(occurrences('H')==0);
    reset();check(hhee_lkm_text_update((void *)0x10000,0)==-EINVAL);check(occurrences('H')==0);
    reset();hhee_enabled=0;check(hhee_lkm_text_update((void *)0x10000,PAGE_SIZE)==0);check(occurrences('H')==0);
#else
    reset();check(hhee_lkm_text_update((void *)0x10000,PAGE_SIZE)==0);check(occurrences('H')==0);
#endif
}
static void driver_case(int blinded,int ro_error,unsigned long hvc_error,int rw_error,
                        int enabled,int no_image,int no_offsets,int jit_enabled)
{
    reset();do_clone=blinded;ro_result=ro_error;hvc_result=hvc_error;rw_result=rw_error;
    hhee_enabled=enabled;alloc_fail=no_image;offset_fail=no_offsets;bpf_jit_enable=jit_enabled;
    during_compile=true;
    struct bpf_prog *ret=bpf_int_jit_compile(&original);
    during_compile=false;
    bool finalized=jit_enabled && !ro_error && !no_image && !no_offsets;
#ifdef CONFIG_HISI_HHEE_TOKEN
    finalized=finalized && (!enabled || !hvc_error);
#endif
    if(finalized) {
        check(ret==(blinded?&clone:&original));check(ret->jited && ret->bpf_func==generated_image);
        check(auxiliary.jited_len==24 && auxiliary.prog==ret);
        check(user.pages==(blinded?4U:1U) && !charge_released);
        check(!binary_free_count && binary_pages==2);
        check(occurrences('R')==1 && occurrences('W')==0 && occurrences('F')==0);
        check(strchr(events,'I')<strchr(events,'R'));
        free(allocation);allocation=NULL;binary_pages=0;
    } else {
        check(ret==&original && !original.jited && original.bpf_func==(void *)interpreter);
        check(auxiliary.jited_len==0 && auxiliary.prog==&original);
        check(user.pages==1 && !allocation && binary_pages==0);
        check(charge_released==(blinded && jit_enabled?3U:0U));
        unsigned did_allocate=jit_enabled && !no_image && !no_offsets;
        check(binary_free_count==did_allocate && occurrences('W')==did_allocate);
        if(did_allocate)check(strchr(events,'R')<strchr(events,'W') && strchr(events,'W')<strchr(events,'F'));
        check(warning_count==(did_allocate && rw_error?1:0));
    }
    check(clone_free_count==(blinded && jit_enabled?1U:0U));
    check(offset_free_count==(jit_enabled && !no_offsets?1U:0U));
    if(ro_error || no_image || no_offsets || !jit_enabled)check(occurrences('H')==0);
#ifdef CONFIG_HISI_HHEE_TOKEN
    else check(occurrences('H')==(enabled?1U:0U));
#else
    check(occurrences('H')==0);
#endif
}
int main(void)
{
    helper_cases();
    for(int blinded=0;blinded<=1;blinded++) {
        driver_case(blinded,0,0,0,1,0,0,1);
        driver_case(blinded,-EINVAL,0,0,1,0,0,1);
        driver_case(blinded,0,1,0,1,0,0,1);
        driver_case(blinded,0,~0UL,0,1,0,0,1);
        driver_case(blinded,0,1,-EINVAL,1,0,0,1);
        driver_case(blinded,-EINVAL,0,-EINVAL,1,0,0,1);
        driver_case(blinded,0,1,0,0,0,0,1);
        driver_case(blinded,0,0,0,1,1,0,1);
        driver_case(blinded,0,0,0,1,0,1,1);
        driver_case(blinded,0,0,0,1,0,0,0);
    }
    printf("HHEE_JIT_HOST_PASSED assertions=%u driver_cases=20\n",assertions);
    return 0;
}
