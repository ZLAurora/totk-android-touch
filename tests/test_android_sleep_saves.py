"""Production mirror watcher: sleep urgency survives a later Commit without duplicate copies."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class SleepSaves(unittest.TestCase):
    def test_late_generation_is_urgent_but_busy_retries_still_wait(self):
        javac, java = shutil.which('javac'), shutil.which('java')
        if not javac or not java:
            self.skipTest('host JDK required')
        text = (ROOT / 'games/totk/android/java/com/aure/totk/setup/SaveMirror.java').read_text()
        watcher = text[text.index('    public static final class Watcher {'):text.index('    // ---------- Storage Access Framework')]
        source = r'''
import java.io.*;import java.nio.file.*;import java.nio.charset.*;import java.util.concurrent.atomic.*;
class Context {
 final File files;Context(File f){files=f;}Context getApplicationContext(){return this;}File getFilesDir(){return files;}
}
class SystemClock {static long elapsedRealtime(){return System.nanoTime()/1000000;}}
class Log {static void i(String tag,String msg){}}
public class MirrorSleepProbe {
 static final String TAG="test";static final AtomicInteger copies=new AtomicInteger();static volatile boolean busy=true;
 static class Result {String action,error="";Result(String a){action=a;}}
 static boolean enabled(Context c){return true;}
 static void commit(Path gen,String value)throws Exception{
  Path stage=gen.resolveSibling("save-generation.next");Files.writeString(stage,value);
  Files.move(stage,gen,StandardCopyOption.ATOMIC_MOVE,StandardCopyOption.REPLACE_EXISTING);
 }
 static Result sync(Context c,boolean pull){copies.incrementAndGet();return new Result(busy?"busy":"pushed");}
''' + watcher + r'''
 static void check(boolean ok,String why){if(!ok)throw new AssertionError(why);}
 static void await(java.util.function.BooleanSupplier ready)throws Exception{
  long end=System.nanoTime()+2000000000L;
  while(!ready.getAsBoolean()&&System.nanoTime()<end)Thread.sleep(5);
  check(ready.getAsBoolean(),"worker deadline");
 }
 public static void main(String[] args)throws Exception{
  Context c=new Context(new File(args[0]));Path gen=c.files.toPath().resolve("state/save-generation");
  Files.createDirectories(gen.getParent());Files.writeString(gen,"0");
  Watcher w=Watcher.start(c);
  try {
   java.lang.reflect.Field f=Watcher.class.getDeclaredField("thread");f.setAccessible(true);Thread t=(Thread)f.get(w);
   await(()->t.getState()==Thread.State.TIMED_WAITING);
   w.flush(); // Sleep happens before the pending game save commits.
   commit(gen,"1");
   await(()->copies.get()==1);Thread.sleep(100);
   check(copies.get()==1,"sleep urgency spun on busy save");busy=false;
   await(()->copies.get()==2);
   w.flush();w.flush();Thread.sleep(100);
   check(copies.get()==2,"following stop duplicated unchanged generation");
   w.resumed();commit(gen,"2");Thread.sleep(1100);
   check(copies.get()==2,"foreground lost normal debounce");
   w.flush();await(()->copies.get()==3);
   System.out.println("late Commit urgent; retry delayed; unchanged generation not copied twice");
  } finally {w.close(100);}
 }
}
'''
        scratch = Path(os.environ.get('TOTK_SETUP_WORK', ROOT / '.scratch'))
        scratch.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='sleep-save-', dir=scratch) as directory:
            work = Path(directory)
            path = work / 'MirrorSleepProbe.java'
            path.write_text(source)
            for command in ([javac, '--release', '17', '-d', work, path],
                            [java, '-cp', work, 'MirrorSleepProbe', work]):
                result = subprocess.run(list(map(str, command)), text=True, capture_output=True, timeout=15)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn('late Commit urgent', result.stdout)
