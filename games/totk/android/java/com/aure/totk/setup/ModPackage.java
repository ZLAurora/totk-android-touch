package com.aure.totk.setup;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;

/** Discovers full-file layouts and translates source declarations to one immutable, local option model. */
final class ModPackage implements Closeable {
    static final class Candidate {
        ModStore.Mod mod;
        final Map<String, String> sources = new LinkedHashMap<>(); // normalized local root -> source content prefix
        final Set<String> inferredGroups = new HashSet<>();
        Candidate(ModStore.Mod mod) { this.mod = mod; }
    }
    final ModImport.Session session;
    final ModStore store;
    final List<Candidate> candidates = new ArrayList<>();
    final List<String> unsupported = new ArrayList<>();
    boolean ambiguous, reviewed, gameFilesOnly;
    private boolean prepared;
    boolean prepared() { return prepared; }
    private ModPackage(ModImport.Session session, ModStore store) { this.session = session; this.store = store; }
    static ModPackage discover(ModImport.Session session, ModStore store) throws IOException {
        ModPackage pack = new ModPackage(session, store); TreeSet<String> prefixes = new TreeSet<>(ModFiles.UTF8);
        for (ModImport.Entry entry : session.files) {
            String[] parts = entry.path.split("/"); checkTitle(parts);
            int content = ModImport.contentAt(parts);
            if (content >= 0 && parts[content].equalsIgnoreCase("romfs_ext")) throw new ModFiles.Invalid("unsupported_layout", "romfs_ext contains game-file IPS edits and .stub deletions, not additional full files. Export complete files under romfs or romfslite instead.");
            String prefix = ModImport.contentPrefix(entry.path); if (prefix != null) prefixes.add(prefix);
        }
        for (ModImport.Entry entry : session.files) if (entry.path.endsWith("/info.json")) {
            String[] parts = entry.path.split("/"); int content = ModImport.contentAt(parts);
            for (int i = 0; i < parts.length; i++) if (parts[i].equals("options") && (content < 0 || i < content)) {
                String parent = entry.path.substring(0, entry.path.lastIndexOf('/'));
                boolean payload = parts.length - i == 4 ? prefixes.contains(parent) : prefixes.stream().anyMatch(p -> p.startsWith(parent + "/"));
                if (!payload) throw new ModFiles.Invalid("unsupported_options", "Declared option has no complete romfs/exefs payload: " + parent);
                break;
            }
        }
        TreeMap<String, List<String>> scopes = new TreeMap<>(ModFiles.UTF8);
        for (String prefix : prefixes) {
            String[] parts = prefix.split("/"); String scope = prefix;
            for (int i = 0; i < parts.length; i++) if (parts[i].equals("options")) {
                if (i + 3 != parts.length) throw new ModFiles.Invalid("unsupported_options", "Unidentified nested options: " + prefix);
                scope = String.join("/", Arrays.copyOf(parts, i)); break;
            }
            scopes.computeIfAbsent(scope, key -> new ArrayList<>()).add(prefix);
        }
        if (scopes.isEmpty()) {
            boolean tkcl = session.unsupported.stream().anyMatch(p -> p.toLowerCase(Locale.ROOT).endsWith(".tkcl"));
            throw new ModFiles.Invalid(tkcl ? "tkcl" : "no_content", tkcl ? "Native .tkcl changelogs are not full files. Export full-file output or obtain a source folder/zip." : "No romfs/exefs full-file payload found");
        }
        if (scopes.size() > 256) throw new ModFiles.Invalid("too_many", "At most 256 mods per import");
        boolean collection = false;
        for (String scope : scopes.keySet()) if (scope.matches("(?i).*(^|/)(contents|load)/[0-9a-f]{16}/.+") || scope.contains("exefs_patches/")) collection = true;
        pack.ambiguous = scopes.size() > 1 && !collection;
        for (Map.Entry<String, List<String>> scope : scopes.entrySet()) {
            String base = scope.getKey(), name = base.isEmpty() ? session.source : base.substring(base.lastIndexOf('/') + 1);
            Candidate c = candidate(name, session.source); pack.candidates.add(c);
            for (String prefix : scope.getValue()) {
                if (prefix.equals(base)) c.sources.put("base", prefix);
                else pack.addOption(c, base, prefix);
            }
            pack.readProvenance(c, base);
        }
        pack.classifyUnsupported(); return pack;
    }
    private static void checkTitle(String[] parts) throws IOException {
        for (int i = 0; i + 1 < parts.length; i++) if (parts[i].equalsIgnoreCase("contents") || parts[i].equalsIgnoreCase("load")) {
            String tid = parts[i + 1]; if (tid.matches("(?i)[0-9a-f]{16}") && !tid.equalsIgnoreCase(ModStore.TITLE)) throw new ModFiles.Invalid("wrong_title", tid);
            if (parts[i].equalsIgnoreCase("contents") && !tid.equalsIgnoreCase(ModStore.TITLE)) throw new ModFiles.Invalid("wrong_title", "Expected title " + ModStore.TITLE + ", found " + tid);
        }
    }
    private static Candidate candidate(String name, String source) throws IOException {
        String id = ModFiles.newId();
        return new Candidate(new ModStore.Mod(ModFiles.map("schema", 1L, "id", id, "revision", 1L, "titleId", ModStore.TITLE, "gameVersion", ModStore.VERSION,
                "name", name.substring(0, Math.min(name.length(), 256)), "version", null, "source", ModFiles.map("name", source, "url", null, "sha256", null), "enabled", true, "order", 0L,
                "kind", new ArrayList<>(), "chosenOptions", new LinkedHashMap<>(), "chosenPatches", new ArrayList<>(), "sizeBytes", 0L, "fileCount", 0L,
                "importedAt", SaveManager.isoTime(System.currentTimeMillis()), "optionGroups", new ArrayList<>(), "romfsRoots", new ArrayList<>(), "patches", new ArrayList<>(), "warnings", new ArrayList<>())));
    }
    private static String localId(String path) { return "o-" + ModFiles.sha(path).substring(0, 24); }
    private void addOption(Candidate c, String scope, String prefix) throws IOException {
        String rel = scope.isEmpty() ? prefix : prefix.substring(scope.length() + 1); String[] parts = rel.split("/");
        if (parts.length != 3 || !parts[0].equals("options")) throw new ModFiles.Invalid("unsupported_options", prefix);
        String gid = localId(parts[1]), oid = localId(parts[1] + "/" + parts[2]);
        Map<String, Object> group = null;
        for (Object g : c.mod.groups()) if (gid.equals(ModFiles.object(g).get("id"))) group = ModFiles.object(g);
        if (group == null) {
            File info = ModFiles.child(session.raw, (scope.isEmpty() ? "" : scope + "/") + "options/" + parts[1] + "/info.json");
            Map<String, Object> declaration = info.isFile() ? declaration(info, true) : Collections.emptyMap();
            String type = type(declaration.getOrDefault("Type", "Single"));
            group = ModFiles.map("id", gid, "name", descriptive(declaration, "Name", parts[1]), "description", descriptive(declaration, "Description", "Folder names"),
                    "minSelected", type.endsWith("Required") ? 1L : 0L, "maxSelected", type.startsWith("Single") ? 1L : 256L,
                    "priority", priority(declaration), "options", new ArrayList<>());
            if (c.mod.groups().size() == 64) throw new ModFiles.Invalid("unsupported_options", "At most 64 option groups");
            c.mod.groups().add(group); ModFiles.object(c.mod.data.get("chosenOptions")).put(gid, new ArrayList<>());
            if (!info.isFile()) c.inferredGroups.add(gid);
        }
        Map<String, Object> declaration = Collections.emptyMap(); File info = ModFiles.child(session.raw, prefix + "/info.json"); if (info.isFile()) declaration = declaration(info, false);
        boolean selected = Boolean.TRUE.equals(declaration.get("IsDefaultSelected"));
        Map<String, Object> option = ModFiles.map("id", oid, "name", descriptive(declaration, "Name", parts[2]), "description", descriptive(declaration, "Description", ""), "priority", priority(declaration), "root", "options/" + gid + "/" + oid, "defaultSelected", selected);
        if (ModFiles.list(group.get("options")).size() == 256) throw new ModFiles.Invalid("unsupported_options", "At most 256 choices per group");
        ModFiles.list(group.get("options")).add(option); if (selected) ModFiles.list(ModFiles.object(c.mod.data.get("chosenOptions")).get(gid)).add(oid);
        c.sources.put((String) option.get("root"), prefix);
    }
    private static Map<String, Object> declaration(File file, boolean group) throws IOException {
        Map<String, Object> d = ModFiles.read(file);
        Set<String> allowed = new HashSet<>(Arrays.asList("Name", "Description", "Priority", "Thumbnail", "Image", "Author", "Version", "Id", "Dependencies", group ? "Type" : "IsDefaultSelected"));
        for (String key : d.keySet()) if (!allowed.contains(key)) throw new ModFiles.Invalid("unsupported_options", file + ": unknown behavior declaration " + key);
        Object deps = d.get("Dependencies"); if (deps != null && !(deps instanceof Collection && ((Collection<?>) deps).isEmpty()) && !(deps instanceof Map && ((Map<?, ?>) deps).isEmpty())) throw new ModFiles.Invalid("unsupported_options", "Option dependencies require a merge and are not supported");
        if (d.containsKey("IsDefaultSelected") && !(d.get("IsDefaultSelected") instanceof Boolean)) throw new ModFiles.Invalid("unsupported_options", "Invalid default selection");
        return d;
    }
    private static String descriptive(Map<String, Object> d, String key, String fallback) throws IOException { Object v = d.get(key); if (v == null) return fallback; if (!(v instanceof String) || ((String) v).length() > 4096) throw new ModFiles.Invalid("metadata", "Invalid " + key); return (String) v; }
    private static long priority(Map<String, Object> d) throws IOException { Object v = d.getOrDefault("Priority", 0L); if (!(v instanceof Long) || (Long) v < Integer.MIN_VALUE || (Long) v > Integer.MAX_VALUE) throw new ModFiles.Invalid("unsupported_options", "Invalid priority"); return (Long) v; }
    private static String type(Object v) throws IOException {
        if (v instanceof Long) { long n = (Long) v; if (n >= 0 && n <= 3) return new String[]{"Multi", "MultiRequired", "Single", "SingleRequired"}[(int) n]; }
        if (Arrays.asList("Multi", "MultiRequired", "Single", "SingleRequired").contains(v)) return (String) v;
        throw new ModFiles.Invalid("unsupported_options", "Unknown option group type " + v);
    }
    private void readProvenance(Candidate c, String scope) throws IOException {
        for (ModImport.Entry entry : session.files) {
            String parent = entry.path.contains("/") ? entry.path.substring(0, entry.path.lastIndexOf('/')) : "";
            if (!parent.equals(scope) || !entry.path.endsWith(".tkproj")) continue;
            Map<String, Object> project = ModFiles.read(ModFiles.child(session.raw, entry.path));
            if (project.get("Name") instanceof String) c.mod.data.put("name", descriptive(project, "Name", c.mod.name()));
            if (project.get("Version") instanceof String) c.mod.data.put("version", descriptive(project, "Version", ""));
        }
    }
    private void classifyUnsupported() {
        for (String path : session.unsupported) if (required(path)) unsupported.add(path);
        for (ModImport.Entry entry : session.files) {
            if (entry.path.contains("/exefs/") || entry.path.startsWith("exefs/") || entry.path.contains("exefs_patches/")) if (!ModImport.patch(entry.path)) unsupported.add(entry.path);
            if (entry.path.toLowerCase(Locale.ROOT).endsWith(".tkcl")) unsupported.add(entry.path);
        }
    }
    private static boolean required(String path) { return ModImport.required(path); }
    void asVariants() throws IOException {
        if (prepared) throw new IOException("Preview already prepared"); if (!ambiguous) return;
        Candidate combined = candidate(session.source, session.source); String gid = "variant"; List<Object> options = new ArrayList<>(); String common = null;
        for (Candidate c : candidates) {
            if (c.sources.size() != 1 || !c.sources.containsKey("base")) throw new ModFiles.Invalid("unsupported_options", "Nested choices cannot be inferred as variants");
            String prefix = c.sources.get("base"); boolean ancestor = true;
            for (Candidate other : candidates) if (other != c && !other.sources.get("base").startsWith(prefix.isEmpty() ? "" : prefix + "/")) ancestor = false;
            if (ancestor) common = prefix;
        }
        for (Candidate c : candidates) {
            String source = c.sources.get("base"); if (source.equals(common)) { combined.sources.put("base", source); continue; }
            String oid = localId(source), root = "options/variant/" + oid;
            options.add(ModFiles.map("id", oid, "name", c.mod.name(), "description", "Folder name", "priority", 0L, "root", root, "defaultSelected", false)); combined.sources.put(root, source);
        }
        combined.mod.groups().add(ModFiles.map("id", gid, "name", "Variant", "description", "Inferred from folder names", "priority", 0L, "minSelected", common == null ? 1L : 0L, "maxSelected", 1L, "options", options));
        ModFiles.object(combined.mod.data.get("chosenOptions")).put(gid, new ArrayList<>()); candidates.clear(); candidates.add(combined); ambiguous = false;
    }
    /** Normalize by same-filesystem renames, hash originals once across all choices, and inspect every patch. */
    void prepare(ModFiles.Cancel cancel, ModFiles.Progress progress) throws IOException {
        if (prepared) return;
        boolean hasRomfs = false; Map<String, List<ModImport.Entry>> content = new HashMap<>();
        for (ModImport.Entry entry : session.files) {
            String prefix = ModImport.contentPrefix(entry.path);
            if (prefix != null) {
                content.computeIfAbsent(prefix, key -> new ArrayList<>()).add(entry);
                if (entry.path.startsWith("romfs/", prefix.isEmpty() ? 0 : prefix.length() + 1)) hasRomfs = true;
            }
        }
        try (ModBaseImage base = hasRomfs ? new ModBaseImage(store.game, cancel) : null) {
            for (Candidate c : candidates) {
                File target = new File(session.staging, c.mod.id); ModFiles.mkdir(target); List<Object> roots = ModFiles.list(c.mod.data.get("romfsRoots")), patches = c.mod.patches(); long size = 0, count = 0;
                for (Map.Entry<String, String> source : c.sources.entrySet()) {
                    String prefix = source.getValue().isEmpty() ? "" : source.getValue() + "/"; Map<String, ModImport.Entry> byPath = new TreeMap<>(ModFiles.UTF8); File authored = null;
                    for (ModImport.Entry entry : content.getOrDefault(source.getValue(), Collections.emptyList())) {
                        String rel = entry.path.substring(prefix.length());
                        if (rel.equals("romfs/manifest.tsv")) { authored = ModFiles.child(session.raw, entry.path); continue; }
                        if (rel.startsWith("romfs/")) byPath.put(rel.substring(6), entry);
                        else if (rel.startsWith("exefs/") && ModImport.patch(rel) || source.getValue().contains("exefs_patches/") && !rel.contains("/") && ModImport.patch(rel)) {
                            if (patches.size() == 1024) throw new ModFiles.Invalid("patch_limit", "At most 1024 patch files per mod");
                            String local = source.getKey() + (rel.startsWith("exefs/") ? "/" + rel : "/exefs/" + rel); File from = ModFiles.child(session.raw, entry.path), to = ModFiles.child(target, local); ModFiles.mkdir(to.getParentFile());
                            Map<String, Object> inspected = store.nativeApi.inspect(store.game, from); inspected.put("path", local); inspected.put("sha256", entry.sha); inspected.put("bytes", entry.bytes); inspected.put("module", "main"); inspected.put("defaultSelected", false);
                            if (!inspected.containsKey("errors")) inspected.put("errors", new ArrayList<>()); patches.add(inspected); session.move(from, to); size += entry.bytes; count++;
                        }
                    }
                    if (!byPath.isEmpty()) {
                        cancel.check(); File destination = ModFiles.child(target, source.getKey() + "/romfs"); ModFiles.mkdir(destination);
                        if (authored != null) validateManifest(authored, byPath, base, cancel);
                        File manifestFile = new File(destination, "manifest.tsv"); long[] totals = {0, count};
                        ModFiles.atomic(manifestFile, stream -> {
                            BufferedWriter manifest = new BufferedWriter(new OutputStreamWriter(stream, StandardCharsets.UTF_8));
                            manifest.write("# path\tsize\tsha256\toriginal_sha256\n");
                            for (Map.Entry<String, ModImport.Entry> row : byPath.entrySet()) {
                                cancel.check(); progress.update("Checking original files", totals[0], (int) totals[1], row.getKey()); ModImport.Entry entry = row.getValue();
                                manifest.write(row.getKey() + "\t" + entry.bytes + "\t" + entry.sha + "\t" + base.original(row.getKey()) + "\n");
                                File to = ModFiles.child(destination, row.getKey()); ModFiles.mkdir(to.getParentFile()); session.move(ModFiles.child(session.raw, entry.path), to); totals[0] += entry.bytes; totals[1]++;
                            }
                            manifest.flush();
                        });
                        count = totals[1]; syncTree(destination);
                        roots.add(ModFiles.map("path", source.getKey() + "/romfs", "sha256", ModFiles.sha(manifestFile, cancel), "files", (long) byPath.size(), "bytes", totals[0])); size += totals[0];
                    }
                }
                patches.sort(Comparator.comparing(p -> String.valueOf(((Map<?, ?>) p).get("path")), ModFiles.UTF8));
                // Inferred groups without a sufficient base require an explicit preview selection.
                boolean baseSufficient = false; for (Object r : roots) if ("base/romfs".equals(ModFiles.object(r).get("path"))) baseSufficient = true;
                for (Object p : patches) if (((String) ModFiles.object(p).get("path")).startsWith("base/exefs/") && Boolean.TRUE.equals(ModFiles.object(p).get("matchesGame"))) baseSufficient = true;
                for (Object g : c.mod.groups()) { Map<String, Object> group = ModFiles.object(g); if (c.inferredGroups.contains(group.get("id")) && !baseSufficient) group.put("minSelected", 1L); }
                List<Map<String, Object>> matching = new ArrayList<>(); for (Object p : patches) { Map<String, Object> row = ModFiles.object(p); if (Boolean.TRUE.equals(row.get("matchesGame")) && ModFiles.list(row.get("errors")).isEmpty()) matching.add(row); }
                if (roots.isEmpty() && matching.isEmpty()) {
                    c.mod.data.put("enabled", false); ModFiles.list(c.mod.data.get("warnings")).add("No usable patch for this build. This mod stays inactive until compatible content is selected.");
                }
                // One patch per root defaults on; several matching files in a root need explicit selection.
                Map<String, List<Map<String, Object>>> perRoot = new HashMap<>(); for (Map<String, Object> p : matching) { String path = (String) p.get("path"); perRoot.computeIfAbsent(path.substring(0, path.indexOf("/exefs/")), key -> new ArrayList<>()).add(p); }
                if (session.defaultPatches) for (List<Map<String, Object>> set : perRoot.values()) if (set.size() == 1) { Map<String, Object> p = set.get(0); p.put("defaultSelected", true); ModFiles.list(c.mod.data.get("chosenPatches")).add(p.get("path")); }
                c.mod.data.put("sizeBytes", size); c.mod.data.put("fileCount", count); List<Object> kinds = ModFiles.list(c.mod.data.get("kind")); if (!roots.isEmpty()) kinds.add("romfs"); if (!patches.isEmpty()) kinds.add("patches");
                ModFiles.atomic(new File(target, "inventory.json"), ModFiles.json(ModFiles.map("schema", 1L, "romfsRoots", roots, "patches", patches, "files", count, "bytes", size))); syncTree(target);
            }
        }
        prepared = true;
    }
    private static void validateManifest(File authored, Map<String, ModImport.Entry> entries, ModBaseImage base, ModFiles.Cancel cancel) throws IOException {
        Set<String> seen = new HashSet<>();
        try (BufferedReader in = new BufferedReader(new FileReader(authored, StandardCharsets.UTF_8))) {
            for (String line; (line = line(in)) != null;) {
                cancel.check(); if (line.isEmpty() || line.startsWith("#")) continue; String[] fields = line.split("\t", -1);
                if (fields.length != 4 || !seen.add(ModFiles.path(fields[0]))) throw new ModFiles.Invalid("manifest", "Invalid or duplicate authored manifest row");
                ModImport.Entry entry = entries.get(fields[0]);
                if (entry == null || !fields[1].equals(Long.toString(entry.bytes)) || !fields[2].equalsIgnoreCase(entry.sha) || !fields[3].equalsIgnoreCase(base.original(fields[0]))) throw new ModFiles.Invalid("manifest", "Authored manifest does not match staged/base file: " + fields[0]);
            }
        }
        if (!seen.equals(entries.keySet())) throw new ModFiles.Invalid("manifest", "Authored manifest omits staged files");
    }
    static String line(BufferedReader in) throws IOException {
        StringBuilder out = new StringBuilder();
        for (int c; (c = in.read()) != -1;) {
            if (c == '\n') { if (out.length() > 0 && out.charAt(out.length() - 1) == '\r') out.setLength(out.length() - 1); return out.toString(); }
            out.append((char) c); if (out.length() > ModImport.MAX_PATH + 200) throw new ModFiles.Invalid("manifest", "Manifest line too long");
        }
        if (out.length() > 0 && out.charAt(out.length() - 1) == '\r') out.setLength(out.length() - 1);
        return out.length() == 0 ? null : out.toString();
    }
    private static void syncTree(File root) throws IOException {
        try (java.util.stream.Stream<Path> paths = Files.walk(root.toPath())) { Iterator<Path> it = paths.filter(Files::isDirectory).sorted(Comparator.reverseOrder()).iterator(); while (it.hasNext()) ModFiles.syncDir(it.next().toFile()); }
    }
    /** Explicit replacement preserves the stable mod ID, priority, and still-declared option selections. */
    void replace(ModStore.Mod previous) throws IOException {
        if (prepared || candidates.size() != 1 || !previous.error.isEmpty()) throw new IOException("Choose a replacement before preparing a single package");
        Candidate c = candidates.get(0); c.mod.data.put("id", previous.id); c.mod.data.put("order", previous.data.get("order"));
        c.mod.data.put("revision", ModFiles.number(previous.data, "revision") + 1); c.mod.data.put("enabled", previous.enabled());
        Map<String, Object> selected = ModFiles.object(c.mod.data.get("chosenOptions")), old = ModFiles.object(previous.data.get("chosenOptions"));
        for (Object g : c.mod.groups()) {
            Map<String, Object> group = ModFiles.object(g); String gid = (String) group.get("id"); if (!old.containsKey(gid)) continue;
            Set<Object> allowed = new HashSet<>(); for (Object o : ModFiles.list(group.get("options"))) allowed.add(ModFiles.object(o).get("id"));
            List<Object> keep = new ArrayList<>(ModFiles.list(old.get(gid))); keep.retainAll(allowed); selected.put(gid, keep);
        }
        c.mod = new ModStore.Mod(c.mod.data);
    }
    /** Imported roots are checked in isolation plus all currently selected code files, without copying large assets. */
    Map<String, Object> preflight(ModFiles.Cancel cancel, ModFiles.Progress progress) throws IOException {
        prepare(cancel, progress); List<ModStore.Mod> imported = new ArrayList<>(); Set<String> ids = new HashSet<>();
        for (Candidate c : candidates) { imported.add(c.mod); ids.add(c.mod.id); }
        String text = store.plan(imported, false);
        List<ModStore.Mod> existing = new ArrayList<>(); for (ModStore.Mod m : store.load()) if (!ids.contains(m.id)) existing.add(m);
        // Existing selected roots are validated in place. Cross-user file winners are computed from manifests by the UI.
        if (!existing.isEmpty()) {
            Map<String, Object> existingResult = store.preflight(existing, false, cancel, progress);
            if (!Boolean.TRUE.equals(existingResult.get("ok"))) return existingResult;
            StringBuilder combined = new StringBuilder(text);
            for (String line : store.plan(existing, false).split("\n")) if (line.startsWith("patch\t")) {
                String[] fields = line.split("\t"); File from = ModFiles.child(store.root, fields[2]), to = ModFiles.child(session.staging, fields[2]); ModFiles.mkdir(to.getParentFile());
                if (!to.exists()) {
                    try { Files.createLink(to.toPath(), from.toPath()); }
                    catch (UnsupportedOperationException | FileSystemException unavailable) { Files.copy(from.toPath(), to.toPath(), LinkOption.NOFOLLOW_LINKS); }
                }
                combined.append(line).append('\n');
            }
            text = combined.toString();
        }
        File plan = new File(session.staging, "candidate.txt"); ModFiles.atomic(plan, text);
        Map<String, Object> result = store.nativeApi.preflight(store.game, plan);
        if (ModStore.needsSafety(result)) { store.nativeApi.prepare(store.game, cancel, progress); cancel.check(); result = store.nativeApi.preflight(store.game, plan); }
        return result;
    }
    void install(ModFiles.Cancel cancel, ModFiles.Progress progress, boolean filesOnly) throws IOException {
        install(cancel, progress, filesOnly, () -> {});
    }
    void install(ModFiles.Cancel cancel, ModFiles.Progress progress, boolean filesOnly, ModLaunch.Gate gate) throws IOException {
        if (ambiguous || !reviewed && !session.source.equals("Existing manually installed mods")) throw new ModFiles.Invalid("review_required", "Confirm collection or variants and review warnings first");
        if (!unsupported.isEmpty() && !filesOnly) throw new ModFiles.Invalid("unsupported_content", String.join("\n", unsupported));
        prepare(cancel, progress); List<ModStore.Mod> all = store.load(); List<ModStore.Mod> added = new ArrayList<>(); List<String> ids = new ArrayList<>();
        if (all.size() + candidates.size() > 256) throw new ModFiles.Invalid("too_many", "At most 256 mods");
        for (Candidate c : candidates) {
            cancel.check(); if (filesOnly) {
                c.mod.data.put("chosenPatches", new ArrayList<>()); c.mod.data.put("patches", new ArrayList<>()); ModFiles.list(c.mod.data.get("warnings")).add("Imported game files only. Required unsupported components were omitted; this mod may not work.");
                ModFiles.object(c.mod.data.get("source")).put("gameFilesOnly", true);
                long keptBytes = 0, keptFiles = 0; for (Object r : ModFiles.list(c.mod.data.get("romfsRoots"))) { Map<String, Object> root = ModFiles.object(r); keptBytes += ModFiles.number(root, "bytes"); keptFiles += ModFiles.number(root, "files"); }
                c.mod.data.put("sizeBytes", keptBytes); c.mod.data.put("fileCount", keptFiles); ModFiles.list(c.mod.data.get("kind")).remove("patches");
                for (String local : c.sources.keySet()) ModFiles.delete(ModFiles.child(new File(session.staging, c.mod.id), local + "/exefs"));
            }
            if (ModFiles.number(c.mod.data, "fileCount") == 0) throw new ModFiles.Invalid("no_content", "No complete game files remain after omitting unsupported code");
            ModStore.validate(c.mod, true);
            boolean replacing = false; for (ModStore.Mod old : all) if (old.id.equals(c.mod.id)) replacing = true;
            if (!replacing) c.mod.data.put("order", (long) (all.size() + added.size()));
            added.add(c.mod); ids.add(c.mod.id);
            File folder = new File(session.staging, c.mod.id);
            ModFiles.atomic(new File(folder, "inventory.json"), ModFiles.json(ModFiles.map("schema", 1L, "romfsRoots", c.mod.data.get("romfsRoots"), "patches", c.mod.data.get("patches"), "files", c.mod.data.get("fileCount"), "bytes", c.mod.data.get("sizeBytes"))));
            ModFiles.atomic(new File(folder, "mod.json"), ModFiles.json(c.mod.data)); syncTree(folder);
        }
        cancel.check(); progress.update("Installing", 0, 0, "Finishing the atomic catalog transaction");
        gate.check();
        // Cancellation past this point reports the actual committed result, never a false cancellation.
        for (Candidate c : candidates) session.move(new File(session.staging, c.mod.id), new File(store.root, ".installing-" + c.mod.id));
        session.beforeCommit.check();
        store.transaction(added, ids);
        session.afterCommit.check();
    }
    @Override public void close() throws IOException { session.close(); }
}
