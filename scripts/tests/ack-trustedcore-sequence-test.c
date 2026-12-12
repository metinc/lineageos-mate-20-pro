/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "lya-trustedcore-cfc-sequence.h"

struct fixture {
	uint32_t samples[32];
	unsigned int count, cursor, event_count, emits, starts, stops;
	bool held, pinned, active, changing;
	int lock_error, start_error, emit_error, stop_error;
	char events[256];
};
static struct fixture *legacy;
static void event(struct fixture *f, char e)
{ assert(f->event_count < sizeof(f->events));f->events[f->event_count++]=e; }
static uint32_t read_sequence(void *ctx)
{
	struct fixture *f=ctx;event(f,'R');
	if(f->changing) return 2*f->cursor++;
	return f->samples[f->cursor<f->count?f->cursor++:f->count-1];
}
static int lock_trace(void *ctx)
{
	struct fixture *f=ctx;assert(!f->held && !f->pinned);
	if(f->lock_error) return f->lock_error;
	f->held=f->pinned=true;event(f,'L');return 0;
}
static void unlock_trace(void *ctx)
{ struct fixture *f=ctx;assert(f->held && f->pinned);f->held=f->pinned=false;event(f,'U'); }
static int start_trace(void *ctx)
{
	struct fixture *f=ctx;assert(f->held && f->pinned && !f->active);++f->starts;event(f,'S');
	if(f->start_error) return f->start_error;
	f->active=true;return 0;
}
static int stop_trace(void *ctx)
{
	struct fixture *f=ctx;assert(f->held && f->pinned && f->active);++f->stops;event(f,'T');
	if(f->stop_error) return f->stop_error;
	f->active=false;return 0;
}
static int emit(void *ctx)
{ struct fixture *f=ctx;assert(f->held && f->pinned && f->active);++f->emits;event(f,'M');return f->emit_error; }
static void relax_outside_guard(void *ctx)
{ struct fixture *f=ctx;assert(!f->held && !f->pinned); }
static struct lya_tc_cfc_sequence_io operations(struct fixture *f)
{
	return (struct lya_tc_cfc_sequence_io){f,read_sequence,lock_trace,unlock_trace,start_trace,stop_trace,emit,relax_outside_guard};
}
/* The original CFC wrapper is extracted unchanged, except its unused asm
 * macros are not expanded here. Its real sequencing executes our callbacks.
 */
typedef int spinlock_t;
spinlock_t cfc_coresight_spinlock;
bool cfc_is_enabled=true;
static unsigned int dummy_sequence;
unsigned int *cfc_seqlock=&dummy_sequence;
#define READ_ONCE(x) read_sequence(legacy)
#define get_cpu() ((void)0)
#define put_cpu() ((void)0)
#define spin_lock_irqsave(lock, flags) do { (void)(lock);(flags)=0;assert(!lock_trace(legacy)); } while(0)
#define spin_unlock_irqrestore(lock, flags) do { (void)(lock);(void)(flags);unlock_trace(legacy); } while(0)
#define CONFIG_TEE_CFC 1
#include "legacy-cfc-wrapper.h"
void cfc_enable_coresight(void) { assert(start_trace(legacy)==0); }
void cfc_disable_coresight(void) { assert(stop_trace(legacy)==0); }
static void original_marker(void) { __CFC_WRAPPER((void)emit(legacy)); }

int main(void)
{
	unsigned int compared=0,faults=0;
	for(unsigned int base=0;base<8;++base) for(unsigned int pattern=0;pattern<6;++pattern) {
		uint32_t b=base==7?0xfffffffeU:base*2,n=b+2;
		struct fixture f={0};
		if(pattern==0) { f.count=3;uint32_t s[]={b,b,b};memcpy(f.samples,s,sizeof(s)); }
		if(pattern==1) { f.count=4;uint32_t s[]={b|1,b,b,b};memcpy(f.samples,s,sizeof(s)); }
		if(pattern==2) { f.count=5;uint32_t s[]={b,b|1,n,n,n};memcpy(f.samples,s,sizeof(s)); }
		if(pattern==3) { f.count=6;uint32_t s[]={b,b,n,n,n,n};memcpy(f.samples,s,sizeof(s)); }
		if(pattern==4) { f.count=6;uint32_t s[]={b,b,b|1,n,n,n};memcpy(f.samples,s,sizeof(s)); }
		if(pattern==5) { f.count=3;uint32_t s[]={b,n,n};memcpy(f.samples,s,sizeof(s)); }
		struct fixture old=f;legacy=&old;original_marker();
		struct lya_tc_cfc_sequence_io io=operations(&f);struct lya_tc_cfc_sequence_state state={0};
		assert(lya_tc_cfc_sequence_run(&io,&state,8)==0 && !state.faulted);
		assert(f.event_count==old.event_count && !memcmp(f.events,old.events,f.event_count));
		assert(f.emits==old.emits && !f.held && !f.pinned && !f.active);++compared;
	}
	for(unsigned int scenario=0;scenario<7;++scenario) {
		struct fixture f={.count=1};
		if(scenario==0) f.samples[0]=1;
		if(scenario==1) f.changing=true;
		if(scenario==2) f.lock_error=-EXDEV;
		if(scenario==3) f.start_error=-ETIMEDOUT;
		if(scenario==4) f.emit_error=-EINVAL;
		if(scenario==5) f.stop_error=-EIO;
		if(scenario==6) { f.count=16;for(unsigned int i=0;i<16;++i) f.samples[i]=i&1; }
		struct lya_tc_cfc_sequence_io io=operations(&f);struct lya_tc_cfc_sequence_state state={0};
		assert(lya_tc_cfc_sequence_run(&io,&state,8)<0 && state.faulted && !f.held && !f.pinned);
		if(scenario==0 || scenario==2 || scenario==3 || scenario==6) assert(!f.emits);
		if(scenario==3) assert(!f.stops);
		if(scenario==4 || scenario==5) assert(f.emits==1 && f.stops==1);
		if(scenario==1) assert(f.emits==8 && f.stops==8);
		unsigned int events=f.event_count;
		assert(lya_tc_cfc_sequence_run(&io,&state,8)==-EIO && f.event_count==events);++faults;
	}
	struct fixture f={.count=1};struct lya_tc_cfc_sequence_io io=operations(&f);struct lya_tc_cfc_sequence_state state={0};
	assert(lya_tc_cfc_sequence_run(NULL,&state,8)==-EINVAL);
	assert(lya_tc_cfc_sequence_run(&io,NULL,8)==-EINVAL);
	assert(lya_tc_cfc_sequence_run(&io,&state,0)==-EINVAL);
	io.emit=NULL;assert(lya_tc_cfc_sequence_run(&io,&state,8)==-EINVAL && !f.event_count);
	printf("TRUSTEDCORE_SEQUENCE_PASS original_traces=%u fault_cases=%u invalid_cases=4\n",compared,faults);
	return 0;
}
