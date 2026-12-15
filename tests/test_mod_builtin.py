"""Built-in ownership rejects even when optional runtime groups are disabled."""
from pathlib import Path
import subprocess
import tempfile
import unittest
ROOT = Path(__file__).resolve().parents[1]

class BuiltinModsTests(unittest.TestCase):
    def test_owners_and_public_lod_site(self):
        source = r'''
#include "mod_patch.h"
#include "mod_builtin.h"
#include <assert.h>
int main(void) {
 struct {uint64_t off;const char *owner;} t[]={
 {0x2db208,"60 FPS"},{0x3e5658,"real-time"},{0x246eac,"cloth"},{0x562a68,"slow-motion"},
 {0xbdb578,"output"},{0x585e48,"render"},{0x628c74,"camera aspect"},
 {0x683604,"shadow"},{0x586944,"FXAA"},{0x5848ac,"framegen"},{0x105bbd0,"menu"},
 {0x2d02094,"DRS"},{0x1047b2c,"native frame pacing"},{0xbe14a8,"native frame pacing"}};
 for(unsigned i=0;i<sizeof t/sizeof *t;i++){const char *s=mods_builtin_owner(t[i].off,4,0x2c00000,0x5000000);assert(s&&strstr(s,t[i].owner));}
 assert(!mods_builtin_owner(0x67f11c,4,0x2c00000,0x5000000));
 assert(!mods_builtin_owner(0x2c00008,4,0x2c00004,0x5000000));
 assert(mods_builtin_owner(0x2c00010,4,0x2c00004,0x5000000));
 uint32_t branch=0x14000024;ModSafety s={.text_end=0x2c00000};ModIpsRecord r={.addr=0x67f11c,.len=4,.data=(uint8_t *)&branch};unsigned bad,other;
 assert(!mod_patch_check(&s,&r,1,mods_builtin_owner,0x5000000,&bad,&other));
 r.addr=0xbe14a8;assert(strstr(mod_patch_check(&s,&r,1,mods_builtin_owner,0x5000000,&bad,&other),"native frame pacing"));
 return 0;
}'''
        with tempfile.TemporaryDirectory() as td:
            d=Path(td);(d/'probe.c').write_text(source)
            subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror','-I',str(ROOT/'games/totk/runtime'),str(d/'probe.c'),'-o',str(d/'probe')],check=True)
            subprocess.run([str(d/'probe')],check=True)
