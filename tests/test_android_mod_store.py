"""Synthetic production catalog/options/recovery and launch preflight tests with a native test double."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from mod_local_host import sources as local_sources, JAVA_FLAGS

ROOT = Path(__file__).resolve().parents[1]
JAVA = ROOT / 'games/totk/android/java/com/aure/totk/setup'
PROBE = r'''package com.aure.totk.setup;
import java.io.*; import java.nio.file.*; import java.nio.*; import java.util.*; import java.util.concurrent.*;
public class ModStoreProbe {
 static void require(boolean yes, String why) { if (!yes) throw new AssertionError(why); }
 static class Api implements ModStore.Native {
   boolean accept=true; int prepared;
   public Map<String,Object> preflight(File game, File plan) throws IOException { require(plan.isFile(), "no candidate"); return ModFiles.map("ok",accept,"errors",new ArrayList<>(),"safety","ok"); }
   public Map<String,Object> inspect(File game, File patch) { return ModFiles.map("format","ips","buildId","a".repeat(64),"matchesGame",true,"records",1L,"intervals",List.of(List.of(256L,4L)),"errors",new ArrayList<>()); }
   public void prepare(File game, ModFiles.Cancel c, ModFiles.Progress p) { prepared++; }
 }
 static final ModFiles.Progress progress=(p,b,f,d)->{};
 static void cloneTree(File from,File to)throws Exception {try(java.util.stream.Stream<Path> paths=Files.walk(from.toPath())){for(Path path:(Iterable<Path>)paths::iterator){Path target=to.toPath().resolve(from.toPath().relativize(path));if(Files.isDirectory(path))Files.createDirectories(target);else Files.copy(path,target);}}}
 static void base(File game) throws Exception {
   File dir=new File(game,"extracted/v143/romfs"); dir.mkdirs(); Files.write(new File(dir,"romfs.bin").toPath(),new byte[]{4,5,6,7});
   byte[] path="Pack/original\0".getBytes(java.nio.charset.StandardCharsets.UTF_8);
   ByteBuffer index=ByteBuffer.allocate(48+path.length).order(ByteOrder.LITTLE_ENDIAN);
   index.put("TOTKRFS1".getBytes()).putLong(1).putLong(48).putLong(0).putLong(4).putInt(0).putInt(path.length).put(path);
   Files.write(new File(dir,"runtime-index.bin").toPath(),index.array());
 }
 static ModPackage pack(ModStore store, String name, String[][] entries) throws Exception {
   ModFiles.Cancel cancel=new ModFiles.Cancel(); ModImport.Session s=new ModImport.Session(store.root,name,cancel,progress);
   for(String[] e:entries) s.add(e[0],new ByteArrayInputStream(e[1].getBytes()));
   ModPackage p=ModPackage.discover(s,store); p.reviewed=true; return p;
 }
 static ModStore.Mod install(ModStore store,String name) throws Exception {
   try(ModPackage p=pack(store,name,new String[][]{{"romfs/Pack/original","replacement"},{"romfs/added","new"}})) { p.install(new ModFiles.Cancel(),progress,false); return p.candidates.get(0).mod; }
 }
 static void committedJournal(ModStore store, ModPackage p) throws IOException {
   List<Object> records=new ArrayList<>(),ids=new ArrayList<>();
   for(ModPackage.Candidate c:p.candidates){records.add(c.mod.data);ids.add(c.mod.id);}
   ModFiles.atomic(new File(store.root,".transaction.json"),ModFiles.json(ModFiles.map("schema",1L,"committed",true,"records",records,"installs",ids)));
 }
 static void originals(File source, Object inode) throws IOException {
   File payload=new File(source,"romfslite/Pack/original");
   require(Files.readString(payload.toPath()).equals("replacement")&&Files.getAttribute(payload.toPath(),"unix:ino").equals(inode),"original game file changed");
   require(Files.readString(new File(source,"exefs/a.ips").toPath()).equals("PATCH"),"original code patch changed");
   require(Files.readString(new File(source,"notes.txt").toPath()).equals("notes"),"original notes changed");
 }
 static Map<String,String> snapshot(File root)throws IOException {
   Map<String,String> result=new TreeMap<>();
   try(java.util.stream.Stream<Path> paths=Files.walk(root.toPath())){
     for(Path path:(Iterable<Path>)paths::iterator){
       java.nio.file.attribute.BasicFileAttributes a=Files.readAttributes(path,java.nio.file.attribute.BasicFileAttributes.class,LinkOption.NOFOLLOW_LINKS);
       String bytes=a.isSymbolicLink()?Files.readSymbolicLink(path).toString():a.isRegularFile()?ModFiles.sha(path.toFile(),new ModFiles.Cancel()):"directory";
       result.put(root.toPath().relativize(path).toString(),a.fileKey()+":"+a.size()+":"+a.lastModifiedTime()+":"+bytes);
     }
   }
   return result;
 }
 static File source(ModStore store)throws IOException {
   File source=new File(store.root,"hand placed"),payload=new File(source,"romfslite/Pack/original");
   payload.getParentFile().mkdirs();Files.writeString(payload.toPath(),"replacement");
   File patch=new File(source,"exefs/a.ips");patch.getParentFile().mkdirs();Files.writeString(patch.toPath(),"PATCH");
   Files.writeString(new File(source,"notes.txt").toPath(),"notes");return source;
 }
 static void trap(File target, File outside, boolean symbolic) throws IOException {
   ModFiles.mkdir(target.getParentFile());Files.deleteIfExists(target.toPath());
   if(symbolic)Files.createSymbolicLink(target.toPath(),outside.toPath());else Files.createLink(target.toPath(),outside.toPath());
 }
 static void traps(File target, File outside, boolean symbolic) throws IOException {
   for(String name:List.of(target.getName()+".tmp","."+target.getName()+".tmp","."+target.getName()+".tmp-planted",target.getName()+".tmp-00000000-0000-0000-0000-000000000000",ModFiles.TEMP_PREFIX+"00000000-0000-0000-0000-000000000000"))
     trap(new File(target.getParentFile(),name),outside,symbolic);
 }
 static ModStore.Mod adopt(ModStore store, File source, File inbox) throws Exception {
   ModScan.Folder folder=ModScan.scan(store,inbox,new ModFiles.Cancel()).folders.stream().filter(f->f.directory.equals(source)).findFirst().orElseThrow();
   try(ModPackage p=ModScan.adopt(store,folder,inbox,true,new ModFiles.Cancel(),progress)){p.reviewed=true;p.install(new ModFiles.Cancel(),progress,false);return p.candidates.get(0).mod;}
 }
 static List<ModStore.Mod> partialJournal(ModStore store)throws Exception {
   ModStore.Mod a=install(store,"first"),b=install(store,"later");ModStore.Mod nextA=a.copy(),nextB=b.copy();nextA.data.put("name","first recovered");nextB.data.put("name","later recovered");
   cloneTree(new File(store.root,a.id),new File(store.root,".installing-"+a.id));
   Files.writeString(new File(store.root,".installing-"+b.id).toPath(),"invalid later endpoint");
   Map<String,Object> journal=ModFiles.map("schema",1L,"committed",true,"records",List.of(nextA.data,nextB.data),"installs",List.of(a.id,b.id),"deletes",List.of());
   File authority=new File(store.privateDir,"mods/committed-catalog.json");Map<String,Object> state=ModFiles.read(authority);state.put("pending",ModFiles.sha(ModFiles.json(journal)));ModFiles.atomic(authority,ModFiles.json(state));
   ModFiles.atomic(new File(store.root,".transaction.json"),ModFiles.json(journal));ModFiles.move(new File(store.root,a.id),new File(store.root,".old-"+a.id));
   return List.of(a,b);
 }
 public static void main(String[] args) throws Exception {
   File game=new File(args[1]); base(game); Api api=new Api(); ModStore store=new ModStore(game,new File(game,"private"),api);
   switch(args[0]) {
    case "discard-raw": {
      for(boolean oversized:List.of(false,true)){
        int steps=0;
        for(int point=-1;point<steps;point++){
          File child=new File(game,(oversized?"large-":"utf8-")+point);base(child);ModStore s=new ModStore(child,new File(child,"private"),api);
          ModStore.Mod a=install(s,"first"),b=install(s,"later");
          File outside=new File(child,"outside");outside.mkdirs();Files.writeString(new File(outside,"keep").toPath(),"outside");
          File kept=new File(s.root.getParentFile(),"discarded-"+ModFiles.newId());kept.mkdirs();Files.writeString(new File(kept,"keep").toPath(),"already retained");
          Map<String,String> outsideBefore=snapshot(outside),keptBefore=snapshot(kept);
          String stage=".installing-"+a.id,backup=".old-"+a.id,tombstone=".deleting-"+ModFiles.newId(),link=".deleting-"+ModFiles.newId();
          cloneTree(new File(s.root,a.id),new File(s.root,stage));cloneTree(new File(s.root,a.id),new File(s.root,backup));
          cloneTree(new File(s.root,b.id),new File(s.root,tombstone));Files.createSymbolicLink(new File(s.root,link).toPath(),outside.toPath());
          Files.writeString(new File(s.root,".installing-hand placed").toPath(),"unknown in-flight bytes");
          Map<String,Map<String,String>> retained=new LinkedHashMap<>();
          for(String name:List.of(stage,backup,tombstone,link,".installing-hand placed"))retained.put(name,snapshot(new File(s.root,name)));
          byte[] raw=oversized?ModFiles.json(ModFiles.map("padding","x".repeat(ModFiles.JSON_LIMIT))).getBytes(java.nio.charset.StandardCharsets.UTF_8):new byte[]{'{','"',(byte)0xc3,'(','"','}'};
          File journal=new File(s.root,".transaction.json");Files.write(journal.toPath(),raw);Object inode=Files.getAttribute(journal.toPath(),"unix:ino");
          ModLaunch.start(s.privateDir,s,false,new ModFiles.Cancel(),progress,()->{},1,42,Runnable::run,(v,n)->require(v&&n.contains("Starting without mods once"),"unreadable journal did not use normal Play recovery"));
          require(Arrays.equals(Files.readAllBytes(journal.toPath()),raw),"Play changed unreadable journal bytes");
          Map<String,String> privateBefore=snapshot(new File(s.privateDir,"mods"));List<String> events=new ArrayList<>();final int crash=point;
          try{
            s.discardRecovery((phase,bytes,files,detail)->{
              events.add(detail);
              if(detail.equals("Unreadable journal retained"))try{
                require(!journal.exists()&&snapshot(new File(s.privateDir,"mods")).equals(privateBefore),"raw decision was not retained before quarantine changes");
                for(String name:retained.keySet())require(snapshot(new File(s.root,name)).equals(retained.get(name)),"raw decision was not retained before in-flight renames");
              }catch(IOException failed){throw new UncheckedIOException(failed);}
              if(events.size()-1==crash)throw new IllegalStateException("injected raw discard crash");
            });
            require(point==-1,"raw discard crash was not injected");
          }catch(IllegalStateException expected){require(point>=0&&expected.getMessage().equals("injected raw discard crash"),"unexpected raw discard failure");}
          if(point==-1)steps=events.size();
          ModStore reopened=new ModStore(child,s.privateDir,api);reopened.recover();reopened.recover();
          File area=Arrays.stream(s.root.getParentFile().listFiles()).filter(f->new File(f,"journal.raw").isFile()).findFirst().orElseThrow();
          File archive=new File(area,"journal.raw");
          require(!journal.exists()&&!new File(area,"journal.raw-pending").exists()&&Arrays.equals(Files.readAllBytes(archive.toPath()),raw)&&Files.getAttribute(archive.toPath(),"unix:ino").equals(inode),"raw journal bytes/inode were not durably retained");
          for(String name:retained.keySet())require(!Files.exists(new File(s.root,name).toPath(),LinkOption.NOFOLLOW_LINKS)&&snapshot(new File(area,name)).equals(retained.get(name)),"raw discard lost in-flight entry at "+point+": "+name);
          require(snapshot(outside).equals(outsideBefore)&&snapshot(kept).equals(keptBefore),"raw discard followed links or changed already-kept files");
          require(reopened.load().size()==2&&reopened.load().stream().allMatch(m->m.recoveryQuarantined)&&!reopened.plan(reopened.load(),false).contains("\nromfs\t"),"raw discard did not quarantine the catalog");
          ModLaunch.start(s.privateDir,reopened,false,new ModFiles.Cancel(),progress,()->{},2,42,Runnable::run,(v,n)->require(!v&&n.isEmpty(),"raw discard did not resume normal Play"));
          reopened.revalidate(a.id,new ModFiles.Cancel(),progress);reopened.revalidate(b.id,new ModFiles.Cancel(),progress);
          require(reopened.plan(reopened.load(),false).contains("\nromfs\t"+a.id+"\t")&&reopened.plan(reopened.load(),false).contains("\nromfs\t"+b.id+"\t"),"raw discard prevented validated mods from resuming");
        }
      }break;
    }
    case "discard-crashes": {
      int steps=0;
      for(int point=-1;point<steps;point++){
        File child=new File(game,"step-"+point);base(child);ModStore s=new ModStore(child,new File(child,"private"),api);
        ModStore.Mod c=install(s,"delete restore"),d=install(s,"delete preserve");List<ModStore.Mod> mods=partialJournal(s);String a=mods.get(0).id,b=mods.get(1).id;
        cloneTree(new File(s.root,b),new File(s.root,".old-"+b));Files.writeString(new File(s.root,".old-"+a+"/"+ModFiles.TEMP_PREFIX+"retained").toPath(),"retained metadata");
        File outside=new File(child,"outside");outside.mkdirs();Files.writeString(new File(outside,"keep").toPath(),"outside");Map<String,String> outsideBefore=snapshot(outside);
        String tombstone=".deleting-"+ModFiles.newId(),link=".deleting-"+ModFiles.newId();
        ModFiles.move(new File(s.root,c.id),new File(s.root,tombstone));Files.createSymbolicLink(new File(s.root,link).toPath(),outside.toPath());
        File journal=new File(s.root,".transaction.json");Map<String,Object> original=ModFiles.read(journal);
        original.put("deletes",List.of(ModFiles.map("folder",c.id,"tombstone",tombstone),ModFiles.map("folder",d.id,"tombstone",link)));ModFiles.atomic(journal,ModFiles.json(original));
        String originalText=Files.readString(journal.toPath());Files.writeString(new File(s.root,"active.txt").toPath(),"stale plan");
        Map<String,Map<String,String>> retained=new LinkedHashMap<>();Map<String,String> destinations=new LinkedHashMap<>();List<String> events=new ArrayList<>();String[] archive={null};final int crash=point;
        try{
          s.discardRecovery((phase,bytes,files,detail)->{
            events.add(detail);
            if(detail.equals("Journal saved"))try{
              Map<String,Object> plan=ModFiles.read(journal);archive[0]=ModFiles.string(plan,"archive");
              for(Object value:ModFiles.list(plan.get("preserve"))){Map<String,Object> row=ModFiles.object(value);String from=ModFiles.string(row,"from");retained.put(from,snapshot(new File(s.root.getParentFile(),from)));destinations.put(from,ModFiles.string(row,"to"));}
            }catch(IOException failed){throw new UncheckedIOException(failed);}
            if(events.size()-1==crash)throw new IllegalStateException("injected discard crash");
          });
          require(point==-1,"Discard crash was not injected at "+point);
        }catch(IllegalStateException expected){require(point>=0&&expected.getMessage().equals("injected discard crash"),"unexpected discard failure");}
        if(point==-1)steps=events.size();
        ModStore reopened=new ModStore(child,s.privateDir,api);reopened.recover();reopened.recover();
        require(!journal.exists()&&archive[0]!=null,"discard recovery did not converge at "+point);
        for(String from:retained.keySet())require(snapshot(new File(s.root.getParentFile(),destinations.get(from))).equals(retained.get(from)),"retained entry lost after discard step "+point+": "+from);
        require(ModFiles.string(ModFiles.read(new File(s.root.getParentFile(),archive[0])),"original").equals(originalText),"original decision was not retained");
        require(snapshot(outside).equals(outsideBefore)&&reopened.load().stream().allMatch(m->m.recoveryQuarantined)&&!reopened.plan(reopened.load(),false).contains("\nromfs\t"),"discard recovery lost isolation at "+point);
        reopened.publish(false,new ModFiles.Cancel(),progress);require(Files.readAllLines(new File(s.root,"active.txt").toPath()).size()==1,"discard recovery did not leave a publishable consistent catalog");
      }break;
    }
    case "discard-large": {
      partialJournal(store);File journal=new File(store.root,".transaction.json");Map<String,Object> original=ModFiles.read(journal);original.put("padding","\\".repeat(450000));ModFiles.atomic(journal,ModFiles.json(original));
      String originalText=Files.readString(journal.toPath());
      try{store.discardRecovery((p,b,f,d)->{throw new IllegalStateException("crash after durable envelope");});throw new AssertionError("large discard crash not injected");}catch(IllegalStateException expected){}
      require(journal.length()>ModFiles.JSON_LIMIT,"fixture did not exercise an escaped discard envelope");
      new ModStore(game,store.privateDir,api).recover();
      File area=Arrays.stream(store.root.getParentFile().listFiles()).filter(f->f.getName().startsWith("discarded-")).findFirst().orElseThrow();
      Map<String,Object> archive=ModFiles.object(ModFiles.parse(ModFiles.text(new File(area,"journal.json"),8<<20),8<<20));
      require(!journal.exists()&&ModFiles.string(archive,"original").equals(originalText),"large discard envelope did not recover");break;
    }
    case "delete-links": {
      ModStore.Mod real=install(store,"real");File outside=new File(game,"outside");outside.mkdirs();Files.writeString(new File(outside,"keep").toPath(),"outside");
      Map<String,String> before=snapshot(outside);
      for(File target:List.of(outside,new File(outside,"keep"),new File(outside,"missing"))){
        File link=new File(store.root,ModFiles.newId());Files.createSymbolicLink(link.toPath(),target.toPath());
        ModStore.Mod bad=store.load().stream().filter(m->m.id.equals(link.getName())).findFirst().orElseThrow();require(!bad.error.isEmpty(),"linked catalog entry was not quarantined");
        require(store.delete(bad)&&!Files.exists(link.toPath(),LinkOption.NOFOLLOW_LINKS),"deleting quarantine did not unlink the leaf");store.recover();
        require(snapshot(outside).equals(before),"deleting quarantine followed its symlink target");
      }
      ModLaunch.start(store.privateDir,store,false,new ModFiles.Cancel(),progress,()->{},1,42,Runnable::run,(v,n)->require(!v&&n.isEmpty(),"symlink deletion forced vanilla"));
      require(store.load().size()==1&&store.load().get(0).id.equals(real.id),"symlink deletion damaged real catalog");break;
    }
    case "journal-preflight": {
      ModStore.Mod real=install(store,"real");File journal=new File(store.root,".transaction.json");Map<String,String> before=snapshot(new File(store.privateDir,"mods"));
      try{store.transaction(List.of(real),List.of("../escape"));throw new AssertionError("unsafe endpoint committed");}catch(ModFiles.Invalid expected){}
      Map<String,Object> data=real.copy().data;data.put("id",ModFiles.newId());ModStore.Mod missing=new ModStore.Mod(data);
      try{store.transaction(List.of(missing),List.of());throw new AssertionError("missing endpoint committed");}catch(ModFiles.Invalid expected){}
      require(!journal.exists()&&snapshot(new File(store.privateDir,"mods")).equals(before),"endpoint validation published a journal/private intent");
      store.publish(false,new ModFiles.Cancel(),progress);break;
    }
    case "recovery-retry": case "recovery-discard": case "recovery-malformed": {
      List<ModStore.Mod> mods=partialJournal(store);String a=mods.get(0).id,b=mods.get(1).id;
      if(args[0].equals("recovery-malformed"))ModFiles.atomic(new File(store.root,".transaction.json"),"{broken");
      File journal=new File(store.root,".transaction.json"),old=new File(store.root,".old-"+a),incoming=new File(store.root,".installing-"+a);
      Map<String,String> oldBefore=snapshot(old),stagedBefore=snapshot(incoming);String decision=Files.readString(journal.toPath());
      ModLaunch.start(store.privateDir,store,false,new ModFiles.Cancel(),progress,()->{},1,42,Runnable::run,(v,n)->require(v&&n.contains("Starting without mods once")&&n.contains("Retry"),"unfinished change did not start vanilla with a notice"));
      require(Files.readString(journal.toPath()).equals(decision)&&snapshot(old).equals(oldBefore)&&snapshot(incoming).equals(stagedBefore),"fallback changed the decision or lost partially applied files");
      if(args[0].equals("recovery-retry")){
        Files.delete(new File(store.root,".installing-"+b).toPath());cloneTree(new File(store.root,b),new File(store.root,".installing-"+b));
        store.recover();require(!journal.exists()&&store.load().stream().allMatch(m->m.name().endsWith("recovered")),"Retry failed to complete the committed change");
        ModLaunch.start(store.privateDir,store,false,new ModFiles.Cancel(),progress,()->{},2,42,Runnable::run,(v,n)->require(!v&&n.isEmpty(),"fixed endpoints did not resume normal Play"));
      }else{
        store.discardRecovery(progress);store.recover();require(!journal.exists()&&store.load().stream().allMatch(m->m.recoveryQuarantined)&&!store.plan(store.load(),false).contains("\nromfs\t"),"Discard activated unfinished changes");
        ModStore reopened=new ModStore(game,store.privateDir,api);require(reopened.load().stream().allMatch(m->m.recoveryQuarantined)&&!reopened.plan(reopened.load(),false).contains("\nromfs\t"),"discard quarantine did not survive store recreation");
        File area=Arrays.stream(store.root.getParentFile().listFiles()).filter(f->f.getName().startsWith("discarded-")).findFirst().orElseThrow();
        require(new File(area,args[0].equals("recovery-malformed")?"journal.raw":"journal.json").isFile()&&Arrays.stream(area.list()).filter(n->n.startsWith(".installing-")).count()==2,"Discard did not preserve journal/staged bytes");
        if(args[0].equals("recovery-malformed")){
          require(Files.readString(new File(area,"journal.raw").toPath()).equals(decision)&&snapshot(new File(area,".old-"+a)).equals(oldBefore)&&snapshot(new File(area,".installing-"+a)).equals(stagedBefore),"unreadable discard lost journal/backup/staged bytes");
          require(!new File(store.root,a).exists(),"unreadable discard inferred a backup restore");
          store.revalidate(b,new ModFiles.Cancel(),progress);
          ModLaunch.start(store.privateDir,store,false,new ModFiles.Cancel(),progress,()->{},3,42,Runnable::run,(v,n)->require(!v&&n.isEmpty(),"unreadable discard did not resume normal Play"));break;
        }
        store.revalidate(a,new ModFiles.Cancel(),progress);require(store.plan(store.load(),false).contains("\nromfs\t"+a+"\t")&&!store.plan(store.load(),false).contains("\nromfs\t"+b+"\t"),"validation did not release exactly one affected mod");
        File payload=new File(store.root,b+"/base/romfs/Pack/original");Files.writeString(payload.toPath(),"damaged");
        try{store.revalidate(b,new ModFiles.Cancel(),progress);throw new AssertionError("damaged discarded mod validated");}catch(ModFiles.Invalid expected){}
        require(store.load().stream().filter(m->m.id.equals(b)).findFirst().orElseThrow().recoveryQuarantined,"failed validation cleared quarantine");
        Files.writeString(payload.toPath(),"replacement");store.revalidate(b,new ModFiles.Cancel(),progress);
        ModLaunch.start(store.privateDir,store,false,new ModFiles.Cancel(),progress,()->{},3,42,Runnable::run,(v,n)->require(!v&&n.isEmpty(),"consistent discarded catalog did not resume normal Play"));
      }break;
    }
    case "ownership-journal": {
      ModStore.Mod real=install(store,"real");File authority=new File(store.privateDir,"mods/committed-catalog.json"),copy=new File(store.root,"copied-managed");
      cloneTree(new File(store.root,real.id),copy);ModStore.Mod copied=real.copy();copied.data.put("id",copy.getName());Files.writeString(new File(copy,"mod.json").toPath(),ModFiles.json(copied.data));
      File attachment=new File(copy,ModFiles.TEMP_PREFIX+"x");Files.writeString(attachment.toPath(),"user attachment");
      Map<String,Object> forged=ModFiles.map("committed",true,"records",List.of(copied.data),"installs",List.of(),"deletes",List.of());File journal=new File(store.root,".transaction.json");
      ModFiles.atomic(journal,ModFiles.json(forged));store.recover();
      require(Files.readString(attachment.toPath()).equals("user attachment"),"user-placeable journal manufactured cleanup authority");
      Map<String,Object> privateState=ModFiles.read(authority);privateState.put("pending",ModFiles.sha(ModFiles.json(forged)));ModFiles.atomic(authority,ModFiles.json(privateState));
      forged.put("committed",false);ModFiles.atomic(journal,ModFiles.json(forged));store.recover();
      forged.put("committed",true);ModFiles.atomic(journal,ModFiles.json(forged));store.recover();
      require(Files.readString(attachment.toPath()).equals("user attachment"),"aborted private intent remained usable for public replay");
      Map<String,Object> pendingData=real.copy().data;pendingData.put("id",ModFiles.newId());ModStore.Mod pending=new ModStore.Mod(pendingData);File incoming=new File(store.root,".installing-"+pending.id);
      cloneTree(new File(store.root,real.id),incoming);Files.writeString(new File(incoming,"mod.json").toPath(),ModFiles.json(pending.data));
      String temp=ModFiles.TEMP_PREFIX+ModFiles.newId();Files.writeString(new File(incoming,temp).toPath(),"crash after app commit");
      Map<String,Object> committed=ModFiles.map("committed",true,"records",List.of(pending.data),"installs",List.of(pending.id),"deletes",List.of());
      privateState=ModFiles.read(authority);privateState.put("pending",ModFiles.sha(ModFiles.json(committed)));ModFiles.atomic(authority,ModFiles.json(privateState));ModFiles.atomic(journal,ModFiles.json(committed));
      new ModStore(game,store.privateDir,api).recover();
      require(new File(store.root,pending.id+"/mod.json").isFile()&&!new File(store.root,pending.id+"/"+temp).exists()&&attachment.isFile(),"private app intent did not survive journal replay");break;
    }
    case "advisory-provenance": {
      for(String kind:List.of("history","history-row","adoption","adoption-journal","valid")){
        File child=new File(game,kind);base(child);ModStore s=new ModStore(child,new File(child,"private"),api);ModStore.Mod mod=install(s,"launch");
        File history=new File(s.privateDir,"mods/adopted-sources.json"),metadata=new File(s.root,mod.id+"/mod.json");
        if(kind.equals("history"))ModFiles.atomic(history,"{broken");
        if(kind.equals("history-row"))ModFiles.atomic(history,ModFiles.json(ModFiles.map("schema",1L,"records",List.of(ModFiles.map("source",child.getPath())))));
        if(kind.startsWith("adoption")){
          ModFiles.object(mod.data.get("source")).put("adoption",ModFiles.map());ModFiles.atomic(metadata,ModFiles.json(mod.data));
          if(kind.endsWith("journal"))ModFiles.atomic(new File(s.root,".transaction.json"),ModFiles.json(ModFiles.map("committed",true,"records",List.of(mod.data),"installs",List.of(mod.id))));
        }
        File orphan=new File(s.root,mod.id+"/"+ModFiles.TEMP_PREFIX+ModFiles.newId()),rootOrphan=new File(s.root,ModFiles.TEMP_PREFIX+ModFiles.newId()),launchOrphan=new File(s.privateDir,ModFiles.TEMP_PREFIX+ModFiles.newId());
        for(File temp:List.of(orphan,rootOrphan,launchOrphan))Files.writeString(temp.toPath(),"crash");
        ByteArrayOutputStream messages=new ByteArrayOutputStream();PrintStream previous=System.err;int[] starts={0};
        try{
          System.setErr(new PrintStream(messages));
          ModLaunch.start(s.privateDir,s,false,new ModFiles.Cancel(),progress,()->{},1,42,Runnable::run,(v,n)->starts[0]++);
          ModScan.scan(s,null,new ModFiles.Cancel());
        }finally{System.setErr(previous);}
        boolean valid=kind.equals("valid");
        require(starts[0]==1&&Files.readString(new File(s.root,"active.txt").toPath()).contains("\nromfs\t"+mod.id+"\t"),"normal modded Play did not publish/start with "+kind);
        require(orphan.exists()==!valid&&!rootOrphan.exists()&&!launchOrphan.exists(),"advisory failure did not conservatively scope temp recovery for "+kind);
        long warnings=messages.toString().lines().filter(line->line.contains("Mods: advisory provenance unavailable")).count();
        require(warnings==(valid?0:1),"advisory provenance was not logged once for "+kind+": "+messages);
        if(!valid){
          Files.deleteIfExists(history.toPath());ModFiles.object(mod.data.get("source")).remove("adoption");ModFiles.atomic(metadata,ModFiles.json(mod.data));
          s.publish(false,new ModFiles.Cancel(),progress);require(!orphan.exists(),"repaired provenance did not restore reclamation");
        }
      }break;
    }
    case "ownership-authority": {
      ModStore.Mod real=install(store,"real");File realDir=new File(store.root,real.id),copy=new File(store.root,"copied-managed");
      cloneTree(realDir,copy);ModStore.Mod copied=real.copy();copied.data.put("id",copy.getName());Files.writeString(new File(copy,"mod.json").toPath(),ModFiles.json(copied.data));
      Files.writeString(new File(copy,ModFiles.TEMP_PREFIX+"x").toPath(),"hand-placed attachment");Map<String,String> before=snapshot(copy);
      File orphan=new File(realDir,ModFiles.TEMP_PREFIX+ModFiles.newId()),authority=new File(store.privateDir,"mods/committed-catalog.json");Files.writeString(orphan.toPath(),"crash");
      store.recover();require(!orphan.exists()&&snapshot(copy).equals(before),"private ownership trusted a copied managed package");
      Files.delete(authority.toPath());Files.writeString(orphan.toPath(),"upgrade crash");
      new ModStore(game,store.privateDir,api).recover();require(orphan.exists()&&snapshot(copy).equals(before),"missing upgrade authority inferred ownership from disk");
      real=real.copy();real.data.put("name","app committed again");store.transaction(List.of(real),List.of());
      ModLaunch.start(store.privateDir,store,false,new ModFiles.Cancel(),progress,()->{},1,42,Runnable::run,(v,n)->{});
      require(!orphan.exists()&&snapshot(copy).equals(before),"app commit failed to restore only its own cleanup authority");
      String deleted=real.id,tombstone=".deleting-"+ModFiles.newId();
      ModFiles.atomic(new File(store.root,".transaction.json"),ModFiles.json(ModFiles.map("committed",true,"records",List.of(),"installs",List.of(),"deletes",List.of(ModFiles.map("folder",deleted,"tombstone",tombstone)))));
      ModFiles.move(realDir,new File(store.root,tombstone)); // Crash after rename, before private ownership removal.
      store.recover();require(!new File(store.root,tombstone).exists(),"delete replay did not finish cleanup");
      cloneTree(copy,realDir);copied.data.put("id",deleted);Files.writeString(new File(realDir,"mod.json").toPath(),ModFiles.json(copied.data));Map<String,String> recreated=snapshot(realDir);
      store.recover();require(snapshot(realDir).equals(recreated)&&snapshot(copy).equals(before),"durable deletion left cleanup authority over a recreated hand-placed copy");break;
    }
    case "temp-source-ownership": {
      File original=new File(store.root,"retained-source"),file=new File(original,"romfs/file");file.getParentFile().mkdirs();Files.writeString(file.toPath(),"original");
      ModStore.Mod installed=adopt(store,original,null);
      // Even a complete, self-consistent catalog-looking record cannot override source provenance.
      ModStore.Mod copied=installed.copy();copied.data.put("id",original.getName());
      Files.writeString(new File(original,"mod.json").toPath(),ModFiles.json(copied.data));
      Files.copy(new File(store.root,installed.id+"/inventory.json").toPath(),new File(original,"inventory.json").toPath());
      List<File> sources=List.of(original,new File(store.root,"loose-metadata"),new File(store.root,ModFiles.newId()),new File(store.root,"uncommitted-inventory"));
      Map<File,Map<String,String>> before=new LinkedHashMap<>();
      for(File source:sources){
        source.mkdirs();
        if(!source.equals(original)){
          ModStore.Mod authored=installed.copy();authored.data.put("id",source.getName());
          Files.writeString(new File(source,"mod.json").toPath(),ModFiles.json(authored.data));
        }
        if(source.getName().equals("uncommitted-inventory")){
          Map<String,Object> inventory=ModFiles.read(new File(store.root,installed.id+"/inventory.json"));inventory.put("bytes",999L);
          Files.writeString(new File(source,"inventory.json").toPath(),ModFiles.json(inventory));
        }
        Files.writeString(new File(source,ModFiles.TEMP_PREFIX+"x").toPath(),"source attachment, not a publication temp");
        before.put(source,snapshot(source));
      }
      File managed=new File(store.root,installed.id),orphan=new File(managed,ModFiles.TEMP_PREFIX+ModFiles.newId());
      Files.writeString(orphan.toPath(),"crash");
      store.recover();
      require(!orphan.exists(),"real committed metadata temps were not reclaimed");
      for(File source:sources)require(snapshot(source).equals(before.get(source)),"recovery mutated source metadata/UUID-like folder "+source);
      Files.delete(new File(store.privateDir,"mods/adopted-sources.json").toPath());
      Files.writeString(orphan.toPath(),"another crash");store.recover();
      require(!orphan.exists(),"catalog ownership was lost after history pruning");
      for(File source:sources)require(snapshot(source).equals(before.get(source)),"recovery ignored installed source provenance "+source);
      File launchOrphan=new File(store.privateDir,ModFiles.TEMP_PREFIX+ModFiles.newId());Files.writeString(launchOrphan.toPath(),"crashed marker");
      ModLaunch.start(store.privateDir,store,true,new ModFiles.Cancel(),progress,()->{},1,42,Runnable::run,(v,n)->{});
      require(!launchOrphan.exists(),"launch recovery retained its own orphan");
      for(File source:sources)require(snapshot(source).equals(before.get(source)),"launch recovery changed source "+source);break;
    }
    case "temp-recovery": {
      File original=source(store),attachment=new File(original,ModFiles.TEMP_PREFIX+"user-attachment");Files.writeString(attachment.toPath(),"keep original attachment");
      ModStore.Mod installed=adopt(store,original,null);Map<String,String> sourceBefore=snapshot(original);
      File outside=new File(game,"outside/payload");outside.getParentFile().mkdirs();Files.writeString(outside.toPath(),"outside must not change");
      File payloadAttachment=new File(store.root,installed.id+"/base/romfs/"+ModFiles.TEMP_PREFIX+"game-file");Files.writeString(payloadAttachment.toPath(),"keep game file");
      List<File> directories=List.of(store.root.getParentFile(),store.root,new File(store.root,installed.id),new File(store.privateDir,"mods"),store.privateDir);
      for(File dir:directories){
        Files.writeString(new File(dir,ModFiles.TEMP_PREFIX+ModFiles.newId()).toPath(),"crash before rename");
        trap(new File(dir,ModFiles.TEMP_PREFIX+ModFiles.newId()),outside,true);
        trap(new File(dir,ModFiles.TEMP_PREFIX+ModFiles.newId()),outside,false);
        trap(new File(dir,ModFiles.TEMP_PREFIX+ModFiles.newId()),outside.getParentFile(),true);
      }
      Map<String,String> outsideBefore=snapshot(outside.getParentFile());
      store.adoptedSources();File historyDir=new File(store.privateDir,"mods");
      require(Arrays.stream(historyDir.list()).noneMatch(n->n.startsWith(ModFiles.TEMP_PREFIX)),"history load retained crashed temps");
      require(new File(historyDir,"adopted-sources.json").length()<=ModFiles.JSON_LIMIT,"crashed history copies escaped its one-file bound");
      store.recover();
      for(File dir:directories.subList(0,3))require(Arrays.stream(dir.list()).noneMatch(n->n.startsWith(ModFiles.TEMP_PREFIX)),"catalog recovery retained crashed temps in "+dir);
      ModLaunch.locked(store.privateDir,()->{},()->{
        require(Arrays.stream(store.privateDir.list()).noneMatch(n->n.startsWith(ModFiles.TEMP_PREFIX)),"launch recovery retained crashed marker temps");return null;
      });
      require(snapshot(outside.getParentFile()).equals(outsideBefore),"temp recovery followed a planted symlink/hardlink");
      require(snapshot(original).equals(sourceBefore)&&Files.readString(payloadAttachment.toPath()).equals("keep game file"),"recovery traversed an original source or game payload");
      require(store.adoptedSources().size()==1&&ModScan.scan(store,null,new ModFiles.Cancel()).folders.isEmpty(),"temp recovery lost retained history or re-offered unchanged source");break;
    }
    case "atomic-links": {
      for(boolean symbolic:List.of(true,false)){
        File outside=new File(game,symbolic?"outside-sym":"outside-hard");Files.writeString(outside.toPath(),"outside must not change");
        List<File> targets=List.of(new File(store.root,"active.txt"),new File(store.root,".candidate.txt"),new File(store.root,".transaction.json"),
          new File(game,"mods/.migration.json"),new File(store.privateDir,"mods/adopted-sources.json"),new File(store.privateDir,"mods/committed-catalog.json"),new File(store.privateDir,"mods/quarantined-ids.json"),new File(store.privateDir,"mods-boot-in-progress"),new File(store.privateDir,"mods-last-launch"),
          new File(store.root,"staged/mod.json"),new File(store.root,"staged/inventory.json"),new File(store.root,"staged/candidate.txt"),new File(store.root,"staged/base/romfs/manifest.tsv"),new File(store.root,"staged/source.zip"));
        for(File target:targets){
          traps(target,outside,symbolic);trap(target,outside,symbolic);
          ModFiles.atomic(target,"published");require(Files.readString(target.toPath()).equals("published")&&!Files.isSymbolicLink(target.toPath()),"atomic target not replaced");
          require(Files.readString(outside.toPath()).equals("outside must not change"),"atomic publication followed link beside "+target);
          Set<String> before=new HashSet<>(Arrays.asList(target.getParentFile().list()));
          try{ModFiles.atomic(target,out->{out.write(1);throw new IOException("injected write failure");});throw new AssertionError("writer failure swallowed");}
          catch(IOException expected){require(expected.getMessage().equals("injected write failure"),"wrong write failure");}
          require(before.equals(new HashSet<>(Arrays.asList(target.getParentFile().list())))&&Files.readString(target.toPath()).equals("published"),"failed atomic left a temp or changed target");
        }
      }break;
    }
    case "helper-links": {
      for(boolean symbolic:List.of(true,false)){
        File child=new File(game,symbolic?"sym":"hard");base(child);ModStore s=new ModStore(child,new File(child,"private"),api);
        File outside=new File(child,"outside");Files.writeString(outside.toPath(),"untouched");
        try(ModImport.Session session=new ModImport.Session(s.root,"hostile",new ModFiles.Cancel(),progress)){
          File payload=new File(session.raw,"romfs/file");trap(payload,outside,symbolic);
          try{session.add("romfs/file",new ByteArrayInputStream(new byte[]{1}));throw new AssertionError("payload overwrote linked entry");}catch(ModFiles.Invalid expected){}
        }
        try(ModPackage p=pack(s,"manifest",new String[][]{{"romfs/file","new"}})){
          File manifest=new File(p.session.staging,p.candidates.get(0).mod.id+"/base/romfs/manifest.tsv");
          traps(manifest,outside,symbolic);trap(manifest,outside,symbolic);
          p.prepare(new ModFiles.Cancel(),progress);require(Files.readString(manifest.toPath()).contains("file\t3\t"),"manifest not safely published");
        }
        try(ModImport.Session session=new ModImport.Session(s.root,"zip",new ModFiles.Cancel(),progress)){
          File archive=new File(session.staging,"source.zip");traps(archive,outside,symbolic);trap(archive,outside,symbolic);
          ByteArrayOutputStream bytes=new ByteArrayOutputStream();
          try(java.util.zip.ZipOutputStream zip=new java.util.zip.ZipOutputStream(bytes)){zip.putNextEntry(new java.util.zip.ZipEntry("romfs/file"));zip.write(new byte[]{1});zip.closeEntry();}
          ModImport.addZip(session,new ByteArrayInputStream(bytes.toByteArray()));require(session.files.size()==1,"safe archive publication lost payload");
        }
        File legacy=new File(s.root,"romfs/old");legacy.getParentFile().mkdirs();Files.writeString(legacy.toPath(),"old");
        trap(new File(child,"mods/.migration-moves.tsv"),outside,symbolic);
        try{s.migrate(new ModFiles.Cancel(),progress);throw new AssertionError("migration appended through planted log");}catch(IOException expected){}
        require(Files.readString(legacy.toPath()).equals("old")&&Files.readString(outside.toPath()).equals("untouched"),"write helper followed planted alias");
      }break;
    }
    case "adopt-bound": {
      File inbox=new File(game,"inbox");inbox.mkdirs();String oldest=null;
      for(int i=0;i<516;i++){
        File source=new File(inbox,String.format("source-%04d",i)),payload=new File(source,"romfs/file");payload.getParentFile().mkdirs();Files.writeString(payload.toPath(),"x");
        ModStore.Mod installed=adopt(store,source,inbox);
        if(i==0)oldest=source.getCanonicalPath();else store.delete(installed);
        Map<String,Map<String,Object>> records=store.adoptedSources();
        require(records.size()<=512&&new File(store.privateDir,"mods/adopted-sources.json").length()<=ModFiles.JSON_LIMIT,"adopt/remove cycles grew unbounded history");
      }
      Map<String,Map<String,Object>> records=store.adoptedSources();require(records.size()==512&&!records.containsKey(oldest),"oldest record not evicted");
      List<ModScan.Folder> found=ModScan.scan(store,inbox,new ModFiles.Cancel()).folders;
      ModScan.Folder old=found.stream().filter(f->f.directory.equals(new File(inbox,"source-0000"))).findFirst().orElseThrow();
      require(!old.changed&&old.importedBefore,"evicted source was suppressed or lost installed provenance");
      ModScan.Folder removed=found.stream().filter(f->f.directory.getName().equals("source-0001")).findFirst().orElseThrow();
      require(!removed.changed&&!removed.importedBefore,"evicted deleted mod still marked imported");
      String survivingOldest=records.keySet().iterator().next(),vanished=new ArrayList<>(records.keySet()).get(100);ModFiles.delete(new File(vanished));
      File next=new File(inbox,"source-0516"),payload=new File(next,"romfs/file");payload.getParentFile().mkdirs();Files.writeString(payload.toPath(),"x");
      store.delete(adopt(store,next,inbox));records=store.adoptedSources();
      require(records.size()==512&&!records.containsKey(vanished)&&records.containsKey(survivingOldest),"vanished record did not prune before oldest");
      File historyDir=new File(store.privateDir,"mods");
      for(int crash=0;crash<3;crash++)Files.write(new File(historyDir,ModFiles.TEMP_PREFIX+ModFiles.newId()).toPath(),new byte[ModFiles.JSON_LIMIT]);
      records=store.adoptedSources();
      require(records.size()==512&&Arrays.stream(historyDir.list()).noneMatch(n->n.startsWith(ModFiles.TEMP_PREFIX))&&new File(historyDir,"adopted-sources.json").length()<=ModFiles.JSON_LIMIT&&!new File(store.root,".adopted-sources").exists(),"crashed snapshots escaped the bounded single private history file");break;
    }
    case "adopt-migration": {
      for(boolean fail:List.of(false,true)){
        File child=new File(game,fail?"rollback":"success");base(child);ModStore s=new ModStore(child,new File(child,"private"),api);
        File source=source(s);adopt(s,source,null);Map<String,String> before=snapshot(source);
        File legacy=new File(s.root,"romfs/legacy");legacy.getParentFile().mkdirs();Files.writeString(legacy.toPath(),"legacy");
        ModFiles.Cancel token=new ModFiles.Cancel();
        try{s.migrate(token,(label,b,f,d)->{if(fail&&label.equals("Checking legacy files"))token.cancel();});require(!fail,"migration failure not injected");}
        catch(ModFiles.Invalid expected){require(fail&&expected.code.equals("cancelled"),"unexpected migration error");}
        ModStore reopened=new ModStore(child,s.privateDir,api);reopened.recover();
        require(snapshot(source).equals(before)&&ModScan.scan(reopened,null,new ModFiles.Cancel()).folders.isEmpty(),"migration re-offered or changed adopted original");
        require(reopened.load().size()==(fail?1:2)&&reopened.legacy()==fail,"migration result/rollback incorrect");
      }break;
    }
    case "adopt-upgrade": {
      File source=source(store);adopt(store,source,null);Map<String,Object> record=store.adoptedSources().get(source.getCanonicalPath());
      ModFiles.delete(new File(store.privateDir,"mods/adopted-sources.json"));
      File old=new File(store.root,".adopted-sources/"+ModFiles.sha(source.getCanonicalPath())+".json"),outside=new File(game,"outside");Files.writeString(outside.toPath(),"untouched");
      ModFiles.atomic(old,ModFiles.json(record));traps(old,outside,true);trap(new File(old.getParentFile(),"hardlink.json.tmp"),outside,false);
      require(ModScan.scan(store,null,new ModFiles.Cancel()).folders.isEmpty()&&!new File(store.root,".adopted-sources").exists()&&new File(store.privateDir,"mods/adopted-sources.json").isFile()&&Files.readString(outside.toPath()).equals("untouched"),"game-folder history did not upgrade privately without following old temp links");break;
    }
    case "scan": {
      File inbox=new File(game,"inbox");inbox.mkdirs();
      for(String name:List.of("valid","wrapped","choices","extended","invalid"))new File(store.root,name).mkdirs();
      Files.createDirectories(new File(store.root,"valid/romfslite/Pack").toPath());Files.writeString(new File(store.root,"valid/romfslite/Pack/file").toPath(),"lite");
      Files.createDirectories(new File(store.root,"wrapped/atmosphere/exefs_patches/set").toPath());Files.writeString(new File(store.root,"wrapped/atmosphere/exefs_patches/set/a.ips").toPath(),"PATCH");
      Files.createDirectories(new File(store.root,"choices/options/g/a/romfs").toPath());Files.writeString(new File(store.root,"choices/options/g/a/romfs/file").toPath(),"choice");
      Files.createDirectories(new File(store.root,"extended/romfs_ext").toPath());Files.writeString(new File(store.root,"extended/romfs_ext/file.stub").toPath(),"");
      Files.createDirectories(new File(inbox,"shared/romfs").toPath());Files.writeString(new File(inbox,"shared/romfs/file").toPath(),"shared");
      new File(store.root,".installing-hidden/romfs").mkdirs();install(store,"managed");
      List<ModScan.Folder> found=ModScan.scan(store,inbox,new ModFiles.Cancel()).folders;require(found.size()==6,"scan lost sources or scanned markers/managed IDs");
      require(found.stream().filter(f->f.problem.isEmpty()).count()==5&&found.stream().anyMatch(f->f.directory.getName().equals("invalid")&&f.problem.contains("No romfs")),"invalid folder reason missing");
      require(store.load().size()==1,"discovery quarantined or adopted loose folders");
      ModScan.Folder valid=found.stream().filter(f->f.directory.getName().equals("valid")).findFirst().orElseThrow();
      try{ModScan.adopt(store,valid,inbox,false,new ModFiles.Cancel(),progress);throw new AssertionError("unconfirmed adoption");}catch(ModFiles.Invalid expected){require(expected.code.equals("review_required"),"confirmation error");}
      require(new File(valid.directory,"romfslite/Pack/file").isFile()&&store.load().size()==1,"scan/confirmation changed source or catalog");
      ModScan.Folder ext=found.stream().filter(f->f.directory.getName().equals("extended")).findFirst().orElseThrow();
      try{ModScan.adopt(store,ext,inbox,true,new ModFiles.Cancel(),progress);throw new AssertionError("romfs_ext treated as full files");}catch(ModFiles.Invalid expected){require(expected.code.equals("unsupported_layout"),"extended layout refusal");}
      require(new File(ext.directory,"romfs_ext/file.stub").isFile(),"refused extension lost original");break;
    }
    case "scan-limit": {
      File inbox=new File(game,"inbox");inbox.mkdirs();
      for(int i=270;i>=0;i--){File file=new File(i%2==0?store.root:inbox,String.format("folder-%03d/romfs/file",i));file.getParentFile().mkdirs();Files.writeString(file.toPath(),"new");}
      List<String> expected=new ArrayList<>();
      for(File parent:List.of(store.root,inbox))for(File dir:parent.listFiles())expected.add(dir.getPath());
      expected.sort(ModFiles.UTF8);
      ModScan.Result result=ModScan.scan(store,inbox,new ModFiles.Cancel());
      require(result.folders.size()==256&&result.more&&result.warning.contains("More folders not shown"),"scan overflow did not publish a bounded batch and warning");
      require(result.folders.stream().map(f->f.directory.getPath()).toList().equals(expected.subList(0,256)),"bounded scan is not deterministic path order");
      for(int i=0;i<256;i++)ModFiles.delete(result.folders.get(i).directory);
      result=ModScan.scan(store,inbox,new ModFiles.Cancel());
      require(result.folders.size()==15&&!result.more&&result.warning.isEmpty(),"next scan did not expose remaining folders");break;
    }
    case "adopt-collision": {
      File source=new File(store.root,"collision");
      for(String layout:List.of("romfs","romfslite")){File f=new File(source,layout+"/Pack/original");f.getParentFile().mkdirs();Files.writeString(f.toPath(),layout);}
      ModScan.Folder folder=ModScan.scan(store,null,new ModFiles.Cancel()).folders.get(0);
      try{ModScan.adopt(store,folder,null,true,new ModFiles.Cancel(),progress);throw new AssertionError("canonical collision accepted");}
      catch(ModFiles.Invalid expected){require(expected.code.equals("duplicate")&&expected.getMessage().contains("romfs and romfslite"),"canonical collision lacks a clear preview refusal");}
      for(String layout:List.of("romfs","romfslite"))require(Files.readString(new File(source,layout+"/Pack/original").toPath()).equals(layout),"canonical collision lost an original");
      require(store.load().isEmpty()&&Arrays.stream(store.root.list()).noneMatch(n->n.startsWith(".installing-")),"collision left catalog/staging");break;
    }
    case "adopt-copy": case "adopt-cancel": case "adopt-recover": case "adopt-validation": case "adopt-incoming-crash": case "adopt-committed-crash": case "adopt-journal-crash": {
      File source=source(store),payload=new File(source,"romfslite/Pack/original");
      if(args[0].equals("adopt-validation"))Files.writeString(new File(source,"romfslite/manifest.tsv").toPath(),"Pack/original\t11\t"+"0".repeat(64)+"\t-\n");
      Map<String,String> beforeSource=snapshot(source);
      Object inode=Files.getAttribute(payload.toPath(),"unix:ino");ModScan.Folder folder=ModScan.scan(store,null,new ModFiles.Cancel()).folders.get(0);
      ModPackage p=ModScan.adopt(store,folder,null,true,new ModFiles.Cancel(),progress);
      originals(source,inode);
      if(args[0].equals("adopt-validation")){
        try{p.prepare(new ModFiles.Cancel(),progress);throw new AssertionError("bad manifest accepted");}catch(ModFiles.Invalid expected){require(expected.code.equals("manifest"),"manifest validation bypassed");}
        p.close();originals(source,inode);require(store.load().isEmpty(),"failed validation installed mod");break;
      }
      p.prepare(new ModFiles.Cancel(),progress);originals(source,inode);
      require(ModFiles.list(p.candidates.get(0).mod.data.get("chosenPatches")).isEmpty(),"scan silently selected code patches");
      if(args[0].endsWith("-crash")){
        ModImport.Session.Check before=p.session.beforeCommit;
        if(args[0].equals("adopt-incoming-crash"))p.session.beforeCommit=()->{before.check();throw new IOException("crash before catalog");};
        else if(args[0].equals("adopt-journal-crash"))p.session.beforeCommit=()->{before.check();committedJournal(store,p);throw new IOException("crash after durable decision");};
        else p.session.afterCommit=()->{throw new IOException("crash after catalog");};
        p.reviewed=true;try{p.install(new ModFiles.Cancel(),progress,false);throw new AssertionError("crash not injected");}catch(IOException expected){}
        p.close();originals(source,inode);
        store.recover();require(snapshot(source).equals(beforeSource),"recovery modified the original");
        if(args[0].equals("adopt-incoming-crash")){originals(source,inode);require(store.load().isEmpty(),"uncommitted copy activated");}
        else require(store.load().size()==1&&new File(store.root,store.load().get(0).id+"/base/romfs/Pack/original").isFile()&&ModScan.scan(store,null,new ModFiles.Cancel()).folders.isEmpty(),"durably committed adoption rolled back or source re-offered");
        break;
      }
      if(args[0].equals("adopt-cancel")||args[0].equals("adopt-recover")){
        if(args[0].equals("adopt-cancel"))p.close();else store.recover();
        originals(source,inode);require(snapshot(source).equals(beforeSource)&&store.load().isEmpty(),"cancel/recovery changed source or installed staged copy");break;
      }
      p.reviewed=true;p.install(new ModFiles.Cancel(),progress,false);p.close();ModStore.Mod installed=store.load().get(0);File destination=new File(store.root,installed.id+"/base/romfs/Pack/original");
      require(snapshot(source).equals(beforeSource)&&Files.readString(destination.toPath()).equals("replacement"),"adoption changed source bytes, identities, metadata or entries");
      require(!Files.getAttribute(destination.toPath(),"unix:ino").equals(inode),"adoption moved or aliased the original");
      store.recover();require(store.load().size()==1&&ModScan.scan(store,null,new ModFiles.Cancel()).folders.isEmpty(),"adoption recovery duplicated entry or re-offered source");break;
    }
    case "adopt-links": {
      for(boolean symbolic:List.of(true,false)){
        File child=new File(game,symbolic?"symlink":"hardlink");base(child);ModStore s=new ModStore(child,new File(child,"private"),api);File source=source(s);
        File outside=new File(child,"outside");Files.writeString(outside.toPath(),"outside must not be truncated");
        Path trap=new File(source,".totk-adopted.tmp").toPath();
        if(symbolic)Files.createSymbolicLink(trap,outside.toPath());else Files.createLink(trap,outside.toPath());
        Map<String,String> initial=snapshot(source);
        ModScan.Folder folder=ModScan.scan(s,null,new ModFiles.Cancel()).folders.get(0);
        try{ModScan.adopt(s,folder,null,true,new ModFiles.Cancel(),progress);throw new AssertionError("hostile source link accepted");}
        catch(ModFiles.Invalid expected){require(expected.code.equals("link_or_special"),"unexpected linked source refusal");}
        require(snapshot(source).equals(initial)&&Files.readString(outside.toPath()).equals("outside must not be truncated"),"refusing linked source mutated it");
        Files.delete(trap);
        // A trap placed after the read-only staging pass must also be untouched by commit/recovery.
        try(ModPackage p=ModScan.adopt(s,folder,null,true,new ModFiles.Cancel(),progress)){
          p.prepare(new ModFiles.Cancel(),progress);
          if(symbolic)Files.createSymbolicLink(trap,outside.toPath());else Files.createLink(trap,outside.toPath());
          Map<String,String> before=snapshot(source);
          try(WatchService events=FileSystems.getDefault().newWatchService()){
            source.toPath().register(events,StandardWatchEventKinds.ENTRY_CREATE,StandardWatchEventKinds.ENTRY_DELETE,StandardWatchEventKinds.ENTRY_MODIFY);
            p.reviewed=true;p.install(new ModFiles.Cancel(),progress,false);s.recover();
            require(events.poll()==null,"commit/recovery created, changed or deleted a source entry");
          }
          require(snapshot(source).equals(before)&&Files.readString(outside.toPath()).equals("outside must not be truncated"),"commit/recovery followed a former marker temp link");
          require(s.load().size()==1,"linked temp stopped durable installation");
        }
      }break;
    }
    case "adopt-state": case "adopt-persist-seed": {
      File source=source(store);
      // Old marker names are ordinary source attachments, not scan suppression or app-owned state.
      Files.writeString(new File(source,".totk-adopted").toPath(),"user attachment");
      Map<String,String> before=snapshot(source);ModScan.Folder folder=ModScan.scan(store,null,new ModFiles.Cancel()).folders.get(0);
      require(!folder.changed,"new folder was described as previously imported");
      try(WatchService events=FileSystems.getDefault().newWatchService()){
        source.toPath().register(events,StandardWatchEventKinds.ENTRY_CREATE,StandardWatchEventKinds.ENTRY_DELETE,StandardWatchEventKinds.ENTRY_MODIFY);
        try(ModPackage p=ModScan.adopt(store,folder,null,true,new ModFiles.Cancel(),progress)){p.reviewed=true;p.install(new ModFiles.Cancel(),progress,false);}
        store.recover();require(events.poll()==null,"adoption wrote into or removed the source");
      }
      require(snapshot(source).equals(before),"source is not byte/entry/metadata identical after adoption");
      require(ModScan.scan(new ModStore(game,store.privateDir,api),null,new ModFiles.Cancel()).folders.isEmpty(),"unchanged source re-offered");
      if(args[0].equals("adopt-persist-seed"))break;
      Files.writeString(new File(source,"notes.txt").toPath(),"notes changed");
      List<ModScan.Folder> changed=ModScan.scan(store,null,new ModFiles.Cancel()).folders;
      require(changed.size()==1&&changed.get(0).changed&&changed.get(0).problem.isEmpty(),"top-level size/mtime change not re-offered with note");
      try(ModPackage p=ModScan.adopt(store,changed.get(0),null,true,new ModFiles.Cancel(),progress)){p.reviewed=true;p.install(new ModFiles.Cancel(),progress,false);}
      // Saving an older imported mod must not overwrite the latest source identity.
      List<ModStore.Mod> all=store.load();all.get(0).data.put("enabled",false);store.save(all);
      require(ModScan.scan(store,null,new ModFiles.Cancel()).folders.isEmpty(),"saving older provenance reverted the source record");
      for(ModStore.Mod mod:store.load())store.delete(mod);
      require(ModScan.scan(new ModStore(game,store.privateDir,api),null,new ModFiles.Cancel()).folders.isEmpty(),"deleting mods forgot their unchanged original");
      File held=new File(store.root,".held-original");Files.move(source.toPath(),held.toPath());source(store);
      changed=ModScan.scan(store,null,new ModFiles.Cancel()).folders;
      require(changed.size()==1&&changed.get(0).changed,"replacement directory identity not re-offered");break;
    }
    case "adopt-persist-reopen": {
      File source=new File(store.root,"hand placed");Map<String,String> before=snapshot(source);
      File orphan=new File(store.root,store.load().get(0).id+"/"+ModFiles.TEMP_PREFIX+ModFiles.newId());Files.writeString(orphan.toPath(),"crashed installed metadata");
      store.recover();require(!orphan.exists()&&store.load().size()==1&&ModScan.scan(store,null,new ModFiles.Cancel()).folders.isEmpty(),"fresh process forgot adopted source or private cleanup authority");
      store.delete(store.load().get(0));store.recover();
      require(ModScan.scan(new ModStore(game,store.privateDir,api),null,new ModFiles.Cancel()).folders.isEmpty()&&snapshot(source).equals(before),"fresh process/delete forgot or mutated source");break;
    }
    case "adopt-files-only-interruptions": {
      for(int phase=0;phase<8;phase++){
        File child=new File(game,"phase"+phase);base(child);ModStore s=new ModStore(child,new File(child,"private"),api);
        File source=new File(s.root,"source"),payload=new File(source,"romfslite/Pack/original");payload.getParentFile().mkdirs();Files.writeString(payload.toPath(),"replacement");
        File patch=new File(source,"exefs/a.ips");patch.getParentFile().mkdirs();Files.writeString(patch.toPath(),"PATCH");Files.writeString(new File(source,"notes.txt").toPath(),"notes");
        Object inode=Files.getAttribute(payload.toPath(),"unix:ino");ModScan.Folder folder=ModScan.scan(s,null,new ModFiles.Cancel()).folders.get(0);
        ModFiles.Cancel token=new ModFiles.Cancel();final int point=phase;ModPackage p=null;
        try{
          p=ModScan.adopt(s,folder,null,true,token,(label,b,f,d)->{if(point==0&&label.equals("Copying"))token.cancel();});
          originals(source,inode);
          if(phase==1){p.close();originals(source,inode);continue;}
          if(phase==2){p.prepare(token,(label,b,f,d)->token.cancel());throw new AssertionError("prepare cancellation ignored");}
          p.prepare(token,progress);p.reviewed=true;ModPackage pack=p;
          ModImport.Session.Check before=p.session.beforeCommit;
          if(phase==4){ModImport.Session.Mover mover=p.session.mover;p.session.mover=(from,to,node)->{boolean moved=mover.move(from,to,node);if(to.getName().equals(".installing-"+pack.candidates.get(0).mod.id))throw new IOException("crash after incoming copy");return moved;};}
          if(phase==5)p.session.beforeCommit=()->{before.check();throw new IOException("crash before catalog");};
          if(phase==6)p.session.beforeCommit=()->{before.check();committedJournal(s,pack);throw new IOException("crash after durable catalog decision");};
          if(phase==7)p.session.afterCommit=()->{throw new IOException("crash after catalog");};
          p.install(token,progress,true,()->{
            require(!new File(pack.session.staging,pack.candidates.get(0).mod.id+"/base/exefs/a.ips").exists(),"files-only kept staged code");
            originals(source,inode);
            if(point==3){token.cancel();token.check();}
          });
          throw new AssertionError("interruption not injected at "+phase);
        }catch(IOException expected){require(phase<4?token.cancelled():expected.getMessage().startsWith("crash"),"unexpected failure instead of injected interruption: "+expected);originals(source,inode);}
        finally{if(p!=null)p.close();}
        originals(source,inode);s.recover();
        if(phase<6){originals(source,inode);require(s.load().isEmpty(),"interrupted files-only import activated");}
        else{
          require(s.load().size()==1&&s.load().get(0).patches().isEmpty()&&new File(s.root,s.load().get(0).id+"/base/romfs/Pack/original").isFile(),"durable files-only install rolled back or kept code");
          originals(source,inode);require(ModScan.scan(s,null,new ModFiles.Cancel()).folders.isEmpty(),"committed files-only source re-offered");
        }
      }break;
    }
    case "scan-migration": {
      File legacy=new File(store.root,"Pack/original");legacy.getParentFile().mkdirs();Files.writeString(legacy.toPath(),"legacy");
      Files.writeString(new File(store.root,"manifest.tsv").toPath(),"Pack/original\t6\t"+ModFiles.sha("legacy")+"\t"+ModFiles.sha(new String(new byte[]{4,5,6,7}))+"\n");
      File source=new File(store.root,"new folder/romfslite/new");source.getParentFile().mkdirs();Files.writeString(source.toPath(),"new");
      require(ModScan.scan(store,null,new ModFiles.Cancel()).folders.size()==1,"flat manifest paths were double-scanned");
      store.migrate(new ModFiles.Cancel(),progress);List<ModScan.Folder> found=ModScan.scan(store,null,new ModFiles.Cancel()).folders;
      require(found.size()==1&&found.get(0).directory.getName().equals("new folder")&&source.isFile()&&store.load().size()==1,"legacy migration swallowed new folder");
      try(ModPackage p=ModScan.adopt(store,found.get(0),null,true,new ModFiles.Cancel(),progress)){p.reviewed=true;p.install(new ModFiles.Cancel(),progress,false);}
      store.migrate(new ModFiles.Cancel(),progress);require(store.load().size()==2&&ModScan.scan(store,null,new ModFiles.Cancel()).folders.isEmpty(),"migration/adoption handled a folder twice");break;
    }
    case "catalog": {
      ModStore.Mod one=install(store,"same"),two=install(store,"same"); List<ModStore.Mod> all=store.load(); require(all.size()==2&&!one.id.equals(two.id),"display names became IDs");
      String plan=store.plan(all,false); require(plan.indexOf(one.id)<plan.indexOf(two.id),"import order");
      String manifest=Files.readString(new File(store.root,one.id+"/base/romfs/manifest.tsv").toPath());
      require(manifest.contains(ModFiles.hex(ModFiles.digest().digest(new byte[]{4,5,6,7})))&&manifest.contains("\t-\n"),"original/addition hashes");
      Collections.reverse(all); store.save(all); require(store.load().get(0).id.equals(two.id),"reorder not persisted");
      ModStore.Mod draft=store.load().get(0).copy(); draft.data.put("enabled",false); require(store.load().get(0).enabled(),"draft leaked");
      all=store.load(); all.set(0,draft); store.save(all); require(!store.load().get(0).enabled(),"toggle lost");
      require(store.delete(store.load().get(0)),"delete failed"); require(store.load().size()==1,"delete remains active"); break;
    }
    case "journal": {
      ModStore.Mod mod=install(store,"journal"); mod.data.put("name","after crash");
      File journal=new File(store.root,".transaction.json"); ModFiles.atomic(journal,ModFiles.json(ModFiles.map("schema",1L,"committed",true,"records",List.of(mod.data),"installs",new ArrayList<>())));
      store.recover(); require(store.load().get(0).name().equals("after crash")&&!journal.exists(),"committed journal not finished");
      mod.data.put("name","uncommitted"); ModFiles.atomic(journal,ModFiles.json(ModFiles.map("committed",false,"records",List.of(mod.data),"installs",new ArrayList<>())));
      File staging=new File(store.root,".installing-unfinished"); staging.mkdirs(); Files.writeString(new File(staging,"data").toPath(),"half"); store.recover();
      require(store.load().get(0).name().equals("after crash")&&!staging.exists(),"uncommitted state survived");
      File dir=new File(store.root,mod.id), tomb=new File(store.root,".deleting-"+mod.id); ModFiles.move(dir,tomb); store.recover(); require(store.load().isEmpty()&&!tomb.exists(),"delete resurrected"); break;
    }
    case "options": {
      try(ModPackage p=pack(store,"options",new String[][]{{"romfs/base","base"},{"options/g/info.json","{\"Type\":3,\"Name\":\"Group\",\"Priority\":7}"},{"options/g/a/info.json","{\"Name\":\"A\",\"Priority\":2,\"IsDefaultSelected\":true}"},{"options/g/a/romfs/shared","A"},{"options/g/b/romfs/shared","B"}})) {
        p.prepare(new ModFiles.Cancel(),progress); ModStore.Mod mod=p.candidates.get(0).mod; require(mod.roots().get(0).startsWith("options/"),"option not before base");
        ModStore.Mod draft=mod.copy(); Map<String,Object> group=ModFiles.object(draft.groups().get(0)); ModFiles.object(draft.data.get("chosenOptions")).put((String)group.get("id"),new ArrayList<>());
        try { draft.roots(); throw new AssertionError("required accepted empty"); } catch(ModFiles.Invalid expected) { require(expected.code.equals("options_required"),"wrong cardinality error"); }
        draft.defaults(); require(draft.roots().equals(mod.roots()),"defaults lost"); p.install(new ModFiles.Cancel(),progress,false);
        require(store.load().get(0).roots().equals(mod.roots()),"option metadata roundtrip");
      }
      try(ModPackage p=pack(store,"optional",new String[][]{{"options/one/info.json","{\"Type\":\"Single\"}"},{"options/one/a/info.json","{\"IsDefaultSelected\":true}"},{"options/one/a/romfs/one","A"},{"options/two/info.json","{\"Type\":\"Multi\"}"},{"options/two/b/romfs/two","B"}})) {
        require(Boolean.TRUE.equals(p.preflight(new ModFiles.Cancel(),progress).get("ok")),"optional import preflight refused");
        for(Object g:p.candidates.get(0).mod.groups())require(ModFiles.number(ModFiles.object(g),"minSelected")==0,"declared optional group made required");
        p.install(new ModFiles.Cancel(),progress,false);
        ModStore.Mod mod=store.load().stream().filter(m->m.id.equals(p.candidates.get(0).mod.id)).findFirst().orElseThrow();
        for(Object g:mod.groups())require(ModFiles.number(ModFiles.object(g),"minSelected")==0,"optional cardinality lost on import");
        store.publish(false,new ModFiles.Cancel(),progress);
        String plan=Files.readString(new File(store.root,"active.txt").toPath());
        require(plan.lines().filter(line->line.startsWith("romfs\t"+mod.id+"\t")).count()==1,"launch required unselected optional content");
      }break;
    }
    case "priority": {
      try(ModPackage p=pack(store,"priority",new String[][]{{"romfs/base","base"},{"options/g/info.json","{\"Type\":0}"},{"options/g/a/info.json","{\"Priority\":2,\"IsDefaultSelected\":true}"},{"options/g/a/romfs/file","A"},{"options/g/b/info.json","{\"Priority\":10,\"IsDefaultSelected\":true}"},{"options/g/b/romfs/file","B"}})) {
        p.prepare(new ModFiles.Cancel(),progress); ModStore.Mod mod=p.candidates.get(0).mod; Map<String,Object> group=ModFiles.object(mod.groups().get(0)); Map<String,Object> b=ModFiles.object(ModFiles.list(group.get("options")).get(1)); require(mod.roots().get(0).equals(b.get("root")),"numeric priority inverted");
      } break;
    }
    case "refusals": {
      try { pack(store,"dependencies",new String[][]{{"options/g/info.json","{\"Type\":2,\"Dependencies\":[1]}"},{"options/g/a/romfs/file","A"}}); throw new AssertionError("dependency accepted"); } catch(ModFiles.Invalid expected) { require(expected.code.equals("unsupported_options"),"dependency error"); }
      try { pack(store,"wrong title",new String[][]{{"contents/0000000000000000/romfs/file","A"}}); throw new AssertionError("wrong title accepted"); } catch(ModFiles.Invalid expected) { require(expected.code.equals("wrong_title"),"title error"); }
      try(ModPackage p=pack(store,"bad manifest",new String[][]{{"romfs/file","A"},{"romfs/manifest.tsv","file\t1\t"+"0".repeat(64)+"\t-\n"}})) {
        try { p.prepare(new ModFiles.Cancel(),progress); throw new AssertionError("bad manifest accepted"); } catch(ModFiles.Invalid expected) { require(expected.code.equals("manifest"),"manifest fallback"); }
      } break;
    }
    case "variants": {
      try(ModPackage p=pack(store,"variants",new String[][]{{"A/romfs/file","A"},{"B/romfs/file","B"}})) {
        require(p.ambiguous&&p.candidates.size()==2,"generic siblings guessed"); p.asVariants(); p.prepare(new ModFiles.Cancel(),progress); require(p.candidates.size()==1&&p.candidates.get(0).mod.groups().size()==1,"variants not adapted");
        try { p.candidates.get(0).mod.roots(); throw new AssertionError("variant chosen silently"); } catch(ModFiles.Invalid expected) {}
      }
      try(ModPackage p=pack(store,"collection",new String[][]{{"load/0100F2C0115B6000/A/romfs/file","A"},{"load/0100F2C0115B6000/B/romfs/file","B"}})) { require(!p.ambiguous&&p.candidates.size()==2,"collection flattened"); } break;
    }
    case "common-variants": {
      try(ModPackage p=pack(store,"common",new String[][]{{"romfs/common","base"},{"A/romfs/shared","A"},{"B/romfs/shared","B"}})) {
        p.asVariants();p.prepare(new ModFiles.Cancel(),progress);ModStore.Mod mod=p.candidates.get(0).mod;require(mod.roots().equals(List.of("base")),"common base incorrectly requires a variant");
        Map<String,Object> group=ModFiles.object(mod.groups().get(0)),choice=ModFiles.object(ModFiles.list(group.get("options")).get(1));ModFiles.object(mod.data.get("chosenOptions")).put("variant",new ArrayList<>(List.of(choice.get("id"))));
        require(mod.roots().equals(List.of(choice.get("root"),"base")),"common-base variant did not precede base");p.install(new ModFiles.Cancel(),progress,false);require(store.load().get(0).bytes()==6,"variant payload inventory lost");
      }break;
    }
    case "declaration-edges": {
      try(ModPackage p=pack(store,"romfs names",new String[][]{{"options/romfs/info.json","{\"Type\":\"SingleRequired\"}"},{"options/romfs/romfs/info.json","{\"IsDefaultSelected\":true}"},{"options/romfs/romfs/romfs/file","A"}})) {
        p.install(new ModFiles.Cancel(),progress,false);ModStore.Mod mod=store.load().get(0);Map<String,Object> group=ModFiles.object(mod.groups().get(0));require(group.get("name").equals("romfs")&&ModFiles.object(ModFiles.list(group.get("options")).get(0)).get("name").equals("romfs"),"structural names ate group/choice");
      }
      for(String[][] entries:new String[][][]{
        {{"romfs/base","A"},{"options/g/info.json","{}"}},
        {{"options/g/a/romfs/a","A"},{"options/g/b/info.json","{}"}},
        {{"options/g/info.json","{\"Type\":2,\"Type\":3}"},{"options/g/a/romfs/a","A"}},
        {{"options/g/info.json","{\"Priority\":\"bad\"}"},{"options/g/a/romfs/a","A"}},
        {{"options/g/info.json","{\"Type\":99}"},{"options/g/a/romfs/a","A"}},
        {{"options/g/a/info.json","{\"IsDefaultSelected\":1}"},{"options/g/a/romfs/a","A"}}
      }) {try {pack(store,"bad",entries);throw new AssertionError("invalid option metadata accepted");}catch(ModFiles.Invalid expected){}}
      break;
    }
    case "split-seam": {
      File dir=new File(game,"extracted/v143/romfs");Files.delete(new File(dir,"romfs.bin").toPath());Files.write(new File(dir,"romfs.bin.000").toPath(),new byte[]{4,5});Files.write(new File(dir,"romfs.bin.001").toPath(),new byte[]{6,7});
      File index=new File(dir,"runtime-index.bin");byte[] bytes=Files.readAllBytes(index.toPath());ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN).putLong(24,1).putLong(32,2);Files.write(index.toPath(),bytes);
      try(ModBaseImage image=new ModBaseImage(game,new ModFiles.Cancel())) {require(image.original("Pack/original").equals(ModFiles.hex(ModFiles.digest().digest(new byte[]{5,6}))),"split seam hashed wrong bytes");require(image.original("absent").equals("-"),"added path did not stay added");}break;
    }
    case "multi-journal": {
      for(int phase=0;phase<4;phase++) {
        File child=new File(game,"phase"+phase);base(child);ModStore s=new ModStore(child,new File(child,"private"),api);ModStore.Mod a=install(s,"A"),b=install(s,"B");
        List<ModStore.Mod> changed=new ArrayList<>();for(ModStore.Mod original:List.of(a,b)){ModStore.Mod mod=original.copy();mod.data.put("name",mod.name()+" updated");mod.data.put("revision",2L);changed.add(mod);cloneTree(new File(s.root,mod.id),new File(s.root,".installing-"+mod.id));}
        if(phase>=1)ModFiles.move(new File(s.root,a.id),new File(s.root,".old-"+a.id));
        if(phase>=2)ModFiles.move(new File(s.root,".installing-"+a.id),new File(s.root,a.id));
        if(phase>=3)ModFiles.atomic(new File(s.root,a.id+"/mod.json"),ModFiles.json(changed.get(0).data));
        ModFiles.atomic(new File(s.root,".transaction.json"),ModFiles.json(ModFiles.map("committed",true,"installs",List.of(a.id,b.id),"records",List.of(changed.get(0).data,changed.get(1).data))));
        s.recover();require(s.load().size()==2&&s.load().stream().allMatch(m->m.name().endsWith("updated")),"multi-record crash exposed partial state");require(s.cleanupPending().isEmpty(),"completed replacement left bytes");
      }break;
    }
    case "migration-rollback": {
      for(int phase=0;phase<5;phase++){
        File child=new File(game,"phase"+phase);base(child);ModStore s=new ModStore(child,new File(child,"private"),api);File legacy=new File(s.root,"romfs/file");legacy.getParentFile().mkdirs();Files.writeString(legacy.toPath(),"legacy");
        String token=ModFiles.newId(),backup="v143.migrating-"+token,id=ModFiles.newId(),stage="v143/.installing-"+ModFiles.newId();
        ModFiles.atomic(new File(child,"mods/.migration.json"),ModFiles.json(ModFiles.map("backup",backup,"committed",false,"managed",List.of())));ModFiles.move(s.root,new File(s.root.getParentFile(),backup));ModFiles.mkdir(s.root);
        String[][] moves={{backup+"/romfs/file",stage+"/raw/romfs/file"},{stage+"/raw/romfs/file",stage+"/"+id+"/base/romfs/file"},{stage+"/"+id,"v143/.installing-"+id},{"v143/.installing-"+id,"v143/"+id}};StringBuilder log=new StringBuilder();
        for(int i=0;i<4;i++){log.append(moves[i][0]).append('\t').append(moves[i][1]).append('\n');if(i<phase){File from=ModFiles.child(s.root.getParentFile(),moves[i][0]),to=ModFiles.child(s.root.getParentFile(),moves[i][1]);ModFiles.mkdir(to.getParentFile());ModFiles.move(from,to);}else break;}
        log.append("torn intent");Files.writeString(new File(child,"mods/.migration-moves.tsv").toPath(),log.toString());s.recover();require(Files.readString(legacy.toPath()).equals("legacy")&&s.load().isEmpty(),"migration rollback lost renamed payload");
      }break;
    }
    case "cleanup-pending": {
      ModStore.Mod mod=install(store,"live");File deleting=new File(store.root,".deleting-"+ModFiles.newId()),old=new File(store.root,".old-"+mod.id);deleting.mkdirs();old.mkdirs();Files.writeString(new File(deleting,"retained").toPath(),"bytes");
      require(new ModStore(game,store.privateDir,api).cleanupPending().equals(new TreeSet<>(List.of(deleting.getName(),old.getName())).stream().toList()),"retained cleanup rows disappeared across reopening");require(store.load().size()==1&&!store.plan(store.load(),false).contains(".deleting"),"retained cleanup activated");
      store.recover();require(store.cleanupPending().isEmpty()&&store.load().size()==1,"cleanup retry resurrected/retained removed content");break;
    }
    case "launch": {
      install(store,"launch"); File files=new File(game,"private"); files.mkdirs(); int[] starts={0};
      ModLaunch.start(files,store,false,new ModFiles.Cancel(),progress,()->{},1,42,Runnable::run,(v,n)-> {
        require(new File(store.root,"active.txt").isFile(),"start raced publication");
        require(new File(files,"mods-boot-in-progress").isFile(),"start raced crash marker"); starts[0]++;
      });
      require(starts[0]==1&&ModLaunch.interrupted(files),"boot interruption not recorded");
      Files.writeString(new File(files,"mods-boot-ok").toPath(),"TOTKMODS1\t"+"0".repeat(64)+"\n"); require(ModLaunch.interrupted(files),"unrelated ready signal cleared marker");
      String revision=Files.readAllLines(new File(files,"mods-boot-in-progress").toPath()).get(0).split("\t")[3];
      Files.writeString(new File(files,"mods-boot-ok").toPath(),"TOTKMODS1\t"+revision+"\n"); require(!ModLaunch.interrupted(files),"ready signal ignored");
      require(!ModLaunch.pending(files,store,store.load()),"launched revision still pending");
      api.accept=false;
      try { ModLaunch.start(files,store,false,new ModFiles.Cancel(),progress,()->{},2,42,Runnable::run,(v,n)->starts[0]++); throw new AssertionError("failed preflight launched"); } catch(ModFiles.Invalid expected) {}
      require(starts[0]==1,"stale plan started");
      try { ModLaunch.locked(files,()-> { throw new IOException("pending start"); },()-> { throw new AssertionError("locked mutation ran"); }); throw new AssertionError("gate ignored"); } catch(IOException expected) {}
      api.accept=true; ModLaunch.start(files,store,true,new ModFiles.Cancel(),progress,()->{},3,42,Runnable::run,(v,n)->starts[0]++);
      require(starts[0]==2&&!new File(files,"mods-boot-in-progress").exists()&&store.load().get(0).enabled(),"vanilla changed persistent selection");
      break;
    }
    case "launch-main-check": {
      install(store,"launch");File files=new File(game,"private");files.mkdirs();
      ExecutorService main=Executors.newSingleThreadExecutor(),worker=Executors.newSingleThreadExecutor();
      try {
        CountDownLatch checked=new CountDownLatch(1);int[] starts={0};
        Executor handoff=task->{
          main.execute(()->{require(GameLock.check(files,false).free(),"refresh saw a premature launch marker");checked.countDown();});
          main.execute(task);
        };
        Future<?> launch=worker.submit(()->{try {ModLaunch.start(files,store,false,new ModFiles.Cancel(),progress,()->{},1,42,handoff,(v,n)->{
          require(checked.getCount()==0,"launch bypassed preceding main refresh");starts[0]++;
        });}catch(IOException error){throw new UncheckedIOException(error);}});
        launch.get(5,TimeUnit.SECONDS);require(starts[0]==1,"main-thread check blocked launch");
      }finally{worker.shutdownNow();main.shutdownNow();}
      break;
    }
    case "preflight": {
      install(store,"launch"); store.publish(false,new ModFiles.Cancel(),progress); String old=Files.readString(new File(store.root,"active.txt").toPath()); api.accept=false;
      try { store.publish(false,new ModFiles.Cancel(),progress); throw new AssertionError("preflight ignored"); } catch(ModFiles.Invalid expected) {}
      require(Files.readString(new File(store.root,"active.txt").toPath()).equals(old),"failed candidate replaced active");
      api.accept=true; String desired=ModFiles.json(store.load().get(0).data); store.publish(true,new ModFiles.Cancel(),progress);
      require(Files.readAllLines(new File(store.root,"active.txt").toPath()).size()==1,"vanilla has payload"); require(ModFiles.json(store.load().get(0).data).equals(desired),"vanilla changed settings"); break;
    }
    case "later-setting": {
      Api settingsApi=new Api(){
        public Map<String,Object> preflight(File selected,File plan)throws IOException{
          boolean blocked=new File(selected,"totk.env").exists();
          String id=Files.readString(plan.toPath()).split("\n")[1].split("\t")[1];
          return ModFiles.map("ok",!blocked,"errors",blocked?List.of(ModFiles.map("code","romfs_builtin","modId",id,"file","UI/LayoutArchive/Common.Product.140","owner","native UI layout","message","TOTK_ROMFS_PATCHES conflicts")):List.of(),"warnings",List.of());
        }
      };
      ModStore selected=new ModStore(game,store.privateDir,settingsApi);ModStore.Mod mod=install(selected,"Xbox UI");
      selected.publish(false,new ModFiles.Cancel(),progress);File active=new File(selected.root,"active.txt");String before=Files.readString(active.toPath());
      Files.writeString(new File(game,"totk.env").toPath(),"TOTK_ROMFS_PATCHES=wide-ui\n");
      try{selected.publish(false,new ModFiles.Cancel(),progress);throw new AssertionError("changed setting reused old validation");}
      catch(ModFiles.Invalid blocked){require(blocked.getMessage().contains(mod.name())&&blocked.getMessage().contains("TOTK_ROMFS_PATCHES")&&!blocked.getMessage().contains("\"modId\""),"Play refusal lost readable mod/setting");}
      require(Files.readString(active.toPath()).equals(before),"blocked launch published another plan");break;
    }
    case "safety": {
      Api missing = new Api() {
        public Map<String,Object> preflight(File game,File plan)throws IOException {
          boolean patches=Files.readString(plan.toPath()).contains("\npatch\t");
          boolean blocked=patches&&prepared==0;
          return ModFiles.map("ok",!blocked,"safety",prepared==0?"missing":"ok","errors",blocked?List.of(ModFiles.map("code","safety_missing")):List.of());
        }
      };
      ModStore safetyStore=new ModStore(game,store.privateDir,missing);
      install(safetyStore,"files");safetyStore.publish(false,new ModFiles.Cancel(),progress);
      require(missing.prepared==0,"RomFS-only import/start required original setup picks");
      try(ModPackage p=pack(safetyStore,"code",new String[][]{{"exefs/"+"a".repeat(64)+".ips","PATCH"}})) {require(Boolean.TRUE.equals(p.preflight(new ModFiles.Cancel(),progress).get("ok")),"code preparation refused");p.install(new ModFiles.Cancel(),progress,false);}
      require(missing.prepared==1,"selected code did not prepare missing safety");
      safetyStore.publish(false,new ModFiles.Cancel(),progress);require(missing.prepared==1,"valid safety prepared again");
      safetyStore.publish(true,new ModFiles.Cancel(),progress);require(missing.prepared==1,"vanilla prepared code metadata");
      break;
    }
    case "migration": {
      File legacy=new File(store.root,"romfs"); legacy.mkdirs(); Files.writeString(new File(legacy,"added").toPath(),"legacy");
      File nested=new File(store.root,"notes/deep");nested.mkdirs();Files.writeString(new File(nested,"keep.txt").toPath(),"keep");Object inode=Files.getAttribute(new File(legacy,"added").toPath(),"unix:ino");
      Files.writeString(new File(store.root,"readme.txt").toPath(),"attachment");
      store.migrate(new ModFiles.Cancel(),progress); require(!store.legacy()&&store.load().size()==1,"nested legacy not migrated");
      require(Files.readString(new File(store.root,store.load().get(0).id+"/base/romfs/added").toPath()).equals("legacy"),"legacy bytes lost");
      require(Files.getAttribute(new File(store.root,store.load().get(0).id+"/base/romfs/added").toPath(),"unix:ino").equals(inode),"same-filesystem migration recopied payload");
      File attachment=Arrays.stream(store.root.getParentFile().listFiles()).filter(f->f.getName().startsWith("legacy-attachments-")).findFirst().orElseThrow();require(new File(attachment,"notes/deep/keep.txt").isFile()&&!new File(attachment,"romfs/added").exists(),"attachments lost unrelated tree or retained payload alias");
      require(Arrays.stream(store.root.getParentFile().listFiles()).anyMatch(f->f.getName().startsWith("legacy-attachments-")&&new File(f,"readme.txt").isFile()),"unrelated attachment lost");
      File flat=new File(game,"flat"); base(flat); ModStore fs=new ModStore(flat,new File(flat,"private"),api); fs.root.mkdirs();
      Files.writeString(new File(fs.root,"added").toPath(),"flat");
      Files.writeString(new File(fs.root,"manifest.tsv").toPath(),"added\t4\t"+ModFiles.sha("flat")+"\t-\n");
      fs.migrate(new ModFiles.Cancel(),progress); require(fs.load().size()==1&&!fs.legacy(),"flat legacy migration");
      File remaining=new File(fs.root,"romfs"); remaining.mkdirs(); Files.writeString(new File(remaining,"another").toPath(),"mixed");
      fs.migrate(new ModFiles.Cancel(),progress); require(fs.load().size()==2,"mixed legacy shadowed managed records"); break;
    }
    case "replace": {
      ModStore.Mod old=install(store,"old");
      try(ModPackage p=pack(store,"replacement",new String[][]{{"romfs/new","replacement"}})) {
        p.replace(old); p.install(new ModFiles.Cancel(),progress,false);
      }
      require(store.load().size()==1&&store.load().get(0).id.equals(old.id),"replace changed stable ID");
      require(!new File(store.root,old.id+"/base/romfs/added").exists()&&new File(store.root,old.id+"/base/romfs/new").isFile(),"replace mixed old payload");
      require(store.delete(store.load().get(0)),"replacement delete failed");
      for(int recovery=0;recovery<2;recovery++){
        store.recover();require(store.load().isEmpty(),"deleted replacement resurrected in catalog");
        try(java.util.stream.Stream<Path> paths=Files.walk(store.root.toPath())){require(paths.noneMatch(p->p.getFileName().toString().equals("added")||p.getFileName().toString().equals("new")),"deleted payload resurrected");}
      }break;
    }
    case "quarantine": {
      ModStore.Mod mod=install(store,"broken"); Files.writeString(new File(store.root,mod.id+"/mod.json").toPath(),"{broken"); require(!store.load().get(0).error.isEmpty(),"corrupt catalog hidden");
      try { store.plan(store.load(),false); throw new AssertionError("corrupt active"); } catch(ModFiles.Invalid expected) {}
      require(store.plan(Collections.emptyList(),true).split("\n").length==1,"vanilla blocked"); break;
    }
   }
   System.out.println("passed "+args[0]);
 }
}'''


class ModStoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not shutil.which('javac'):
            raise unittest.SkipTest('host JDK required')
        cls.temp = tempfile.TemporaryDirectory(prefix='mod-store-')
        cls.addClassCleanup(cls.temp.cleanup)
        cls.work = Path(cls.temp.name)
        probe = cls.work / 'ModStoreProbe.java'; probe.write_text(PROBE)
        cls.classes = cls.work / 'classes'
        subprocess.run(['javac', '--release', '17', '-d', str(cls.classes), str(probe), *local_sources(cls.work),
                        *map(str, (JAVA / p for p in ('ModScan.java', 'ModLocal.java', 'ModImport.java', 'ModFiles.java', 'ModStore.java', 'ModPackage.java', 'ModBaseImage.java', 'ModLaunch.java', 'SaveManager.java', 'Settings.java', 'GameLock.java')))],
                       check=True, text=True, timeout=30)

    def test_catalog_options_recovery_and_launch(self):
        for mode in ('scan', 'scan-limit', 'adopt-collision', 'adopt-copy', 'adopt-cancel', 'adopt-recover', 'adopt-validation', 'adopt-incoming-crash', 'adopt-committed-crash', 'adopt-journal-crash', 'adopt-files-only-interruptions', 'scan-migration', 'catalog', 'journal', 'options', 'priority', 'refusals', 'variants', 'common-variants', 'declaration-edges', 'split-seam', 'multi-journal', 'migration-rollback', 'cleanup-pending', 'preflight', 'later-setting', 'safety', 'quarantine', 'migration', 'replace', 'launch', 'launch-main-check'):
            with self.subTest(mode=mode):
                case = tempfile.mkdtemp(dir=self.work)
                result = subprocess.run(['java', *JAVA_FLAGS, '-cp', str(self.classes), 'com.aure.totk.setup.ModStoreProbe', mode, case],
                                        capture_output=True, text=True, timeout=15)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn('passed ' + mode, result.stdout)


    def test_atomic_targets_and_write_helpers_reject_planted_links(self):
        for mode in ('atomic-links', 'helper-links'):
            with self.subTest(mode=mode):
                result = subprocess.run(['java', *JAVA_FLAGS, '-cp', str(self.classes), 'com.aure.totk.setup.ModStoreProbe', mode,
                                         tempfile.mkdtemp(dir=self.work)], capture_output=True, text=True, timeout=15)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_crashed_atomic_temporaries_are_reclaimed_without_following_links(self):
        result = subprocess.run(['java', *JAVA_FLAGS, '-cp', str(self.classes), 'com.aure.totk.setup.ModStoreProbe', 'temp-recovery',
                                 tempfile.mkdtemp(dir=self.work)], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_temporary_recovery_requires_committed_ownership_and_excludes_sources(self):
        result = subprocess.run(['java', *JAVA_FLAGS, '-cp', str(self.classes), 'com.aure.totk.setup.ModStoreProbe', 'temp-source-ownership',
                                 tempfile.mkdtemp(dir=self.work)], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_advisory_provenance_never_blocks_normal_play(self):
        result = subprocess.run(['java', *JAVA_FLAGS, '-cp', str(self.classes), 'com.aure.totk.setup.ModStoreProbe', 'advisory-provenance',
                                 tempfile.mkdtemp(dir=self.work)], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_cleanup_ownership_requires_private_app_commit_authority(self):
        for mode in ('ownership-authority', 'ownership-journal'):
            with self.subTest(mode=mode):
                result = subprocess.run(['java', *JAVA_FLAGS, '-cp', str(self.classes), 'com.aure.totk.setup.ModStoreProbe', mode,
                                         tempfile.mkdtemp(dir=self.work)], capture_output=True, text=True, timeout=15)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_delete_links_and_recover_unfinished_changes_without_data_loss(self):
        for mode in ('delete-links', 'journal-preflight', 'recovery-retry', 'recovery-discard', 'recovery-malformed'):
            with self.subTest(mode=mode):
                result = subprocess.run(['java', *JAVA_FLAGS, '-cp', str(self.classes), 'com.aure.totk.setup.ModStoreProbe', mode,
                                         tempfile.mkdtemp(dir=self.work)], capture_output=True, text=True, timeout=15)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_discard_preservation_survives_every_crash_step(self):
        for mode in ('discard-crashes', 'discard-large'):
            with self.subTest(mode=mode):
                result = subprocess.run(['java', *JAVA_FLAGS, '-cp', str(self.classes), 'com.aure.totk.setup.ModStoreProbe', mode,
                                         tempfile.mkdtemp(dir=self.work)], capture_output=True, text=True, timeout=45)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_unreadable_discard_preserves_raw_journal_and_inflight_entries_across_crashes(self):
        result = subprocess.run(['java', *JAVA_FLAGS, '-cp', str(self.classes), 'com.aure.totk.setup.ModStoreProbe', 'discard-raw',
                                 tempfile.mkdtemp(dir=self.work)], capture_output=True, text=True, timeout=45)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_adoption_retention_and_migration(self):
        for mode in ('adopt-bound', 'adopt-migration', 'adopt-upgrade'):
            with self.subTest(mode=mode):
                result = subprocess.run(['java', *JAVA_FLAGS, '-cp', str(self.classes), 'com.aure.totk.setup.ModStoreProbe', mode,
                                         tempfile.mkdtemp(dir=self.work)], capture_output=True, text=True, timeout=45)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_adoption_never_mutates_sources_and_tracks_changes(self):
        for mode in ('adopt-links', 'adopt-state'):
            with self.subTest(mode=mode):
                result = subprocess.run(['java', *JAVA_FLAGS, '-cp', str(self.classes), 'com.aure.totk.setup.ModStoreProbe', mode,
                                         tempfile.mkdtemp(dir=self.work)], capture_output=True, text=True, timeout=15)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_adopted_sources_survive_process_restart(self):
        case = tempfile.mkdtemp(dir=self.work)
        for mode in ('adopt-persist-seed', 'adopt-persist-reopen'):
            result = subprocess.run(['java', *JAVA_FLAGS, '-cp', str(self.classes), 'com.aure.totk.setup.ModStoreProbe', mode, case],
                                    capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main()
