/* Logging-only display0 deadline observations. No policy, waits or allocation. */
#pragma once
#include "present_timeline.h"
#include <stdatomic.h>
#include <string.h>

static inline int runtime_present_slack_selected(const char *value) {
    return value && !strcmp(value,"1");
}
enum {
    RUNTIME_PRESENT_SLACK_KNOWN, RUNTIME_PRESENT_SLACK_NO_SNAPSHOT,
    RUNTIME_PRESENT_SLACK_STALE, RUNTIME_PRESENT_SLACK_BEFORE_FIRST,
    RUNTIME_PRESENT_SLACK_HORIZON, RUNTIME_PRESENT_SLACK_TOLERANCE,
    RUNTIME_PRESENT_SLACK_EMPTY, RUNTIME_PRESENT_SLACK_RACING,
    RUNTIME_PRESENT_SLACK_PERIOD, RUNTIME_PRESENT_SLACK_DISPLAY,
    RUNTIME_PRESENT_SLACK_INVALID, RUNTIME_PRESENT_SLACK_REASONS,
    RUNTIME_PRESENT_SLACK_MAX_AGE_REFRESHES=2
};
typedef struct {
    runtime_present_timeline_entry entry;
    unsigned reason, horizon_class; /* horizon_class: 0/1/2 = ceil(excess/refresh) 1/2/3+ */
} runtime_present_slack_result;
/* All fields are atomic: even a rejected, overlapping read has no C data race.
 * Writers are already serialized by display_mu. Readers try ONCE, never spin.
 * Release/acquire fences also order relaxed payload accesses around the sequence. */
typedef struct {
    _Atomic uint64_t sequence, frame_ns, sampled_ns, refresh_ns;
    _Atomic unsigned count;
    struct { _Atomic uint64_t expected_ns, deadline_ns; } entries[RUNTIME_PRESENT_TIMELINE_CAPACITY];
} runtime_present_slack_snapshot;
_Static_assert(ATOMIC_LLONG_LOCK_FREE == 2 && ATOMIC_INT_LOCK_FREE == 2,
    "slack diagnostics require lock-free snapshot scalars");
static inline void runtime_present_slack_publish(runtime_present_slack_snapshot *to,
        const runtime_present_timelines *from) {
    atomic_fetch_add_explicit(&to->sequence,1,memory_order_relaxed);
    atomic_thread_fence(memory_order_release);
    unsigned count=from->count<=RUNTIME_PRESENT_TIMELINE_CAPACITY ? from->count:0;
    atomic_store_explicit(&to->count,count,memory_order_relaxed);
    atomic_store_explicit(&to->frame_ns,from->frame_ns,memory_order_relaxed);
    atomic_store_explicit(&to->sampled_ns,from->sampled_ns,memory_order_relaxed);
    atomic_store_explicit(&to->refresh_ns,from->refresh_ns,memory_order_relaxed);
    for (unsigned i=0;i<count;i++) {
        atomic_store_explicit(&to->entries[i].expected_ns,from->entries[i].expected_ns,memory_order_relaxed);
        atomic_store_explicit(&to->entries[i].deadline_ns,from->entries[i].deadline_ns,memory_order_relaxed);
    }
    atomic_fetch_add_explicit(&to->sequence,1,memory_order_release);
}
static inline int runtime_present_slack_read(const runtime_present_slack_snapshot *from,
        runtime_present_timelines *to, unsigned *reason) {
    uint64_t sequence=atomic_load_explicit(&from->sequence,memory_order_acquire);
    *reason=RUNTIME_PRESENT_SLACK_RACING;
    if (sequence&1) return 0;
    unsigned count=atomic_load_explicit(&from->count,memory_order_relaxed);
    to->count=count;
    to->frame_ns=atomic_load_explicit(&from->frame_ns,memory_order_relaxed);
    to->sampled_ns=atomic_load_explicit(&from->sampled_ns,memory_order_relaxed);
    to->refresh_ns=atomic_load_explicit(&from->refresh_ns,memory_order_relaxed);
    for (unsigned i=0;i<count && i<RUNTIME_PRESENT_TIMELINE_CAPACITY;i++) {
        to->entries[i].expected_ns=atomic_load_explicit(&from->entries[i].expected_ns,memory_order_relaxed);
        to->entries[i].deadline_ns=atomic_load_explicit(&from->entries[i].deadline_ns,memory_order_relaxed);
        to->entries[i].vsync_id=0; /* ID is deliberately unused by this diagnostic. */
    }
    atomic_thread_fence(memory_order_acquire);
    if (sequence!=atomic_load_explicit(&from->sequence,memory_order_relaxed)) return 0;
    *reason=!count ? (sequence ? RUNTIME_PRESENT_SLACK_EMPTY:RUNTIME_PRESENT_SLACK_NO_SNAPSHOT) :
        count>RUNTIME_PRESENT_TIMELINE_CAPACITY ? RUNTIME_PRESENT_SLACK_INVALID:RUNTIME_PRESENT_SLACK_KNOWN;
    return *reason==RUNTIME_PRESENT_SLACK_KNOWN;
}
/* Nearest API expected time to the immutable slot target; ties choose earlier.
 * Require <=half a refresh, a <=two-refresh-old snapshot, matching reserved
 * period and display0. No extrapolation or fabricated deadline for old targets.
 * Expired deadlines ARE samples: measuring them is the purpose of this reader. */
