"""Exercise production companion touch/focus policy with framework contract doubles.

The task manager's real multi-display routing is covered on devices; the host JVM
runs the production lifecycle, gesture, ordinary reclaim, and bounded cover-start recovery bodies.
"""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'games/totk/android/java/com/aure/totk/companion/PresentationController.java'


def section(source, start, end):
    begin = source.index(start)
    return source[begin:source.index(end, begin)]


PRELUDE = r'''
import java.util.*;
class Bundle {}
class SystemClock { static long now; static long uptimeMillis() { return now; } static long elapsedRealtime() { return now + 60000; } }
class Log { static int warnings; static void w(String tag, String text, Throwable error) { warnings++; } static void w(String tag, String text) { warnings++; } }
class ComponentName {
    final String name;
    ComponentName(String name) { this.name = name; }
    @Override public boolean equals(Object other) { return other instanceof ComponentName && name.equals(((ComponentName) other).name); }
    @Override public int hashCode() { return name.hashCode(); }
}
class ActivityManager {
    static class RecentTaskInfo { int taskId; ComponentName topActivity; }
    static class AppTask {
        final RecentTaskInfo info = new RecentTaskInfo();
        int moves;
        boolean fail;
        Runnable moved;
        AppTask(int id, String top) { info.taskId = id; info.topActivity = new ComponentName(top); }
        RecentTaskInfo getTaskInfo() { return info; }
        void moveToFront() { moves++; if (fail) throw new SecurityException("task unavailable"); if (moved != null) moved.run(); }
    }
    final List<AppTask> tasks = new ArrayList<>();
    int queries;
    List<AppTask> getAppTasks() { queries++; return tasks; }
}
class Display {
    final int id;
    Display() { this(0); }
    Display(int id) { this.id = id; }
    int getDisplayId() { return id; } int getState() { return 2; }
}
class DisplayManager {
    Display selected = new Display(4);
    Display getDisplay(int id) { return selected != null && selected.id == id ? selected : null; }
}
class DisplayClass { static final int NONE = 0, BUILT_IN = 1; }
class WindowManager {
    static class LayoutParams { int type = 2037, flags = 8; }
    static class InvalidDisplayException extends RuntimeException {}
}
class Window { WindowManager.LayoutParams getAttributes() { return new WindowManager.LayoutParams(); } }
class CoverSession {
    int dismissals, refreshes;
    void dismiss() { dismissals++; }
    void refresh(int kind, int id, boolean resumed) { refreshes++; }
}
class CompanionView { CompanionView(Object context, Object source) {} void setPage(int page) {} }
interface DisplayListener { void onDisplayAdded(int id); void onDisplayRemoved(int id); void onDisplayChanged(int id); }
class Activity {
    boolean focused = true, finishing, destroyed;
    final ActivityManager manager = new ActivityManager();
    final ComponentName component = new ComponentName("TotkActivity");
    boolean hasWindowFocus() { return focused; }
    boolean isFinishing() { return finishing; }
    boolean isDestroyed() { return destroyed; }
    int getTaskId() { return 17; }
    ComponentName getComponentName() { return component; }
    Display getDisplay() { return new Display(); }
    <T> T getSystemService(Class<T> type) { return type.cast(manager); }
}
class Application {
    interface ActivityLifecycleCallbacks {
        void onActivityStarted(Activity activity);
        void onActivityStopped(Activity activity);
        void onActivityCreated(Activity activity, Bundle state);
        void onActivityResumed(Activity activity);
        void onActivityPaused(Activity activity);
        void onActivitySaveInstanceState(Activity activity, Bundle state);
        void onActivityDestroyed(Activity activity);
    }
}
class Handler {
    final List<Runnable> pending = new ArrayList<>();
    final List<Runnable> delayed = new ArrayList<>();
    int posts;
    void post(Runnable value) { pending.add(value); posts++; }
    void postDelayed(Runnable value, long ms) { if (ms != 300) throw new AssertionError("unexpected debounce"); delayed.add(value); }
    void removeCallbacks(Runnable value) { pending.removeIf(x -> x == value); delayed.removeIf(x -> x == value); }
    void drainDelayed() { SystemClock.now += 300; List<Runnable> copy = new ArrayList<>(delayed); delayed.clear(); for (Runnable value : copy) value.run(); }
    void drain() { while (!pending.isEmpty()) pending.remove(0).run(); }
}
class MotionEvent {
    static final int ACTION_DOWN = 0, ACTION_UP = 1, ACTION_MOVE = 2, ACTION_CANCEL = 3, ACTION_POINTER_DOWN = 5, ACTION_POINTER_UP = 6;
    final int action;
    MotionEvent(int action) { this.action = action; }
    int getActionMasked() { return action; }
}
class Presentation {
    interface DismissListener { void dismissed(Object dialog); }
    Presentation() {}
    Presentation(Activity owner, Display display) {}
    protected void onCreate(Bundle state) {}
    Object getContext() { return this; }
    void setContentView(Object view) {}
    static boolean failNextShow;
    void show() {
        if (failNextShow) { failNextShow = false; throw new WindowManager.InvalidDisplayException(); }
        showing = true;
    }
    boolean showing = true, handled = true;
    int dispatched;
    boolean isShowing() { return showing; }
    Window getWindow() { return new Window(); }
    void setOnDismissListener(DismissListener listener) {}
    void dismiss() { showing = false; }
    public boolean dispatchTouchEvent(MotionEvent event) { dispatched++; return handled; }
}
class CoverActivity {
    static long token;
    static boolean top;
    static boolean isTopResumed(long expected) { return top && expected == token; }
}
public final class CompanionFocusProbe implements DisplayListener {
    final Activity owner = new Activity();
    final Handler main = new Handler();
    Presentation shown;
    int displayId = 4;
    boolean focusLogging;
    boolean preserveCoverRequested;
    final Object source = new Object();
    final int initialPage = 0;
    final DisplayManager displays = new DisplayManager();
    final CoverSession cover = new CoverSession();
    final ActivityManager.AppTask task = new ActivityManager.AppTask(17, "TotkActivity");
    int refreshes, dismissals;
    boolean coverRequested;
    final List<String> coverLogs = new ArrayList<>();
    void logCover(String message) { coverLogs.add(message); }
    static Display builtInDisplay(DisplayManager displays, Display own) { return displays.selected; }
    static void immersive(Window window, boolean secondary) {}
    void report() {}
    void reportCover(boolean effective, String reason) {}
'''

