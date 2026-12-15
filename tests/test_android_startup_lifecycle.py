"""Run the real game activity, boot popup, exit notice and hold policy together.

Android windows/queues and unrelated companion/feedback/network adapters are doubles;
the native boot snapshot, pause/hold policy and session-event JNI bridge are production.
No ART, physical display or performance claim is made.
"""
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest import mock

import android_exit_notice_fixture as exits
import test_android_boot_progress as boot
import test_android_game_hold_runtime as hold
import test_companion_gate as gate

ROOT = Path(__file__).resolve().parents[1]
JAVA = ROOT / 'games/totk/android/java/com/aure/totk'

STUBS = {**gate.STUBS, **boot.STUBS, **exits.STUBS}
for name in ('com/aure/totk/setup/BootProgress.java', 'com/aure/totk/ExitNotice.java', 'com/aure/totk/GameHold.java'):
    del STUBS[name]
del STUBS['com/aure/totk/GameDisplaySleep.java']
STUBS.update({
    'android/util/Log.java': exits.STUBS['android/util/Log.java'].replace(
        'public static int w(', 'public static int w(String t,String m){return 0;}public static int w('),
    'android/app/Activity.java': '''package android.app;
public class Activity extends android.content.Context {
 public static android.content.Context app; public boolean destroyed,finishing;
 public android.view.Window window=new android.view.Window();
 public Activity(){files=app.files;manager=app.manager;packages=app.packages;appInfo=app.appInfo;}
 public boolean isDestroyed(){return destroyed;}public boolean isFinishing(){return finishing;}
 public android.view.Window getWindow(){return window;}
 public android.view.Display getDisplay(){return android.view.Display.own;}
 public android.content.res.Resources getResources(){return new android.content.res.Resources();}
 public void runOnUiThread(Runnable r){com.aure.totk.ProbeUi.post(r);}
}''',
    'android/app/NativeActivity.java': '''package android.app;
public class NativeActivity extends Activity {
 public static Runnable initialize;public static boolean initialized;
 private android.content.Intent intent=new android.content.Intent();public android.content.Intent getIntent(){return intent;}
 protected void onCreate(android.os.Bundle b){initialize.run();initialized=true;}
 protected void onResume(){com.aure.totk.StartupProbe.lifecycle(false);}
 protected void onPause(){com.aure.totk.StartupProbe.lifecycle(true);com.aure.totk.TotkActivity.gameSessionEvent(1,null,null);}
 protected void onDestroy(){destroyed=true;}protected void onStop(){com.aure.totk.StartupProbe.lifecycle(true);}
 protected void onNewIntent(android.content.Intent i){}public void setIntent(android.content.Intent i){intent=i;}
 public void onConfigurationChanged(android.content.res.Configuration c){}
 public boolean hasWindowFocus(){return true;}
 public void onWindowFocusChanged(boolean f){}public void onTopResumedActivityChanged(boolean t){}
}''',
    'android/view/Window.java': '''package android.view;
public class Window {
 public View decor=new View();public WindowManager.LayoutParams attrs=new WindowManager.LayoutParams();
 public View getDecorView(){return decor;}public WindowManager.LayoutParams getAttributes(){return attrs;}
 public void setAttributes(WindowManager.LayoutParams a){attrs=a;}
}''',
    'android/view/View.java': boot.STUBS['android/view/View.java'].replace(
        'public boolean attached', 'public android.view.ViewTreeObserver tree=new android.view.ViewTreeObserver();public android.view.ViewTreeObserver getViewTreeObserver(){return tree;}'
        'public interface OnAttachStateChangeListener {void onViewAttachedToWindow(View v);void onViewDetachedFromWindow(View v);}'
        'public OnAttachStateChangeListener attach;public void addOnAttachStateChangeListener(OnAttachStateChangeListener l){attach=l;}public void removeOnAttachStateChangeListener(OnAttachStateChangeListener l){attach=null;}'
        'public void mergeWindowTree(){android.view.ViewTreeObserver live=new android.view.ViewTreeObserver();live.merge(tree);tree=live;}'
        'public void attachWindow(){mergeWindowTree();attached=true;if(attach!=null)attach.onViewAttachedToWindow(this);}'
        'public Display getDisplay(){return Display.own;}public AttachedSurfaceControl getRootSurfaceControl(){return null;}public boolean attached'),
    'android/view/Display.java': '''package android.view;
public class Display {public static final int DEFAULT_DISPLAY=0,FLAG_PRIVATE=4,STATE_UNKNOWN=0,STATE_OFF=1,STATE_ON=2,STATE_DOZE=3,STATE_DOZE_SUSPEND=4,STATE_VR=5,STATE_ON_SUSPEND=6;
 public static Display own=new Display(),primary=own;public int state=STATE_ON,id,flags;public boolean valid=true;
 public android.hardware.display.DeviceProductInfo info=new android.hardware.display.DeviceProductInfo(1,"INT");
 public Display(){}public Display(int id,int state,int sink,String pnp){this.id=id;this.state=state;info=sink<0?null:new android.hardware.display.DeviceProductInfo(sink,pnp);}
 public boolean isValid(){return valid;}public int getState(){return state;}public int getFlags(){return flags;}
 public android.hardware.display.DeviceProductInfo getDeviceProductInfo(){return info;}
 public int getDisplayId(){return id;}public Mode[] getSupportedModes(){return new Mode[]{new Mode()};}
 public static class Mode {public float getRefreshRate(){return 120;}}}''',
    'android/hardware/display/DisplayManager.java': '''package android.hardware.display;
public class DisplayManager {
 public static final DisplayManager instance=new DisplayManager();
 public static final String DISPLAY_CATEGORY_PRESENTATION="presentation";public android.view.Display[] presentations=new android.view.Display[0];
 public android.view.Display getDisplay(int id){if(id==0)return android.view.Display.primary;for(android.view.Display d:presentations)if(d.id==id)return d;return null;}
 public android.view.Display[] getDisplays(String category){return presentations;}
 public interface DisplayListener {void onDisplayAdded(int id);void onDisplayRemoved(int id);void onDisplayChanged(int id);}
 public DisplayListener listener; public int registered,unregistered;
 public void registerDisplayListener(DisplayListener l,android.os.Handler h){listener=l;registered++;}
 public void unregisterDisplayListener(DisplayListener l){if(listener==l)listener=null;unregistered++;}
 public void change(int id){if(listener!=null)listener.onDisplayChanged(id);}
}''',
    'android/hardware/display/DeviceProductInfo.java': '''package android.hardware.display;
public class DeviceProductInfo {final int sink;final String pnp;
 public DeviceProductInfo(int s,String p){sink=s;pnp=p;}public int getConnectionToSinkType(){return sink;}public String getManufacturerPnpId(){return pnp;}
}''',
    'android/view/ViewTreeObserver.java': '''package android.view;
public class ViewTreeObserver {
 public interface OnGlobalLayoutListener {void onGlobalLayout();}
 public OnGlobalLayoutListener listener;private boolean alive=true;
 private final java.util.List<OnGlobalLayoutListener> listeners=new java.util.ArrayList<>();
 private void live(){if(!alive)throw new IllegalStateException("dead ViewTreeObserver");}
 public boolean isAlive(){return alive;}public int count(){return listeners.size();}
 public void addOnGlobalLayoutListener(OnGlobalLayoutListener l){live();listeners.add(l);listener=listeners.get(0);}
 public void removeOnGlobalLayoutListener(OnGlobalLayoutListener l){live();listeners.remove(l);listener=listeners.isEmpty()?null:listeners.get(0);}
 public void merge(ViewTreeObserver from){live();from.live();listeners.addAll(from.listeners);from.alive=false;listener=listeners.isEmpty()?null:listeners.get(0);}
 public void dispatch(){live();for(OnGlobalLayoutListener l:new java.util.ArrayList<>(listeners))l.onGlobalLayout();}
}''',
    'android/os/Handler.java': hold.STUBS['android/os/Handler.java'].replace(
        'public boolean postDelayed', 'public boolean post(Runnable r){return postDelayed(r,0);}public boolean postDelayed'),
    'android/content/Context.java': exits.STUBS['android/content/Context.java'].replace(
        'public File files;', 'public static final String ACTIVITY_SERVICE="activity";public Object getSystemService(String n){return manager;}public void startActivity(android.content.Intent i){throw new AssertionError("unexpected navigation");}public File files;').replace(
        'return type.cast(manager);', 'return type==android.hardware.display.DisplayManager.class?type.cast(android.hardware.display.DisplayManager.instance):type.cast(manager);').replace(
        'public Context getApplicationContext(){return this;}', 'public Context getApplicationContext(){return android.app.Activity.app==null?this:android.app.Activity.app;}'),
    'com/aure/totk/companion/CompanionNative.java': '''package com.aure.totk.companion;
public class CompanionNative {public static boolean isEnabled(){return false;}}''',
    'com/aure/totk/companion/PresentationController.java': '''package com.aure.totk.companion;
public class PresentationController {
 public PresentationController(Object a,Object s){}public static int secondScreen(Object a,Object d){return 0;}
 public void ownerTopResumed(boolean t){}public void onDisplayChanged(int id){}public void close(){}
}''',
    'com/aure/totk/Updates.java': '''package com.aure.totk;
public class Updates {public static boolean pending;public static void check(android.content.Context a,java.util.function.Consumer<String> r){r.accept(pending?"new":null);}}''',
    'com/aure/totk/setup/UpdatePrompt.java': '''package com.aure.totk.setup;
public class UpdatePrompt {
 public static int shown;public static java.util.function.Consumer<Boolean> answer;
 public static void show(android.app.Activity a,String v,java.util.function.Consumer<Boolean> r){
  if(android.widget.PopupWindow.last!=null&&android.widget.PopupWindow.last.showing)throw new AssertionError("update over startup popup");
  shown++;answer=r;
 }
}''',
    'android/app/AlertDialog.java': exits.STUBS['android/app/AlertDialog.java'].replace(
        'shown++;last=this;', 'if(android.widget.PopupWindow.last!=null&&android.widget.PopupWindow.last.showing)throw new AssertionError("notice over startup popup");shown++;last=this;'),
})
STUBS['com/aure/totk/setup/SaveMirror.java'] = '''package com.aure.totk.setup;
public class SaveMirror {public static class Watcher {
 public static int flushes;public static Watcher start(Object c){return new Watcher();}
 public void flush(){flushes++;}public void resumed(){}public void close(long ms){}
}}'''

