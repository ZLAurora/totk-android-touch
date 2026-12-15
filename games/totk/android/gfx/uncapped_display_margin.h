/* Producer-owned controller. Events are cumulative independent monotonic
 * counters; no timestamps, mutex, allocation or retry on the frame path. */
#pragma once
#include <stdint.h>
#include <string.h>

#define UNCAPPED_MARGIN_WINDOW_NS UINT64_C(1000000000)
#define UNCAPPED_MARGIN_QUIET_NS UINT64_C(60000000000)
#define UNCAPPED_MARGIN_DECAY_NS UINT64_C(5000000000)
enum {
    UNCAPPED_MARGIN_STEP_NS = 100000,
    UNCAPPED_MARGIN_DECAY_STEP_NS = 10000,
    UNCAPPED_MARGIN_CAP_PCT = 2
};
typedef struct {
    uint64_t extra_ns, sampled_ns, quiet_ns, changed_ns;
    uint64_t late, skipped, nominal_ns, epoch;
    unsigned ticks, initialized;
} uncapped_display_margin;
static inline int uncapped_display_margin_config(const char *value) {
    return !value || !strcmp(value, "adaptive");
}
/* Reset inactive/new-clock epochs against CURRENT counts: loading and
 * cutscene events must not become debt when the own clock resumes. A burst
 * buys at most100us per second, regardless of its size; quiet decay is ten
 * times smaller and five times less frequent, after60s without new events.
 * The2% cap bounds extra producer work to ~2% and never tries to hide a GPU
 * hitch with a whole-refresh lead. Return extra above the fixed minimum. */
static inline uint64_t uncapped_display_margin_update(uncapped_display_margin *p,
        uint64_t slot_ns, uint64_t minimum_ns, uint64_t nominal_ns, unsigned ticks,
        uint64_t late, uint64_t skipped, uint64_t epoch, uint64_t now_ns) {
    if (!slot_ns) {
        *p = (uncapped_display_margin){0};
        return 0;
    }
    if (!p->initialized || p->nominal_ns != nominal_ns || p->ticks != ticks ||
            p->epoch != epoch || now_ns < p->sampled_ns) {
        *p = (uncapped_display_margin){.sampled_ns=now_ns, .quiet_ns=now_ns,
            .changed_ns=now_ns, .late=late, .skipped=skipped,
            .nominal_ns=nominal_ns, .epoch=epoch, .ticks=ticks, .initialized=1};
    }
    uint64_t cap = slot_ns * UNCAPPED_MARGIN_CAP_PCT / 100;
    uint64_t max_extra = cap > minimum_ns ? cap - minimum_ns : 0;
    if (p->extra_ns > max_extra) p->extra_ns = max_extra; /* Physical safety clamp. */
    if (now_ns - p->sampled_ns < UNCAPPED_MARGIN_WINDOW_NS) return p->extra_ns;
    int events = late != p->late || skipped != p->skipped;
    p->sampled_ns = now_ns; p->late = late; p->skipped = skipped;
    if (events) {
        p->quiet_ns = now_ns;
        uint64_t next = p->extra_ns + UNCAPPED_MARGIN_STEP_NS;
        if (next > max_extra) next = max_extra;
        if (next != p->extra_ns) { p->extra_ns = next; p->changed_ns = now_ns; }
    } else if (now_ns - p->quiet_ns >= UNCAPPED_MARGIN_QUIET_NS &&
            now_ns - p->changed_ns >= UNCAPPED_MARGIN_DECAY_NS && p->extra_ns) {
        p->extra_ns = p->extra_ns > UNCAPPED_MARGIN_DECAY_STEP_NS ?
            p->extra_ns - UNCAPPED_MARGIN_DECAY_STEP_NS : 0;
        p->changed_ns = now_ns;
    }
    return p->extra_ns;
}
