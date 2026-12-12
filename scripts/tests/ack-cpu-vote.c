#include <assert.h>
#include <errno.h>
#include "lya-cpu-vote.h"
int main(void)
{
 u32 off = 99, val = 99;
 assert(lya_cpu_vote_encode(0, 1805000, &off, &val) == 0 && off == 0x280 && val == 0xff0070);
 assert(lya_cpu_vote_encode(1, 1920000, &off, &val) == 0 && off == 0x260 && val == 0xff0078);
 assert(lya_cpu_vote_encode(2, 2600000, &off, &val) == 0 && off == 0x270 && val == 0xff00a2);
 off = val = 99;
 assert(lya_cpu_vote_encode(2, 2700000, &off, &val) == -ERANGE && off == 99 && val == 99);
 assert(lya_cpu_vote_encode(0, 554000, &off, &val) == -ERANGE);
 assert(lya_cpu_vote_encode(3, 830000, &off, &val) == -EINVAL);
 assert(lya_cpu_vote_encode(0, 830000, 0, &val) == -EINVAL);
 assert(lya_cpu_vote_result(0, 0x68286490, &val) == 0 && val == 1600000);
 assert(lya_cpu_vote_result(1, 0x68286490, &val) == 0 && val == 1664000);
 assert(lya_cpu_vote_result(2, 0x68286490, &val) == 0 && val == 2304000);
 return 0;
}
