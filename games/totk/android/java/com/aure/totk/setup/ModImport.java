package com.aure.totk.setup;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.security.MessageDigest;
import java.util.*;
import java.util.zip.*;

/** Streaming import primitives adapted from PR #58; a session stages source content, never replaces the catalog. */
final class ModImport {
    static final int MAX_FILES = 200_000, MAX_ENTRIES = 800_000, MAX_DEPTH = 32, MAX_PATH = 4095;
    static final long MAX_BYTES = 64L << 30, MIN_FREE = 256L << 20;
    static boolean junk(String name) { return name.startsWith(".") || name.equals("__MACOSX") || name.equalsIgnoreCase("desktop.ini") || name.equalsIgnoreCase("Thumbs.db"); }
    static boolean required(String path) {
        String p = path.toLowerCase(Locale.ROOT);
        return p.endsWith(".tkcl") || p.contains("/cheats/") || p.startsWith("cheats/") || p.endsWith(".tkch") || p.endsWith(".nso") || p.endsWith(".npdm")
                || p.endsWith(".dll") || p.endsWith(".exe") || p.endsWith(".sh") || p.endsWith(".bat") || p.endsWith(".so") || p.endsWith(".nro");
    }
    static final class Entry {
        final String path, sha; final long bytes;
        Entry(String path, String sha, long bytes) { this.path = path; this.sha = sha; this.bytes = bytes; }
    }
    static final class Session implements Closeable {
        final File staging, raw;
        final String source;
        final ModFiles.Cancel cancel;
        final ModFiles.Progress progress;
        final List<Entry> files = new ArrayList<>();
        final List<String> unsupported = new ArrayList<>();
        private final Set<String> entries = new HashSet<>();
        private final Set<String> directories = new HashSet<>(), outputs = new HashSet<>();
        private final byte[] buffer = new byte[64 << 10];
        long bytes; int ignored, count;
        interface Mover { boolean move(File from, File to, ModLocal.Node source) throws IOException; }
        Mover mover = (from, to, source) -> { File anchored = source == null ? from : new File(source.sourcePath); if (Files.isDirectory(anchored.toPath(), LinkOption.NOFOLLOW_LINKS)) ModFiles.move(anchored, to); else ModFiles.movePayload(anchored, to); return true; };
        void move(File from, File to) throws IOException { mover.move(from, to, null); }
        interface Check { void check() throws IOException; }
        Check beforeCommit = () -> {}, afterCommit = () -> {};
        boolean retained;
        boolean defaultPatches = true;
        File adoptedSource;
        Session(File version, String source, ModFiles.Cancel cancel, ModFiles.Progress progress) throws IOException {
            this.source = source; this.cancel = cancel; this.progress = progress;
            ModFiles.mkdir(version); staging = new File(version, ".installing-" + ModFiles.newId()); raw = new File(staging, "raw"); ModFiles.mkdir(raw);
        }
        private String entry(String path, boolean directory) throws IOException {
            cancel.check();
            path = ModFiles.path(path);
            if (++count > MAX_ENTRIES) throw new ModFiles.Invalid("too_many", "More than " + MAX_ENTRIES + " entries");
            if (!entries.add(path)) throw new ModFiles.Invalid("duplicate", path);
            String normalized = canonical(path);
            String[] parts = normalized.split("/");
            int content = contentAt(parts);
            if (content >= 0 && parts.length - content - 2 > MAX_DEPTH) throw new ModFiles.Invalid("bad_path", "Content depth exceeds 32: " + path);
            for (int i = 1; i < parts.length; i++) {
                String parent = String.join("/", Arrays.copyOf(parts, i));
                if (outputs.contains(parent)) throw new ModFiles.Invalid("collision", parent);
                directories.add(parent);
            }
            if (directory) { if (outputs.contains(normalized)) throw new ModFiles.Invalid("collision", normalized); directories.add(normalized); }
            else {
                if (directories.contains(normalized)) throw new ModFiles.Invalid("collision", normalized);
                if (!outputs.add(normalized)) throw new ModFiles.Invalid("duplicate", "Multiple source files map to " + normalized + "; romfs and romfslite use the same destination paths");
            }
            return path;
        }
        void directory(String path) throws IOException { entry(path, true); }
        private boolean wanted(String path) {
            String[] parts = path.split("/");
            String lower = path.toLowerCase(Locale.ROOT);
            if (lower.endsWith(".exe") || lower.endsWith(".dll") || lower.endsWith(".sh") || lower.endsWith(".bat") || lower.endsWith(".so")) return false;
            for (String part : parts) if (junk(part)) return false;
            if (contentPrefix(path) != null) return true;
            String name = parts[parts.length - 1];
            return name.equals("info.json") || name.endsWith(".tkproj") || name.equals("manifest.tsv");
        }
        /** Migration uses durable, journalled renames; only filesystems that cannot rename need a copy. */
        void addLegacy(String path, File source) throws IOException { ModLocal.file(source, node -> addLegacy(path, source, node)); }
        void addLegacy(String path, File source, ModLocal.Node node) throws IOException {
            node.regular();
            if (!wanted(path)) { try (InputStream in = node.stream()) { add(path, in); } return; }
            path = entry(path, false);
            if (files.size() == MAX_FILES || node.stat.st_size > MAX_BYTES - bytes) throw new ModFiles.Invalid("too_big", "Legacy import exceeds content limits");
            if (metadata(path) && node.stat.st_size > ModFiles.JSON_LIMIT || patch(path) && node.stat.st_size > 1 << 20) throw new ModFiles.Invalid("metadata", path + " exceeds 1 MiB");
            MessageDigest sha = ModFiles.digest(); long size = 0;
            try (InputStream in = node.stream()) {
                cancel.attach(in);
                for (int n; (n = in.read(buffer)) != -1;) { cancel.check(); bytes += n; size += n; if (bytes > MAX_BYTES) throw new ModFiles.Invalid("too_big", path); sha.update(buffer, 0, n); progress.update("Checking legacy files", bytes, files.size(), path); }
            } finally { cancel.attach(null); }
            if (metadata(path) && size > ModFiles.JSON_LIMIT || patch(path) && size > 1 << 20) throw new ModFiles.Invalid("metadata", path + " exceeds 1 MiB");
            String digest = ModFiles.hex(sha.digest());
            File target = ModFiles.child(raw, canonical(path)); ModFiles.mkdir(target.getParentFile());
            boolean renamed = mover.move(source, target, node);
            if (renamed) node.verifyMoved(target);
            else if (!ModFiles.sha(target, cancel).equals(digest)) throw new ModFiles.Invalid("source_changed", path);
            try (java.nio.channels.FileChannel channel = java.nio.channels.FileChannel.open(target.toPath(), StandardOpenOption.READ, LinkOption.NOFOLLOW_LINKS)) { channel.force(true); }
            files.add(new Entry(canonical(path), digest, size));
        }
        void add(String path, InputStream in) throws IOException { add(path, in, null); }
        private void add(String path, InputStream in, ZipEntry zip) throws IOException {
            path = entry(path, false);
            boolean take = wanted(path);
            if (take && files.size() == MAX_FILES) throw new ModFiles.Invalid("too_many", "More than " + MAX_FILES + " files");
            if (!take) { ignored++; if (unsupported.size() < 500 && required(path) && !Arrays.stream(path.split("/")).anyMatch(ModImport::junk)) unsupported.add(path); }
            File target = take ? ModFiles.child(raw, canonical(path)) : null;
            if (take) { ModFiles.mkdir(target.getParentFile()); space(); }
            MessageDigest sha = ModFiles.digest(); CRC32 crc = new CRC32(); long size = 0;
            try (java.nio.channels.FileChannel channel = take ? java.nio.channels.FileChannel.open(target.toPath(), StandardOpenOption.CREATE_NEW, StandardOpenOption.WRITE, LinkOption.NOFOLLOW_LINKS) : null;
                 OutputStream out = take ? java.nio.channels.Channels.newOutputStream(channel) : OutputStream.nullOutputStream()) {
                for (int n; (n = in.read(buffer)) != -1;) {
                    cancel.check(); if (n == 0) continue;
                    if (n > MAX_BYTES - bytes) throw new ModFiles.Invalid("too_big", "Decoded content exceeds 64 GiB");
                    bytes += n; size += n;
                    if ((bytes >>> 26) != ((bytes - n) >>> 26)) space();
                    if (take && metadata(path) && size > ModFiles.JSON_LIMIT) throw new ModFiles.Invalid("metadata", path + " exceeds 1 MiB");
                    if (take && patch(path) && size > 1 << 20) throw new ModFiles.Invalid("patch_limit", path + " exceeds 1 MiB");
                    out.write(buffer, 0, n); sha.update(buffer, 0, n); crc.update(buffer, 0, n);
                    progress.update("Copying", bytes, files.size(), path);
                }
                if (take) channel.force(true);
            } catch (FileAlreadyExistsException duplicate) { throw new ModFiles.Invalid("duplicate", path); }
            if (zip != null && (size != zip.getSize() || crc.getValue() != zip.getCrc())) throw new ModFiles.Invalid("bad_zip", "CRC or size mismatch: " + path);
            if (take) files.add(new Entry(canonical(path), ModFiles.hex(sha.digest()), size));
        }
        private void space() throws IOException { if (staging.getUsableSpace() < MIN_FREE) throw new ModFiles.Invalid("no_space", "Keep 256 MiB free on the selected game storage"); }
        @Override public void close() throws IOException { if (!retained) ModFiles.delete(staging); }
    }
    static boolean metadata(String path) { return path.endsWith(".json") || path.endsWith(".tkproj"); }
    static boolean patch(String path) { String p = path.toLowerCase(Locale.ROOT); return p.endsWith(".ips") || p.endsWith(".ips32") || p.endsWith(".pchtxt"); }
    static boolean romfs(String name) { return name.equalsIgnoreCase("romfs") || name.equalsIgnoreCase("romfslite"); }
    static String layout(String name) { return romfs(name) ? name.toLowerCase(Locale.ROOT) : name.equalsIgnoreCase("exefs") ? "exefs" : name.equalsIgnoreCase("romfs_ext") ? "romfs_ext" : ""; }
    static int contentAt(String[] parts) {
        for (int i = 0; i < parts.length; i++) {
            if (parts[i].equals("options") && i + 1 < parts.length) { i += 2; continue; }
            if (!layout(parts[i]).isEmpty()) return i;
        }
        return -1;
    }
    static String contentPrefix(String path) {
        String[] parts = path.split("/"); int at = contentAt(parts);
        if (at >= 0 && at < parts.length - 1) return String.join("/", Arrays.copyOf(parts, at));
        for (int i = 0; i < parts.length - 2; i++) if (parts[i].equals("exefs_patches")) return String.join("/", Arrays.copyOf(parts, i + 2));
        return null;
    }
    static String canonical(String path) {
        String[] parts = path.split("/"); int at = contentAt(parts); if (at >= 0) parts[at] = parts[at].toLowerCase(Locale.ROOT);
        if (at >= 0 && parts[at].equals("romfslite")) parts[at] = "romfs";
        return String.join("/", parts);
    }
    static void addTree(Session session, File root, boolean selectedRomfs) throws IOException {
        addTree(session, root, selectedRomfs, false);
    }
    static void addTree(Session session, File root, boolean selectedRomfs, boolean legacyMoves) throws IOException {
        ModLocal.tree(session, root, selectedRomfs, legacyMoves);
    }
    /** ZipFile needs seekable bytes to authenticate Unix types in the central directory before any extraction. */
    static void addZip(Session session, InputStream source) throws IOException {
        File archive = new File(session.staging, "source.zip");
        try {
            ModFiles.atomic(archive, out -> {
              try (BufferedInputStream in = new BufferedInputStream(source)) {
                session.cancel.attach(source);
                in.mark(4); byte[] magic = in.readNBytes(4); in.reset();
                if (Arrays.equals(magic, new byte[]{'T', 'K', 'P', 'K'})) throw new ModFiles.Invalid("tkcl", "Native changelogs are not full files. Export full-file output or obtain a source folder/ZIP.");
                if (magic.length != 4 || magic[0] != 'P' || magic[1] != 'K' || magic[2] != 3 && magic[2] != 5 || magic[3] != 4 && magic[3] != 6) throw new ModFiles.Invalid("bad_zip", "Not a ZIP archive");
                long size = 0;
                for (int n; (n = in.read(session.buffer)) != -1;) { session.cancel.check(); size += n; if (size > MAX_BYTES) throw new ModFiles.Invalid("too_big", "Archive exceeds 64 GiB"); session.space(); out.write(session.buffer, 0, n); session.progress.update("Reading archive", size, 0, session.source); }
              } finally { session.cancel.attach(null); }
            });
            checkDirectory(archive, session.cancel);
            try (ZipFile zip = new ZipFile(archive)) {
                for (Enumeration<? extends ZipEntry> all = zip.entries(); all.hasMoreElements();) {
                    ZipEntry e = all.nextElement(); String path = e.getName();
                    if (e.isDirectory()) { session.directory(path.substring(0, path.length() - 1)); continue; }
                    try (InputStream in = zip.getInputStream(e)) { session.cancel.attach(in); session.add(path, in, e); }
                    finally { session.cancel.attach(null); }
                }
            }
        } catch (ZipException | EOFException bad) { throw new ModFiles.Invalid("bad_zip", bad.getMessage()); }
        finally { Files.deleteIfExists(archive.toPath()); }
    }
    private static int u16(RandomAccessFile f) throws IOException { return f.readUnsignedByte() | f.readUnsignedByte() << 8; }
    private static long u32(RandomAccessFile f) throws IOException { return u16(f) | (long) u16(f) << 16; }
    private static long u64(RandomAccessFile f) throws IOException { long lo = u32(f), hi = u32(f); if (hi > 0x7fffffffL) throw new ModFiles.Invalid("bad_zip", "ZIP64 overflow"); return lo | hi << 32; }
    private static long extras(RandomAccessFile f, long start, int length, boolean size64, boolean compressed64, boolean offset64, long local) throws IOException {
        long end = start + length; f.seek(start);
        while (f.getFilePointer() < end) {
            if (end - f.getFilePointer() < 4) throw new ModFiles.Invalid("bad_zip", "Truncated extra field");
            int kind = u16(f), size = u16(f); long data = f.getFilePointer(), next = data + size;
            if (next > end) throw new ModFiles.Invalid("bad_zip", "Extra field bounds");
            if (kind == 0x000d && size > 12) throw new ModFiles.Invalid("link_or_special", "Unix ZIP link extra field");
            if (kind == 0x756e) {
                if (size < 14) throw new ModFiles.Invalid("bad_zip", "ASi Unix extra field");
                f.seek(data + 4); int type = u16(f) & 0170000;
                if (size > 14 || type != 0 && type != 0100000 && type != 0040000) throw new ModFiles.Invalid("link_or_special", "ASi Unix ZIP link extra field");
            }
            if (kind == 1 && offset64) {
                long at = data + (size64 ? 8 : 0) + (compressed64 ? 8 : 0);
                if (at + 8 > next) throw new ModFiles.Invalid("bad_zip", "ZIP64 entry offset");
                f.seek(at); local = u64(f); offset64 = false;
            }
            f.seek(next);
        }
        if (offset64) throw new ModFiles.Invalid("bad_zip", "Missing ZIP64 entry offset");
        return local;
    }
    private static void checkDirectory(File archive, ModFiles.Cancel cancel) throws IOException {
        try (RandomAccessFile f = new RandomAccessFile(archive, "r")) {
            long end = -1;
            for (long p = f.length() - 22, min = Math.max(0, p - 65535); p >= min; p--) {
                f.seek(p); if (u32(f) == 0x06054b50L) { f.seek(p + 20); if (p + 22 + u16(f) == f.length()) { end = p; break; } }
            }
            if (end < 0) throw new ModFiles.Invalid("bad_zip", "Missing end directory");
            f.seek(end + 4); if (u16(f) != 0 || u16(f) != 0) throw new ModFiles.Invalid("bad_zip", "Split archives unsupported");
            long diskCount = u16(f), count = u16(f), size = u32(f), start = u32(f), directoryEnd = end;
            if (count == 65535 || size == 0xffffffffL || start == 0xffffffffL) {
                if (end < 20) throw new ModFiles.Invalid("bad_zip", "Missing ZIP64 locator");
                f.seek(end - 20); if (u32(f) != 0x07064b50L || u32(f) != 0) throw new ModFiles.Invalid("bad_zip", "ZIP64 locator");
                long z64 = u64(f); if (u32(f) != 1 || z64 > end - 56) throw new ModFiles.Invalid("bad_zip", "ZIP64 bounds");
                f.seek(z64); if (u32(f) != 0x06064b50L) throw new ModFiles.Invalid("bad_zip", "ZIP64 directory");
                long recordSize = u64(f); if (recordSize < 44 || z64 + 12 + recordSize != end - 20) throw new ModFiles.Invalid("bad_zip", "ZIP64 size");
                f.seek(z64 + 16); if (u32(f) != 0 || u32(f) != 0) throw new ModFiles.Invalid("bad_zip", "Split ZIP64");
                diskCount = u64(f); count = u64(f); size = u64(f); start = u64(f); directoryEnd = z64;
            }
            if (count == 0 || count > MAX_ENTRIES || diskCount != count || start < 0 || size > 256L << 20 || start > directoryEnd || size != directoryEnd - start)
                throw new ModFiles.Invalid("bad_zip", "Directory bounds or entry limit");
            f.seek(start);
            for (long i = 0; i < count; i++) {
                cancel.check(); long at = f.getFilePointer();
                if (at > directoryEnd - 46 || u32(f) != 0x02014b50L) throw new ModFiles.Invalid("bad_zip", "Central entry");
                int made = u16(f); f.seek(at + 8); int flags = u16(f); if ((flags & 1) != 0) throw new ModFiles.Invalid("bad_zip", "Encrypted archive");
                f.seek(at + 28); int name = u16(f), extra = u16(f), comment = u16(f), disk = u16(f); f.seek(at + 38); long attrs = u32(f);
                int type = (int) (attrs >>> 16) & 0170000;
                if (disk != 0 || (made >>> 8 == 3 && type != 0 && type != 0100000 && type != 0040000)) throw new ModFiles.Invalid("link_or_special", "Archive entry " + i);
                long next = at + 46 + name + extra + comment; if (next > directoryEnd || name == 0) throw new ModFiles.Invalid("bad_zip", "Entry length");
                f.seek(at + 20); boolean compressed64 = u32(f) == 0xffffffffL, size64 = u32(f) == 0xffffffffL;
                f.seek(at + 42); long local = u32(f);
                local = extras(f, at + 46 + name, extra, size64, compressed64, local == 0xffffffffL, local);
                if (local > start - 30) throw new ModFiles.Invalid("bad_zip", "Local entry bounds");
                f.seek(local); if (u32(f) != 0x04034b50L) throw new ModFiles.Invalid("bad_zip", "Local entry");
                f.seek(local + 26); int localName = u16(f), localExtra = u16(f);
                if (local + 30 + localName + localExtra > start) throw new ModFiles.Invalid("bad_zip", "Local extra bounds");
                extras(f, local + 30 + localName, localExtra, false, false, false, 0);
                f.seek(next);
            }
            if (f.getFilePointer() != directoryEnd) throw new ModFiles.Invalid("bad_zip", "Directory trailing data");
        }
    }
    private ModImport() { }
}
