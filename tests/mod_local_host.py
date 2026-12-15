"""Android syscall contracts backed by real Linux descriptors for the Java mod source tests."""
from pathlib import Path

STUBS = {
'android/system/ErrnoException.java': '''package android.system; public class ErrnoException extends Exception {public ErrnoException(Throwable e){super(e);}}''',
'android/system/StructStat.java': '''package android.system; public class StructStat {public long st_dev,st_ino,st_nlink,st_size;public int st_mode;}''',
'android/system/OsConstants.java': '''package android.system; public class OsConstants {public static final int O_RDONLY=0,O_CLOEXEC=1,O_NOFOLLOW=2,O_NONBLOCK=4;public static boolean S_ISDIR(int m){return (m&0170000)==0040000;}public static boolean S_ISREG(int m){return (m&0170000)==0100000;}}''',
'android/system/Os.java': r'''package android.system;
import java.io.*;import java.nio.channels.*;import java.nio.file.*;import java.lang.reflect.*;import java.util.*;
public class Os {
 static final Map<FileDescriptor,FileChannel> channels=new IdentityHashMap<>();public static java.util.function.Consumer<String> beforeOpen;
 public static int number(FileDescriptor fd){try{Field f=FileDescriptor.class.getDeclaredField("fd");f.setAccessible(true);return f.getInt(fd);}catch(Exception e){throw new AssertionError(e);}}
 public static int openCount(){return channels.size();}
 public static FileDescriptor open(String p,int flags,int mode)throws ErrnoException {
  try {if(beforeOpen!=null)beforeOpen.accept(p);if((flags&OsConstants.O_NOFOLLOW)!=0){int m=((Number)Files.getAttribute(Path.of(p),"unix:mode",LinkOption.NOFOLLOW_LINKS)).intValue();if(!OsConstants.S_ISREG(m)&&!OsConstants.S_ISDIR(m))throw new IOException("link or special");}FileChannel c=(flags&OsConstants.O_NOFOLLOW)!=0?FileChannel.open(Path.of(p),StandardOpenOption.READ,LinkOption.NOFOLLOW_LINKS):FileChannel.open(Path.of(p),StandardOpenOption.READ);Field f=c.getClass().getDeclaredField("fd");f.setAccessible(true);FileDescriptor fd=(FileDescriptor)f.get(c);channels.put(fd,c);return fd;}catch(Exception e){throw new ErrnoException(e);}
 }
 public static void close(FileDescriptor fd)throws ErrnoException {try{channels.remove(fd).close();}catch(Exception e){throw new ErrnoException(e);}}
 public static StructStat fstat(FileDescriptor fd)throws ErrnoException {return stat("/proc/self/fd/"+number(fd),false);}
 public static StructStat lstat(String p)throws ErrnoException {return stat(p,true);}
 static StructStat stat(String p,boolean nofollow)throws ErrnoException {try{Map<String,Object> a=Files.readAttributes(Path.of(p),"unix:dev,ino,nlink,size,mode",nofollow?new LinkOption[]{LinkOption.NOFOLLOW_LINKS}:new LinkOption[0]);StructStat s=new StructStat();s.st_dev=((Number)a.get("dev")).longValue();s.st_ino=((Number)a.get("ino")).longValue();s.st_nlink=((Number)a.get("nlink")).longValue();s.st_size=((Number)a.get("size")).longValue();s.st_mode=((Number)a.get("mode")).intValue();return s;}catch(Exception e){throw new ErrnoException(e);}}
}''',
'android/os/ParcelFileDescriptor.java': r'''package android.os;
import java.io.*;import android.system.*;
public class ParcelFileDescriptor implements Closeable {
 final FileDescriptor fd;ParcelFileDescriptor(FileDescriptor f){fd=f;}
 public static final int MODE_READ_ONLY=0;
 public static ParcelFileDescriptor open(File f,int mode)throws IOException {try{return new ParcelFileDescriptor(Os.open(f.getPath(),0,0));}catch(ErrnoException e){throw new IOException(e);}}
 public long getStatSize(){try{return Os.fstat(fd).st_size;}catch(ErrnoException e){return -1;}}
 public static ParcelFileDescriptor dup(FileDescriptor fd)throws IOException {try{return new ParcelFileDescriptor(Os.open("/proc/self/fd/"+Os.number(fd),0,0));}catch(ErrnoException e){throw new IOException(e);}}
 public int getFd(){return Os.number(fd);}public FileDescriptor getFileDescriptor(){return fd;}
 public void close()throws IOException {try{Os.close(fd);}catch(ErrnoException e){throw new IOException(e);}}
 public static class AutoCloseInputStream extends InputStream {final ParcelFileDescriptor p;final FileInputStream in;public AutoCloseInputStream(ParcelFileDescriptor p){this.p=p;in=new FileInputStream(p.fd);}public int read()throws IOException{return in.read();}public int read(byte[] b,int o,int n)throws IOException{return in.read(b,o,n);}public void close()throws IOException{p.close();}}
}'''
}
JAVA_FLAGS = ['--add-opens=java.base/java.io=ALL-UNNAMED', '--add-opens=java.base/sun.nio.ch=ALL-UNNAMED']

def sources(work):
    files = []
    for name, content in STUBS.items():
        path = Path(work) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        files.append(str(path))
    return files
