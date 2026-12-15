"""Execute setup's production Start/launch methods with a live game and poisoned mod work."""
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'games/totk/android/java/com/aure/totk/setup/SetupActivity.java'


class ModResumeTests(unittest.TestCase):
    def test_start_resumes_live_session_without_mod_launch_work(self):
        if not shutil.which('javac'):
            self.skipTest('host JDK required')
        source = SOURCE.read_text()
        launch = source[source.index('    private void launchGame()'):source.index('    /** One of the last two stages alone')]
        symbols = sorted(set(re.findall(r'Strings\.([A-Z][A-Z_]+)', launch)))
        strings = 'class Strings {' + ''.join(f'static final String {s}="{s}";' for s in symbols) + 'static String gameLockError(String s){return s;}}'
        probe = r'''package com.aure.totk.setup;
import java.io.*;import java.nio.file.*;import java.util.concurrent.*;
class GameLock {enum State{FREE,GAME,ERROR}static class Result{State state=State.GAME;String reason="lock=contended marker=absent defaultProcessAlive=true launchPending=false";boolean free(){return false;}}}
class InstallState {static final String OPTIONAL="optional";static InstallState read(Object c){return new InstallState();}static GameLock.Result gameState(Object c){return new GameLock.Result();}boolean playable(){return true;}boolean seedUsable(){throw new AssertionError("resume inspected seed");}Object artState(){throw new AssertionError("resume inspected art");}}
class Settings {}
class SettingsStore {static Settings load(Object c){throw new AssertionError("resume loaded settings");}static String writeEnv(Object c,Settings s){throw new AssertionError("resume wrote environment");}static Object secondaryDisplay(Object c){return null;}}
class Inputs {static Prefs prefs(Object c){throw new AssertionError("resume read launch preferences");}static class Prefs{boolean getBoolean(String s,boolean d){return d;}Prefs edit(){return this;}Prefs putBoolean(String k,boolean v){return this;}void apply(){}}}
class ArtPolicy {static final String DECLINED="declined",START_AFTER_BUILD="start";static boolean offerBeforePlay(Object a,Object b,boolean c){throw new AssertionError("resume offered art");}}
class SetupService {static final Status status=new Status();static class Status{boolean running;}}
class StorageLocation {static File game;static boolean available(Object c){return true;}static File gameDir(Object c){return game;}}
class ModFiles {static class Cancel{}}
class ModManager {static boolean pending(){throw new AssertionError("resume entered mod gate");}}
class ModNative {ModNative(Object c){throw new AssertionError("resume created native mod API");}}
class ModStore {ModStore(File f,File p,ModNative n){throw new AssertionError("resume opened catalog");}}
class ModLaunch {
 static final Executor QUEUE=r->{throw new AssertionError("resume queued mod work");};interface Gate{void check()throws IOException;}interface Progress{void update(String p,long b,int n,String d);}interface Start{void run(boolean vanilla,String notice);}
 static class Storage{File path;Storage(File f){throw new AssertionError("resume prepared launch storage");}void check(File f){}}
 static void start(File f,ModStore s,boolean v,ModFiles.Cancel c,Progress p,Gate g,long t,int pid,Executor e,Start r)throws IOException{throw new AssertionError("resume published mod plan");}
}
class GameLaunch {static int resumes;static void start(SetupActivity a){resumes++;}static void start(SetupActivity a,boolean v){throw new AssertionError("resume sent a new mod launch intent");}}
public class SetupActivity {
 enum Screen{HOME,INSTALL,SAVE_ERROR}Screen screen=Screen.HOME;boolean ui=true,seedRefused,launchingMods,vanillaModsOnce=true,closingGame,syncing,startAfterSync;Settings settings;String envError,gameError="old error";int finishes;
 final Main main=new Main();static class Main{void post(Runnable r){throw new AssertionError("resume scheduled launch handoff");}}
 File files;File getFilesDir(){return files;}Object getApplicationContext(){return this;}void finish(){finishes++;}void overridePendingTransition(int a,int b){}void showUi(){ui=true;}void showNote(String s){throw new AssertionError("resume showed error: "+s);}void replace(Screen s){throw new AssertionError("resume navigated menu");}void go(Screen s){}void render(){}void buildStage(String s,boolean b){}void chooseSafetyInputs(){}void playNow(){}void openChoice(String a,String b,String c,String d,Object[]... rows){throw new AssertionError("resume showed mod failure");}
''' + launch + r'''
 public static void main(String[] args)throws Exception{
  SetupActivity activity=new SetupActivity();activity.files=new File(args[0]);StorageLocation.game=activity.files;
  File plan=new File(activity.files,"active.txt"),marker=new File(activity.files,"mods-boot-in-progress");Files.writeString(plan.toPath(),"running plan");Files.writeString(marker.toPath(),"running marker");
  activity.startGame();
  if(GameLaunch.resumes!=1||activity.finishes!=1||activity.vanillaModsOnce||activity.gameError!=null)throw new AssertionError("Start did not return to the existing game");
  activity.launchGame(true);
  if(GameLaunch.resumes!=2||activity.finishes!=2||!Files.readString(plan.toPath()).equals("running plan")||!Files.readString(marker.toPath()).equals("running marker"))throw new AssertionError("resume changed live launch state");
 }
}
''' + strings
        with tempfile.TemporaryDirectory(prefix='mod-resume-') as temp:
            directory = Path(temp)
            java = directory / 'SetupActivity.java'
            java.write_text(probe)
            process = directory / 'android/os/Process.java'
            process.parent.mkdir(parents=True)
            process.write_text('package android.os; public class Process {public static int myPid(){return 42;}}')
            toast = directory / 'android/widget/Toast.java'
            toast.parent.mkdir(parents=True)
            toast.write_text('package android.widget; public class Toast {public static final int LENGTH_LONG=1;public static Toast makeText(Object c,String s,int n){throw new AssertionError("resume showed recovery toast");}public void show(){}}')
            classes = directory / 'classes'
            subprocess.run(['javac', '--release', '17', '-d', str(classes), str(java), str(process), str(toast)], check=True, timeout=15)
            subprocess.run(['java', '-cp', str(classes), 'com.aure.totk.setup.SetupActivity', temp], check=True, timeout=5)


if __name__ == '__main__':
    unittest.main()