PROBE = r'''package com.aure.totk;
import android.app.*;import android.content.*;import android.os.Handler;import android.widget.PopupWindow;
import com.aure.totk.setup.UpdatePrompt;import java.io.*;import java.nio.file.*;import java.nio.charset.*;import java.util.*;import java.util.concurrent.*;
public class StartupProbe {
 public static native void lifecycle(boolean paused);
 static native void start(TotkActivity a,byte[] log,byte[] data,boolean held);
 static native void handoff();static native int flushes();static native boolean paused();
 static native int transitions();static native void facets(int mask);
 static native int decision(int field);
 static void observerAttached(TotkActivity a){
  android.view.View v=a.window.decor;android.view.ViewTreeObserver floating=v.tree;
  v.attachWindow();
  check(!floating.isAlive()&&v.tree.count()==1,"floating merge duplicated initial listener");
  v.attach.onViewAttachedToWindow(v);check(v.tree.count()==1,"repeated attach duplicated listener");
  android.view.ViewTreeObserver previous=v.tree;v.mergeWindowTree();
  v.attach.onViewAttachedToWindow(v);
  check(!previous.isAlive()&&v.tree.count()==1,"dead observer transfer duplicated listener");
 }
 static void decisionChecks(TotkActivity a)throws Exception{
  ProbeUi.run(()->{
   android.hardware.display.DisplayManager dm=android.hardware.display.DisplayManager.instance;
   android.view.Display output=new android.view.Display(8,2,-1,null);
   dm.presentations=new android.view.Display[]{output};int n=decision(0);
   screen(1);Handler.advance(249);check(decision(0)==n,"candidate decision logged before debounce");
   Handler.advance(1);check(!paused()&&decision(0)==n+1&&decision(2)==8&&decision(3)==2,"external skip not logged");
   for(int i=0;i<5;i++){dm.change(8);a.window.decor.tree.dispatch();}
   Handler.advance(300);check(decision(0)==n+1,"unchanged external decision logged twice");
   output.state=5;dm.change(8);Handler.advance(250);
   check(paused()&&decision(0)==n+2&&decision(3)==1,"VR-only output bypassed sleep");
   output.state=2;dm.change(8);Handler.advance(250);check(!paused()&&decision(0)==n+3,"ON output not re-evaluated");
   output.state=1;dm.change(8);Handler.advance(250);check(paused()&&decision(0)==n+4,"external sleep failed to apply pause");
   dm.presentations=new android.view.Display[0];dm.listener.onDisplayRemoved(8);Handler.advance(250);
   check(decision(0)==n+4,"removing already-OFF output duplicated decision");
   output.id=9;output.state=2;dm.presentations=new android.view.Display[]{output};dm.listener.onDisplayAdded(9);Handler.advance(250);
   check(!paused()&&decision(0)==n+5&&decision(2)==9,"new bypass output identity not logged");
   output.flags=android.view.Display.FLAG_PRIVATE;dm.change(9);Handler.advance(250);
   check(paused()&&decision(0)==n+6,"private output did not restore pause");
   screen(2);Handler.advance(250);dm.presentations=new android.view.Display[0];
   check(!paused()&&decision(0)==n+7&&decision(3)==0,"awake decision not logged");
  });
 }
 static void screen(int state){android.view.Display.own.state=state;android.hardware.display.DisplayManager.instance.change(0);}
 static void screenChecks(TotkActivity a)throws Exception{
  ProbeUi.run(()->{
   int before=transitions(),saved=com.aure.totk.setup.SaveMirror.Watcher.flushes;
   android.hardware.display.DisplayManager.instance.change(1);Handler.advance(300);
   check(!paused()&&transitions()==before,"other display paused owner");
   screen(1);Handler.advance(100);screen(2);Handler.advance(300);
   check(!paused()&&transitions()==before,"brief off flicker paused");
   screen(0);Handler.advance(300);check(!paused(),"UNKNOWN paused");
   screen(1);Handler.advance(200);screen(1);Handler.advance(49);check(!paused(),"off debounce too short");
   Handler.advance(1);check(paused()&&transitions()==before+1,"resumed-display sleep did not pause once");
   check(a.window.attrs.preferredRefreshRate==0,"sleep retained refresh vote");
   a.onWindowFocusChanged(true);a.onResume();check(paused(),"focus/resume cleared sleep facet");
   screen(3);Handler.advance(300);screen(4);Handler.advance(300);screen(6);Handler.advance(300);
   check(transitions()==before+1,"AOD transition toggled pause");
   check(com.aure.totk.setup.SaveMirror.Watcher.flushes==saved+1,"sleep flush missing");
   screen(2);Handler.advance(250);check(!paused(),"display wake failed");
   check(a.window.attrs.preferredRefreshRate==120,"wake did not restore refresh vote");
   check(transitions()==before+2,"wake resumed more than once");
   screen(1);Handler.advance(250);screen(2);Handler.advance(100);screen(4);Handler.advance(300);
   check(paused(),"brief ON flicker resumed");
   screen(2);Handler.advance(250);
   for(int offAt=0;offAt<3;offAt++)for(int onAt=0;onAt<2;onAt++){
    int n=com.aure.totk.setup.SaveMirror.Watcher.flushes;
    if(offAt==0){screen(1);Handler.advance(250);}
    a.onPause();
    if(offAt==1){screen(1);Handler.advance(250);}
    a.onStop();
    if(offAt==2){screen(1);Handler.advance(250);}
    check(paused(),"pause interleaving escaped gate");
    check(com.aure.totk.setup.SaveMirror.Watcher.flushes==n+1,"pause/stop duplicate save flush");
    if(onAt==0){screen(2);Handler.advance(250);check(paused(),"wake undid lifecycle pause");}
    a.onResume();check(onAt==0?!paused():paused(),"resume undid another facet");
    if(onAt==1){screen(2);Handler.advance(250);}
    check(!paused(),"interleaved wake stuck");
   }
   for(int from=0;from<8;from++)for(int bit=0;bit<3;bit++){
    facets(from);check(paused()==(from!=0),"facet OR");
    int to=from^(1<<bit);facets(to);check(paused()==(to!=0),"facet edge OR");
   }
   facets(0);
  });
 }
 static void topologyChecks(TotkActivity a)throws Exception{
  ProbeUi.run(()->{
   android.view.Display primary=android.view.Display.primary;
   android.view.Display b=new android.view.Display(1,2,0,"INT"),c=new android.view.Display(2,1,1,"INT");
   android.hardware.display.DisplayManager dm=android.hardware.display.DisplayManager.instance;
   screen(1);Handler.advance(250);check(paused(),"old panel did not sleep");
   android.view.Display.own=b;a.onConfigurationChanged(new android.content.res.Configuration());
   Handler.advance(250);check(!paused(),"configuration-only move retained old sleep");
   android.view.Display.own=c;a.window.decor.tree.dispatch();Handler.advance(250);
   check(paused(),"layout-only move to sleeping panel missed");
   c.valid=false;dm.listener.onDisplayRemoved(c.id);check(!paused(),"removed owner retained stale sleep");
   android.view.Display unknown=new android.view.Display(3,0,1,"INT");
   android.view.Display.own=unknown;a.onConfigurationChanged(new android.content.res.Configuration());
   check(!paused(),"UNKNOWN new owner inherited old sleep");
   b.state=1;android.view.Display.own=b;a.onConfigurationChanged(new android.content.res.Configuration());
   Handler.advance(250);check(paused(),"reparent after removal missed sleeping owner");
   b.state=2;dm.change(b.id);Handler.advance(250);
   b.state=1;dm.change(b.id);Handler.advance(200);
   c.valid=true;android.view.Display.own=c;a.onConfigurationChanged(new android.content.res.Configuration());
   Handler.advance(50);check(!paused(),"new display inherited old debounce deadline");
   Handler.advance(200);check(paused(),"new display debounce failed");
   android.view.ViewTreeObserver old=a.window.decor.tree;
   android.view.View.OnAttachStateChangeListener attached=a.window.decor.attach;
   attached.onViewDetachedFromWindow(a.window.decor);check(old.listener==null,"detached tree retained observer");
   a.window.decor.tree=new android.view.ViewTreeObserver();
   b.state=2;android.view.Display.own=b;attached.onViewAttachedToWindow(a.window.decor);Handler.advance(250);
   check(!paused()&&a.window.decor.tree.listener!=null,"reattach failed to observe new window");
   android.view.Display.own=primary;primary.state=1;dm.presentations=new android.view.Display[]{b};
   a.onConfigurationChanged(new android.content.res.Configuration());Handler.advance(250);
   check(paused(),"built-in second panel bypassed owner sleep");
   android.view.Display external=new android.view.Display(8,2,-1,null);
   dm.presentations=new android.view.Display[]{b,external};dm.listener.onDisplayAdded(8);Handler.advance(250);
   check(!paused(),"awake public external output did not spare possible mirror");
   primary.info=new android.hardware.display.DeviceProductInfo(2,"EXT");dm.change(0);Handler.advance(250);
   check(paused(),"explicitly external default owner bypassed its own sleep");
   primary.info=new android.hardware.display.DeviceProductInfo(1,"INT");dm.change(0);Handler.advance(250);
   check(!paused(),"restored internal owner did not regain mirror bypass");
   primary.state=2;c.state=1;android.view.Display.own=c;primary.info=new android.hardware.display.DeviceProductInfo(2,"EXT");
   dm.presentations=new android.view.Display[]{primary};a.onConfigurationChanged(new android.content.res.Configuration());Handler.advance(250);
   check(!paused(),"explicit external default output did not spare built-in secondary owner");
   primary.state=1;primary.info=new android.hardware.display.DeviceProductInfo(1,"INT");android.view.Display.own=primary;
   dm.presentations=new android.view.Display[]{b,external};a.onConfigurationChanged(new android.content.res.Configuration());Handler.advance(250);
   external.flags=android.view.Display.FLAG_PRIVATE;dm.change(8);Handler.advance(250);
   check(paused(),"private virtual display bypassed sleep");
   external.flags=0;external.state=1;dm.change(8);Handler.advance(250);check(paused(),"off external bypassed sleep");
   primary.state=0;dm.change(0);Handler.advance(250);check(paused(),"same-owner UNKNOWN lost sleep without an output");
   external.state=2;dm.change(8);Handler.advance(250);check(!paused(),"UNKNOWN owner vetoed available external output");
   primary.state=1;
   dm.presentations=new android.view.Display[]{b};dm.listener.onDisplayRemoved(8);Handler.advance(250);
   check(paused(),"external disconnect did not restore sleep policy");
   android.view.Display other=new android.view.Display(9,2,-1,null);external.state=1;
   dm.presentations=new android.view.Display[]{b,external,other};android.view.Display.own=external;
   a.onConfigurationChanged(new android.content.res.Configuration());Handler.advance(250);
   check(paused(),"external owner's sleep bypassed by another output");
   external.state=5;a.window.decor.tree.dispatch();Handler.advance(250);check(!paused(),"VR owner failed to wake");
   primary.state=2;android.view.Display.own=primary;dm.presentations=new android.view.Display[0];
   a.onConfigurationChanged(new android.content.res.Configuration());Handler.advance(250);
  });
 }
 static void check(boolean ok,String why){if(!ok)throw new AssertionError(why);}
 static boolean tracked(Context app){
  if(app.manager.summary==null)return false;
  try{return new ExitNoticeStore(app.files).receipts().stream().anyMatch(r->r.session.token.equals(new String(app.manager.summary,StandardCharsets.UTF_8)));}
  catch(IOException e){throw new AssertionError(e);}
 }
 static void await(java.util.function.BooleanSupplier ready)throws Exception{
  long end=System.nanoTime()+TimeUnit.SECONDS.toNanos(8);
  while(!ready.getAsBoolean()&&System.nanoTime()<end){ProbeUi.run(()->{});Thread.sleep(10);}
  ProbeUi.checkFailure();check(ready.getAsBoolean(),"worker timeout");
 }
 public static void main(String[] args)throws Exception{
  System.load(args[2]);Context app=new Context();app.files=new File(args[1]);Activity.app=app;
  boolean held=Boolean.parseBoolean(args[3]),update=args[0].equals("update");Updates.pending=update;
  String token=ExitNoticePolicy.SUMMARY_PREFIX+"00000000-0000-0000-0000-000000000001";
  new ExitNoticeStore(app.files).begin(token,999999,123,"old-boot","1:9000:7:/installed/base.apk",
    new File(app.files,"totk.log").toString(),new File(app.files,"totk.env").toString());
  ApplicationExitInfo prior=new ApplicationExitInfo();prior.token=token;app.manager.exits.add(prior);
  TotkActivity a=new TotkActivity();NativeActivity.initialize=()->start(a,new File(app.files,"totk.log").toString().getBytes(StandardCharsets.UTF_8),app.files.toString().getBytes(StandardCharsets.UTF_8),held);
  if(args[0].equals("initial"))android.view.Display.own.state=1;
  if(args[0].equals("observer"))a.window.decor.attached=false;
  ProbeUi.run(()->{a.onCreate(null);if(args[0].equals("observer"))observerAttached(a);a.onResume();a.selectFrameRateHint(120);Handler.advance(0);});
  await(()->tracked(app));
  // The new native session is tracked before the first presented frame.
  check(PopupWindow.last!=null&&PopupWindow.last.showing,"startup indicator missing");
  if(args[0].equals("initial"))ProbeUi.run(()->{
   Handler.advance(250);check(paused()&&a.window.attrs.preferredRefreshRate==0,"initial OFF was missed");
   screen(5);Handler.advance(250);check(!paused(),"initial-OFF VR wake failed");
  });
  ProbeUi.run(()->Handler.advance(500));
  check(AlertDialog.shown==0&&UpdatePrompt.shown==0,"modal UI appeared before startup finished");
  check(a.window.attrs.preferredRefreshRate==120,"foreground refresh preference lost");
  if(args[0].equals("pause")){
   ProbeUi.run(()->{a.onPause();check(!PopupWindow.last.showing,"background popup stuck");check(a.window.attrs.preferredRefreshRate==0,"background refresh preference stuck");
    if(held)GameHold.settingsActive(a,true);Handler.advance(800);});
   check(paused(),"background game not paused");check(flushes()==(held?0:1),"hold/off background semantics changed");
   ProbeUi.run(()->{if(held)GameHold.settingsActive(a,false);a.onResume();Handler.advance(0);});
   check(PopupWindow.last.showing&&!paused(),"startup resume lost");
  }
  ProbeUi.run(()->{handoff();Handler.advance(250);});
  check(!PopupWindow.last.showing,"first frame did not dismiss indicator");
  if(update){
   check(UpdatePrompt.shown==1&&AlertDialog.shown==0,"pending update must precede notice");
   ProbeUi.run(()->UpdatePrompt.answer.accept(false));
  }
  await(()->AlertDialog.shown==1);check(paused(),"notice did not pause the game");
  ProbeUi.run(()->{AlertDialog.last.controller();Handler.advance(800);});
  check(!paused(),"dismiss did not restore game focus");
  if(args[0].equals("screen"))screenChecks(a);
  if(args[0].equals("topology"))topologyChecks(a);
  if(args[0].equals("decisions"))decisionChecks(a);
  if(args[0].equals("disabled"))ProbeUi.run(()->{
   screen(1);Handler.advance(300);check(!paused()&&a.window.attrs.preferredRefreshRate==120,"opt-out still display-paused");
   check(android.hardware.display.DisplayManager.instance.registered==0&&a.window.decor.attach==null,"opt-out registered observer");
   a.onPause();a.onStop();check(paused(),"opt-out broke lifecycle pause");
   a.onResume();check(!paused(),"opt-out changed ordinary resume");
  });
  ProbeUi.run(()->{a.onPause();a.onResume();a.onResume();Handler.advance(800);});
  check(AlertDialog.shown==1&&UpdatePrompt.shown==(update?1:0),"duplicate modal after resume");
  check(!PopupWindow.last.showing,"startup indicator resurrected");
  ProbeUi.run(()->{screen(1);a.onPause();if(args[0].equals("observer"))a.window.decor.mergeWindowTree();a.onDestroy();Handler.advance(6000);});
  check(Handler.pending()==0,"destroy left startup/hold timers");
  System.out.println("passed "+args[0]+" hold="+held);
  check(android.hardware.display.DisplayManager.instance.listener==null
    &&android.hardware.display.DisplayManager.instance.unregistered==(args[0].equals("disabled")?0:1),"destroy leaked display listener");
  check(a.window.decor.tree.count()==0&&a.window.decor.attach==null,"destroy leaked window listener");
  ProbeUi.run(()->{screen(1);Handler.advance(300);});
 }
}
'''

