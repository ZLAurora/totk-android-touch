"""Execute the loader's managed hook boundary and legacy developer patch parser."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
GAME = ROOT / 'games/totk'


class ModLoaderProfileTests(unittest.TestCase):
    def test_loader_hook_preserves_legacy_developer_pchtxt(self):
        with tempfile.TemporaryDirectory() as temporary:
            game = Path(temporary)
            loader = (GAME / 'runtime/loader.c').read_text()
            start = loader.index('\n', loader.index(' for(unsigned i=0;i<NM;i++)relocate(&modules[i]);')) + 1
            handoff = loader[start:loader.index(' for(unsigned i=0;i<NM;i++)if(!strcmp(modules[i].name,"main"))runtime_game_patches', start)]
            patches = (GAME / 'runtime/game_patches.c').read_text()
            legacy = patches[patches.index('static void patch_pchtxt(Module *m)'):patches.index('/* High frame rates')]
            source = game / 'legacy.c'
            source.write_text(r'''
#include "runtime.h"
#include "host_os.h"
#include "game_version.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include "mod_runtime_apply.h"
_Noreturn void runtime_fail(const char *message){fprintf(stderr,"%s\n",message);exit(3);}
''' + legacy + r'''
int main(int argc,char **argv){
 if(argc!=3)return 2;
 setenv("TOTK_PCHTXT",argv[2],1);
 enum {NM=1};uint8_t image[16]={0};Module modules[NM]={{.name="main",.base=image,.file_size=sizeof image}};
''' + handoff + r'''
 patch_pchtxt(&modules[0]);
 if(image[4]!=0xaa||image[5]!=0xbb)return 4;
 puts("legacy patch applied");return 0;
}
''')
            patch = game / 'developer.pchtxt'
            patch.write_text('@nsobid-' + '01' * 20 + '\n@enabled\n4 AABB\n@stop\n')
            env = {k: v for k, v in os.environ.items() if not k.startswith('TOTK_')}
            for profile, flag in (('v0', []), ('v112', ['-DTOTK_GAME_V112']), ('v121', ['-DTOTK_GAME_V121']), ('v143', ['-DTOTK_GAME_V143'])):
                with self.subTest(profile=profile):
                    original = game / 'extracted' / profile / 'exefs/main'
                    original.parent.mkdir(parents=True)
                    original.write_bytes(bytes(0x40) + b'\x01' * 20)
                    exe = game / ('legacy-' + profile)
                    subprocess.run(['cc', '-std=gnu11', '-D_GNU_SOURCE', '-O1', '-Wall', '-Wextra', '-Werror', '-Wno-unused-function', '-ffunction-sections', '-fdata-sections', '-Wl,--gc-sections', *flag, '-I', str(GAME / 'runtime'), str(source), str(GAME / 'runtime/game_data.c'), str(GAME / 'android/gfx/host_test_support.c'), '-pthread', '-o', str(exe)], check=True, timeout=10)
                    run = subprocess.run([exe, game / 'rewritten', patch], cwd=game, env=env, text=True, capture_output=True, timeout=5)
                    self.assertEqual(run.returncode, 3 if profile == 'v143' else 0, run.stderr)
                    if profile == 'v143':
                        self.assertIn('safety_unavailable', run.stderr)
                    else:
                        self.assertEqual(run.stdout, 'legacy patch applied\n')


if __name__ == '__main__':
    unittest.main()
