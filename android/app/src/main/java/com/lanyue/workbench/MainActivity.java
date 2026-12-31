package com.lanyue.workbench;
import android.app.Activity;
import android.os.Bundle;
import android.graphics.Color;
import android.view.*;
import android.webkit.*;
import android.widget.*;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.security.SecureRandom;
import java.util.zip.*;

public final class MainActivity extends Activity {
    private WebView web;
    private MoonIntro intro;
    private FrameLayout surface;
    private static final Object BOOT=new Object();
    private static String secret;
    private static int port;
    private String origin;
    private boolean waitingUpdatePermission;
    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        WorkerBridge.init(this);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        surface=new FrameLayout(this);
        intro=new MoonIntro(this,port==0);
        surface.addView(intro);
        intro.setPhase("正在准备本地运行环境…");
        setContentView(surface);
        new Thread(()->{
            try {
                synchronized(BOOT){
                    if(port==0){
                        File root=installBundle();
                        runOnUiThread(()->intro.setPhase("正在启动内置引擎…"));
                        if(!Python.isStarted()) Python.start(new AndroidPlatform(this));
                        byte[] rnd=new byte[32];new SecureRandom().nextBytes(rnd);StringBuilder sb=new StringBuilder();for(byte b:rnd)sb.append(String.format(java.util.Locale.ROOT,"%02x",b&255));secret=sb.toString();
                        port=Python.getInstance().getModule("mobile_runtime").callAttr("start",root.getAbsolutePath(),secret).toInt();
                    }
                }
                runOnUiThread(()->{intro.setPhase("正在打开工作台…");openLocal();});
            }catch(Throwable e){android.util.Log.e("Lanyue","initialization: "+e.getClass().getSimpleName(),e);runOnUiThread(()->intro.setFailure("手机运行环境初始化失败","请关闭应用后重试。"));}
        },"lanyue-startup").start();
    }
    private File installBundle() throws IOException {
        File root=new File(getFilesDir(),"workbench");root.mkdirs();
        File marker=new File(root,".mobile-build");String version="11039";
        if(marker.isFile())try(FileInputStream in=new FileInputStream(marker)){
            byte[] bytes=new byte[32];int n=in.read(bytes);if(n>0&&new String(bytes,0,n,StandardCharsets.UTF_8).equals(version))return root;
        }
        byte[] buffer=new byte[8192];String prefix=root.getCanonicalPath()+File.separator;
        try(ZipInputStream in=new ZipInputStream(getAssets().open("workbench.zip"))){
            ZipEntry e;
            while((e=in.getNextEntry())!=null){
                String name=e.getName();
                File dest=new File(root,name);
                if(!dest.getCanonicalPath().startsWith(prefix) || !(name.startsWith("lanyue/")||name.startsWith("engine/core/")))throw new IOException("unsafe bundle path");
                if(e.isDirectory()){dest.mkdirs();continue;}
                // Never overwrite user accounts or already-synced official data.
                if((name.startsWith("engine/core/cg_config_out_")||name.endsWith("/gui_config.py")||name.endsWith("/main_custom_stages.json")||name.endsWith("/lanyue_dungeon_catalog.json"))&&dest.isFile())continue;
                dest.getParentFile().mkdirs();File tmp=new File(dest.getParentFile(),dest.getName()+".installing");
                try(FileOutputStream out=new FileOutputStream(tmp)){int count;while((count=in.read(buffer))!=-1)out.write(buffer,0,count);}
                if(dest.exists()&&!dest.delete())throw new IOException("cannot upgrade code");
                if(!tmp.renameTo(dest))throw new IOException("cannot install code");
            }
        }
        try(FileOutputStream out=new FileOutputStream(marker)){out.write(version.getBytes(StandardCharsets.UTF_8));out.getFD().sync();}
        return root;
    }
    private void ready(WebView v,int n){
        if(isDestroyed()||isFinishing())return;
        v.evaluateJavascript("Boolean(document.querySelector('.lx-topbar'))",value->{
            if("true".equals(value)||n>=35)intro.reveal();
            else v.postDelayed(()->ready(v,n+1),90);
        });
    }
    private void openLocal(){
        if(isFinishing())return;
        origin="http://127.0.0.1:"+port;
        web=new WebView(this);web.setBackgroundColor((intro.getResources().getConfiguration().uiMode & android.content.res.Configuration.UI_MODE_NIGHT_MASK)==android.content.res.Configuration.UI_MODE_NIGHT_YES ? 0xff17233c : Color.rgb(244,248,254));
        WebSettings s=web.getSettings();s.setJavaScriptEnabled(true);s.setDomStorageEnabled(true);s.setAllowFileAccess(false);s.setAllowContentAccess(false);s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);s.setSupportZoom(false);s.setJavaScriptCanOpenWindowsAutomatically(false);
        web.setWebChromeClient(new WebChromeClient()); web.addJavascriptInterface(new UpdateBridge(),"LanyueUpdate");
        web.setWebViewClient(new WebViewClient(){ 
            @Override public void onPageFinished(WebView v,String url){
                if(url.startsWith(origin+"/")){ready(v,0);}
                if(url.startsWith(origin+"/"))v.postDelayed(()->v.evaluateJavascript("Boolean(document.querySelector('.lx-topbar'))",result->android.util.Log.i("Lanyue","local UI initialized: "+result)),2500);
            }

            @Override public void onReceivedError(WebView v,WebResourceRequest r,WebResourceError error){
                if(r.isForMainFrame())intro.setFailure("懒月工作台未能打开","本地页面未加载，请关闭应用后重试。");
            }
            @Override public boolean shouldOverrideUrlLoading(WebView v,WebResourceRequest r){
                String link=r.getUrl().toString();return !(link.equals(origin)||link.startsWith(origin+"/"));
            }
        });
        CookieManager cm=CookieManager.getInstance();cm.setAcceptCookie(true);cm.setAcceptThirdPartyCookies(web,false);
        surface.addView(web,0);
        web.postDelayed(()->intro.reveal(),6500);
        cm.setCookie(origin+"/","lanyue_app="+secret+"; Path=/; HttpOnly; SameSite=Strict",ok->{cm.flush();web.loadUrl(origin+"/");});
    }
    private final class UpdateBridge {
        @JavascriptInterface public boolean needsPermission(){
            return android.os.Build.VERSION.SDK_INT>=26&&!getPackageManager().canRequestPackageInstalls();
        }
        @JavascriptInterface public void requestPermission(){runOnUiThread(()->{
            if(web==null||web.getUrl()==null||!web.getUrl().startsWith(origin+"/")||!needsPermission())return;
            try{
                waitingUpdatePermission=true;
                startActivity(new android.content.Intent(android.provider.Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,android.net.Uri.parse("package:"+getPackageName())));
            }catch(Exception e){waitingUpdatePermission=false;Toast.makeText(MainActivity.this,"请在系统设置中允许懒月安装应用。",Toast.LENGTH_LONG).show();}
        });}
        @JavascriptInterface public void install(){runOnUiThread(()->installVerified());}
    }
    private void installVerified(){
        try{
            if(web==null||web.getUrl()==null||!web.getUrl().startsWith(origin+"/"))return;
            File apk=UpdateFileProvider.apk(this);
            if(!apk.isFile()||!new File(apk.getParentFile(),"ready.json").isFile())throw new IOException("更新包未准备");
            android.content.pm.PackageInfo next=getPackageManager().getPackageArchiveInfo(apk.getAbsolutePath(),0);
            if(next==null||!getPackageName().equals(next.packageName)||next.versionCode<=11039)
                throw new IOException("版本或包名不匹配");
            if(android.os.Build.VERSION.SDK_INT>=26&&!getPackageManager().canRequestPackageInstalls()){
                return;
            }
            android.net.Uri uri=android.net.Uri.parse("content://"+getPackageName()+".updates/"+UpdateFileProvider.NAME);
            android.content.Intent i=new android.content.Intent(android.content.Intent.ACTION_VIEW);
            i.setDataAndType(uri,"application/vnd.android.package-archive");
            i.addFlags(android.content.Intent.FLAG_GRANT_READ_URI_PERMISSION);
            startActivity(i);
        }catch(Exception ex){Toast.makeText(this,"打开安装程序失败："+ex.getMessage(),Toast.LENGTH_LONG).show();}
    }

    @Override protected void onResume(){
        super.onResume();
        if(waitingUpdatePermission){waitingUpdatePermission=false;
            if(android.os.Build.VERSION.SDK_INT<26||getPackageManager().canRequestPackageInstalls()){
                if(web!=null)web.post(()->installVerified());
            }else Toast.makeText(this,"尚未允许安装更新，可以稍后重试。",Toast.LENGTH_LONG).show();
        }
    }
    @Override public void onBackPressed(){
        if(web!=null){
            web.evaluateJavascript("(function(){let dlg=document.querySelector('dialog.ly-question[open]');if(dlg){dlg.close();return true;}let log=document.querySelector('[data-log-grip] [data-float-toggle]');if(log&&log.offsetWidth){log.click();return true;}if(document.body.classList.contains('ly-mobile-open')){document.body.classList.remove('ly-mobile-open');return true;}return false;})()",value->{
                if(!"true".equals(value)){if(web.canGoBack())web.goBack();else moveTaskToBack(true);}
            });
        }else super.onBackPressed();
    }
}