JNI = r'''
#include "android_exit_notice_jni.h"
static int decision_calls, decision_owner, decision_external, decision_reason;
JNIEXPORT void JNICALL Java_com_aure_totk_TotkActivity_nativeGameDisplayDecision(JNIEnv *e,jclass c,jint owner,jint external,jint reason){
 decision_calls++;decision_owner=owner;decision_external=external;decision_reason=reason;runtime_android_game_display_decision(e,c,owner,external,reason);
}
JNIEXPORT jint JNICALL Java_com_aure_totk_StartupProbe_decision(JNIEnv *e,jclass c,jint field){
 (void)e;(void)c;return field==0?decision_calls:field==1?decision_owner:field==2?decision_external:decision_reason;
}
JNIEXPORT void JNICALL Java_com_aure_totk_StartupProbe_start(JNIEnv *e,jclass c,jobject a,jbyteArray l,jbyteArray d,jboolean held){
 (void)c;game_hold.enabled=held;android_boot_update("Starting game",0,0);JavaVM *vm=NULL;(*e)->GetJavaVM(e,&vm);ANativeActivity activity={vm,e,a,33};
 jsize nl=(*e)->GetArrayLength(e,l),nd=(*e)->GetArrayLength(e,d);char *log=calloc((size_t)nl+1,1),*data=calloc((size_t)nd+1,1);
 if(!log||!data)abort();(*e)->GetByteArrayRegion(e,l,0,nl,(jbyte*)log);(*e)->GetByteArrayRegion(e,d,0,nd,(jbyte*)data);
 android_exit_notice_start(&activity,log,data);free(log);free(data);
}
JNIEXPORT void JNICALL Java_com_aure_totk_StartupProbe_lifecycle(JNIEnv *e,jclass c,jboolean p){(void)e;(void)c;android_game_lifecycle_pause(p);}
JNIEXPORT void JNICALL Java_com_aure_totk_StartupProbe_handoff(JNIEnv *e,jclass c){(void)e;(void)c;atomic_fetch_add(&presented,1);}
JNIEXPORT jint JNICALL Java_com_aure_totk_StartupProbe_flushes(JNIEnv *e,jclass c){(void)e;(void)c;int n=0;for(int i=0;i<background_calls;i++)n+=background[i];return n;}
JNIEXPORT jboolean JNICALL Java_com_aure_totk_StartupProbe_paused(JNIEnv *e,jclass c){(void)e;(void)c;return game_pause.paused;}
JNIEXPORT jint JNICALL Java_com_aure_totk_TotkActivity_nativeFeedbackEnabled(JNIEnv *e,jclass c){(void)e;(void)c;return 0;}
JNIEXPORT void JNICALL Java_com_aure_totk_TotkActivity_nativeGameFocus(JNIEnv *e,jclass c,jboolean f,jboolean s){runtime_android_game_focus(e,c,f,s);}
JNIEXPORT void JNICALL Java_com_aure_totk_TotkActivity_nativeGameDisplayPaused(JNIEnv *e,jclass c,jboolean p){runtime_android_game_display_paused(e,c,p);}
JNIEXPORT jboolean JNICALL Java_com_aure_totk_TotkActivity_nativeGameDisplayPauseEnabled(JNIEnv *e,jclass c){return runtime_android_game_display_pause_enabled(e,c);}
JNIEXPORT jint JNICALL Java_com_aure_totk_StartupProbe_transitions(JNIEnv *e,jclass c){(void)e;(void)c;assert(audio_calls==input_clears);return audio_calls;}
JNIEXPORT void JNICALL Java_com_aure_totk_StartupProbe_facets(JNIEnv *e,jclass c,jint m){(void)e;(void)c;game_activity_paused=!!(m&1);game_focus_paused=!!(m&2);game_display_paused=!!(m&4);android_game_pause_update();}
JNIEXPORT jstring JNICALL Java_com_aure_totk_TotkActivity_nativeBootProgress(JNIEnv *e,jclass c,jlongArray a){return runtime_android_boot_progress(e,c,a);}
'''


