#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#define VOS_VOID void
#define MODULE_EXPORTED
#define VOS_NULL_PTR NULL
#define VOS_OK 0
#define VOS_ERR 1
#define VOS_FID_BUTT 4
#define mdrv_err(...) ((void)0)
typedef uint32_t VOS_UINT32;
typedef uint32_t VOS_FID;
/* Match the task-entry type extracted below without defining it ourselves. */
struct fid { void (*TaskFunction)(VOS_UINT32, VOS_UINT32, VOS_UINT32, VOS_UINT32); };
static struct fid vos_FidCtrlBlk[VOS_FID_BUTT];
#include "vos-task-entry.inc"
static unsigned calls;
static void task(VOS_UINT32 a, VOS_UINT32 b, VOS_UINT32 c, VOS_UINT32 d)
{
    assert(a == 0x12345678 && b == 42 && c == 0xabcdef00 && d == 99);
    calls++;
}
int main(void)
{
    for (VOS_FID fid = 0; fid < VOS_FID_BUTT; fid++) {
        assert(VOS_RegisterMsgTaskEntry(fid, task) == VOS_OK);
        assert(vos_FidCtrlBlk[fid].TaskFunction == task);
        assert(VOS_RegisterMsgTaskEntry(fid, NULL) == VOS_ERR);
        assert(vos_FidCtrlBlk[fid].TaskFunction == task);
        vos_FidCtrlBlk[fid].TaskFunction(0x12345678, 42, 0xabcdef00, 99);
    }
    assert(calls == VOS_FID_BUTT);
    assert(VOS_RegisterMsgTaskEntry(VOS_FID_BUTT, task) == VOS_ERR);
    assert(VOS_RegisterMsgTaskEntry(UINT32_MAX, task) == VOS_ERR);
    puts("4 source callback types, registration, invocation and invalid inputs passed");
    return 0;
}
