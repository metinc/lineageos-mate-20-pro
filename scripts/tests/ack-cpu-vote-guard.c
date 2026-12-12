#include <assert.h>
#include "lya-cpu-vote-guard.h"
int main(void) {
 struct lya_cpu_vote_guard s = { 0 };
 assert(lya_cpu_vote_guard_update(&s, 0, 40000, 0, 50000) == 0 && !s.limited);
 assert(lya_cpu_vote_guard_update(&s, 0, 75000, 0, 50000) == 0 && s.limited);
 assert(lya_cpu_vote_guard_update(&s, 0, 70000, 0, 50000) == 0 && s.limited);
 assert(lya_cpu_vote_guard_update(&s, 0, 69000, 0, 69000) == 0 && !s.limited);
 assert(lya_cpu_vote_guard_update(&s, -1, 0, 0, 10000) == 0 && s.limited);
 assert(lya_cpu_vote_guard_update(&s, 0, 20000, -1, 0) == 0 && s.limited);
 assert(lya_cpu_vote_guard_update(&s, 0, 20000, 0, 105000) == 1 && s.limited);
 return 0;
}
