"""Execute the production mod screen controller using SDK-only view/host contract doubles."""
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest
from test_android_mod_store import PROBE as STORE_PROBE, JAVA
from mod_local_host import sources as local_sources, JAVA_FLAGS

STUBS = {
'android/view/View.java': r'''package android.view;
import android.view.accessibility.AccessibilityNodeInfo;
public class View {
 public static final int IMPORTANT_FOR_ACCESSIBILITY_NO=2; public Object tag; public int minimum; public CharSequence description,state; public boolean focusable; public AccessibilityDelegate accessibility; private OnClickListener click;
 public interface OnClickListener{void onClick(View v);} public static class AccessibilityDelegate { public void onInitializeAccessibilityNodeInfo(View v,AccessibilityNodeInfo i){} }
 public void setTag(Object t){tag=t;} public Object getTag(){return tag;} public void setOnClickListener(OnClickListener l){click=l;}
 public boolean performClick(){if(click!=null)click.onClick(this);return click!=null;} public void setFocusable(boolean v){focusable=v;} public boolean isFocusable(){return focusable;}
 public void setClickable(boolean v){} public void setImportantForAccessibility(int i){} public void setContentDescription(CharSequence s){description=s;}
 public void setAccessibilityDelegate(AccessibilityDelegate d){accessibility=d;} public void setStateDescription(CharSequence s){state=s;}
 public void setMinimumHeight(int n){minimum=n;} public int getPaddingLeft(){return 0;} public int getPaddingRight(){return 0;} public void setPadding(int a,int b,int c,int d){}
 public boolean post(Runnable r){r.run();return true;}
}''',
'android/view/accessibility/AccessibilityNodeInfo.java': '''package android.view.accessibility; public class AccessibilityNodeInfo {public boolean checkable,checked;public String role;public void setClassName(CharSequence s){role=s.toString();}public void setCheckable(boolean b){checkable=b;}public void setChecked(boolean b){checked=b;}}''',
'android/app/Activity.java': '''package android.app; import java.io.File; public class Activity {public File files;public boolean defer;public final android.content.ClipboardManager clipboard=new android.content.ClipboardManager();public final java.util.concurrent.BlockingQueue<Runnable> callbacks=new java.util.concurrent.LinkedBlockingQueue<>();public File getFilesDir(){return files;}public void runOnUiThread(Runnable r){if(defer)callbacks.add(r);else r.run();}public <T>T getSystemService(Class<T> c){return c==android.content.ClipboardManager.class?c.cast(clipboard):null;}public android.content.res.Resources getResources(){return new android.content.res.Resources();}}''',
'android/content/res/Resources.java': '''package android.content.res; public class Resources {public android.util.DisplayMetrics getDisplayMetrics(){return new android.util.DisplayMetrics();}}''',
'android/util/DisplayMetrics.java': '''package android.util; public class DisplayMetrics {public float density=3;}''',
'android/content/ClipData.java': '''package android.content; public class ClipData {public String text;public static ClipData newPlainText(String a,String b){ClipData value=new ClipData();value.text=b;return value;}}''',
'android/content/ClipboardManager.java': '''package android.content; public class ClipboardManager {public ClipData primary;public void setPrimaryClip(ClipData d){primary=d;}}''',
'android/net/Uri.java': '''package android.net; public class Uri {}''',
'android/util/TypedValue.java': '''package android.util; public class TypedValue {public static final int COMPLEX_UNIT_PX=0;}''',
'android/os/Looper.java': '''package android.os;public class Looper {public static Looper getMainLooper(){return new Looper();}}''',
'android/os/Handler.java': '''package android.os;import java.util.*;public class Handler {static final List<Runnable> pending=new ArrayList<>();public Handler(Looper l){}public boolean postDelayed(Runnable r,long delay){pending.add(r);return true;}public void removeCallbacks(Runnable r){pending.remove(r);}public static void flush(){List<Runnable> work=new ArrayList<>(pending);pending.clear();for(Runnable r:work)r.run();}}''',
'android/text/Editable.java': '''package android.text; public interface Editable extends CharSequence {}''',
'android/text/TextWatcher.java': '''package android.text; public interface TextWatcher {void beforeTextChanged(CharSequence s,int a,int b,int c);void onTextChanged(CharSequence s,int a,int b,int c);void afterTextChanged(Editable e);}''',
'android/widget/TextView.java': '''package android.widget; public class TextView extends android.view.View {public CharSequence text="";public boolean singleLine=true;public int color,hintColor,background;public TextView(Object c){}public void setText(CharSequence s){text=s;}public CharSequence getText(){return text;}public void setSingleLine(boolean b){singleLine=b;}public void setEllipsize(Object o){}public void setTextColor(int c){color=c;}public void setTextSize(float n){}public void setTextSize(int unit,float n){}public void setHint(String s){}public void setHintTextColor(int c){hintColor=c;}public void setBackgroundColor(int c){background=c;}public void setTypeface(Object face){}}''',
'android/widget/EditText.java': '''package android.widget; public class EditText extends TextView {public EditText(Object c){super(c);}public void addTextChangedListener(android.text.TextWatcher w){}}''',
'android/widget/LinearLayout.java': '''package android.widget; import java.util.*; public class LinearLayout extends android.view.View {public boolean clipChildren=true,clipToPadding=true;public final List<android.view.View> children=new ArrayList<>();public final Map<android.view.View,Object> params=new HashMap<>();public LinearLayout(Object c){}public void setClipChildren(boolean b){clipChildren=b;}public void setClipToPadding(boolean b){clipToPadding=b;}public static class LayoutParams {public int width,height;public LayoutParams(int a,int b){width=a;height=b;}public LayoutParams(int a,int b,int c){this(a,b);}}public void addView(android.view.View v){children.add(v);}public void addView(android.view.View v,Object p){children.add(v);params.put(v,p);}public int getChildCount(){return children.size();}public android.view.View getChildAt(int i){return children.get(i);}}''',
'android/widget/ScrollView.java': '''package android.widget; public class ScrollView extends LinearLayout {int y;public ScrollView(Object c){super(c);}public void setFillViewport(boolean b){}public void setVerticalScrollBarEnabled(boolean b){}public int getScrollY(){return y;}public void scrollTo(int x,int y){this.y=y;}}''',
'ViewContracts.java': r'''package com.aure.totk.setup;
import android.app.Activity;import android.net.Uri;import android.view.View;import android.widget.*;import java.io.*;import java.util.*;
class Theme {static final int TEXT=0xffece5cf,TEXT2=0xffb3b39f,TEXT3=3,WARN=4,AMBER=5,ZONAI=6,SLATE=0xff17221e;static Object regular;static int u(float n){return (int)n;}static float f(float n){return n;}static TextView paragraph(Activity a,String s,int size,int color){TextView v=new TextView(a);v.setText(s);return v;}}
class Widgets {
 static LinearLayout column(Activity a){return new LinearLayout(a);}static LinearLayout row(Activity a){return new LinearLayout(a);}static Object margins(Object o,int a,int b,int c,int d){return o;}static Object size(int a,int b){return new LinearLayout.LayoutParams(a,b);}static Object rowParams(int a,int b){return new Object();}
 static class Board extends LinearLayout {Board(Activity a){super(a);} <T extends View>T put(T v,int a,int b,int c,int d){if(v instanceof Panel)((Panel)v).height=d;addView(v);return v;}}
 static class Panel extends LinearLayout {int height;Panel(Activity a,boolean b,int x,int y){super(a);setClipChildren(false);setClipToPadding(false);}int[] paintedRange(int top,int bottom){return clipChildren?new int[]{Math.max(0,top),Math.min(height,bottom)}:new int[]{top,bottom};}}
 static class Row extends LinearLayout {final TextView label,hint;Row(Activity a,String l,String h,int x,int y){super(a);setFocusable(true);label=new TextView(a);label.setText(l);hint=new TextView(a);hint.setText(h);addView(label);addView(hint);}void value(View v){addView(v);}void labelColor(int c){}}
 static class Toggle extends View {Toggle(Activity a){}void set(boolean b){}}
}
class StorageLocation {static File game;static File gameDir(Activity a){return game;}}
class ModNative extends ModStoreProbe.Api { ModNative(Object... context) {} }
class ModManager {
 static boolean busy,ok=true;static long generation,bytes;static int files,deletes,cancels;static String phase="",detail="",message="",focusedId="";static ModPackage preview;
 static List<ModStore.Mod> catalog=new ArrayList<>();static Map<String,Object> diagnostics=new HashMap<>();static ModStore.Mod saved;static List<String> ordered;
 static File inbox,importedSource;static String scanWarning="";static List<ModScan.Folder> folders=new ArrayList<>();static int adoptions;static void scan(Activity a){loads++;}static void adopt(Activity a,ModScan.Folder f,boolean confirmed){if(confirmed)adoptions++;}
 static String recoveryError="";static int retries,discarded,revalidated;
 static void retryRecovery(Activity a){retries++;}static void discardRecovery(Activity a){discarded++;}static void revalidate(Activity a,String id){revalidated++;}
 interface Task{void run(ModStore s,ModFiles.Cancel c,ModFiles.Progress p)throws IOException;}
 static boolean pending(){return busy||preview!=null;}static void load(Activity a){loads++;}static void cancel(){cancels++;}static void discard(Activity a){preview=null;}static void importSource(Activity a,Uri u,boolean t){}
 static void prepare(Activity a){}static void install(Activity a,boolean b){}static void save(Activity a,ModStore.Mod m){saved=m;busy=true;}static void order(Activity a,List<String> ids){ordered=ids;busy=true;}
 static List<List<ModStore.Mod>> snapshots=new ArrayList<>();static List<java.util.function.Consumer<Map<String,Object>>> callbacks=new ArrayList<>();
 static int loads;
 static void checkDraft(Activity a,List<ModStore.Mod> mods,java.util.function.BooleanSupplier current,java.util.function.Consumer<Map<String,Object>> done){snapshots.add(mods);callbacks.add(done);}
 static void delete(Activity a,ModStore.Mod m){deletes++;}static void conflicts(Activity a){}static void migrate(Activity a){}static void run(Activity a,String s,boolean b,Uri u,Task t){}
}
'''
}
PROBE = r'''package com.aure.totk.setup;
import android.app.Activity;import android.view.View;import android.view.accessibility.AccessibilityNodeInfo;import android.widget.*;import java.io.*;import java.util.*;
public class ModScreensProbe {
 static void require(boolean yes,String why){if(!yes)throw new AssertionError(why);}
 static class Host implements ModScreens.Host {
  final Activity activity=new Activity();ModScreens.Page page=ModScreens.Page.LIST;Object[][] choices;String message="";boolean allowed=true;Runnable retry;int plays,picks;boolean vanilla;
  public Activity activity(){return activity;}public void page(ModScreens.Page p){page=p;}public void refresh(){}public void message(String s){message=s;}public void choice(String t,String b,Object[]... rows){choices=rows;}
  public boolean mutate(Runnable r){if(!allowed)retry=r;return allowed;}public void gate(View v,Runnable r){}public boolean editable(){return allowed;}public void pick(boolean t){picks++;}public void play(boolean v){plays++;vanilla=v;}public void saves(){}public void safetyInputs(){}
  void choose(String tag){for(Object[] c:choices)if(c[0].equals(tag)){((Runnable)c[4]).run();return;}throw new AssertionError("missing choice "+tag);}
 }
 static Widgets.Board draw(ModScreens s,Host h){Widgets.Board b=new Widgets.Board(h.activity);s.draw(b,h.page);return b;}
 static View find(View v,String tag){if(tag.equals(v.getTag()))return v;if(v instanceof LinearLayout)for(View c:((LinearLayout)v).children){View f=find(c,tag);if(f!=null)return f;}return null;}
 static LinearLayout parent(View root,View target){if(root instanceof LinearLayout){LinearLayout group=(LinearLayout)root;if(group.children.contains(target))return group;for(View child:group.children){LinearLayout found=parent(child,target);if(found!=null)return found;}}return null;}
 static void boundedMaster(Widgets.Board board,ModStore.Mod mod){
  Widgets.Row master=(Widgets.Row)find(board,"mod:enable:"+mod.id),details=(Widgets.Row)find(board,"mod:"+mod.id);
  require(master!=null&&master.label.getText().toString().contains(mod.name())&&master.hint.getText().toString().equals(mod.enabled()?Strings.MODS_ON:Strings.MODS_OFF),"list toggle lost its visible label/state");
  LinearLayout value=(LinearLayout)master.children.get(master.children.size()-1);View toggle=value.children.get(0);LinearLayout.LayoutParams size=(LinearLayout.LayoutParams)value.params.get(toggle);
  require(toggle instanceof Widgets.Toggle&&size.width==58&&size.height==30,"list toggle can consume the scroll viewport");
  for(View row:List.of(master,details)){LinearLayout group=parent(board,row);LinearLayout.LayoutParams params=(LinearLayout.LayoutParams)group.params.get(row);require(params.height==-2&&row.minimum<720,"list row forced an oversized scroll area");}
 }
 static void click(ModScreens s,Host h,String tag){View v=find(draw(s,h),tag);require(v!=null,"missing row "+tag);v.performClick();}
 static List<String> texts(View v){List<String> s=new ArrayList<>();if(v instanceof TextView)s.add(((TextView)v).getText().toString());if(v instanceof LinearLayout)for(View c:((LinearLayout)v).children)s.addAll(texts(c));return s;}
 static int tagged(View v,String prefix){int n=v.getTag()!=null&&v.getTag().toString().startsWith(prefix)?1:0;if(v instanceof LinearLayout)for(View c:((LinearLayout)v).children)n+=tagged(c,prefix);return n;}
 static EditText query(View v){if(v instanceof EditText)return (EditText)v;if(v instanceof LinearLayout)for(View c:((LinearLayout)v).children){EditText q=query(c);if(q!=null)return q;}return null;}
 static void complete(Host h)throws Exception {Runnable callback=h.activity.callbacks.poll(5,java.util.concurrent.TimeUnit.SECONDS);require(callback!=null,"latest file request was not serviced");callback.run();}
 public static void main(String[] args)throws Exception {
  File game=new File(args[1]);ModStoreProbe.base(game);StorageLocation.game=game;ModStore store=new ModStore(game,new File(game,"private"),new ModStoreProbe.Api());ModStore.Mod mod;
  try(ModPackage p=ModStoreProbe.pack(store,"choices",new String[][]{{"romfs/base","base"},{"options/g/info.json","{\"Type\":3}"},{"options/g/a/info.json","{\"IsDefaultSelected\":true}"},{"options/g/a/romfs/shared","A"},{"options/g/b/romfs/shared","B"}})){p.install(new ModFiles.Cancel(),ModStoreProbe.progress,false);mod=p.candidates.get(0).mod;}
  ModStore.Mod second=ModStoreProbe.install(store,"second");ModManager.catalog=store.load();Host h=new Host();h.activity.files=new File(game,"private");h.activity.files.mkdirs();ModScreens screen=new ModScreens(h);
  Map<String,Object> group=ModFiles.object(mod.groups().get(0));List<Object> options=ModFiles.list(group.get("options"));String gid=(String)group.get("id"),a=(String)ModFiles.object(options.get(0)).get("id"),b=(String)ModFiles.object(options.get(1)).get("id");
  try {
   if(args[0].equals("recovery-actions")){
    ModManager.recoveryError="Mod changes couldn't be finished: Install later: linked folder";
    Widgets.Row recovery=(Widgets.Row)find(draw(screen,h),"mods:recovery");require(recovery!=null&&recovery.hint.getText().toString().contains("Install later")&&recovery.hint.getText().toString().contains("Retry"),"recovery row hid the failed step/action");
    click(screen,h,"mods:recovery");h.choose("mods:recovery:retry");require(ModManager.retries==1,"Retry was not actionable");
    ModManager.busy=false;h.page=ModScreens.Page.LIST;click(screen,h,"mods:recovery");h.choose("mods:recovery:discard");require(ModManager.discarded==0,"Discard ran before confirmation");h.choose("mods:recovery:discard:confirm");require(ModManager.discarded==1,"confirmed Discard was not actionable");
    ModManager.busy=false;h.page=ModScreens.Page.LIST;ModManager.recoveryError="";mod.recoveryQuarantined=true;ModManager.catalog=List.of(mod,second);
    require(find(draw(screen,h),"mod:enable:"+mod.id)==null,"discarded mod could be re-enabled without validation");
    click(screen,h,"mod:"+mod.id);click(screen,h,"mod:revalidate:"+mod.id);require(ModManager.revalidated==1,"Details did not expose revalidation");return;
   }
   if(args[0].equals("scan-confirm")){
    ModManager.inbox=new File(game,"inbox");
    for(int i=256;i>=0;i--){File file=new File(ModManager.inbox,String.format("drop-%03d/romfslite/file",i));file.getParentFile().mkdirs();java.nio.file.Files.writeString(file.toPath(),"new");}
    ModScan.Result result=ModScan.scan(store,ModManager.inbox,new ModFiles.Cancel());ModManager.folders=result.folders;ModManager.scanWarning=result.warning;
    File source=new File(ModManager.folders.get(0).directory,"romfslite/file");
    require(texts(draw(screen,h)).stream().anyMatch(t->t.contains("More folders not shown")),"partial scan warning is not visible");
    click(screen,h,"mods:copy-path");require(h.activity.clipboard.primary.text.equals(ModManager.inbox.getPath()),"copy path differs from inbox");
    click(screen,h,"mods:found:0");require(ModManager.adoptions==0&&source.isFile(),"found row adopted before confirmation");
    h.choose("mods:adopt:confirm");require(ModManager.adoptions==1,"confirmation did not start normal preview");return;
   }
   if(args[0].equals("imported-source")){
    File original=new File(game,"inbox/hand placed");ModManager.importedSource=original;ModManager.inbox=original.getParentFile();ModManager.message="Imported original "+original;
    require(texts(draw(screen,h)).contains(ModManager.message),"completion message not visible");
    click(screen,h,"mods:copy-original");require(h.activity.clipboard.primary.text.equals(original.getPath()),"original Copy path copied inbox instead");
    File file=new File(original,"romfs/new");file.getParentFile().mkdirs();java.nio.file.Files.writeString(file.toPath(),"new");
    ModScan.Folder folder=ModScan.scan(store,ModManager.inbox,new ModFiles.Cancel()).folders.get(0);
    try(ModPackage p=ModScan.adopt(store,folder,ModManager.inbox,true,new ModFiles.Cancel(),ModStoreProbe.progress)){p.reviewed=true;p.install(new ModFiles.Cancel(),ModStoreProbe.progress,false);}
    java.nio.file.Files.writeString(new File(original,"notes.txt").toPath(),"changed");ModManager.folders=ModScan.scan(store,ModManager.inbox,new ModFiles.Cancel()).folders;
    require(texts(draw(screen,h)).stream().anyMatch(t->t.contains(Strings.MODS_SOURCE_CHANGED)),"changed source note is not visible");
    java.nio.file.Files.delete(new File(store.privateDir,"mods/adopted-sources.json").toPath());
    ModManager.folders=ModScan.scan(store,ModManager.inbox,new ModFiles.Cancel()).folders;
    Widgets.Row found=(Widgets.Row)find(draw(screen,h),"mods:found:0");
    require(found.hint.getText().toString().contains(Strings.MODS_IMPORTED_BEFORE)&&!found.hint.getText().toString().contains(Strings.MODS_SOURCE_CHANGED),"history-pruned source lost its imported-before found-row note");return;
   }
   if(args[0].equals("order")){
    click(screen,h,"mods:order");click(screen,h,"order:"+second.id);h.choose("mods:up:"+second.id);click(screen,h,"mods:order:save");require(ModManager.ordered.get(0).equals(second.id),"controller did not save reorder");require(store.load().get(0).id.equals(mod.id),"draft reordered persisted state before worker");
   }else if(args[0].equals("order-cancel")){
    click(screen,h,"mods:order");click(screen,h,"order:"+second.id);h.choose("mods:up:"+second.id);click(screen,h,"mods:order:cancel");require(ModManager.ordered==null&&store.load().get(0).id.equals(mod.id),"order cancel leaked");
   }else if(args[0].equals("cleanup-row")){
    String marker=".deleting-"+ModFiles.newId();new File(store.root,marker).mkdirs();require(find(draw(screen,h),"mods:cleanup:"+marker)!=null,"cleanup marker has no recovery row");
    screen=new ModScreens(h);click(screen,h,"mods:cleanup:"+marker);require(ModManager.loads==1&&h.page==ModScreens.Page.PROGRESS,"reopened cleanup row did not retry");
   }else if(args[0].equals("order-draft")){
    click(screen,h,"mods:order");click(screen,h,"order:"+second.id);h.choose("mods:up:"+second.id);android.os.Handler.flush();
    require(ModManager.snapshots.size()==1&&ModManager.snapshots.get(0).get(0).id.equals(second.id),"order draft preflight checked saved order");
    ModManager.callbacks.get(0).accept(ModFiles.map("errors",List.of(ModFiles.map("modId",mod.id,"file","order","message","draft"))));
    click(screen,h,"mods:draft:conflicts");click(screen,h,"conflict:"+mod.id+":order");draw(screen,h);screen.plus();require(h.plays==0,"owner browser lost order draft");h.choose("mods:draft:save");require(ModManager.ordered.get(0).equals(second.id),"owner browser saved wrong draft type");
   }else if(args[0].equals("files-search")||args[0].equals("files-mod")){
    h.activity.defer=true;java.util.concurrent.CountDownLatch entered=new java.util.concurrent.CountDownLatch(1),release=new java.util.concurrent.CountDownLatch(1);
    ModLaunch.QUEUE.execute(()->{entered.countDown();try{release.await();}catch(InterruptedException e){Thread.currentThread().interrupt();}});
    require(entered.await(5,java.util.concurrent.TimeUnit.SECONDS),"file queue did not pause");
    click(screen,h,"mod:"+mod.id);click(screen,h,"mod:files:"+mod.id);
    if(args[0].equals("files-search")){
      Widgets.Board board=draw(screen,h);query(board).setText("base");find(board,"mods:search").performClick();
    }else{
      h.page=ModScreens.Page.LIST;click(screen,h,"mod:"+second.id);click(screen,h,"mod:files:"+second.id);
    }
    release.countDown();complete(h);
    require(texts(draw(screen,h)).stream().noneMatch(s->s.contains("shared\n")||s.startsWith("base\n")),"stale file completion displayed");
    complete(h);List<String> rows=texts(draw(screen,h));
    if(args[0].equals("files-search"))require(rows.stream().anyMatch(s->s.startsWith("base\n"))&&rows.stream().noneMatch(s->s.startsWith("shared\n")),"latest search lost");
    else require(rows.stream().anyMatch(s->s.startsWith("Pack/original\n"))&&rows.stream().noneMatch(s->s.startsWith("shared\n")||s.startsWith("base\n")),"old mod inventory won");
   }else if(args[0].equals("bounded")){
    ModStore.Mod large=mod.copy();large.groups().clear();ModFiles.object(large.data.get("chosenOptions")).clear();ModFiles.list(large.data.get("romfsRoots")).clear();large.patches().clear();large.data.put("chosenPatches",new ArrayList<>());
    List<Object> roots=ModFiles.list(large.data.get("romfsRoots"));roots.add(ModFiles.map("path","base/romfs","sha256","0".repeat(64),"files",1L,"bytes",1L));
    for(int g=0;g<20;g++){List<Object> choices=new ArrayList<>();String groupId="g"+g;for(int c=0;c<40;c++){String cid="c"+c,root="options/"+groupId+"/"+cid;choices.add(ModFiles.map("id",cid,"name",cid,"description","","priority",0L,"root",root,"defaultSelected",false));roots.add(ModFiles.map("path",root+"/romfs","sha256","0".repeat(64),"files",1L,"bytes",1L));}large.groups().add(ModFiles.map("id",groupId,"name",groupId,"description","","priority",0L,"minSelected",0L,"maxSelected",256L,"options",choices));ModFiles.object(large.data.get("chosenOptions")).put(groupId,new ArrayList<>());}
    for(int i=0;i<80;i++)large.patches().add(ModFiles.map("path","base/exefs/p"+i+".ips","sha256","0".repeat(64),"bytes",1L,"records",1L,"format","ips","buildId","a".repeat(64),"matchesGame",true,"errors",List.of(),"intervals",List.of(),"defaultSelected",false));
    large.data.put("fileCount",881L);large.data.put("sizeBytes",881L);ModStore.validate(large,true);ModManager.catalog=List.of(large,second);
    click(screen,h,"mod:"+mod.id);click(screen,h,"mod:options:"+mod.id);Widgets.Board board=draw(screen,h);require(tagged(board,"group:")==16&&tagged(board,"option:")==32&&tagged(board,"patch:")==32,"large options rendered unbounded views");
    click(screen,h,"group:"+mod.id+":g1");require(find(draw(screen,h),"option:"+mod.id+":g0:c0")==null,"multiple groups remained expanded");
    click(screen,h,"mods:page:groups:"+mod.id+":next");click(screen,h,"group:"+mod.id+":g19");click(screen,h,"mods:page:choices:"+mod.id+":g19:next");click(screen,h,"option:"+mod.id+":g19:c39");
    click(screen,h,"mods:page:patches:"+mod.id+":next");click(screen,h,"mods:page:patches:"+mod.id+":next");click(screen,h,"patch:"+mod.id+":base/exefs/p79.ips");click(screen,h,"mods:options:save");
    require(ModFiles.list(ModFiles.object(ModManager.saved.data.get("chosenOptions")).get("g19")).equals(List.of("c39"))&&ModFiles.list(ModManager.saved.data.get("chosenPatches")).equals(List.of("base/exefs/p79.ips")),"paged last choices could not be saved");
   }else if(args[0].equals("candidate-pages")){
    List<String[]> entries=new ArrayList<>();for(int i=0;i<40;i++)entries.add(new String[]{"load/"+ModStore.TITLE+"/m"+i+"/romfs/file","x"});
    try(ModPackage pack=ModStoreProbe.pack(store,"batch",entries.toArray(new String[0][]))){ModManager.preview=pack;h.page=ModScreens.Page.PREVIEW;require(tagged(draw(screen,h),"mod:name:")==1,"batch created every candidate editor");String first=pack.candidates.get(0).mod.id,next=pack.candidates.get(1).mod.id;click(screen,h,"mods:page:candidates:next");Widgets.Board board=draw(screen,h);require(find(board,"mod:name:"+first)==null&&find(board,"mod:name:"+next)!=null,"batch paging did not expose next candidate");}
   }else if(args[0].equals("preview-diagnostics")){
    try(ModPackage pack=ModStoreProbe.pack(store,"Xbox UI",new String[][]{{"romfs/ui","x"}})){
      pack.prepare(new ModFiles.Cancel(),ModStoreProbe.progress);ModManager.preview=pack;ModStore.Mod candidate=pack.candidates.get(0).mod;
      ModManager.diagnostics=ModFiles.map("ok",false,"errors",List.of(ModFiles.map("modId",candidate.id,"file","Common.Product.140","owner","native UI layout","message","TOTK_ROMFS_PATCHES conflicts")),"warnings",List.of(ModFiles.map("modId",second.id,"message","later setting note")),"romfsWinners",List.of());
      h.page=ModScreens.Page.PREVIEW;Widgets.Board board=draw(screen,h);String visible=String.join("\n",texts(board));
      require(visible.contains("Xbox UI")&&visible.contains("TOTK_ROMFS_PATCHES conflicts")&&visible.contains("native UI layout")&&visible.contains("second")&&visible.contains("later setting note"),"preview lost readable result/owners");
      require(!visible.contains("\"modId\"")&&!visible.contains("null")&&!visible.contains("main+"),"preview rendered raw diagnostics or absent fields");
      require(find(board,"mods:diagnostics")!=null,"preview lost Copy diagnostics");
      EditText edit=(EditText)find(board,"mod:name:"+candidate.id);
      require(edit.color==Theme.TEXT&&edit.background==Theme.SLATE&&edit.hintColor==Theme.TEXT2,"name editor inherited system light background");
    }
   }else if(args[0].equals("detail-toggle")){
    mod.data.put("enabled",false);ModManager.catalog=List.of(mod,second);click(screen,h,"mod:"+mod.id);
    Widgets.Row master=(Widgets.Row)find(draw(screen,h),"mod:enable:"+mod.id);
    require(master!=null&&master.label.getText().toString().contains(mod.name())&&master.hint.getText().toString().equals(Strings.MODS_OFF),"disabled details toggle has no visible label/state");
    LinearLayout value=(LinearLayout)master.children.get(master.children.size()-1);View toggle=value.children.get(0);
    LinearLayout.LayoutParams size=(LinearLayout.LayoutParams)value.params.get(toggle);
    require(toggle instanceof Widgets.Toggle&&size.width==58&&size.height==30,"details toggle can consume the scroll viewport");
   }else if(args[0].equals("list-toggles")){
    mod.data.put("enabled",false);second.data.put("enabled",true);ModManager.catalog=List.of(mod,second);
    Widgets.Board board=draw(screen,h);boundedMaster(board,mod);boundedMaster(board,second);
    LinearLayout rows=parent(board,find(board,"mod:enable:"+mod.id));
    require(rows.children.indexOf(find(board,"mod:"+second.id))==rows.children.indexOf(find(board,"mod:enable:"+mod.id))+1,"list inserted a spacer between mods");
   }else if(args[0].equals("conflict-owners")){
    mod.data.put("name","Controller UI");second.data.put("name","Other UI");group.put("name","Button style");
    Map<String,Object> oa=ModFiles.object(options.get(0)),ob=ModFiles.object(options.get(1));oa.put("name","Xbox");ob.put("name","PlayStation");
    ModManager.catalog=List.of(mod,second);String sa=mod.id+"/"+oa.get("root")+"/romfs",sb=mod.id+"/"+ob.get("root")+"/romfs",sc=second.id+"/base/romfs";
    ModManager.diagnostics=ModFiles.map("errors",List.of(),"warnings",List.of(ModFiles.map("code","romfs_shadowed","modId",mod.id,"source",sa,"file","UI/LayoutArchive/Common.Product.140","owner",sa,"message","first selected root wins this whole-file replacement")),"romfsWinners",List.of(ModFiles.map("path","UI/LayoutArchive/Common.Product.140","winner",sa,"shadowed",List.of(sb,sc))));
    h.page=ModScreens.Page.CONFLICTS;Widgets.Board board=draw(screen,h);String visible=String.join("\n",texts(board));
    require(visible.contains("Controller UI (Button style / Xbox)")&&visible.contains("Controller UI (Button style / PlayStation)")&&visible.contains("Other UI (Common files)"),"RomFS conflict lost mod/choice names");
    require(!visible.contains(mod.id)&&!visible.contains(second.id)&&!visible.contains(sa)&&!visible.contains(sb),"opaque owner IDs leaked outside diagnostics");
    for(String tag:List.of("conflict:owner:0:winner","conflict:owner:0:shadowed:0","conflict:owner:0:shadowed:1")){
      h.page=ModScreens.Page.CONFLICTS;click(screen,h,tag);require(h.page==ModScreens.Page.DETAIL&&screen.title(h.page).equals(tag.endsWith(":1")?"Other UI":"Controller UI"),"RomFS owner did not jump to its mod");
    }
    h.page=ModScreens.Page.CONFLICTS;click(screen,h,"mods:diagnostics");String raw=h.activity.clipboard.primary.text;
    require(raw.equals(ModFiles.json(ModManager.diagnostics))&&raw.contains(mod.id)&&raw.contains(sb),"Copy diagnostics lost raw owner identities");
    String patch=second.id+"/base/exefs/selected.ips",otherPatch=mod.id+"/"+oa.get("root")+"/exefs/other.ips";
    ModManager.diagnostics=ModFiles.map("errors",List.of(ModFiles.map("code","patch_overlap","modId",second.id,"source",patch,"file",patch,"owner",otherPatch,"message","selected patches overlap","offset",256L,"length",4L)),"warnings",List.of());
    h.page=ModScreens.Page.CONFLICTS;visible=String.join("\n",texts(draw(screen,h)));
    require(visible.contains("Other UI (Common files)")&&visible.contains("Controller UI (Button style / Xbox)")&&visible.contains("selected.ips")&&!visible.contains(mod.id)&&!visible.contains(second.id),"patch ownership remained opaque");
    click(screen,h,"conflict:"+second.id+":"+patch+":owner");require(screen.title(h.page).equals("Controller UI"),"other patch owner has no details jump");
    ModManager.diagnostics=ModFiles.map("errors",List.of(),"warnings",List.of(),"romfsWinners",List.of(ModFiles.map("path","shared","winner","missing-owner/base/romfs","shadowed",List.of(sc))));
    h.page=ModScreens.Page.CONFLICTS;visible=String.join("\n",texts(draw(screen,h)));
    require(visible.contains("Unavailable mod")&&!visible.contains("missing-owner"),"removed owner exposed an opaque identifier");
   }else if(args[0].equals("scroll-clipping")){
    click(screen,h,"mod:"+mod.id);click(screen,h,"mod:options:"+mod.id);
    List<ModScreens.Page> pages=List.of(ModScreens.Page.OPTIONS,ModScreens.Page.ORDER,ModScreens.Page.CONFLICTS,ModScreens.Page.PREVIEW);
    try(ModPackage pack=ModStoreProbe.pack(store,"import",new String[][]{{"romfs/file","x"}})){
      ModManager.preview=pack;
      for(ModScreens.Page page:pages){
        h.page=page;Widgets.Board board=draw(screen,h);Widgets.Panel panel=(Widgets.Panel)board.children.get(0);ScrollView scroll=(ScrollView)panel.children.get(0);
        scroll.scrollTo(0,900);int[] above=panel.paintedRange(-40,40),below=panel.paintedRange(panel.height-40,panel.height+40);
        require(above[0]==0&&above[1]==40&&below[0]==panel.height-40&&below[1]==panel.height,"scrolled mod content can paint over header/footer on "+page);
        require(!scroll.clipToPadding,"scroll end-caps diverged from Saves clipping");
        draw(screen,h);Widgets.Board restored=draw(screen,h);ScrollView next=(ScrollView)((Widgets.Panel)restored.children.get(0)).children.get(0);
        require(next.getScrollY()==900,"clipping fix lost page scroll position");
      }
    }
   }else if(args[0].equals("list-controls")){
    Widgets.Board board=draw(screen,h);View master=find(board,"mod:enable:"+mod.id),details=find(board,"mod:"+mod.id);require(master!=null&&details!=null&&master!=details,"master and details share activation");
    AccessibilityNodeInfo info=new AccessibilityNodeInfo();master.accessibility.onInitializeAccessibilityNodeInfo(master,info);require(info.checkable&&info.checked&&info.role.equals("android.widget.Switch"),"master state not accessible");
    Widgets.Row row=(Widgets.Row)master;require(row.minimum>=144&&!row.label.singleLine&&!row.hint.singleLine,"large text/touch targets clipped");
    screen.defaults();require(ModManager.deletes==0&&ModManager.saved==null,"Y changed list state");screen.add();h.choose("mods:folder");require(h.picks==1,"Add did not route picker");click(screen,h,"mods:vanilla");require(h.plays==1&&h.vanilla,"vanilla action changed to regular start");
   }else if(args[0].equals("conflicts")){
    ModManager.diagnostics=ModFiles.map("errors",List.of(ModFiles.map("modId",mod.id,"file","patch.ips","owner","native FPS","offset",256L,"length",4L,"message","reserved")),"warnings",List.of(),"romfsWinners",List.of());h.page=ModScreens.Page.CONFLICTS;
    click(screen,h,"conflict:"+mod.id+":patch.ips");require(h.page==ModScreens.Page.DETAIL,"conflict did not jump to owner");
   }else if(args[0].equals("hex-offsets")){
    Map<String,Object> issue=ModFiles.map("code","patch_safety","modId",mod.id,"file","base/exefs/readable.ips","owner","native FPS","offset",0x2DAA54L,"length",4L,"message","native code reservation");
    ModManager.catalog=List.of(mod,second);ModManager.diagnostics=ModFiles.map("ok",false,"errors",List.of(issue),"warnings",List.of());
    h.page=ModScreens.Page.CONFLICTS;String visible=String.join("\n",texts(draw(screen,h)));
    require(visible.contains("main+0x2DAA54 / 4 bytes")&&!visible.contains("2992724"),"conflict offset is not hexadecimal");
    String refusal=ModStore.diagnosticsSummary(ModManager.diagnostics,ModManager.catalog);
    require(refusal.contains("main+0x2DAA54 / 4 bytes")&&!refusal.contains("2992724"),"Play/import refusal still uses decimal offsets");
    click(screen,h,"mods:diagnostics");require(h.activity.clipboard.primary.text.contains("\"offset\":2992724"),"raw copied diagnostic was reformatted");
    mod.patches().add(ModFiles.map("path","base/exefs/readable.ips","sha256","0".repeat(64),"bytes",4L,"records",3L,"format","ips32","buildId","a".repeat(64),"matchesGame",true,"errors",List.of(issue),"intervals",List.of(List.of(0x2DAA54L,4L),List.of(0L,8L),List.of(0x123456789L,16L)),"defaultSelected",false));
    mod.data.put("sizeBytes",mod.bytes()+4L);mod.data.put("fileCount",ModFiles.number(mod.data,"fileCount")+1L);ModFiles.list(mod.data.get("kind")).add("patches");ModStore.validate(mod,true);
    click(screen,h,"conflict:"+mod.id+":base/exefs/readable.ips");click(screen,h,"mod:patches:"+mod.id);visible=String.join("\n",texts(draw(screen,h)));
    require(visible.contains("main+0x2DAA54 / 4 bytes")&&visible.contains("main+0x0 / 8 bytes")&&visible.contains("main+0x123456789 / 16 bytes"),"patch errors/ranges lost hexadecimal or wide offsets");
    require(!visible.contains("2992724")&&!visible.contains("\"offset\""),"patch view still exposes decimal/raw diagnostic locations");
   }else if(args[0].equals("source-fields")){
    java.util.TimeZone.setDefault(java.util.TimeZone.getTimeZone("UTC"));
    mod.data.put("source",ModFiles.map("name","Xbox UI v1.4.3.zip","url",null,"sha256",null));mod.data.put("importedAt","2026-12-03T17:21:00Z");mod.data.put("version",null);ModManager.catalog=List.of(mod,second);
    click(screen,h,"mod:"+mod.id);String visible=String.join("\n",texts(draw(screen,h)));
    require(visible.contains(Strings.MODS_SOURCE+"Xbox UI v1.4.3.zip")&&visible.contains(Strings.MODS_IMPORTED+"3 Dec 2026, 17:21"),"Details lost readable source/imported date");
    require(!visible.contains("null")&&!visible.contains("\"name\"")&&!visible.contains("\"sha256\"")&&!visible.contains(Strings.MODS_VERSION),"Details rendered source JSON or unknown version");
    mod.data.put("source",ModFiles.map("name","Controller Icons","url",null,"sha256",null));mod.data.put("version","1.4.3");
    visible=String.join("\n",texts(draw(screen,h)));
    require(visible.contains(Strings.MODS_SOURCE+"Controller Icons")&&visible.contains(Strings.MODS_VERSION+"1.4.3"),"Details omitted known folder/version fields");
    mod.data.put("version","");visible=String.join("\n",texts(draw(screen,h)));
    require(!visible.contains(Strings.MODS_VERSION),"Details displayed an empty version");
   }else{
    click(screen,h,"mod:"+mod.id);click(screen,h,"mod:options:"+mod.id);draw(screen,h);
    if(args[0].equals("required")){
      click(screen,h,"option:"+mod.id+":"+gid+":"+a);click(screen,h,"mods:options:save");require(ModManager.saved==null&&h.message.contains("options_required"),"required cardinality saved");
    }else if(args[0].equals("gate")){
      h.allowed=false;click(screen,h,"option:"+mod.id+":"+gid+":"+b);require(h.retry!=null,"locked choice lost retry");h.allowed=true;h.retry.run();click(screen,h,"mods:options:save");require(ModFiles.list(ModFiles.object(ModManager.saved.data.get("chosenOptions")).get(gid)).equals(List.of(b)),"Close retry did not apply intended choice");
    }else{
      click(screen,h,"option:"+mod.id+":"+gid+":"+b);
      if(args[0].equals("draft-conflicts")){
        android.os.Handler.flush();require(ModManager.snapshots.size()==1,"changes were not debounced");
        List<ModStore.Mod> snapshot=ModManager.snapshots.get(0);String before=ModFiles.json(snapshot.get(0).data);
        click(screen,h,"option:"+mod.id+":"+gid+":"+a);require(ModFiles.json(snapshot.get(0).data).equals(before),"snapshot changed with editor");
        click(screen,h,"option:"+mod.id+":"+gid+":"+b);
        android.os.Handler.flush();
        ModManager.callbacks.get(0).accept(ModFiles.map("errors",List.of(ModFiles.map("modId",mod.id,"file","stale","message","old"))));
        ModManager.callbacks.get(1).accept(ModFiles.map("errors",List.of(ModFiles.map("modId",second.id,"file","new","message","draft")),"warnings",List.of()));
        click(screen,h,"mods:draft:conflicts");require(find(draw(screen,h),"conflict:"+mod.id+":stale")==null,"stale preflight displayed");
        click(screen,h,"conflict:"+second.id+":new");draw(screen,h);screen.plus();require(h.plays==0&&h.choices!=null,"owner jump bypassed dirty Start");
        h.choose("mods:draft:keep");draw(screen,h);click(screen,h,"mods:draft:conflicts");draw(screen,h);require(screen.back()&&h.page==ModScreens.Page.OPTIONS,"Back lost editor from conflict browser");
        return;
      }
      if(args[0].equals("cancel")){click(screen,h,"mods:options:cancel");require(ModManager.saved==null&&mod.roots().get(0).equals(ModFiles.object(options.get(0)).get("root")),"cancel leaked draft");}
      else if(args[0].equals("defaults")){screen.defaults();click(screen,h,"mods:options:save");require(ModManager.saved.roots().get(0).equals(ModFiles.object(options.get(0)).get("root")),"defaults not restored");}
      else if(args[0].equals("back")){require(screen.back()&&h.choices!=null,"dirty B discarded silently");h.choose("mods:draft:keep");require(h.page==ModScreens.Page.OPTIONS&&ModManager.saved==null,"keep editing saved");}
      else {screen.plus();require(h.plays==0&&h.choices!=null,"Start bypassed dirty draft");if(args[0].equals("discard-play")){h.choose("mods:draft:discard");require(h.plays==1&&ModManager.saved==null,"discard/start saved draft");}else{h.choose("mods:draft:save");require(ModManager.saved!=null&&h.plays==0,"Save/start did not await worker");draw(screen,h);ModManager.busy=false;ModManager.ok=true;ModManager.generation++;screen.poll();require(h.plays==1,"saved draft did not start");}}
    }
   }
   System.out.println("passed "+args[0]);
  }finally{ModLaunch.QUEUE.shutdownNow();}
 }
}'''


class ModScreenTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not shutil.which('javac'):
            raise unittest.SkipTest('host JDK required')
        cls.temp = tempfile.TemporaryDirectory(prefix='mod-screens-')
        cls.addClassCleanup(cls.temp.cleanup)
        cls.work = Path(cls.temp.name)
        symbols = sorted(set(re.findall(r'Strings\.([A-Z][A-Z_]+)', (JAVA / 'ModScreens.java').read_text())) | {'NEVER'})
        source = (JAVA / 'Strings.java').read_text()
        start = source.index('    static String date(long millis) {')
        date = source[start:source.index('\n    }', start) + 6]
        strings = 'package com.aure.totk.setup; import java.util.Locale; class Strings {' + ''.join(f'static final String {s}="{s}";' for s in symbols) + 'static String bytes(long n){return "bytes="+n;}' + date + '}'
        files = []
        for name, source in {**STUBS, 'Strings.java': strings, 'ModStoreProbe.java': STORE_PROBE, 'ModScreensProbe.java': PROBE}.items():
            p = cls.work / name; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(source); files.append(p)
        cls.classes = cls.work / 'classes'
        subprocess.run(['javac', '--release', '17', '-d', str(cls.classes), *map(str, files), *local_sources(cls.work),
                        *map(str, (JAVA / p for p in ('ModScan.java', 'ModLocal.java', 'ModScreens.java', 'ModImport.java', 'ModFiles.java', 'ModStore.java', 'ModPackage.java', 'ModBaseImage.java', 'ModLaunch.java', 'SaveManager.java', 'Settings.java', 'GameLock.java')))],
                       check=True, text=True, timeout=30)

    def test_controller_drafts_actions_and_accessibility(self):
        for mode in ('recovery-actions', 'scan-confirm', 'imported-source', 'order', 'order-cancel', 'order-draft', 'list-controls', 'list-toggles', 'conflicts', 'conflict-owners', 'hex-offsets', 'source-fields', 'scroll-clipping', 'draft-conflicts', 'files-search', 'files-mod', 'bounded', 'candidate-pages', 'preview-diagnostics', 'detail-toggle', 'cleanup-row', 'required', 'gate', 'cancel', 'defaults', 'back', 'discard-play', 'save-play'):
            with self.subTest(mode=mode):
                p = subprocess.run(['java', *JAVA_FLAGS, '-cp', str(self.classes), 'com.aure.totk.setup.ModScreensProbe', mode,
                                    tempfile.mkdtemp(dir=self.work)], capture_output=True, text=True, timeout=15)
                self.assertEqual(p.returncode, 0, p.stdout + p.stderr)


if __name__ == '__main__':
    unittest.main()
