"""Host JVM exercises of the production mod importer (synthetic payloads only)."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import unittest
import zipfile
from mod_local_host import sources as local_sources, JAVA_FLAGS

ROOT = Path(__file__).resolve().parents[1]
JAVA = ROOT / 'games/totk/android/java/com/aure/totk/setup'
PROBE = r'''package com.aure.totk.setup;
import java.io.*;
import java.nio.file.*;
public class ModImportProbe {
  public static void main(String[] args) throws Exception {
    File version = new File(args[1]); ModFiles.Cancel cancel = new ModFiles.Cancel();
    try (ModImport.Session s = new ModImport.Session(version, "source", cancel, (p,b,n,d)->{})) {
      if (args[0].equals("cancel")) { s.add("romfs/new", new ByteArrayInputStream(new byte[]{1})); cancel.cancel(); s.add("romfs/other", new ByteArrayInputStream(new byte[]{2})); }
      else if (args[0].equals("zip")) ModImport.addZip(s, new FileInputStream(args[2]));
      else if (args[0].startsWith("race")) {
        File root = new File(args[2]), romfs = new File(root, "romfs"), held = new File(root, "held"), outside = new File(root.getParentFile(), "outside");
        android.system.Os.beforeOpen = p -> { if(p.endsWith("/payload")) { android.system.Os.beforeOpen=null; try { Files.move(romfs.toPath(),held.toPath());Files.createSymbolicLink(romfs.toPath(),outside.toPath()); } catch(IOException e) {throw new java.io.UncheckedIOException(e);} } };
        ModImport.addTree(s, root, false, args[0].equals("race-legacy"));
      }
      else ModImport.addTree(s, new File(args[2]), args[0].equals("romfs"));
      for (ModImport.Entry e : s.files) System.out.println(e.path + "\t" + e.bytes + "\t" + e.sha);
    } catch (IOException bad) { System.err.println(bad.getMessage()); System.exit(7); }
  }
}'''


class ModImportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not shutil.which('javac') or not shutil.which('java'):
            raise unittest.SkipTest('host JDK required')
        cls.temp = tempfile.TemporaryDirectory(prefix='mod-import-')
        cls.addClassCleanup(cls.temp.cleanup)
        cls.work = Path(cls.temp.name)
        probe = cls.work / 'ModImportProbe.java'
        probe.write_text(PROBE)
        cls.classes = cls.work / 'classes'
        subprocess.run(['javac', '--release', '17', '-d', str(cls.classes), str(probe), *local_sources(cls.work),
                        *map(str, (JAVA / p for p in ('ModLocal.java', 'ModImport.java', 'ModFiles.java', 'SaveManager.java', 'Settings.java', 'GameLock.java')))],
                       check=True, text=True, timeout=30)

    def setUp(self):
        self.case = Path(tempfile.mkdtemp(dir=self.work))
        self.version = self.case / 'mods/v143'
        self.version.mkdir(parents=True)
        self.previous = self.version / 'previous/base/romfs/file'
        self.previous.parent.mkdir(parents=True)
        self.previous.write_bytes(b'unchanged')

    def run_import(self, source, mode='zip', error=None):
        p = subprocess.run(['java', *JAVA_FLAGS, '-cp', str(self.classes), 'com.aure.totk.setup.ModImportProbe', mode,
                            str(self.version), str(source)], text=True, capture_output=True, timeout=15)
        self.assertEqual(p.returncode, 7 if error else 0, p.stderr)
        if error:
            self.assertIn(error, p.stderr)
        self.assertEqual(self.previous.read_bytes(), b'unchanged')
        self.assertEqual(sorted(p.name for p in self.version.iterdir()), ['previous'])
        return p.stdout

    def archive(self, entries):
        path = self.case / 'source.zip'
        with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
            for name, data in entries:
                z.writestr(name, data)
        return path

    def test_folder_zip_parity_and_explicit_romfs_tree(self):
        entries = [('Wrapper/romfs/Pack/a', b'abc'), ('Wrapper/exefs/mod.pchtxt', b'patch')]
        tree = self.case / 'tree'
        for name, data in entries:
            file = tree / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(data)
        zipped = self.run_import(self.archive(entries))
        folder = self.run_import(tree, 'tree')
        self.assertEqual(sorted(zipped.splitlines()), sorted(folder.splitlines()))
        self.assertIn('romfs/Pack/a\t3\t', self.run_import(tree / 'Wrapper/romfs', 'romfs'))
        lite = self.archive([('wrapper/romfslite/Pack/new', b'lite')])
        self.assertIn('wrapper/romfs/Pack/new\t4\t', self.run_import(lite))

    def test_validates_wrappers_and_ignored_entries_before_layout(self):
        for path in ('../mod/romfs/a', '/mod/romfs/a', 'C:/mod/romfs/a', 'bad/../romfs/a',
                     'junk/../../readme', 'mod\\romfs/a', 'bad\tname/romfs/a', 'a/./romfs/f'):
            with self.subTest(path=path):
                self.run_import(self.archive([(path, b'x')]), error='bad_path')

    def test_canonical_romfs_collision_preserves_folder_originals(self):
        tree = self.case / 'tree'
        for layout in ('romfs', 'romfslite'):
            file = tree / layout / 'Pack/a'
            file.parent.mkdir(parents=True)
            file.write_bytes(layout.encode())
        self.run_import(tree, 'tree', 'romfs and romfslite use the same destination paths')
        for layout in ('romfs', 'romfslite'):
            self.assertEqual((tree / layout / 'Pack/a').read_bytes(), layout.encode())
        for entries in ([('romfs/Pack/a', b'first'), ('romfslite/Pack/a', b'second')],
                        [('romfslite/Pack/a', b'first'), ('romfs/Pack/a', b'second')]):
            self.run_import(self.archive(entries), error='romfs and romfslite use the same destination paths')
        self.run_import(self.archive([('romfs/Pack/a', b'a'), ('romfslite/Pack/a/b', b'b')]), error='collision')

    def test_duplicates_case_aliases_and_file_directory_collisions(self):
        for entries in ([('romfs/a', b'a'), ('romfs/a', b'b')],
                        [('ROMFS/a', b'a'), ('romfs/a', b'b')],
                        [('romfs/a', b'a'), ('romfs/a/b', b'b')]):
            self.run_import(self.archive(entries), error='duplicate' if entries[0][0].lower() == entries[1][0].lower() else 'collision')

    def test_rejects_unix_zip_symlink_and_local_special_file(self):
        z = self.case / 'link.zip'
        with zipfile.ZipFile(z, 'w') as out:
            info = zipfile.ZipInfo('romfs/link'); info.create_system = 3; info.external_attr = (0o120777 << 16)
            out.writestr(info, 'target')
        self.run_import(z, error='link_or_special')
        tree = self.case / 'tree'; (tree / 'romfs').mkdir(parents=True)
        (tree / 'romfs/link').symlink_to(self.previous)
        self.run_import(tree, 'tree', 'link_or_special')
        (tree / 'romfs/link').unlink(); os.mkfifo(tree / 'romfs/fifo')
        self.run_import(tree, 'tree', 'link_or_special')

    def test_local_hardlinks_and_ancestor_swaps(self):
        tree = self.case / 'tree'; (tree / 'romfs').mkdir(parents=True)
        source = tree / 'romfs/payload'; source.write_bytes(b'original')
        os.link(source, self.case / 'alias')
        self.run_import(tree, 'tree', 'link_or_special')
        (self.case / 'alias').unlink()
        outside = self.case / 'outside'; outside.mkdir(); (outside / 'payload').write_bytes(b'secret')
        result = self.run_import(tree, 'race')
        import hashlib
        self.assertIn(hashlib.sha256(b'original').hexdigest(), result)
        self.assertNotIn(hashlib.sha256(b'secret').hexdigest(), result)
        linked = self.case / 'ancestor'; linked.symlink_to(outside, target_is_directory=True)
        self.run_import(linked, 'tree', 'link_or_special')
        legacy = self.case / 'legacy'; (legacy / 'romfs').mkdir(parents=True)
        (legacy / 'romfs/payload').write_bytes(b'original')
        self.assertIn(hashlib.sha256(b'original').hexdigest(), self.run_import(legacy, 'race-legacy'))
        self.assertEqual((outside / 'payload').read_bytes(), b'secret')

    def test_zip_hardlink_extras_in_central_and_local_headers(self):
        import struct
        for kind, body in ((0x000d, b'\0' * 12 + b'target'), (0x756e, b'\0' * 4 + struct.pack('<H', 0o100644) + b'\0' * 8 + b'target')):
            for local_only in (False, True):
                with self.subTest(kind=kind, local_only=local_only):
                    path = self.case / 'hardlink.zip'
                    info = zipfile.ZipInfo('romfs/link'); info.extra = struct.pack('<HH', kind, len(body)) + body
                    with zipfile.ZipFile(path, 'w') as archive: archive.writestr(info, b'bytes')
                    if local_only:
                        data = bytearray(path.read_bytes()); central = data.index(b'PK\x01\x02')
                        extra = central + 46 + len(info.filename)
                        data[extra:extra + 2] = struct.pack('<H', 0xcafe); path.write_bytes(data)
                    self.run_import(path, error='link_or_special')

    def test_truncated_zip_and_crc_failure_never_install(self):
        z = self.archive([('romfs/a', b'hello')]); data = z.read_bytes(); z.write_bytes(data[:-8])
        self.run_import(z, error='bad_zip')
        z = self.archive([('romfs/a', b'hello')]); data = bytearray(z.read_bytes())
        central = data.index(b'PK\x01\x02'); data[central + 16] ^= 1; z.write_bytes(data)
        self.run_import(z, error='bad_zip')

    def test_depth_metadata_patch_limits_and_cancel(self):
        self.run_import(self.archive([('/'.join(['wrapper'] * 43) + '/romfs/a', b'a')]), error='bad_path')
        self.run_import(self.archive([('options/g/info.json', b'x' * ((1 << 20) + 1))]), error='metadata')
        self.run_import(self.archive([('exefs/a.ips', b'x' * ((1 << 20) + 1))]), error='patch_limit')
        self.run_import(self.case, 'cancel', 'cancelled')


if __name__ == '__main__':
    unittest.main()
