#include <assert.h>
#include <errno.h>
#include <limits.h>
#include "lya-cpu-temperature-convert.h"
int main(void) {
 int value = 123;
 assert(lya_cpu_temperature_convert(109, &value) == 0 && value == -40000);
 assert(lya_cpu_temperature_convert(907, &value) == 0 && value == 125000);
 assert(lya_cpu_temperature_convert(508, &value) == 0 && value == 42000);
 value = 123;
 assert(lya_cpu_temperature_convert(108, &value) == -ERANGE && value == 123);
 assert(lya_cpu_temperature_convert(908, &value) == -ERANGE && value == 123);
 assert(lya_cpu_temperature_convert(ULONG_MAX, &value) == -ERANGE && value == 123);
 assert(lya_cpu_temperature_convert(500, 0) == -EINVAL);
 return 0;
}
