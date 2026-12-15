package com.aure.totk;

import android.app.Activity;
import android.hardware.display.DisplayManager;
import android.hardware.display.DeviceProductInfo;
import android.os.Handler;
import android.os.Looper;
import android.view.Display;
import android.view.View;
import android.view.ViewTreeObserver;
import com.aure.totk.companion.DisplayClass;
import java.util.function.Consumer;

/** UI-thread, owner-display-only sleep signal; independent of focus and multi-resume. */
final class GameDisplaySleep implements DisplayManager.DisplayListener, View.OnAttachStateChangeListener, AutoCloseable {
    private static final long SETTLE_MS = 250;
    private final Activity owner;
    private final DisplayManager displays;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final Consumer<Boolean> changed;
    private boolean closed, asleep, pending, queued;
    private int displayId = -1;
    private int sampledExternal = -1, pendingExternal = -1, effectiveExternal = -1;
    private int reportedOwner = -2, reportedExternal = -2, reportedDecision = -1;
    private final View decor;
    private ViewTreeObserver windowTree;
    private final ViewTreeObserver.OnGlobalLayoutListener windowChanged = this::refresh;
    private final Runnable settle = this::settle;

    private void settle() {
        queued = false;
        if (closed) return;
        Display display = owner.getDisplay();
        if (identity(display) != displayId) { refresh(); return; }
        Boolean current = sample(display);
        if (current == null || current != pending || sampledExternal != pendingExternal) { refresh(); return; }
        publish(current, sampledExternal, true);
    }
    private void publish(boolean paused, int external, boolean known) {
        if (asleep != paused) { asleep = paused; changed.accept(paused); }
        effectiveExternal = external;
        int decision = external >= 0 ? 2 : paused ? 1 : known ? 0 : 4;
        if (reportedOwner == displayId && reportedExternal == external && reportedDecision == decision) return;
        reportedOwner = displayId; reportedExternal = external; reportedDecision = decision;
        TotkActivity.nativeGameDisplayDecision(displayId, external, decision);
    }

    GameDisplaySleep(Activity owner, Consumer<Boolean> changed) {
        this.owner = owner;
        this.changed = changed;
        displays = owner.getSystemService(DisplayManager.class);
        decor = owner.getWindow().getDecorView();
        decor.addOnAttachStateChangeListener(this);
        observeWindow();
        if (displays != null) displays.registerDisplayListener(this, main);
        refresh();
    }
    private void forgetWindow() {
        if (windowTree != null) {
            // A dead observer may have transferred its listeners to the current live tree.
            ViewTreeObserver holding = windowTree.isAlive() ? windowTree : decor.getViewTreeObserver();
            if (holding.isAlive()) holding.removeOnGlobalLayoutListener(windowChanged);
        }
        windowTree = null;
    }
    private void observeWindow() {
        // Never register on the floating tree: Android merges it before the initial attach callback.
        if (!decor.isAttachedToWindow()) { forgetWindow(); return; }
        ViewTreeObserver live = decor.getViewTreeObserver();
        if (live == windowTree && live.isAlive()) return;
        forgetWindow();
        if (live.isAlive()) {
            windowTree = live;
            live.addOnGlobalLayoutListener(windowChanged);
        }
    }
    @Override public void onViewAttachedToWindow(View view) {
        if (closed) return;
        observeWindow();
        refresh();
    }
    @Override public void onViewDetachedFromWindow(View view) { forgetWindow(); }

    private static int identity(Display display) {
        return display == null || !display.isValid() ? -1 : display.getDisplayId();
    }
    private static boolean builtIn(Display display, String mainPnp) {
        DeviceProductInfo info = display.getDeviceProductInfo();
        return DisplayClass.builtIn(info == null ? DisplayClass.NO_INFO : info.getConnectionToSinkType(),
                info == null ? null : info.getManufacturerPnpId(), mainPnp);
    }
    /** Android exposes awake presentation candidates, not whether they mirror our actual pixels.
     * Conservatively spare a built-in owner if an awake public external output might be showing it. */
    private int externalOutput(Display own) {
        if (displays == null) return -1;
        Display primary = displays.getDisplay(Display.DEFAULT_DISPLAY);
        DeviceProductInfo info = primary == null ? null : primary.getDeviceProductInfo();
        String mainPnp = info == null ? null : info.getManufacturerPnpId();
        // Metadata-less default displays are presumed internal; explicit external product info wins.
        if ((own.getDisplayId() != Display.DEFAULT_DISPLAY || own.getDeviceProductInfo() != null)
                && !builtIn(own, mainPnp)) return -1;
        int selected = -1;
        for (Display output : displays.getDisplays(DisplayManager.DISPLAY_CATEGORY_PRESENTATION)) {
            if (identity(output) < 0 || output.getDisplayId() == own.getDisplayId()
                    || (output.getDisplayId() == Display.DEFAULT_DISPLAY && output.getDeviceProductInfo() == null)
                    || (output.getFlags() & Display.FLAG_PRIVATE) != 0 || builtIn(output, mainPnp)) continue;
            // ON is required now, not merely connection or VR capability.
            if (output.getState() == Display.STATE_ON && (selected < 0 || output.getDisplayId() < selected))
                selected = output.getDisplayId();
        }
        return selected;
    }
    private Boolean sample(Display display) {
        sampledExternal = -1;
        if (identity(display) < 0) return null;
        switch (display.getState()) {
            case Display.STATE_OFF:
            case Display.STATE_DOZE:
            case Display.STATE_DOZE_SUSPEND:
            case Display.STATE_ON_SUSPEND:
                sampledExternal = externalOutput(display); // Query only for sleeping owners.
                return sampledExternal < 0;
            case Display.STATE_ON:
            case Display.STATE_VR:
                return false;
            default:
                if (asleep || effectiveExternal >= 0) sampledExternal = externalOutput(display);
                return sampledExternal >= 0 ? false : null;
        }
    }

    void refresh() {
        if (closed) return;
        Display display = owner.getDisplay();
        int nextId = identity(display);
        if (nextId != displayId) {
            main.removeCallbacks(settle);
            queued = false;
            displayId = nextId;
            // An absent/unknown new owner has no authority to retain the previous panel's pause.
            if (asleep && (nextId < 0 || display.getState() == Display.STATE_UNKNOWN)) {
                publish(false, -1, false);
            }
        }
        Boolean current = sample(display);
        if (current == null || current == asleep && sampledExternal == effectiveExternal) {
            main.removeCallbacks(settle);
            queued = false;
            publish(current == null ? asleep : current, current == null ? -1 : sampledExternal, current != null);
        } else if (!queued || pending != current || pendingExternal != sampledExternal) {
            main.removeCallbacks(settle);
            pending = current;
            pendingExternal = sampledExternal;
            queued = true;
            main.postDelayed(settle, SETTLE_MS);
        }
    }

    @Override public void onDisplayAdded(int id) { refresh(); }
    @Override public void onDisplayRemoved(int id) { refresh(); }
    @Override public void onDisplayChanged(int id) { refresh(); }
    @Override public void close() {
        if (closed) return;
        closed = true;
        main.removeCallbacks(settle);
        decor.removeOnAttachStateChangeListener(this);
        forgetWindow();
        if (displays != null) displays.unregisterDisplayListener(this);
    }
}
