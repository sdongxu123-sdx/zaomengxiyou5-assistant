package com.lanyue.workbench;

import android.content.Context;
import android.content.res.Configuration;
import android.graphics.*;
import android.os.SystemClock;
import android.provider.Settings;
import android.view.View;

/** Lanyue's own mark: crescent, orbital arc and a single guiding star. */
final class MoonIntro extends View {
    private long started; // Set on the first painted frame, not in the constructor.
    private final Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Path path = new Path();
    private final float density;
    private final boolean motion;
    private boolean finished;
    private boolean revealRequested;
    private final boolean dark;
    private String phase="正在准备本地运行环境…";
    private String failure;
    private LinearGradient backdrop;
    private RadialGradient halo;

    MoonIntro(Context context, boolean cold) {
        super(context);
        density = getResources().getDisplayMetrics().density;
        // Respect Android's system animation accessibility switch. A warm
        // re-entry is still animated if the UI needs to prepare.
        motion = Settings.Global.getFloat(context.getContentResolver(),
                Settings.Global.ANIMATOR_DURATION_SCALE, 1f) > 0f;
        dark=(getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK)==Configuration.UI_MODE_NIGHT_YES;
        setBackgroundColor(dark?0xff10182a:0xfff4f8fe);
        setClickable(true);
        setContentDescription("正在打开懒月工作台");
    }

    private static float ease(float t, float a, float b) {
        float k = Math.max(0, Math.min(1, (t-a)/(b-a)));
        return k*k*(3-2*k);
    }

    private static float pulse(float time, float phase, float period) {
        return .5f+.5f*(float)Math.sin((time+phase)*Math.PI*2/period);
    }

    void setPhase(String text) {
        if (finished || failure != null) return;
        phase=text; setContentDescription("懒月工作台，"+text); invalidate();
    }

    void setFailure(String title, String detail) {
        if (finished) return;
        phase=title; failure=detail;
        removeCallbacks(dissolve); animate().cancel(); setAlpha(1f);
        setContentDescription("懒月工作台，"+title+"。"+detail); invalidate();
    }

    private final Runnable dissolve=this::beginDissolve;
    private void beginDissolve(){
        if (finished || failure!=null || !isAttachedToWindow()) return;
        animate().alpha(0).setStartDelay(0).setDuration(motion?155:0)
                .withEndAction(()->{
                    if(failure!=null)return;
                    finished=true;setVisibility(GONE);
                    android.util.Log.i("Lanyue","intro finished");
                }).start();
    };

    void reveal() {
        if (finished || revealRequested || failure != null) return;
        revealRequested=true;
        if(started==0)started=SystemClock.uptimeMillis();
        // Let the entrance finish its essential beat only when startup is
        // exceptionally fast. Normal/slow starts dissolve immediately.
        long delay=motion?Math.max(0,840-(SystemClock.uptimeMillis()-started)):0;
        if(delay>0)postDelayed(dissolve,delay);else dissolve.run();
    }

    @Override protected void onDetachedFromWindow(){
        removeCallbacks(dissolve);animate().cancel();super.onDetachedFromWindow();
    }

    @Override protected void onSizeChanged(int w, int h, int oldw, int oldh) {
        if (w > 0 && h > 0) {
            backdrop = new LinearGradient(0, 0, w, h,
                    dark ? new int[]{0xff10182a,0xff17233c,0xff121c31}
                         : new int[]{0xffe7f0ff,0xfffbfdff,0xffedf4fc},
                    new float[]{0, .52f, 1}, Shader.TileMode.CLAMP);
            halo = new RadialGradient(w*.5f, h*.40f, Math.min(w,h)*.48f,
                    dark ? new int[]{0x334276c7,0x004276c7}
                         : new int[]{0x61a8cafc,0x00a8cafc}, null, Shader.TileMode.CLAMP);
        }
    }

    private void fill(int color, int alpha) {
        p.setShader(null); p.setStyle(Paint.Style.FILL); p.setColor(color); p.setAlpha(alpha);
    }

    private void star(Canvas c, float x, float y, float r, int color, int alpha) {
        fill(color, alpha);
        path.reset();
        path.moveTo(x, y-r); path.quadTo(x+r*.14f,y-r*.14f,x+r,y);
        path.quadTo(x+r*.14f,y+r*.14f,x,y+r);
        path.quadTo(x-r*.14f,y+r*.14f,x-r,y);
        path.quadTo(x-r*.14f,y-r*.14f,x,y-r); path.close();
        c.drawPath(path,p);
    }

    private void centerText(Canvas c, String text, float y, float size, int color,
                            Typeface face, int alpha) {
        fill(color,alpha); p.setTypeface(face); p.setTextSize(size); p.setTextAlign(Paint.Align.CENTER);
        c.drawText(text,0,y,p);
    }

