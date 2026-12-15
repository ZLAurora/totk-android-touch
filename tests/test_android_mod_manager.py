"""Run production ModManager with provider/service contract doubles and an injected native API."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from test_android_mod_store import PROBE as STORE_PROBE, JAVA
from mod_local_host import sources as local_sources, JAVA_FLAGS

STUBS = {
'android/content/Context.java': '''package android.content; import java.io.File; public class Context {
 public final File game, files; public Context(File game, File files) {this.game=game;this.files=files;}
 public Context getApplicationContext(){return this;} public File getFilesDir(){return files;} public Object getContentResolver(){return this;}
}''',
'android/net/Uri.java': '''package android.net; public class Uri { public final String name; public Uri(String name){this.name=name;} }''',
'Contracts.java': r'''package com.aure.totk.setup;
import android.content.Context; import android.net.Uri; import java.io.*; import java.util.*; import java.util.concurrent.*;
class StorageLocation { static File gameDir(Context c){return c.game;} static File modInbox(Context c){return new File(c.game,"inbox");} }
class InstallState { static boolean allowed=true; static GameLock.Result gameState(Context c){return allowed?GameLock.check(c.files,false):new GameLock.Result(GameLock.State.GAME,"game owns slot");} }
class SetupService { static class Status {boolean running;} static final Status status=new Status(); static int started,stopped; static void startModWork(Context c,Uri u){started++;} static void stopModWork(){stopped++;} }
class Inputs { static class Item {String name; Item(String n){name=n;}} static Item describe(Object r,Uri u){return new Item(u.name);} }
class Strings { static final String MODS_NEXT="Next start",MODS_CANCELLED="Cancelled",MODS_SAFETY_PREPARING="Preparing safety",MODS_RECOVERY_DISCARDED="Discarded; revalidate",MODS_ADOPTED="Imported. The original folder is still in %s; you can delete it with a file manager."; }
class ModNative extends ModStoreProbe.Api { ModNative(Object... context) {} }
class ModDocuments {
 static boolean fail,block,zip; static CountDownLatch entered=new CountDownLatch(1),release=new CountDownLatch(1);
 static String[][] entries={{"romfs/new","new"}};
 static String name(Object r,Uri u,boolean tree){return u.name;}
 static void stage(Context c,Uri u,boolean tree,ModImport.Session s)throws IOException {
   if(zip){
     java.nio.channels.Pipe pipe=java.nio.channels.Pipe.open();
     try(OutputStream writer=java.nio.channels.Channels.newOutputStream(pipe.sink())){
       InputStream input=java.nio.channels.Channels.newInputStream(pipe.source());
       ModImport.addZip(s,new FilterInputStream(input){public int read(byte[] b,int off,int len)throws IOException{entered.countDown();return super.read(b,off,len);}});
     }
     return;
   }
   for(String[] entry:entries)s.add(entry[0],new ByteArrayInputStream(entry[1].getBytes()));
   if(fail)throw new IOException("provider permission revoked");
   if(block){s.cancel.attach(()->release.countDown());entered.countDown();try{if(!release.await(5,TimeUnit.SECONDS))throw new IOException("cancel did not close provider");}catch(InterruptedException e){throw new IOException(e);}s.cancel.check();}
 }
}'''
}
PROBE = r'''package com.aure.totk.setup;
import android.content.Context; import android.net.Uri; import java.io.*; import java.util.*; import java.util.concurrent.*;
public class ModManagerProbe {
 static void require(boolean yes,String why){if(!yes)throw new AssertionError(why+" / "+ModManager.message);}
 static void flush()throws Exception{ModLaunch.QUEUE.submit(()->{}).get(10,TimeUnit.SECONDS);require(!ModManager.busy,"operation remained busy");}
 public static void main(String[] args)throws Exception {
  File game=new File(args[1]);ModStoreProbe.base(game);File files=new File(game,"private");files.mkdirs();Context c=new Context(game,files);
  ModStoreProbe.Api api=new ModStoreProbe.Api();ModManager.nativeApi=api;ModStore store=new ModStore(game,files,api);ModStore.Mod old=ModStoreProbe.install(store,"existing");
  try {
   if(args[0].equals("recovery-retry")||args[0].equals("recovery-discard")){
    List<ModStore.Mod> affected=ModStoreProbe.partialJournal(store);ModManager.load(c);flush();
    require(!ModManager.ok&&!ModManager.recoveryError.isEmpty()&&new File(store.root,".transaction.json").isFile(),"manager hid or discarded the unfinished decision");
    if(args[0].equals("recovery-retry")){
      java.nio.file.Files.delete(new File(store.root,".installing-"+affected.get(1).id).toPath());ModStoreProbe.cloneTree(new File(store.root,affected.get(1).id),new File(store.root,".installing-"+affected.get(1).id));
      ModManager.retryRecovery(c);flush();require(ModManager.ok&&ModManager.recoveryError.isEmpty()&&ModManager.catalog.size()==3,"Retry did not reload the finished catalog");
    }else{
      ModManager.discardRecovery(c);flush();require(ModManager.ok&&ModManager.recoveryError.isEmpty()&&ModManager.catalog.stream().filter(m->m.recoveryQuarantined).count()==2&&ModManager.catalog.stream().filter(m->m.id.equals(old.id)).findFirst().orElseThrow().enabled(),"Discard did not isolate the affected IDs");
      ModManager.revalidate(c,affected.get(0).id);flush();require(ModManager.ok&&ModManager.catalog.stream().filter(m->m.recoveryQuarantined).count()==1,"Revalidate did not restore a checked mod");
    }
   }else if(args[0].equals("scan-limit")){
    for(int i=256;i>=0;i--){File f=new File(store.root,String.format("drop-%03d/romfs/file",i));f.getParentFile().mkdirs();java.nio.file.Files.writeString(f.toPath(),"new");}
    ModManager.load(c);flush();require(ModManager.ok&&ModManager.folders.size()==256&&ModManager.scanWarning.contains("More folders not shown"),"manager lost partial scan results/warning");
    for(ModScan.Folder folder:ModManager.folders)ModFiles.delete(folder.directory);
    ModManager.scan(c);flush();require(ModManager.ok&&ModManager.folders.size()==1&&ModManager.scanWarning.isEmpty(),"later manager scan retained stale overflow warning");
   }else if(args[0].equals("scan")||args[0].equals("adopt-preflight")){
    File source=new File(store.root,"hand placed/romfslite/new");source.getParentFile().mkdirs();java.nio.file.Files.writeString(source.toPath(),"new");
    ModManager.load(c);flush();require(ModManager.folders.size()==1&&source.isFile()&&store.load().size()==1,"open-screen scan adopted or missed folder");
    ModScan.Folder folder=ModManager.folders.get(0);ModManager.adopt(c,folder,false);flush();require(ModManager.preview==null&&source.isFile(),"unconfirmed manager adoption");
    ModManager.adopt(c,folder,true);flush();require(ModManager.preview!=null&&store.load().size()==1,"confirmed source bypassed preview");
    ModManager.prepare(c);flush();require(ModManager.preview!=null&&ModManager.preview.prepared(),"scanned source missed normal validation");
    if(args[0].equals("adopt-preflight"))api.accept=false;
    ModManager.install(c,false);flush();
    if(api.accept)require(ModManager.ok&&ModManager.preview==null&&java.nio.file.Files.readString(source.toPath()).equals("new")&&store.load().size()==2&&ModManager.folders.isEmpty()&&ModManager.importedSource.equals(folder.directory.getCanonicalFile())&&ModManager.message.equals("Imported. The original folder is still in "+folder.directory.getCanonicalPath()+"; you can delete it with a file manager."),"adoption lost its preserved source, private scan state or success/copy path");
    else require(!ModManager.ok&&ModManager.preview==null&&source.isFile()&&!folder.problem.isEmpty()&&store.load().size()==1&&ModManager.importedSource==null,"failed validation did not preserve/list source");
   }else if(args[0].equals("draft")){
    store.publish(false,new ModFiles.Cancel(),ModStoreProbe.progress);String active=java.nio.file.Files.readString(new File(store.root,"active.txt").toPath());int[] calls={0};
    ModStoreProbe.Api draftApi=new ModStoreProbe.Api(){public Map<String,Object> preflight(File g,File p)throws IOException{calls[0]++;String text=java.nio.file.Files.readString(p.toPath());require(!text.contains("\nromfs\t"),"draft preflight used saved enable state");return ModFiles.map("ok",false,"safety","missing","errors",List.of());}};
    ModManager.nativeApi=draftApi;ModStore.Mod snapshot=store.load().get(0).copy();snapshot.data.put("enabled",false);List<Map<String,Object>> results=new ArrayList<>();
    ModManager.checkDraft(c,List.of(snapshot),()->true,results::add);flush();require(calls[0]==1&&results.size()==1&&results.get(0).get("safety").equals("missing")&&draftApi.prepared==0,"draft check prepared safety or missed native validation");
    require(store.load().get(0).enabled()&&java.nio.file.Files.readString(new File(store.root,"active.txt").toPath()).equals(active)&&!new File(store.root,".candidate.txt").exists(),"draft validation published/mutated saved state");
    snapshot.data.put("revision",0L);ModManager.checkDraft(c,List.of(snapshot),()->true,results::add);flush();require(calls[0]==1&&results.size()==2&&!Boolean.TRUE.equals(results.get(1).get("ok")),"stale draft reached native");
   }else if(args[0].equals("provider")){
    ModDocuments.fail=true;ModManager.importSource(c,new Uri("revoked-folder"),true);flush();
    require(!ModManager.ok&&ModManager.preview==null&&store.load().size()==1&&ModManager.message.contains("revoked-folder"),"provider failure changed catalog or hid source");
    require(Arrays.stream(store.root.list()).noneMatch(n->n.startsWith(".installing-")),"failed provider left staging");
   } else if(args[0].equals("cancel")){
    ModDocuments.block=true;ModManager.importSource(c,new Uri("slow-folder"),true);require(ModDocuments.entered.await(5,TimeUnit.SECONDS),"provider did not start");ModManager.cancel();flush();
    require(!ModManager.ok&&ModManager.preview==null&&store.load().size()==1&&ModManager.message.contains("Cancelled"),"cancel committed content");
   } else if(args[0].equals("cancel-zip")){
    ModDocuments.zip=true;ModManager.importSource(c,new Uri("slow-zip"),false);require(ModDocuments.entered.await(5,TimeUnit.SECONDS),"ZIP magic read did not start");
    ModManager.cancel();flush();require(!ModManager.ok&&ModManager.preview==null&&ModManager.message.contains("Cancelled"),"cancelled ZIP remained busy");
    ModDocuments.zip=false;ModManager.load(c);flush();require(ModManager.ok&&store.load().size()==1,"next queued operation was blocked by ZIP magic");
   } else {
    if(args[0].equals("required"))ModDocuments.entries=new String[][]{{"options/g/info.json","{\"Type\":3}"},{"options/g/a/romfs/new","new"}};
    ModManager.importSource(c,new Uri("package-folder"),true);flush();require(ModManager.preview!=null&&store.load().size()==1,"discovery installed before preview");
    ModPackage retained=ModManager.preview;ModManager.load(c);require(ModManager.preview==retained,"activity reconnect orphaned preview");
    ModManager.prepare(c);flush();require(ModManager.preview!=null&&ModManager.preview.prepared(),"prepare failed");
    if(args[0].equals("required")){
     ModManager.install(c,false);flush();require(!ModManager.ok&&store.load().size()==1&&ModManager.message.contains("options_required"),"required choice auto-enabled");
    }else if(args[0].equals("preflight")){
     api.accept=false;ModManager.install(c,false);flush();require(!ModManager.ok&&store.load().size()==1,"failed preflight installed");
    }else if(args[0].equals("gate")){
     InstallState.allowed=false;ModManager.install(c,false);flush();require(!ModManager.ok&&store.load().size()==1,"game lock denial changed catalog");InstallState.allowed=true;
    }else if(args[0].equals("storage")){
     File moved=new File(game.getParentFile(),game.getName()+"-old");java.nio.file.Files.move(game.toPath(),moved.toPath());game.mkdirs();
     ModManager.install(c,false);flush();require(!ModManager.ok&&new File(moved,"mods/v143/"+old.id+"/mod.json").isFile(),"stale storage committed");
     return;
    }else{
     ModManager.install(c,false);flush();require(ModManager.ok&&ModManager.preview==null&&store.load().size()==2,"install incomplete");
     List<String> ids=new ArrayList<>();for(ModStore.Mod m:store.load())ids.add(m.id);Collections.reverse(ids);ModManager.order(c,ids);flush();require(store.load().get(0).id.equals(ids.get(0)),"order save lost");
     ModStore.Mod mod=store.load().get(0).copy();mod.data.put("enabled",false);ModManager.save(c,mod);flush();require(!store.load().get(0).enabled(),"option save lost");
     ModManager.delete(c,store.load().get(0));flush();require(store.load().size()==1,"delete remained active");
     GameLock.start(files,1,42,()->{});ModManager.save(c,store.load().get(0).copy());flush();require(!ModManager.ok&&store.load().size()==1,"pending launch allowed mutation");
    }
    if(ModManager.preview!=null){ModManager.discard(c);flush();require(ModManager.preview==null&&store.load().size()==1,"discard changed desired state");}
   }
   require(SetupService.started==SetupService.stopped,"foreground operation leaked");
   System.out.println("passed "+args[0]);
  } finally {ModLaunch.QUEUE.shutdownNow();}
 }
}'''


class ModManagerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not shutil.which('javac'):
            raise unittest.SkipTest('host JDK required')
        cls.temp = tempfile.TemporaryDirectory(prefix='mod-manager-')
        cls.addClassCleanup(cls.temp.cleanup)
        cls.work = Path(cls.temp.name)
        files = []
        for name, source in {**STUBS, 'ModManagerProbe.java': PROBE, 'ModStoreProbe.java': STORE_PROBE}.items():
            path = cls.work / name; path.parent.mkdir(parents=True, exist_ok=True); path.write_text(source); files.append(path)
        cls.classes = cls.work / 'classes'
        subprocess.run(['javac', '--release', '17', '-d', str(cls.classes), *map(str, files), *local_sources(cls.work),
                        *map(str, (JAVA / p for p in ('ModScan.java', 'ModLocal.java', 'ModImport.java', 'ModFiles.java', 'ModStore.java', 'ModPackage.java', 'ModBaseImage.java', 'ModLaunch.java', 'ModManager.java', 'SaveManager.java', 'Settings.java', 'GameLock.java')))],
                       check=True, text=True, timeout=30)

    def test_worker_flows_and_refusals(self):
        for mode in ('recovery-retry', 'recovery-discard', 'scan', 'scan-limit', 'adopt-preflight', 'draft', 'provider', 'cancel', 'cancel-zip', 'required', 'preflight', 'gate', 'storage', 'install'):
            with self.subTest(mode=mode):
                result = subprocess.run(['java', *JAVA_FLAGS, '-cp', str(self.classes), 'com.aure.totk.setup.ModManagerProbe', mode,
                                         tempfile.mkdtemp(dir=self.work)], capture_output=True, text=True, timeout=20)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main()
