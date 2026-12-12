static unsigned int cases;
static void reset(void)
{
 euid=0; depth=disables=enables=formats=opens=releases=proc_creates=proc_removes=0;
 allocation_failure=registration_failure=mutate_context=barriers=atomic_reads=0;
 read_count=0; memset(read_order, 0xff, sizeof(read_order));
 task.mm=&address_space; task.pid=321; task.tgid=300;
 address_space.pgd=(void *)(uintptr_t)0xffff800100123000ull;
 address_space.context.id.value=0x100abcd;
 values[REG_CurrentEL]=4;
 values[REG_ttbr0_el1]=0x100123000;
 values[REG_ttbr1_el1]=0xabcd00000068c001ull;
 values[REG_tcr_el1]=0x32b5593519ull;
 values[REG_sctlr_el1]=0x3475591d;
 values[REG_contextidr_el1]=321;
 values[REG_midr_el1]=0x411fd050;
 values[REG_id_aa64mmfr0_el1]=0x1122334455667788ull;
 values[REG_id_aa64mmfr2_el1]=0x8877665544332211ull;
}
static void balanced_sample(void)
{
 CHECK(depth==0 && disables==1 && enables==1);
 CHECK(read_count==9 && atomic_reads==2 && barriers==2);
 for (unsigned int i=0;i<9;i++) CHECK(read_order[i]==i);
}
int main(void)
{
 struct seq_file stream={0}; struct inode inode={0}; struct file file={0}; long offset=0;
 reset(); euid=1000;
 CHECK(lya_ref_open(&inode,&file)==-EACCES);
 CHECK(opens==0 && read_count==0 && disables==0); cases++;

 reset(); euid=1000;
 CHECK(lya_ref_show(&stream,NULL)==-EACCES);
 CHECK(formats==0 && read_count==0 && disables==0 && stream.used==0); cases++;

 reset(); CHECK(lya_ref_open(&inode,&file)==0); euid=1000;
 CHECK(lya_ref_fops.read(&file,NULL,4096,&offset)==-EACCES);
 CHECK(opens==1 && formats==0 && read_count==0 && disables==0);
 CHECK(lya_ref_fops.release(&inode,&file)==0 && releases==1); cases++;

 reset(); task.mm=NULL;
 CHECK(lya_ref_show(&stream,NULL)==-EINVAL);
 CHECK(depth==0 && disables==1 && enables==1 && formats==0 && read_count==0 && atomic_reads==0); cases++;

 reset(); memset(&stream,0,sizeof(stream));
 CHECK(lya_ref_show(&stream,NULL)==0); balanced_sample();
 CHECK(strstr(stream.bytes,"pid=321 tgid=300 cpu=7\n"));
 CHECK(strstr(stream.bytes,"pgd_phys=0000000100123000\n"));
 CHECK(strstr(stream.bytes,"context_before=000000000100abcd context_after=000000000100abcd stable=1\n"));
 CHECK(strstr(stream.bytes,"CurrentEL=0000000000000004\n"));
 CHECK(strstr(stream.bytes,"TTBR0_EL1=0000000100123000\n"));
 CHECK(strstr(stream.bytes,"TTBR1_EL1=abcd00000068c001\n"));
 CHECK(strstr(stream.bytes,"TCR_EL1=00000032b5593519\n"));
 CHECK(strstr(stream.bytes,"SCTLR_EL1=000000003475591d\n"));
 CHECK(strstr(stream.bytes,"CONTEXTIDR_EL1=0000000000000141\n"));
 CHECK(strstr(stream.bytes,"MIDR_EL1=00000000411fd050\n"));
 CHECK(strstr(stream.bytes,"ID_AA64MMFR0_EL1=1122334455667788\n"));
 CHECK(strstr(stream.bytes,"ID_AA64MMFR2_EL1=8877665544332211\n"));
 CHECK(strstr(stream.bytes,"context_asid16=abcd ttbr0_asid16=0000 ttbr1_asid16=abcd\n"));
 CHECK(strstr(stream.bytes,"tcr_a1=1 tcr_as=1 ttbr0_cnp=0 ttbr1_cnp=1\n"));
 CHECK(formats>0 && stream.used<1024); cases++;

 reset(); mutate_context=1; memset(&stream,0,sizeof(stream));
 CHECK(lya_ref_show(&stream,NULL)==0); balanced_sample();
 CHECK(strstr(stream.bytes,"context_before=000000000100abcd context_after=0000000020001234 stable=0\n"));
 CHECK(strstr(stream.bytes,"context_asid16=abcd")); cases++;

 reset(); values[REG_ttbr1_el1]=0x68c001; memset(&stream,0,sizeof(stream));
 CHECK(lya_ref_show(&stream,NULL)==0); balanced_sample();
 CHECK(strstr(stream.bytes,"context_asid16=abcd ttbr0_asid16=0000 ttbr1_asid16=0000\n")); cases++;

 reset(); allocation_failure=1;
 CHECK(lya_ref_open(&inode,&file)==-ENOMEM);
 CHECK(opens==1 && disables==0 && read_count==0 && formats==0); cases++;

 reset(); registration_failure=1;
 CHECK(lya_ref_init()==-ENOMEM);
 CHECK(proc_creates==1 && proc_removes==0 && read_count==0); cases++;

 reset(); CHECK(lya_ref_init()==0);
 CHECK(proc.mode==0400 && proc.ops==&lya_ref_fops);
 CHECK(proc.ops->owner==THIS_MODULE && proc.ops->open==lya_ref_open);
 CHECK(proc.ops->read==seq_read && proc.ops->llseek==seq_lseek && proc.ops->release==single_release);
 CHECK(read_count==0 && disables==0 && formats==0);
 CHECK(proc.ops->open(&inode,&file)==0);
 CHECK(proc.ops->read(&file,NULL,4096,&offset)>0); balanced_sample();
 CHECK(proc.ops->release(&inode,&file)==0 && releases==1);
 lya_ref_exit(); CHECK(proc_removes==1 && proc_creates==1); cases++;

 printf("passed %u cases %u assertions\n",cases,assertions); return 0;
}
