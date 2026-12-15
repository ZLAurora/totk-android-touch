"""Exact sidecar fixtures; optional real-main regeneration uses the production emitter."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
RW = ROOT / 'games/totk/android/setup/rewrite'
PINS = json.loads((ROOT / 'games/totk/assets/expected-v1.4.3.json').read_text())


class ModSafetyTests(unittest.TestCase):
    def test_exact_spans_and_unchanged_images_tables(self):
        source = r'''
#include "tables.c"
#include <assert.h>
const char *const rw_tsv_names[6]={"fixups","gates","sites","cuts","params","obs"};
int main(int argc,char **argv) {
 (void)argc; char err[512]="",sha[65],path[4096];uint8_t img[4096]={0},before[4096],hdr[256]={0};
 wr32(img+4,0x200);memcpy(img+0x200,"MOD0",4);wr32(img+0x204,0x40);
 wr32(img+0x300,4);wr32(img+0x304,20);wr32(img+0x308,3);memcpy(img+0x30c,"GNU",4);
 mods_unhex(MOD_MAIN_BUILD_ID,64,hdr+0x40,32);memcpy(img+0x310,hdr+0x40,20);
 wr32(hdr+0x24,0x200);wr32(hdr+0x28,0x200);wr32(hdr+0x34,0x500);wr32(hdr+0x38,0x100);
 ModSafetyRange spans[]={{16,20,16},{32,52,32},{64,72,64},{80,88,80}};
 RwModule m={.l={.name="main",.text_end=0x100,.ro_off=0x200,.data_off=0x500},.image=img,.image_size=sizeof img,.safety=spans,.nsafety=4};
 Rel rel={.where=0x508};TabModule t={.name="main",.size=sizeof img,.text_end=0x100,.ro_off=0x200,.data_off=0x500,.init=0x90,.ctor_flag=0x500,.rel=&rel,.nrel=1};
 RwSha256 h;rw_sha256_init(&h);rw_sha256_update(&h,img,sizeof img);rw_sha256_hex(&h,t.sha);
 memcpy(before,img,sizeof img);TabModule *tabs[3]={&t,&t,&t};
 snprintf(path,sizeof path,"%s/before.bin",argv[1]);assert(!tab_write(tabs,path,sha,err,sizeof err));char old[65];strcpy(old,sha);
 assert(!rw_write_safety(&m,hdr,&t,argv[1],err,sizeof err));assert(!memcmp(before,img,sizeof img));
 snprintf(path,sizeof path,"%s/after.bin",argv[1]);assert(!tab_write(tabs,path,sha,err,sizeof err));assert(!strcmp(old,sha));
 snprintf(path,sizeof path,"%s/" MOD_SAFETY_NAME,argv[1]);uint8_t *b;size_t n;assert(!rw_read_file(path,&b,&n,err,sizeof err));
 ModSafety s={0};assert(!mods_safety_decode(b,n,t.sha,&s));
 assert(mods_safety_overlap(&s,48,4)->head==32);assert(mods_safety_overlap(&s,68,4)->head==64);
 assert(!mods_safety_overlap(&s,52,4));assert(mods_safety_overlap(&s,0x50f,1)->head==UINT64_MAX);
 assert(s.data_end==0x600&&s.ro_end==0x400);mods_safety_free(&s);
 b[64]^=1;assert(mods_safety_decode(b,n,t.sha,&s));b[64]^=1;
 mods_putle(b+12,UINT32_MAX,4);assert(mods_safety_decode(b,n,t.sha,&s));free(b);
 return 0;
}'''
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / 'probe.c').write_text(source)
            subprocess.run(['cc', '-std=gnu11', '-O1', '-Wall', '-Werror', '-I', str(RW), str(d / 'probe.c'), str(RW / 'nso.c'), str(RW / 'rw_util.c'), '-o', str(d / 'probe')], check=True)
            subprocess.run([str(d / 'probe'), td], check=True)
            self.assertEqual((d / 'before.bin').read_bytes(), (d / 'after.bin').read_bytes())
            b = (d / 'mod-safety-v1.bin').read_bytes()
            self.assertEqual(hashlib.sha256(b[:-32]).digest(), b[-32:])

    @unittest.skipUnless(os.environ.get('TOTK_SAFETY_CLI') and os.environ.get('TOTK_REF_WORK'), 'set TOTK_SAFETY_CLI and TOTK_REF_WORK for real-main pin regeneration')
    def test_real_main_matches_new_pin_and_existing_rewrite(self):
        ref = Path(os.environ['TOTK_REF_WORK'])
        original = ref / 'extracted/v143/exefs/main'
        self.assertEqual(hashlib.sha256(original.read_bytes()).hexdigest(), PINS['exefs_sha256']['main'])
        rewritten = ref / 'rewritten-android/v143/main.patched.bin'
        self.assertEqual(hashlib.sha256(rewritten.read_bytes()).hexdigest(), PINS['android_rewritten_sha256']['main.patched.bin'])
        with tempfile.TemporaryDirectory() as td:
            subprocess.run([os.environ['TOTK_SAFETY_CLI'], 'safety', str(original), td, PINS['android_rewritten_sha256']['main.patched.bin']], check=True)
            self.assertEqual(hashlib.sha256((Path(td) / 'mod-safety-v1.bin').read_bytes()).hexdigest(), PINS['android_mod_safety_sha256'])

    @unittest.skipUnless(os.environ.get('TOTK_SAFETY_CLI') and os.environ.get('TOTK_REF_WORK'), 'set TOTK_SAFETY_CLI and TOTK_REF_WORK for host metadata parity')
    def test_host_metadata_writer_preserves_table_pin_and_emits_sidecar(self):
        ref = Path(os.environ['TOTK_REF_WORK'])
        # Hardlink the large immutable inputs on their own filesystem, never copy them.
        with tempfile.TemporaryDirectory(dir=ref.parent) as td:
            work = Path(td)
            rewritten = work / 'rewritten'
            rewritten.mkdir()
            hashes = {'extracted/v143/exefs/main': PINS['exefs_sha256']['main']}
            for name in ('main', 'subsdk0', 'sdk'):
                image = rewritten / f'{name}.patched.bin'
                os.link(ref / 'rewritten-android/v143' / image.name, image)
                hashes[str(image)] = PINS['android_rewritten_sha256'][image.name]
                for kind in ('fixups', 'gates'):
                    filename = f'{name}.{kind}.tsv'
                    shutil.copyfile(ref / 'rewritten-android/v143' / filename, rewritten / filename)
            report = work / 'report.json'
            report.write_text(json.dumps({'status': 'pass', 'rom_version': 'v143', 'module_file_sha256': hashes}))
            output = work / 'game-data'
            subprocess.run(['python3', str(ROOT / 'games/totk/scripts/prepare_runtime.py'), '--version', 'v143',
                            '--rewritten', str(rewritten), '--report', str(report), '--out', str(output),
                            '--exefs', str(ref / 'extracted/v143/exefs'), '--mod-safety-emitter', os.environ['TOTK_SAFETY_CLI']], check=True, capture_output=True)
            self.assertEqual(hashlib.sha256((output / 'runtime-tables.bin').read_bytes()).hexdigest(), PINS['android_runtime_tables_sha256'])
            self.assertEqual(hashlib.sha256((rewritten / 'mod-safety-v1.bin').read_bytes()).hexdigest(), PINS['android_mod_safety_sha256'])
            for name in ('main', 'subsdk0', 'sdk'):
                self.assertEqual(hashlib.sha256((rewritten / f'{name}.patched.bin').read_bytes()).hexdigest(), PINS['android_rewritten_sha256'][f'{name}.patched.bin'])
