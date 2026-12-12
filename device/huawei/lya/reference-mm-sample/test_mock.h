#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <stdarg.h>
#include <string.h>
#include <errno.h>
#include <sys/types.h>

static unsigned int assertions;
#define CHECK(c) do { assertions++; if (!(c)) { fprintf(stderr, "check failed %s:%d: %s\n", __FILE__, __LINE__, #c); abort(); } } while (0)
typedef unsigned long long u64;
typedef unsigned int kuid_t;
typedef struct { u64 value; } atomic64_t;
struct mm_struct { void *pgd; struct { atomic64_t id; } context; };
struct task_struct { struct mm_struct *mm; unsigned int pid, tgid; };
struct seq_file { char bytes[4096]; size_t used; };
struct inode { int unused; };
struct file { struct seq_file stream; int (*show)(struct seq_file *, void *); };
struct file_operations {
 void *owner;
 int (*open)(struct inode *, struct file *);
 ssize_t (*read)(struct file *, char *, size_t, long *);
 long (*llseek)(struct file *, long, int);
 int (*release)(struct inode *, struct file *);
};
struct proc_dir_entry { unsigned int mode; const struct file_operations *ops; };
static struct task_struct task;
static struct mm_struct address_space;
static struct proc_dir_entry proc;
static int module_token;
#define THIS_MODULE (&module_token)
#define current (&task)
#define GLOBAL_ROOT_UID 0u
#define __init
#define __exit
#define module_init(x)
#define module_exit(x)
#define MODULE_LICENSE(x)
#define MODULE_DESCRIPTION(x)
#define MODULE_AUTHOR(x)

static kuid_t euid;
static int depth, disables, enables, formats, opens, releases, proc_creates, proc_removes;
static int allocation_failure, registration_failure, mutate_context, barriers, atomic_reads;
static unsigned int read_count, read_order[9];
static u64 values[9];
enum { REG_CurrentEL, REG_ttbr0_el1, REG_ttbr1_el1, REG_tcr_el1,
 REG_sctlr_el1, REG_contextidr_el1, REG_midr_el1, REG_id_aa64mmfr0_el1,
 REG_id_aa64mmfr2_el1 };
#define SYS_ID_AA64MMFR2_EL1 REG_id_aa64mmfr2_el1
#define read_sysreg(r) mock_mrs(REG_##r)
#define read_sysreg_s(r) mock_mrs(r)
static kuid_t current_euid(void) { return euid; }
static int uid_eq(kuid_t a, kuid_t b) { return a == b; }
static void preempt_disable(void) { disables++; depth++; }
static void preempt_enable(void) { CHECK(depth == 1); enables++; depth--; }
static unsigned int raw_smp_processor_id(void) { CHECK(depth == 1); return 7; }
static unsigned int task_pid_nr(struct task_struct *t) { CHECK(depth == 1); CHECK(t == current); return t->pid; }
static unsigned int task_tgid_nr(struct task_struct *t) { CHECK(depth == 1); CHECK(t == current); return t->tgid; }
static u64 mock_pa(void *p) { CHECK(depth == 1); return (u64)(uintptr_t)p - 0xffff800000000000ull; }
#define __pa(p) mock_pa(p)
static u64 atomic64_read(atomic64_t *p) { CHECK(depth == 1); CHECK(p == &address_space.context.id); atomic_reads++; return p->value; }
static void mock_barrier(void) { CHECK(depth == 1); barriers++; }
#define barrier() mock_barrier()
static u64 mock_mrs(unsigned int reg)
{
 CHECK(depth == 1); CHECK(reg < 9); CHECK(read_count < 9);
 read_order[read_count++] = reg;
 if (reg == REG_id_aa64mmfr2_el1 && mutate_context)
  address_space.context.id.value = 0x20001234;
 return values[reg];
}
static void seq_printf(struct seq_file *s, const char *fmt, ...)
{
 va_list ap; int count;
 CHECK(depth == 0); formats++;
 va_start(ap, fmt); count = vsnprintf(s->bytes+s->used, sizeof(s->bytes)-s->used, fmt, ap); va_end(ap);
 CHECK(count >= 0 && (size_t)count < sizeof(s->bytes)-s->used); s->used += count;
}
static void seq_puts(struct seq_file *s, const char *text) { seq_printf(s, "%s", text); }
static int single_open(struct file *f, int (*show)(struct seq_file *, void *), void *data)
{
 CHECK(depth == 0); CHECK(data == NULL); opens++;
 if (allocation_failure) return -ENOMEM;
 memset(&f->stream, 0, sizeof(f->stream)); f->show = show; return 0;
}
static ssize_t seq_read(struct file *f, char *unused, size_t size, long *offset)
{
 int error; (void)unused; (void)size; (void)offset;
 CHECK(depth == 0); CHECK(f->show != NULL); error = f->show(&f->stream, NULL);
 return error ? error : (ssize_t)f->stream.used;
}
static long seq_lseek(struct file *f, long offset, int origin) { (void)f; (void)origin; return offset; }
static int single_release(struct inode *inode, struct file *f)
{ (void)inode; CHECK(depth == 0); releases++; f->show = NULL; return 0; }
static struct proc_dir_entry *proc_create(const char *name, unsigned int mode,
 struct proc_dir_entry *parent, const struct file_operations *ops)
{
 CHECK(depth == 0); CHECK(strcmp(name, "lya_reference_mm") == 0); CHECK(parent == NULL);
 proc_creates++; if (registration_failure) return NULL;
 proc.mode=mode; proc.ops=ops; return &proc;
}
static void proc_remove(struct proc_dir_entry *p) { CHECK(depth == 0); CHECK(p == &proc); proc_removes++; }
