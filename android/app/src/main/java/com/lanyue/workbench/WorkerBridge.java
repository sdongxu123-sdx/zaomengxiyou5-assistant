package com.lanyue.workbench;
import android.content.Context;
import android.content.Intent;
import android.os.Build;
import java.io.File;

public final class WorkerBridge {
    private static Context context;
    public static void init(Context c) { context=c.getApplicationContext(); }
    public static void start(String root,String job,int port,String secret) {
        Intent i=new Intent(context,WorkerService.class).setAction("RUN");
        i.putExtra("root",root).putExtra("job",job).putExtra("port",port).putExtra("secret",secret);
        if (Build.VERSION.SDK_INT>=26) context.startForegroundService(i); else context.startService(i);
    }
    public static void cancel(String job) {
        Intent i=new Intent(context,WorkerService.class).setAction("CANCEL").putExtra("job",job);
        context.startService(i);
    }
}