    @Override protected void onDraw(Canvas c) {
        if(started==0)started=SystemClock.uptimeMillis();
        boolean moving=motion&&failure==null;
        float t=moving?SystemClock.uptimeMillis()-started:1600;
        fill(Color.WHITE,255);
        if (backdrop != null) { p.setShader(backdrop); c.drawRect(0,0,getWidth(),getHeight(),p); }
        if (halo != null) {
            float glow=moving?(.68f+.32f*ease(t,0,640))*(.88f+.12f*pulse(t,250,2150)):1f;
            p.setShader(halo);p.setAlpha((int)(255*glow));c.drawRect(0,0,getWidth(),getHeight(),p);
        }
        p.setShader(null);p.setAlpha(255);

        float scale = Math.min(density,Math.min(getWidth()/340f,getHeight()/415f));
        c.save(); c.translate(getWidth()/2f,getHeight()*.40f); c.scale(scale,scale);
        float draw=ease(t,0,760), arrival=ease(t,0,510);
        float discScale=.58f+.47f*arrival-.05f*ease(t,510,820);
        float discAlpha=.24f+.76f*ease(t,0,480), moonAlpha=.10f+.90f*ease(t,80,650);
        float title=ease(t,230,870), tagline=ease(t,410,960);
        float travel=moving?-152f+t*360f/2550f:37f;
        float twinkle=moving?pulse(t,180,1650):.70f;
        int orbitColor=dark?0xff9bc4ff:0xff649ceb, starColor=dark?0xffc5ddff:0xff4286e7;
        int ink=dark?0xffe4eeff:0xff243e66, quiet=dark?0xffa6b9d6:0xff607fa5;

        // The stars travel continuously around a quiet orbital track.
        p.setStyle(Paint.Style.STROKE);p.setStrokeWidth(1f);p.setColor(orbitColor);
        p.setAlpha((int)(255*(.13f+.10f*draw)));c.drawCircle(0,0,85,p);c.drawCircle(0,0,73,p);
        p.setStrokeWidth(1.25f);p.setStrokeCap(Paint.Cap.ROUND);
        p.setAlpha((int)(255*(.25f+.18f*draw)));
        c.save();c.rotate(-24);
        RectF orbit=new RectF(-100,-58,100,58);
        c.drawArc(orbit,-152,35+325*draw,false,p);
        for(int i=0;i<10;i++){
            p.setAlpha((int)(255*(.07f+.052f*i)));p.setStrokeWidth(1.4f+.07f*i);
            c.drawArc(orbit,travel-90+9*i,8.8f,false,p);
        }
        c.restore();

        c.save();c.translate(0,(1-arrival)*14);c.scale(discScale,discScale);
        fill(dark?0xff78a4f0:0xffb5d2ff,(int)((dark?48:107)*discAlpha));c.drawCircle(0,4,57,p);
        fill(0xff2263d4,(int)(255*discAlpha));
        p.setShader(new LinearGradient(-45,-45,45,45,dark?0xff69a7ff:0xff69a5fa,dark?0xff2249b8:0xff1d51c8,Shader.TileMode.CLAMP));
        c.drawCircle(0,0,52,p);p.setShader(null);
        c.save();c.rotate(-21*(1-ease(t,80,710)));
        float opening=.76f+.24f*ease(t,80,710);c.scale(opening,opening);
        fill(Color.WHITE,(int)(255*moonAlpha));
        path.reset();path.addCircle(-5,3,27,Path.Direction.CW);
        Path bite=new Path();bite.addCircle(8,-7,26,Path.Direction.CW);
        path.op(bite,Path.Op.DIFFERENCE);c.drawPath(path,p);
        c.restore();
        star(c,20,-20,5.7f+2.5f*twinkle,0xffe3f2ff,(int)(255*moonAlpha*(.70f+.30f*twinkle)));
        float second=moving?pulse(t,770,1950):.60f;
        star(c,30,-5,2.4f+1.2f*second,0xfff9fbff,(int)(255*moonAlpha*(.58f+.42f*second)));
        c.restore();

        // The guiding star is drawn above the disc to keep the near pass visible.
        c.save();c.rotate(-24);
        float angle=(float)Math.toRadians(travel);
        float sx=100*(float)Math.cos(angle),sy=58*(float)Math.sin(angle);
        fill(starColor,(int)(255*(.12f+.09f*twinkle)));c.drawCircle(sx,sy,10,p);
        star(c,sx,sy,4.6f+1.4f*twinkle,starColor,(int)(255*(.80f+.20f*twinkle)));
        c.restore();
        float other=moving?pulse(t,580,2250):.65f;
        star(c,-81,-52,2.8f+2f*other,orbitColor,(int)(255*(.28f+.55f*other)));
        star(c,74,62,2.4f+1.8f*(1-other),orbitColor,(int)(255*(.25f+.55f*(1-other))));

        Typeface semibold=Typeface.create("sans-serif-medium",Typeface.NORMAL);
        centerText(c,"懒月工作台",126+(1-title)*11,27,ink,semibold,(int)(255*(.12f+.88f*title)));
        centerText(c,"L A N Y U E   W O R K B E N C H",148+(1-tagline)*7,10,quiet,
                Typeface.create("sans-serif-medium",Typeface.NORMAL),(int)(255*tagline));

        // An indeterminate shuttle indicates work in progress, not a made-up percentage.
        if (failure==null) {
            fill(orbitColor,54); c.drawRoundRect(-24,169,24,171.4f,1.2f,1.2f,p);
            fill(dark?0xff9fc3ff:0xff447ee4,255);
            float offset=moving ? -15+30*pulse(t,0,1180):0;
            c.drawRoundRect(offset-7,168.5f,offset+7,171.9f,1.7f,1.7f,p);
            centerText(c,phase,194,12,quiet,Typeface.create("sans-serif",Typeface.NORMAL),255);
        } else {
            centerText(c,phase,179,15,dark?0xffffb6ae:0xffa53333,semibold,255);
            fill(ink,255); p.setTypeface(Typeface.create("sans-serif",Typeface.NORMAL));p.setTextSize(12);
            p.setTextAlign(Paint.Align.LEFT);
            android.text.TextPaint tp=new android.text.TextPaint(p);
            android.text.StaticLayout layout=android.text.StaticLayout.Builder.obtain(failure,0,failure.length(),tp,280)
                    .setAlignment(android.text.Layout.Alignment.ALIGN_CENTER).build();
            c.save();c.translate(-140,194);layout.draw(c);c.restore();
        }
        c.restore();
        if (!finished && failure==null && motion) postInvalidateOnAnimation();
    }
}

