package com.aure.totk.setup;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;

/** Desired state and crash recovery. Callers serialize operations and hold the game slot through publication/start. */
final class ModStore {
    static final String TITLE = "0100F2C0115B6000", VERSION = "1.4.3";
    interface Native {
        Map<String, Object> preflight(File game, File plan) throws IOException;
        Map<String, Object> inspect(File game, File patch) throws IOException;
        void prepare(File game, ModFiles.Cancel cancel, ModFiles.Progress progress) throws IOException;
    }
    static final class Mod {
        final Map<String, Object> data;
        final String id;
        String error = "";
        boolean recoveryQuarantined;
        Mod(Map<String, Object> data) throws IOException { this.data = data; id = ModFiles.string(data, "id"); ModFiles.id(id); }
        String name() { return String.valueOf(data.get("name")); }
        boolean enabled() { return Boolean.TRUE.equals(data.get("enabled")) && error.isEmpty() && !recoveryQuarantined; }
        long bytes() { return ((Number) data.getOrDefault("sizeBytes", 0L)).longValue(); }
        int order() { long order = ((Number) data.getOrDefault("order", Long.MAX_VALUE)).longValue(); return order > Integer.MAX_VALUE ? Integer.MAX_VALUE : (int) order; }
        Mod copy() throws IOException { Mod copy = new Mod(ModFiles.object(ModFiles.parse(ModFiles.json(data)))); copy.recoveryQuarantined = recoveryQuarantined; return copy; }
        List<Object> groups() throws IOException { return ModFiles.list(data.get("optionGroups")); }
        List<Object> patches() throws IOException { return ModFiles.list(data.get("patches")); }
        List<String> roots() throws IOException {
            List<Map<String, Object>> choices = new ArrayList<>(); Map<String, Object> chosen = ModFiles.object(data.get("chosenOptions"));
            for (Object g : groups()) {
                Map<String, Object> group = ModFiles.object(g); String gid = ModFiles.string(group, "id"); List<Object> selected = ModFiles.list(chosen.get(gid));
                int n = selected.size(); long min = ModFiles.number(group, "minSelected"), max = ModFiles.number(group, "maxSelected");
                if (min < 0 || max < min || max > 256 || n < min || n > max || new HashSet<>(selected).size() != n)
                    throw new ModFiles.Invalid("options_required", name() + " — " + group.get("name") + ": choose " + min + "–" + max);
                Set<String> allowed = new HashSet<>();
                for (Object o : ModFiles.list(group.get("options"))) { Map<String, Object> option = ModFiles.object(o); String oid = ModFiles.string(option, "id"); allowed.add(oid); if (selected.contains(oid)) choices.add(ModFiles.map("path", ModFiles.string(option, "root"), "group", ModFiles.number(group, "priority"), "priority", ModFiles.number(option, "priority"))); }
                if (!allowed.containsAll(selected)) throw new ModFiles.Invalid("metadata", "Unknown choice in " + gid);
            }
            choices.sort((a, b) -> { int g = Long.compare((Long) b.get("group"), (Long) a.get("group")); if (g != 0) return g; int p = Long.compare((Long) b.get("priority"), (Long) a.get("priority")); return p != 0 ? p : ModFiles.UTF8.compare((String) a.get("path"), (String) b.get("path")); });
            List<String> roots = new ArrayList<>(); for (Map<String, Object> c : choices) roots.add(ModFiles.path((String) c.get("path"))); roots.add("base"); return roots;
        }
        void defaults() throws IOException {
            Map<String, Object> selected = new LinkedHashMap<>();
            for (Object g : groups()) { Map<String, Object> group = ModFiles.object(g); List<Object> ids = new ArrayList<>(); for (Object o : ModFiles.list(group.get("options"))) { Map<String, Object> option = ModFiles.object(o); if (Boolean.TRUE.equals(option.get("defaultSelected"))) ids.add(option.get("id")); } selected.put((String) group.get("id"), ids); }
            data.put("chosenOptions", selected); List<Object> patches = new ArrayList<>(); for (Object p : patches()) { Map<String, Object> patch = ModFiles.object(p); if (Boolean.TRUE.equals(patch.get("defaultSelected"))) patches.add(patch.get("path")); } data.put("chosenPatches", patches);
        }
    }
    final File game, root, privateDir;
    final Native nativeApi;
    private java.nio.channels.FileChannel migrationLog;
    private boolean advisoryUnavailable;
    ModStore(File game, File privateDir, Native nativeApi) { this.game = game; this.privateDir = privateDir; root = new File(game, "mods/v143"); this.nativeApi = nativeApi; }
    static final class Recovery extends IOException {
        Recovery(String step, IOException cause) { super("Mod changes couldn't be finished: " + step, cause); }
    }
    // Discard envelopes retain the original bounded journal as escaped text plus preservation intents.
    private static final int DISCARD_JOURNAL_LIMIT = 8 << 20;
    private static Map<String, Object> readJournal(File file) throws IOException {
        Map<String, Object> journal = ModFiles.object(ModFiles.parse(ModFiles.text(file, DISCARD_JOURNAL_LIMIT), DISCARD_JOURNAL_LIMIT));
        if (!"discarding".equals(journal.get("state")) && file.length() > ModFiles.JSON_LIMIT) throw new ModFiles.Invalid("metadata", "Catalog journal exceeds 1 MiB");
        return journal;
    }
    List<Mod> load() throws IOException {
        if (Files.exists(new File(root, ".transaction.json").toPath(), LinkOption.NOFOLLOW_LINKS)) throw new Recovery("Replay the unfinished catalog journal", null);
        List<Mod> mods = readCatalog();
        Set<String> blocked;
        try { blocked = quarantinedIds(); } catch (IOException failed) { throw new Recovery("Read discarded-change quarantine: " + failed.getMessage(), failed); }
        for (Mod mod : mods) mod.recoveryQuarantined = blocked.contains(mod.id);
        return mods;
    }
    private List<Mod> readCatalog() throws IOException {
        List<Mod> mods = new ArrayList<>(); if (!root.exists()) return mods;
        boolean legacy = legacy();
        if (Files.isSymbolicLink(root.toPath())) throw new ModFiles.Invalid("link", root.toString());
        File[] dirs = root.listFiles(); if (dirs == null) throw new IOException("Cannot list mods on selected storage");
        for (File dir : dirs) {
            if (dir.getName().startsWith(".") || dir.getName().equals("active.txt") || dir.getName().equals("active.txt.tmp")) continue;
            if (!dir.isDirectory() && !Files.isSymbolicLink(dir.toPath())) continue;
            if (!dir.getName().matches("[a-f0-9-]{36}") && !new File(dir, "mod.json").exists()) continue;
            if (legacy && !new File(dir, "mod.json").exists()) continue;
            if (dir.getName().equals("romfs") || dir.getName().equals("exefs")) continue;
            Mod mod;
            try { ModFiles.id(dir.getName()); mod = new Mod(ModFiles.read(ModFiles.child(dir, "mod.json"))); validate(mod, mod.enabled()); if (!mod.id.equals(dir.getName())) throw new IOException("Identifier differs from folder"); }
            catch (IOException | RuntimeException malformed) {
                // Non-managed attachments and legacy content are represented separately, never activated by scanning.
                mod = new Mod(ModFiles.map("id", safeId(dir.getName()), "name", dir.getName(), "enabled", false, "order", Long.MAX_VALUE, "sizeBytes", 0L));
                mod.error = "Quarantined: " + malformed.getMessage(); mod.data.put("quarantinedFolder", dir.getName());
            }
            mods.add(mod); if (mods.size() > 256) throw new ModFiles.Invalid("too_many", "At most 256 installed mods");
        }
        mods.sort(Comparator.comparingInt(Mod::order).thenComparing(m -> m.id, ModFiles.UTF8)); return mods;
    }
    private static String safeId(String name) { return name.matches("[a-z0-9-]{1,40}") ? name : "quarantine-" + ModFiles.sha(name).substring(0, 24); }
    static void validate(Mod mod, boolean choices) throws IOException {
        Map<String, Object> d = mod.data;
        if (ModFiles.number(d, "schema") != 1 || !TITLE.equals(d.get("titleId")) || !VERSION.equals(d.get("gameVersion")) || ModFiles.number(d, "revision") < 1
                || ModFiles.number(d, "order") < 0 || ModFiles.number(d, "sizeBytes") < 0 || ModFiles.number(d, "fileCount") < 0 || ModFiles.number(d, "fileCount") > ModImport.MAX_FILES)
            throw new ModFiles.Invalid("metadata", "Invalid schema/title/version/count");
        String name = ModFiles.string(d, "name"); if (name.trim().isEmpty() || name.length() > 256) throw new ModFiles.Invalid("metadata", "Name must be 1–256 characters");
        ModFiles.bool(d, "enabled");
        ModFiles.string(d, "importedAt"); ModFiles.object(d.get("source")); ModFiles.list(d.get("kind"));
        for (Object warning : ModFiles.list(d.get("warnings"))) if (!(warning instanceof String)) throw new ModFiles.Invalid("metadata", "Invalid warning");
        Map<String, Object> chosen = ModFiles.object(d.get("chosenOptions")); Set<String> groupIds = new HashSet<>();
        Set<Object> chosenPatches = new HashSet<>(ModFiles.list(d.get("chosenPatches")));
        if (chosenPatches.size() != ModFiles.list(d.get("chosenPatches")).size()) throw new ModFiles.Invalid("metadata", "Duplicate selected patch");
        if (mod.groups().size() > 64 || mod.patches().size() > 1024) throw new ModFiles.Invalid("metadata", "Too many options or patches");
        Set<String> declared = new HashSet<>(); declared.add("base");
        for (Object g : mod.groups()) {
            Map<String, Object> group = ModFiles.object(g); String gid = ModFiles.string(group, "id"); ModFiles.id(gid);
            List<Object> options = ModFiles.list(group.get("options")); if (options.size() > 256) throw new ModFiles.Invalid("metadata", "Too many choices");
            if (!groupIds.add(gid)) throw new ModFiles.Invalid("metadata", "Duplicate option group");
            ModFiles.string(group, "name"); ModFiles.string(group, "description"); ModFiles.number(group, "priority");
            long min = ModFiles.number(group, "minSelected"), max = ModFiles.number(group, "maxSelected");
            if (min < 0 || min > options.size() || max < min || max > 256) throw new ModFiles.Invalid("metadata", "Invalid group cardinality");
            Set<String> ids = new HashSet<>();
            for (Object o : options) {
                Map<String, Object> option = ModFiles.object(o); String oid = ModFiles.string(option, "id"); ModFiles.id(oid);
                if (!ids.add(oid)) throw new ModFiles.Invalid("metadata", "Duplicate option");
                ModFiles.string(option, "name"); ModFiles.string(option, "description"); ModFiles.number(option, "priority"); ModFiles.bool(option, "defaultSelected");
                String path = ModFiles.string(option, "root"); if (!path.equals("options/" + gid + "/" + oid) || !declared.add(path)) throw new ModFiles.Invalid("metadata", "Invalid option root");
            }
            List<Object> selection = ModFiles.list(chosen.get(gid));
            if (!ids.containsAll(selection) || new HashSet<>(selection).size() != selection.size()) throw new ModFiles.Invalid("metadata", "Invalid selected options");
        }
        if (!chosen.keySet().equals(groupIds)) throw new ModFiles.Invalid("metadata", "Unknown option group");
        long bytes = 0, files = 0; Set<String> roots = new HashSet<>(), patches = new HashSet<>();
        for (Object r : ModFiles.list(d.get("romfsRoots"))) {
            Map<String, Object> row = ModFiles.object(r); String path = ModFiles.string(row, "path");
            if (!roots.add(path) || !path.endsWith("/romfs") || !declared.contains(path.substring(0, path.length() - 6))) throw new ModFiles.Invalid("metadata", "Undeclared or duplicate root");
            digest(ModFiles.string(row, "sha256")); long n = ModFiles.number(row, "files"), size = ModFiles.number(row, "bytes");
            if (n <= 0 || n > ModImport.MAX_FILES || size < 0 || size > ModImport.MAX_BYTES) throw new ModFiles.Invalid("metadata", "Invalid root inventory");
            files += n; bytes += size;
        }
        for (Object p : mod.patches()) {
            Map<String, Object> row = ModFiles.object(p); String path = ModFiles.path(ModFiles.string(row, "path")); int sep = path.lastIndexOf("/exefs/");
            if (!patches.add(path) || sep < 0 || !declared.contains(path.substring(0, sep))) throw new ModFiles.Invalid("metadata", "Undeclared or duplicate patch");
            digest(ModFiles.string(row, "sha256")); ModFiles.bool(row, "matchesGame"); ModFiles.list(row.get("errors")); ModFiles.list(row.get("intervals"));
            long size = ModFiles.number(row, "bytes"); if (size < 0 || size > 1 << 20 || ModFiles.number(row, "records") < 0) throw new ModFiles.Invalid("metadata", "Invalid patch inventory");
            bytes += size; files++;
        }
        if (!patches.containsAll(chosenPatches) || files != ModFiles.number(d, "fileCount") || bytes != ModFiles.number(d, "sizeBytes") || bytes > ModImport.MAX_BYTES) throw new ModFiles.Invalid("metadata", "Inventory totals or selected patches differ");
        if (choices) mod.roots();
    }
    private static void digest(String s) throws IOException { if (!s.matches("[0-9a-f]{64}")) throw new ModFiles.Invalid("metadata", "Invalid digest"); }
    static final int MAX_ADOPTED_SOURCES = 512;
    private File adoptionFile() throws IOException { return ModFiles.child(privateDir, "mods/adopted-sources.json"); }
    private void advisoryFailure(IOException invalid) {
        if (!advisoryUnavailable) GameLock.logger.log("Mods: advisory provenance unavailable; installed temporary cleanup skipped: " + invalid.getMessage());
        advisoryUnavailable = true;
    }
    private static String sourcePath(Map<String, Object> state) throws IOException {
        String source = ModFiles.string(state, "source");
        try { if (!Path.of(source).isAbsolute()) throw new ModFiles.Invalid("metadata", "Source path is not absolute"); }
        catch (InvalidPathException invalid) { throw new ModFiles.Invalid("metadata", "Invalid source path"); }
        return source;
    }
    private static Map<String, Object> adoptionState(Object value) throws IOException {
        Map<String, Object> state = ModFiles.object(value);
        sourcePath(state); ModFiles.string(state, "identity"); ModFiles.string(state, "summary"); return state;
    }
    String adoptedSource(Mod mod) {
        Object provenance = mod.data.get("source");
        if (!(provenance instanceof Map)) return null;
        Object adoption = ((Map<?, ?>) provenance).get("adoption"); if (adoption == null) return null;
        try { return sourcePath(ModFiles.object(adoption)); }
        catch (IOException invalid) { advisoryFailure(invalid); return null; }
    }
    /** Oldest first, at most 512 records / 1 MiB. Prune vanished paths before evicting the oldest.
     * Evicted paths are new sources again; installed provenance supplies only an "imported before" note. */
    Map<String, Map<String, Object>> adoptedSources() throws IOException {
        try { return readAdoptedSources(); }
        catch (IOException invalid) { advisoryFailure(invalid); return Collections.emptyMap(); }
    }
    private Map<String, Map<String, Object>> readAdoptedSources() throws IOException {
        File file = adoptionFile(); ModFiles.reclaimTemps(file.getParentFile());
        Map<String, Map<String, Object>> states = new LinkedHashMap<>();
        if (file.exists()) {
            Map<String, Object> data = ModFiles.read(file);
            if (ModFiles.number(data, "schema") != 1) throw new ModFiles.Invalid("metadata", "Unknown source history schema");
            for (Object value : ModFiles.list(data.get("records"))) {
                Map<String, Object> state = adoptionState(value);
                states.put(sourcePath(state), state);
            }
        }
        // Upgrade the previous game-folder records once, retaining the newest bounded subset.
        File legacy = ModFiles.child(root, ".adopted-sources"); boolean upgrade = legacy.exists();
        if (upgrade) {
            Comparator<File> order = Comparator.comparingLong(File::lastModified).thenComparing(File::getName, ModFiles.UTF8);
            PriorityQueue<Map.Entry<File, Map<String, Object>>> newest = new PriorityQueue<>((a, b) -> order.compare(a.getKey(), b.getKey()));
            try (DirectoryStream<Path> entries = Files.newDirectoryStream(legacy.toPath(), "*.json")) {
                for (Path path : entries) {
                    if (!Files.isRegularFile(path, LinkOption.NOFOLLOW_LINKS)) continue;
                    Map<String, Object> state = adoptionState(ModFiles.read(path.toFile()));
                    if (Files.notExists(Path.of(sourcePath(state)), LinkOption.NOFOLLOW_LINKS)) continue;
                    newest.add(new AbstractMap.SimpleImmutableEntry<>(path.toFile(), state)); if (newest.size() > MAX_ADOPTED_SOURCES) newest.poll();
                }
            }
            List<Map.Entry<File, Map<String, Object>>> ordered = new ArrayList<>(newest); ordered.sort((a, b) -> order.compare(a.getKey(), b.getKey()));
            for (Map.Entry<File, Map<String, Object>> old : ordered) { Map<String, Object> state = old.getValue(); states.putIfAbsent(ModFiles.string(state, "source"), state); }
        }
        boolean pruned = states.entrySet().removeIf(entry -> Files.notExists(Path.of(entry.getKey()), LinkOption.NOFOLLOW_LINKS));
        if (upgrade || pruned) writeAdoptions(states);
        if (upgrade) { ModFiles.delete(legacy); ModFiles.syncDir(root); }
        return states;
    }
    private void writeAdoptions(Map<String, Map<String, Object>> states) throws IOException {
        // Account for UTF-8/JSON escaping too: unusually long source paths must not grow the file.
        int bytes = 0; Map<String, Integer> sizes = new HashMap<>();
        for (Map.Entry<String, Map<String, Object>> entry : states.entrySet()) {
            int size = ModFiles.json(entry.getValue()).getBytes(StandardCharsets.UTF_8).length + 1; sizes.put(entry.getKey(), size); bytes += size;
        }
        Iterator<String> oldest = states.keySet().iterator();
        while (states.size() > MAX_ADOPTED_SOURCES || bytes + 32 > ModFiles.JSON_LIMIT) { String source = oldest.next(); bytes -= sizes.get(source); oldest.remove(); }
        ModFiles.atomic(adoptionFile(), ModFiles.json(ModFiles.map("schema", 1L, "records", new ArrayList<>(states.values()))));
    }
    private void recordAdoptions(List<Object> records, List<Object> installs) {
        try { recordAdoptionsChecked(records, installs); }
        catch (IOException invalid) { advisoryFailure(invalid); }
    }
    private void recordAdoptionsChecked(List<Object> records, List<Object> installs) throws IOException {
        Map<String, Map<String, Object>> states = null; Set<String> recorded = new HashSet<>(); boolean changed = false;
        for (Object value : records) {
            if (!installs.contains(ModFiles.object(value).get("id"))) continue;
            Object adoption = ModFiles.object(ModFiles.object(value).get("source")).get("adoption");
            if (adoption == null) continue;
            Map<String, Object> state = adoptionState(adoption); String source = sourcePath(state);
            if (!recorded.add(source)) continue;
            if (states == null) states = adoptedSources();
            if (advisoryUnavailable) return; // Never replace unreadable advisory history with an empty snapshot.
            Map<String, Object> previous = states.get(source);
            if (previous == null || !ModFiles.json(previous).equals(ModFiles.json(state))) { states.remove(source); states.put(source, state); changed = true; }
        }
        if (changed) writeAdoptions(states);
    }
    private File committedFile() throws IOException { return ModFiles.child(privateDir, "mods/committed-catalog.json"); }
    private static final class Ownership {
        final Set<String> ids; final String pending;
        Ownership(Set<String> ids, String pending) { this.ids = ids; this.pending = pending; }
    }
    private Ownership committedCatalog() {
        Set<String> ids = new LinkedHashSet<>();
        try {
            File file = committedFile(); if (!file.exists()) return new Ownership(ids, null);
            Map<String, Object> data = ModFiles.read(file);
            if (ModFiles.number(data, "schema") != 1) throw new ModFiles.Invalid("metadata", "Unknown private catalog schema");
            // One bounded authority record for the selected store. A different store has no inherited authority.
            if (!game.getCanonicalPath().equals(ModFiles.string(data, "gameDir"))) return new Ownership(ids, null);
            List<Object> saved = ModFiles.list(data.get("ids"));
            if (saved.size() > 256) throw new ModFiles.Invalid("metadata", "Private catalog exceeds 256 IDs");
            for (Object value : saved) {
                if (!(value instanceof String)) throw new ModFiles.Invalid("metadata", "Invalid private catalog ID");
                String id = (String) value; ModFiles.id(id); ids.add(id);
            }
            Object pending = data.get("pending");
            if (pending != null) { if (!(pending instanceof String)) throw new ModFiles.Invalid("metadata", "Invalid private commit"); digest((String) pending); }
            return new Ownership(ids, (String) pending);
        } catch (IOException invalid) { advisoryFailure(invalid); return new Ownership(new LinkedHashSet<>(), null); }
    }
    private void writeCommittedIds(Set<String> ids, String pending) throws IOException {
        if (ids.size() > 256) throw new ModFiles.Invalid("too_many", "Private catalog exceeds 256 IDs");
        Map<String, Object> data = ModFiles.map("schema", 1L, "gameDir", game.getCanonicalPath(), "ids", new ArrayList<>(ids));
        if (pending != null) data.put("pending", pending);
        ModFiles.atomic(committedFile(), ModFiles.json(data));
    }
    private void stageCommittedIds(Map<String, Object> journal) throws IOException {
        writeCommittedIds(committedCatalog().ids, ModFiles.sha(ModFiles.json(journal)));
    }
    private void clearPendingCommit() throws IOException {
        Ownership owned = committedCatalog(); if (owned.pending != null) writeCommittedIds(owned.ids, null);
    }
    private void recordCommittedIds(Map<String, Object> journal, List<Object> deletes) throws IOException {
        Ownership owned = committedCatalog();
        boolean authorized = ModFiles.sha(ModFiles.json(journal)).equals(owned.pending);
        if (!authorized && deletes.isEmpty()) return;
        owned.ids.removeIf(id -> !Files.isDirectory(new File(root, id).toPath(), LinkOption.NOFOLLOW_LINKS));
        for (Object value : deletes) owned.ids.remove(ModFiles.string(ModFiles.object(value), "folder"));
        // Game-folder records are user-placeable. Only our private pending intent authorizes additions.
        if (authorized) for (Object value : ModFiles.list(journal.get("records"))) owned.ids.add(ModFiles.string(ModFiles.object(value), "id"));
        writeCommittedIds(owned.ids, null);
    }
    /** A complete committed journal is the roll-forward decision, including multi-mod installs/reorders. */
    void transaction(List<Mod> changed, List<String> installs) throws IOException {
        ModFiles.mkdir(root); List<Object> records = new ArrayList<>();
        for (Mod mod : changed) { validate(mod, false); records.add(mod.data); }
        commitJournal(records, installs, Collections.emptyList());
    }
    private void validateJournal(Map<String, Object> journal) throws IOException {
        Set<String> installs = new HashSet<>(), records = new HashSet<>(), removed = new HashSet<>();
        for (Object value : ModFiles.list(journal.get("installs"))) {
            if (!(value instanceof String)) throw new ModFiles.Invalid("journal_endpoint", "Invalid install ID");
            String id = (String) value; ModFiles.id(id);
            if (!installs.add(id)) throw new ModFiles.Invalid("journal_endpoint", "Duplicate install: " + id);
            File incoming = ModFiles.entry(root, ".installing-" + id), target = ModFiles.entry(root, id), old = ModFiles.entry(root, ".old-" + id);
            if (Files.exists(incoming.toPath(), LinkOption.NOFOLLOW_LINKS) && Files.exists(target.toPath(), LinkOption.NOFOLLOW_LINKS) && Files.exists(old.toPath(), LinkOption.NOFOLLOW_LINKS))
                throw new ModFiles.Invalid("journal_endpoint", "Install " + id + ": incoming, installed and backup folders all exist");
            if (Files.exists(incoming.toPath(), LinkOption.NOFOLLOW_LINKS) && !Files.isDirectory(incoming.toPath(), LinkOption.NOFOLLOW_LINKS)
                    || Files.exists(target.toPath(), LinkOption.NOFOLLOW_LINKS) && !Files.isDirectory(target.toPath(), LinkOption.NOFOLLOW_LINKS))
                throw new ModFiles.Invalid("journal_endpoint", "Install " + id + ": expected a real directory");
            if (!Files.isDirectory(incoming.toPath(), LinkOption.NOFOLLOW_LINKS) && !Files.isDirectory(target.toPath(), LinkOption.NOFOLLOW_LINKS))
                throw new ModFiles.Invalid("journal_endpoint", "Install " + id + ": staged and installed folders are both missing");
        }
        for (Object value : ModFiles.list(journal.get("records"))) {
            Mod mod = new Mod(ModFiles.object(value)); validate(mod, false);
            if (!records.add(mod.id)) throw new ModFiles.Invalid("journal_endpoint", "Duplicate catalog record: " + mod.id);
            File dir = ModFiles.entry(root, mod.id);
            if (Files.exists(dir.toPath(), LinkOption.NOFOLLOW_LINKS) && !Files.isDirectory(dir.toPath(), LinkOption.NOFOLLOW_LINKS)
                    || !Files.isDirectory(dir.toPath(), LinkOption.NOFOLLOW_LINKS) && !installs.contains(mod.id))
                throw new ModFiles.Invalid("journal_endpoint", "Write metadata " + mod.id + ": installed folder is missing or linked");
        }
        for (Object value : ModFiles.list(journal.getOrDefault("deletes", Collections.emptyList()))) {
            Map<String, Object> row = ModFiles.object(value); String folder = ModFiles.string(row, "folder"), name = ModFiles.string(row, "tombstone");
            File from = ModFiles.entry(root, folder), tombstone = ModFiles.entry(root, name);
            if (folder.startsWith(".") || !name.matches("\\.deleting-[a-f0-9-]{36}") || !removed.add(folder) || installs.contains(folder) || records.contains(folder))
                throw new ModFiles.Invalid("journal_endpoint", "Invalid or overlapping deletion: " + folder);
            if (folder.matches("[a-z0-9-]{1,40}")) ModFiles.entry(root, ".old-" + folder);
            if (Files.exists(from.toPath(), LinkOption.NOFOLLOW_LINKS) && Files.exists(tombstone.toPath(), LinkOption.NOFOLLOW_LINKS))
                throw new ModFiles.Invalid("journal_endpoint", "Delete " + folder + ": source and tombstone both exist");
        }
    }
    private void commitJournal(List<Object> records, List<String> installs, List<Object> deletes) throws IOException {
        Map<String, Object> journal = ModFiles.map("schema", 1L, "committed", false, "records", records, "installs", installs, "deletes", deletes);
        validateJournal(journal);
        if (Files.exists(new File(root, ".transaction.json").toPath(), LinkOption.NOFOLLOW_LINKS)) throw new Recovery("Finish or discard the previous change before making another", null);
        File file = new File(root, ".transaction.json"); ModFiles.atomic(file, ModFiles.json(journal));
        journal.put("committed", true); stageCommittedIds(journal);
        ModFiles.atomic(file, ModFiles.json(journal)); finishJournal(journal);
    }
    private void finishJournal(Map<String, Object> journal) throws IOException {
        validateJournal(journal);
        List<Object> deletes = ModFiles.list(journal.getOrDefault("deletes", Collections.emptyList()));
        for (Object value : deletes) {
            Map<String, Object> row = ModFiles.object(value); String folder = ModFiles.path(ModFiles.string(row, "folder")), name = ModFiles.string(row, "tombstone");
            if (folder.contains("/") || !name.matches("\\.deleting-[a-f0-9-]{36}")) throw new ModFiles.Invalid("metadata", "Invalid catalog deletion");
            if (folder.matches("[a-z0-9-]{1,40}")) retireBackup(folder);
            File from = ModFiles.entry(root, folder), tombstone = ModFiles.entry(root, name);
            if (!Files.exists(tombstone.toPath(), LinkOption.NOFOLLOW_LINKS) && Files.exists(from.toPath(), LinkOption.NOFOLLOW_LINKS)) ModFiles.move(from, tombstone);
        }
        for (Object value : ModFiles.list(journal.get("installs"))) {
            String id = (String) value; ModFiles.id(id); File incoming = new File(root, ".installing-" + id), target = new File(root, id);
            File old = new File(root, ".old-" + id);
            if (incoming.isDirectory()) {
                if (target.exists() && !old.exists()) ModFiles.move(target, old);
                if (!target.exists()) ModFiles.move(incoming, target);
            }
            if (!Files.isDirectory(target.toPath(), LinkOption.NOFOLLOW_LINKS)) throw new ModFiles.Invalid("journal_endpoint", "Install " + id + ": committed folder is missing");
        }
        for (Object value : ModFiles.list(journal.get("records"))) { Mod mod = new Mod(ModFiles.object(value)); File dir = ModFiles.child(root, mod.id); if (!Files.isDirectory(dir.toPath(), LinkOption.NOFOLLOW_LINKS)) throw new ModFiles.Invalid("journal_endpoint", "Write metadata " + mod.id + ": committed folder is missing"); ModFiles.atomic(new File(dir, "mod.json"), ModFiles.json(mod.data)); }
        // Replayable with the committed journal, before its removal, without ever reopening the original.
        recordAdoptions(ModFiles.list(journal.get("records")), ModFiles.list(journal.get("installs")));
        recordCommittedIds(journal, deletes);
        for (Object value : ModFiles.list(journal.get("installs"))) retireBackup((String) value);
        Files.deleteIfExists(new File(root, "active.txt").toPath()); Files.delete(new File(root, ".transaction.json").toPath()); ModFiles.syncDir(root);
        for (Object value : deletes) try { ModFiles.delete(ModFiles.entry(root, ModFiles.string(ModFiles.object(value), "tombstone"))); }
        catch (IOException pendingCleanup) { /* The durable delete remains cleanup-only. */ }
    }
    /** A committed replacement's previous payload can only be cleaned up, never restored. */
    private void retireBackup(String id) throws IOException {
        File old = new File(root, ".old-" + id);
        if (!Files.exists(old.toPath(), LinkOption.NOFOLLOW_LINKS)) return;
        File cleanup = new File(root, ".deleting-" + ModFiles.newId()); ModFiles.move(old, cleanup);
        try { ModFiles.delete(cleanup); } catch (IOException pendingCleanup) { /* Recovery retries cleanup-only bytes. */ }
    }
    void recover() throws IOException {
        advisoryUnavailable = false;
        File journal = new File(root, ".transaction.json"); Map<String, Object> pending = null;
        boolean migration = Files.exists(migrationJournal().toPath(), LinkOption.NOFOLLOW_LINKS);
        try {
            finishRawDiscards((p, b, f, d) -> {});
            if (Files.exists(journal.toPath(), LinkOption.NOFOLLOW_LINKS)) {
                pending = readJournal(journal);
                if ("discarding".equals(pending.get("state"))) finishDiscard(pending, (p, b, f, d) -> {});
            }
            recoverMigration(); if (!root.exists()) return;
            if (Files.exists(journal.toPath(), LinkOption.NOFOLLOW_LINKS)) {
                if (migration || pending == null) pending = readJournal(journal);
                if ("discarding".equals(pending.get("state"))) finishDiscard(pending, (p, b, f, d) -> {});
                else if (Boolean.TRUE.equals(pending.get("committed"))) finishJournal(pending);
                else { clearPendingCommit(); Files.delete(journal.toPath()); ModFiles.syncDir(root); }
            } else clearPendingCommit();
        } catch (IOException failed) {
            GameLock.logger.log("Mods: unfinished catalog change retained: " + failed.getMessage());
            throw new Recovery(failed.getMessage(), failed);
        }
        if (Files.exists(journal.toPath(), LinkOption.NOFOLLOW_LINKS)) throw new Recovery("Catalog journal is still pending", null);
        // No orphan cleanup is allowed until every active catalog/migration decision is resolved.
        ModFiles.reclaimTemps(root.getParentFile()); ModFiles.reclaimTemps(root);
        File[] children = root.listFiles(); if (children == null) throw new IOException("Cannot recover mod storage");
        for (File child : children) if (child.getName().startsWith(".old-")) {
            String id = child.getName().substring(5); ModFiles.id(id); File target = new File(root, id);
            if (!target.exists()) ModFiles.move(child, target); else try { ModFiles.delete(child); } catch (IOException pendingCleanup) { /* The committed replacement remains authoritative; retain cleanup bytes. */ }
        }
        for (File child : children) if (child.getName().startsWith(".installing-") || child.getName().startsWith(".deleting-")) { try { ModFiles.delete(child); } catch (IOException cleanup) { if (child.getName().startsWith(".installing-")) throw cleanup; } }
        List<Mod> catalog = load();
        Set<String> sources = new HashSet<>(adoptedSources().keySet());
        for (Mod mod : catalog) { String source = adoptedSource(mod); if (source != null) sources.add(source); }
        Set<String> owned = committedCatalog().ids;
        if (advisoryUnavailable) return; // Unknown source exclusions never authorize installed-directory cleanup.
        // Neither mod.json presence nor an ID-shaped name grants ownership. Both committed
        // metadata records must agree, and retained source provenance always takes priority.
        for (Mod mod : catalog) if (mod.error.isEmpty() && !mod.recoveryQuarantined && owned.contains(mod.id)) {
            File dir = ModFiles.child(root, mod.id);
            if (!sources.contains(dir.getCanonicalPath()) && committedInventory(mod, dir)) ModFiles.reclaimTemps(dir);
        }
    }
    private static boolean committedInventory(Mod mod, File dir) {
        try {
            return ModFiles.read(ModFiles.child(dir, "inventory.json")).equals(ModFiles.map("schema", 1L,
                    "romfsRoots", mod.data.get("romfsRoots"), "patches", mod.data.get("patches"),
                    "files", mod.data.get("fileCount"), "bytes", mod.data.get("sizeBytes")));
        } catch (IOException invalid) { return false; /* Missing/malformed inventory cannot authorize deletion. */ }
    }
    void save(List<Mod> all) throws IOException {
        List<Mod> changed = new ArrayList<>();
        for (int i = 0; i < all.size(); i++) {
            Mod mod = all.get(i); if (!mod.error.isEmpty()) continue; Mod draft = mod.copy(); draft.data.put("order", (long) i);
            Map<String, Object> current = ModFiles.read(ModFiles.child(root, mod.id + "/mod.json"));
            if (ModFiles.json(current).equals(ModFiles.json(draft.data))) continue;
            draft.data.put("revision", ModFiles.number(current, "revision") + 1); validate(draft, draft.enabled()); changed.add(draft);
        }
        if (!changed.isEmpty()) transaction(changed, Collections.emptyList());
    }
    boolean delete(Mod mod) throws IOException {
        String folder = mod.error.isEmpty() ? mod.id : ModFiles.string(mod.data, "quarantinedFolder"); ModFiles.path(folder); if (folder.contains("/")) throw new IOException("Invalid quarantine folder");
        File tombstone = new File(root, ".deleting-" + ModFiles.newId());
        commitJournal(Collections.emptyList(), Collections.emptyList(), List.of(ModFiles.map("folder", folder, "tombstone", tombstone.getName())));
        return !Files.exists(tombstone.toPath(), LinkOption.NOFOLLOW_LINKS);
    }
    private File quarantineFile() throws IOException { return ModFiles.child(privateDir, "mods/quarantined-ids.json"); }
    private Set<String> quarantinedIds() throws IOException {
        Set<String> ids = new LinkedHashSet<>(); File file = quarantineFile(); if (!file.exists()) return ids;
        Map<String, Object> data = ModFiles.read(file);
        if (ModFiles.number(data, "schema") != 1) throw new ModFiles.Invalid("metadata", "Unknown discarded-change quarantine");
        for (Object value : ModFiles.list(data.get("ids"))) {
            if (!(value instanceof String)) throw new ModFiles.Invalid("metadata", "Invalid quarantined ID");
            ModFiles.id((String) value); ids.add((String) value);
        }
        return ids;
    }
    private void writeQuarantinedIds(Set<String> ids) throws IOException {
        File file = quarantineFile();
        if (ids.isEmpty()) { if (Files.deleteIfExists(file.toPath())) ModFiles.syncDir(file.getParentFile()); }
        else ModFiles.atomic(file, ModFiles.json(ModFiles.map("schema", 1L, "ids", new ArrayList<>(ids))));
    }
    void discardRecovery(ModFiles.Progress progress) throws IOException {
        if (finishRawDiscards(progress)) return;
        File journal = new File(root, ".transaction.json"); Map<String, Object> state = null;
        try { if (Files.exists(journal.toPath(), LinkOption.NOFOLLOW_LINKS)) state = readJournal(journal); }
        catch (IOException invalid) { discardRawJournal(journal, progress); return; }
        if (state != null && "discarding".equals(state.get("state"))) { finishDiscard(state, progress); return; }
        Set<String> affected = new LinkedHashSet<>(); boolean known = state != null;
        if (state != null) for (String key : List.of("records", "installs", "deletes")) {
            Object values = state.getOrDefault(key, Collections.emptyList()); if (!(values instanceof List)) { known = false; continue; }
            for (Object value : (List<?>) values) {
                Object id = value instanceof Map ? ((Map<?, ?>) value).get(key.equals("deletes") ? "folder" : "id") : value;
                if (id instanceof String && ((String) id).matches("[a-z0-9-]{1,40}")) affected.add((String) id);
                else if (key.equals("deletes") && id instanceof String) {
                    try { ModFiles.entry(root, (String) id); affected.add(safeId((String) id)); } catch (ModFiles.Invalid invalid) { known = false; }
                } else known = false;
            }
        }
        if (!known) {
            for (Mod mod : readCatalog()) affected.add(mod.id);
            try (DirectoryStream<Path> entries = Files.newDirectoryStream(root.toPath())) {
                for (Path entry : entries) {
                    String name = entry.getFileName().toString();
                    for (String prefix : List.of(".old-", ".installing-")) if (name.startsWith(prefix) && name.substring(prefix.length()).matches("[a-z0-9-]{1,40}")) affected.add(name.substring(prefix.length()));
                }
            }
        }
        String area = "discarded-" + ModFiles.newId(); List<Object> moves = new ArrayList<>();
        Set<String> sources = new HashSet<>(), destinations = new HashSet<>();
        for (String id : affected) {
            preserve(moves, sources, destinations, area, ModFiles.entry(root, ".old-" + id), id);
            preserve(moves, sources, destinations, area, ModFiles.entry(root, ".installing-" + id), null);
        }
        if (state != null && state.get("deletes") instanceof List) for (Object value : (List<?>) state.get("deletes")) {
            if (!(value instanceof Map)) continue;
            Map<String, Object> row = ModFiles.object(value); Object folder = row.get("folder"), name = row.get("tombstone");
            if (!(folder instanceof String) || !(name instanceof String) || !((String) name).matches("\\.deleting-[a-f0-9-]{36}")) continue;
            try { ModFiles.entry(root, (String) folder); }
            catch (ModFiles.Invalid invalid) { continue; }
            preserve(moves, sources, destinations, area, ModFiles.entry(root, (String) name), (String) folder);
        }
        if (!known) try (DirectoryStream<Path> entries = Files.newDirectoryStream(root.toPath())) {
            for (Path entry : entries) {
                String name = entry.getFileName().toString();
                if (name.startsWith(".old-") || name.startsWith(".installing-") || name.startsWith(".deleting-")) preserve(moves, sources, destinations, area, entry.toFile(), null);
            }
        }
        Object original = null;
        if (Files.isSymbolicLink(journal.toPath())) original = ModFiles.map("link", Files.readSymbolicLink(journal.toPath()).toString());
        else if (journal.exists()) {
            try { original = ModFiles.text(journal, ModFiles.JSON_LIMIT); }
            catch (IOException invalid) { discardRawJournal(journal, progress); return; }
        }
        Map<String, Object> plan = ModFiles.map("schema", 1L, "state", "discarding", "committed", true,
                "quarantine", new ArrayList<>(affected), "preserve", moves, "archive", area + "/journal.json", "original", original);
        validateDiscard(plan);
        byte[] bytes = ModFiles.json(plan).getBytes(StandardCharsets.UTF_8);
        if (bytes.length > DISCARD_JOURNAL_LIMIT) throw new ModFiles.Invalid("metadata", "Discard journal exceeds 8 MiB");
        ModFiles.atomic(journal, out -> out.write(bytes));
        progress.update("Discarding unfinished change", 0, 0, "Journal saved");
        finishDiscard(plan, progress);
    }
    private void discardRawJournal(File journal, ModFiles.Progress progress) throws IOException {
        File area = ModFiles.child(root.getParentFile(), "discarded-" + ModFiles.newId()); ModFiles.mkdir(area);
        // Rename the unreadable decision itself first: decoding or rewriting it could lose its bytes.
        ModFiles.move(journal, ModFiles.entry(area, "journal.raw-pending"));
        progress.update("Discarding unfinished change", 0, 0, "Unreadable journal retained");
        finishRawDiscard(area, progress);
    }
    private boolean finishRawDiscards(ModFiles.Progress progress) throws IOException {
        File parent = root.getParentFile(); if (!parent.exists()) return false;
        boolean resumed = false;
        try (DirectoryStream<Path> entries = Files.newDirectoryStream(parent.toPath())) {
            for (Path entry : entries) if (entry.getFileName().toString().matches("discarded-[a-f0-9-]{36}")
                    && Files.isDirectory(entry, LinkOption.NOFOLLOW_LINKS)) {
                File area = ModFiles.child(parent, entry.getFileName().toString());
                if (Files.exists(ModFiles.entry(area, "journal.raw-pending").toPath(), LinkOption.NOFOLLOW_LINKS)) {
                    finishRawDiscard(area, progress); resumed = true;
                }
            }
        }
        return resumed;
    }
    private static boolean inFlightEntry(String name) {
        return name.startsWith(".old-") || name.startsWith(".installing-") || name.startsWith(".deleting-");
    }
    private void finishRawDiscard(File area, ModFiles.Progress progress) throws IOException {
        Set<String> blocked = quarantinedIds(); blocked.addAll(committedCatalog().ids);
        for (Mod mod : readCatalog()) blocked.add(mod.id);
        try (DirectoryStream<Path> entries = Files.newDirectoryStream(root.toPath())) {
            for (Path entry : entries) {
                String name = entry.getFileName().toString();
                for (String prefix : List.of(".old-", ".installing-")) if (name.startsWith(prefix) && name.substring(prefix.length()).matches("[a-z0-9-]{1,40}")) blocked.add(name.substring(prefix.length()));
            }
        }
        writeQuarantinedIds(blocked);
        progress.update("Discarding unfinished change", 0, 0, "Quarantine saved");
        // Without a readable rename list every in-flight entry must be kept, never orphan-cleaned.
        // The pending raw journal remains the durable retry marker until every rename has finished.
        int count = 0;
        try (DirectoryStream<Path> entries = Files.newDirectoryStream(root.toPath())) {
            for (Path entry : entries) {
                String name = entry.getFileName().toString(); if (!inFlightEntry(name)) continue;
                File from = ModFiles.entry(root, name), to = ModFiles.entry(area, name);
                if (Files.exists(to.toPath(), LinkOption.NOFOLLOW_LINKS)) throw new ModFiles.Invalid("journal_endpoint", "Preservation source and destination both exist: " + name);
                ModFiles.move(from, to);
                progress.update("Discarding unfinished change", 0, ++count, "Preserved v143/" + name);
            }
        }
        clearPendingCommit();
        progress.update("Discarding unfinished change", 0, count, "Pending commit cleared");
        Files.deleteIfExists(new File(root, "active.txt").toPath()); ModFiles.syncDir(root);
        progress.update("Discarding unfinished change", 0, count, "Active plan retired");
        File archive = ModFiles.entry(area, "journal.raw");
        if (Files.exists(archive.toPath(), LinkOption.NOFOLLOW_LINKS)) throw new ModFiles.Invalid("journal_endpoint", "Discard journal archive already exists");
        ModFiles.move(ModFiles.entry(area, "journal.raw-pending"), archive);
        progress.update("Discarding unfinished change", 0, count, "Journal archived");
    }
    private void preserve(List<Object> moves, Set<String> sources, Set<String> destinations, String area, File from, String restore) throws IOException {
        String source = "v143/" + from.getName();
        if (!Files.exists(from.toPath(), LinkOption.NOFOLLOW_LINKS) || !sources.add(source)) return;
        String target = area + "/" + from.getName();
        if (restore != null && !restore.startsWith(".") && !List.of("active.txt", "romfs", "exefs").contains(restore)
                && !Files.exists(ModFiles.entry(root, restore).toPath(), LinkOption.NOFOLLOW_LINKS) && destinations.add("v143/" + restore)) target = "v143/" + restore;
        else destinations.add(target);
        moves.add(ModFiles.map("from", source, "to", target));
    }
    private void validateDiscard(Map<String, Object> plan) throws IOException {
        if (ModFiles.number(plan, "schema") != 1 || !"discarding".equals(plan.get("state"))) throw new ModFiles.Invalid("metadata", "Invalid discard state");
        String archive = ModFiles.path(ModFiles.string(plan, "archive"));
        String[] archiveParts = archive.split("/", -1);
        if (archiveParts.length != 2 || !archiveParts[0].matches("discarded-[a-f0-9-]{36}") || !archiveParts[1].equals("journal.json")) throw new ModFiles.Invalid("journal_endpoint", "Invalid discard archive");
        File area = ModFiles.child(root.getParentFile(), archiveParts[0]);
        if (Files.exists(area.toPath(), LinkOption.NOFOLLOW_LINKS) && !Files.isDirectory(area.toPath(), LinkOption.NOFOLLOW_LINKS)) throw new ModFiles.Invalid("journal_endpoint", "Discard archive is not a directory");
        Set<String> blocked = new HashSet<>(), sources = new HashSet<>(), destinations = new HashSet<>();
        for (Object value : ModFiles.list(plan.get("quarantine"))) {
            if (!(value instanceof String)) throw new ModFiles.Invalid("metadata", "Invalid discarded ID");
            ModFiles.id((String) value); blocked.add((String) value);
        }
        for (Object value : ModFiles.list(plan.get("preserve"))) {
            Map<String, Object> row = ModFiles.object(value);
            String from = ModFiles.path(ModFiles.string(row, "from")), to = ModFiles.path(ModFiles.string(row, "to"));
            String[] source = from.split("/", -1), target = to.split("/", -1);
            if (source.length != 2 || !source[0].equals("v143") || !(source[1].startsWith(".old-") || source[1].startsWith(".installing-") || source[1].startsWith(".deleting-"))
                    || target.length != 2 || !(target[0].equals(archiveParts[0]) || target[0].equals("v143") && !target[1].startsWith(".") && !List.of("active.txt", "romfs", "exefs").contains(target[1]) && blocked.contains(safeId(target[1])))
                    || to.equals(archive) || !sources.add(from) || !destinations.add(to)) throw new ModFiles.Invalid("journal_endpoint", "Invalid preservation rename");
            ModFiles.entry(root, source[1]); ModFiles.entry(root, target[1]);
        }
    }
    private File preservationEntry(String relative) throws IOException {
        int slash = relative.indexOf('/');
        File parent = ModFiles.child(root.getParentFile(), relative.substring(0, slash));
        return ModFiles.entry(parent, relative.substring(slash + 1));
    }
    private void finishDiscard(Map<String, Object> plan, ModFiles.Progress progress) throws IOException {
        validateDiscard(plan);
        String archivePath = ModFiles.string(plan, "archive"), area = archivePath.substring(0, archivePath.indexOf('/'));
        ModFiles.mkdir(ModFiles.child(root.getParentFile(), area));
        progress.update("Discarding unfinished change", 0, 0, "Preservation folder ready");
        Set<String> blocked = quarantinedIds();
        for (Object id : ModFiles.list(plan.get("quarantine"))) blocked.add((String) id);
        writeQuarantinedIds(blocked);
        progress.update("Discarding unfinished change", 0, 0, "Quarantine saved");
        int count = 0;
        for (Object value : ModFiles.list(plan.get("preserve"))) {
            Map<String, Object> row = ModFiles.object(value); String source = ModFiles.string(row, "from");
            File from = preservationEntry(source), to = preservationEntry(ModFiles.string(row, "to"));
            if (Files.exists(from.toPath(), LinkOption.NOFOLLOW_LINKS)) {
                if (Files.exists(to.toPath(), LinkOption.NOFOLLOW_LINKS)) throw new ModFiles.Invalid("journal_endpoint", "Preservation source and destination both exist: " + source);
                ModFiles.move(from, to);
            } else {
                if (!Files.exists(to.toPath(), LinkOption.NOFOLLOW_LINKS)) throw new ModFiles.Invalid("journal_endpoint", "Preserved entry is missing: " + source);
                ModFiles.syncDir(from.getParentFile()); ModFiles.syncDir(to.getParentFile());
            }
            progress.update("Discarding unfinished change", 0, ++count, "Preserved " + source);
        }
        clearPendingCommit();
        progress.update("Discarding unfinished change", 0, count, "Pending commit cleared");
        Files.deleteIfExists(new File(root, "active.txt").toPath()); ModFiles.syncDir(root);
        progress.update("Discarding unfinished change", 0, count, "Active plan retired");
        File archive = preservationEntry(archivePath);
        if (Files.exists(archive.toPath(), LinkOption.NOFOLLOW_LINKS)) throw new ModFiles.Invalid("journal_endpoint", "Discard journal archive already exists");
        ModFiles.move(new File(root, ".transaction.json"), archive);
        progress.update("Discarding unfinished change", 0, count, "Journal archived");
    }
    void revalidate(String id, ModFiles.Cancel cancel, ModFiles.Progress progress) throws IOException {
        Mod mod = null; for (Mod candidate : load()) if (candidate.id.equals(id)) mod = candidate;
        if (mod == null || !mod.error.isEmpty()) throw new ModFiles.Invalid("metadata", "Replace or delete this mod; its metadata is incomplete");
        validate(mod, false); File dir = ModFiles.child(root, id);
        if (!committedInventory(mod, dir)) throw new ModFiles.Invalid("inventory", "Installed metadata and inventory differ; replace or delete this mod");
        for (Object value : ModFiles.list(mod.data.get("romfsRoots"))) {
            Map<String, Object> row = ModFiles.object(value); File payload = ModFiles.child(dir, ModFiles.string(row, "path")), manifest = ModFiles.child(payload, "manifest.tsv");
            if (!ModFiles.sha(manifest, cancel).equals(ModFiles.string(row, "sha256"))) throw new ModFiles.Invalid("manifest", manifest.toString());
            long bytes = 0, count = 0; Set<String> paths = new HashSet<>();
            try (BufferedReader in = new BufferedReader(new InputStreamReader(Files.newInputStream(manifest.toPath(), LinkOption.NOFOLLOW_LINKS), StandardCharsets.UTF_8))) {
                for (String line; (line = ModPackage.line(in)) != null;) {
                    cancel.check(); if (line.isEmpty() || line.startsWith("#")) continue; String[] fields = line.split("\t", -1);
                    if (fields.length != 4 || !paths.add(ModFiles.path(fields[0]))) throw new ModFiles.Invalid("manifest", "Invalid or duplicate installed file");
                    File file = ModFiles.child(payload, fields[0]); long size;
                    try { size = Long.parseLong(fields[1]); } catch (NumberFormatException invalid) { throw new ModFiles.Invalid("manifest", "Invalid installed file size"); }
                    if (!Files.isRegularFile(file.toPath(), LinkOption.NOFOLLOW_LINKS) || file.length() != size || !ModFiles.sha(file, cancel).equalsIgnoreCase(fields[2])) throw new ModFiles.Invalid("manifest", fields[0] + " changed; replace or delete this mod");
                    bytes += size; count++; progress.update("Revalidating discarded change", bytes, (int) count, fields[0]);
                }
            }
            if (count != ModFiles.number(row, "files") || bytes != ModFiles.number(row, "bytes")) throw new ModFiles.Invalid("inventory", "Installed root totals differ");
        }
        for (Object value : mod.patches()) {
            Map<String, Object> patch = ModFiles.object(value); File file = ModFiles.child(dir, ModFiles.string(patch, "path"));
            if (!Files.isRegularFile(file.toPath(), LinkOption.NOFOLLOW_LINKS) || !ModFiles.sha(file, cancel).equals(ModFiles.string(patch, "sha256"))) throw new ModFiles.Invalid("patch", "Installed patch changed; replace or delete this mod");
        }
        Mod trial = mod.copy(); trial.recoveryQuarantined = false;
        Map<String, Object> result = preflight(List.of(trial), false, cancel, progress);
        if (!Boolean.TRUE.equals(result.get("ok"))) throw new ModFiles.Invalid("preflight", diagnosticsSummary(result, List.of(trial)));
        Set<String> blocked = quarantinedIds(); blocked.remove(id); writeQuarantinedIds(blocked);
        Files.deleteIfExists(new File(root, "active.txt").toPath()); ModFiles.syncDir(root);
    }
    String plan(List<Mod> mods, boolean vanilla) throws IOException {
        StringBuilder body = new StringBuilder(); int roots = 0, files = 0; long patchBytes = 0, records = 0;
        if (!vanilla) {
            if (legacy()) throw new ModFiles.Invalid("legacy", "Review Existing manually installed mods before starting");
            if (mods.size() > 256) throw new ModFiles.Invalid("too_many", "At most 256 mods");
            for (Mod mod : mods) {
                if (mod.recoveryQuarantined) continue;
                if (!mod.error.isEmpty()) throw new ModFiles.Invalid("metadata", mod.name() + ": " + mod.error);
                if (!mod.enabled()) continue; validate(mod, true); Set<String> selected = new LinkedHashSet<>(mod.roots()); Set<Object> chosen = new HashSet<>(ModFiles.list(mod.data.get("chosenPatches"))); Set<Object> seen = new HashSet<>(); int usable = 0;
                for (String rootPath : selected) {
                    for (Object r : ModFiles.list(mod.data.get("romfsRoots"))) { Map<String, Object> row = ModFiles.object(r); String p = ModFiles.string(row, "path"); if (!p.equals(rootPath + "/romfs")) continue;
                        if (++roots > 1024 || (files += (int) ModFiles.number(row, "files")) > ModImport.MAX_FILES) throw new ModFiles.Invalid("too_many", "Launch exceeds 1024 roots / 200,000 files");
                        body.append("romfs\t").append(mod.id).append('\t').append(mod.id).append('/').append(p).append('\t').append(ModFiles.string(row, "sha256")).append('\n'); usable++;
                    }
                    for (Object p : mod.patches()) { Map<String, Object> row = ModFiles.object(p); String path = ModFiles.string(row, "path"); if (!path.startsWith(rootPath + "/exefs/") || !chosen.contains(path)) continue; seen.add(path);
                        if (!Boolean.TRUE.equals(row.get("matchesGame")) || !ModFiles.list(row.get("errors")).isEmpty()) throw new ModFiles.Invalid("patch", mod.name() + ": " + path + " is incompatible");
                        String format = ModFiles.string(row, "format"), bid = ModFiles.string(row, "buildId"); if (!Arrays.asList("ips", "ips32", "pchtxt").contains(format) || !bid.matches("[0-9a-fA-F]{64}")) throw new ModFiles.Invalid("patch", "Invalid patch identity");
                        patchBytes += ModFiles.number(row, "bytes"); records += ModFiles.number(row, "records"); if (patchBytes > 64L << 20 || records > 65536) throw new ModFiles.Invalid("patch_limit", "Selected set exceeds 64 MiB / 65,536 records");
                        body.append("patch\t").append(mod.id).append('\t').append(mod.id).append('/').append(path).append('\t').append(ModFiles.string(row, "sha256")).append('\t').append(format).append('\t').append(bid.toLowerCase(Locale.ROOT)).append('\n'); usable++;
                    }
                }
                // Choices can disable patches in an inactive root without erasing the saved preference.
                Set<Object> known = new HashSet<>(); for (Object p : mod.patches()) known.add(ModFiles.object(p).get("path")); if (!known.containsAll(chosen)) throw new ModFiles.Invalid("metadata", "Unknown selected patch");
                if (usable == 0) throw new ModFiles.Invalid("options_required", mod.name() + ": select compatible content in Options");
            }
        }
        StringBuilder identity = new StringBuilder(vanilla ? "vanilla\n" : "desired\n"); if (!vanilla) for (Mod mod : mods) identity.append(ModFiles.json(mod.data)).append('\n'); identity.append(body);
        String plan = "TOTKMODS1\t" + TITLE + "\t" + VERSION + "\t" + ModFiles.sha(identity.toString()) + "\n" + body;
        if (plan.getBytes(StandardCharsets.UTF_8).length > 1 << 20) throw new ModFiles.Invalid("too_big", "Launch plan exceeds 1 MiB"); return plan;
    }
    /** Draft checks never trigger safety preparation or publish desired state. */
    Map<String, Object> checkDraft(List<Mod> snapshot) throws IOException {
        ModFiles.mkdir(root); File candidate = new File(root, ".candidate.txt");
        try { ModFiles.atomic(candidate, plan(snapshot, false)); return nativeApi.preflight(game, candidate); }
        finally { Files.deleteIfExists(candidate.toPath()); }
    }
    static boolean needsSafety(Map<String, Object> result) throws IOException {
        for (Object error : ModFiles.list(result.get("errors"))) {
            String code = ModFiles.string(ModFiles.object(error), "code");
            if (code.equals("safety_missing") || code.equals("safety_stale")) return true;
        }
        return false;
    }
    Map<String, Object> preflight(List<Mod> mods, boolean vanilla, ModFiles.Cancel cancel, ModFiles.Progress progress) throws IOException {
        ModFiles.mkdir(root); File candidate = new File(root, ".candidate.txt");
        try { ModFiles.atomic(candidate, plan(mods, vanilla)); Map<String, Object> result = nativeApi.preflight(game, candidate);
            if (!vanilla && needsSafety(result)) { nativeApi.prepare(game, cancel, progress); cancel.check(); result = nativeApi.preflight(game, candidate); }
            return result;
        } finally { Files.deleteIfExists(candidate.toPath()); }
    }
    String publish(boolean vanilla, ModFiles.Cancel cancel, ModFiles.Progress progress) throws IOException {
        if (!vanilla) recover(); List<Mod> mods = vanilla ? Collections.emptyList() : load(); String text = plan(mods, vanilla);
        Map<String, Object> result = preflight(mods, vanilla, cancel, progress);
        if (!Boolean.TRUE.equals(result.get("ok"))) throw new ModFiles.Invalid("preflight", diagnosticsSummary(result, mods));
        cancel.check(); ModFiles.atomic(new File(root, "active.txt"), text); return text.split("\n", 2)[0].substring(text.split("\n", 2)[0].lastIndexOf('\t') + 1);
    }
    static Mod ownerMod(String source, List<Mod> mods) {
        for (Mod mod : mods) if (source.startsWith(mod.id) && (source.length() == mod.id.length() || source.charAt(mod.id.length()) == '/')) return mod;
        return null;
    }
    private static boolean managedSource(String source) {
        int slash = source.indexOf('/'), length = slash < 0 ? source.length() : slash;
        if (length == 0 || length > 40) return false;
        for (int i = 0; i < length; i++) { char c = source.charAt(i); if (!(c >= 'a' && c <= 'z') && !(c >= '0' && c <= '9') && c != '-') return false; }
        return slash < 0 || source.startsWith("/base/", slash) || source.startsWith("/options/", slash);
    }
    static String ownerLabel(String source, List<Mod> mods) throws IOException {
        if (source.isEmpty()) return "";
        Mod mod = ownerMod(source, mods);
        if (mod == null) return managedSource(source) ? "Unavailable mod" : source;
        if (source.equals(mod.id)) return mod.name();
        String relative = source.substring(mod.id.length() + 1);
        if (relative.equals("base") || relative.startsWith("base/")) return mod.name() + " (Common files)";
        for (Object g : mod.groups()) {
            Map<String, Object> group = ModFiles.object(g);
            for (Object o : ModFiles.list(group.get("options"))) {
                Map<String, Object> option = ModFiles.object(o); String root = ModFiles.string(option, "root");
                if (relative.startsWith(root) && (relative.length() == root.length() || relative.charAt(root.length()) == '/')) return mod.name() + " (" + group.get("name") + " / " + option.get("name") + ")";
            }
        }
        return mod.name();
    }
    private static String diagnosticFile(String file, List<Mod> mods) {
        if (ownerMod(file, mods) == null && !file.contains("/base/") && !file.contains("/options/")) return file;
        int exefs = file.indexOf("/exefs/"), romfs = file.indexOf("/romfs/");
        if (exefs >= 0) return file.substring(exefs + 7);
        if (romfs >= 0) return file.substring(romfs + 7);
        if (file.endsWith("/romfs")) return "Game files";
        int slash = file.indexOf('/'); return slash < 0 ? "" : file.substring(slash + 1);
    }
    static String diagnosticSource(Map<String, Object> issue) {
        Object source = issue.get("source");
        return String.valueOf(source == null || source.toString().isEmpty() ? issue.getOrDefault("modId", "") : source);
    }
    static String codeRange(long offset, long length) {
        return "main+0x" + Long.toHexString(offset).toUpperCase(Locale.ROOT) + " / " + length + " bytes";
    }
    static String diagnostic(Map<String, Object> issue, List<Mod> mods) throws IOException {
        String name = ownerLabel(diagnosticSource(issue), mods);
        StringBuilder text = new StringBuilder();
        if (!name.isEmpty()) text.append(name).append(": ");
        text.append(issue.getOrDefault("message", "Mod conflict"));
        Object file = issue.get("file"), owner = issue.get("owner");
        if (file != null && !file.toString().isEmpty()) text.append("\n").append(diagnosticFile(file.toString(), mods));
        if (owner != null && !owner.toString().isEmpty()) text.append("\n").append(ownerLabel(owner.toString(), mods));
        Object length = issue.get("length");
        if (length instanceof Number && ((Number) length).longValue() > 0) text.append("\n").append(codeRange(ModFiles.number(issue, "offset"), ((Number) length).longValue()));
        return text.toString();
    }
    static String diagnosticsSummary(Map<String, Object> result, List<Mod> mods) throws IOException {
        List<String> lines = new ArrayList<>();
        for (String kind : Arrays.asList("errors", "warnings")) {
            Object values = result.get(kind); if (!(values instanceof List)) continue;
            for (Object value : ModFiles.list(values)) lines.add((kind.equals("errors") ? "Blocked — " : "Note — ") + diagnostic(ModFiles.object(value), mods));
        }
        return lines.isEmpty() ? Boolean.TRUE.equals(result.get("ok")) ? "No mod conflicts for this launch." : "Mod validation did not accept this launch." : String.join("\n\n", lines);
    }
    List<String> cleanupPending() throws IOException {
        List<String> pending = new ArrayList<>(); if (!root.exists()) return pending;
        try (DirectoryStream<Path> entries = Files.newDirectoryStream(root.toPath())) {
            for (Path path : entries) { String name = path.getFileName().toString(); if (name.startsWith(".deleting-") || name.startsWith(".old-")) pending.add(name); }
        }
        pending.sort(ModFiles.UTF8); return pending;
    }
    boolean legacy() { return new File(root, "manifest.tsv").exists() || new File(root, "romfs").exists() || new File(root, "exefs").exists(); }
    private File migrationJournal() { return new File(game, "mods/.migration.json"); }
    private File migrationMoves() { return new File(game, "mods/.migration-moves.tsv"); }
    private boolean migrationMove(File from, File to, ModLocal.Node sourceNode) throws IOException {
        File parent = root.getParentFile().getAbsoluteFile();
        String source = parent.toPath().relativize(from.getAbsoluteFile().toPath()).toString(), target = parent.toPath().relativize(to.getAbsoluteFile().toPath()).toString();
        appendMigrationMove(source, target);
        File anchored = sourceNode == null ? from : new File(sourceNode.sourcePath);
        try { ModFiles.move(anchored, to); return true; }
        catch (AtomicMoveNotSupportedException unavailable) {
            if (Files.isDirectory(from.toPath(), LinkOption.NOFOLLOW_LINKS)) throw unavailable;
            // A copy is the exceptional path, never a hardlink alias. Force the bytes before any commit.
            if (sourceNode == null) Files.copy(anchored.toPath(), to.toPath(), LinkOption.NOFOLLOW_LINKS);
            else Files.copy(Path.of(sourceNode.path()), to.toPath());
            try (java.nio.channels.FileChannel channel = java.nio.channels.FileChannel.open(to.toPath(), StandardOpenOption.READ, LinkOption.NOFOLLOW_LINKS)) { channel.force(true); }
            ModFiles.syncDir(to.getParentFile()); return false;
        }
    }
    private void appendMigrationMove(String source, String target) throws IOException {
        ModFiles.path(source); ModFiles.path(target);
        java.nio.ByteBuffer bytes = java.nio.ByteBuffer.wrap((source + "\t" + target + "\n").getBytes(StandardCharsets.UTF_8));
        while (bytes.hasRemaining()) migrationLog.write(bytes);
        migrationLog.force(true);
    }
    private void restoreMigrationMove(byte[] reversed, int size) throws IOException {
        if (size == 0) return;
        for (int i = 0, j = size - 1; i < j; i++, j--) { byte b = reversed[i]; reversed[i] = reversed[j]; reversed[j] = b; }
        String[] fields = new String(reversed, 0, size, StandardCharsets.UTF_8).split("\t", -1);
        if (fields.length != 2) throw new IOException("Invalid migration move log");
        File from = ModFiles.child(root.getParentFile(), fields[0]), to = ModFiles.child(root.getParentFile(), fields[1]);
        if (!from.exists() && to.exists()) { ModFiles.mkdir(from.getParentFile()); ModFiles.move(to, from); }
    }
    private void rollbackMigrationMoves() throws IOException {
        File log = migrationMoves(); if (!log.exists()) return;
        try (RandomAccessFile in = new RandomAccessFile(log, "r")) {
            byte[] block = new byte[8192], line = new byte[8 * ModImport.MAX_PATH + 2]; int size = 0;
            long end = in.length(); boolean complete = end == 0;
            if (end > 0) { in.seek(end - 1); complete = in.read() == '\n'; }
            while (end > 0) {
                long start = Math.max(0, end - block.length); int length = (int) (end - start); in.seek(start); in.readFully(block, 0, length);
                for (int i = length - 1; i >= 0; i--) {
                    byte value = block[i];
                    // An unsynced, torn final intent never authorized a move.
                    if (!complete) { if (value == '\n') complete = true; continue; }
                    if (value == '\n') { restoreMigrationMove(line, size); size = 0; }
                    else { if (size == line.length) throw new IOException("Migration move path exceeds limits"); line[size++] = value; }
                }
                end = start;
            }
            if (complete) restoreMigrationMove(line, size);
        }
    }
    void migrate(ModFiles.Cancel cancel, ModFiles.Progress progress) throws IOException {
        if (!legacy()) return;
        // Resolve the already-selected game location's platform aliases before anchoring legacy source descriptors.
        // Untrusted descendants still go through component-wise no-follow traversal.
        File canonical = game.getCanonicalFile();
        if (!canonical.equals(game.getAbsoluteFile())) { new ModStore(canonical, privateDir, nativeApi).migrate(cancel, progress); return; }
        List<String> managed = new ArrayList<>(); for (Mod mod : load()) if (new File(root, mod.id + "/mod.json").isFile()) managed.add(mod.id);
        ModScan.Result scan = ModScan.scan(this, null, cancel);
        if (scan.more) throw new ModFiles.Invalid("too_many", "Review hand-placed folders before migrating legacy mods");
        List<String> loose = new ArrayList<>(); for (ModScan.Folder folder : scan.folders) if (folder.problem.isEmpty()) loose.add(folder.directory.getName());
        for (String source : adoptedSources().keySet()) {
            File dir = new File(source);
            if (root.equals(dir.getParentFile()) && dir.isDirectory() && !ModScan.managed(dir) && !loose.contains(dir.getName())) loose.add(dir.getName());
        }
        try (java.nio.channels.FileChannel log = java.nio.channels.FileChannel.open(migrationMoves().toPath(), StandardOpenOption.CREATE_NEW, StandardOpenOption.WRITE, LinkOption.NOFOLLOW_LINKS)) {
        migrationLog = log; ModFiles.syncDir(migrationMoves().getParentFile());
        String token = ModFiles.newId(); File backup = new File(root.getParentFile(), "v143.migrating-" + token);
        List<String> imported = new ArrayList<>();
        ModFiles.atomic(migrationJournal(), ModFiles.json(ModFiles.map("backup", backup.getName(), "committed", false, "managed", managed, "loose", loose)));
        ModFiles.move(root, backup);
        ModFiles.mkdir(root); for (String id : managed) ModFiles.move(new File(backup, id), new File(root, id));
        for (String name : loose) ModFiles.move(ModFiles.child(backup, name), ModFiles.child(root, name));
        try (ModImport.Session session = new ModImport.Session(root, "Existing manually installed mods", cancel, progress)) {
            // Recovery, rather than Session.close(), owns bytes removed from the legacy root.
            session.retained = true; session.mover = this::migrationMove;
            boolean flat = new File(backup, "manifest.tsv").exists();
            if (flat) {
                try (BufferedReader in = new BufferedReader(new FileReader(new File(backup, "manifest.tsv"), StandardCharsets.UTF_8))) {
                    for (String line; (line = ModPackage.line(in)) != null;) { if (line.isEmpty() || line.startsWith("#")) continue; String[] fields = line.split("\t", -1); if (fields.length != 4 || fields[0].startsWith("exefs/")) throw new IOException("Invalid legacy manifest path"); session.addLegacy("romfs/" + fields[0], ModFiles.child(backup, fields[0])); }
                }
                try (InputStream in = new FileInputStream(new File(backup, "manifest.tsv"))) { session.add("romfs/manifest.tsv", in); }
            } else {
                File romfs = new File(backup, "romfs"); if (romfs.exists()) ModImport.addTree(session, romfs, true, true);
            }
            File exefs = new File(backup, "exefs"); if (exefs.exists()) ModImport.addTree(session, exefs, false, true);
            ModPackage discovery = ModPackage.discover(session, this);
            for (ModPackage.Candidate candidate : discovery.candidates) imported.add(candidate.mod.id);
            discovery.prepare(cancel, progress);
            session.beforeCommit = () -> {
                for (String id : imported) appendMigrationMove("v143/.installing-" + id, "v143/" + id);
            };
            discovery.install(cancel, progress, false);
            session.retained = false;
        }
        ModFiles.atomic(migrationJournal(), ModFiles.json(ModFiles.map("backup", backup.getName(), "committed", true, "managed", managed, "loose", loose, "imported", imported))); recoverMigration();
        } catch (IOException | RuntimeException failed) { recoverMigration(); throw failed; }
        finally { migrationLog = null; }
    }
    private void recoverMigration() throws IOException {
        File file = migrationJournal();
        if (!file.exists()) { if (Files.deleteIfExists(migrationMoves().toPath())) ModFiles.syncDir(file.getParentFile()); return; }
        Map<String, Object> j = ModFiles.read(file); String name = ModFiles.string(j, "backup");
        if (!name.matches("v143\\.migrating-[a-z0-9-]{36}")) throw new IOException("Invalid migration journal"); File backup = new File(root.getParentFile(), name);
        if (Boolean.TRUE.equals(j.get("committed"))) {
            // Retain unrelated legacy attachments for export/removal, outside the active version directory.
            if (backup.exists()) {
                retireLegacyPayloads(backup, ModFiles.list(j.get("imported")));
                File attachments = new File(root.getParentFile(), "legacy-attachments-" + name.substring(15)); ModFiles.move(backup, attachments);
            }
        } else if (backup.exists()) {
            rollbackMigrationMoves();
            for (Object value : ModFiles.list(j.get("managed"))) { String id = (String) value; ModFiles.id(id); File dir = new File(root, id); if (dir.exists() && !new File(backup, id).exists()) ModFiles.move(dir, new File(backup, id)); }
            for (Object value : ModFiles.list(j.getOrDefault("loose", Collections.emptyList()))) { String folder = (String) value; File dir = ModFiles.child(root, folder); if (dir.exists() && !ModFiles.child(backup, folder).exists()) ModFiles.move(dir, ModFiles.child(backup, folder)); }
            ModFiles.delete(root); ModFiles.move(backup, root);
        }
        Files.deleteIfExists(migrationMoves().toPath()); Files.delete(file.toPath()); ModFiles.syncDir(file.getParentFile());
    }
    private void retireLegacyPayloads(File backup, List<Object> imported) throws IOException {
        File sourceRoot = new File(backup, new File(backup, "manifest.tsv").exists() ? "" : "romfs");
        for (Object value : imported) {
            String id = (String) value; ModFiles.id(id); Mod mod = new Mod(ModFiles.read(ModFiles.child(root, id + "/mod.json"))); validate(mod, false);
            for (Object r : ModFiles.list(mod.data.get("romfsRoots"))) {
                String path = ModFiles.string(ModFiles.object(r), "path");
                try (BufferedReader in = new BufferedReader(new FileReader(ModFiles.child(root, id + "/" + path + "/manifest.tsv"), StandardCharsets.UTF_8))) {
                    for (String line; (line = ModPackage.line(in)) != null;) {
                        if (line.isEmpty() || line.startsWith("#")) continue; String name = line.split("\t", -1)[0];
                        Files.deleteIfExists(ModFiles.child(sourceRoot, name).toPath());
                    }
                }
            }
            for (Object p : mod.patches()) {
                String path = ModFiles.string(ModFiles.object(p), "path");
                if (!path.startsWith("base/exefs/")) throw new IOException("Unexpected legacy patch layout");
                Files.deleteIfExists(ModFiles.child(backup, path.substring(5)).toPath());
            }
        }
        Files.walkFileTree(backup.toPath(), new java.nio.file.SimpleFileVisitor<Path>() {
            @Override public FileVisitResult postVisitDirectory(Path dir, IOException error) throws IOException {
                if (error != null) throw error;
                if (!dir.equals(backup.toPath())) try { Files.delete(dir); } catch (java.nio.file.DirectoryNotEmptyException keepAttachments) { }
                return FileVisitResult.CONTINUE;
            }
        });
        ModFiles.syncDir(backup);
    }
}
