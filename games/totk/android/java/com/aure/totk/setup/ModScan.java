package com.aure.totk.setup;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.nio.file.attribute.BasicFileAttributes;
import java.util.*;

/** Bounded directory-only discovery; adoption copies through the ordinary import pipeline. */
final class ModScan {
    static final int MAX_FOLDERS = 256;
    static final class Folder {
        final File directory;
        final String identity;
        final boolean changed, importedBefore;
        String problem;
        Folder(File directory, String problem, boolean changed, boolean importedBefore) throws IOException {
            this.directory = directory; this.problem = problem; this.changed = changed; this.importedBefore = importedBefore; identity = key(directory);
        }
    }
    static final class Result {
        final List<Folder> folders;
        final boolean more;
        final String warning;
        Result(List<Folder> folders, boolean more) {
            this.folders = folders;
            this.more = more;
            warning = more ? "More folders not shown. Review these folders, then scan again." : "";
        }
    }
    static String key(File directory) throws IOException {
        BasicFileAttributes a = Files.readAttributes(directory.toPath(), BasicFileAttributes.class, LinkOption.NOFOLLOW_LINKS);
        if (!a.isDirectory() || a.isSymbolicLink() || a.fileKey() == null) throw new IOException("Folder must be a real, identifiable directory");
        return a.fileKey().toString();
    }
    /** Cheap change detection, not a payload hash: only the folder and its immediate children are statted. */
    private static String summary(File directory, ModFiles.Cancel cancel) throws IOException {
        List<String> entries = new ArrayList<>();
        entries.add(metadata(directory.toPath()));
        try (DirectoryStream<Path> children = Files.newDirectoryStream(directory.toPath())) {
            for (Path child : children) {
                cancel.check();
                if (entries.size() > ModImport.MAX_ENTRIES) throw new ModFiles.Invalid("too_many", "Too many top-level source entries");
                entries.add(ModFiles.json(child.getFileName().toString()) + metadata(child));
            }
        }
        entries.sort(ModFiles.UTF8);
        return ModFiles.sha(ModFiles.json(entries));
    }
    private static String metadata(Path path) throws IOException {
        BasicFileAttributes a = Files.readAttributes(path, BasicFileAttributes.class, LinkOption.NOFOLLOW_LINKS);
        return ModFiles.json(List.of(String.valueOf(a.fileKey()), a.size(), a.lastModifiedTime().toString(),
                a.isDirectory() ? "directory" : a.isRegularFile() ? "file" : a.isSymbolicLink() ? "link" : "special"));
    }
    static boolean managed(File directory) {
        String name = directory.getName();
        return name.startsWith(".") || name.matches("[a-f0-9-]{36}") || new File(directory, "mod.json").exists();
    }
    static Result scan(ModStore store, File inbox, ModFiles.Cancel cancel) throws IOException {
        Comparator<File> order = Comparator.comparing(File::getPath, ModFiles.UTF8);
        TreeSet<File> first = new TreeSet<>(order);
        boolean more = false;
        Map<String, Map<String, Object>> adopted = store.adoptedSources();
        Set<String> imported = new HashSet<>();
        for (ModStore.Mod mod : store.load()) { String source = store.adoptedSource(mod); if (source != null) imported.add(source); }
        for (File parent : inbox == null ? List.of(store.root) : List.of(store.root, inbox)) {
            if (!parent.exists()) continue;
            key(parent);
            Set<String> legacyPaths = new HashSet<>();
            File manifest = new File(store.root, "manifest.tsv");
            if (parent.equals(store.root) && manifest.exists()) {
                try (BufferedReader in = new BufferedReader(new FileReader(manifest, StandardCharsets.UTF_8))) {
                    for (String line; (line = ModPackage.line(in)) != null;) {
                        if (line.isEmpty() || line.startsWith("#")) continue;
                        String path = line.split("\t", -1)[0]; ModFiles.path(path); legacyPaths.add(path.split("/", 2)[0]);
                    }
                }
            }
            try (DirectoryStream<Path> children = Files.newDirectoryStream(parent.toPath())) {
                for (Path child : children) {
                    cancel.check(); File dir = child.toFile();
                    if (managed(dir) || parent.equals(store.root) && (dir.getName().equals("romfs") || dir.getName().equals("exefs") || legacyPaths.contains(dir.getName()))) continue;
                    if (!Files.isDirectory(child, LinkOption.NOFOLLOW_LINKS)) continue;
                    Map<String, Object> previous = adopted.get(dir.getCanonicalPath());
                    if (previous != null && ModFiles.string(previous, "identity").equals(key(dir))
                            && ModFiles.string(previous, "summary").equals(summary(dir, cancel))) continue;
                    first.add(dir);
                    if (first.size() > MAX_FOLDERS) { first.pollLast(); more = true; }
                }
            }
        }
        List<Folder> found = new ArrayList<>(); int[] remaining = {4096};
        for (File dir : first) {
            cancel.check(); String problem;
            try { problem = content(dir, cancel, remaining, 0) ? "" : "No romfs, romfslite, exefs or romfs_ext content found"; }
            catch (IOException invalid) { cancel.check(); problem = invalid.getMessage(); }
            String path = dir.getCanonicalPath();
            found.add(new Folder(dir, problem, adopted.containsKey(path), imported.contains(path)));
        }
        return new Result(found, more);
    }
    private static boolean content(File dir, ModFiles.Cancel cancel, int[] remaining, int depth) throws IOException {
        if (!ModImport.layout(dir.getName()).isEmpty()) {
            try (DirectoryStream<Path> payload = Files.newDirectoryStream(dir.toPath())) { return payload.iterator().hasNext(); }
        }
        cancel.check(); key(dir);
        if (--remaining[0] < 0 || depth > ModImport.MAX_DEPTH + 8) throw new IOException("Folder discovery limit reached; import this folder directly");
        try (DirectoryStream<Path> children = Files.newDirectoryStream(dir.toPath())) {
            for (Path path : children) {
                if (--remaining[0] < 0) throw new IOException("Folder discovery limit reached; import this folder directly");
                cancel.check(); String name = path.getFileName().toString(); if (ModImport.junk(name)) continue;
                if (!Files.isDirectory(path, LinkOption.NOFOLLOW_LINKS)) continue;
                if (!ModImport.layout(name).isEmpty() || name.equals("exefs_patches")) {
                    try (DirectoryStream<Path> payload = Files.newDirectoryStream(path)) { if (payload.iterator().hasNext()) return true; }
                } else if (content(path.toFile(), cancel, remaining, depth + 1)) return true;
            }
        }
        return false;
    }
    static ModPackage adopt(ModStore store, Folder folder, File inbox, boolean confirmed, ModFiles.Cancel cancel, ModFiles.Progress progress) throws IOException {
        if (!confirmed) throw new ModFiles.Invalid("review_required", "Confirm the folder before adoption");
        if (!folder.problem.isEmpty()) throw new IOException(folder.problem);
        File source = folder.directory.getCanonicalFile();
        ModStore canonical = new ModStore(store.game.getCanonicalFile(), store.privateDir, store.nativeApi);
        allowed(canonical, inbox, source);
        if (!folder.identity.equals(key(source))) throw new IOException("The source folder changed; scan again");
        Map<String, Object> state = ModFiles.map("source", source.getPath(), "identity", folder.identity, "summary", summary(source, cancel));
        ModImport.Session session = new ModImport.Session(canonical.root, source.getName(), cancel, progress);
        session.defaultPatches = false;
        session.adoptedSource = source;
        try {
            ModImport.addTree(session, source, false);
            ModPackage pack = ModPackage.discover(session, canonical);
            session.beforeCommit = () -> {
                for (ModPackage.Candidate c : pack.candidates) ModFiles.object(c.mod.data.get("source")).put("adoption", state);
            };
            return pack;
        } catch (IOException | RuntimeException failed) { session.close(); throw failed; }
    }
    private static void allowed(ModStore store, File inbox, File source) throws IOException {
        File parent = source.getParentFile();
        if (Files.isSymbolicLink(source.toPath()) || managed(source) || !(parent.equals(store.root.getCanonicalFile()) || inbox != null && parent.equals(inbox.getCanonicalFile()))) throw new IOException("Source is no longer in a scanned folder");
        if (!source.getCanonicalFile().equals(new File(parent.getCanonicalFile(), source.getName()))) throw new IOException("Source path contains a link");
    }
    private ModScan() { }
}
