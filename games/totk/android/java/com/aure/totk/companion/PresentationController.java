package com.aure.totk.companion;

import android.app.Activity;
import android.app.ActivityManager;
import android.app.ActivityOptions;
import android.app.Application;
import android.app.Presentation;
import android.content.Context;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.PixelFormat;
import android.graphics.drawable.ColorDrawable;
import android.hardware.display.DisplayManager;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.util.Log;
import android.hardware.display.DeviceProductInfo;
import android.view.Display;
import android.view.MotionEvent;
import android.view.View;
import android.view.Window;
import android.view.WindowManager;
import android.view.ViewTreeObserver;

/** Shared by the NativeActivity and the native-library-free preview, including hot-plug behavior. The companion is shown
 * only while the owner is started (a backgrounded game leaves the secondary display to the system), and only on a
 * built-in second panel (DisplayClass): an external monitor, a cast session or a developer overlay never gets it. */
public final class PresentationController implements DisplayManager.DisplayListener {
    private final Activity owner;
    private final DataSource source;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final DisplayManager displays;
    private Presentation shown;
    private int displayId = -1;
    private final int initialPage;
    private final Runnable changed;
    private final boolean coverRequested;
    private final String coverSetting;
    private final boolean focusLogging;
    private final boolean preserveCoverRequested;
    private final CoverSession cover;
    private boolean coverReported;
    private long coverFocusToken, coverFocusDeadline;
    private boolean coverFocusTopSeen;
    private final Runnable coverRefresh = this::refresh;
    private final Runnable coverReturnInput = () -> reclaimAfterCover(coverFocusToken);
    private final ViewTreeObserver.OnWindowFocusChangeListener coverWindowFocus = this::ownerWindowFocus;
    private boolean closed, stopped, resumed, topResumed, returnQueued, returnRequested, reported, reportQueued;
    private ActivityManager.AppTask inputTask;
    private long returnRequestedAt;
    private int rapidAutoReturns;
    private long autoReturnedAt = -1000;
    private boolean autoReturnBlocked, touchInProgress;
    private boolean autoReturnPending, droppedReturn;
    private int droppedReturnDisplayId = -1;
    private final Runnable autoReturnInput = () -> {
        autoReturnPending = false; droppedReturn = false;
        droppedReturnDisplayId = -1;
        traceFocus("automatic_return", 0);
        if (!autoReturnBlocked && !touchInProgress && shown != null && shown.isShowing() && returnInputToOwner())
            autoReturnedAt = SystemClock.uptimeMillis();
    };
    private final Runnable returnInput = () -> { returnQueued = false; returnInputToOwner(); };
    private final Application.ActivityLifecycleCallbacks lifecycle = new Application.ActivityLifecycleCallbacks() {
        @Override public void onActivityStarted(Activity activity) {
            if (activity != owner) return;
            traceFocus("owner_started", 0);
            if (stopped) { stopped = false; refresh(); }
        }
        @Override public void onActivityStopped(Activity activity) {
            if (activity == owner) { stopped = true; cancelAutoReturn(); traceFocus("owner_stopped", 0); dismiss(); }
        }
        @Override public void onActivityCreated(Activity activity, Bundle state) {}
        @Override public void onActivityResumed(Activity activity) {
            if (activity == owner) { resumed = true; resetAutoReturn(); traceFocus("owner_resumed", 0); }
        }
        @Override public void onActivityPaused(Activity activity) {
            if (activity == owner) {
                resumed = false; returnRequested = false;
                cancelAutoReturn();
                traceFocus("owner_paused", 0);
            }
        }
        @Override public void onActivitySaveInstanceState(Activity activity, Bundle state) {}
        @Override public void onActivityDestroyed(Activity activity) {}
    };

