package com.aure.totk.setup;

import android.os.ParcelFileDescriptor;
import android.system.ErrnoException;
import android.system.Os;
import android.system.OsConstants;
import android.system.StructStat;
import java.io.*;
import java.nio.file.*;

/** Linux descriptor-relative source reads. Only our own live directory descriptors are followed through procfs. */
final class ModLocal {
    interface Reader { void read(Node node) throws IOException; }
    static final class Node implements Closeable {
        final ParcelFileDescriptor fd;
        final StructStat stat;
        final String sourcePath;
        Node(String path) throws IOException {
            sourcePath = path;
            try {
                FileDescriptor opened = Os.open(path, OsConstants.O_RDONLY | OsConstants.O_CLOEXEC | OsConstants.O_NOFOLLOW | OsConstants.O_NONBLOCK, 0);
                try { fd = ParcelFileDescriptor.dup(opened); } finally { Os.close(opened); }
                try { stat = Os.fstat(fd.getFileDescriptor()); }
                catch (ErrnoException failed) { fd.close(); throw failed; }
            } catch (ErrnoException failed) { throw new ModFiles.Invalid("link_or_special", path + ": " + failed.getMessage()); }
        }
        String path() { return "/proc/self/fd/" + fd.getFd(); }
        boolean directory() { return OsConstants.S_ISDIR(stat.st_mode); }
        void regular() throws IOException {
            if (!OsConstants.S_ISREG(stat.st_mode) || stat.st_nlink != 1) throw new ModFiles.Invalid("link_or_special", "Source must be a regular file with exactly one link");
        }
        InputStream stream() throws IOException { return new ParcelFileDescriptor.AutoCloseInputStream(ParcelFileDescriptor.dup(fd.getFileDescriptor())); }
        void verifyMoved(File target) throws IOException {
            try {
                StructStat after = Os.lstat(target.getPath());
                if (after.st_dev != stat.st_dev || after.st_ino != stat.st_ino || after.st_nlink != 1) throw new ModFiles.Invalid("source_changed", target.toString());
            } catch (ErrnoException failed) { throw new IOException(failed); }
        }
        @Override public void close() throws IOException { fd.close(); }
    }
    private static Node directory(File directory) throws IOException {
        Path absolute = directory.toPath().toAbsolutePath();
        Node current = new Node(absolute.getRoot().toString());
        try {
            for (Path part : absolute) {
                String name = part.toString(); ModFiles.path(name);
                Node next = new Node(current.path() + "/" + name);
                if (!next.directory()) { next.close(); throw new ModFiles.Invalid("link_or_special", absolute.toString()); }
                current.close(); current = next;
            }
            return current;
        } catch (IOException | RuntimeException failed) { current.close(); throw failed; }
    }
    static void file(File source, Reader reader) throws IOException {
        File absolute = source.getAbsoluteFile(); ModFiles.path(absolute.getName());
        try (Node parent = directory(absolute.getParentFile()); Node file = new Node(parent.path() + "/" + absolute.getName())) { file.regular(); reader.read(file); }
    }
    static void tree(ModImport.Session session, File root, boolean romfs, boolean legacy) throws IOException {
        try (Node directory = directory(root)) { walk(session, root, directory, romfs ? "romfs" : ModImport.layout(root.getName()), legacy, 0); }
    }
    private static void walk(ModImport.Session session, File source, Node directory, String prefix, boolean legacy, int depth) throws IOException {
        session.cancel.check(); if (depth > ModImport.MAX_DEPTH + 8) throw new ModFiles.Invalid("bad_path", prefix);
        try (DirectoryStream<Path> listing = Files.newDirectoryStream(Path.of(directory.path()))) {
            for (Path child : listing) {
                session.cancel.check(); String name = child.getFileName().toString(); ModFiles.path(name);
                String path = prefix.isEmpty() ? name : prefix + "/" + name;
                try (Node node = new Node(directory.path() + "/" + name)) {
                    if (node.directory()) { session.directory(path); walk(session, new File(source, name), node, path, legacy, depth + 1); }
                    else {
                        node.regular();
                        if (legacy) session.addLegacy(path, new File(source, name), node);
                        else try (InputStream in = node.stream()) { session.cancel.attach(in); session.add(path, in); }
                        finally { session.cancel.attach(null); }
                    }
                }
            }
        } catch (DirectoryIteratorException incomplete) { throw incomplete.getCause(); }
    }
    private ModLocal() { }
}
