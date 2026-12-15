package com.aure.totk.setup;

import java.io.*;
import java.nio.ByteBuffer;
import java.nio.channels.FileChannel;
import java.nio.charset.*;
import java.nio.file.*;
import java.nio.file.attribute.BasicFileAttributes;
import java.security.*;
import java.util.*;

/** Filesystem-only mod helpers. Installed content is private to the game directory, never provider-backed. */
final class ModFiles {
    static final int JSON_LIMIT = 1 << 20;
    static final String TEMP_PREFIX = ".totk-tmp-";
    static final Comparator<String> UTF8 = ModFiles::compareUtf8;
    private static int compareUtf8(String a, String b) {
        int i = 0, j = 0;
        while (i < a.length() && j < b.length()) {
            int ac = a.codePointAt(i), bc = b.codePointAt(j); if (ac != bc) return Integer.compare(ac, bc);
            i += Character.charCount(ac); j += Character.charCount(bc);
        }
        return Integer.compare(a.length() - i, b.length() - j);
    }
    static final class Invalid extends IOException {
        final String code;
        Invalid(String code, String detail) { super(code + (detail == null ? "" : ": " + detail)); this.code = code; }
    }
    interface Progress { void update(String phase, long bytes, int files, String detail); }
    static final class Cancel {
        private volatile boolean cancelled;
        private volatile Closeable stream;
        private volatile Runnable signal;
        void check() throws IOException { if (cancelled) throw new Invalid("cancelled", "The previous catalog is unchanged"); }
        boolean cancelled() { return cancelled; }
        void attach(Closeable value) throws IOException { stream = value; if (cancelled && value != null) value.close(); check(); }
        void signal(Runnable value) { signal = value; if (cancelled && value != null) value.run(); }
        void cancel() { cancelled = true; Runnable s = signal; if (s != null) s.run(); Closeable in = stream; if (in != null) try { in.close(); } catch (IOException ignored) { } }
    }
    static String path(String path) throws IOException {
        if (path.isEmpty() || path.length() > ModImport.MAX_PATH || path.startsWith("/") || path.indexOf('\\') >= 0 || path.indexOf(':') >= 0)
            throw new Invalid("bad_path", path);
        String[] parts = path.split("/", -1);
        if (parts.length > ModImport.MAX_DEPTH + 9) throw new Invalid("bad_path", path);
        for (String part : parts) {
            if (part.isEmpty() || part.equals(".") || part.equals("..")) throw new Invalid("bad_path", path);
            for (int i = 0; i < part.length(); i++) if (Character.isISOControl(part.charAt(i)) || Character.isSurrogate(part.charAt(i))
                    && !(Character.isHighSurrogate(part.charAt(i)) && i + 1 < part.length() && Character.isLowSurrogate(part.charAt(++i))))
                throw new Invalid("bad_path", path);
        }
        return path;
    }
    static void id(String id) throws IOException { if (!id.matches("[a-z0-9-]{1,40}")) throw new Invalid("metadata", "Invalid mod identifier"); }
    static String newId() { return UUID.randomUUID().toString(); }
    static File child(File root, String rel) throws IOException {
        path(rel);
        File at = root;
        if (Files.isSymbolicLink(at.toPath())) throw new Invalid("link", at.toString());
        for (String part : rel.split("/")) { at = new File(at, part); if (Files.isSymbolicLink(at.toPath())) throw new Invalid("link", at.toString()); }
        return at;
    }
    /** A rename/unlink endpoint: validate its parent and single name, but never follow the leaf. */
    static File entry(File root, String name) throws IOException {
        path(name);
        if (name.contains("/") || name.getBytes(StandardCharsets.UTF_8).length > 255) throw new Invalid("bad_path", name);
        if (!Files.isDirectory(root.toPath(), LinkOption.NOFOLLOW_LINKS)) throw new Invalid("link_or_special", root.toString());
        return new File(root, name);
    }
    static void mkdir(File dir) throws IOException {
        Deque<Path> missing = new ArrayDeque<>(); Path at = dir.toPath().toAbsolutePath();
        while (!Files.exists(at, LinkOption.NOFOLLOW_LINKS)) { missing.push(at); at = at.getParent(); }
        if (!Files.isDirectory(at, LinkOption.NOFOLLOW_LINKS)) throw new Invalid("link_or_special", at.toString());
        while (!missing.isEmpty()) { Path next = missing.pop(); Files.createDirectory(next); syncDir(next.getParent().toFile()); }
    }
    static void syncDir(File dir) throws IOException { try (FileChannel channel = FileChannel.open(dir.toPath(), StandardOpenOption.READ)) { channel.force(true); } }
    static void move(File from, File to) throws IOException {
        Files.move(from.toPath(), to.toPath(), StandardCopyOption.ATOMIC_MOVE); syncDir(to.getParentFile());
        if (!from.getParentFile().equals(to.getParentFile())) syncDir(from.getParentFile());
    }
    /** Staged regular files are synced by the importer and their directory tree is synced once before commit. */
    static void movePayload(File from, File to) throws IOException {
        if (Files.exists(to.toPath(), LinkOption.NOFOLLOW_LINKS)) throw new Invalid("duplicate", to.toString());
        Files.move(from.toPath(), to.toPath(), StandardCopyOption.ATOMIC_MOVE);
    }
    interface Writer { void write(OutputStream out) throws IOException; }
    static void atomic(File target, String text) throws IOException {
        byte[] bytes = text.getBytes(StandardCharsets.UTF_8);
        if (target.getName().endsWith(".json") && bytes.length > JSON_LIMIT) throw new Invalid("metadata", "JSON exceeds 1 MiB: " + target.getName());
        atomic(target, out -> out.write(bytes));
    }
    /** Only publish into app-managed metadata/staging directories, never an original source folder. */
    static void atomic(File target, Writer writer) throws IOException {
        mkdir(target.getParentFile());
        Path temp = new File(target.getParentFile(), TEMP_PREFIX + newId()).toPath();
        boolean created = false;
        try {
            // Never open a pre-existing entry, including a hardlink or a planted old-style .tmp.
            try (FileChannel channel = FileChannel.open(temp, StandardOpenOption.CREATE_NEW, StandardOpenOption.WRITE, LinkOption.NOFOLLOW_LINKS)) {
                created = true; writer.write(java.nio.channels.Channels.newOutputStream(channel)); channel.force(true);
            }
            move(temp.toFile(), target);
        } finally { if (created) Files.deleteIfExists(temp); }
    }
    /** Called on the serialized operation queue, with no publication active in this managed directory. */
    static void reclaimTemps(File dir) throws IOException {
        if (!Files.exists(dir.toPath(), LinkOption.NOFOLLOW_LINKS)) return;
        if (!Files.isDirectory(dir.toPath(), LinkOption.NOFOLLOW_LINKS)) throw new Invalid("link_or_special", dir.toString());
        boolean changed = false;
        try (DirectoryStream<Path> entries = Files.newDirectoryStream(dir.toPath(), TEMP_PREFIX + "*")) {
            // delete() walks without FOLLOW_LINKS: a planted link is unlinked, never traversed.
            for (Path entry : entries) { delete(entry.toFile()); changed = true; }
        }
        if (changed) syncDir(dir);
    }
    static void delete(File root) throws IOException {
        if (!Files.exists(root.toPath(), LinkOption.NOFOLLOW_LINKS)) return;
        Files.walkFileTree(root.toPath(), new SimpleFileVisitor<Path>() {
            @Override public FileVisitResult visitFile(Path path, BasicFileAttributes attrs) throws IOException { Files.delete(path); return FileVisitResult.CONTINUE; }
            @Override public FileVisitResult postVisitDirectory(Path path, IOException error) throws IOException { if (error != null) throw error; Files.delete(path); return FileVisitResult.CONTINUE; }
        });
    }
    static MessageDigest digest() { try { return MessageDigest.getInstance("SHA-256"); } catch (NoSuchAlgorithmException impossible) { throw new AssertionError(impossible); } }
    static String hex(byte[] bytes) { StringBuilder s = new StringBuilder(bytes.length * 2); for (byte b : bytes) s.append(Character.forDigit((b & 255) >>> 4, 16)).append(Character.forDigit(b & 15, 16)); return s.toString(); }
    static String sha(String text) { return hex(digest().digest(text.getBytes(StandardCharsets.UTF_8))); }
    static String sha(File file, Cancel cancel) throws IOException {
        MessageDigest sha = digest(); byte[] buffer = new byte[64 << 10];
        try (InputStream in = Files.newInputStream(file.toPath(), LinkOption.NOFOLLOW_LINKS)) {
            for (int n; (n = in.read(buffer)) != -1;) { cancel.check(); sha.update(buffer, 0, n); }
        }
        return hex(sha.digest());
    }
    static String text(File file, int limit) throws IOException {
        if (Files.isSymbolicLink(file.toPath()) || file.length() > limit) throw new Invalid("metadata", file.toString());
        try (InputStream in = Files.newInputStream(file.toPath(), LinkOption.NOFOLLOW_LINKS)) {
            byte[] bytes = in.readNBytes(limit + 1); if (bytes.length > limit) throw new Invalid("metadata", "Metadata exceeds " + limit + " bytes");
            try { return StandardCharsets.UTF_8.newDecoder().onMalformedInput(CodingErrorAction.REPORT).decode(ByteBuffer.wrap(bytes)).toString(); }
            catch (CharacterCodingException bad) { throw new Invalid("metadata", "Invalid UTF-8"); }
        }
    }
    static Map<String, Object> read(File file) throws IOException { return object(parse(text(file, JSON_LIMIT))); }
    static Object parse(String text) throws IOException { return parse(text, JSON_LIMIT); }
    static Object parse(String text, int limit) throws IOException {
        if (text.length() > limit) throw new Invalid("metadata", "JSON exceeds " + limit + " characters");
        int depth = 0; boolean quoted = false, escape = false;
        for (int i = 0; i < text.length(); i++) { char c = text.charAt(i); if (quoted) { if (escape) escape = false; else if (c == '\\') escape = true; else if (c == '"') quoted = false; }
            else if (c == '"') quoted = true; else if ((c == '{' || c == '[') && ++depth > 24) throw new Invalid("metadata", "JSON nesting exceeds 24"); else if (c == '}' || c == ']') depth--; }
        try { return new SaveManager.Json(text, true).document(); } catch (RuntimeException bad) { throw new Invalid("metadata", bad.getMessage()); }
    }
    @SuppressWarnings("unchecked") static Map<String, Object> object(Object value) throws IOException {
        if (!(value instanceof Map)) throw new Invalid("metadata", "Expected object"); return (Map<String, Object>) value;
    }
    @SuppressWarnings("unchecked") static List<Object> list(Object value) throws IOException {
        if (!(value instanceof List)) throw new Invalid("metadata", "Expected array"); return (List<Object>) value;
    }
    static String string(Map<String, Object> map, String key) throws IOException { Object v = map.get(key); if (!(v instanceof String)) throw new Invalid("metadata", "Missing text: " + key); return (String) v; }
    static long number(Map<String, Object> map, String key) throws IOException { Object v = map.get(key); if (!(v instanceof Long)) throw new Invalid("metadata", "Missing integer: " + key); return (Long) v; }
    static boolean bool(Map<String, Object> map, String key) throws IOException { Object v = map.get(key); if (!(v instanceof Boolean)) throw new Invalid("metadata", "Missing boolean: " + key); return (Boolean) v; }
    static Map<String, Object> map(Object... pairs) { Map<String, Object> map = new LinkedHashMap<>(); for (int i = 0; i < pairs.length; i += 2) map.put((String) pairs[i], pairs[i + 1]); return map; }
    static String json(Object value) {
        if (value == null) return "null";
        if (value instanceof String) { StringBuilder s = new StringBuilder(); SaveManager.quote(s, (String) value); return s.toString(); }
        if (value instanceof Map) { StringBuilder s = new StringBuilder("{"); for (Map.Entry<?, ?> e : ((Map<?, ?>) value).entrySet()) { if (s.length() > 1) s.append(','); s.append(json(e.getKey())).append(':').append(json(e.getValue())); } return s.append('}').toString(); }
        if (value instanceof Collection) { StringBuilder s = new StringBuilder("["); for (Object e : (Collection<?>) value) { if (s.length() > 1) s.append(','); s.append(json(e)); } return s.append(']').toString(); }
        if (value instanceof Number || value instanceof Boolean) return value.toString();
        throw new IllegalArgumentException("Unsupported JSON value");
    }
    private ModFiles() { }
}