static inline runtime_present_slack_result runtime_present_slack_match(
        const runtime_present_timelines *s, uint64_t target, uint64_t refresh,
        int display, uint64_t now) {
    runtime_present_slack_result result={.reason=RUNTIME_PRESENT_SLACK_NO_SNAPSHOT};
    if (!s || !s->count) return result;
    result.reason=RUNTIME_PRESENT_SLACK_INVALID;
    if (!target || target>INT64_MAX || !refresh || refresh>INT64_MAX/2 ||
        s->count>RUNTIME_PRESENT_TIMELINE_CAPACITY || !s->frame_ns ||
        s->frame_ns>s->sampled_ns || s->sampled_ns>now || now>INT64_MAX) return result;
    if (display!=0) { result.reason=RUNTIME_PRESENT_SLACK_DISPLAY; return result; }
    if (s->refresh_ns!=refresh) { result.reason=RUNTIME_PRESENT_SLACK_PERIOD; return result; }
    if (now-s->frame_ns>RUNTIME_PRESENT_SLACK_MAX_AGE_REFRESHES*refresh) {
        result.reason=RUNTIME_PRESENT_SLACK_STALE; return result;
    }
    uint64_t nearest=UINT64_MAX, previous=0;
    runtime_present_timeline_entry selected={0};
    for (unsigned i=0;i<s->count;i++) {
        runtime_present_timeline_entry e=s->entries[i];
        if (!e.expected_ns || e.expected_ns>INT64_MAX || !e.deadline_ns ||
            e.deadline_ns>e.expected_ns || (i && e.expected_ns<=previous)) return result;
        previous=e.expected_ns;
        uint64_t distance=target>e.expected_ns ? target-e.expected_ns:e.expected_ns-target;
        if (distance<nearest) { nearest=distance; selected=e; }
    }
    if (nearest<=refresh/2) {
        result.entry=selected; result.reason=RUNTIME_PRESENT_SLACK_KNOWN; return result;
    }
    /* Classify ONLY formerly unknown matches; half-refresh edge matches stay known. */
    if (target<s->entries[0].expected_ns) result.reason=RUNTIME_PRESENT_SLACK_BEFORE_FIRST;
    else if (target>previous) {
        uint64_t steps=(target-previous-1)/refresh+1; /* ceil positive horizon excess */
        result.reason=RUNTIME_PRESENT_SLACK_HORIZON;
        result.horizon_class=steps>=3 ? 2:(unsigned)steps-1;
    } else result.reason=RUNTIME_PRESENT_SLACK_TOLERANCE;
    return result;
}
enum { RUNTIME_PRESENT_SLACK_BUCKETS=9, RUNTIME_PRESENT_SLACK_UNKNOWN=8 };
static inline unsigned runtime_present_slack_bucket(int64_t ns) {
    return ns<0 ? 0:ns<4000000 ? 1:ns<8000000 ? 2:ns<12000000 ? 3:
        ns<16000000 ? 4:ns<24000000 ? 5:ns<33000000 ? 6:7;
}
typedef struct {
    uint64_t buckets[RUNTIME_PRESENT_SLACK_BUCKETS], presents, infeasible;
    uint64_t unknown_reasons[RUNTIME_PRESENT_SLACK_REASONS-1], horizon[3];
    int64_t deadline_sum_ns, expected_sum_ns;
} runtime_present_slack_counts;
/* Presenter-only writer/report/reset: exact nonoverlapping 300-apply windows. */
static inline int runtime_present_slack_record(runtime_present_slack_counts *state,
        runtime_present_slack_result result, uint64_t apply,
        runtime_present_slack_counts *report) {
    state->presents++;
    runtime_present_timeline_entry entry=result.entry;
    if (result.reason || !entry.deadline_ns || !apply || apply>INT64_MAX) {
        unsigned reason=result.reason;
        if (!reason || reason>=RUNTIME_PRESENT_SLACK_REASONS || !apply || apply>INT64_MAX)
            reason=RUNTIME_PRESENT_SLACK_INVALID;
        state->buckets[RUNTIME_PRESENT_SLACK_UNKNOWN]++;
        state->unknown_reasons[reason-1]++;
        if (reason==RUNTIME_PRESENT_SLACK_HORIZON)
            state->horizon[result.horizon_class<3 ? result.horizon_class:2]++;
    } else {
        int64_t slack=(int64_t)entry.deadline_ns-(int64_t)apply;
        state->buckets[runtime_present_slack_bucket(slack)]++;
        state->infeasible+=apply>=entry.deadline_ns;
        state->deadline_sum_ns+=slack;
        state->expected_sum_ns+=(int64_t)entry.expected_ns-(int64_t)apply;
    }
    if (state->presents!=300) return 0;
    *report=*state;
    *state=(runtime_present_slack_counts){0};
    return 1;
}
/* Interval classes are rounded to nearest refresh with <=quarter-refresh
 * residual, 1/2/3+, otherwise unknown. Framework fence time is NOT scanout. */
static inline unsigned runtime_present_slack_interval(uint64_t delta, uint64_t refresh) {
    if (!refresh || refresh>INT64_MAX/2 || !delta || delta>INT64_MAX) return 3;
    uint64_t ticks=delta/refresh+(delta%refresh>=refresh-refresh/2);
    uint64_t residual=delta%refresh;
    if (residual>refresh/2) residual=refresh-residual;
    if (!ticks || residual>refresh/4) return 3;
    return ticks==1 ? 0:ticks==2 ? 1:2;
}