class AndroidStartupLifecycle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        javac, cls.java, cc = shutil.which('javac'), shutil.which('java'), shutil.which('cc')
        if not javac or not cls.java or not cc:
            raise unittest.SkipTest('host JDK and C compiler required')
        include = boot._jni_headers(javac)
        scratch = Path(os.environ.get('TOTK_SETUP_WORK', os.environ.get('TMPDIR', ROOT / '.scratch')))
        scratch.mkdir(parents=True, exist_ok=True)
        temp = tempfile.TemporaryDirectory(prefix='startup-lifecycle-', dir=scratch)
        cls.addClassCleanup(temp.cleanup)
        cls.work = Path(temp.name)
        paths = []
        for name, text in {**STUBS, 'com/aure/totk/StartupProbe.java': PROBE}.items():
            path = cls.work / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
            paths.append(path)
        cls.classes = cls.work / 'classes'
        paths += [JAVA / name for name in ('TotkActivity.java', 'ExitNotice.java', 'ExitNoticePolicy.java',
                  'ExitNoticeStore.java', 'GameHold.java', 'GameDisplaySleep.java', 'companion/DisplayClass.java',
                  'TextRules.java', 'setup/BootProgress.java')]
        exits.Fixture.command([javac, '--release', '17', '-d', cls.classes, *paths])
        frontend = (ROOT / 'games/totk/runtime/frontend_android.c').read_text()
        pause = hold.section(frontend, 'static int game_activity_paused, game_focus_paused;', '/* Top-resumed is global;')
        pause += hold.section(frontend, 'static void android_game_lifecycle_pause(', 'static void on_pause(')
        cls.pause = pause
        snapshot = hold.section(frontend, 'static pthread_mutex_t boot_progress_mu', '/* One Looper owns')
        native = cls.work / 'bridge.c'
        native.write_text('#include <jni.h>\n#include <pthread.h>\n#include <stdatomic.h>\n'
                          'typedef struct {JavaVM *vm;JNIEnv *env;jobject clazz;int sdkVersion;} ANativeActivity;\n'
                          'static _Atomic unsigned presented;\n' + hold.C_PRELUDE + pause + snapshot + JNI)
        cls.library = cls.work / 'libstartup.so'
        exits.Fixture.command([cc, '-std=c11', '-Wall', '-Wextra', '-Werror', '-Wno-misleading-indentation',
                               '-fPIC', '-shared', '-pthread', '-I', include, '-I', include / 'linux',
                               '-I', ROOT / 'games/totk/runtime', native, '-o', cls.library])

    def probe(self, mode):
        for held in ('false', 'true'):
            with self.subTest(hold=held), tempfile.TemporaryDirectory(prefix='case-', dir=self.work) as case:
                result = exits.Fixture.command([self.java, '-cp', self.classes, 'com.aure.totk.StartupProbe',
                                               mode, case, self.library, held])
                self.assertIn('passed ' + mode, result.stdout)
                if mode == 'disabled':
                    self.assertEqual(result.stderr.count('display-sleep decision=opt-out '), 1)
                if mode == 'decisions':
                    self.assertIn('decision=skipped-external owner=0 external=8', result.stderr)
                    self.assertIn('decision=pause-applied owner=0 external=-1', result.stderr)

    def test_indicator_dismisses_before_notice_and_never_reappears(self):
        self.probe('notice')

    def test_pending_update_then_notice_follow_indicator_dismissal(self):
        self.probe('update')

    def test_background_before_first_frame_preserves_hold_and_refresh_lifecycle(self):
        self.probe('pause')

    def test_display_sleep_debounce_facets_save_flush_and_destroy(self):
        self.probe('screen')

    def test_display_moves_removal_window_reattach_and_external_visibility_policy(self):
        self.probe('topology')

    def test_floating_observer_merge_repeated_attach_and_dead_tree_cleanup(self):
        self.probe('observer')

    def test_effective_decisions_log_once_and_require_current_external_on(self):
        self.probe('decisions')

    def test_initial_off_start_and_vr_wake(self):
        self.probe('initial')

    def test_exact_zero_opt_out_preserves_lifecycle_and_registers_nothing(self):
        with mock.patch.dict(os.environ, {'TOTK_PAUSE_ON_DISPLAY_OFF': '0'}):
            self.probe('disabled')

    def test_nonzero_and_unrecognized_switch_values_keep_default_enabled(self):
        for value in ('', '1', 'false'):
            with self.subTest(value=value), mock.patch.dict(os.environ, {'TOTK_PAUSE_ON_DISPLAY_OFF': value}):
                self.probe('initial')

    def test_display_pause_startup_policy_is_logged_after_environment_load(self):
        source = (ROOT / 'games/totk/runtime/frontend_android.c').read_text()
        self.assertGreater(source.index('TOTK_PAUSE_ON_DISPLAY_OFF requested='), source.index('env_file(p);'))

    def test_display_facet_blocks_real_guest_gate_until_all_facets_clear(self):
        prelude = hold.C_PRELUDE.replace(
            'static struct { int paused; } game_pause;',
            'static AndroidGamePause game_pause = ANDROID_GAME_PAUSE_INIT;').replace(
            'static int runtime_android_game_paused(', 'int runtime_android_game_paused(').replace(
            'static void android_game_pause_set(void *state, int paused) { (void)state; game_pause.paused = paused; }', '').replace(
            'static void runtime_audio_output_pause(', 'void runtime_audio_output_pause(')
        source = r'''
#define __ANDROID__ 1
#define TOTK_ANDROID_APP 1
#include "android_pause.h"
''' + hold.C_TYPES + prelude + self.pause + r'''
static _Atomic int entered, released;
static int pending_save(void) { return 0; }
static void *guest(void *unused) {
    (void)unused;
    atomic_store(&entered, 1);
    android_game_pause_wait(&game_pause, pending_save);
    atomic_store(&released, 1);
    return NULL;
}
static void wait_ms(long ms) {
    struct timespec t = {0, ms * 1000000};
    nanosleep(&t, NULL);
}
int main(void) {
    game_hold.enabled = 1;
    game_hold.settings_active = 1; /* A cache hold must never keep guest frames running. */
    runtime_android_game_display_paused(NULL, NULL, 1);
    pthread_t thread;
    assert(!pthread_create(&thread, NULL, guest, NULL));
    for (int i = 0; i < 100 && !atomic_load(&entered); i++) wait_ms(1);
    wait_ms(100);
    assert(atomic_load(&entered) && !atomic_load(&released));
    assert(audio_calls == 1 && input_clears == 1);
    android_game_lifecycle_pause(1);
    runtime_android_game_display_paused(NULL, NULL, 0);
    runtime_android_game_focus(NULL, NULL, 0, 1);
    android_game_lifecycle_pause(0);
    wait_ms(50); assert(!atomic_load(&released));
    runtime_android_game_focus(NULL, NULL, 1, 1);
    assert(!pthread_join(thread, NULL) && atomic_load(&released));
    assert(audio_calls == 2 && input_clears == 2);
    puts("display facet blocks real guest gate; all facets clear once");
}
'''
        path = self.work / 'display-gate.c'
        path.write_text(source)
        binary = self.work / 'display-gate'
        exits.Fixture.command([shutil.which('cc'), '-std=c11', '-Wall', '-Wextra', '-Werror', '-pthread',
                               '-I', ROOT / 'games/totk/runtime', path, '-o', binary])
        self.assertIn('all facets clear once', exits.Fixture.command([binary]).stdout)
