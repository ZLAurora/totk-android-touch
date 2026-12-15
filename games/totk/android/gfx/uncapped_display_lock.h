/* Own-clock producer adjustment only; presentation keeps its requested duration.
 * Caller owns state and supplies one trusted effective display observation. */
#pragma once
#include <stdint.h>
#include <string.h>
#include "uncapped_display_margin.h"

enum {
    /* 0.3% gains one refresh only every ~167 30fps frames at60Hz;
     * the100us minimum covers sub-material calibration drift, not GPU jitter. */
    UNCAPPED_DISPLAY_LOCK_MARGIN_PPM = 3000,
    UNCAPPED_DISPLAY_LOCK_MARGIN_MIN_NS = 100000,
    UNCAPPED_DISPLAY_LOCK_SLEW_NS = 100000,
    /* Relative to the nearest n-refresh duration: allows fractional-rate
     * panels/calibration, but never quantizes a genuine fractional cadence. */
    UNCAPPED_DISPLAY_LOCK_WHOLE_PCT = 3
};
#define UNCAPPED_DISPLAY_LOCK_UPDATE_NS UINT64_C(1000000000)
typedef struct {
    uint64_t period_ns, updated_ns, nominal_ns;
    unsigned ticks, non_integral;
} uncapped_display_lock;
static inline int uncapped_display_lock_config(const char *value) {
    return !value || !strcmp(value, "1");
}
/* Reject rates outside24..240Hz, including zero/overflow garbage. Calibration
 * already requires >=256 physical ticks and agreement within2% of nominal.
 * New epochs apply immediately; same-epoch increases slew <=100us/second.
 * Decreases clamp immediately to the new slot ceiling: smoothing must NEVER
 * leave a producer slower than its n-refresh slot. At most one update/second,
 * except that safety clamp. Untrusted epochs return the original fixed clock. */
static inline uint64_t uncapped_display_lock_period(uncapped_display_lock *p,
        uint64_t target_ns, uint64_t refresh_ns, uint64_t nominal_ns,
        int trusted, uint64_t now_ns) {
    if (!trusted || refresh_ns < 4166666 || refresh_ns > 41666667 ||
            nominal_ns < 4166666 || nominal_ns > 41666667 ||
            target_ns < 8333333 || target_ns > 33333333) {
        *p = (uncapped_display_lock){0};
        return target_ns;
    }
    uint64_t distance = refresh_ns > nominal_ns ? refresh_ns - nominal_ns : nominal_ns - refresh_ns;
    if (distance > nominal_ns / 50) {
        *p = (uncapped_display_lock){0};
        return target_ns;
    }
    unsigned ticks = (unsigned)((target_ns + refresh_ns / 2) / refresh_ns);
    if (!ticks) ticks = 1;
    uint64_t slot = ticks * refresh_ns;
    distance = target_ns > slot ? target_ns - slot : slot - target_ns;
    if (distance * 100 > slot * UNCAPPED_DISPLAY_LOCK_WHOLE_PCT) {
        *p = (uncapped_display_lock){.ticks = ticks, .non_integral = 1};
        return target_ns;
    }
    uint64_t margin = slot * UNCAPPED_DISPLAY_LOCK_MARGIN_PPM / 1000000;
    if (margin < UNCAPPED_DISPLAY_LOCK_MARGIN_MIN_NS) margin = UNCAPPED_DISPLAY_LOCK_MARGIN_MIN_NS;
    uint64_t desired = slot - margin;
    if (!p->period_ns || p->nominal_ns != nominal_ns || p->ticks != ticks) {
        *p = (uncapped_display_lock){.period_ns = desired, .updated_ns = now_ns,
            .nominal_ns = nominal_ns, .ticks = ticks};
    } else if (p->period_ns > desired ||
            (now_ns >= p->updated_ns && now_ns - p->updated_ns >= UNCAPPED_DISPLAY_LOCK_UPDATE_NS)) {
        uint64_t ceiling = p->period_ns + UNCAPPED_DISPLAY_LOCK_SLEW_NS;
        p->period_ns = desired > ceiling ? ceiling : desired;
        p->updated_ns = now_ns;
    }
    return p->period_ns;
}