# Frozen main 10c033e ordinary top-loss policy, for differential post-wake tests.
# The repair must not change it, even when main automatically fights another display's app.
MAIN_TOP_RESUMED = r'''
    public void ownerTopResumed(boolean top) {
        topResumed = top;
        main.removeCallbacks(autoReturnInput);
        if (top) returnRequested = false;
        else {
            if (SystemClock.uptimeMillis() - autoReturnedAt < 1000) rapidAutoReturns++;
            else rapidAutoReturns = 0;
            if (rapidAutoReturns >= 3) autoReturnBlocked = true;
            if (!autoReturnBlocked && !touchInProgress) main.postDelayed(autoReturnInput, 300);
        }
        if (coverRequested && top) main.post(coverRefresh);
    }
    private void resetAutoReturn() {
        main.removeCallbacks(autoReturnInput);
        rapidAutoReturns = 0; autoReturnedAt = -1000; autoReturnBlocked = false;
    }
    private void requeueAutoReturn() {}
'''

MAIN_RETURN_INPUT = r'''
    private boolean returnInputToOwner() {
        if (closed || stopped || !resumed || topResumed
                || (returnRequested && SystemClock.uptimeMillis() - returnRequestedAt < 250)
                || !owner.hasWindowFocus() || owner.isFinishing() || owner.isDestroyed()) return false;
        return moveInputTaskToFront();
    }
'''