    public PresentationController(Activity owner, DataSource source) { this(owner, source, 0, null); }
    /** changed runs on the main thread whenever showing() flips, so a preview owner can keep its own display free of
     * the companion while a secondary display shows it. */
    public PresentationController(Activity owner, DataSource source, int initialPage, Runnable changed) {
        this.owner = owner; this.source = source; this.initialPage = initialPage; this.changed = changed;
        displays = (DisplayManager) owner.getSystemService(Context.DISPLAY_SERVICE);
        coverRequested = source instanceof CompanionNative && CompanionNative.isCoverEnabled();
        coverSetting = source instanceof CompanionNative ? CompanionNative.coverSetting() : "preview";
        focusLogging = source instanceof CompanionNative && CompanionNative.isFocusLogEnabled();
        preserveCoverRequested = coverRequested && CompanionNative.isWakeFocusEnabled();
        if (coverRequested) logCover("cover wake_focus_preserve=" + preserveCoverRequested);
        cover = new CoverSession(coverRequested, new CoverSession.Host() {
            @Override public boolean start(int id, long token) { return startCover(id, token); }
            @Override public void finish(long token) {
                try { CoverActivity.cancel(token); }
                catch (RuntimeException unavailable) {
                    logCover("cover finish refused token=" + token + " error=" + unavailable);
                    Log.w("TotkCompanion", "cover finish refused token=" + token, unavailable);
                }
            }
        });
        if (!coverRequested) reportCover(false, "switch_off_or_preview");
        owner.registerActivityLifecycleCallbacks(lifecycle);
        if (coverRequested) owner.registerActivityLifecycleCallbacks(coverLifecycle);
        if (coverRequested || focusLogging) owner.getWindow().getDecorView().getViewTreeObserver().addOnWindowFocusChangeListener(coverWindowFocus);
        if (displays != null) { displays.registerDisplayListener(this, main); refresh(); }
        traceFocus("controller_created", 0);
    }
    // Kept separate from the existing focus lifecycle: only enabled covers register these callbacks.
    private final Application.ActivityLifecycleCallbacks coverLifecycle = new Application.ActivityLifecycleCallbacks() {
        @Override public void onActivityResumed(Activity activity) { if (activity == owner) main.post(coverRefresh); }
        @Override public void onActivityPaused(Activity activity) {
            if (activity == owner) { cancelCoverFocus("owner_paused"); cover.ownerResumed(false); }
        }
        @Override public void onActivityStarted(Activity activity) {}
        @Override public void onActivityStopped(Activity activity) {}
        @Override public void onActivityCreated(Activity activity, Bundle state) {}
        @Override public void onActivitySaveInstanceState(Activity activity, Bundle state) {}
        @Override public void onActivityDestroyed(Activity activity) {}
    };
    /** Main-thread observations only: never infer another app's focus authority or change routing here. */
    private void ownerWindowFocus(boolean focused) {
        traceFocus("owner_window_focus", focused ? 1 : 0);
        if (focused && coverRequested) main.post(coverRefresh);
    }
    private void traceFocus(String event, long detail) {
        if (!focusLogging) return;
        Display own = owner.getDisplay();
        Display second = displays == null ? null : displays.getDisplay(displayId);
        Window window = shown == null ? null : shown.getWindow();
        WindowManager.LayoutParams attributes = window == null ? null : window.getAttributes();
        logCover("focus v=1 uptime_ms=" + SystemClock.uptimeMillis() + " elapsed_ms=" + SystemClock.elapsedRealtime()
                + " event=" + event + " detail=" + detail + " task=" + owner.getTaskId()
                + " owner_display=" + (own == null ? -1 : own.getDisplayId())
                + " owner_state=" + (own == null ? -1 : own.getState())
                + " window_focus=" + owner.hasWindowFocus() + " top=" + topResumed + " resumed=" + resumed
                + " stopped=" + stopped + " closed=" + closed + " finishing=" + owner.isFinishing()
                + " destroyed=" + owner.isDestroyed() + " presentation=" + System.identityHashCode(shown)
                + " showing=" + (shown != null && shown.isShowing()) + " second_display=" + displayId
                + " second_state=" + (second == null ? -1 : second.getState())
                + " type=" + (attributes == null ? -1 : attributes.type)
                + " flags=" + (attributes == null ? 0 : attributes.flags)
                + " cover_token=" + coverFocusToken + " cover_top=" + CoverActivity.isTopResumed(coverFocusToken)
                + " deadline_ms=" + coverFocusDeadline + " touch=" + touchInProgress
                + " return_requested=" + returnRequested + " return_at_ms=" + returnRequestedAt
                + " auto_pending=" + autoReturnPending + " dropped_return=" + droppedReturn
                + " auto_blocked=" + autoReturnBlocked + " rapid_returns=" + rapidAutoReturns);
    }
    private void cancelAutoReturn() {
        main.removeCallbacks(autoReturnInput);
        autoReturnPending = false; droppedReturn = false;
        droppedReturnDisplayId = -1;
    }
    private void logCover(String message) {
        // A preview must not initialize/load the native library merely to emit a diagnostic.
        if (!(source instanceof CompanionNative) || !CompanionNative.logCover(message)) Log.i("TotkCompanion", message);
    }
    private void reportCover(boolean effective, String reason) {
        if (coverReported) return;
        coverReported = true;
        logCover("cover requested=" + coverSetting + " effective=" + effective + " reason=" + reason);
    }
    /** One launch-scoped recovery may repair the expected loss of window focus, but only while our cover still owns
     * top-resumed activity authority. A gesture defers it; competing activity, pause or stale/expired launch cancels it. */
    private void reclaimAfterCover(long token) {
        traceFocus("cover_return_check", token);
        if (token == 0 || token != coverFocusToken) return;
        if (closed || stopped || !resumed || autoReturnBlocked
                || SystemClock.uptimeMillis() > coverFocusDeadline || owner.isFinishing() || owner.isDestroyed()
                || shown == null || !shown.isShowing()) { cancelCoverFocus("inactive_or_expired"); return; }
        if (touchInProgress || !CoverActivity.isTopResumed(token)) return;
        coverFocusToken = 0; // One use even if the verified task cannot be fronted; never fight competing UI.
        cancelAutoReturn(); // A consumed cover attempt replaces the pending ordinary attempt, even before top-gain ack.
        if (returnRequested && SystemClock.uptimeMillis() - returnRequestedAt < 250) {
            logCover("cover recovery token=" + token + " result=coalesced");
            return;
        }
        boolean moved = moveInputTaskToFront();
        if (moved) traceFocus("cover_token_return_moved", token);
        logCover("cover recovery token=" + token + " result=" + (moved ? "moved" : "refused"));
    }
    private boolean coverStartReady() {
        return resumed && topResumed && owner.hasWindowFocus() && !touchInProgress
                && !closed && !stopped && !owner.isFinishing() && !owner.isDestroyed();
    }
    private void armCoverFocus(long token) {
        coverFocusToken = token;
        coverFocusDeadline = SystemClock.uptimeMillis() + 1000;
        coverFocusTopSeen = false;
        traceFocus("cover_armed", token);
        logCover("cover recovery armed token=" + token + " deadline_ms=" + coverFocusDeadline);
    }
    private void coverTopResumedChanged(long token, boolean top) {
        traceFocus(top ? "cover_top_true" : "cover_top_false", token);
        if (coverFocusToken != token) return;
        if (top) { coverFocusTopSeen = true; main.post(() -> reclaimAfterCover(token)); }
        else if (coverFocusTopSeen) cancelCoverFocus("competing_top_resumed");
    }
    private void cancelCoverFocus(String reason) {
        traceFocus(reason, coverFocusToken);
        long token = coverFocusToken;
        coverFocusToken = 0;
        if (token != 0) logCover("cover recovery canceled token=" + token + " reason=" + reason);
    }
    private boolean startCover(int id, long token) {
        Intent intent = new Intent(owner, CoverActivity.class)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_NO_ANIMATION)
                .putExtra(CoverActivity.TOKEN, token);
        try {
            ActivityManager manager = owner.getSystemService(ActivityManager.class);
            if (manager == null || !manager.isActivityStartAllowedOnDisplay(owner, id, intent)) {
                Log.w("TotkCompanion", "cover refusal display=" + id + " reason=start_not_allowed");
                logCover("cover refusal display=" + id + " reason=start_not_allowed");
                reportCover(false, "start_not_allowed");
                return false;
            }
            armCoverFocus(token);
            CoverActivity.prepare(id, token, new CoverActivity.Listener() {
                @Override public void attached() { main.post(() -> reclaimAfterCover(token)); }
                @Override public void finished(long finished) {
                    if (coverFocusToken == finished) cancelCoverFocus("cover_finished");
                    cover.ownerResumed(coverStartReady());
                    cover.hostFinished(finished);
                }
                @Override public void refused(long refused) {
                    if (coverFocusToken == refused) cancelCoverFocus("start_refused");
                    cover.startRefused(refused);
                }
                @Override public void topResumedChanged(long focusedToken, boolean top) { coverTopResumedChanged(focusedToken, top); }
            });
            owner.startActivity(intent, ActivityOptions.makeBasic().setLaunchDisplayId(id).toBundle());
            logCover("cover " + (cover.isRestart() ? "restart" : "start") + " display=" + id + " token=" + token);
            reportCover(true, "start_accepted");
            main.post(() -> reclaimAfterCover(token));
            return true;
        } catch (RuntimeException unavailable) {
            if (coverFocusToken == token) cancelCoverFocus("start_exception");
            CoverActivity.cancel(token);
            Log.w("TotkCompanion", "cover refusal display=" + id + " reason=start_exception", unavailable);
            logCover("cover refusal display=" + id + " reason=start_exception error=" + unavailable);
            reportCover(false, "start_exception");
            return false;
        }
    }
    private void refreshCover(Display selected) {
        traceFocus("cover_refresh", selected == null ? -1 : selected.getDisplayId());
        cover.refresh(selected == null ? DisplayClass.NONE : DisplayClass.BUILT_IN,
                selected == null ? -1 : selected.getDisplayId(),
                coverStartReady());
        if (coverRequested && resumed && selected == null) reportCover(false, "no_builtin_second_panel");
    }
    /** Whether the companion is currently presented on a secondary display. */
    public boolean showing() { return shown != null; }
    /** Owners forward Activity.onTopResumedActivityChanged: window focus alone is per-display on multi-resume devices. */
    public void ownerTopResumed(boolean top) {
        topResumed = top;
        cancelAutoReturn();
        if (top) returnRequested = false;
        else {
            if (SystemClock.uptimeMillis() - autoReturnedAt < 1000) rapidAutoReturns++;
            else rapidAutoReturns = 0;
            if (rapidAutoReturns >= 3) autoReturnBlocked = true;
            if (!autoReturnBlocked && !touchInProgress) {
                autoReturnPending = true;
                main.postDelayed(autoReturnInput, 300);
            }
        }
        if (coverRequested && top) main.post(coverRefresh);
        traceFocus("owner_top_resumed", top ? 1 : 0);
    }
    private void resetAutoReturn() {
        cancelAutoReturn();
        rapidAutoReturns = 0; autoReturnedAt = -1000; autoReturnBlocked = false;
    }
    /** Window replacement can remove the existing ordinary return before its 300 ms callback runs. */
    private void requeueAutoReturn() {
        boolean dropped = droppedReturn;
        droppedReturn = false; // Consume once, even if the current guards refuse restoration.
        droppedReturnDisplayId = -1;
        if (!dropped) return;
        if (closed || stopped || shown == null || !shown.isShowing()) return;
        if (resumed && !topResumed && !autoReturnBlocked && !touchInProgress) {
            main.removeCallbacks(autoReturnInput);
            autoReturnPending = true;
            main.postDelayed(autoReturnInput, 300);
            traceFocus("ordinary_return_requeued", 300);
        }
    }
    /** Coalesced on the main thread: a display change dismisses and recreates the Presentation in one pass, which must
     * not flash the companion onto the owner's display. Stop/start is not reported: the owner's own display is not
     * visible then, and swapping its content would flash on return. */
    private void report() {
        if (changed == null || reportQueued) return;
        reportQueued = true;
        main.post(() -> {
            reportQueued = false;
            boolean now = shown != null;
            if (closed || stopped || now == reported) return;
            reported = now;
            changed.run();
        });
    }
    public static void immersive(Window window, boolean secondary) {
        // Install the themed decor first: PhoneWindow otherwise restores theme animations over a zero value.
        View decor = window.getDecorView();
        window.setFormat(PixelFormat.OPAQUE);
        window.setBackgroundDrawable(new ColorDrawable(Color.BLACK));
        window.clearFlags(WindowManager.LayoutParams.FLAG_DIM_BEHIND);
        window.addFlags(WindowManager.LayoutParams.FLAG_FULLSCREEN | WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        if (secondary) window.addFlags(WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE | WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL);
        window.setWindowAnimations(0);
        decor.setSystemUiVisibility(View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_LAYOUT_STABLE);
    }
    /** A non-focusable window on the companion display can still make it top-focused. Return our own task only while
     * its activity remains resumed and window-focused. Repeated competing focus requests stop automatic recovery. */
    private boolean returnInputToOwner() {
        traceFocus("return_check", 0);
        if (closed || stopped || !resumed || topResumed
                || (returnRequested && SystemClock.uptimeMillis() - returnRequestedAt < 250)
                || !owner.hasWindowFocus() || owner.isFinishing() || owner.isDestroyed()) return false;
        boolean moved = moveInputTaskToFront();
        if (moved) {
            cancelAutoReturn();
            cancelCoverFocus("ordinary_return_moved");
            traceFocus("ordinary_return_moved", owner.getTaskId());
        }
        return moved;
    }
    private boolean moveInputTaskToFront() {
        try {
            if (inputTask == null) {
                ActivityManager manager = owner.getSystemService(ActivityManager.class);
                if (manager == null) return false;
                for (ActivityManager.AppTask task : manager.getAppTasks()) {
                    if (task.getTaskInfo().taskId == owner.getTaskId()) { inputTask = task; break; }
                }
            }
            if (inputTask == null) { traceFocus("return_no_task", 0); return false; }
            ActivityManager.RecentTaskInfo info = inputTask.getTaskInfo();
            if (info.taskId != owner.getTaskId() || !owner.getComponentName().equals(info.topActivity)) {
                traceFocus("return_task_mismatch", info.taskId);
                return false;
            }
            returnRequested = true;
            returnRequestedAt = SystemClock.uptimeMillis();
            inputTask.moveToFront();
            return true;
        } catch (IllegalArgumentException | SecurityException unavailable) {
            returnRequested = false;
            traceFocus("return_exception", 0);
            Log.w("TotkCompanion", "Could not return controller focus to the owner task", unavailable);
            return false;
        }
    }
    private void dismiss() {
        traceFocus("presentation_dismiss_request", 0);
        cancelCoverFocus("dismiss");
        cover.dismiss();
        dismissPresentation();
    }
    /** Replacing a window on the same built-in panel must not finish the activity/task beneath it. */
    private void dismissPresentation() {
        Presentation previous = shown;
        // A dropped callback belongs only to the window/display being replaced.
        if (previous != null && autoReturnPending) {
            droppedReturn = true;
            droppedReturnDisplayId = displayId;
        }
        shown = null; displayId = -1;
        touchInProgress = false;
        autoReturnPending = false;
        main.removeCallbacks(autoReturnInput);
        if (previous != null) { previous.setOnDismissListener(null); previous.dismiss(); }
        report();
    }
    /** These presentation displays as DisplayClass sees them (own = the caller's display, never a candidate). */
    private static DisplayClass.Screen[] screens(Display[] all, Display own) {
        DisplayClass.Screen[] screens = new DisplayClass.Screen[all.length];
        for (int i = 0; i < all.length; i++) {
            Display d = all[i];
            DeviceProductInfo info = d.getDeviceProductInfo();
            boolean usable = d.isValid() && (d.getFlags() & Display.FLAG_PRIVATE) == 0 && (own == null || d.getDisplayId() != own.getDisplayId());
            screens[i] = new DisplayClass.Screen(d.getDisplayId(), usable, info == null ? DisplayClass.NO_INFO : info.getConnectionToSinkType(),
                    info == null ? null : info.getManufacturerPnpId());
        }
        return screens;
    }
    private static String mainPnp(DisplayManager displays) {
        Display main = displays.getDisplay(Display.DEFAULT_DISPLAY);
        DeviceProductInfo info = main == null ? null : main.getDeviceProductInfo();
        return info == null ? null : info.getManufacturerPnpId();
    }
    /** DisplayClass.NONE, BUILT_IN or EXTERNAL for the displays present now (own = the caller's display). */
    public static int secondScreen(Context context, Display own) {
        DisplayManager displays = context.getSystemService(DisplayManager.class);
        if (displays == null) return DisplayClass.NONE;
        return DisplayClass.classify(screens(displays.getDisplays(DisplayManager.DISPLAY_CATEGORY_PRESENTATION), own), mainPnp(displays));
    }
    /** Device capability, independent of the menu/game's current display. A menu on the second panel must still
     * offer its art/settings and route play to the main panel. Presentation selection remains owner-relative. */
    public static int deviceSecondScreen(Context context) {
        DisplayManager displays = context.getSystemService(DisplayManager.class);
        return displays == null ? DisplayClass.NONE : secondScreen(context, displays.getDisplay(Display.DEFAULT_DISPLAY));
    }
    /** The built-in second panel the companion presents on, or null. */
    private static Display builtInDisplay(DisplayManager displays, Display own) {
        Display[] all = displays.getDisplays(DisplayManager.DISPLAY_CATEGORY_PRESENTATION);
        int id = DisplayClass.select(screens(all, own), mainPnp(displays));
        for (Display d : all) if (d.getDisplayId() == id) return d;
        return null;
    }
    private void refresh() { refresh(false); }
    private void refresh(boolean replace) {
        if (closed || stopped || displays == null || owner.isFinishing() || owner.isDestroyed()) return;
        Display selected = builtInDisplay(displays, owner.getDisplay());
        traceFocus("refresh_selected", selected == null ? -1 : selected.getDisplayId());
        if (!replace && selected != null && selected.getDisplayId() == displayId && shown != null && shown.isShowing()) {
            refreshCover(selected);
            return;
        }
        boolean keepCover = preserveCoverRequested && resumed && selected != null && selected.getDisplayId() == displayId;
        if (keepCover) {
            traceFocus("presentation_replace_keep_cover", coverFocusToken);
            dismissPresentation();
        } else dismiss();
        if (selected == null) { cancelAutoReturn(); refreshCover(null); return; }
        if (droppedReturn && selected.getDisplayId() != droppedReturnDisplayId) cancelAutoReturn();
        refreshCover(selected);
        Presentation next = new Presentation(owner, selected) {
            private boolean touching;
            @Override public boolean dispatchTouchEvent(MotionEvent event) {
                int action = event.getActionMasked();
                if (action == MotionEvent.ACTION_DOWN) { touching = true; touchInProgress = true; resetAutoReturn(); }
                boolean handled = super.dispatchTouchEvent(event);
                if (action == MotionEvent.ACTION_DOWN || action == MotionEvent.ACTION_UP || action == MotionEvent.ACTION_CANCEL)
                    traceFocus("companion_touch", action);
                if (action == MotionEvent.ACTION_CANCEL) {
                    touching = false; touchInProgress = false;
                    if (coverRequested) { main.post(coverRefresh); main.post(coverReturnInput); }
                }
                if (touching && action == MotionEvent.ACTION_UP) {
                    touching = false; touchInProgress = false;
                    if (coverRequested) { main.post(coverRefresh); main.post(coverReturnInput); }
                    // Let Android deliver the top-resumed change caused by DOWN before checking it.
                    if (shown == this && isShowing() && !returnQueued) {
                        returnQueued = true;
                        main.post(returnInput);
                    }
                }
                return handled;
            }
            @Override protected void onCreate(Bundle state) {
                super.onCreate(state);
                immersive(getWindow(), true);
                CompanionView view = new CompanionView(getContext(), source);
                view.setPage(initialPage);
                setContentView(view);
            }
        };
        next.setOnDismissListener(dialog -> {
            traceFocus("presentation_framework_dismiss", shown == next ? 1 : 0);
            if (shown == next) { shown = null; displayId = -1; cover.dismiss(); report(); if (!closed) main.post(this::refresh); }
        });
        shown = next; displayId = selected.getDisplayId();
        try {
            next.show(); traceFocus("presentation_shown", 0); report();
            // The same token keeps its original deadline and positive cover-top authority requirement.
            if (keepCover && coverFocusToken != 0) main.post(coverReturnInput);
            requeueAutoReturn();
        }
        catch (WindowManager.InvalidDisplayException unavailable) {
            Log.w("TotkCompanion", "Presentation display disappeared", unavailable);
            dismiss();
            cancelAutoReturn();
        }
    }
    @Override public void onDisplayAdded(int id) { traceFocus("display_added", id); refresh(); }
    @Override public void onDisplayRemoved(int id) {
        traceFocus("display_removed", id);
        if (id == displayId) { cancelAutoReturn(); dismiss(); }
        refresh();
    }
    @Override public void onDisplayChanged(int id) {
        traceFocus("display_changed", id);
        if (preserveCoverRequested) refresh(id == displayId);
        else { if (id == displayId) dismiss(); refresh(); }
    }
    public void close() {
        closed = true;
        cancelAutoReturn();
        traceFocus("controller_closed", 0);
        cover.close();
        main.removeCallbacksAndMessages(null);
        owner.unregisterActivityLifecycleCallbacks(lifecycle);
        if (coverRequested) owner.unregisterActivityLifecycleCallbacks(coverLifecycle);
        if (coverRequested || focusLogging) {
            ViewTreeObserver tree = owner.getWindow().getDecorView().getViewTreeObserver();
            if (tree.isAlive()) tree.removeOnWindowFocusChangeListener(coverWindowFocus);
        }
        if (displays != null) displays.unregisterDisplayListener(this);
        dismiss();
    }
}
