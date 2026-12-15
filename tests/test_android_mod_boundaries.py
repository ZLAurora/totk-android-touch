"""Run the production SAF walker and safety-input/JNI lifetime boundary with Java contract doubles."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from mod_local_host import sources as local_sources, JAVA_FLAGS
from test_android_mod_store import JAVA

STUBS = {
'org/json/JSONException.java': '''package org.json;public class JSONException extends Exception {public JSONException(Throwable e){super(e);}}''',
'org/json/JSONObject.java': r'''package org.json;
import java.util.*;import com.aure.totk.setup.JsonBridge;
public class JSONObject {
 public final Map<String,Object> values;public JSONObject(){values=new LinkedHashMap<>();}public JSONObject(String s)throws JSONException{try{values=JsonBridge.parse(s);}catch(Exception e){throw new JSONException(e);}}public JSONObject(Map<String,Object> m){values=m;}
 public JSONObject put(String k,Object v)throws JSONException{values.put(k,v);return this;}public Iterator<String> keys(){return values.keySet().iterator();}
 public JSONObject optJSONObject(String k){Object o=values.get(k);return o instanceof JSONObject?(JSONObject)o:o instanceof Map?new JSONObject((Map)o):null;}
 public JSONObject getJSONObject(String k)throws JSONException{JSONObject o=optJSONObject(k);if(o==null)throw new JSONException(new Exception(k));return o;}
 public JSONArray getJSONArray(String k)throws JSONException{Object o=values.get(k);if(o instanceof JSONArray)return (JSONArray)o;if(o instanceof List)return new JSONArray((List)o);throw new JSONException(new Exception(k));}
 public String optString(String k){return optString(k,"");}public String optString(String k,String fallback){Object o=values.get(k);return o instanceof String?(String)o:fallback;}public String getString(String k)throws JSONException{if(!(values.get(k) instanceof String))throw new JSONException(new Exception(k));return (String)values.get(k);}
 public long optLong(String k,long fallback){Object o=values.get(k);return o instanceof Number?((Number)o).longValue():fallback;}
 public String toString(){return JsonBridge.json(plain(values));}public static Object plain(Object v){if(v instanceof JSONObject)return plain(((JSONObject)v).values);if(v instanceof JSONArray)return plain(((JSONArray)v).values);if(v instanceof Map){Map<String,Object> m=new LinkedHashMap<>();((Map<?,?>)v).forEach((k,x)->m.put(k.toString(),plain(x)));return m;}if(v instanceof Collection){List<Object> a=new ArrayList<>();for(Object x:(Collection<?>)v)a.add(plain(x));return a;}return v;}
}''',
'org/json/JSONArray.java': '''package org.json;import java.util.*;public class JSONArray {public final List<Object> values;public JSONArray(){values=new ArrayList<>();}public JSONArray(Collection<?> c){values=new ArrayList<>(c);}public JSONArray put(Object o){values.add(o);return this;}public int length(){return values.size();}public JSONObject getJSONObject(int i){Object o=values.get(i);return o instanceof JSONObject?(JSONObject)o:new JSONObject((Map)o);}public String getString(int i){return (String)values.get(i);}}''',
'JsonBridge.java': '''package com.aure.totk.setup;import java.util.*;public class JsonBridge {public static Map<String,Object> parse(String s)throws java.io.IOException{return ModFiles.object(ModFiles.parse(s));}public static String json(Object o){return ModFiles.json(o);}}''',
'android/net/Uri.java': '''package android.net;public class Uri {public final String id;public Uri(String s){id=s;}public static Uri parse(String s){return new Uri(s);}public String toString(){return id;}public String getLastPathSegment(){return id;}public boolean equals(Object o){return o instanceof Uri&&id.equals(((Uri)o).id);}public int hashCode(){return id.hashCode();}}''',
'android/content/SharedPreferences.java': '''package android.content;import java.util.*;public class SharedPreferences {final Map<String,String> values=new HashMap<>();public String getString(String k,String d){return values.getOrDefault(k,d);}public Editor edit(){return new Editor();}public class Editor {public Editor putString(String k,String v){values.put(k,v);return this;}public void apply(){}}}''',
'android/content/Intent.java': '''package android.content;public class Intent {public static final int FLAG_GRANT_READ_URI_PERMISSION=1;}''',
'android/content/UriPermission.java': '''package android.content;public class UriPermission {public android.net.Uri getUri(){return new android.net.Uri("");}}''',
'android/content/Context.java': '''package android.content;import java.io.*;public class Context {public static final int MODE_PRIVATE=0;public final File game;public final ContentResolver resolver=new ContentResolver();final SharedPreferences prefs=new SharedPreferences();public Context(File f){game=f;}public Context getApplicationContext(){return this;}public SharedPreferences getSharedPreferences(String n,int m){return prefs;}public ContentResolver getContentResolver(){return resolver;}public File getFilesDir(){return game;}public File getNoBackupFilesDir(){return game;}public android.content.pm.ApplicationInfo getApplicationInfo(){return new android.content.pm.ApplicationInfo();}public android.content.pm.PackageManager getPackageManager(){return new android.content.pm.PackageManager();}public String getPackageName(){return "test";}public android.content.res.AssetManager getAssets(){throw new AssertionError("safety opened unrelated APK assets");}}''',
'android/content/ContentResolver.java': r'''package android.content;
import java.io.*;import java.util.*;import android.net.Uri;import android.os.*;import android.database.Cursor;
public class ContentResolver {
 public final Map<String,List<String[]>> rows=new HashMap<>();public final Map<String,File> files=new HashMap<>();public final List<String> opened=new ArrayList<>();public Bundle extras=new Bundle();
 public Runnable onOpen;
 public Cursor query(Uri u,String[] c,String a,String[] b,String d){return query(u,c,a,b,d,null);}public Cursor query(Uri u,String[] c,String a,String[] b,String d,CancellationSignal s){if(s!=null)s.throwIfCanceled();List<String[]> list=rows.get(u.id);if(list==null)throw new IllegalArgumentException("missing provider row "+u);return new Cursor(list,extras);}
 public ParcelFileDescriptor openFileDescriptor(Uri u,String m)throws IOException{return openFileDescriptor(u,m,null);}public ParcelFileDescriptor openFileDescriptor(Uri u,String m,CancellationSignal s)throws IOException{if(s!=null)s.throwIfCanceled();opened.add(u.id);File f=files.get(u.id);if(f==null)throw new FileNotFoundException(u.id);if(onOpen!=null)onOpen.run();return ParcelFileDescriptor.open(f,0);}
 public List<UriPermission> getPersistedUriPermissions(){return List.of();}public void takePersistableUriPermission(Uri u,int f){}public void releasePersistableUriPermission(Uri u,int f){}
}''',
'android/database/Cursor.java': '''package android.database;import java.util.*;import android.os.Bundle;public class Cursor implements AutoCloseable {final List<String[]> rows;final Bundle extras;int at=-1;public Cursor(List<String[]> r,Bundle e){rows=r;extras=e;}public boolean moveToFirst(){at=0;return !rows.isEmpty();}public boolean moveToNext(){return ++at<rows.size();}public boolean isNull(int i){return rows.get(at)[i]==null;}public String getString(int i){return rows.get(at)[i];}public long getLong(int i){return Long.parseLong(getString(i));}public Bundle getExtras(){return extras;}public void close(){}}''',
'android/os/Bundle.java': '''package android.os;import java.util.*;public class Bundle {public final Map<String,Object> values=new HashMap<>();public boolean getBoolean(String k){return Boolean.TRUE.equals(values.get(k));}public String getString(String k){return (String)values.get(k);}}''',
'android/os/CancellationSignal.java': '''package android.os;public class CancellationSignal {boolean canceled;public void cancel(){canceled=true;}public void throwIfCanceled(){if(canceled)throw new IllegalStateException("cancelled");}}''',
'android/provider/DocumentsContract.java': '''package android.provider;import android.net.Uri;public class DocumentsContract {public static final String EXTRA_LOADING="loading",EXTRA_ERROR="error";public static String getTreeDocumentId(Uri u){return u.id;}public static Uri buildDocumentUriUsingTree(Uri u,String id){return new Uri("doc:"+id);}public static Uri buildChildDocumentsUriUsingTree(Uri u,String id){return new Uri("children:"+id);}public static class Document {public static final String COLUMN_DOCUMENT_ID="id",COLUMN_DISPLAY_NAME="name",COLUMN_MIME_TYPE="mime",COLUMN_SIZE="size",MIME_TYPE_DIR="dir";}}''',
'android/provider/OpenableColumns.java': '''package android.provider;public class OpenableColumns {public static final String DISPLAY_NAME="name",SIZE="size";}''',
'android/content/pm/ApplicationInfo.java': '''package android.content.pm;public class ApplicationInfo {public String nativeLibraryDir="/unused";}''',
'android/content/pm/PackageInfo.java': '''package android.content.pm;public class PackageInfo {public long lastUpdateTime;public long getLongVersionCode(){return 1;}}''',
'android/content/pm/PackageManager.java': '''package android.content.pm;public class PackageManager {public static class NameNotFoundException extends Exception {}public PackageInfo getPackageInfo(String n,int f)throws NameNotFoundException{return new PackageInfo();}}''',
'android/content/res/AssetManager.java': '''package android.content.res;import java.io.*;public class AssetManager {public InputStream open(String s)throws IOException{throw new FileNotFoundException();}public AssetFileDescriptor openFd(String s)throws IOException{throw new FileNotFoundException();}}''',
'android/content/res/AssetFileDescriptor.java': '''package android.content.res;import java.io.*;public class AssetFileDescriptor implements Closeable {public android.os.ParcelFileDescriptor getParcelFileDescriptor(){return null;}public long getStartOffset(){return 0;}public long getLength(){return 0;}public void close(){}}''',
'Contracts.java': r'''package com.aure.totk.setup;
import android.content.*;import android.net.Uri;import java.io.*;import java.util.*;
class FileAccess {static int calls;static File directFile(Context c,Uri u,long n){calls++;return null;}static boolean granted(){return true;}static String treePath(Context c,Uri u){throw new AssertionError("unsafe local tree shortcut");}}
class SaveMirror {static String folderString(Context c){return "";}}
class StorageLocation {static long partBytes(Context c,File g){return 0;}}
class InstallState {static File gameDir(Context c){return c.game;}boolean done(String s){return false;}}
class Strings {static final String MODS_SAFETY_INPUTS_HINT="original picks",MODS_SAFETY_PREPARING="safety";}
class NativeSetup {
 static {ModBoundaryProbe.initialized=true;}interface Listener {void onProgress(String s,long a,long b,String d);}static void cancel(){ModBoundaryProbe.cancelCalls++;}
 static String modsPreflight(String s){return ModBoundaryProbe.diagnostic;}static String modsInspectPatch(String s){throw new AssertionError("unexpected inspect");}
 static String modsPrepareSafety(String s,Listener listener){
  ModBoundaryProbe.nativeCalls++;try {
   Map<String,Object> request=ModFiles.object(ModFiles.parse(s));ModBoundaryProbe.require(!request.containsKey("stages")&&!request.containsKey("fonts")&&!request.containsKey("shaderList"),"ordinary setup work requested");
   Map<String,Object> inputs=ModFiles.object(request.get("inputs"));ModBoundaryProbe.require(!inputs.containsKey("romfs"),"RomFS leaked to safety JNI");
   for(Object value:inputs.values()) {List<?> entries=value instanceof List?(List<?>)value:List.of(value);for(Object entry:entries){int fd=(int)ModFiles.number(ModFiles.object(entry),"fd");ModBoundaryProbe.borrowed.add(fd);ModBoundaryProbe.require(java.nio.file.Files.readString(java.nio.file.Path.of("/proc/self/fd/"+fd)).equals("original"),"borrowed descriptor was closed before JNI");}}
   listener.onProgress("main",1,1,"done");if(ModBoundaryProbe.linkage)throw new UnsatisfiedLinkError("double");return ModBoundaryProbe.refuse?"{\"ok\":false,\"errors\":[{\"code\":\"missing_input\"}],\"safety\":\"missing\",\"path\":\"\"}":"{\"ok\":true,\"errors\":[],\"safety\":\"ok\",\"path\":\"sidecar\"}";
  }catch(IOException e){throw new java.io.UncheckedIOException(e);}
 }
}''',
}
PROBE = r'''package com.aure.totk.setup;
import android.content.*;import android.net.Uri;import java.io.*;import java.nio.file.*;import java.util.*;
public class ModBoundaryProbe {
 static boolean initialized,refuse,linkage;static int nativeCalls,cancelCalls;static final List<Integer> borrowed=new ArrayList<>();
 static String diagnostic;
 static void require(boolean yes,String why){if(!yes)throw new AssertionError(why);}
 public static void main(String[] args)throws Exception {
  File game=new File(args[1]);game.mkdirs();Context context=new Context(game);File source=new File(game,"source");Files.writeString(source.toPath(),"original");String mode=args[0];
  if(mode.equals("large-diagnostic")){
    List<Object> winners=new ArrayList<>();for(int i=0;i<500;i++)winners.add(ModFiles.map("path","p".repeat(2200)+i,"winner","alpha","shadowed",List.of("beta")));
    diagnostic=ModFiles.json(ModFiles.map("ok",true,"errors",List.of(),"warnings",List.of(),"romfsWinners",winners,"romfsWinnerCount",500L,"safety","ok"));
    require(diagnostic.length()>ModFiles.JSON_LIMIT,"fixture did not exceed metadata size");
    Map<String,Object> result=new ModNative(context).preflight(game,new File(game,"active.txt"));
    require(Boolean.TRUE.equals(result.get("ok"))&&ModFiles.number(result,"romfsWinnerCount")==500&&ModFiles.list(result.get("romfsWinners")).equals(winners),"valid native result lost counts/details");
    try{ModFiles.parse(diagnostic);throw new AssertionError("metadata limit changed");}catch(ModFiles.Invalid expected){}
    return;
  }
  if(mode.startsWith("provider")) {
   context.resolver.rows.put("doc:root",Collections.singletonList(new String[]{"root","romfs","dir"}));
   context.resolver.rows.put("children:root",Collections.singletonList(new String[]{mode.equals("provider-cycle")?"root":"file",mode.equals("provider-name")?"../escape":"payload",mode.equals("provider-cycle")?"dir":"file"}));
   context.resolver.files.put("doc:file",source);if(mode.equals("provider-incomplete"))context.resolver.extras.values.put("loading",true);
   boolean success=false;File version=new File(game,"mods/v143");
   try(ModImport.Session session=new ModImport.Session(version,"provider",new ModFiles.Cancel(),(p,b,n,d)->{})) {
    ModDocuments.stage(context,new Uri("root"),true,session);success=true;require(session.files.size()==1&&session.files.get(0).sha.equals(ModFiles.sha("original")),"provider bytes were not imported");
   }catch(IOException expected){require(!mode.equals("provider"),expected.toString());}
   require(success==mode.equals("provider"),"unsafe/incomplete provider was accepted");require(FileAccess.calls==0,"SAF import tried direct filesystem access");require(version.list().length==0&&android.system.Os.openCount()==0,"provider left staging/descriptors");return;
  }
  Inputs inputs=Inputs.load(context);inputs.route=mode.equals("containers")?Inputs.CONTAINERS:Inputs.DECRYPTED;
  context.resolver.files.put("main",source);context.resolver.files.put("base",source);context.resolver.files.put("update",source);context.resolver.files.put("keys",source);
  inputs.items.put("romfs",List.of(new Inputs.Item(new Uri("never-open-romfs"),"romfs",8)));
  if(!mode.equals("missing"))for(String role:inputs.roles())if(!role.equals("romfs"))inputs.items.put(role,List.of(new Inputs.Item(new Uri(role.equals("exefs")?"main":role),role,8)));
  if(mode.equals("revoked"))context.resolver.files.remove("main");inputs.save();ModFiles.Cancel cancel=new ModFiles.Cancel();if(mode.equals("cancel-before"))cancel.cancel();refuse=mode.equals("refused");linkage=mode.equals("linkage");
  if(mode.equals("cancel-input"))context.resolver.onOpen=cancel::cancel;
  boolean success=false;
  try {new ModNative(context).prepare(game,cancel,(p,b,n,d)->{if(mode.equals("cancel-native"))cancel.cancel();});success=true;}
  catch(IOException expected){require(!mode.equals("exefs")&&!mode.equals("containers"),expected.toString());if(mode.equals("refused"))require(expected instanceof ModFiles.Invalid&&((ModFiles.Invalid)expected).code.equals("safety_inputs"),"native missing_input did not reopen setup picks");}
  require(success==(mode.equals("exefs")||mode.equals("containers")),"incorrect preparation outcome");
  if(mode.equals("missing")||mode.equals("revoked")||mode.equals("cancel-before")||mode.equals("cancel-input"))require(!initialized&&nativeCalls==0,"missing/cancelled picks touched native library");else require(nativeCalls==1&&!borrowed.isEmpty(),"safety JNI was not reached");
  require(!context.resolver.opened.contains("never-open-romfs"),"irrelevant RomFS input opened");for(int fd:borrowed)require(!Files.exists(Path.of("/proc/self/fd/"+fd)),"borrowed descriptor leaked after JNI");if(mode.equals("cancel-native"))require(cancelCalls==1,"cancellation did not reach native");
  require(android.system.Os.openCount()==0,"setup input descriptor leaked");
 }
}'''

class ModBoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not shutil.which('javac'):
            raise unittest.SkipTest('host JDK required')
        cls.temp = tempfile.TemporaryDirectory(prefix='mod-boundary-')
        cls.addClassCleanup(cls.temp.cleanup)
        cls.work = Path(cls.temp.name)
        files = local_sources(cls.work)
        for name, content in {**STUBS, 'ModBoundaryProbe.java': PROBE}.items():
            path = cls.work / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
            files.append(str(path))
        cls.classes = cls.work / 'classes'
        subprocess.run(['javac', '--release', '17', '-d', str(cls.classes), *files,
                        *map(str, (JAVA / p for p in ('ModScan.java', 'Inputs.java', 'ModNative.java', 'ModDocuments.java', 'ModLocal.java', 'ModImport.java', 'ModFiles.java', 'ModStore.java', 'ModPackage.java', 'ModBaseImage.java', 'ModLaunch.java', 'SaveManager.java', 'Settings.java', 'GameLock.java')))], check=True, text=True, timeout=30)

    def test_safety_borrowing_and_provider_security(self):
        for mode in ('large-diagnostic', 'exefs', 'containers', 'missing', 'revoked', 'cancel-before', 'cancel-input', 'cancel-native', 'refused', 'linkage', 'provider', 'provider-cycle', 'provider-name', 'provider-incomplete'):
            with self.subTest(mode=mode):
                result = subprocess.run(['java', *JAVA_FLAGS, '-cp', str(self.classes), 'com.aure.totk.setup.ModBoundaryProbe', mode, tempfile.mkdtemp(dir=self.work)], capture_output=True, text=True, timeout=10)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

if __name__ == '__main__':
    unittest.main()
