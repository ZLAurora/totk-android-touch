"""Compile production slack integration without Android/GPU/device dependencies."""
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
GFX = ROOT / 'games/totk/android/gfx'
RUNTIME = ROOT / 'games/totk/runtime'


def function(source, name):
    pos = source.index(name + '(')
    start = source.rfind('\nstatic ', 0, pos) + 1
    brace = source.index('{', pos)
    depth, end = 1, brace + 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return source[start:end]


class PresentSlack(unittest.TestCase):
    def compile_run(self, source):
        with tempfile.TemporaryDirectory(prefix='present-slack-') as temp:
            path = Path(temp)
            (path / 'probe.c').write_text(source)
            subprocess.run(shlex.split(os.environ.get('CC', 'cc')) + [
                '-std=gnu11', '-O2', '-Wall', '-Wextra', '-Werror',
                '-I', str(RUNTIME), '-I', str(GFX), str(path / 'probe.c'),
                '-o', str(path / 'probe')], check=True)
            result = subprocess.run([str(path / 'probe')], check=True, capture_output=True, text=True)
            print(result.stdout, end='')
            return result.stdout

    def test_actual_handoff_off_no_calls_and_fence_adjacency(self):
        source = (GFX / 'vk_draw.c').read_text()
        start = source.index('    int slack_observe=')
        end = source.index('\n', source.index('    if (slack_observe) pres_slack_record', start))
        handoff = source[start:end]
        helpers = '\n'.join(function(source, name) for name in (
            'pres_slack_prepare', 'pres_slack_record', 'pres_slack_fence'))
        output = self.compile_run(r'''
#include "present_slack.h"
#include "vk_present_cadence.h"
#include <assert.h>
#include <stdio.h>
#define BASE UINT64_C(1000000000)
#define P UINT64_C(16666666)
#define LOGV(...) do { printf(__VA_ARGS__); puts(""); reports++; } while(0)
typedef struct { uint64_t desired_ns,refresh_ns,adaptive_epoch,generation; int generated,timeline_display; } pres_buf;
static int g_pres_slack_on;
static runtime_present_slack_counts g_pres_slack_counts;
static _Atomic uint64_t g_pres_slack_intervals[4];
static _Atomic uint64_t g_pres_slack_display_generation;
static unsigned clocks,reads,applies,reports;
static runtime_present_timelines fixture;
static uint64_t host_now_ns(void) { clocks++; return BASE; }
static int runtime_android_present_slack_snapshot(runtime_present_timelines *out,unsigned *reason) {
    reads++; *out=fixture; *reason=fixture.count ? RUNTIME_PRESENT_SLACK_KNOWN:RUNTIME_PRESENT_SLACK_NO_SNAPSHOT;
    return fixture.count!=0;
}
static void ASurfaceTransaction_apply(void *tx) { assert(tx==(void*)1); applies++; }
''' + helpers + '\nstatic void handoff(pres_buf *current) { void *tx=(void*)1;\n' + handoff + r'''
}
int main(void) {
    pres_buf b={.desired_ns=BASE+P,.refresh_ns=P,.timeline_display=0,.generation=1},before=b;
    runtime_present_slack_counts zero={0};
    for (unsigned i=0;i<300;i++) handoff(&b);
    assert(applies==300 && !clocks && !reads && !reports);
    assert(!memcmp(&b,&before,sizeof b));
    assert(!memcmp(&g_pres_slack_counts,&zero,sizeof zero));
    g_pres_slack_on=1;
    fixture=(runtime_present_timelines){.frame_ns=BASE,.sampled_ns=BASE,.refresh_ns=P,.count=1,
        .entries={{.expected_ns=BASE+P,.deadline_ns=BASE+P-12000000}}};
    for (unsigned i=0;i<300;i++) handoff(&b);
    assert(applies==600 && clocks==600 && reads==300 && reports==1);
    assert(!memcmp(&b,&before,sizeof b));
    assert(!memcmp(&g_pres_slack_counts,&zero,sizeof zero));
    b.generated=1; handoff(&b); b.generated=0; b.adaptive_epoch=1; handoff(&b); handoff(NULL);
    assert(clocks==600 && reads==300 && reports==1 && applies==603);
    vk_present_cadence c={0};
    vk_present_cadence_sample a={.id=1,.generation=1,.refresh_ns=P,.display_ns=BASE};
    vk_present_cadence_sample d=a; d.id=2; d.display_ns=BASE+3*P;
    pres_slack_fence(&c,d); vk_present_cadence_result(&c,d);
    pres_slack_fence(&c,a); vk_present_cadence_result(&c,a); /* late result joins its NEXT id */
    assert(atomic_load(&g_pres_slack_intervals[2])==1);
    pres_slack_fence(&c,a); /* duplicate ignored exactly like cadence */
    assert(atomic_load(&g_pres_slack_intervals[2])==1);
    a=d; a.id=3; a.display_ns+=P;
    pres_slack_fence(&c,a); vk_present_cadence_result(&c,a);
    assert(atomic_load(&g_pres_slack_intervals[0])==1);
    d=a; d.id=4; d.display_ns+=2*P;
    pres_slack_fence(&c,d); vk_present_cadence_result(&c,d);
    assert(atomic_load(&g_pres_slack_intervals[1])==1);
    a=d; a.id=5; a.display_ns=0;
    pres_slack_fence(&c,a); vk_present_cadence_result(&c,a);
    d=a; d.id=6; d.display_ns=BASE+8*P;
    pres_slack_fence(&c,d); vk_present_cadence_result(&c,d);
    assert(atomic_load(&g_pres_slack_intervals[3])==2); /* never bridge missing */
    a=d; a.id=7; a.refresh_ns=P/2; a.display_ns+=P/2;
    pres_slack_fence(&c,a); vk_present_cadence_result(&c,a);
    assert(atomic_load(&g_pres_slack_intervals[3])==3); /* refresh boundary unknown */
    for (unsigned i=0;i<300;i++) pres_slack_record((runtime_present_slack_result){.reason=RUNTIME_PRESENT_SLACK_NO_SNAPSHOT},BASE);
    assert(reports==2);
    for (unsigned i=0;i<4;i++) assert(!atomic_load(&g_pres_slack_intervals[i]));
    b.adaptive_epoch=0; b.desired_ns=BASE+2*P;
    for (unsigned i=0;i<300;i++) handoff(&b);
    assert(reports==3 && !memcmp(&g_pres_slack_counts,&zero,sizeof zero));
    fixture.count=0;
    for (unsigned i=0;i<300;i++) handoff(&b);
    assert(reports==4 && !memcmp(&g_pres_slack_counts,&zero,sizeof zero));
    puts("production handoff OFF no-call, ON report/reset, adjacent-ID fence classes PASS");
}
''')
        rows = [line for line in output.splitlines() if line.startswith('[present-slack] last300')]
        self.assertEqual(len(rows), 4)
        for line in rows:
            buckets = list(map(int, re.search(r'deadline-ms \[[^]]+\]=([\d/]+)', line)[1].split('/')))
            reasons = list(map(int, re.search(r'unknown-reasons \[[^]]+\]=([\d/]+)', line)[1].split('/')))
            horizon = list(map(int, re.search(r'horizon-excess-refresh \[[^]]+\]=([\d/]+)', line)[1].split('/')))
            self.assertEqual(sum(buckets), 300)
            self.assertEqual(sum(reasons), buckets[8])
            self.assertEqual(sum(horizon), reasons[3])
            self.assertIn('stale-max-refreshes=2', line)
        self.assertIn('=300/0/0/0/0/0/0/0/0/0 stale-max-refreshes', rows[1])
        self.assertIn('=0/0/0/300/0/0/0/0/0/0 stale-max-refreshes', rows[2])
        self.assertIn('horizon-excess-refresh [1,2,3+]=300/0/0', rows[2])

    def test_actual_callback_admission_off_no_api_or_publication(self):
        source = (RUNTIME / 'frontend_android.c').read_text()
        thread = function(source, 'display_thread')
        start = thread.index('    if (runtime_android_present_timeline_active()')
        end = thread.index('\n    pthread_mutex_lock', start)
        selection = thread[start:end]
        publish = '    if (present_slack_on) runtime_present_slack_publish(&present_slack_snapshot,&present_timeline_snapshot);'
        self.assertIn(publish, source)
        self.compile_run(r'''
#include "present_slack.h"
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
static int present_slack_on,api_loads,legacy_posts,api_posts;
static runtime_present_slack_snapshot present_slack_snapshot;
static runtime_present_timelines present_timeline_snapshot;
static int android_get_device_api_level(void) { return 33; }
static const char *present_timeline_load_api(void) { api_loads++; return NULL; }
static int runtime_android_present_timeline_active(void) { return 0; }
static int runtime_android_adaptive_slots_active(void) { return 0; }
static void display_frame(void) {}
static void display_vsync(void) {}
static void AChoreographer_postFrameCallback64(void *c,void (*callback)(void),void *arg) {
    (void)c;(void)callback;(void)arg;legacy_posts++;
}
static void post_vsync(void *c,void (*callback)(void),void *arg) {
    (void)c;(void)callback;(void)arg;api_posts++;
}
static struct {void (*post_vsync)(void*,void (*)(void),void*);} present_timeline_api={post_vsync};
''' + function(source, 'present_slack_configure') + '\nstatic void callback_start(void) {void *choreographer=NULL;\n' + selection + '\n}\nstatic void publish(void) {\n' + publish + r'''
}
int main(void) {
    unsetenv("TOTK_PRESENT_SLACK_STATS"); unsetenv("TOTK_FRAMEGEN");
    present_slack_configure(); callback_start(); publish();
    assert(!present_slack_on && !api_loads && legacy_posts==1 && !api_posts);
    assert(!atomic_load(&present_slack_snapshot.sequence));
    setenv("TOTK_PRESENT_SLACK_STATS","0",1); present_slack_configure();
    assert(!api_loads && !present_slack_on);
    setenv("TOTK_PRESENT_SLACK_STATS","01",1); present_slack_configure();
    assert(!api_loads && !present_slack_on);
    setenv("TOTK_PRESENT_SLACK_STATS","1",1); setenv("TOTK_FRAMEGEN","locked",1);
    present_slack_configure(); assert(!api_loads && !present_slack_on);
    unsetenv("TOTK_FRAMEGEN"); present_slack_configure(); callback_start(); publish();
    assert(present_slack_on && api_loads==1 && api_posts==1 && legacy_posts==1);
    assert(atomic_load(&present_slack_snapshot.sequence)==2);
    puts("production callback OFF no API/no publication, ON shared callback admission PASS");
}
''')


if __name__ == '__main__':
    unittest.main()
