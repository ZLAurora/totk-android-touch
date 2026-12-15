package com.aure.totk.setup;

import android.content.ContentResolver;
import android.content.Context;
import android.database.Cursor;
import android.net.Uri;
import android.os.Bundle;
import android.os.CancellationSignal;
import android.os.ParcelFileDescriptor;
import android.provider.DocumentsContract;
import java.io.*;
import java.util.*;

/** SAF is an import source only. Provider identifiers and display names never become trusted absolute paths. */
final class ModDocuments {
    private static final String[] COLUMNS = {DocumentsContract.Document.COLUMN_DOCUMENT_ID, DocumentsContract.Document.COLUMN_DISPLAY_NAME, DocumentsContract.Document.COLUMN_MIME_TYPE};
    static String name(ContentResolver resolver, Uri uri, boolean tree) throws IOException {
        Uri document = tree ? DocumentsContract.buildDocumentUriUsingTree(uri, DocumentsContract.getTreeDocumentId(uri)) : uri;
        try (Cursor cursor = resolver.query(document, COLUMNS, null, null, null)) {
            if (cursor == null || !cursor.moveToFirst() || cursor.isNull(1)) throw new IOException("The selected source cannot be identified");
            return cursor.getString(1);
        } catch (RuntimeException denied) { throw new IOException("The selected source is unavailable: " + denied.getMessage(), denied); }
    }
    static void stage(Context context, Uri uri, boolean tree, ModImport.Session session) throws IOException {
        ContentResolver resolver = context.getContentResolver();
        if (!tree) {
            CancellationSignal signal = new CancellationSignal(); session.cancel.signal(signal::cancel);
            try { ModImport.addZip(session, open(resolver, uri, signal)); } finally { session.cancel.signal(null); }
            return;
        }
        String rootName = name(resolver, uri, true);
        String prefix = ModImport.layout(rootName);
        CancellationSignal signal = new CancellationSignal(); session.cancel.signal(signal::cancel);
        try { walk(resolver, uri, DocumentsContract.getTreeDocumentId(uri), prefix, session, new HashSet<>(), signal, 0); }
        finally { session.cancel.signal(null); }
    }
    private static InputStream open(ContentResolver resolver, Uri uri, CancellationSignal signal) throws IOException {
        ParcelFileDescriptor fd = resolver.openFileDescriptor(uri, "r", signal); if (fd == null) throw new IOException("The source cannot be opened");
        return new ParcelFileDescriptor.AutoCloseInputStream(fd);
    }
    private static void complete(Cursor cursor) throws IOException {
        Bundle extras = cursor.getExtras();
        if (extras != null && (extras.getBoolean(DocumentsContract.EXTRA_LOADING) || extras.getString(DocumentsContract.EXTRA_ERROR) != null)) throw new IOException("The provider returned an incomplete folder listing");
    }
    private static void walk(ContentResolver resolver, Uri tree, String id, String path, ModImport.Session session, Set<String> seen, CancellationSignal signal, int depth) throws IOException {
        session.cancel.check(); if (depth > ModImport.MAX_DEPTH + 8 || seen.size() >= ModImport.MAX_ENTRIES || !seen.add(id)) throw new ModFiles.Invalid("provider_cycle", "Repeated document ID or folder limit: " + path);
        Uri children = DocumentsContract.buildChildDocumentsUriUsingTree(tree, id);
        try (Cursor cursor = resolver.query(children, COLUMNS, null, null, null, signal)) {
            if (cursor == null) throw new IOException("Cannot list " + path); complete(cursor);
            while (cursor.moveToNext()) {
                session.cancel.check(); if (cursor.isNull(0) || cursor.isNull(1) || cursor.isNull(2)) throw new IOException("Incomplete provider entry in " + path);
                String child = cursor.getString(0), name = cursor.getString(1), mime = cursor.getString(2);
                ModFiles.path(name); if (name.contains("/")) throw new ModFiles.Invalid("bad_path", "Provider name contains a separator");
                String at = path.isEmpty() ? name : path + "/" + name;
                if (DocumentsContract.Document.MIME_TYPE_DIR.equals(mime)) { session.directory(at); walk(resolver, tree, child, at, session, seen, signal, depth + 1); }
                else {
                    if (seen.size() >= ModImport.MAX_ENTRIES || !seen.add(child)) throw new ModFiles.Invalid("provider_cycle", at);
                    try (InputStream in = open(resolver, DocumentsContract.buildDocumentUriUsingTree(tree, child), signal)) { session.cancel.attach(in); session.add(at, in); }
                    finally { session.cancel.attach(null); }
                }
            }
            complete(cursor);
        } catch (RuntimeException unavailable) { throw new IOException("Cannot completely read " + path + ": " + unavailable.getMessage(), unavailable); }
    }
    private ModDocuments() { }
}
