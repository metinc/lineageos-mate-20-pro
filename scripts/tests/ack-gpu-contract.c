#include <assert.h>
#include <errno.h>
#include <limits.h>
#include "lya-cpu-temperature-convert.h"
#include "lya-gpu-vote.h"

int main(void)
{
	int temp = 123;
	u32 vote = 0;
	assert(lya_gpu_temperature_convert(500, &temp) == 0 && temp == -40000);
	assert(lya_gpu_temperature_convert(851, &temp) == 0 && temp == 125000);
	assert(lya_gpu_temperature_convert(640, &temp) == 0 && temp == 25000);
	assert(lya_gpu_temperature_convert(499, &temp) == -ERANGE && temp == 25000);
	assert(lya_gpu_temperature_convert(852, &temp) == -ERANGE);
	assert(lya_gpu_temperature_convert(ULONG_MAX, &temp) == -ERANGE);
	assert(lya_gpu_temperature_convert(500, 0) == -EINVAL);
	#ifdef CONFIG_HUAWEI_LYA_GPU_208_DIAG
	assert(lya_gpu_min_vote(208000, &vote) == 0 && vote == 0x00ff000d);
	assert(lya_gpu_min_vote(139000, &vote) == -ERANGE);
	#else
	assert(lya_gpu_min_vote(139000, &vote) == 0 && vote == 0x00ff0008);
	assert(lya_gpu_min_vote(208000, &vote) == -ERANGE);
	#endif
	assert(lya_gpu_min_vote(139000, 0) == -EINVAL);
	assert(lya_gpu_vote_result(0x12345678) == 52000U * 16U);
	return 0;
}