TESTS = r'''
    CompanionFocusProbe() {
        owner.manager.tasks.add(new ActivityManager.AppTask(3, "SetupActivity"));
        owner.manager.tasks.add(task);
        shown = new TouchPresentation();
        lifecycle.onActivityResumed(owner);
        ownerTopResumed(true);
        SystemClock.now = 1000;
        CoverActivity.token = 41; CoverActivity.top = false;
    }
    static void require(boolean condition, String reason) { if (!condition) throw new AssertionError(reason); }
    void event(int action) { shown.dispatchTouchEvent(new MotionEvent(action)); }
    void tap() { event(MotionEvent.ACTION_DOWN); event(MotionEvent.ACTION_UP); }
    void launchCover() {
        require(coverStartReady(), "cover launched without a focused, top-resumed owner");
        coverRequested = true;
        armCoverFocus(CoverActivity.token);
        main.post(coverReturnInput);
    }
    void coverTop(boolean top) {
        CoverActivity.top = top;
        coverTopResumedChanged(CoverActivity.token, top);
    }
    void coverTookFocus() {
        owner.focused = false;
        ownerTopResumed(false);
        coverTop(true);
    }
    public static void main(String[] args) {
        CompanionFocusProbe p = new CompanionFocusProbe();
        switch (args[0]) {
            case "gesture": {
                p.event(MotionEvent.ACTION_DOWN);
                p.ownerTopResumed(false);
                for (int i = 0; i < 100; i++) p.event(MotionEvent.ACTION_MOVE);
                p.event(MotionEvent.ACTION_POINTER_DOWN);
                p.event(MotionEvent.ACTION_POINTER_UP);
                require(p.task.moves == 0 && p.main.posts == 0, "drag/pinch reclaimed before final UP");
                p.event(MotionEvent.ACTION_UP);
                require(p.task.moves == 0 && p.main.posts == 1, "reclaim must follow dispatch, not interrupt it");
                p.main.drain();
                require(p.task.moves == 1 && p.owner.manager.tasks.get(0).moves == 0, "moved setup or wrong task");
                p.ownerTopResumed(true);
                for (int i = 0; i < 10; i++) { p.tap(); p.main.drain(); }
                require(p.task.moves == 1, "already-top owner repeatedly moved to front");
                p.event(MotionEvent.ACTION_DOWN); p.event(MotionEvent.ACTION_UP);
                p.ownerTopResumed(false); // DOWN's framework callback may arrive after UP but before its posted check.
                p.main.drain();
                require(p.task.moves == 2 && p.owner.manager.queries == 1, "late callback or cached own task failed");
                break;
            }
            case "cancel": {
                p.ownerTopResumed(false);
                p.event(MotionEvent.ACTION_UP);
                p.event(MotionEvent.ACTION_DOWN); p.event(MotionEvent.ACTION_CANCEL); p.event(MotionEvent.ACTION_UP);
                p.main.drain();
                require(p.task.moves == 0 && p.main.posts == 0, "interrupted or unowned gesture stole focus");
                p.event(MotionEvent.ACTION_DOWN); p.event(MotionEvent.ACTION_UP);
                p.lifecycle.onActivityPaused(p.owner); // Home/recents can arrive before the queued return runs.
                p.main.drain();
                require(p.task.moves == 0, "queued touch undid lifecycle pause");
                p.lifecycle.onActivityResumed(p.owner);
                p.owner.focused = false;
                p.tap(); p.main.drain();
                require(p.task.moves == 0, "a system overlay on the game display lost focus");
                break;
            }
            case "guards": {
                p.ownerTopResumed(false);
                p.owner.finishing = true; p.tap(); p.main.drain(); p.owner.finishing = false;
                p.owner.destroyed = true; p.tap(); p.main.drain(); p.owner.destroyed = false;
                p.closed = true; p.tap(); p.main.drain(); p.closed = false;
                p.stopped = true; p.tap(); p.main.drain(); p.stopped = false;
                p.task.info.topActivity = new ComponentName("SetupActivity"); p.tap(); p.main.drain();
                require(p.task.moves == 0, "inactive owner or setup top was moved");
                p.task.info.topActivity = p.owner.component;
                p.lifecycle.onActivityPaused(p.owner);
                p.lifecycle.onActivityResumed(new Activity());
                p.tap(); p.main.drain();
                require(p.task.moves == 0, "another activity resumed the owner");
                p.lifecycle.onActivityResumed(p.owner);
                p.lifecycle.onActivityPaused(new Activity());
                p.tap(); p.main.drain();
                require(p.task.moves == 1, "another activity paused the owner");
                break;
            }
            case "retry": {
                p.ownerTopResumed(false);
                p.tap(); p.tap();
                require(p.main.posts == 1, "same-loop gestures were not coalesced");
                p.main.drain();
                require(p.task.moves == 1, "first claim missing");
                SystemClock.now += 249; p.tap(); p.main.drain();
                require(p.task.moves == 1, "pending/no-op claim spammed moveToFront");
                SystemClock.now++; p.tap(); p.main.drain();
                require(p.task.moves == 2, "no-op claim permanently blocked the next touch");
                SystemClock.now += 250; p.task.fail = true; p.tap(); p.main.drain();
                require(Log.warnings == 1, "failed claim not reported");
                p.task.fail = false; p.tap(); p.main.drain();
                require(p.task.moves == 4, "failed claim permanently blocked the next touch");
                break;
            }
            case "automatic": {
                p.ownerTopResumed(false);
                require(p.task.moves == 0 && p.main.delayed.size() == 1, "overlay loss was not debounced");
                p.main.drainDelayed();
                require(p.task.moves == 1, "overlay loss did not return controller focus");
                for (int i = 0; i < 3; i++) {
                    p.ownerTopResumed(true);
                    SystemClock.now += 100;
                    p.ownerTopResumed(false);
                    p.main.drainDelayed();
                }
                require(p.task.moves == 3 && p.autoReturnBlocked, "competing window was fought indefinitely");
                SystemClock.now += 2000;
                p.ownerTopResumed(false); p.main.drainDelayed();
                require(p.task.moves == 3, "circuit breaker reset without player intent");
                p.tap(); p.main.drain();
                require(p.task.moves == 4 && !p.autoReturnBlocked, "companion touch did not reset recovery");
                CompanionFocusProbe paused = new CompanionFocusProbe();
                paused.ownerTopResumed(false);
                paused.lifecycle.onActivityPaused(paused.owner);
                paused.main.drainDelayed();
                require(paused.task.moves == 0, "automatic recovery undid a lifecycle pause");
                paused.lifecycle.onActivityResumed(paused.owner);
                paused.ownerTopResumed(false);
                paused.event(MotionEvent.ACTION_DOWN);
                paused.main.drainDelayed();
                require(paused.task.moves == 0, "automatic recovery interrupted a companion drag");
                paused.event(MotionEvent.ACTION_CANCEL);
                paused.main.drain();
                require(paused.task.moves == 0, "cancelled drag requested recovery");
                break;
            }
            case "cover-start-focus-loss": {
                p.launchCover();
                p.coverTookFocus(); // Both notifications arrive before either queued startup check.
                p.main.drain();
                require(p.task.moves == 1 && p.coverFocusToken == 0, "expected cover focus loss was not repaired once");
                require(p.coverLogs.contains("cover recovery token=41 result=moved"), "recovery result missed native-log sink");
                p.main.drainDelayed();
                p.coverTop(true); p.main.drain();
                require(p.task.moves == 1, "ordinary auto path or repeated top callback bypassed the one-use limit");
                require(!p.returnInputToOwner(), "ordinary reclaim lost its window-focus guard");
                p = new CompanionFocusProbe(); p.launchCover();
                p.owner.focused = false; p.coverTop(true); // Cover authority can precede the owner's callback.
                p.main.drain();
                require(p.task.moves == 1, "stale owner top-resumed callback suppressed cover-authorized recovery");
                break;
            }
            case "cover-competing-ui": {
                p.launchCover();
                p.coverTookFocus();
                p.coverTop(false); // Settings/another Activity takes top-resumed before the queued checks.
                p.main.drain(); p.main.drainDelayed();
                require(p.task.moves == 0 && p.coverFocusToken == 0, "cover recovery fronted over competing UI");
                require(p.coverLogs.contains("cover recovery canceled token=41 reason=competing_top_resumed"),
                        "competing UI cancellation missed native-log sink");
                p.coverTop(true); p.main.drain();
                require(p.task.moves == 0, "later cover focus rearmed a canceled startup");
                break;
            }
            case "cover-gesture-and-authority": {
                p.launchCover();
                p.owner.focused = false; p.ownerTopResumed(false);
                p.main.drain();
                require(p.task.moves == 0, "start/attach alone invented cover top-resumed authority");
                p.event(MotionEvent.ACTION_DOWN);
                p.coverTop(true); p.main.drain();
                require(p.task.moves == 0 && p.coverFocusToken != 0, "startup interrupted or discarded an active gesture");
                p.event(MotionEvent.ACTION_UP); p.main.drain();
                require(p.task.moves == 1, "final UP did not complete the bounded startup recovery");
                break;
            }
            case "cover-expiry-stale-coalescing": {
                p.launchCover(); p.coverTookFocus();
                SystemClock.now += 1001; p.main.drain();
                require(p.task.moves == 0 && p.coverFocusToken == 0, "expired startup fronted the game");
                p = new CompanionFocusProbe(); p.launchCover(); p.coverTookFocus();
                p.coverTopResumedChanged(999, false); p.reclaimAfterCover(999);
                p.returnRequested = true; p.returnRequestedAt = SystemClock.now;
                p.main.drain();
                require(p.task.moves == 0 && p.coverFocusToken == 0, "startup ignored existing reclaim coalescing");
                break;
            }
            case "cover-lifecycle-task-guards": {
                for (String guard : new String[]{"pause", "stop", "close", "finish", "destroy", "task-top", "task-id", "breaker"}) {
                    p = new CompanionFocusProbe(); p.launchCover(); p.coverTookFocus();
                    switch (guard) {
                        case "pause": p.lifecycle.onActivityPaused(p.owner); break;
                        case "stop": p.stopped = true; break;
                        case "close": p.closed = true; break;
                        case "finish": p.owner.finishing = true; break;
                        case "destroy": p.owner.destroyed = true; break;
                        case "task-top": p.task.info.topActivity = new ComponentName("SetupActivity"); break;
                        case "task-id": p.inputTask = p.task; p.task.info.taskId = 99; break;
                        case "breaker": p.autoReturnBlocked = true; break;
                    }
                    p.main.drain();
                    require(p.task.moves == 0, "startup bypassed " + guard);
                }
                break;
            }
            case "cover-start-ready": {
                require(p.coverStartReady(), "focused resumed owner was not ready");
                p.owner.focused = false; require(!p.coverStartReady(), "unfocused owner started cover"); p.owner.focused = true;
                p.topResumed = false; require(!p.coverStartReady(), "non-top owner started cover"); p.topResumed = true;
                p.touchInProgress = true; require(!p.coverStartReady(), "gesture started cover"); p.touchInProgress = false;
                p.lifecycle.onActivityPaused(p.owner); require(!p.coverStartReady(), "paused owner started cover");
                break;
            }
            case "diagnostic-order": {
                p.focusLogging = true;
                p.launchCover();
                p.coverTookFocus();
                p.onDisplayChanged(4); // A display callback cancels the armed cover before queued reclaim.
                p.main.drain(); p.main.drainDelayed();
                require(p.task.moves == 0 && p.coverFocusToken == 0 && p.cover.dismissals >= 1,
                        "diagnostics changed dismissal or stale-recovery behavior");
                int changed = -1, dismissed = -1, canceled = -1;
                for (int i = 0; i < p.coverLogs.size(); i++) {
                    String line = p.coverLogs.get(i);
                    if (line.contains("event=display_changed detail=4")) changed = i;
                    if (dismissed < 0 && line.contains("event=presentation_dismiss_request")) dismissed = i;
                    if (line.contains("reason=dismiss")) canceled = i;
                }
                require(changed >= 0 && changed < dismissed && dismissed < canceled, "cause/order missing");
                String line = p.coverLogs.get(changed);
                require(line.contains("uptime_ms=1000 elapsed_ms=61000") && line.contains("window_focus=false")
                        && line.contains("top=false") && line.contains("cover_token=41")
                        && line.contains("cover_top=true") && line.contains("second_display=4")
                        && line.contains("type=2037 flags=8"), "diagnostic authority/window snapshot missing");
                p = new CompanionFocusProbe();
                p.ownerTopResumed(false);
                p.tap(); p.main.drain();
                require(p.coverLogs.isEmpty() && p.task.moves == 1, "default-off logging changed ordinary touch");
                break;
            }
            case "wake-before":
            case "wake-after": {
                p.preserveCoverRequested = true;
                p.lifecycle.onActivityPaused(p.owner);
                Activity launcher = new Activity();
                SystemClock.now = 1000; // Synthetic wake origin, not a device timing measurement.
                if (args[0].equals("wake-before")) {
                    SystemClock.now = 1068; p.lifecycle.onActivityResumed(launcher);
                    SystemClock.now = 1090; p.lifecycle.onActivityResumed(p.owner);
                } else {
                    SystemClock.now = 1069; p.lifecycle.onActivityResumed(p.owner);
                }
                p.ownerTopResumed(true);
                SystemClock.now = 1300; p.launchCover();
                long token = p.coverFocusToken, deadline = p.coverFocusDeadline;
                Presentation original = p.shown;
                SystemClock.now = 1316; p.onDisplayChanged(4);
                require(p.shown != original, "same-panel resources were not rebuilt");
                if (args[0].equals("wake-after")) {
                    SystemClock.now = 1322; p.lifecycle.onActivityResumed(launcher);
                    SystemClock.now = 1344; p.onDisplayChanged(4);
                }
                require(p.coverFocusToken == token && p.coverFocusDeadline == deadline && p.cover.dismissals == 0,
                        "window replacement canceled/rearmed the live cover or extended its deadline");
                SystemClock.now = 1362; p.owner.focused = false; p.ownerTopResumed(false);
                p.main.drain(); // No cover authority yet: an onResume/top-loss alone cannot reclaim.
                require(p.task.moves == 0 && p.coverFocusToken == token, "owner top-loss discarded recovery");
                if (args[0].equals("wake-after")) {
                    SystemClock.now = 1590; p.lifecycle.onActivityResumed(launcher);
                }
                CompanionFocusProbe waking = p;
                p.task.moved = () -> waking.main.post(() -> {
                    waking.owner.focused = true; waking.ownerTopResumed(true); CoverActivity.top = false;
                });
                // With the cover no longer canceled, its attach/top callback can complete.
                // Framework scheduling is a double; this is not a predicted hardware timestamp.
                SystemClock.now = 1650; p.coverTop(true); p.main.drain();
                require(p.task.moves == 1 && p.topResumed && p.owner.focused
                        && p.coverFocusToken == 0 && SystemClock.now <= deadline,
                        "L1/L2 ordering did not end in one acknowledged reclaim within the ORIGINAL deadline");
                p.coverTop(true); p.main.drain(); p.main.drainDelayed();
                require(p.task.moves == 1 && p.cover.dismissals == 0, "cover recovery repeated after completion");
                break;
            }
            case "wake-guards": {
                for (String guard : new String[]{"expired", "paused", "removed", "selection", "competing", "stopped", "closed"}) {
                    p = new CompanionFocusProbe(); p.preserveCoverRequested = true; p.launchCover();
                    p.onDisplayChanged(4); p.owner.focused = false; p.ownerTopResumed(false);
                    switch (guard) {
                        case "expired": SystemClock.now = p.coverFocusDeadline + 1; break;
                        case "paused": p.lifecycle.onActivityPaused(p.owner); break;
                        case "removed": p.displays.selected = null; p.onDisplayRemoved(4); break;
                        case "selection": p.displays.selected = new Display(5); p.onDisplayChanged(4); break;
                        case "competing": p.coverTop(true); p.coverTop(false); break;
                        case "stopped": p.lifecycle.onActivityStopped(p.owner); break;
                        case "closed": p.closed = true; break;
                    }
                    if (!guard.equals("competing")) p.coverTop(true);
                    p.main.drain(); p.main.drainDelayed();
                    require(p.task.moves == 0, "preserved recovery bypassed " + guard);
                }
                break;
            }
            case "wake-gesture": {
                p.preserveCoverRequested = true; p.launchCover(); long deadline = p.coverFocusDeadline;
                p.onDisplayChanged(4); p.owner.focused = false; p.ownerTopResumed(false);
                p.event(MotionEvent.ACTION_DOWN); p.coverTop(true); p.main.drain();
                require(p.task.moves == 0 && p.coverFocusDeadline == deadline, "replacement interrupted a gesture");
                p.event(MotionEvent.ACTION_UP); p.main.drain();
                require(p.task.moves == 1 && p.coverFocusDeadline == deadline, "final UP lost the preserved recovery");
                break;
            }
            case "post-window-focused":
            case "post-window-unfocused": {
                p.preserveCoverRequested = true; p.coverRequested = true;
                p.coverFocusToken = 0; // Original recovery already consumed, not rearmed by later user intent.
                SystemClock.now = 5000;
                p.lifecycle.onActivityResumed(new Activity()); // Deliberate second-panel app.
                p.owner.focused = args[0].equals("post-window-focused");
                p.ownerTopResumed(false);
                p.main.drain(); p.main.drainDelayed();
                p.reclaimAfterCover(CoverActivity.token); p.main.drain();
                System.out.println("ordinary moves=" + p.task.moves + " top=" + p.topResumed
                        + " pending=" + p.returnRequested + " token=" + p.coverFocusToken);
                break;
            }
            case "ordinary-wake-optout": {
                p.focusLogging = true;
                p.preserveCoverRequested = false; // Isolate ordinary return: preservation is explicitly OFF.
                p.lifecycle.onActivityPaused(p.owner);
                SystemClock.now = 1069; p.lifecycle.onActivityResumed(p.owner); p.ownerTopResumed(true);
                SystemClock.now = 1300; p.launchCover();
                SystemClock.now = 1316; p.onDisplayChanged(4);
                SystemClock.now = 1322; p.lifecycle.onActivityResumed(new Activity());
                SystemClock.now = 1344; p.onDisplayChanged(4);
                SystemClock.now = 1362; p.ownerTopResumed(false);
                SystemClock.now = 1400; p.onDisplayChanged(4); // Drops the queued +300 ms ordinary return.
                SystemClock.now = 1590; p.lifecycle.onActivityResumed(new Activity());
                require(p.coverFocusToken == 0 && !CoverActivity.top && p.main.delayed.size() == 1,
                        "opt-out did not retain one ordinary callback after cover cancellation/re-show");
                CompanionFocusProbe waking = p;
                p.task.moved = () -> waking.main.post(() -> waking.ownerTopResumed(true));
                p.main.drain(); p.main.drainDelayed(); p.main.drain();
                require(p.task.moves == 1 && p.topResumed && SystemClock.now < 2000,
                        "L2 opt-out ordering did not regain top through the ordinary return");
                require(p.coverLogs.stream().anyMatch(line -> line.contains("event=ordinary_return_requeued detail=300"))
                        && p.coverLogs.stream().anyMatch(line -> line.contains("event=ordinary_return_moved detail=17"))
                        && p.coverLogs.stream().noneMatch(line -> line.contains("event=cover_token_return_moved")),
                        "ordinary-versus-cover attribution is missing or wrong");
                break;
            }
            case "ordinary-requeue-focus-guard": {
                p.owner.focused = false; p.ownerTopResumed(false); p.onDisplayChanged(4);
                p.main.drain(); p.main.drainDelayed();
                require(p.task.moves == 0 && !p.autoReturnPending && !p.droppedReturn,
                        "ordinary return bypassed hasWindowFocus or retained a consumed attempt");
                p.owner.focused = true; p.onDisplayChanged(4);
                p.main.drain(); p.main.drainDelayed();
                require(p.task.moves == 0 && p.main.delayed.isEmpty(),
                        "replacement invented a retry after the ordinary attempt had already been consumed");
                p.ownerTopResumed(true); p.onDisplayChanged(4);
                require(p.main.delayed.isEmpty() && !p.droppedReturn, "top gain failed to clear dropped intent");
                break;
            }
            case "ordinary-requeue-breaker": {
                p.ownerTopResumed(false); p.onDisplayChanged(4); p.main.drainDelayed();
                for (int i = 0; i < 3; i++) {
                    p.ownerTopResumed(true); SystemClock.now += 100; p.ownerTopResumed(false);
                    p.onDisplayChanged(4); p.main.drainDelayed();
                }
                require(p.task.moves == 3 && p.autoReturnBlocked, "replacement bypassed the rapid-return breaker");
                p.onDisplayChanged(4); p.onDisplayChanged(4); p.main.drain(); p.main.drainDelayed();
                require(p.task.moves == 3 && p.main.delayed.isEmpty(), "replacement rearmed a blocked focus fight");
                break;
            }
            case "review-stale-intent": {
                p.owner.focused = false; p.ownerTopResumed(false);
                p.main.drainDelayed();
                p.owner.focused = true; SystemClock.now += 5000;
                Presentation previous = p.shown;
                p.onDisplayChanged(0);
                require(p.shown == previous, "review requires no window replacement");
                p.main.drainDelayed();
                System.out.println("review moves=" + p.task.moves);
                break;
            }
            case "review-unacknowledged-loop": {
                p.ownerTopResumed(false); p.main.drainDelayed();
                for (int i = 0; i < 5; i++) {
                    SystemClock.now += 100; p.onDisplayChanged(0); p.main.drainDelayed();
                }
                System.out.println("review moves=" + p.task.moves + " rapid=" + p.rapidAutoReturns + " blocked=" + p.autoReturnBlocked);
                break;
            }
            case "review-cover-ordinary-duplicate": {
                p.preserveCoverRequested = true; p.launchCover();
                p.ownerTopResumed(false); p.onDisplayChanged(4);
                p.coverTop(true); p.main.drain();
                require(p.task.moves == 1, "expected first cover-authorized move");
                require(!p.autoReturnPending && !p.droppedReturn && p.main.delayed.isEmpty(),
                        "cover consumption left an ordinary callback pending");
                p.main.drainDelayed(); // Withhold owner top-gain ack beyond the 250 ms coalescer.
                System.out.println("review moves=" + p.task.moves);
                break;
            }
            case "review-requeue-admission": {
                for (String guard : new String[]{"paused", "top", "breaker", "touch", "not-showing", "missing", "stopped", "closed"}) {
                    p = new CompanionFocusProbe(); p.ownerTopResumed(false);
                    p.dismissPresentation(); p.shown = p.new TouchPresentation(); p.displayId = 4;
                    switch (guard) {
                        case "paused": p.lifecycle.onActivityPaused(p.owner); break;
                        case "top": p.ownerTopResumed(true); break;
                        case "breaker": p.autoReturnBlocked = true; break;
                        case "touch": p.touchInProgress = true; break;
                        case "not-showing": p.shown.showing = false; break;
                        case "missing": p.shown = null; break;
                        case "stopped": p.stopped = true; break;
                        case "closed": p.closed = true; break;
                    }
                    p.requeueAutoReturn(); p.main.drain(); p.main.drainDelayed();
                    require(p.task.moves == 0 && p.main.delayed.isEmpty() && !p.droppedReturn,
                            "admission bypassed or deferred intent for " + guard);
                }
                System.out.println("review admission=guarded");
                break;
            }
            case "ordinary-before-cover-delayed-ack": {
                p.preserveCoverRequested = true; p.launchCover();
                p.ownerTopResumed(false); p.onDisplayChanged(4);
                p.main.drain(); p.main.drainDelayed();
                require(p.task.moves == 1 && p.coverFocusToken == 0, "ordinary move did not consume cover recovery");
                SystemClock.now += 400; p.coverTop(true); p.main.drain(); p.main.drainDelayed();
                require(p.task.moves == 1, "late cover callback duplicated an unacknowledged ordinary move");
                break;
            }
            case "dropped-intent-cleared": {
                for (String action : new String[]{"pause", "stop", "top"}) {
                    p = new CompanionFocusProbe(); p.ownerTopResumed(false); p.dismissPresentation();
                    require(p.droppedReturn && !p.autoReturnPending, "expected a real dropped callback");
                    switch (action) {
                        case "pause": p.lifecycle.onActivityPaused(p.owner); break;
                        case "stop": p.lifecycle.onActivityStopped(p.owner); break;
                        case "top": p.ownerTopResumed(true); break;
                    }
                    require(!p.droppedReturn && !p.autoReturnPending, "lifecycle/top change retained dropped intent");
                }
                break;
            }
            case "review-display-absence": {
                p.ownerTopResumed(false);
                p.displays.selected = null;
                p.onDisplayChanged(4);
                require(p.shown == null && p.main.delayed.isEmpty()
                        && !p.autoReturnPending && !p.droppedReturn, "absence retained return intent");
                p.onDisplayRemoved(4); // Dismissal has already reset displayId to -1.
                SystemClock.now += 5000;
                p.displays.selected = new Display(5); p.onDisplayAdded(5);
                p.main.drain(); p.main.drainDelayed();
                System.out.println("absence moves=" + p.task.moves + " display=" + p.displayId);
                break;
            }
            case "replacement-different-display":
            case "replacement-show-failure": {
                for (boolean preserve : new boolean[]{false, true}) {
                    p = new CompanionFocusProbe(); p.preserveCoverRequested = preserve;
                    p.ownerTopResumed(false);
                    if (args[0].equals("replacement-show-failure")) {
                        Presentation.failNextShow = true; p.onDisplayChanged(4);
                        require(p.shown == null && !p.autoReturnPending && !p.droppedReturn
                                && p.main.delayed.isEmpty(), "failed show retained return intent");
                        SystemClock.now += 5000;
                        p.displays.selected = new Display(5); p.onDisplayAdded(5);
                    } else {
                        p.displays.selected = new Display(5); p.onDisplayChanged(4);
                    }
                    p.main.drain(); p.main.drainDelayed();
                    require(p.task.moves == 0 && p.displayId == 5 && !p.autoReturnPending && !p.droppedReturn
                            && p.main.delayed.isEmpty(), "different display inherited the canceled return");
                }
                break;
            }
            default: throw new AssertionError("unknown scenario");
        }
        System.out.println("passed " + args[0]);
    }
}
'''


class CompanionFocusTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.java, javac = shutil.which('java'), shutil.which('javac')
        if not cls.java or not javac:
            raise unittest.SkipTest('host JDK required')
        cls.temp = tempfile.TemporaryDirectory(prefix='companion-focus-')
        cls.addClassCleanup(cls.temp.cleanup)
        cls.work = Path(cls.temp.name)
        source = SOURCE.read_text()
        fields = section(source, '    private boolean closed,', '    public PresentationController(')
        top = section(source, '    public void ownerTopResumed(', '    /** Coalesced')
        reclaim = section(source, '    private boolean returnInputToOwner()', '    private void dismiss()')
        touch = section(source, '            private boolean touching;', '            @Override protected void onCreate(')
        cover_fields = section(source, '    private long coverFocusToken,', '    private final ViewTreeObserver.')
        cover_reclaim = section(source, '    private void reclaimAfterCover(', '    private boolean startCover(')
        trace = section(source, '    private void traceFocus(', '    private void logCover(')
        dismiss = section(source, '    private void dismiss()', '    /** These presentation displays')
        display_events = section(source, '    @Override public void onDisplayAdded(', '    public void close()')
        refresh = section(source, '    private void refresh()', '    @Override public void onDisplayAdded(')
        refresh_cover = section(source, '    private void refreshCover(', '    /** Whether the companion')
        shared = fields + cover_fields + cover_reclaim + trace + dismiss + display_events + refresh + refresh_cover
        touch_class = '\n    final class TouchPresentation extends Presentation {\n' + touch + '\n    }\n'
        candidate = PRELUDE + shared + top + reclaim + touch_class + TESTS
        main_reclaim = MAIN_RETURN_INPUT + section(source, '    private boolean moveInputTaskToFront()', '    private void dismiss()')
        baseline = (PRELUDE + shared + MAIN_TOP_RESUMED + main_reclaim + touch_class + TESTS).replace('CompanionFocusProbe', 'MainFocusProbe')
        probe = cls.work / 'CompanionFocusProbe.java'
        probe.write_text(candidate)
        cls.command([javac, '--release', '17', '-d', cls.work, probe])
        probe = cls.work / 'MainFocusProbe.java'
        # Same doubles in the same output directory; execute each class in a separate JVM.
        probe.write_text(baseline)
        cls.command([javac, '--release', '17', '-d', cls.work, probe])

    @staticmethod
    def command(args):
        result = subprocess.run(list(map(str, args)), capture_output=True, text=True, timeout=60)
        if result.returncode:
            raise AssertionError(result.stdout + result.stderr)
        return result

    def probe(self, scenario):
        result = self.command([self.java, '-cp', self.work, 'CompanionFocusProbe', scenario])
        self.assertIn('passed ' + scenario, result.stdout)

    def test_final_touch_returns_only_the_exact_owner_task(self):
        self.probe('gesture')

    def test_interrupted_gestures_and_queued_background_touches_never_refocus(self):
        self.probe('cancel')

    def test_owner_lifecycle_window_and_task_top_guards(self):
        self.probe('guards')

    def test_claims_coalesce_and_failed_or_noop_claims_can_retry_on_touch(self):
        self.probe('retry')

    def test_overlay_focus_loss_is_debounced_and_competing_windows_stop_recovery(self):
        self.probe('automatic')

    def test_cover_start_repairs_both_window_and_top_resumed_focus_loss_once(self):
        self.probe('cover-start-focus-loss')

    def test_cover_start_never_fronts_over_competing_top_resumed_ui(self):
        self.probe('cover-competing-ui')

    def test_cover_start_waits_for_positive_cover_authority_and_final_gesture_up(self):
        self.probe('cover-gesture-and-authority')

    def test_cover_start_expiry_stale_tokens_and_existing_coalescing_are_bounded(self):
        self.probe('cover-expiry-stale-coalescing')

    def test_cover_start_preserves_lifecycle_task_identity_and_breaker_guards(self):
        self.probe('cover-lifecycle-task-guards')

    def test_cover_creation_waits_for_focused_top_resumed_owner(self):
        self.probe('cover-start-ready')

    def test_opt_in_diagnostic_records_display_dismissal_before_canceled_recovery(self):
        self.probe('diagnostic-order')

    def test_launcher_before_game_single_resume_keeps_original_cover_recovery(self):
        self.probe('wake-before')

    def test_game_before_launcher_double_resume_and_replacement_reclaims_before_original_deadline(self):
        self.probe('wake-after')

    def test_preserved_cover_cannot_override_expiry_pause_display_selection_or_competing_authority(self):
        self.probe('wake-guards')

    def test_same_panel_replacement_keeps_gesture_deferral_and_original_deadline(self):
        self.probe('wake-gesture')

    def test_l2_with_cover_preservation_off_recovers_through_requeued_ordinary_return(self):
        self.probe('ordinary-wake-optout')

    def test_requeued_ordinary_return_keeps_window_focus_guard_and_ends_at_top_gain(self):
        self.probe('ordinary-requeue-focus-guard')

    def test_replacement_cannot_bypass_three_rapid_return_breaker(self):
        self.probe('ordinary-requeue-breaker')

    def test_ordinary_return_decision_guards_are_byte_identical_to_main(self):
        source = SOURCE.read_text()
        current = section(source, '    private boolean returnInputToOwner()', '    private boolean moveInputTaskToFront()')
        start = '        if (closed || stopped || !resumed || topResumed'
        self.assertEqual(section(current, start, '        boolean moved ='),
                         section(MAIN_RETURN_INPUT, start, '        return moveInputTaskToFront();'))


    def test_deliberate_second_panel_app_after_window_is_identical_to_main(self):
        for scenario in ('post-window-focused', 'post-window-unfocused'):
            with self.subTest(scenario=scenario):
                candidate = self.command([self.java, '-cp', self.work, 'CompanionFocusProbe', scenario])
                baseline = self.command([self.java, '-cp', self.work, 'MainFocusProbe', scenario])
                self.assertEqual(candidate.stdout, baseline.stdout)

    def compare_main(self, scenario, expected):
        results = [self.command([self.java, '-cp', self.work, kind, scenario]).stdout
                   for kind in ('CompanionFocusProbe', 'MainFocusProbe')]
        for result in results:
            self.assertIn(expected, result)
        self.assertEqual(*results)

    def test_review_refused_intent_does_not_retry_on_unrelated_display_change(self):
        self.compare_main('review-stale-intent', 'review moves=0')

    def test_review_unacknowledged_request_does_not_retry_without_new_top_loss(self):
        self.compare_main('review-unacknowledged-loop', 'review moves=1 rapid=0 blocked=false')

    def test_review_cover_move_consumes_ordinary_timer_before_delayed_ack(self):
        self.compare_main('review-cover-ordinary-duplicate', 'review moves=1')

    def test_review_requeue_admission_matrix(self):
        self.compare_main('review-requeue-admission', 'review admission=guarded')

    def test_ordinary_move_consumes_later_cover_callback_with_delayed_ack(self):
        self.probe('ordinary-before-cover-delayed-ack')

    def test_pause_stop_and_top_gain_clear_dropped_intent(self):
        self.probe('dropped-intent-cleared')

    def test_review_display_absence_removal_and_delayed_different_addition_match_main(self):
        self.compare_main('review-display-absence', 'absence moves=0 display=5')

    def test_replacement_on_a_different_display_cannot_restore_old_intent(self):
        self.probe('replacement-different-display')

    def test_failed_show_cannot_restore_old_intent_on_a_later_display(self):
        self.probe('replacement-show-failure')


