package com.aure.totk.setup;

import android.app.Activity;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.view.View;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.*;

/** Rendering/controller for the existing setup screen stack. All payload and catalog work belongs to ModManager. */
final class ModScreens {
    enum Page { LIST, DETAIL, OPTIONS, ORDER, PREVIEW, PROGRESS, FILES, PATCHES, CONFLICTS }
    interface Host {
        Activity activity(); void page(Page page); void refresh(); void message(String message);
        void choice(String title, String body, Object[]... actions);
        boolean mutate(Runnable retry); void gate(View view, Runnable retry);
        boolean editable();
        void pick(boolean tree); void play(boolean vanilla); void saves();
        void safetyInputs();
    }
    final Host host;
    private final Activity activity;
    private Page page = Page.LIST;
    private ScrollView lastScroll;
    private final Map<Page, Integer> scrollPositions = new EnumMap<>(Page.class);
    private long pendingGeneration = -1;
    private boolean pendingRevision = true;
    private String selected = "", filter = "";
    private int fileOffset;
    private List<String> fileRows = Collections.emptyList();
    private boolean fileLoading, moreFiles;
    private long fileVersion;
    private long observed = -1;
    private ModStore.Mod draft;
    private String originalDraft = "";
    private List<String> order, originalOrder;
    private final android.os.Handler draftHandler = new android.os.Handler(android.os.Looper.getMainLooper());
    private Runnable draftCheck;
    private volatile long draftVersion;
    private boolean draftChecking;
    private Map<String, Object> draftDiagnostics = Collections.emptyMap();
    private final Map<String, Integer> pageOffsets = new HashMap<>();
    private final Map<String, String> expandedGroups = new HashMap<>();
    private boolean reviewedWarnings, filesOnly, playAfterWork;
    private TextView progressText;
    ModScreens(Host host) { this.host = host; activity = host.activity(); }
    private ModStore.Mod selected() { for (ModStore.Mod mod : ModManager.catalog) if (mod.id.equals(selected)) return mod; return null; }
    void open() { ModManager.load(activity); host.page(Page.LIST); }
    void poll() {
        if (observed == ModManager.generation) return; observed = ModManager.generation;
        if (page == Page.PROGRESS && !ModManager.busy) {
            if (playAfterWork && ModManager.preview == null && ModManager.ok) { playAfterWork = false; host.play(false); }
            host.page(ModManager.preview == null ? Page.LIST : Page.PREVIEW); return;
        }
        if (page == Page.PROGRESS && progressText != null) progressText.setText(progress());
        else if (!ModManager.busy && (page == Page.LIST || page == Page.DETAIL || page == Page.CONFLICTS)) host.refresh();
    }
    String title(Page p) {
        if (p == Page.LIST) return Strings.MODS;
        if (p == Page.PREVIEW) return Strings.MODS_PREVIEW;
        if (p == Page.PROGRESS) return Strings.MODS_WORK;
        if (p == Page.ORDER) return Strings.MODS_ORDER;
        String section = p == Page.OPTIONS ? Strings.MODS_OPTIONS : p == Page.FILES ? Strings.MODS_FILES : p == Page.PATCHES ? Strings.MODS_PATCHES : Strings.MODS_CONFLICTS;
        ModStore.Mod mod = p == Page.OPTIONS && draft != null ? draft : selected(); return (p == Page.DETAIL ? "" : section + " — ") + (mod == null ? Strings.MODS : mod.name());
    }
    View draw(Widgets.Board board, Page page) {
        if (lastScroll != null) scrollPositions.put(this.page, lastScroll.getScrollY());
        this.page = page; progressText = null;
        Widgets.Panel panel = new Widgets.Panel(activity, false, 36, 28); board.put(panel, 80, 186, 1760, 720);
        panel.setClipChildren(true);   // Like Saves: scrolled rows and focus glow stay inside the panel.
        ScrollView scroll = new ScrollView(activity); scroll.setFillViewport(false); scroll.setVerticalScrollBarEnabled(true); scroll.setClipToPadding(false);
        LinearLayout body = Widgets.column(activity); body.setPadding(Theme.u(8), Theme.u(4), Theme.u(8), Theme.u(4));
        scroll.addView(body); panel.addView(scroll, new LinearLayout.LayoutParams(-1, 0, 1));
        lastScroll = scroll; int scrollY = scrollPositions.getOrDefault(page, 0); scroll.post(() -> scroll.scrollTo(0, scrollY));
        try {
            switch (page) {
                case LIST: list(body); break;
                case DETAIL: details(body); break;
                case PREVIEW: preview(body); break;
                case PROGRESS: progressText = text(body, progress(), Theme.TEXT2); row(body, "mods:cancel", Strings.CANCEL, Strings.MODS_CANCEL_HINT, () -> { ModManager.cancel(); if (!ModManager.busy) ModManager.discard(activity); }); break;
                case OPTIONS: options(body); break;
                case ORDER: order(body); break;
                case FILES: files(body); break;
                case PATCHES: patches(body); break;
                case CONFLICTS: conflicts(body); break;
            }
        } catch (IOException | RuntimeException malformed) { text(body, malformed.getMessage(), Theme.WARN); }
        for (int i = 0; i < body.getChildCount(); i++) if (body.getChildAt(i).isFocusable()) return body.getChildAt(i);
        return null;
    }
    private TextView text(LinearLayout body, String text, int color) { TextView view = Theme.paragraph(activity, text, 21, color); body.addView(view, Widgets.margins(Widgets.size(-1, -2), 0, 8, 0, 12)); return view; }
    private Widgets.Row row(LinearLayout body, String tag, String label, String hint, Runnable action) {
        Widgets.Row row = new Widgets.Row(activity, label, hint, 26, 18); row.setTag(tag); row.setOnClickListener(v -> action.run());
        row.label.setSingleLine(false); row.label.setEllipsize(null); row.hint.setSingleLine(false); row.hint.setEllipsize(null);
        row.setPadding(row.getPaddingLeft(), Theme.u(12), row.getPaddingRight(), Theme.u(12));
        row.setMinimumHeight(Math.max(Theme.u(104), (int) Math.ceil(48 * activity.getResources().getDisplayMetrics().density)));
        row.setContentDescription(label + ". " + hint);
        body.addView(row, Widgets.margins(Widgets.size(-1, -2), 0, 0, 0, 10)); return row;
    }
    private void guarded(Widgets.Row row, Runnable action) { host.gate(row, action); }
    private void checkable(View view, boolean checked, String role) {
        view.setAccessibilityDelegate(new View.AccessibilityDelegate() {
            @Override public void onInitializeAccessibilityNodeInfo(View hostView, android.view.accessibility.AccessibilityNodeInfo info) {
                super.onInitializeAccessibilityNodeInfo(hostView, info); info.setClassName(role); info.setCheckable(true); info.setChecked(checked);
            }
        });
        view.setStateDescription((checked ? Strings.MODS_SELECTED_STATE : Strings.MODS_NOT_SELECTED) + (host.editable() ? "" : " · " + Strings.MODS_CLOSE_FIRST));
    }
    private void work(Runnable action) { if (!host.mutate(action)) return; action.run(); host.page(Page.PROGRESS); }
    private void message() { if (!ModManager.message.isEmpty()) host.message(ModManager.message); }
    private void copyPath(LinearLayout body, String tag, String path) {
        row(body, tag, Strings.MODS_COPY_PATH, path, () -> {
            ClipboardManager clipboard = activity.getSystemService(ClipboardManager.class);
            if (clipboard != null) clipboard.setPrimaryClip(ClipData.newPlainText(Strings.MODS_COPY_PATH, path));
        });
    }
    private int page(LinearLayout body, String key, int count, int limit) {
        int start = Math.min(pageOffsets.getOrDefault(key, 0), Math.max(0, (count - 1) / limit * limit));
        if (count > limit) text(body, (start + 1) + "–" + Math.min(count, start + limit) + " / " + count, Theme.TEXT3);
        if (start > 0) row(body, "mods:page:" + key + ":previous", Strings.MODS_PREVIOUS, "", () -> { pageOffsets.put(key, start - limit); host.refresh(); });
        if (start + limit < count) row(body, "mods:page:" + key + ":next", Strings.MODS_NEXT_PAGE, "", () -> { pageOffsets.put(key, start + limit); host.refresh(); });
        return start;
    }
    private boolean editing() { return draft != null || order != null; }
    private void resumeDraft() { if (draft != null) selected = draft.id; host.page(draft != null ? Page.OPTIONS : Page.ORDER); }
    private void clearDraft() {
        draft = null; order = null; draftVersion++; draftDiagnostics = Collections.emptyMap(); draftChecking = false;
        if (draftCheck != null) draftHandler.removeCallbacks(draftCheck);
    }
    private void scheduleDraft() {
        long version = ++draftVersion;
        if (draftCheck != null) draftHandler.removeCallbacks(draftCheck);
        draftChecking = true; draftDiagnostics = Collections.emptyMap();
        draftCheck = () -> {
            if (version != draftVersion || !editing()) return;
            try {
                List<ModStore.Mod> snapshot = new ArrayList<>(); Map<String, ModStore.Mod> mods = new LinkedHashMap<>();
                for (ModStore.Mod mod : ModManager.catalog) mods.put(mod.id, draft != null && mod.id.equals(draft.id) ? draft.copy() : mod.copy());
                if (order == null) snapshot.addAll(mods.values());
                else for (int i = 0; i < order.size(); i++) { ModStore.Mod mod = mods.get(order.get(i)); if (mod == null) throw new IOException("The mod list changed"); mod.data.put("order", (long) i); snapshot.add(mod); }
                ModManager.checkDraft(activity, Collections.unmodifiableList(snapshot), () -> version == draftVersion, result -> activity.runOnUiThread(() -> {
                    if (version != draftVersion || !editing()) return;
                    draftChecking = false; draftDiagnostics = result; host.refresh();
                }));
            } catch (IOException invalid) { draftChecking = false; draftDiagnostics = ModFiles.map("ok", false, "errors", List.of(ModFiles.map("message", invalid.getMessage()))); host.refresh(); }
        };
        draftHandler.postDelayed(draftCheck, 250);
    }
    private void draftConflicts(LinearLayout body) throws IOException {
        Object errors = draftDiagnostics.get("errors"), warnings = draftDiagnostics.get("warnings");
        String hint = draftChecking ? Strings.CHECKING : (errors instanceof List ? ModFiles.list(errors).size() : 0) + " " + Strings.MODS_BLOCKING + " · " + (warnings instanceof List ? ModFiles.list(warnings).size() : 0) + " " + Strings.MODS_WARNING;
        row(body, "mods:draft:conflicts", Strings.MODS_DRAFT_CONFLICTS, hint, this::showConflicts);
    }
    private void list(LinearLayout body) throws IOException {
        text(body, Strings.MODS_INTRO, Theme.TEXT2);
        if (editing()) { row(body, "mods:draft:return", Strings.MODS_KEEP_EDITING, Strings.MODS_UNSAVED_HINT, this::resumeDraft); return; }
        if (ModLaunch.interrupted(activity.getFilesDir())) text(body, Strings.MODS_INTERRUPTED, Theme.AMBER);
        if (!ModManager.message.isEmpty()) text(body, ModManager.message, ModManager.ok ? Theme.ZONAI : Theme.WARN);
        if (ModManager.importedSource != null) copyPath(body, "mods:copy-original", ModManager.importedSource.getPath());
        if (!ModManager.recoveryError.isEmpty()) {
            Runnable recovery = () -> host.choice(Strings.MODS_RECOVERY, ModManager.recoveryError,
                    new Object[]{"mods:recovery:retry", "Retry", ModManager.recoveryError, false, (Runnable) () -> work(() -> ModManager.retryRecovery(activity))},
                    new Object[]{"mods:recovery:discard", Strings.MODS_RECOVERY_DISCARD, Strings.MODS_RECOVERY_DISCARD_HINT, true,
                            (Runnable) () -> host.choice(Strings.MODS_RECOVERY_DISCARD, Strings.MODS_RECOVERY_DISCARD_HINT,
                                    new Object[]{"mods:recovery:discard:confirm", Strings.MODS_RECOVERY_DISCARD, Strings.MODS_RECOVERY_DISCARD_HINT, true,
                                            (Runnable) () -> work(() -> ModManager.discardRecovery(activity))})});
            row(body, "mods:recovery", Strings.MODS_RECOVERY, ModManager.recoveryError + "\nRetry / " + Strings.MODS_RECOVERY_DISCARD, recovery);
            row(body, "mods:vanilla", Strings.MODS_VANILLA, Strings.MODS_VANILLA_HINT, () -> host.play(true));
            return;
        }
        row(body, "mods:add", Strings.MODS_ADD, Strings.MODS_ADD_HINT, this::add);
        row(body, "mods:scan", Strings.MODS_SCAN, Strings.MODS_SCAN_HINT, () -> { if (ModManager.pending()) host.page(ModManager.busy ? Page.PROGRESS : Page.PREVIEW); else work(() -> ModManager.scan(activity)); });
        File inbox = ModManager.inbox;
        if (inbox != null) {
            text(body, Strings.MODS_DROP + "\n" + inbox.getPath() + "\n" + Strings.MODS_DROP_HINT, Theme.TEXT2);
            copyPath(body, "mods:copy-path", inbox.getPath());
        }
        if (!ModManager.scanWarning.isEmpty()) text(body, ModManager.scanWarning, Theme.AMBER);
        int folderStart = page(body, "folders", ModManager.folders.size(), 16);
        for (int i = folderStart; i < Math.min(folderStart + 16, ModManager.folders.size()); i++) {
            ModScan.Folder folder = ModManager.folders.get(i);
            if (!folder.problem.isEmpty()) { text(body, folder.directory.getName() + "\n" + folder.problem + "\n" + folder.directory.getPath(), Theme.WARN); continue; }
            Runnable review = () -> {
                if (ModManager.pending()) { host.page(ModManager.busy ? Page.PROGRESS : Page.PREVIEW); return; }
                host.choice(Strings.MODS_SCAN, folder.directory.getPath() + "\n"
                                + (folder.changed ? Strings.MODS_SOURCE_CHANGED + "\n" : folder.importedBefore ? Strings.MODS_IMPORTED_BEFORE + "\n" : "") + Strings.MODS_ADOPT_HINT,
                        new Object[]{"mods:adopt:confirm", Strings.MODS_REVIEW, Strings.MODS_ADOPT_HINT, false, (Runnable) () -> {
                            reviewedWarnings = false; filesOnly = false; pageOffsets.clear(); expandedGroups.clear();
                            work(() -> ModManager.adopt(activity, folder, true));
                        }});
            };
            Widgets.Row found = row(body, "mods:found:" + i, folder.directory.getName(), folder.directory.getPath()
                    + "\n" + (folder.changed ? Strings.MODS_SOURCE_CHANGED + "\n" : folder.importedBefore ? Strings.MODS_IMPORTED_BEFORE + "\n" : "") + Strings.MODS_REVIEW, review);
            guarded(found, review);
        }
        row(body, "mods:order", Strings.MODS_ORDER, Strings.MODS_ORDER_HINT, this::editOrder);
        ModStore store = new ModStore(StorageLocation.gameDir(activity), activity.getFilesDir(), new ModNative(activity));
        if (store.legacy()) {
            Runnable confirm = () -> host.choice(Strings.MODS_LEGACY, Strings.MODS_LEGACY_BODY,
                    new Object[]{"mods:migrate", Strings.MODS_MIGRATE, Strings.MODS_NEXT, false, (Runnable) () -> work(() -> ModManager.migrate(activity))});
            Widgets.Row legacy = row(body, "mods:legacy", Strings.MODS_LEGACY, Strings.MODS_LEGACY_HINT, confirm);
            guarded(legacy, confirm);
        }
        if (pendingGeneration != ModManager.generation) {
            pendingGeneration = ModManager.generation; pendingRevision = true;
            try { pendingRevision = ModLaunch.pending(activity.getFilesDir(), store, ModManager.catalog); } catch (IOException unresolved) { /* Unresolved desired state is never described as already running. */ }
        }
        boolean pending = pendingRevision;
        if (ModManager.catalog.isEmpty()) text(body, ModManager.busy ? Strings.CHECKING : Strings.MODS_EMPTY, Theme.TEXT3);
        for (ModStore.Mod mod : ModManager.catalog) {
            row(body, "mod:" + mod.id, mod.name(), summary(mod) + (pending ? " · " + Strings.MODS_NEXT : "") + (mod.recoveryQuarantined ? "\n" + Strings.MODS_RECOVERY_DISCARDED : "") + (mod.error.isEmpty() ? "" : "\n" + mod.error), () -> { selected = mod.id; host.page(Page.DETAIL); });
            if (mod.error.isEmpty() && !mod.recoveryQuarantined) master(body, mod, () -> toggle(mod));
        }
        row(body, "mods:conflicts", Strings.MODS_CONFLICTS, Strings.MODS_CONFLICTS_HINT, this::showConflicts);
        row(body, "mods:vanilla", Strings.MODS_VANILLA, Strings.MODS_VANILLA_HINT, () -> host.play(true));
        row(body, "mods:saves", Strings.MODS_BACKUP, Strings.MODS_SAVE_RISK, host::saves);
        attachments(body, store);
        for (String marker : store.cleanupPending()) row(body, "mods:cleanup:" + marker, Strings.MODS_CLEANUP_PENDING, marker + "\n" + Strings.MODS_CLEANUP_HINT, () -> work(() -> ModManager.load(activity)));
    }
    private void attachments(LinearLayout body, ModStore store) throws IOException {
        File parent = store.root.getParentFile(); File[] files = parent.listFiles(); if (files == null) return;
        for (File file : files) if (file.getName().startsWith("legacy-attachments-")) {
            row(body, "mods:attachment:" + file.getName(), Strings.MODS_ATTACHMENTS, file.getPath() + "\n" + Strings.MODS_ATTACHMENT_HINT,
                    () -> host.choice(Strings.MODS_ATTACHMENTS, file.getPath() + "\n" + Strings.MODS_ATTACHMENT_HINT,
                            new Object[]{"mods:attachment:delete", Strings.DELETE_ROW, Strings.MODS_NO_SAVES, true, (Runnable) () -> work(() -> ModManager.run(activity, Strings.MODS_CLEANUP, true, null,
                                    (s, c, p) -> { c.check(); if (!file.getCanonicalFile().getParentFile().equals(s.root.getParentFile().getCanonicalFile())) throw new IOException("Storage changed"); ModFiles.delete(file); }))}));
        }
    }
    private static String summary(ModStore.Mod mod) {
        String kinds = String.valueOf(mod.data.getOrDefault("kind", ""));
        return (mod.enabled() ? Strings.MODS_ON : Strings.MODS_OFF) + " · " + (kinds.contains("romfs") ? Strings.MODS_FILES + " · " : "") + (kinds.contains("patches") ? Strings.MODS_PATCHES + " · " : "") + Strings.bytes(mod.bytes());
    }
    private void master(LinearLayout body, ModStore.Mod mod, Runnable action) {
        Widgets.Row toggleRow = row(body, "mod:enable:" + mod.id, Strings.MODS_ENABLE + mod.name(), mod.enabled() ? Strings.MODS_ON : Strings.MODS_OFF, action);
        Widgets.Toggle toggle = new Widgets.Toggle(activity); toggle.set(mod.enabled()); toggle.setFocusable(false); toggle.setClickable(false);
        toggle.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        LinearLayout value = Widgets.row(activity); value.addView(toggle, Widgets.size(58, 30)); toggleRow.value(value);
        toggleRow.setContentDescription(Strings.MODS_ENABLE + mod.name() + ", " + (mod.enabled() ? Strings.MODS_ON : Strings.MODS_OFF));
        checkable(toggleRow, mod.enabled(), "android.widget.Switch"); guarded(toggleRow, action);
    }
    private void toggle(ModStore.Mod mod) {
        if (!host.mutate(() -> toggle(mod))) return;
        Runnable change = () -> { try { ModStore.Mod changed = mod.copy(); changed.data.put("enabled", !mod.enabled()); if (changed.enabled()) ModStore.validate(changed, true); work(() -> ModManager.save(activity, changed)); } catch (IOException invalid) { host.message(invalid.getMessage()); } };
        if (mod.enabled()) change.run();
        else host.choice(Strings.MODS_ENABLE + mod.name(), Strings.MODS_SAVE_RISK,
                new Object[]{"mods:enable:confirm", Strings.MODS_ENABLE_ACTION, Strings.MODS_NEXT, false, change},
                new Object[]{"mods:enable:backup", Strings.MODS_BACKUP, Strings.MODS_SAVE_RISK, false, (Runnable) host::saves});
    }
    private void details(LinearLayout body) throws IOException {
        ModStore.Mod mod = selected(); if (mod == null) { text(body, Strings.MODS_REMOVED, Theme.TEXT3); return; }
        text(body, summary(mod), Theme.TEXT2);
        if (editing()) row(body, "mods:draft:return", Strings.MODS_KEEP_EDITING, Strings.MODS_UNSAVED_HINT, this::resumeDraft);
        if (!mod.error.isEmpty()) text(body, mod.error, Theme.WARN);
        if (mod.recoveryQuarantined) row(body, "mod:revalidate:" + mod.id, Strings.MODS_REVALIDATE, Strings.MODS_REVALIDATE_HINT, () -> work(() -> ModManager.revalidate(activity, mod.id)));
        if (mod.error.isEmpty()) {
            provenance(body, mod);
            long[] effective = effective(mod); text(body, Strings.MODS_INSTALLED + Strings.bytes(mod.bytes()) + " · " + mod.data.get("fileCount") + " files\n" + Strings.MODS_EFFECTIVE + Strings.bytes(effective[0]) + " · " + effective[1] + " files", Theme.TEXT2);
            if (!editing() && !mod.recoveryQuarantined) master(body, mod, () -> toggle(mod));
            row(body, "mod:options:" + mod.id, Strings.MODS_OPTIONS, optionSummary(mod), () -> { if (editing()) resumeDraft(); else editOptions(mod); });
            row(body, "mod:files:" + mod.id, Strings.MODS_FILES, Strings.MODS_FILES_HINT, () -> { fileOffset = 0; filter = ""; loadFiles(); host.page(Page.FILES); });
            row(body, "mod:patches:" + mod.id, Strings.MODS_PATCHES, Strings.MODS_PATCHES_HINT, () -> host.page(Page.PATCHES));
            row(body, "mod:conflicts:" + mod.id, Strings.MODS_CONFLICTS, Strings.MODS_CONFLICTS_HINT, this::showConflicts);
            for (Object warning : ModFiles.list(mod.data.get("warnings"))) text(body, warning.toString(), Theme.AMBER);
        }
        text(body, Strings.MODS_WHOLE_FILES, Theme.TEXT3);
        if (editing()) return;
        Runnable confirm = () -> host.choice(Strings.MODS_DELETE + mod.name(), Strings.bytes(mod.bytes()) + "\n" + Strings.MODS_NO_SAVES,
                new Object[]{"mods:delete:confirm", Strings.MODS_DELETE_ACTION, Strings.MODS_DELETE_HINT, true, (Runnable) () -> work(() -> ModManager.delete(activity, mod))});
        Widgets.Row delete = row(body, "mod:delete:" + mod.id, Strings.MODS_DELETE + mod.name(), Strings.bytes(mod.bytes()) + " · " + Strings.MODS_NO_SAVES, confirm);
        delete.labelColor(Theme.WARN); guarded(delete, confirm);
    }
    private void provenance(LinearLayout body, ModStore.Mod mod) throws IOException {
        StringBuilder value = new StringBuilder();
        field(value, Strings.MODS_SOURCE, ModFiles.object(mod.data.get("source")).get("name"));
        long imported = SaveManager.parseTime(ModFiles.string(mod.data, "importedAt"));
        if (imported > 0) field(value, Strings.MODS_IMPORTED, Strings.date(imported));
        field(value, Strings.MODS_VERSION, mod.data.get("version"));
        if (value.length() > 0) text(body, value.toString(), Theme.TEXT2);
    }
    private static void field(StringBuilder out, String label, Object value) {
        if (!(value instanceof String) || ((String) value).isBlank()) return;
        if (out.length() > 0) out.append('\n');
        out.append(label).append(value);
    }
    static long[] effective(ModStore.Mod mod) throws IOException {
        Set<String> chosen = new HashSet<>(mod.roots()); long bytes = 0, files = 0;
        for (Object r : ModFiles.list(mod.data.get("romfsRoots"))) { Map<String, Object> row = ModFiles.object(r); String root = (String) row.get("path"); if (chosen.contains(root.substring(0, root.length() - 6))) { bytes += ModFiles.number(row, "bytes"); files += ModFiles.number(row, "files"); } }
        Set<Object> patches = new HashSet<>(ModFiles.list(mod.data.get("chosenPatches")));
        for (Object p : mod.patches()) { Map<String, Object> row = ModFiles.object(p); String path = (String) row.get("path"); if (patches.contains(path) && chosen.contains(path.substring(0, path.indexOf("/exefs/")))) { bytes += ModFiles.number(row, "bytes"); files++; } }
        return new long[]{bytes, files};
    }
    private static String optionSummary(ModStore.Mod mod) throws IOException { int count = 0; for (Object ids : ModFiles.object(mod.data.get("chosenOptions")).values()) count += ModFiles.list(ids).size(); return count + Strings.MODS_SELECTED + ModFiles.list(mod.data.get("chosenPatches")).size() + Strings.MODS_PATCH_SELECTED; }
    void add() {
        if (editing()) { resumeDraft(); return; }
        if (ModManager.pending()) { host.page(ModManager.busy ? Page.PROGRESS : Page.PREVIEW); return; }
        host.choice(Strings.MODS_ADD, Strings.MODS_ADD_HINT,
                new Object[]{"mods:folder", Strings.MODS_FOLDER, Strings.MODS_FOLDER_HINT, false, (Runnable) () -> host.pick(true)},
                new Object[]{"mods:zip", Strings.MODS_ZIP, Strings.MODS_ZIP_HINT, false, (Runnable) () -> host.pick(false)});
    }
    void imported(android.net.Uri source, boolean tree) { reviewedWarnings = false; filesOnly = false; pageOffsets.clear(); expandedGroups.clear(); ModManager.importSource(activity, source, tree); host.page(Page.PROGRESS); }
    private void preview(LinearLayout body) throws IOException {
        ModPackage pack = ModManager.preview; if (pack == null) { message(); text(body, Strings.MODS_EMPTY, Theme.TEXT3); return; }
        text(body, pack.session.source + " · " + Strings.bytes(pack.session.bytes) + " · " + pack.session.files.size() + " files\n" + pack.session.ignored + Strings.MODS_IGNORED, Theme.TEXT2);
        if (!ModManager.ok && !ModManager.message.isEmpty()) text(body, ModManager.message, Theme.WARN);
        if (!ModManager.diagnostics.isEmpty()) diagnostics(body, ModManager.diagnostics);
        if (pack.ambiguous) {
            text(body, Strings.MODS_AMBIGUOUS, Theme.AMBER);
            row(body, "mods:collection", Strings.MODS_COLLECTION, Strings.MODS_COLLECTION_HINT, () -> { pack.ambiguous = false; host.refresh(); });
            row(body, "mods:variants", Strings.MODS_VARIANTS, Strings.MODS_VARIANTS_HINT, () -> { try { pack.asVariants(); host.refresh(); } catch (IOException invalid) { host.message(invalid.getMessage()); } });
            int start = page(body, "candidates", pack.candidates.size(), 16);
            for (int i = start; i < Math.min(start + 16, pack.candidates.size()); i++) text(body, pack.candidates.get(i).mod.name(), Theme.TEXT2);
            return;
        }
        if (!pack.prepared()) {
            text(body, Strings.MODS_LAYOUT + pack.candidates.size() + Strings.MODS_CANDIDATES, Theme.TEXT2);
            int start = page(body, "candidates", pack.candidates.size(), 1); name(body, pack.candidates.get(start).mod);
            if (pack.candidates.size() == 1) {
                int replace = page(body, "replacements", ModManager.catalog.size(), 32);
                for (int i = replace; i < Math.min(replace + 32, ModManager.catalog.size()); i++) { ModStore.Mod old = ModManager.catalog.get(i); if (old.error.isEmpty()) row(body, "mods:replace:" + old.id, Strings.MODS_REPLACE + old.name(), Strings.MODS_REPLACE_HINT, () -> { try { pack.replace(old); host.refresh(); } catch (IOException invalid) { host.message(invalid.getMessage()); } }); }
            }
            row(body, "mods:prepare", Strings.MODS_REVIEW, Strings.MODS_REVIEW_HINT, () -> work(() -> ModManager.prepare(activity)));
            row(body, "mods:discard", Strings.CANCEL, Strings.MODS_CANCEL_HINT, () -> work(() -> ModManager.discard(activity)));
            return;
        }
        int start = page(body, "candidates", pack.candidates.size(), 1);
        for (int i = start; i < Math.min(start + 1, pack.candidates.size()); i++) { ModPackage.Candidate c = pack.candidates.get(i);
            name(body, c.mod); text(body, summary(c.mod), Theme.TEXT2); optionControls(body, c.mod, true);
            row(body, "mods:import-enable:" + c.mod.id, (c.mod.enabled() ? "☑ " : "☐ ") + Strings.MODS_ENABLE + c.mod.name(), Strings.MODS_NEXT, () -> { c.mod.data.put("enabled", !c.mod.enabled()); host.refresh(); });
        }
        if (!pack.unsupported.isEmpty()) {
            text(body, Strings.MODS_UNSUPPORTED + "\n" + String.join("\n", pack.unsupported), Theme.WARN);
            row(body, "mods:files-only", (filesOnly ? "☑ " : "☐ ") + Strings.MODS_FILES_ONLY, Strings.MODS_FILES_ONLY_WARNING, () -> { filesOnly = !filesOnly; host.refresh(); });
        }
        text(body, Strings.MODS_SAVE_RISK + "\n" + Strings.MODS_COMPANION_WARNING, Theme.AMBER);
        row(body, "mods:reviewed", (reviewedWarnings ? "☑ " : "☐ ") + Strings.MODS_REVIEWED, Strings.MODS_WHOLE_FILES, () -> { reviewedWarnings = !reviewedWarnings; host.refresh(); });
        row(body, "mods:install", Strings.MODS_INSTALL, Strings.MODS_INSTALL_HINT, () -> {
            if (!reviewedWarnings || !pack.unsupported.isEmpty() && !filesOnly) { host.message(Strings.MODS_REVIEW_REQUIRED); return; }
            work(() -> ModManager.install(activity, filesOnly));
        });
        row(body, "mods:safety-inputs", Strings.MODS_SAFETY_INPUTS, Strings.MODS_SAFETY_INPUTS_HINT, host::safetyInputs);
        row(body, "mods:discard", Strings.CANCEL, Strings.MODS_CANCEL_HINT, () -> work(() -> ModManager.discard(activity)));
    }
    private void name(LinearLayout body, ModStore.Mod mod) {
        EditText edit = editor(mod.name(), Strings.MODS_NAME); edit.setTag("mod:name:" + mod.id);
        edit.addTextChangedListener(new android.text.TextWatcher() { public void beforeTextChanged(CharSequence s, int start, int count, int after) { } public void onTextChanged(CharSequence s, int start, int before, int count) { mod.data.put("name", s.toString()); } public void afterTextChanged(android.text.Editable value) { } });
        body.addView(edit, Widgets.rowParams(90, 10));
    }
    private EditText editor(String value, String hint) {
        EditText edit = new EditText(activity); edit.setSingleLine(true); edit.setText(value);
        edit.setTextColor(Theme.TEXT); edit.setHintTextColor(Theme.TEXT2); edit.setBackgroundColor(Theme.SLATE);
        edit.setTypeface(Theme.regular); edit.setTextSize(android.util.TypedValue.COMPLEX_UNIT_PX, Theme.f(22));
        edit.setPadding(Theme.u(16), Theme.u(10), Theme.u(16), Theme.u(10));
        edit.setHint(hint); edit.setContentDescription(hint); return edit;
    }
    private String progress() { return ModManager.phase + "\n" + Strings.bytes(ModManager.bytes) + " · " + ModManager.files + " files\n" + ModManager.detail + "\n" + Strings.MODS_CANCEL_HINT; }
    private void editOptions(ModStore.Mod mod) { try { clearDraft(); draft = mod.copy(); originalDraft = ModFiles.json(draft.data); scheduleDraft(); host.page(Page.OPTIONS); } catch (IOException invalid) { host.message(invalid.getMessage()); } }
    private void options(LinearLayout body) throws IOException {
        if (draft == null) return; text(body, Strings.MODS_BASE + "\n" + Strings.MODS_ORDER_HINT, Theme.TEXT3); optionControls(body, draft, false);
        draftConflicts(body);
        row(body, "mods:options:save", Strings.MODS_SAVE, Strings.MODS_NEXT, () -> saveOptions(false));
        row(body, "mods:options:cancel", Strings.CANCEL, Strings.MODS_CANCEL_HINT, () -> { selected = draft.id; clearDraft(); host.page(Page.DETAIL); });
        row(body, "mods:options:defaults", Strings.MODS_DEFAULTS, Strings.MODS_DEFAULTS_HINT, this::defaults);
    }
    private void optionControls(LinearLayout body, ModStore.Mod mod, boolean preview) throws IOException {
        Map<String, Object> selected = ModFiles.object(mod.data.get("chosenOptions"));
        List<Object> groups = mod.groups(); int start = page(body, "groups:" + mod.id, groups.size(), 16);
        if (!groups.isEmpty()) expandedGroups.putIfAbsent(mod.id, (String) ModFiles.object(groups.get(0)).get("id"));
        for (int i = start; i < Math.min(start + 16, groups.size()); i++) { Object g = groups.get(i);
            Map<String, Object> group = ModFiles.object(g); String gid = (String) group.get("id"); List<Object> chosen = ModFiles.list(selected.get(gid)); long min = ModFiles.number(group, "minSelected"), max = ModFiles.number(group, "maxSelected");
            String cardinality = max == 1 ? min == 1 ? Strings.MODS_CHOOSE_ONE : Strings.MODS_OPTIONAL : min == 1 ? Strings.MODS_CHOOSE_MULTI : Strings.MODS_OPTIONAL_MULTI;
            boolean expanded = gid.equals(expandedGroups.get(mod.id));
            Widgets.Row heading = row(body, "group:" + mod.id + ":" + gid, group.get("name") + " · " + cardinality, group.get("description") + "\n" + (expanded ? Strings.MODS_COLLAPSE : Strings.MODS_EXPAND), () -> { expandedGroups.put(mod.id, gid.equals(expandedGroups.get(mod.id)) ? "" : gid); host.refresh(); });
            heading.setStateDescription(expanded ? Strings.MODS_COLLAPSE : Strings.MODS_EXPAND);
            if (!gid.equals(expandedGroups.get(mod.id))) continue;
            List<Object> choices = ModFiles.list(group.get("options")); int choice = page(body, "choices:" + mod.id + ":" + gid, choices.size(), 32);
            for (int j = choice; j < Math.min(choice + 32, choices.size()); j++) { Object o = choices.get(j);
                Map<String, Object> option = ModFiles.object(o); String oid = (String) option.get("id"); boolean on = chosen.contains(oid);
                String mark = max == 1 ? on ? "● " : "○ " : on ? "[x] " : "[ ] ";
                Widgets.Row row = row(body, "option:" + mod.id + ":" + gid + ":" + oid, mark + option.get("name"), option.get("description") + (Boolean.TRUE.equals(option.get("defaultSelected")) ? " · " + Strings.MODS_DEFAULT : ""),
                        () -> selectOption(mod, gid, oid, max));
                row.setContentDescription(group.get("name") + ", " + cardinality + ", " + option.get("name") + ", " + (on ? Strings.MODS_SELECTED_STATE : Strings.MODS_NOT_SELECTED));
                checkable(row, on, max == 1 ? "android.widget.RadioButton" : "android.widget.CheckBox");
            }
        }
        patchControls(body, mod, true);
        try { long[] effective = effective(mod); text(body, Strings.MODS_EFFECTIVE + Strings.bytes(effective[0]) + " · " + effective[1] + " files", Theme.TEXT2); }
        catch (ModFiles.Invalid invalid) { text(body, invalid.getMessage(), Theme.AMBER); }
    }
    private void selectOption(ModStore.Mod mod, String group, String option, long max) {
        if (!host.mutate(() -> selectOption(mod, group, option, max))) return;
        try {
            List<Object> selected = ModFiles.list(ModFiles.object(mod.data.get("chosenOptions")).get(group));
            if (selected.contains(option)) selected.remove(option); else { if (max == 1) selected.clear(); selected.add(option); }
            if (mod == draft) scheduleDraft(); host.refresh();
        } catch (IOException invalid) { host.message(invalid.getMessage()); }
    }
    private void togglePatch(ModStore.Mod mod, String path) {
        if (!host.mutate(() -> togglePatch(mod, path))) return;
        try { List<Object> selected = ModFiles.list(mod.data.get("chosenPatches")); if (selected.contains(path)) selected.remove(path); else selected.add(path); if (mod == draft) scheduleDraft(); host.refresh(); }
        catch (IOException invalid) { host.message(invalid.getMessage()); }
    }
    private void saveOptions(boolean play) {
        if (draft == null) return;
        try { ModStore.validate(draft, true); ModStore.Mod changed = draft; if (!host.mutate(() -> saveOptions(play))) return; selected = draft.id; clearDraft(); playAfterWork = play; ModManager.save(activity, changed); host.page(Page.PROGRESS); }
        catch (IOException invalid) { host.message(invalid.getMessage()); }
    }
    void defaults() {
        if (page != Page.OPTIONS || draft == null || !host.mutate(this::defaults)) return;
        try { draft.defaults(); scheduleDraft(); host.refresh(); } catch (IOException invalid) { host.message(invalid.getMessage()); }
    }
    private void editOrder() {
        clearDraft(); order = new ArrayList<>(); for (ModStore.Mod mod : ModManager.catalog) order.add(mod.id); originalOrder = new ArrayList<>(order); scheduleDraft(); host.page(Page.ORDER);
    }
    private void order(LinearLayout body) throws IOException {
        if (order == null) return; text(body, Strings.MODS_ORDER_HINT, Theme.TEXT2);
        draftConflicts(body);
        for (int i = 0; i < order.size(); i++) { String id = order.get(i); ModStore.Mod mod = find(id); int at = i;
            row(body, "order:" + id, (i + 1) + ". " + (mod == null ? id : mod.name()), Strings.MODS_MOVE_HINT, () -> {
                List<Object[]> choices = new ArrayList<>();
                if (at > 0) choices.add(new Object[]{"mods:up:" + id, Strings.MODS_UP, Strings.MODS_ORDER_HINT, false, (Runnable) () -> moveOrder(id, -1)});
                if (at + 1 < order.size()) choices.add(new Object[]{"mods:down:" + id, Strings.MODS_DOWN, Strings.MODS_ORDER_HINT, false, (Runnable) () -> moveOrder(id, 1)});
                host.choice(Strings.MODS_ORDER, mod == null ? id : mod.name(), choices.toArray(new Object[0][]));
            });
        }
        row(body, "mods:order:save", Strings.MODS_SAVE, Strings.MODS_NEXT, () -> saveOrder(false));
        row(body, "mods:order:cancel", Strings.CANCEL, Strings.MODS_CANCEL_HINT, () -> { clearDraft(); host.page(Page.LIST); });
    }
    private void moveOrder(String id, int direction) {
        if (!host.mutate(() -> moveOrder(id, direction)) || order == null) return;
        int at = order.indexOf(id), next = at + direction;
        if (at >= 0 && next >= 0 && next < order.size()) Collections.swap(order, at, next);
        scheduleDraft(); host.page(Page.ORDER);
    }
    private void saveOrder(boolean play) { if (order == null || !host.mutate(() -> saveOrder(play))) return; List<String> changed = order; clearDraft(); playAfterWork = play; ModManager.order(activity, changed); host.page(Page.PROGRESS); }
    private ModStore.Mod find(String id) { for (ModStore.Mod m : ModManager.catalog) if (m.id.equals(id)) return m; return null; }
    private void patches(LinearLayout body) throws IOException { ModStore.Mod mod = selected(); if (mod != null) { patchControls(body, mod, false); row(body, "mods:patch-options", Strings.MODS_OPTIONS, Strings.MODS_PATCHES_HINT, () -> { if (editing()) resumeDraft(); else editOptions(mod); }); if (!editing()) row(body, "mods:safety-inputs", Strings.MODS_SAFETY_INPUTS, Strings.MODS_SAFETY_INPUTS_HINT, host::safetyInputs); } }
    private void patchControls(LinearLayout body, ModStore.Mod mod, boolean editable) throws IOException {
        List<Object> chosen = ModFiles.list(mod.data.get("chosenPatches"));
        List<Object> patches = mod.patches(); int start = page(body, "patches:" + mod.id, patches.size(), 32);
        List<ModStore.Mod> owner = Collections.singletonList(mod);
        for (int i = start; i < Math.min(start + 32, patches.size()); i++) { Object p = patches.get(i);
            Map<String, Object> patch = ModFiles.object(p); String path = (String) patch.get("path"); boolean compatible = Boolean.TRUE.equals(patch.get("matchesGame")) && ModFiles.list(patch.get("errors")).isEmpty();
            String label = path + " · " + (compatible ? chosen.contains(path) ? Strings.MODS_SELECTED_STATE : Strings.MODS_NOT_SELECTED : Strings.MODS_OTHER_BUILD);
            StringBuilder hint = new StringBuilder().append(patch.get("format")).append(" · main · ").append(patch.get("buildId")).append("\n").append(patch.get("records")).append(" records");
            for (Object error : ModFiles.list(patch.get("errors"))) hint.append('\n').append(ModStore.diagnostic(ModFiles.object(error), owner));
            if (editable && compatible) {
                Widgets.Row row = row(body, "patch:" + mod.id + ":" + path, label, hint.toString(), () -> togglePatch(mod, path));
                checkable(row, chosen.contains(path), "android.widget.CheckBox");
            }
            else text(body, label + "\n" + hint, compatible ? Theme.TEXT2 : Theme.AMBER);
            if (!editable) {
                List<Object> intervals = ModFiles.list(patch.get("intervals"));
                int first = page(body, "intervals:" + mod.id + ":" + path, intervals.size(), 32);
                StringBuilder ranges = new StringBuilder();
                for (int j = first; j < Math.min(first + 32, intervals.size()); j++) {
                    List<Object> interval = ModFiles.list(intervals.get(j));
                    if (ranges.length() > 0) ranges.append('\n');
                    ranges.append(ModStore.codeRange(((Number) interval.get(0)).longValue(), ((Number) interval.get(1)).longValue()));
                }
                if (ranges.length() > 0) text(body, Strings.MODS_INTERVALS + "\n" + ranges, Theme.TEXT3);
            }
        }
        if (mod.patches().isEmpty()) text(body, Strings.MODS_NO_PATCHES, Theme.TEXT3);
    }
    private void showConflicts() { if (editing()) { host.page(Page.CONFLICTS); return; } if (!host.mutate(this::showConflicts)) return; ModManager.conflicts(activity); host.page(Page.CONFLICTS); }
    private void conflicts(LinearLayout body) throws IOException {
        text(body, Strings.MODS_CONFLICTS_HINT, Theme.TEXT2);
        if (editing()) { text(body, Strings.MODS_DRAFT_CONFLICTS, Theme.TEXT2); if (draftChecking) text(body, Strings.CHECKING, Theme.TEXT3); row(body, "mods:draft:return", Strings.MODS_KEEP_EDITING, Strings.MODS_UNSAVED_HINT, this::resumeDraft); }
        else if (ModManager.busy) text(body, Strings.CHECKING, Theme.TEXT3);
        Map<String, Object> result = editing() ? draftDiagnostics : ModManager.diagnostics;
        diagnostics(body, result);
        text(body, Strings.MODS_CONFLICT_LIMIT, Theme.TEXT3);
        row(body, "mods:check-again", Strings.MODS_CHECK, Strings.MODS_NEXT, () -> { if (editing()) { scheduleDraft(); host.refresh(); } else showConflicts(); });
    }
    private void diagnostics(LinearLayout body, Map<String, Object> result) throws IOException {
        List<ModStore.Mod> owners = new ArrayList<>(ModManager.catalog);
        if (ModManager.preview != null) for (ModPackage.Candidate c : ModManager.preview.candidates) owners.add(0, c.mod);
        for (String kind : Arrays.asList("errors", "warnings")) {
            Object values = result.get(kind); if (!(values instanceof List)) continue;
            List<Object> issues = ModFiles.list(values); int start = page(body, "conflicts:" + kind, issues.size(), 32);
            for (int i = start; i < Math.min(start + 32, issues.size()); i++) {
                Map<String, Object> issue = ModFiles.object(issues.get(i)); String source = ModStore.diagnosticSource(issue);
                ModStore.Mod owner = ModStore.ownerMod(source, owners); String tag = "conflict:" + issue.get("modId") + ":" + issue.get("file");
                String label = (kind.equals("errors") ? Strings.MODS_BLOCKING : Strings.MODS_WARNING) + " — " + ModStore.diagnostic(issue, owners);
                if (owner == null || find(owner.id) == null) text(body, label, kind.equals("errors") ? Theme.WARN : Theme.AMBER);
                else row(body, tag, label, "", () -> { selected = owner.id; host.page(Page.DETAIL); });
                Object other = issue.get("owner");
                if (other instanceof String && !other.equals(source) && ModStore.ownerMod((String) other, owners) != null)
                    conflictOwner(body, (String) other, owners, tag + ":owner", "Other owner");
            }
        }
        Object values = result.get("romfsWinners");
        if (values instanceof List) {
            List<Object> winners = ModFiles.list(values); int start = page(body, "conflict-files", winners.size(), 16);
            for (int i = start; i < Math.min(start + 16, winners.size()); i++) {
                Map<String, Object> winner = ModFiles.object(winners.get(i)); List<Object> shadowed = ModFiles.list(winner.get("shadowed")); if (shadowed.isEmpty()) continue;
                String source = ModFiles.string(winner, "winner"), key = "conflict:owner:" + i;
                text(body, ModFiles.string(winner, "path"), Theme.TEXT2);
                conflictOwner(body, source, owners, key + ":winner", Strings.MODS_WINNING);
                int first = page(body, key, shadowed.size(), 16);
                String shadowHint = Strings.MODS_SHADOWED + ModStore.ownerLabel(source, owners);
                for (int j = first; j < Math.min(first + 16, shadowed.size()); j++)
                    conflictOwner(body, String.valueOf(shadowed.get(j)), owners, key + ":shadowed:" + j, shadowHint);
            }
        }
        row(body, "mods:diagnostics", Strings.MODS_COPY_DIAGNOSTICS, Strings.MODS_DIAGNOSTICS_HINT, () -> { ClipboardManager clipboard = activity.getSystemService(ClipboardManager.class); if (clipboard != null) clipboard.setPrimaryClip(ClipData.newPlainText(Strings.MODS, ModFiles.json(result))); host.message(Strings.MODS_COPIED); });
    }
    private void conflictOwner(LinearLayout body, String source, List<ModStore.Mod> owners, String tag, String role) throws IOException {
        String label = ModStore.ownerLabel(source, owners); ModStore.Mod mod = ModStore.ownerMod(source, owners);
        if (mod == null || find(mod.id) == null) text(body, label + "\n" + role, Theme.AMBER);
        else row(body, tag, label, role, () -> { selected = mod.id; host.page(Page.DETAIL); });
    }
    private void files(LinearLayout body) {
        EditText query = editor(filter, Strings.MODS_SEARCH); body.addView(query, Widgets.rowParams(80, 10));
        row(body, "mods:search", Strings.MODS_SEARCH, Strings.MODS_FILES_HINT, () -> { filter = query.getText().toString(); fileOffset = 0; loadFiles(); });
        if (fileLoading) text(body, Strings.CHECKING, Theme.TEXT3);
        for (String line : fileRows) text(body, line, Theme.TEXT2);
        if (fileOffset > 0) row(body, "mods:previous", Strings.MODS_PREVIOUS, "", () -> { fileOffset = Math.max(0, fileOffset - 100); loadFiles(); });
        if (moreFiles) row(body, "mods:next", Strings.MODS_NEXT_PAGE, Strings.MODS_PAGE_LIMIT, () -> { fileOffset += 100; loadFiles(); });
    }
    private void loadFiles() {
        long version = ++fileVersion;
        fileRows = Collections.emptyList(); moreFiles = false;
        ModStore.Mod mod = selected(); if (mod == null || fileLoading) return; fileLoading = true;
        File directory = new File(StorageLocation.gameDir(activity), "mods/v143"); int offset = fileOffset; String query = filter;
        ModLaunch.QUEUE.execute(() -> {
            List<String> rows = new ArrayList<>(); boolean more = false; int matched = 0;
            try {
                Set<String> selectedRoots = new HashSet<>(mod.roots());
                List<String[]> entries = new ArrayList<>(); Set<String> paths = new HashSet<>();
                for (Object r : ModFiles.list(mod.data.get("romfsRoots"))) {
                    String root = ModFiles.string(ModFiles.object(r), "path");
                    try (BufferedReader in = new BufferedReader(new FileReader(ModFiles.child(directory, mod.id + "/" + root + "/manifest.tsv"), StandardCharsets.UTF_8))) {
                        for (String line; (line = ModPackage.line(in)) != null;) { if (line.startsWith("#") || line.isEmpty()) continue; String[] f = line.split("\t", -1); if (!f[0].contains(query)) continue; if (matched++ < offset) continue; if (entries.size() == 100) { more = true; break; } entries.add(new String[]{root, f[0], f[3].equals("-") ? Strings.MODS_ADDED : Strings.MODS_REPLACED}); paths.add(f[0]); }
                    }
                    if (more) break;
                }
                Map<String, String> winners = new HashMap<>();
                for (ModStore.Mod owner : ModManager.catalog) if (owner.enabled()) for (String root : owner.roots()) {
                    File manifest = ModFiles.child(directory, owner.id + "/" + root + "/romfs/manifest.tsv"); if (!manifest.isFile()) continue;
                    try (BufferedReader in = new BufferedReader(new FileReader(manifest, StandardCharsets.UTF_8))) { for (String line; (line = ModPackage.line(in)) != null;) { int tab = line.indexOf('\t'); if (line.startsWith("#") || tab < 0) continue; String path = line.substring(0, tab); if (paths.contains(path)) winners.putIfAbsent(path, owner.id + "/" + root); } }
                }
                for (String[] e : entries) {
                    String root = e[0].substring(0, e[0].length() - 6), owner = mod.id + "/" + root;
                    String state = !mod.enabled() || !selectedRoots.contains(root) ? Strings.MODS_INACTIVE : owner.equals(winners.get(e[1])) ? Strings.MODS_WINNING : Strings.MODS_SHADOWED + winners.get(e[1]);
                    rows.add(e[1] + "\n" + e[2] + " · " + e[0] + " · " + state);
                }
            } catch (IOException | RuntimeException error) { rows.add(error.getMessage()); }
            boolean next = more;
            activity.runOnUiThread(() -> {
                fileLoading = false;
                if (version != fileVersion || !mod.id.equals(selected)) { loadFiles(); return; }
                fileRows = rows; moreFiles = next;
                if (page == Page.FILES) host.refresh();
            });
        });
    }
    boolean back() {
        if (page == Page.PROGRESS) { if (ModManager.busy) ModManager.cancel(); else if (ModManager.preview != null) work(() -> ModManager.discard(activity)); return true; }
        if (page == Page.PREVIEW) { host.choice(Strings.MODS_DISCARD, Strings.MODS_CANCEL_HINT,
                new Object[]{"mods:discard:yes", Strings.MODS_DISCARD, Strings.MODS_CANCEL_HINT, false, (Runnable) () -> work(() -> ModManager.discard(activity))},
                new Object[]{"mods:discard:no", Strings.MODS_KEEP_EDITING, "", false, (Runnable) () -> host.page(Page.PREVIEW)}); return true; }
        if (editing() && page != Page.OPTIONS && page != Page.ORDER) { resumeDraft(); return true; }
        if (dirty()) { confirmDirty(false); return true; }
        if (editing()) clearDraft();
        return false;
    }
    private boolean dirty() { return draft != null && !ModFiles.json(draft.data).equals(originalDraft) || order != null && !order.equals(originalOrder); }
    private void confirmDirty(boolean play) {
        boolean options = draft != null;
        host.choice(Strings.MODS_UNSAVED, Strings.MODS_UNSAVED_HINT,
                new Object[]{"mods:draft:save", play ? Strings.MODS_SAVE_PLAY : Strings.MODS_SAVE, Strings.MODS_NEXT, false, (Runnable) () -> { if (options) saveOptions(play); else saveOrder(play); }},
                new Object[]{"mods:draft:discard", play ? Strings.MODS_DISCARD_PLAY : Strings.MODS_DISCARD, Strings.MODS_CANCEL_HINT, false, (Runnable) () -> { if (draft != null) selected = draft.id; clearDraft(); if (play) host.play(false); else host.page(options ? Page.DETAIL : Page.LIST); }},
                new Object[]{"mods:draft:keep", Strings.MODS_KEEP_EDITING, "", false, (Runnable) this::resumeDraft});
    }
    void plus() {
        if (dirty()) { confirmDirty(true); return; }
        if (ModManager.pending()) { host.message(Strings.MODS_FINISH_IMPORT); return; }
        clearDraft();
        host.play(false);
    }
}
