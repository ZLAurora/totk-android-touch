"""Sidecar-only setup entry point: real source regeneration is opt-in, never packaged."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
GAME = ROOT / 'games/totk'
SETUP = GAME / 'android/setup'
PINS = json.loads((GAME / 'assets/expected-v1.4.3.json').read_text())


@unittest.skipUnless(os.environ.get('TOTK_CAPSTONE_HOST'), 'set TOTK_CAPSTONE_HOST to a host Capstone prefix')
class ModPrepareTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        work = Path(cls.tmp.name)
        subprocess.run(['python3', str(GAME/'scripts/make_pins_header.py'), str(GAME/'assets/expected-v1.4.3.json'), str(work/'totk_pins.h')], check=True)
        source = work/'prepare.c'
        source.write_text(r'''
#include "setup_internal.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <fcntl.h>
int main(int argc,char **argv){
 if(argc!=4)return 2;
 char *request=NULL;size_t n=0;if(st_read_file(argv[1],&request,&n,1u<<20))return 2;
 atomic_int cancel=ATOMIC_VAR_INIT(atoi(argv[2]));
 char *out=setup_mods_prepare_json(request,n,NULL,NULL,&cancel);free(request);
 if(atoi(argv[3])>=0&&fcntl(atoi(argv[3]),F_GETFD)<0){free(out);return 3;}
 if(!out)return 2;
 puts(out);free(out);return 0;
}''')
        capstone = Path(os.environ['TOTK_CAPSTONE_HOST'])
        cls.probe = work/'prepare'
        core = ('mods.c','setup.c','util.c','json.c','sha256.c','romfs_image.c','stages.c',
                'containers.c','container.c','hactool_run.c','keys.c','aes.c')
        rewrite = ('rewrite.c','nso.c','tables.c','rw_util.c','code.c')
        subprocess.run(['cc','-std=gnu11','-D_GNU_SOURCE','-O1','-Wall','-Wextra','-Werror','-Wno-unused-function',
                        '-ffunction-sections','-fdata-sections','-Wl,--gc-sections','-I',str(work),'-I',str(SETUP),
                        '-I',str(capstone/'include'),str(source),*[str(SETUP/f) for f in core],
                        *[str(SETUP/'rewrite'/f) for f in rewrite],'-L',str(capstone/'lib'),
                        '-Wl,-rpath,'+str(capstone/'lib'),'-lcapstone','-lpthread','-o',str(cls.probe)],check=True)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.game = self.root/'game'
        self.rewritten = self.game/'rewritten/v143'
        self.rewritten.mkdir(parents=True)
        for name in ('main.patched.bin','subsdk0.patched.bin','sdk.patched.bin','mod-safety-v1.bin'):
            (self.rewritten/name).write_bytes(b'installed-'+name.encode())
        (self.game/'install.json').write_text('{"kept":true}')
        self.before = {str(p.relative_to(self.game)):p.read_bytes() for p in self.game.rglob('*') if p.is_file()}
        self.request: dict[str, object] = {'gameDir':str(self.game),'privateDir':str(self.root/'private'),
                                          'noBackupDir':str(self.root/'nobackup'),'nativeLibDir':str(self.root/'lib')}

    def prepare(self, cancel=0, borrowed=-1):
        request = self.root/'request.json'
        request.write_text(json.dumps(self.request))
        run = subprocess.run([self.probe,request,str(cancel),str(borrowed)],text=True,capture_output=True,
                             pass_fds=() if borrowed<0 else (borrowed,),check=True)
        return json.loads(run.stdout)

    def assert_unchanged(self):
        self.assertEqual({str(p.relative_to(self.game)):p.read_bytes() for p in self.game.rglob('*') if p.is_file()},self.before)
        self.assertEqual(list((self.game/'mods').glob('.safety-prep-*')),[])
        self.assertEqual(list((self.root/'nobackup').glob('.mod-safety-keys-*')),[])

    def test_missing_and_invalid_setup_inputs_leave_existing_install_untouched(self):
        result = self.prepare()
        self.assertFalse(result['ok'],result)
        self.assertEqual(result['errors'][0]['code'],'missing_input')
        self.assert_unchanged()
        self.request['inputs'] = {'exefs':[{'path':'relative','name':'main'}]}
        result = self.prepare()
        self.assertFalse(result['ok'],result)
        self.assert_unchanged()

    @unittest.skipUnless(os.environ.get('TOTK_REF_WORK'), 'set TOTK_REF_WORK for verified-source backfill')
    def test_setup_inputs_regenerate_only_sidecar_and_cancel_keeps_old_copy(self):
        exefs = Path(os.environ['TOTK_REF_WORK'])/'extracted/v143/exefs'
        with (exefs/'main').open('rb') as main:
            self.request['inputs'] = {'exefs':[{'fd':main.fileno(),'name':'main'},
                *[{'path':str(exefs/name),'name':name} for name in ('subsdk0','sdk')]]}
            result = self.prepare(cancel=1,borrowed=main.fileno())
            self.assertFalse(result['ok'],result)
            self.assertEqual(result['errors'][0]['code'],'cancelled')
            self.assert_unchanged()
            result = self.prepare(borrowed=main.fileno())
        self.assertTrue(result['ok'],result)
        sidecar = self.rewritten/'mod-safety-v1.bin'
        self.assertEqual(result['path'],str(sidecar))
        self.assertEqual(hashlib.sha256(sidecar.read_bytes()).hexdigest(),PINS['android_mod_safety_sha256'])
        expected = dict(self.before)
        expected['rewritten/v143/mod-safety-v1.bin'] = sidecar.read_bytes()
        self.before = expected
        self.assert_unchanged()
