"""Exercise the production own-clock adapter; no Android, GPU, sleeps or game."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class UncappedDisplayLock(unittest.TestCase):
    def test_production_adapter(self):
        cc = shutil.which(os.environ.get('CC', 'cc'))
        if not cc:
            self.skipTest('native C compiler required')
        source = (ROOT / 'games/totk/third_party/d2r_gfx/gfx/nvn/hle_nvn.c').read_text()
        start = source.index('static uint64_t uncapped_producer_period(')
        adapter = source[start:source.index('\n#endif', start)]
        probe = r'''
#define __ANDROID__ 1
#define TOTK_ANDROID_APP 1
#include "games/totk/runtime/present_clock.h"
#include "games/totk/android/gfx/uncapped_display_lock.h"
#include "games/totk/android/gfx/vk_present_slots.h"
#include <assert.h>
#include <stdio.h>
#define LOG(...) do { fprintf(stderr, __VA_ARGS__); fputc('\n', stderr); } while (0)
enum { MFX_OFF, MFX_HALF };
static int g_uncapped_display_lock, g_uncapped_display_slots, g_uncapped_display_margin, g_hz = 30;
static int uncapped = 1, deterministic, mfx, cutscene, ready = 1;
static runtime_display_period_observation observed;
static int uncapped_now(void) { return uncapped; }
static int dm_detclock_enabled(void) { return deterministic; }
static int mfx_enabled(void) { return mfx; }
static int floor_active(void) { return cutscene; }
static int (*runtime_cutscene_present_floor_active)(void) = floor_active;
runtime_present_slot_events runtime_android_present_slot_events(void) {
    return (runtime_present_slot_events){0};
}
int runtime_android_display_lock_clock(runtime_display_lock_observation *out, uint64_t now_ns) {
    (void)now_ns;
    if (!ready) return 0;
    *out = (runtime_display_lock_observation){.effective_ns=observed.effective_ns,
        .nominal_ns=observed.nominal_ns,
        .flags=(observed.callback_calibrated ? RUNTIME_DISPLAY_LOCK_CALLBACK : 0) |
            (observed.fence_calibrated ? RUNTIME_DISPLAY_LOCK_FENCE : 0)};
    return 1;
}
'''
        probe += adapter
        probe += r'''
int main(void) {
    const uint64_t target = 33333333;
    observed = (runtime_display_period_observation){.effective_ns=16648602, .nominal_ns=16666667};
    g_uncapped_display_slots = VK_PRESENT_SLOTS_CONFIG_FIXED;
    assert(uncapped_producer_period(target, 1) == target); /* Explicit off. */
    g_uncapped_display_lock = 1;
    assert(uncapped_producer_period(target, 2) == target); /* Nominal warm-up. */
    observed.callback_calibrated = 1;
    assert(uncapped_producer_period(target, 3) == 33197204);
    observed.callback_calibrated = 0; observed.fence_calibrated = 1;
    assert(uncapped_producer_period(target, 4) == 33197204);
    cutscene = 1;
    assert(uncapped_producer_period(target, 5) == target);
    assert(uncapped_producer_period(33333333, 6) == 33333333);
    cutscene = 0; g_uncapped_display_slots = 0;
    assert(uncapped_producer_period(target, 7) == target);
    g_uncapped_display_slots = VK_PRESENT_SLOTS_CONFIG_FIXED;
    uncapped = 0; assert(uncapped_producer_period(target, 8) == target); uncapped = 1;
    deterministic = 1; assert(uncapped_producer_period(target, 9) == target); deterministic = 0;
    mfx = MFX_HALF; assert(uncapped_producer_period(target, 10) == target); mfx = MFX_OFF;
    ready = 0; assert(uncapped_producer_period(target, 11) == target); ready = 1;
    g_hz = 40; g_uncapped_display_slots = VK_PRESENT_SLOTS_CONFIG_AUTO40;
    assert(uncapped_producer_period(25000000, 12) == 25000000); /* auto40@60: no slots. */
    observed.effective_ns = observed.nominal_ns = 8333333;
    observed.callback_calibrated = observed.fence_calibrated = 0;
    assert(uncapped_producer_period(25000000, 13) == 25000000); /* mode-change warm-up. */
    observed.callback_calibrated = 1;
    assert(uncapped_producer_period(25000000, 14) == 24899999);
    assert(uncapped_producer_period(33333333, 15) == 33333333); /* 40 cutscene floor. */
    cutscene = 1; assert(uncapped_producer_period(25000000, 16) == 25000000); cutscene = 0;
    observed.effective_ns = 1;
    assert(uncapped_producer_period(25000000, 17) == 25000000);
    g_hz = 40; g_uncapped_display_slots = VK_PRESENT_SLOTS_CONFIG_FIXED;
    observed = (runtime_display_period_observation){.effective_ns=16648602,
        .nominal_ns=16666667, .callback_calibrated=1};
    assert(uncapped_producer_period(25000000, 18) == 25000000); /* 1.50 refreshes: no quantization. */
    assert(uncapped_producer_period(25000000, 19) == 25000000); /* No duplicate reason. */
    observed.effective_ns = observed.nominal_ns = 16742000;
    assert(uncapped_producer_period(25000000, 20) == 25000000); /* Duo cannot become60fps. */
    assert(uncapped_producer_period(25000000, 21) == 25000000);
    observed.effective_ns = observed.nominal_ns = 11111111;
    assert(uncapped_producer_period(25000000, 22) == 25000000); /* 2.25 refreshes: no lock. */
    assert(uncapped_producer_period(25000000, 23) == 25000000);
    g_hz = 30;
    assert(uncapped_producer_period(33333333, 24) == 33233333); /* 30fps@90: exactly3. */
    g_hz = 40;
    assert(uncapped_producer_period(25000000, 25) == 25000000); /* Re-entry logs a new refusal. */
    assert(uncapped_producer_period(25000000, 26) == 25000000);
    g_hz = 120; g_uncapped_display_slots = 0;
    assert(uncapped_producer_period(8333333, 18) == 8333333); /* Unlimited/slot0. */
    return 0;
}
'''
        with tempfile.TemporaryDirectory(prefix='display-lock-') as directory:
            path = Path(directory) / 'probe.c'
            binary = Path(directory) / 'probe'
            path.write_text(probe)
            for command in ([cc, '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror',
                             '-I', str(ROOT), str(path), '-o', str(binary)], [str(binary)]):
                result = subprocess.run(command, capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(result.stderr.count('not locked: target 25.000 ms is not a whole number of refreshes (16.649 ms)'), 1)
            self.assertEqual(result.stderr.count('not locked: target 25.000 ms is not a whole number of refreshes (16.742 ms)'), 1)
            self.assertEqual(result.stderr.count('not locked: target 25.000 ms is not a whole number of refreshes (11.111 ms)'), 2)
            print(result.stderr, end='')

    def test_android_constructor_then_launch_settings_and_logs(self):
        """Run the real registration constructor before env setup/log redirect."""
        cc = shutil.which(os.environ.get('CC', 'cc'))
        if not cc:
            self.skipTest('native C compiler required')
        source = (ROOT / 'games/totk/third_party/d2r_gfx/gfx/nvn/hle_nvn.c').read_text()
        start = source.index('static void nvn_init_slots(')
        registration = source[start:source.index('// TOTK: resolve an implemented entry', start)]
        start = source.index('static const char *const g_nops[]')
        constructor = source[start:source.index('// ---------- 窗口 / 出图', start)]
        start = source.index('static void present_cfg(')
        # Include the exact live entry, including the g_hz early-return guard.
        # The rest of present_cfg is already executed by the auto40 fixtures.
        entry = source[start:source.index('    // 有窗口仍缺省', start)] + '    (void)o;\n}\n'
        start = source.index('static uint64_t uncapped_producer_period(')
        adapter = source[start:source.index('\n#endif', start)]
        frontend = (ROOT / 'games/totk/runtime/frontend_android.c').read_text()
        parser = '\n#include "' + str(ROOT / 'games/totk/runtime/android_launch_env.h') + '"\n'
        parser += frontend[frontend.index('/* NAME=value per line;'):
                           frontend.index('static void env_file(')]
        probe = r'''
#define _GNU_SOURCE
#define __ANDROID__ 1
#define TOTK_ANDROID_APP 1
#include "games/totk/third_party/d2r_gfx/host/dm.h"
#include "games/totk/runtime/present_clock.h"
#include "games/totk/android/gfx/uncapped_display_lock.h"
#include "games/totk/android/gfx/vk_present_slots.h"
#include <assert.h>
#include <stdatomic.h>
enum { MFX_OFF, MFX_HALF, NVN_NFUNC = 5 };
typedef struct { int interval; } win_t;
typedef struct { const char *name; void *fn; } nvn_impl;
static int _mh_execute_header, g_log;
static unsigned g_nsem;
static struct { void *fn; } nvn_slot[NVN_NFUNC];
static const char *nvn_names[] = {
    "nvnCommandBufferSetPatchSize", "nvnCommandBufferWaitSync",
    "nvnCommandBufferSetShaderScratchMemory", "nvnCommandBufferWaitEvent", "nvnWindowFinalize"
};
static void *nvn_real[NVN_NFUNC];
static void nvn_unimpl_entry(void) { abort(); }
static void nvn_prof_entry(void) { abort(); }
static void nvn_nop(void) {}
/* Empty semantic section: the real constructor must install all five no-ops.
 * The registry contents are irrelevant to pacing/environment initialization. */
static const void *getsectiondata(const void *image, const char *segment,
        const char *section, unsigned long *size) {
    (void)image; (void)segment; (void)section; *size = 0; return NULL;
}
static int g_uncapped_display_lock, g_uncapped_display_slots, g_uncapped_display_margin, g_hz = 30;
static int uncapped = 1, mfx;
static int uncapped_now(void) { return uncapped; }
int dm_detclock_enabled(void) { return 0; }
static int mfx_enabled(void) { return mfx; }
static int (*runtime_cutscene_present_floor_active)(void);
static uint64_t refresh = 16648602;
runtime_present_slot_events runtime_android_present_slot_events(void) {
    return (runtime_present_slot_events){0};
}
int runtime_android_display_lock_clock(runtime_display_lock_observation *out, uint64_t now_ns) {
    (void)now_ns;
    *out = (runtime_display_lock_observation){.effective_ns=refresh, .nominal_ns=refresh,
        .flags=RUNTIME_DISPLAY_LOCK_CALLBACK}; return 1;
}
'''
        probe += registration + constructor + entry + adapter + parser
        probe += r'''
int main(int argc, char **argv) {
    assert(argc == 4);
    for (unsigned i = 0; i < NVN_NFUNC; i++) assert(nvn_slot[i].fn == (void *)nvn_nop);
    /* Android loads settings.env/totk.env and opens its log AFTER ELF init. */
    assert(freopen(argv[2], "w", stderr));
    int defaults = !strcmp(argv[1], "default"), duo = !strcmp(argv[1], "duo-menu");
    int off = !strcmp(argv[1], "off"), sixty = !strcmp(argv[1], "sixty");
    int unlimited = !strcmp(argv[1], "unlimited"), framegen = !strcmp(argv[1], "framegen");
    int on = !off, adaptive = strcmp(argv[1], "on") && !off;
    assert(!unsetenv("TOTK_UNCAPPED_DISPLAY_LOCK"));
    assert(!unsetenv("TOTK_UNCAPPED_DISPLAY_LOCK_MARGIN"));
    if (!defaults && !duo && !sixty && !unlimited && !framegen) {
        assert(!setenv("TOTK_UNCAPPED_DISPLAY_LOCK", off ? "0" : "1", 1));
        if (off || !strcmp(argv[1], "on"))
            assert(!setenv("TOTK_UNCAPPED_DISPLAY_LOCK_MARGIN", "fixed", 1));
    }
    int auto40 = !strcmp(argv[1], "auto") || !strcmp(argv[1], "invalid-auto");
    assert(!setenv("TOTK_PRESENT_SLOTS", auto40 ? "auto" : "1", 1));
    assert(!setenv("TOTK_UNCAPPED", !strcmp(argv[1], "invalid-auto") ? "0" : "1", 1));
    assert(!setenv("TOTK_UNCAPPED_HZ", auto40 ? "40" : "30", 1));
    if (auto40) { g_hz = 40; refresh = 8333333; }
    if (duo) {
        settings_file(argv[3]); /* Actual Java-generated Duo 30 block, with no lock override. */
        assert(!getenv("TOTK_UNCAPPED_DISPLAY_LOCK"));
        g_hz = atoi(getenv("TOTK_UNCAPPED_HZ")); refresh = 16742000;
    }
    if (sixty) { g_hz = 60; uncapped = 0; }
    if (unlimited) { g_hz = 120; assert(!setenv("TOTK_PRESENT_SLOTS", "0", 1)); }
    if (framegen) mfx = MFX_HALF;
    win_t window = {.interval = 1};
    present_cfg(&window); /* g_hz was preconfigured: init must precede its guard. */
    assert(g_uncapped_display_lock == on);
    assert(g_uncapped_display_margin == adaptive);
    uint64_t target = 1000000000ull / (unsigned)g_hz;
    uint64_t expected = duo ? 33383548 : defaults || !strcmp(argv[1], "on") ? 33197204 :
        !strcmp(argv[1], "auto") ? 24899999 : target;
    assert(uncapped_producer_period(target, 1000000000) == expected);
    /* Launch-only means no re-read or second startup/unchanged-period log. */
    assert(!setenv("TOTK_UNCAPPED_DISPLAY_LOCK", on ? "0" : "1", 1));
    assert(!setenv("TOTK_PRESENT_SLOTS", "0", 1));
    assert(!setenv("TOTK_UNCAPPED_DISPLAY_LOCK_MARGIN", adaptive ? "fixed" : "adaptive", 1));
    present_cfg(&window);
    assert(g_uncapped_display_lock == on);
    assert(g_uncapped_display_margin == adaptive);
    assert(uncapped_producer_period(target, 2000000000) == expected);
    return 0;
}
'''
        with tempfile.TemporaryDirectory(prefix='display-lock-startup-') as directory:
            path = Path(directory) / 'probe.c'
            binary = Path(directory) / 'probe'
            path.write_text(probe)
            javac, java = shutil.which('javac'), shutil.which('java')
            if not javac or not java:
                self.skipTest('javac/java required for actual Duo menu fixture')
            menu = ROOT / 'games/totk/android/java/com/aure/totk/setup/Settings.java'
            labels = Path(directory) / 'Strings.java'
            strings = (menu.parent / 'Strings.java').read_text()
            label = strings[strings.index('    static String latencyConstraint('):
                            strings.index('    static final String NEEDS_UPSCALER')]
            labels.write_text('package com.aure.totk.setup;\nfinal class Strings {\n'
                              'static final String LOCKED_FRAMEGEN = "Set by frame generation";\n' + label + '}\n')
            subprocess.run([javac, '--release', '17', '-d', directory, str(menu),
                            str(ROOT / 'games/totk/tests/settings/SettingsProbe.java'), str(labels)],
                           check=True, capture_output=True, text=True, timeout=30)
            generated = subprocess.run([java, '-cp', directory, 'com.aure.totk.setup.SettingsProbe'],
                                       input='envsoc CQ7790S en-GB frame_rate=30 gpu_feed=off\n',
                                       check=True, capture_output=True, text=True, timeout=30)
            settings = Path(directory) / 'settings.env'
            settings.write_text(generated.stdout.strip().replace('|', '\n'))
            self.assertNotIn('TOTK_UNCAPPED_DISPLAY_LOCK', settings.read_text())
            result = subprocess.run([cc, '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror',
                                     '-I', str(ROOT), str(path), '-o', str(binary)],
                                    capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            for mode in ('default', 'off', 'on', 'duo-menu', 'auto', 'invalid-auto', 'sixty', 'unlimited', 'framegen'):
                with self.subTest(mode=mode):
                    log = Path(directory) / f'{mode}.log'
                    env = dict(os.environ, TOTK_UNCAPPED_DISPLAY_LOCK='1' if mode == 'off' else '0',
                               TOTK_UNCAPPED_DISPLAY_LOCK_MARGIN='adaptive' if mode == 'off' else 'fixed')
                    env.pop('DM_NVN_PROF', None)
                    result = subprocess.run([str(binary), mode, str(log), str(settings)], env=env,
                                            capture_output=True, text=True, timeout=30)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    self.assertNotIn('[totk-display-lock]', result.stderr)  # pre-launch constructor sink
                    text = log.read_text()
                    on = mode != 'off'
                    adaptive = mode not in ('off', 'on')
                    banner = f'[totk-display-lock] TOTK_UNCAPPED_DISPLAY_LOCK={int(on)} (default 1)'
                    self.assertEqual(text.count(banner), 1, text)
                    self.assertEqual(text.count('[totk-display-margin] TOTK_UNCAPPED_DISPLAY_LOCK_MARGIN='), 1)
                    self.assertIn(f'TOTK_UNCAPPED_DISPLAY_LOCK_MARGIN={"adaptive" if adaptive else "fixed"} (default adaptive)', text)
                    locked = mode in ('default', 'on', 'duo-menu', 'auto')
                    self.assertEqual('source=Choreographer; locked' in text, locked, text)
                    if locked:
                        period = 33383548 if mode == 'duo-menu' else 24899999 if mode == 'auto' else 33197204
                        self.assertIn(f'period={period} ns ', text)
                    print(f'Android constructor/launch fixture mode={mode}: {text}', end='')

    def test_real_clock_publication_without_producer_mutex(self):
        """Compile real callback/fence publishers, atomic reader and adapter."""
        cc = shutil.which(os.environ.get('CC', 'cc'))
        if not cc:
            self.skipTest('native C compiler required')
        frontend = (ROOT / 'games/totk/runtime/frontend_android.c').read_text()
        producer = (ROOT / 'games/totk/third_party/d2r_gfx/gfx/nvn/hle_nvn.c').read_text()
        presenter = (ROOT / 'games/totk/android/gfx/vk_draw.c').read_text()

        def section(source, begin, end):
            start = source.index(begin)
            return source[start:source.index(end, start)]

        probe = r'''
#define _GNU_SOURCE
#define __ANDROID__ 1
#define TOTK_ANDROID_APP 1
#include "games/totk/runtime/present_clock.h"
#include "games/totk/android/gfx/display_clock.h"
#include "games/totk/android/gfx/display_pace.h"
#include "games/totk/android/gfx/uncapped_display_lock.h"
#include "games/totk/android/gfx/vk_present_slots.h"
#include <assert.h>
#include <pthread.h>
#include <sched.h>
#include <stdatomic.h>
#include <stdio.h>
#define LOG(...) do { fprintf(stderr, __VA_ARGS__); fputc('\n', stderr); } while (0)
typedef struct AChoreographerFrameCallbackData AChoreographerFrameCallbackData;
static int present_slots_on = 1, present_slots_auto, display_refresh_observed;
static int display_pace_on, predict_requested;
static display_pacer display_clock;
static pthread_mutex_t display_mu = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t display_cv = PTHREAD_COND_INITIALIZER, predict_cv = PTHREAD_COND_INITIALIZER;
static uint64_t present_timeline_generation = 1;
static void present_timeline_invalidate_locked(void) { present_timeline_generation++; }
static void present_timeline_publish_locked(const AChoreographerFrameCallbackData *data,
        int64_t frame_ns, int fresh) { (void)data; (void)frame_ns; (void)fresh; }
static void signal_vsync(void) { assert(0); } /* VI is deliberately disabled. */
'''
        probe += section(frontend, 'static int64_t display_period_ns =', 'static unsigned present_pending;')
        probe += section(frontend, '/* Lock-free producer clock publication.', '/* -1 leaves that lifecycle facet')
        probe += section(frontend, 'typedef struct {\n    uint64_t period, nominal, callback, fence, phase;',
                         'static struct {\n    predict_pacer model')
        probe += section(frontend, 'static void display_refresh(', 'static void display_frame(int64_t')
        probe += section(presenter, '/* Lock-free reservation event publication.',
                         '/* This snapshot never waits for a callback.')
        probe += r'''
enum { MFX_OFF };
static int g_uncapped_display_lock = 1, g_uncapped_display_slots = VK_PRESENT_SLOTS_CONFIG_FIXED, g_uncapped_display_margin, g_hz = 30;
static int uncapped_now(void) { return 1; }
static int dm_detclock_enabled(void) { return 0; }
static int mfx_enabled(void) { return MFX_OFF; }
static int (*runtime_cutscene_present_floor_active)(void);
'''
        probe += section(producer, 'static uint64_t uncapped_producer_period(', '\n#endif')
        probe += r'''
static _Atomic int writer_holds_mutex, release_writer;
static void *feedback_writer(void *arg) {
    (void)arg;
    for (unsigned i = 0; i < 100000; i++) pres_slot_feedback(1, i % 7 == 0 ? 2 : 0);
    return NULL;
}
static void *held_writer(void *arg) {
    (void)arg;
    assert(!pthread_mutex_lock(&display_mu));
    display_lock_publish_locked(); /* Actual production publication, not an accessor double. */
    atomic_store(&writer_holds_mutex, 1);
    while (!atomic_load(&release_writer)) sched_yield();
    assert(!pthread_mutex_unlock(&display_mu));
    return NULL;
}
int main(void) {
    const uint64_t thor = 16648602, hz120 = 8333333;
    uint64_t stamp = 1000000000;
    runtime_display_lock_observation snapshot = {.effective_ns = 77};
    assert(!runtime_android_display_lock_clock(&snapshot, stamp) && snapshot.effective_ns == 77);
    display_refresh(16666667, NULL);
    display_frame_observe((int64_t)stamp, NULL);
    assert(runtime_android_display_lock_clock(&snapshot, stamp));
    assert(!(snapshot.flags & (RUNTIME_DISPLAY_LOCK_CALLBACK | RUNTIME_DISPLAY_LOCK_FENCE)));
    assert(uncapped_producer_period(33333333, stamp) == 33333333); /* Nominal warm-up. */
    for (unsigned i = 0; i < 258; i++) {
        stamp += thor; display_frame_observe((int64_t)stamp, NULL);
    }
    assert(runtime_android_display_lock_clock(&snapshot, stamp));
    assert(snapshot.effective_ns == thor && snapshot.nominal_ns == 16666667);
    assert(snapshot.flags & RUNTIME_DISPLAY_LOCK_CALLBACK);
    assert(!(snapshot.flags & RUNTIME_DISPLAY_LOCK_FENCE));
    uint64_t epoch = snapshot.epoch;
    assert(epoch > 1 && uncapped_producer_period(33333333, stamp) == 33197204);
    pthread_t writer;
    assert(!pthread_create(&writer, NULL, held_writer, NULL));
    while (!atomic_load(&writer_holds_mutex)) sched_yield();
    /* A mutex-taking reader/adapter deadlocks here: writer release is AFTER
     * all reads. Process timeout catches that regression. No accessor stubs. */
    for (unsigned i = 0; i < 10000; i++) {
        assert(runtime_android_display_lock_clock(&snapshot, stamp));
        assert(snapshot.effective_ns == thor && snapshot.nominal_ns == 16666667);
        assert(snapshot.epoch == epoch && snapshot.frame_ns == stamp);
        assert(uncapped_producer_period(33333333, stamp) == 33197204);
    }
    atomic_store(&release_writer, 1); assert(!pthread_join(writer, NULL));
    /* A writer preempted mid-publication must cause one immediate failure,
     * not spinning, blocking or exposing partially published fields. */
    assert(!pthread_mutex_lock(&display_mu));
    uint64_t sequence = atomic_load(&display_lock_publication.sequence);
    atomic_store(&display_lock_publication.sequence, sequence + 1);
    snapshot.effective_ns = 77;
    assert(!runtime_android_display_lock_clock(&snapshot, stamp) && snapshot.effective_ns == 77);
    assert(uncapped_producer_period(33333333, stamp) == 33333333);
    atomic_store(&display_lock_publication.sequence, sequence);
    assert(!pthread_mutex_unlock(&display_mu));
    for (unsigned i = 0; i < 258; i++) runtime_android_display_presented(stamp + (uint64_t)i * thor);
    assert(runtime_android_display_lock_clock(&snapshot, stamp));
    assert(snapshot.flags & RUNTIME_DISPLAY_LOCK_FENCE);
    assert(snapshot.effective_ns == thor && uncapped_producer_period(33333333, stamp) == 33197204);
    assert(!pthread_mutex_lock(&display_mu));
    present_slots_on = 0; present_slots_auto = 1;
    assert(!pthread_mutex_unlock(&display_mu));
    g_uncapped_display_slots = VK_PRESENT_SLOTS_CONFIG_AUTO40; g_hz = 40;
    display_refresh((int64_t)hz120, NULL);
    assert(!runtime_android_display_lock_clock(&snapshot, stamp)); /* Old phase/new mode. */
    stamp += hz120; display_frame_observe((int64_t)stamp, NULL);
    assert(runtime_android_display_lock_clock(&snapshot, stamp));
    assert(snapshot.epoch > epoch && snapshot.nominal_ns == hz120);
    assert(!(snapshot.flags & (RUNTIME_DISPLAY_LOCK_CALLBACK | RUNTIME_DISPLAY_LOCK_FENCE)));
    assert(uncapped_producer_period(25000000, stamp) == 25000000);
    for (unsigned i = 0; i < 258; i++) {
        stamp += hz120; display_frame_observe((int64_t)stamp, NULL);
    }
    assert(runtime_android_display_lock_clock(&snapshot, stamp));
    assert(snapshot.effective_ns == hz120 && (snapshot.flags & RUNTIME_DISPLAY_LOCK_CALLBACK));
    assert(uncapped_producer_period(25000000, stamp) == 24899999);
    assert(runtime_android_display_lock_clock(&snapshot, stamp + 2 * hz120));
    snapshot.effective_ns = 77;
    assert(!runtime_android_display_lock_clock(&snapshot, stamp + 2 * hz120 + 1));
    assert(snapshot.effective_ns == 77 && !runtime_android_display_lock_clock(&snapshot, stamp - 1));
    assert(uncapped_producer_period(25000000, stamp + 2 * hz120 + 1) == 25000000);
    assert(!pthread_mutex_lock(&display_mu));
    display_period_ns = 8600000; /* Defensive >2% effective/nominal disagreement. */
    display_lock_publish_locked();
    assert(!pthread_mutex_unlock(&display_mu));
    assert(uncapped_producer_period(25000000, stamp) == 25000000);
    /* Real reservation-owner stores and producer loads, concurrently. */
    assert(atomic_is_lock_free(&g_reservation_late) && atomic_is_lock_free(&g_reservation_skipped));
    assert(!pthread_create(&writer, NULL, feedback_writer, NULL));
    runtime_present_slot_events previous = {0};
    for (unsigned i = 0; i < 100000; i++) {
        runtime_present_slot_events next = runtime_android_present_slot_events();
        assert(next.late >= previous.late && next.skipped >= previous.skipped);
        previous = next;
    }
    assert(!pthread_join(writer, NULL));
    runtime_present_slot_events totals = runtime_android_present_slot_events();
    assert(totals.late == 100000 && totals.skipped == 28572);
    /* Exercise the REAL adapter consuming these REAL published totals. */
    g_uncapped_display_margin = 1;
    g_uncapped_display_slots = VK_PRESENT_SLOTS_CONFIG_FIXED; g_hz = 30;
    present_slots_on = 1; present_slots_auto = 0;
    display_refresh(16666667, NULL);
    for (unsigned i = 0; i < 258; i++) {
        stamp += thor; display_frame_observe((int64_t)stamp, NULL);
    }
    uint64_t baseline = uncapped_producer_period(33333333, stamp);
    assert(baseline == 33197204);
    pres_slot_feedback(1, 2);
    for (unsigned i = 0; i < 62; i++) {
        stamp += thor; display_frame_observe((int64_t)stamp, NULL);
    }
    assert(uncapped_producer_period(33333333, stamp) == baseline - 100000);
    assert(runtime_android_present_slot_events().late == totals.late + 1);
    puts("real reservation feedback: concurrent monotonic lock-free stores/loads and adaptive producer step passed");
    puts("real publication: warm-up/callback/fence/epoch/auto40 freshness and 2% agreement passed; 10000 producer reads while writer holds display_mu; odd sequence returns immediately");
    return 0;
}
'''
        with tempfile.TemporaryDirectory(prefix='display-lock-publication-') as directory:
            path = Path(directory) / 'probe.c'
            binary = Path(directory) / 'probe'
            path.write_text(probe)
            for command in ([cc, '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', '-pthread',
                             '-I', str(ROOT), str(path), '-o', str(binary)], [str(binary)]):
                result = subprocess.run(command, capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            print(result.stdout, end='')
