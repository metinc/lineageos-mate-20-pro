/* Verify offsets against the actual Huawei header with the ARM64 compiler. */
typedef unsigned short uint16_t;
typedef unsigned int uint32_t;
typedef unsigned long long uint64_t;
struct mutex { int unused; };
struct timer_list { int unused; };
struct delayed_work { int unused; };
#define PAGE_SIZE 4096
#define __aligned(n) __attribute__((aligned(n)))
#include "hkip_atkinfo.h"
#define CHECK(type, field, offset) \
    _Static_assert(__builtin_offsetof(struct type, field) == offset, #field)
_Static_assert(sizeof(struct hhee_event) == 512, "event size");
CHECK(hhee_event, type, 0);
CHECK(hhee_event, link, 8);
CHECK(hhee_event, virt_addr, 16);
CHECK(hhee_event, syndrome, 32);
CHECK(hhee_event, description, 256);
CHECK(hhee_event_header, write_offset, 8);
CHECK(hhee_event_header, buffer_size, 16);
CHECK(hhee_event_header, buffer_capacity, 24);
CHECK(hhee_event_header, buffer_offset, 32);
CHECK(hhee_event_header, footer_offset, 40);
CHECK(hhee_event_header, events, 512);
