static void check(bool ok){assertions++;assert(ok);}
static pgd_t parent_pgd,child_pgd,other_pgd;
static void init_mm(struct mm_struct *m,pgd_t *p,unsigned long pfn)
{
 memset(m,0,sizeof(*m));p->value=3;m->pgd=p;m->users=1;m->refs=1;m->mapped=true;
 m->context.id.counter=pfn;m->pte.value=(pfn<<12)|0x4c3;
 m->vma=(struct vm_area_struct){.vm_start=0x10000,.vm_end=0x14000,.vm_flags=VM_GROWSDOWN|VM_READ,.anonymous=true,.mm=m};
 m->page.pfn=pfn;m->page.refs=1;m->page.anon=true;
}
static void reset(void)
{
 memset(&lya_iso,0,sizeof(lya_iso));memset(&task,0,sizeof(task));
 init_mm(&parent_mm,&parent_pgd,0x100);init_mm(&child_mm,&child_pgd,0x200);init_mm(&other_mm,&other_pgd,0x300);
 cpus=1;irq=ptl_held=mmap_held=prints=walks=copies=delay_count=copy_error=0;expected_copies_at_print=-1;
 task.pid=1;task.mm=&parent_mm;task.regs.sp=0x12450;task.regs.user=true;task.regs.pc=0x201000;task.regs.orig_x0=17;task.regs.syscallno=220;
}
static void arm(void){lya_mm_iso_clone_begin(0);check(atomic_read(&lya_iso.state)==1);check(parent_mm.refs==2);}
static void attach(void){lya_mm_iso_fork(&parent_mm,&child_mm,LYA_ISO_FORK_ATTACH);check(child_mm.refs==2);}
int main(void)
{
 int before;u64 old_pte,new_pte;unsigned long offset;struct lya_iso_snapshot s={0};
 reset();task.pid=2;lya_mm_iso_clone_begin(0);check(!lya_iso.state.counter);check(parent_mm.refs==1);
 reset();task.flags=PF_KTHREAD;lya_mm_iso_clone_begin(0);check(!lya_iso.state.counter);
 reset();task.mm=NULL;lya_mm_iso_clone_begin(0);check(!lya_iso.state.counter);
 reset();task.regs.user=false;lya_mm_iso_clone_begin(0);check(!lya_iso.state.counter);
 reset();cpus=2;lya_mm_iso_clone_begin(0);check(!lya_iso.state.counter);
 reset();task.regs.sp=16;lya_mm_iso_clone_begin(0);check(!lya_iso.state.counter);
 reset();task.regs.sp++;lya_mm_iso_clone_begin(0);check(!lya_iso.state.counter);
 reset();arm();lya_mm_iso_clone_begin(1);check(parent_mm.refs==2);check(lya_iso.records[0].value[0]==0);check(lya_iso.records[0].value[4]==17);check(lya_iso.records[0].value[5]==220);
 check(lya_mm_iso_tracks(&parent_mm,0x12438));check(!lya_mm_iso_tracks(&other_mm,0x12438));check(!lya_mm_iso_tracks(&parent_mm,0x14000));check(lya_mm_iso_range(&parent_mm,0x10000,0x14000));check(!lya_mm_iso_range(&parent_mm,0x10000,0x12000));
 attach();lya_mm_iso_fork(&parent_mm,&other_mm,LYA_ISO_FORK_ATTACH);check(other_mm.refs==1);check(child_mm.refs==2);
 old_pte=parent_mm.pte.value;new_pte=child_mm.pte.value;
 lya_mm_iso_fork(&parent_mm,&child_mm,LYA_ISO_FORK_BEFORE_COPY);check(lya_iso.records[1].ready==2);check(lya_iso.records[1].value[0]==old_pte);check(lya_iso.records[1].value[1]==new_pte);check(!ptl_held);check(!prints);check(parent_mm.pte.value==old_pte&&child_mm.pte.value==new_pte);
 before=walks;lya_mm_iso_fork(&parent_mm,&child_mm,LYA_ISO_FORK_BEFORE_COPY);check(walks==before);
 lya_mm_iso_fork(&parent_mm,&child_mm,LYA_ISO_FORK_AFTER_COPY);lya_mm_iso_fork(&parent_mm,&child_mm,LYA_ISO_FORK_AFTER_FLUSH);check(lya_iso.records[2].ready==2&&lya_iso.records[3].ready==2);
 lya_mm_iso_clone_end();lya_mm_iso_fork(&parent_mm,&other_mm,LYA_ISO_FORK_ATTACH);check(other_mm.refs==1);
 before=walks;task.pid=31;task.mm=&other_mm;
 lya_mm_iso_switch(&parent_mm,1,2,3,4,5,6,LYA_ISO_SWITCH_BEFORE);check(!lya_iso.records[4].ready);
 lya_mm_iso_switch(&child_mm,10,20,30,40,50,60,LYA_ISO_SWITCH_BEFORE);lya_mm_iso_switch(&child_mm,11,21,31,41,51,61,LYA_ISO_SWITCH_AFTER);
 lya_mm_iso_switch(&parent_mm,12,22,32,42,52,62,LYA_ISO_SWITCH_BEFORE);lya_mm_iso_switch(&parent_mm,13,23,33,43,53,63,LYA_ISO_SWITCH_AFTER);
 check(lya_iso.records[4].value[0]==12&&lya_iso.records[6].value[0]==10);check(lya_iso.records[6].role==1);check(lya_iso.records[4].role==0);check(lya_iso.records[4].pid==31);check(walks==before&&!prints);
 for(int i=0;i<100;i++)lya_mm_iso_wp(&parent_mm,0x12438,100+i,200+i,300+i,LYA_ISO_WP_BEGIN);
 check(lya_iso.wp_count.counter==16);check(lya_iso.dropped.counter==84);check(lya_iso.records[23].value[0]==115);check(walks==before&&!prints);
 task.pid=1;task.mm=&parent_mm;offset=(task.regs.sp-32)&~PAGE_MASK;
 *(u64 *)(parent_mm.page.data+offset)=0x111;*(u64 *)(parent_mm.page.data+offset+8)=0x222;
 *(u64 *)(child_mm.page.data+offset)=0x333;*(u64 *)(child_mm.page.data+offset+8)=0x444;
 lya_iso_dump_mm(&parent_mm,&s);check(s.word[0]==0x111&&s.word[1]==0x222);check(s.word_status==0);check(parent_mm.page.refs==1);check(parent_mm.users==1);check(!prints);
 expected_copies_at_print=copies+2;lya_mm_iso_dump();check(lya_iso.state.counter==3);check(parent_mm.refs==1&&child_mm.refs==1);check(parent_mm.page.refs==1&&child_mm.page.refs==1);check(!lya_iso.parent&&!lya_iso.child);check(prints>0);check(delay_count==24);check(parent_mm.pte.value==old_pte&&child_mm.pte.value==new_pte);before=prints;lya_mm_iso_dump();check(prints==before);
 reset();arm();attach();child_mm.users=0;parent_mm.busy=true;lya_mm_iso_dump();check(!copies);check(parent_mm.refs==1&&child_mm.refs==1);check(parent_mm.users==1&&child_mm.users==0);
 reset();task.regs.sp=0x12000;arm();check(lya_iso.stack_page==0x11000);check(lya_mm_iso_tracks(&parent_mm,0x11fe0));check(!lya_mm_iso_tracks(&parent_mm,0x12000));
 offset=(task.regs.sp-32)&~PAGE_MASK;*(u64 *)(parent_mm.page.data+offset)=0xabc;memset(&s,0,sizeof(s));lya_iso_dump_mm(&parent_mm,&s);check(s.word[0]==0xabc&&s.word_status==0);
 reset();arm();parent_mm.vma.vm_flags|=VM_IO;memset(&s,0,sizeof(s));lya_iso_dump_mm(&parent_mm,&s);check(s.status==-EPERM&&!copies);check(parent_mm.page.refs==1);
 reset();arm();copy_error=-EFAULT;memset(&s,0,sizeof(s));lya_iso_dump_mm(&parent_mm,&s);check(s.word_status==-EFAULT&&parent_mm.page.refs==1&&parent_mm.users==1);
 reset();arm();parent_mm.page.reserved=true;memset(&s,0,sizeof(s));lya_iso_dump_mm(&parent_mm,&s);check(s.status==0&&s.word_status==-ENODATA&&!copies);
 reset();arm();cpus=2;lya_mm_iso_dump();check(lya_iso.state.counter==1&&!prints);
 reset();arm();parent_pgd.value=0;memset(&s,0,sizeof(s));lya_iso_dump_mm(&parent_mm,&s);check(s.status==-ENOENT&&!copies);
 reset();arm();parent_mm.mapped=false;memset(&s,0,sizeof(s));lya_iso_dump_mm(&parent_mm,&s);check(s.status==-ENOENT&&!copies);
 reset();arm();lya_mm_iso_fork(&parent_mm,&parent_mm,LYA_ISO_FORK_ATTACH);check(parent_mm.refs==2&&!lya_iso.child_ref);lya_mm_iso_dump();check(parent_mm.refs==1);
 printf("passed %d assertions\n",assertions);
 return 0;
}
