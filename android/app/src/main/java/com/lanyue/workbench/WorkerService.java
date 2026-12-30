package com.lanyue.workbench;
import android.app.*;
import android.content.Intent;
import android.os.*;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;
import java.io.*;
import java.nio.charset.StandardCharsets;

public final class WorkerService extends Service {
    private volatile String current=null;
    private File root;
    private File result(String job,String extension) { return new File(new File(root,"ipc"),job+extension); }
    private void write(File p,String s) throws IOException {
        p.getParentFile().mkdirs();
        File tmp=new File(p.getParentFile(),p.getName()+".java.tmp");
        try(FileOutputStream o=new FileOutputStream(tmp)){o.write(s.getBytes(StandardCharsets.UTF_8));o.getFD().sync();}
        if(!tmp.renameTo(p))throw new IOException("worker status");
    }
    @Override public IBinder onBind(Intent i){return null;}
    @Override public void onCreate(){super.onCreate();WorkerBridge.init(this);root=new File(getFilesDir(),"workbench");}
    private void notification() {
        Notification.Builder b;
        if(Build.VERSION.SDK_INT>=26){
            NotificationChannel ch=new NotificationChannel("execution","懒月任务执行",NotificationManager.IMPORTANCE_LOW);
            getSystemService(NotificationManager.class).createNotificationChannel(ch);
            b=new Notification.Builder(this,"execution");
        }else b=new Notification.Builder(this);
        PendingIntent open=PendingIntent.getActivity(this,0,new Intent(this,MainActivity.class),PendingIntent.FLAG_IMMUTABLE|PendingIntent.FLAG_UPDATE_CURRENT);
        Notification n=b.setSmallIcon(android.R.drawable.ic_popup_sync).setContentTitle("懒月工作台").setContentText("手机正在处理任务").setOngoing(true).setContentIntent(open).build();
        startForeground(1201,n);
    }
    @Override public int onStartCommand(Intent i,int flags,int startId) {
        if(i==null){stopSelf();return START_NOT_STICKY;}
        String job=i.getStringExtra("job");
        if(job==null||!job.matches("[0-9a-f]{32}")){stopSelf();return START_NOT_STICKY;}
        if("CANCEL".equals(i.getAction())) {
            if(job.equals(current)){
                try{write(result(job,".exit"),"-15");}catch(IOException ignored){}
                android.os.Process.killProcess(android.os.Process.myPid());
            }
            return START_NOT_STICKY;
        }
        if(!"RUN".equals(i.getAction())){stopSelf();return START_NOT_STICKY;}
        notification();
        if(current!=null){try{write(result(job,".exit"),"1");}catch(IOException ignored){}return START_NOT_STICKY;}
        String requestRoot=i.getStringExtra("root"),token=i.getStringExtra("secret");int port=i.getIntExtra("port",0);
        try {
            if(requestRoot==null||!new File(requestRoot).getCanonicalPath().equals(root.getCanonicalPath())||
                token==null||!token.matches("[0-9a-f]{64}")||port<1024||port>65535) throw new IOException("invalid worker");
            write(result(job,".pid"),String.valueOf(android.os.Process.myPid()));
        }catch(IOException e) {try{write(result(job,".exit"),"1");}catch(IOException ignored){}stopSelf();return START_NOT_STICKY;}
        current=job;
        new Thread(()->{
            int code=1;
            try {
                if(!Python.isStarted()) Python.start(new AndroidPlatform(this));
                code=Python.getInstance().getModule("mobile_runtime").callAttr("worker",root.getAbsolutePath(),job,port,token).toInt();
            } catch(Throwable e) { android.util.Log.e("LanyueWorker","worker failed: "+e.getClass().getSimpleName()); }
            try{if(!result(job,".exit").isFile())write(result(job,".exit"),String.valueOf(code));}catch(IOException ignored){}
            stopForeground(true);stopSelf();android.os.Process.killProcess(android.os.Process.myPid());
        },"lanyue-isolated-worker").start();
        return START_NOT_STICKY;
    }
}
