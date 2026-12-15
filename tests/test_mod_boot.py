"""Execute Android's production ready observer/lease teardown and launch env policy."""
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
GAME=ROOT/'games/totk'

class ModsBootTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        d=Path(cls.tmp.name)
        source=(GAME/'runtime/frontend_android.c').read_text()
        observer=source[source.index('static char mods_boot_ok_path'):source.index('static int mods_launch_config')]
        watch=source[source.index('static void mods_boot_watch'):source.index('/* The Android UI reads startup progress')]
        refusal=source[source.index('static int g_game_lock ='):source.index('/* What the launcher menu may write')]
        (d/'probe.c').write_text(r'''
#include "runtime.h"
#include "host_os.h"
#include "setup_internal.h"
#include "mod_runtime.h"
#include "mod_launch.h"
#include <stdatomic.h>
#include <assert.h>
#include <pthread.h>
#include <stdio.h>
#include <fcntl.h>
#include <unistd.h>
static atomic_int presented;
_Noreturn void runtime_fail(const char *s){fprintf(stderr,"%s\n",s);exit(2);}
static void log_mirror_start(void){}
''' + observer + watch + refusal + r'''
int main(int argc,char **argv){
 assert(argc==4);const char *mode=argv[3];
 setenv("TOTK_MODS_PLAN","/developer-override",1);setenv("TOTK_MODS_VANILLA_ONCE","1",1);
 assert(mods_launch_env(argv[2],"v143",!strcmp(mode,"vanilla")));
 assert(strstr(getenv("TOTK_MODS_PLAN"),"/mods/v143/active.txt"));
 if(strcmp(mode,"vanilla"))assert(!getenv("TOTK_MODS_VANILLA_ONCE"));
 mods_boot_watch(argv[1]);
 if(!strcmp(mode,"off")||!strcmp(mode,"vanilla")){assert(!mods_boot_started);puts("OFF");return 0;}
 char path[4096];snprintf(path,sizeof path,"%s/mods-boot-ok",argv[1]);assert(access(path,F_OK));
 if(!strcmp(mode,"cancel")){
  char lock[4096];snprintf(lock,sizeof lock,"%s/lease",argv[1]);g_game_lock=open(lock,O_CREAT|O_RDWR,0600);int fd=g_game_lock;assert(fd>=0);
  assert(start_refused()==-1&&g_game_lock==-1&&fcntl(fd,F_GETFD)==-1);
  atomic_store(&presented,1);usleep(150000);assert(access(path,F_OK));puts("CANCELLED");return 0;
 }
 usleep(20000);assert(access(path,F_OK));atomic_store(&presented,1);
 for(unsigned i=0;i<100&&access(path,F_OK);i++)usleep(10000);
 mods_boot_stop();FILE *f=fopen(path,"r");assert(f);char text[128]={0};assert(fread(text,1,sizeof text-1,f)==75);fclose(f);fputs(text,stdout);return 0;
}''')
        cls.exe=d/'probe'
        subprocess.run(['cc','-std=gnu11','-D_GNU_SOURCE','-Wall','-Wextra','-Werror','-O1','-I',str(GAME/'runtime'),'-I',str(GAME/'android/setup'),str(d/'probe.c'),str(GAME/'runtime/game_data.c'),str(GAME/'android/setup/sha256.c'),str(GAME/'android/gfx/host_test_support.c'),'-pthread','-o',str(cls.exe)],check=True)

    def run_case(self,mode,records=True,bad=False):
        with tempfile.TemporaryDirectory() as td:
            d=Path(td);priv=d/'private';priv.mkdir();game=d/'game';base=game/'mods/v143';base.mkdir(parents=True)
            root=base/'alpha/base/romfs';root.mkdir(parents=True);(root/'manifest.tsv').write_bytes(b'')
            revision='ab'*32
            header='TOTKMODS1\t0100F2C0115B6000\t1.4.3\t'+revision+'\n'
            (base/'active.txt').write_text('malformed' if bad else header+(f'romfs\talpha\talpha/base/romfs\t{hashlib.sha256(b"").hexdigest()}\n' if records else ''))
            env={k:v for k,v in os.environ.items() if not k.startswith('TOTK_')}
            run=subprocess.run([self.exe,priv,game,mode],env=env,text=True,capture_output=True,timeout=3)
            self.assertEqual(run.returncode,0,run.stderr)
            return run.stdout

    def test_ready_is_revision_bound_and_waits_for_first_present(self):
        self.assertEqual(self.run_case('ready'),'TOTKMODS1\t'+'ab'*32+'\n')

    def test_refused_start_joins_before_releasing_lease(self):
        self.assertEqual(self.run_case('cancel'),'CANCELLED\n')

    def test_no_mods_and_one_shot_never_start_observer(self):
        self.assertEqual(self.run_case('off',records=False),'OFF\n')
        self.assertEqual(self.run_case('vanilla',bad=True),'OFF\n')
