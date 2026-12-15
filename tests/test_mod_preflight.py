"""Production plan/preflight/runtime application on small, game-data-free inputs."""
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
GAME = ROOT / 'games/totk'
SETUP = GAME / 'android/setup'
BUILD = '277178B7DBA1B6D4949A84778D4ABC58B31B34F5'


def safety():
    spans = [(0x40, 0x44, 0x40), (0x80, 0x98, 0x80), (0x2100, 0x2124, 2**64-1), (0x3100, 0x3108, 2**64-1)]
    head = bytearray(256)
    struct.pack_into('<8sII8s8s32s64s5Q', head, 0, b'TOTKMSF1', 1, len(spans), b'main', b'v143', bytes.fromhex(BUILD).ljust(32,b'\0'), b'0'*64, 0x1000, 0x2000, 0x2f00, 0x3000, 0x3400)
    body = bytes(head) + b''.join(struct.pack('<QQQ', *span) for span in spans)
    return body + hashlib.sha256(body).digest()


def ips(*writes):
    return b'IPS32' + b''.join(struct.pack('>IH', off+0x100, len(data)) + data for off, data in writes) + b'EEOF'


class ModPreflightTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.work = Path(cls.tmp.name)
        pins = json.loads((GAME / 'assets/expected-v1.4.3.json').read_text())
        pins['android_mod_safety_sha256'] = hashlib.sha256(safety()).hexdigest()
        pins['android_rewritten_sha256']['main.patched.bin'] = '0' * 64
        (cls.work / 'pins.json').write_text(json.dumps(pins))
        subprocess.run(['python3', str(GAME/'scripts/make_pins_header.py'), str(cls.work/'pins.json'), str(cls.work/'totk_pins.h')],check=True)
        (cls.work / 'preflight.c').write_text(r'''
#include "setup_internal.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
int main(int argc,char **argv){
 if(argc<3)return 2;
 char *request=NULL;size_t n=0;
 if(st_read_file(argv[2],&request,&n,1u<<20))return 2;
 char *out;
 if(!strcmp(argv[1],"inspect"))out=setup_mods_inspect_json(request,n);
 else {SetupPins p;char why[256];if(argc!=4||setup_pins_load(&p,argv[3],why,sizeof why))return 2;out=setup_mods_preflight_json(request,n,&p);}
 free(request);if(!out)return 2;puts(out);free(out);return 0;
}''')
        common = ['cc','-std=gnu11','-D_GNU_SOURCE','-O1','-Wall','-Wextra','-Werror','-Wno-unused-function','-ffunction-sections','-fdata-sections','-Wl,--gc-sections','-I',str(cls.work),'-I',str(SETUP)]
        cls.preflight = cls.work/'preflight'
        subprocess.run([*common,str(cls.work/'preflight.c'),*[str(SETUP/f) for f in ('mods.c','setup.c','util.c','json.c','sha256.c','romfs_image.c','stages.c')],'-lpthread','-o',str(cls.preflight)],check=True)
        (cls.work/'apply.c').write_text(r'''
#include "runtime.h"
#include "setup_internal.h"
#include "totk_pins.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "host_os.h"
static uint8_t image[0x7000];
_Noreturn void runtime_fail(const char *message){(void)message;unsigned changed=0;for(size_t i=0;i<sizeof image;i++)changed+=image[i]!=0;printf("changed=%u\n",changed);exit(3);}
#include "mod_runtime_apply.h"
int main(int argc,char **argv){if(argc!=2)return 2;Module m={.name="main",.digest=TOTK_PIN_ANDROID_REWRITTEN_SHA256_MAIN,.file_size=0x6000,.size=sizeof image,.text_end=0x1000,.base=image};runtime_mods_apply(&m,argv[1]);printf("text=%02x data=%02x\n",image[0x100],image[0x3200]);return 0;}
''')
        cls.apply = cls.work/'apply'
        subprocess.run([*common,'-I',str(GAME/'runtime'),str(cls.work/'apply.c'),str(SETUP/'sha256.c'),str(GAME/'runtime/game_data.c'),str(GAME/'android/gfx/host_test_support.c'),'-o',str(cls.apply)],check=True)
        cls.pin_data = pins
        cls.overlay = cls.work/'overlay'
        subprocess.run(['cc','-std=gnu11','-D_GNU_SOURCE','-ffunction-sections','-fdata-sections',
                        '-include',str(GAME/'android/compat/include/darwin_compat.h'),
                        '-I',str(GAME/'android/compat/include'),'-I',str(GAME/'runtime'),
                        '-I',str(GAME/'third_party/d2r_gfx/gfx/nvn/include'),'-Wl,--gc-sections',
                        str(ROOT/'tests/test_romfs_overlay.c'),str(GAME/'android/gfx/host_test_support.c'),
                        '-o',str(cls.overlay)],check=True)
        (cls.work/'truncate.c').write_text(r'''
#define _GNU_SOURCE
#include <dlfcn.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
static int manifest(int fd){
 char link[64],path[4096];snprintf(link,sizeof link,"/proc/self/fd/%d",fd);ssize_t n=readlink(link,path,sizeof path-1);if(n<0)return 0;path[n]=0;
 const char *want=getenv("MOD_TRUNCATE");return want&&!strcmp(path,want);
}
static void truncate_manifest(int fd){
 char link[64];snprintf(link,sizeof link,"/proc/self/fd/%d",fd);int writer=open(link,O_WRONLY);if(writer<0||ftruncate(writer,0))_exit(91);close(writer);
}
ssize_t pread(int fd,void *p,size_t n,off_t at){
 ssize_t (*real)(int,void *,size_t,off_t)=dlsym(RTLD_NEXT,"pread");ssize_t got=real(fd,p,n,at);
 if(got>0&&manifest(fd)){if(n>65536)_exit(92);truncate_manifest(fd);}return got;
}
void *mmap(void *p,size_t n,int prot,int flags,int fd,off_t at){
 void *(*real)(void *,size_t,int,int,int,off_t)=dlsym(RTLD_NEXT,"mmap");void *out=real(p,n,prot,flags,fd,at);
 if(out!=MAP_FAILED&&manifest(fd))truncate_manifest(fd);return out;
}
''')
        cls.truncate=cls.work/'truncate.so'
        subprocess.run(['cc','-shared','-fPIC',str(cls.work/'truncate.c'),'-ldl','-o',str(cls.truncate)],check=True)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.game = Path(tmp.name)
        self.mods = self.game/'mods/v143'
        self.mods.mkdir(parents=True)
        rom = self.game/'extracted/v143/romfs'
        rom.mkdir(parents=True)
        (rom/'romfs.bin').write_bytes(b'base00')
        index = struct.pack('<8sQQQQII',b'TOTKRFS1',1,48,0,6,0,9)+b'original\0'
        (rom/'runtime-index.bin').write_bytes(index)
        pins = json.loads(json.dumps(self.pin_data))
        pins['romfs'] = {'size':6,'sha256':hashlib.sha256(b'base00').hexdigest()}
        pins['romfs_index_sha256'] = hashlib.sha256(index).hexdigest()
        self.pins = self.game/'pins.json'
        self.pins.write_text(json.dumps(pins))
        self.rewritten = self.game/'rewritten/v143'
        self.rewritten.mkdir(parents=True)
        self.sidecar = self.rewritten/'mod-safety-v1.bin'
        self.sidecar.write_bytes(safety())

    def request(self, operation, **fields):
        req = self.game/'request.json'
        req.write_text(json.dumps({'gameDir':str(self.game),**fields}))
        run = subprocess.run([self.preflight,operation,req,self.pins],text=True,capture_output=True,check=True)
        return json.loads(run.stdout)

    def plan(self, records):
        path = self.mods/'active.txt'
        path.write_text('TOTKMODS1\t0100F2C0115B6000\t1.4.3\t'+'0'*64+'\n'+''.join(records))
        return path

    def patch(self, ident, data, format='ips32', filename=None):
        name = filename or (BUILD+'.ips' if format!='pchtxt' else 'test.pchtxt')
        path = self.mods/ident/'base/exefs'/name
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(data)
        return f'patch\t{ident}\t{path.relative_to(self.mods)}\t{hashlib.sha256(data).hexdigest()}\t{format}\t{BUILD}\n'

    def root(self, ident, data=b'replaced'):
        root = self.mods/ident/'base/romfs'
        root.mkdir(parents=True,exist_ok=True)
        (root/'original').write_bytes(data)
        manifest = f'original\t{len(data)}\t{hashlib.sha256(data).hexdigest()}\t{hashlib.sha256(b"base00").hexdigest()}\n'.encode()
        (root/'manifest.tsv').write_bytes(manifest)
        return f'romfs\t{ident}\t{ident}/base/romfs\t{hashlib.sha256(manifest).hexdigest()}\n'
    def builtin_root(self, path):
        root = self.mods/'alpha/base/romfs'
        payload = root/path
        payload.parent.mkdir(parents=True, exist_ok=True)
        payload.write_bytes(b'user')
        manifest = f'{path}\t4\t{hashlib.sha256(b"user").hexdigest()}\t-\n'.encode()
        (root/'manifest.tsv').write_bytes(manifest)
        return self.plan([f'romfs\talpha\talpha/base/romfs\t{hashlib.sha256(manifest).hexdigest()}\n'])

    def builtin_overlay(self, directory, path):
        target = directory/path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b'builtin')
        (directory/'manifest.tsv').write_text(f'{path}\t7\t{hashlib.sha256(b"builtin").hexdigest()}\t-\n')

    def overlay_runtime(self, plan, **settings):
        env = {k:v for k,v in os.environ.items() if not k.startswith('TOTK_')}
        env.update(TOTK_MODS_PLAN=str(plan), **settings)
        return subprocess.run([self.overlay, self.game/'extracted/v143/romfs/romfs.bin', self.mods/'alpha/base/romfs'],
                              cwd=self.game, env=env, text=True, capture_output=True, timeout=5)

    def test_builtin_activation_preflight_runtime_and_later_enable(self):
        cases = (
            ('System/HeapSize/Product.Nin_NX_NVN.HeapDef.byml.zs', 'TOTK_OUTPUT_RES', '2560x1440'),
            ('Pack/Bootup.Nin_NX_NVN.pack.zs', 'TOTK_DRS_MIN', '0.5'),
            ('UI/LayoutArchive/Common.Product.140.Nin_NX_NVN.blarc.zs', 'TOTK_ROMFS_PATCHES', 'wide-ui'),
            ('Event/EventFlow/DmF_SY_GameOver.bfevfl.zs', 'TOTK_ROMFS_PATCHES', 'game-over'),
        )
        for path, key, value in cases:
            with self.subTest(path=path):
                (self.game/'totk.env').write_text('')
                plan = self.builtin_root(path)
                inactive = self.request('preflight', plan=str(plan))
                self.assertTrue(inactive['ok'], inactive)
                self.assertEqual(inactive['warnings'][0]['code'], 'romfs_builtin_inactive')
                self.assertIn(key, inactive['warnings'][0]['message'])
                self.assertEqual(self.overlay_runtime(plan).returncode, 0)
                if key == 'TOTK_ROMFS_PATCHES':
                    self.builtin_overlay(self.game/value, path)
                (self.game/'totk.env').write_text(f'export {key}="{value}"\n')
                active = self.request('preflight', plan=str(plan))
                self.assertFalse(active['ok'], active)
                self.assertEqual(active['errors'][0]['code'], 'romfs_builtin')
                self.assertEqual(active['errors'][0]['modId'], 'alpha')
                self.assertIn(key, active['errors'][0]['message'])
                run = self.overlay_runtime(plan, **{key:value})
                self.assertEqual(run.returncode, 2, run.stderr)
                self.assertIn('romfs_builtin', run.stderr)

    def test_launch_file_precedence_defaults_and_output_policy(self):
        plan = self.builtin_root('System/HeapSize/Product.Nin_NX_NVN.HeapDef.byml.zs')
        private = self.game/'private'
        private.mkdir()
        settings = private/'settings.env'
        developer = self.game/'totk.env'
        settings.write_text("TOTK_RENDER_RES=1920x1080\nTOTK_DRS_MIN=0.5\n")
        self.assertFalse(self.request('preflight', plan=str(plan), privateDir=str(private))['ok'])
        developer.write_text("export TOTK_RENDER_RES='1280x720'\nTOTK_OUTPUT_RES=0\n")
        self.assertTrue(self.request('preflight', plan=str(plan), privateDir=str(private))['ok'])
        for text, blocked in (
            ('TOTK_OUTPUT_RES=2560x1440\n', True),
            ('TOTK_NATIVE_UI=1\nTOTK_OUTPUT_RES=2560x1440\n', False),
            ('TOTK_OPERATION_MODE=docked\nTOTK_NATIVE_UI=1\nTOTK_OUTPUT_RES=2560x1440\n', True),
            ('TOTK_SCENE_SCALE=sgsr\nTOTK_OUTPUT_RES=2560x1440\n', False),
            ('TOTK_SCENE_AA=smaa\nTOTK_RENDER_RES=1920x1080\n', True),
        ):
            settings.write_text('')
            developer.write_text(text)
            self.assertEqual(not self.request('preflight', plan=str(plan), privateDir=str(private))['ok'], blocked, text)
        auto = self.game/'extracted/v143/romfs-patches-out/2560x1440'
        auto.mkdir(parents=True)
        (auto/'manifest.tsv').write_text('')
        developer.write_text('')
        self.assertFalse(self.request('preflight', plan=str(plan))['ok'])
        developer.write_text('TOTK_OPERATION_MODE=docked\nTOTK_NATIVE_UI=1\n')
        self.assertTrue(self.request('preflight', plan=str(plan))['ok'])
        settings.write_text('TOTK_DRS_MIN=0.5\nTOTK_ROMFS_PATCHES=anything\n')
        developer.write_text('TOTK_OUTPUT_RES=0\n')
        plan = self.builtin_root('Pack/Bootup.Nin_NX_NVN.pack.zs')
        self.assertTrue(self.request('preflight', plan=str(plan), privateDir=str(private))['ok'])
        developer.write_text('TOTK_DRS_MIN=0.5\n')
        self.assertFalse(self.request('preflight', plan=str(plan), privateDir=str(private))['ok'])
        self.assertTrue(self.request('preflight', plan=str(self.plan([])), privateDir=str(private))['ok'])

    def test_selected_default_disabled_and_output_scene_manifest_membership(self):
        path = 'UI/LayoutArchive/Common.Product.140.Nin_NX_NVN.blarc.zs'
        plan = self.builtin_root(path)
        default = self.game/'extracted/v143/romfs-patches'
        self.builtin_overlay(default, path)
        self.assertFalse(self.request('preflight', plan=str(plan))['ok'])
        self.assertIn('romfs_builtin', self.overlay_runtime(plan, TOTK_ROMFS_PATCHES=str(default)).stderr)
        (self.game/'totk.env').write_text('TOTK_ROMFS_PATCHES=0\n')
        self.assertTrue(self.request('preflight', plan=str(plan))['ok'])
        self.assertEqual(self.overlay_runtime(plan, TOTK_ROMFS_PATCHES='0').returncode, 0)
        output = self.game/'scene-overlays/1920x1080-scene-1920x1080'
        self.builtin_overlay(output, path)
        (self.game/'totk.env').write_text('TOTK_ROMFS_PATCHES=0\nTOTK_ROMFS_PATCHES_OUT=scene-overlays\nTOTK_OUTPUT_RES=0\nTOTK_RENDER_RES=1920x1080\n')
        self.assertFalse(self.request('preflight', plan=str(plan))['ok'])
        (self.game/'totk.env').write_text('TOTK_ROMFS_PATCHES=0\nTOTK_ROMFS_PATCHES_OUT=scene-overlays\nTOTK_OUTPUT_RES=0\nTOTK_RENDER_RES=1280x720\n')
        self.assertTrue(self.request('preflight', plan=str(plan))['ok'])

    def runtime(self, path=None, expected=0, **extra):
        env={k:v for k,v in os.environ.items() if not k.startswith('TOTK_')}
        if path: env['TOTK_MODS_PLAN']=str(path)
        env.update(extra)
        run=subprocess.run([self.apply,self.rewritten],text=True,capture_output=True,env=env)
        self.assertEqual(run.returncode,expected,run.stderr)
        return run

    def test_empty_and_missing_plan_preserve_default_memory(self):
        self.assertEqual(self.runtime().stdout,'text=00 data=00\n')
        self.assertEqual(self.runtime(self.plan([])).stdout,'text=00 data=00\n')
        self.sidecar.unlink()
        self.assertTrue(self.request('preflight',plan=str(self.plan([])))['ok'])

    def test_mixed_complete_set_applies_exactly_and_failures_never_write(self):
        a=self.patch('alpha',ips((0x100,bytes.fromhex('1f2003d5'))))
        b=self.patch('beta',f'@nsobid-{BUILD}\n@enabled\n00003200 AABB\n'.encode(),'pchtxt')
        plan=self.plan([a,b])
        result=self.request('preflight',plan=str(plan))
        self.assertTrue(result['ok'],result)
        self.assertEqual(self.runtime(plan).stdout,'text=1f data=aa\n')
        bad=self.patch('beta',f'@nsobid-{BUILD}\n@enabled\n00003200 AABB\n00003107 FF\n'.encode(),'pchtxt')
        plan=self.plan([a,bad])
        self.assertFalse(self.request('preflight',plan=str(plan))['ok'])
        self.assertEqual(self.runtime(plan,expected=3).stdout,'changed=0\n')
        overlap=self.patch('beta',f'@nsobid-{BUILD}\n@enabled\n00000100 1F2003D5\n'.encode(),'pchtxt')
        plan=self.plan([a,overlap])
        err=self.request('preflight',plan=str(plan))['errors'][0]
        self.assertEqual(err['code'],'patch_overlap')
        self.assertIn('.ips',err['owner'])
        self.assertEqual(self.runtime(plan,expected=3).stdout,'changed=0\n')

    def test_one_shot_bypasses_malformed_plan_and_developer_patch(self):
        plan=self.plan([]);plan.write_text('invalid plan')
        self.assertEqual(self.runtime(plan,TOTK_MODS_VANILLA_ONCE='1',TOTK_PCHTXT='/missing').stdout,'text=00 data=00\n')
        self.assertEqual(self.runtime(self.plan([]),TOTK_PCHTXT='/missing').stdout,'text=00 data=00\n')

    def test_sidecar_missing_stale_and_wrong_build_fail_closed(self):
        patch=self.patch('alpha',ips((0x3200,b'\x55')))
        plan=self.plan([patch]);self.sidecar.unlink()
        missing=self.request('preflight',plan=str(plan))
        self.assertEqual(missing['safety'],'missing')
        self.assertEqual(missing['errors'][0]['code'],'safety_missing')
        self.assertEqual(self.runtime(plan,expected=3).stdout,'changed=0\n')
        self.sidecar.write_bytes(safety()[:-1]+b'X')
        self.assertEqual(self.request('preflight',plan=str(plan))['safety'],'stale')
        self.sidecar.write_bytes(safety())
        other=self.patch('alpha',f'@nsobid-{"AA"+BUILD[2:]}\n@enabled\n00003200 AA\n'.encode(),'pchtxt')
        self.assertEqual(self.request('preflight',plan=str(self.plan([other])))['errors'][0]['code'],'patch_identity')

    def test_manifests_base_identity_and_first_wins_report(self):
        a=self.root('alpha',b'first');b=self.root('beta',b'second')
        result=self.request('preflight',plan=str(self.plan([a,b])))
        self.assertTrue(result['ok'],result)
        self.assertEqual(result['romfsWinners'],[{'path':'original','winner':'alpha/base/romfs','shadowed':['beta/base/romfs']}])
        base=self.game/'extracted/v143/romfs/romfs.bin';base.write_bytes(b'broken')
        self.assertFalse(self.request('preflight',plan=str(self.plan([a,b])))['ok'])

    def test_same_mod_option_owners_survive_conflict_diagnostics(self):
        first = self.root('alpha', b'first')
        choice_a = self.mods/'alpha/options/group/choice-a'
        choice_a.parent.mkdir(parents=True)
        (self.mods/'alpha/base').rename(choice_a)
        second = self.root('alpha', b'second')
        choice_b = choice_a.with_name('choice-b')
        (self.mods/'alpha/base').rename(choice_b)
        first = first.replace('alpha/base/romfs', 'alpha/options/group/choice-a/romfs')
        second = second.replace('alpha/base/romfs', 'alpha/options/group/choice-b/romfs')
        result = self.request('preflight', plan=str(self.plan([first, second])))
        self.assertTrue(result['ok'], result)
        self.assertEqual(result['romfsWinners'][0]['winner'], 'alpha/options/group/choice-a/romfs')
        self.assertEqual(result['romfsWinners'][0]['shadowed'], ['alpha/options/group/choice-b/romfs'])
        self.assertEqual(result['warnings'][0]['source'], 'alpha/options/group/choice-a/romfs')
        self.assertEqual(result['warnings'][0]['owner'], 'alpha/options/group/choice-a/romfs')

    def test_large_valid_diagnostics_are_bounded_without_losing_counts(self):
        # 500 supported paths already exceed the metadata parser's 1 MiB cap.
        prefix='/'.join(['x'*210]*10)
        records=[]
        for ident in ('alpha','beta'):
            root=self.mods/ident/'base/romfs';directory=root/prefix;directory.mkdir(parents=True)
            rows=[]
            for i in range(500):
                name=f'{prefix}/{i:03d}';(root/name).write_bytes(b'x')
                rows.append(f'{name}\t1\t{hashlib.sha256(b"x").hexdigest()}\t-\n')
            manifest=''.join(rows).encode();(root/'manifest.tsv').write_bytes(manifest)
            records.append(f'romfs\t{ident}\t{ident}/base/romfs\t{hashlib.sha256(manifest).hexdigest()}\n')
        result=self.request('preflight',plan=str(self.plan(records)))
        self.assertTrue(result['ok'],result.get('errors'))
        size=len(json.dumps(result,separators=(',',':')).encode())
        self.assertGreater(size,1<<20)
        self.assertLessEqual(size,2<<20)
        self.assertEqual(result['romfsWinnerCount'],500)
        self.assertEqual(result['romfsWarningCount'],500)
        self.assertEqual(len(result['romfsWinners']),500)
        self.assertTrue(all(r['winner']=='alpha/base/romfs' and r['shadowed']==['beta/base/romfs'] for r in result['romfsWinners']))
        self.assertLess(len(result['warnings']),result['romfsWarningCount'])

    def test_manifest_truncation_mid_hash_returns_diagnostic_without_crashing(self):
        record=self.root('alpha');manifest=self.mods/'alpha/base/romfs/manifest.tsv'
        original=manifest.read_bytes()+b'#'+b'x'*(2*65536)+b'\n'
        record=record.rsplit('\t',1)[0]+'\t'+hashlib.sha256(original).hexdigest()+'\n'
        plan=self.plan([record]);req=self.game/'truncate-request.json'
        req.write_text(json.dumps({'gameDir':str(self.game),'plan':str(plan)}))
        env={**os.environ,'LD_PRELOAD':str(self.truncate),'MOD_TRUNCATE':str(manifest)}
        for operation in ('preflight','runtime'):
            with self.subTest(operation=operation):
                manifest.write_bytes(original)
                if operation=='preflight':
                    run=subprocess.run([self.preflight,'preflight',req,self.pins],env=env,text=True,capture_output=True,timeout=5)
                    self.assertEqual(run.returncode,0,run.stderr)
                    result=json.loads(run.stdout)
                    self.assertFalse(result['ok'])
                    self.assertEqual(result['errors'][0]['code'],'manifest_digest')
                else:
                    run=subprocess.run([self.apply,self.rewritten],env={**env,'TOTK_MODS_PLAN':str(plan)},text=True,capture_output=True,timeout=5)
                    self.assertEqual(run.returncode,3,run.stderr)
                    self.assertEqual(run.stdout,'changed=0\n')
                self.assertEqual(manifest.stat().st_size,0)

    def test_preflight_reuses_runtime_proofs_read_only_and_detects_changed_bytes(self):
        record=self.root('alpha',b'first')
        plan=self.plan([record])
        private=self.game/'private'
        proofs=private/'state'
        proofs.mkdir(parents=True)
        env={k:v for k,v in os.environ.items() if not k.startswith('TOTK_')}
        pin=json.loads(self.pins.read_text())
        env.update(TOTK_MODS_PLAN=str(plan),TOTK_ROMFS_PROOF_DIR=str(proofs),
                   TOTK_ROMFS_TEST_INDEX=pin['romfs_index_sha256'],TOTK_ROMFS_TEST_IMAGE=pin['romfs']['sha256'])
        base=self.game/'extracted/v143/romfs/romfs.bin'
        subprocess.run([self.overlay,base,self.mods/'alpha/base/romfs'],env=env,check=True,capture_output=True)
        before={p.name:(p.read_bytes(),p.stat().st_mtime_ns) for p in proofs.iterdir()}
        result=self.request('preflight',plan=str(plan),privateDir=str(private))
        self.assertTrue(result['ok'],result)
        self.assertEqual(result['romfsReusedRoots'],1)
        self.assertEqual({p.name:(p.read_bytes(),p.stat().st_mtime_ns) for p in proofs.iterdir()},before)
        payload=self.mods/'alpha/base/romfs/original'
        st=payload.stat()
        payload.write_bytes(b'wrong')
        os.utime(payload,ns=(st.st_atime_ns,st.st_mtime_ns))
        result=self.request('preflight',plan=str(plan),privateDir=str(private))
        self.assertFalse(result['ok'],result)
        self.assertEqual(result['romfsReusedRoots'],0)
        self.assertEqual({p.name:(p.read_bytes(),p.stat().st_mtime_ns) for p in proofs.iterdir()},before)

    def test_inspection_reports_full_ids_without_enabling_other_builds(self):
        self.patch('alpha',ips((0x100,bytes.fromhex('1f2003d5'))))
        file=self.mods/'alpha/base/exefs'/(BUILD+'.ips')
        result=self.request('inspect',file=str(file))
        self.assertTrue(result['matchesGame'])
        self.assertEqual(result['intervals'],[[0x100,4]])
        self.assertEqual(result['buildId'],BUILD.lower()+'0'*24)
        short=file.with_name(BUILD[:32]+'.ips');short.write_bytes(file.read_bytes())
        self.assertFalse(self.request('inspect',file=str(short))['matchesGame'])

    def test_path_confinement_no_follow_and_candidate_directory(self):
        record=self.root('alpha')
        for rel in ('../alpha/base/romfs','alpha/../alpha/base/romfs','beta/base/romfs','/alpha/base/romfs'):
            fields=record.split('\t');fields[2]=rel
            self.assertFalse(self.request('preflight',plan=str(self.plan(['\t'.join(fields)])))['ok'])
        alias=self.mods/'alpha/base/link';alias.symlink_to('romfs',target_is_directory=True)
        self.assertFalse(self.request('preflight',plan=str(self.plan([record.replace('base/romfs','base/link')])))['ok'])
        preview=self.game/'.preview';preview.mkdir()
        (self.mods/'alpha').rename(preview/'alpha')
        candidate=preview/'candidate.txt';candidate.write_text('TOTKMODS1\t0100F2C0115B6000\t1.4.3\t'+'0'*64+'\n'+record)
        self.assertTrue(self.request('preflight',plan=str(candidate))['ok'])