class NativeInputFocusTests(unittest.TestCase):
    def test_routing_changes_release_held_input_without_resuming_a_paused_game(self):
        cc = shutil.which('cc')
        if not cc:
            self.skipTest('host C compiler required')
        source = (ROOT / 'games/totk/runtime/frontend_android.c').read_text()
        reset = section(source, 'void runtime_android_game_input_focus(', 'static void android_game_lifecycle_pause(')
        gate = section(source, 'static int handle_input(', '    int pad = ')
        prelude = r'''
#include <stdint.h>
#include <assert.h>
typedef void JNIEnv;
typedef void *jclass;
typedef unsigned char jboolean;
typedef struct { int type; int64_t time, down; } AInputEvent;
enum { AINPUT_EVENT_TYPE_KEY = 1, AINPUT_EVENT_TYPE_MOTION = 2 };
static int paused, pad, synthetic, clears, pad_clears, quiets;
static int64_t game_input_after_ns, now = 100;
static uint64_t mono_ns(void) { return (uint64_t)now; }
static int runtime_android_game_paused(void) { return paused; }
static void runtime_gamepad_clear(void) { pad = 0; pad_clears++; }
static void runtime_input_clear(void) { synthetic = 0; clears++; runtime_gamepad_clear(); }
static void runtime_feedback_quiet(void) { quiets++; }
static void focus_trace_reset(const char *event, int value) { (void)event; (void)value; }
static int AInputEvent_getType(AInputEvent *e) { return e->type; }
static int AInputEvent_getSource(AInputEvent *e) { (void)e; return 0; }
static int64_t AKeyEvent_getEventTime(AInputEvent *e) { return e->time; }
static int64_t AKeyEvent_getDownTime(AInputEvent *e) { return e->down; }
static int64_t AMotionEvent_getEventTime(AInputEvent *e) { return e->time; }
'''
        assertions = r'''
int main(void) {
    paused = 1; pad = 1024; synthetic = 1;
    runtime_android_game_input_focus(0, 0, 0);   /* routing lost: everything held is released */
    assert(paused == 1 && pad == 0 && synthetic == 0 && clears == 1 && quiets == 1 && game_input_after_ns == 100);
    now = 200; pad = 1024; synthetic = 1;         /* a companion shortcut issued before the reclaim lands */
    runtime_android_game_input_focus(0, 0, 1);   /* routing back: the controller resets, the shortcut survives */
    assert(paused == 1 && pad == 0 && synthetic == 1 && clears == 1 && pad_clears == 2 && quiets == 1
           && game_input_after_ns == 200);
    AInputEvent fresh = {AINPUT_EVENT_TYPE_KEY, 201, 201};
    assert(handle_input(&fresh) == 1); /* top-resumed cannot undo Home/recents pause */
    paused = 0;
    assert(handle_input(&fresh) == 0);
    AInputEvent held = {AINPUT_EVENT_TYPE_KEY, 202, 199};
    assert(handle_input(&held) == 1); /* held key/release from the old display is not replayed */
    AInputEvent queued = {AINPUT_EVENT_TYPE_MOTION, 199, 0};
    assert(handle_input(&queued) == 1);
    queued.time = 201;
    assert(handle_input(&queued) == 0);
    return 0;
}
'''
        with tempfile.TemporaryDirectory(prefix='companion-input-focus-') as directory:
            work = Path(directory)
            probe = work / 'probe.c'
            probe.write_text(prelude + reset + gate + '    (void)src; return 0;\n}\n' + assertions)
            CompanionFocusTests.command([cc, '-std=c11', '-Wall', '-Wextra', '-Werror', probe, '-o', work / 'probe'])
            CompanionFocusTests.command([work / 'probe'])


class NativeFocusDiagnosticTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cc = shutil.which('cc')
        if not cc:
            raise unittest.SkipTest('host C compiler required')
        cls.temp = tempfile.TemporaryDirectory(prefix='focus-log-')
        cls.addClassCleanup(cls.temp.cleanup)
        cls.work = Path(cls.temp.name)
        source = (ROOT / 'games/totk/runtime/frontend_android.c').read_text()
        diagnostics = section(source, 'static int focus_log_enabled =', 'static void pad_key_locked(')
        queue = section(source, 'static int queue_cb(', '/* ---------- the activity')
        prelude = r'''
#define _GNU_SOURCE
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
typedef struct { int type, code, action; int64_t time, down; } AInputEvent;
typedef struct { AInputEvent *event; int done, pre, finished, handled; } AInputQueue;
enum { AINPUT_EVENT_TYPE_KEY = 1, AINPUT_EVENT_TYPE_MOTION = 2 };
static int paused, inspected;
static int64_t game_input_after_ns = 100;
static uint64_t mono_ns(void) { return 123000000; }
static int runtime_android_game_paused(void) { return paused; }
static int AInputEvent_getType(AInputEvent *e) { inspected++; assert(e->type > 0); return e->type; }
static int AInputEvent_getSource(AInputEvent *e) { (void)e; return 0x401; }
static int AInputEvent_getDeviceId(AInputEvent *e) { (void)e; return 9; }
static int AKeyEvent_getKeyCode(AInputEvent *e) { return e->code; }
static int AKeyEvent_getAction(AInputEvent *e) { return e->action; }
static int AMotionEvent_getAction(AInputEvent *e) { return e->action; }
static int64_t AKeyEvent_getEventTime(AInputEvent *e) { return e->time; }
static int64_t AKeyEvent_getDownTime(AInputEvent *e) { return e->down; }
static int64_t AMotionEvent_getEventTime(AInputEvent *e) { return e->time; }
static int AInputQueue_getEvent(AInputQueue *q, AInputEvent **event) {
    if (q->done++) return -1;
    *event = q->event; return 0;
}
static int AInputQueue_preDispatchEvent(AInputQueue *q, AInputEvent *event) {
    if (q->pre) event->type = -1; /* transferred ownership: diagnostic must not inspect it now */
    return q->pre;
}
static void AInputQueue_finishEvent(AInputQueue *q, AInputEvent *event, int handled) {
    assert(event == q->event && handled == 7); q->finished++;
}
static int handle_input(AInputEvent *event) { (void)event; return 7; }
'''
        assertions = r'''
int main(int argc, char **argv) {
    assert(argc == 2);
    int enabled = !strcmp(argv[1], "on");
    setenv("TOTK_FOCUS_LOG", enabled ? "1" : "0", 1);
    AInputEvent key = {AINPUT_EVENT_TYPE_KEY, 108, 0, 101, 99};
    AInputEvent motion = {AINPUT_EVENT_TYPE_MOTION, -1, 2, 101, 0};
    focus_trace_reset("resume", 0);
    paused = 1;
    for (int i = 0; i < 20; i++) { focus_trace_input(&key); focus_trace_input(&motion); }
    assert(game_input_after_ns == 100 && paused == 1);
    focus_trace_reset("top_resumed", 1);
    paused = 0; key.down = 101;
    focus_trace_input(&key);
    AInputQueue q = {.event=&motion};
    assert(queue_cb(0, 0, &q) == 1 && q.finished == 1);
    q = (AInputQueue){.event=&motion, .pre=1};
    assert(queue_cb(0, 0, &q) == 1 && q.finished == 0);
    focus_trace_reset("stop", 1);
    if (!enabled) assert(inspected == 0 && focus_log_epoch == 0);
    return 0;
}
'''
        probe = cls.work / 'probe.c'
        probe.write_text(prelude + diagnostics + queue + assertions)
        cls.command = staticmethod(CompanionFocusTests.command)
        cls.command([cc, '-std=c11', '-Wall', '-Wextra', '-Werror', probe, '-o', cls.work / 'probe'])

    def test_delivery_is_bounded_and_separate_from_stale_pause_and_predispatch(self):
        result = self.command([self.work / 'probe', 'on'])
        lines = result.stderr.splitlines()
        keys = [line for line in lines if 'kind=key' in line]
        motions = [line for line in lines if 'kind=motion' in line]
        self.assertEqual(len(keys), 9)
        self.assertEqual(len(motions), 9)
        self.assertIn('paused=1 stale=1', keys[0])
        self.assertIn('paused=1 stale=0', motions[0])
        self.assertIn('paused=0 stale=0', keys[-1])
        self.assertIn('uptime_ms=123 elapsed_ms=', keys[0])
        self.assertIn('device=9 source=0x401 action=0 code=108', keys[0])
        self.assertTrue(any('event=top_resumed value=1 epoch=1 keys=20 motions=20 predispatched=0' in line for line in lines))
        self.assertTrue(any('event=stop value=1 epoch=2 keys=1 motions=1 predispatched=1' in line for line in lines))

    def test_default_off_does_not_inspect_events_or_emit_diagnostics(self):
        result = self.command([self.work / 'probe', 'off'])
        self.assertEqual(result.stderr, '')
