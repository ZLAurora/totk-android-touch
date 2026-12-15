/* Production diagnostic arithmetic/publication, without Android or a GPU. */
#include "../../runtime/present_slack.h"
#include <assert.h>
#include <pthread.h>
#include <stdio.h>

#define BASE UINT64_C(1000000000)
#define PERIOD UINT64_C(16666666)
static runtime_present_timelines fixture(uint64_t period) {
    runtime_present_timelines s={.frame_ns=BASE,.sampled_ns=BASE+100000,
        .refresh_ns=period,.count=4};
    for (unsigned i=0;i<s.count;i++) s.entries[i]=(runtime_present_timeline_entry){
        .expected_ns=BASE+(i+1)*period,.deadline_ns=BASE+(i+1)*period-12000000,.vsync_id=i};
    return s;
}
static void buckets(void) {
    const int64_t edges[]={0,4000000,8000000,12000000,16000000,24000000,33000000};
    assert(runtime_present_slack_bucket(INT64_MIN)==0);
    for (unsigned i=0;i<sizeof edges/sizeof *edges;i++) {
        assert(runtime_present_slack_bucket(edges[i]-1)==i);
        assert(runtime_present_slack_bucket(edges[i])==i+1);
    }
    assert(runtime_present_slack_bucket(INT64_MAX)==7);
    assert(!runtime_present_slack_selected(NULL));
    assert(!runtime_present_slack_selected("0"));
    assert(!runtime_present_slack_selected("01"));
    assert(!runtime_present_slack_selected("true"));
    assert(runtime_present_slack_selected("1"));
}
static void matching(void) {
    const uint64_t periods[]={PERIOD,8333334,16683350};
    for (unsigned p=0;p<sizeof periods/sizeof *periods;p++) {
        uint64_t period=periods[p],now=BASE+1000000;
        runtime_present_timelines s=fixture(period);
        uint64_t target=s.entries[1].expected_ns,first=s.entries[0].expected_ns,last=s.entries[3].expected_ns;
        runtime_present_slack_result e=runtime_present_slack_match(&s,target+100000,period,0,now);
        assert(!e.reason && e.entry.expected_ns==target && e.entry.deadline_ns==s.entries[1].deadline_ns);
        e=runtime_present_slack_match(&s,target+period/2,period,0,now);
        assert(!e.reason && e.entry.expected_ns==target); /* exact tie selects earlier */
        e=runtime_present_slack_match(&s,target+period/2+1,period,0,now);
        assert(!e.reason && e.entry.expected_ns==s.entries[2].expected_ns);
        assert(runtime_present_slack_match(&s,target,period,4,now).reason==RUNTIME_PRESENT_SLACK_DISPLAY);
        assert(runtime_present_slack_match(&s,target,period,-1,now).reason==RUNTIME_PRESENT_SLACK_DISPLAY);
        assert(runtime_present_slack_match(&s,target,period+1,0,now).reason==RUNTIME_PRESENT_SLACK_PERIOD);
        assert(runtime_present_slack_match(&s,target,period,0,BASE+2*period+1).reason==RUNTIME_PRESENT_SLACK_STALE);
        assert(!runtime_present_slack_match(&s,target,period,0,BASE+2*period).reason);
        assert(runtime_present_slack_match(&s,last+4*period,period,0,BASE+2*period+1).reason==RUNTIME_PRESENT_SLACK_STALE);
        assert(runtime_present_slack_match(&s,target,period,0,BASE).reason==RUNTIME_PRESENT_SLACK_INVALID);
        assert(runtime_present_slack_match(NULL,target,period,0,now).reason==RUNTIME_PRESENT_SLACK_NO_SNAPSHOT);
        /* Preserve the old half-refresh edge matches, even outside the table's endpoints. */
        assert(!runtime_present_slack_match(&s,first-period/2,period,0,now).reason);
        assert(!runtime_present_slack_match(&s,last+period/2,period,0,now).reason);
        e=runtime_present_slack_match(&s,first-period/2-1,period,0,now);
        assert(e.reason==RUNTIME_PRESENT_SLACK_BEFORE_FIRST && !e.entry.deadline_ns);
        const uint64_t excess[]={period/2+1,period,period+1,2*period,2*period+1,8*period};
        const unsigned classes[]={0,0,1,1,2,2};
        for (unsigned i=0;i<sizeof excess/sizeof *excess;i++) {
            e=runtime_present_slack_match(&s,last+excess[i],period,0,now);
            assert(e.reason==RUNTIME_PRESENT_SLACK_HORIZON && e.horizon_class==classes[i]);
            assert(!e.entry.deadline_ns); /* never extrapolate a deadline */
        }
        e=runtime_present_slack_match(&s,s.entries[0].expected_ns,period,0,BASE+period);
        assert(!e.reason && e.entry.deadline_ns==s.entries[0].deadline_ns && e.entry.deadline_ns<BASE+period);
        s.entries[1]=s.entries[3]; s.count=2; /* a hole inside a valid horizon */
        e=runtime_present_slack_match(&s,first+period,period,0,now);
        assert(e.reason==RUNTIME_PRESENT_SLACK_TOLERANCE && !e.entry.deadline_ns);
        s.count=0;
        assert(runtime_present_slack_match(&s,target,period,0,now).reason==RUNTIME_PRESENT_SLACK_NO_SNAPSHOT);
        s=fixture(period); s.entries[1].deadline_ns=s.entries[1].expected_ns+1;
        assert(runtime_present_slack_match(&s,target,period,0,now).reason==RUNTIME_PRESENT_SLACK_INVALID);
    }
}
static void counters(void) {
    runtime_present_slack_counts state={0},report={.presents=17};
    runtime_present_slack_result e={.entry={.expected_ns=BASE+32000000,.deadline_ns=BASE+16000000}};
    for (unsigned i=0;i<299;i++) {
        assert(!runtime_present_slack_record(&state,e,BASE,&report));
        assert(report.presents==17); /* nothing published early */
    }
    runtime_present_slack_result unavailable={.reason=RUNTIME_PRESENT_SLACK_NO_SNAPSHOT};
    assert(runtime_present_slack_record(&state,unavailable,BASE,&report));
    assert(report.presents==300 && report.buckets[5]==299 && report.buckets[8]==1);
    assert(report.unknown_reasons[RUNTIME_PRESENT_SLACK_NO_SNAPSHOT-1]==1);
    assert(report.deadline_sum_ns==INT64_C(299)*16000000);
    assert(report.expected_sum_ns==INT64_C(299)*32000000 && !report.infeasible);
    runtime_present_slack_counts zero={0};
    assert(!memcmp(&state,&zero,sizeof state));
    for (unsigned i=0;i<300;i++) {
        uint64_t apply=i%2 ? e.entry.deadline_ns+1:e.entry.deadline_ns;
        assert(runtime_present_slack_record(&state,e,apply,&report)==(i==299));
    }
    assert(report.infeasible==300 && report.buckets[0]==150 && report.buckets[1]==150);
    assert(report.deadline_sum_ns==-150 && !memcmp(&state,&zero,sizeof state));
    for (unsigned i=0;i<300;i++) {
        runtime_present_slack_result unknown={.reason=1+i%(RUNTIME_PRESENT_SLACK_REASONS-1),
            .horizon_class=(i/(RUNTIME_PRESENT_SLACK_REASONS-1))%3};
        assert(runtime_present_slack_record(&state,unknown,BASE,&report)==(i==299));
    }
    uint64_t sum=0;
    for (unsigned i=0;i<RUNTIME_PRESENT_SLACK_REASONS-1;i++) {
        assert(report.unknown_reasons[i]==30); sum+=report.unknown_reasons[i];
    }
    assert(sum==300 && sum==report.buckets[RUNTIME_PRESENT_SLACK_UNKNOWN]);
    assert(report.horizon[0]==10 && report.horizon[1]==10 && report.horizon[2]==10);
    assert(report.horizon[0]+report.horizon[1]+report.horizon[2]==report.unknown_reasons[RUNTIME_PRESENT_SLACK_HORIZON-1]);
    assert(!memcmp(&state,&zero,sizeof state)); /* every new counter resets */
    assert(!runtime_present_slack_record(&state,(runtime_present_slack_result){0},BASE,&report));
    assert(state.unknown_reasons[RUNTIME_PRESENT_SLACK_INVALID-1]==1);
}
static runtime_present_slack_snapshot shared;
static _Atomic int writer_done;
static void *writer(void *arg) {
    (void)arg;
    for (unsigned i=0;i<12000;i++) {
        runtime_present_timelines s=fixture(i%2 ? PERIOD:8333334);
        runtime_present_slack_publish(&shared,&s);
    }
    atomic_store(&writer_done,1);
    return NULL;
}
static void snapshots(void) {
    runtime_present_timelines out,s=fixture(PERIOD);
    unsigned reason;
    assert(!runtime_present_slack_read(&shared,&out,&reason) && reason==RUNTIME_PRESENT_SLACK_NO_SNAPSHOT);
    runtime_present_slack_publish(&shared,&s);
    assert(runtime_present_slack_read(&shared,&out,&reason) && !reason && out.count==s.count);
    assert(out.entries[2].deadline_ns==s.entries[2].deadline_ns);
    /* A writer preempted mid-publication causes racing, never a retry loop. */
    atomic_fetch_add(&shared.sequence,1);
    assert(!runtime_present_slack_read(&shared,&out,&reason) && reason==RUNTIME_PRESENT_SLACK_RACING);
    atomic_fetch_add(&shared.sequence,1);
    s.count=0; runtime_present_slack_publish(&shared,&s);
    assert(!runtime_present_slack_read(&shared,&out,&reason) && reason==RUNTIME_PRESENT_SLACK_EMPTY);
    atomic_store(&shared.count,RUNTIME_PRESENT_TIMELINE_CAPACITY+1);
    assert(!runtime_present_slack_read(&shared,&out,&reason) && reason==RUNTIME_PRESENT_SLACK_INVALID);
    pthread_t thread; assert(!pthread_create(&thread,NULL,writer,NULL));
    unsigned accepted=0;
    do {
        if (!runtime_present_slack_read(&shared,&out,&reason)) continue;
        accepted++;
        assert(!reason && out.count==4);
        for (unsigned i=0;i<out.count;i++) {
            assert(out.entries[i].expected_ns==BASE+(i+1)*out.refresh_ns);
            assert(out.entries[i].deadline_ns==out.entries[i].expected_ns-12000000);
        }
    } while (!atomic_load(&writer_done));
    assert(!pthread_join(thread,NULL));
    assert(runtime_present_slack_read(&shared,&out,&reason) && !reason);
    printf("present slack: coherent concurrent snapshot reads=%u\n",accepted);
}
static void intervals(void) {
    for (unsigned i=1;i<=8;i++)
        assert(runtime_present_slack_interval(i*PERIOD,PERIOD)==(i==1 ? 0:i==2 ? 1:2));
    assert(runtime_present_slack_interval(PERIOD+PERIOD/4,PERIOD)==0);
    assert(runtime_present_slack_interval(PERIOD+PERIOD/4+1,PERIOD)==3);
    assert(runtime_present_slack_interval(0,PERIOD)==3);
    assert(runtime_present_slack_interval(PERIOD,0)==3);
    assert(runtime_present_slack_interval(PERIOD,PERIOD/2)==1);
}
int main(void) {
    buckets(); matching(); counters(); snapshots(); intervals();
    puts("present slack: buckets, unknown reasons/staleness/endpoint tolerance/horizon 1/2/3+, 300-apply closure/reset, lock-free snapshots, refresh classes PASS");
    return 0;
}
