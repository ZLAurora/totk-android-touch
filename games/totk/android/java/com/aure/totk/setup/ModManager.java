package com.aure.totk.setup;

import android.content.Context;
import android.net.Uri;
import java.io.*;
import java.util.*;

/** Process-owned operation state: activities observe it, but never own a transfer or its provider streams. */
final class ModManager {
    static volatile boolean busy;
    static volatile long generation;
    static volatile String phase = "", detail = "", message = "";
    static volatile long bytes;
    static volatile int files;
    static volatile boolean ok;
    static volatile String focusedId = "";
    private static String completion = "";
    static volatile ModPackage preview;
    static volatile List<ModStore.Mod> catalog = Collections.emptyList();
    static volatile List<ModScan.Folder> folders = Collections.emptyList();
    static volatile String scanWarning = "";
    static volatile String recoveryError = "";
    static volatile File inbox;
    static volatile File importedSource;
    static ModStore.Native nativeApi;
    static volatile Map<String, Object> diagnostics = Collections.emptyMap();
    private static ModFiles.Cancel cancel;
    private static File selected;
    private static ModLaunch.Storage storage;
    interface Task { void run(ModStore store, ModFiles.Cancel cancel, ModFiles.Progress progress) throws IOException; }
    static boolean pending() { return busy || preview != null; }
    static final ModFiles.Progress PROGRESS = (p, b, f, d) -> { phase = p; bytes = b; files = f; detail = d; generation++; };
    static synchronized void cancel() { if (cancel != null) cancel.cancel(); }
    static void load(Context owner) {
        if (busy || preview != null) return;
        Context context = owner.getApplicationContext();
        inbox = StorageLocation.modInbox(context);
        run(context, "Reading mods", false, null, (store, token, progress) -> {
            if (preview == null && !SetupService.status.running && InstallState.gameState(context).free()) {
                ModLaunch.locked(context.getFilesDir(), () -> { if (!InstallState.gameState(context).free()) throw new IOException("Game started while recovering mods"); }, () -> { store.recover(); return null; });
            }
            catalog = store.load();
            if (inbox != null) ModFiles.mkdir(inbox);
            scanFolders(store, token);
            recoveryError = "";
        });
    }
    static synchronized boolean run(Context owner, String label, boolean mutation, Uri source, Task task) {
        if (busy) return false;
        Context context = owner.getApplicationContext();
        File game = StorageLocation.gameDir(context);
        busy = true; ok = false; message = ""; completion = ""; phase = label; detail = game.getPath(); bytes = 0; files = 0; cancel = new ModFiles.Cancel(); generation++;
        importedSource = null;
        ModFiles.Cancel token = cancel;
        if (mutation) {
            try { SetupService.startModWork(context, source); }
            catch (RuntimeException refused) { busy = false; message = refused.getMessage(); generation++; return false; }
        }
        ModLaunch.QUEUE.execute(() -> {
            String failed = null;
            try {
                ModLaunch.Storage identity = new ModLaunch.Storage(game);
                ModStore store = new ModStore(game, context.getFilesDir(), nativeApi == null ? new ModNative(context) : nativeApi);
                ModLaunch.Gate gate = () -> {
                    identity.check(StorageLocation.gameDir(context));
                    if (SetupService.status.running) throw new IOException("Finish preparing or moving the game first");
                    GameLock.Result state = InstallState.gameState(context); if (!state.free()) throw new IOException(state.reason);
                };
                if (mutation) ModLaunch.locked(context.getFilesDir(), gate, () -> { task.run(store, token, PROGRESS); gate.check(); return null; });
                else task.run(store, token, PROGRESS);
                selected = game; storage = identity;
            } catch (IOException | RuntimeException error) {
                if (error instanceof ModStore.Recovery) { recoveryError = error.getMessage(); catalog = Collections.emptyList(); folders = Collections.emptyList(); }
                failed = token.cancelled() ? Strings.MODS_CANCELLED + " · " + label : label + ": " + error.getMessage();
            }
            synchronized (ModManager.class) { busy = false; cancel = null; ok = failed == null; message = failed == null ? completion.isEmpty() ? label + " · " + Strings.MODS_NEXT : completion : failed; generation++; }
            if (mutation) SetupService.stopModWork();
        });
        return true;
    }
    private static void scanFolders(ModStore store, ModFiles.Cancel token) throws IOException {
        ModScan.Result result = ModScan.scan(store, inbox, token);
        folders = result.folders; scanWarning = result.warning;
    }
    static void scan(Context context) { load(context); }
    static void retryRecovery(Context context) { load(context); }
    static void discardRecovery(Context context) {
        run(context, "Discarding unfinished mod change", true, null, (store, token, progress) -> {
            store.discardRecovery(progress); catalog = store.load(); recoveryError = ""; folders = Collections.emptyList();
            completion = Strings.MODS_RECOVERY_DISCARDED;
        });
    }
    static void revalidate(Context context, String id) {
        run(context, "Revalidating mod", true, null, (store, token, progress) -> { store.revalidate(id, token, progress); catalog = store.load(); });
    }
    static void adopt(Context owner, ModScan.Folder folder, boolean confirmed) {
        if (pending() || !confirmed) return;
        diagnostics = Collections.emptyMap();
        Context context = owner.getApplicationContext();
        run(context, "Reviewing new folder", true, null, (store, token, progress) -> {
            try {
                preview = ModScan.adopt(store, folder, inbox, true, token, progress);
                selected = store.game; storage = new ModLaunch.Storage(store.game);
            } catch (IOException | RuntimeException failed) { folder.problem = failed.getMessage(); throw failed; }
        });
    }
    static void importSource(Context owner, Uri source, boolean tree) {
        if (pending()) return;
        diagnostics = Collections.emptyMap();
        Context context = owner.getApplicationContext();
        run(context, "Reading mod source", true, source, (store, token, progress) -> {
            store.recover();
            String name = tree ? ModDocuments.name(context.getContentResolver(), source, true) : Inputs.describe(context.getContentResolver(), source).name;
            ModImport.Session session = new ModImport.Session(store.root, name, token, progress);
            try {
                ModDocuments.stage(context, source, tree, session);
                token.check(); ModPackage pack = ModPackage.discover(session, store);
                selected = store.game; storage = new ModLaunch.Storage(store.game); preview = pack;
            } catch (IOException | RuntimeException failed) { session.close(); throw new IOException(name + ": " + failed.getMessage(), failed); }
        });
    }
    static void prepare(Context context) {
        ModPackage pack = preview; if (pack == null) return;
        run(context, "Checking original files", true, null, (store, token, progress) -> {
            checkPreview(store);
            try { pack.prepare(token, progress); }
            catch (IOException | RuntimeException failed) { importFailed(pack, failed); throw failed; }
        });
    }
    private static void importFailed(ModPackage pack, Exception failed) throws IOException {
        if (pack.session.adoptedSource != null) for (ModScan.Folder folder : folders) {
            if (folder.directory.getCanonicalFile().equals(pack.session.adoptedSource)) folder.problem = failed.getMessage();
        }
        pack.close(); preview = null;
    }
    private static void checkPreview(ModStore store) throws IOException {
        if (storage == null || selected == null) throw new IOException("Open the mod source again"); storage.check(store.game);
        if (preview == null || !preview.store.game.getCanonicalFile().equals(store.game.getCanonicalFile())) throw new IOException("The selected storage changed");
    }
    static void discard(Context context) {
        if (busy) { cancel(); return; }
        ModPackage pack = preview; if (pack == null) return;
        run(context, "Discarding import", true, null, (store, token, progress) -> { pack.close(); preview = null; });
    }
    static void install(Context context, boolean filesOnly) {
        ModPackage pack = preview; if (pack == null) return;
        run(context, "Installing mods", true, null, (store, token, progress) -> {
            try {
                checkPreview(store); pack.reviewed = true;
                if (filesOnly) for (ModPackage.Candidate c : pack.candidates) c.mod.data.put("chosenPatches", new ArrayList<>());
                diagnostics = pack.preflight(token, progress);
                if (!Boolean.TRUE.equals(diagnostics.get("ok"))) {
                    List<ModStore.Mod> owners = new ArrayList<>(catalog); for (ModPackage.Candidate c : pack.candidates) owners.add(0, c.mod);
                    throw new ModFiles.Invalid("preflight", ModStore.diagnosticsSummary(diagnostics, owners));
                }
                pack.install(token, progress, filesOnly, () -> {
                    checkPreview(store); GameLock.Result state = InstallState.gameState(context);
                    if (SetupService.status.running || !state.free()) throw new IOException("The game slot changed before installation: " + state.reason);
                }); focusedId = pack.candidates.get(0).mod.id;
                if (!ModFiles.list(diagnostics.getOrDefault("warnings", Collections.emptyList())).isEmpty()) {
                    List<ModStore.Mod> owners = new ArrayList<>(catalog); for (ModPackage.Candidate c : pack.candidates) owners.add(0, c.mod);
                    completion = ModStore.diagnosticsSummary(diagnostics, owners);
                }
                if (pack.session.adoptedSource != null) {
                    importedSource = pack.session.adoptedSource;
                    completion = (completion.isEmpty() ? "" : completion + "\n\n")
                            + String.format(Locale.ROOT, Strings.MODS_ADOPTED, importedSource.getPath());
                }
                pack.close(); preview = null; catalog = store.load();
            } catch (IOException | RuntimeException failed) {
                if (pack.session.adoptedSource != null) importFailed(pack, failed);
                throw failed;
            }
            scanFolders(store, token);
        });
    }
    static void prepareSafety(Context context) {
        run(context, Strings.MODS_SAFETY_PREPARING, true, null, (store, token, progress) -> store.nativeApi.prepare(store.game, token, progress));
    }
    static void save(Context context, ModStore.Mod changed) {
        run(context, "Saving mod options", true, null, (store, token, progress) -> {
            List<ModStore.Mod> all = store.load(); boolean found = false;
            for (int i = 0; i < all.size(); i++) if (all.get(i).id.equals(changed.id)) { if (!Objects.equals(all.get(i).data.get("revision"), changed.data.get("revision"))) throw new IOException("This mod changed; reopen its options"); all.set(i, changed); found = true; }
            if (!found) throw new IOException("This mod was removed"); token.check(); store.save(all); catalog = store.load();
        });
    }
    static void order(Context context, List<String> ids) {
        run(context, "Saving mod order", true, null, (store, token, progress) -> {
            List<ModStore.Mod> all = store.load(), ordered = new ArrayList<>(); Map<String, ModStore.Mod> byId = new HashMap<>(); for (ModStore.Mod mod : all) byId.put(mod.id, mod);
            if (new HashSet<>(ids).size() != ids.size() || ids.size() != all.size()) throw new IOException("The mod list changed; reopen Change order");
            for (String id : ids) { ModStore.Mod mod = byId.remove(id); if (mod == null) throw new IOException("The mod list changed"); ordered.add(mod); }
            token.check(); store.save(ordered); catalog = store.load();
        });
    }
    static void delete(Context context, ModStore.Mod mod) {
        run(context, "Deleting " + mod.name(), true, null, (store, token, progress) -> {
            token.check(); boolean removed = store.delete(mod); catalog = store.load(); if (!removed) completion = "Removed from list; cleanup pending (retained bytes are retried on the next opening)";
        });
    }
    static void conflicts(Context context) {
        run(context, "Checking conflicts", true, null, (store, token, progress) -> { diagnostics = store.preflight(store.load(), false, token, progress); });
    }
    static void checkDraft(Context owner, List<ModStore.Mod> snapshot, java.util.function.BooleanSupplier currentDraft, java.util.function.Consumer<Map<String, Object>> done) {
        Context context = owner.getApplicationContext(); File game = StorageLocation.gameDir(context);
        ModLaunch.QUEUE.execute(() -> {
            if (!currentDraft.getAsBoolean()) return;
            Map<String, Object> result;
            try {
                ModLaunch.Storage identity = new ModLaunch.Storage(game);
                ModStore store = new ModStore(game, context.getFilesDir(), nativeApi == null ? new ModNative(context) : nativeApi);
                result = ModLaunch.locked(context.getFilesDir(), () -> {
                    identity.check(StorageLocation.gameDir(context));
                    if (SetupService.status.running || !InstallState.gameState(context).free()) throw new IOException("Close the game before checking draft conflicts");
                }, () -> {
                    if (!currentDraft.getAsBoolean()) return null;
                    List<ModStore.Mod> current = store.load();
                    if (current.size() != snapshot.size()) throw new IOException("The mod list changed; reopen this draft");
                    Map<String, Object> revisions = new HashMap<>(); for (ModStore.Mod mod : current) revisions.put(mod.id, mod.data.get("revision"));
                    for (ModStore.Mod mod : snapshot) if (!Objects.equals(revisions.get(mod.id), mod.data.get("revision"))) throw new IOException("A mod changed; reopen this draft");
                    return store.checkDraft(snapshot);
                });
            } catch (IOException | RuntimeException failed) {
                result = ModFiles.map("ok", false, "errors", List.of(ModFiles.map("code", "draft", "message", failed.getMessage())), "warnings", List.of());
            }
            if (result != null && currentDraft.getAsBoolean()) done.accept(result);
        });
    }
    static void migrate(Context context) {
        run(context, "Migrating existing mods", true, null, (store, token, progress) -> { store.migrate(token, progress); catalog = store.load(); });
    }
    private ModManager() { }
}
