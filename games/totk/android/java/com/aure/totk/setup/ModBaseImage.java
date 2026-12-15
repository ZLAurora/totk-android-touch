package com.aure.totk.setup;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.*;

/** Reads only referenced byte ranges from the installed verified RomFS; never extracts or duplicates it. */
final class ModBaseImage implements Closeable {
    private final File root;
    private final RandomAccessFile index;
    private final long count, strings, partSize, imageSize;
    private final List<File> parts = new ArrayList<>();
    private final Map<String, String> originals = new HashMap<>();
    private final ModFiles.Cancel cancel;
    private final byte[] buffer = new byte[64 << 10];
    ModBaseImage(File game, ModFiles.Cancel cancel) throws IOException {
        this.cancel = cancel; root = new File(game, "extracted/v143/romfs");
        index = new RandomAccessFile(ModFiles.child(root, "runtime-index.bin"), "r");
        try {
            byte[] magic = new byte[8]; index.readFully(magic);
            count = le64(index); strings = le64(index);
            if (!Arrays.equals(magic, "TOTKRFS1".getBytes(StandardCharsets.US_ASCII)) || count < 0 || count > 4_000_000 || strings != 24 + count * 24 || strings > index.length() || index.length() > 256L << 20)
                throw new ModFiles.Invalid("base_index", "Re-verify game data: invalid RomFS index");
            File whole = ModFiles.child(root, "romfs.bin");
            if (whole.isFile()) { parts.add(whole); partSize = whole.length(); imageSize = partSize; }
            else {
                long sum = 0, stride = 0;
                for (int i = 0; i < 1000; i++) {
                    File part = ModFiles.child(root, String.format(Locale.ROOT, "romfs.bin.%03d", i));
                    if (!part.isFile()) break;
                    if (i == 0) stride = part.length();
                    if (stride == 0 || part.length() > stride || i > 0 && parts.get(i - 1).length() != stride) throw new ModFiles.Invalid("base_image", "Invalid RomFS parts");
                    parts.add(part); sum = Math.addExact(sum, part.length());
                }
                if (parts.isEmpty()) throw new ModFiles.Invalid("base_image", "Verified RomFS image is missing");
                partSize = stride; imageSize = sum;
            }
        } catch (IOException | RuntimeException bad) { index.close(); throw bad; }
    }
    private static long le32(RandomAccessFile f) throws IOException { return Integer.toUnsignedLong(Integer.reverseBytes(f.readInt())); }
    private static long le64(RandomAccessFile f) throws IOException { return Long.reverseBytes(f.readLong()); }
    private String name(long row) throws IOException {
        index.seek(24 + row * 24 + 16); long off = le32(index), length = le32(index);
        if (length < 2 || length > ModImport.MAX_PATH + 1 || off > index.length() - strings || length > index.length() - strings - off)
            throw new ModFiles.Invalid("base_index", "Name bounds");
        byte[] name = new byte[(int) length]; index.seek(strings + off); index.readFully(name);
        if (name[name.length - 1] != 0) throw new ModFiles.Invalid("base_index", "Unterminated name");
        return ModFiles.path(new String(name, 0, name.length - 1, StandardCharsets.UTF_8));
    }
    String original(String path) throws IOException {
        String known = originals.get(path); if (known != null) return known;
        long lo = 0, hi = count;
        while (lo < hi) {
            cancel.check(); long mid = lo + (hi - lo) / 2; int cmp = ModFiles.UTF8.compare(name(mid), path);
            if (cmp < 0) lo = mid + 1; else hi = mid;
        }
        if (lo == count || !name(lo).equals(path)) { originals.put(path, "-"); return "-"; }
        index.seek(24 + lo * 24); long off = le64(index), size = le64(index);
        if (off < 0 || size < 0 || off > imageSize || size > imageSize - off) throw new ModFiles.Invalid("base_index", "Original range outside image: " + path);
        java.security.MessageDigest sha = ModFiles.digest();
        while (size > 0) {
            cancel.check(); int part = (int) (off / partSize); long within = off % partSize, left = Math.min(size, parts.get(part).length() - within);
            try (RandomAccessFile in = new RandomAccessFile(parts.get(part), "r")) {
                in.seek(within);
                while (left > 0) { cancel.check(); int n = in.read(buffer, 0, (int) Math.min(left, buffer.length)); if (n <= 0) throw new EOFException("Original ends early: " + path); sha.update(buffer, 0, n); left -= n; size -= n; off += n; }
            }
        }
        String result = ModFiles.hex(sha.digest()); originals.put(path, result); return result;
    }
    @Override public void close() throws IOException { index.close(); }
}
