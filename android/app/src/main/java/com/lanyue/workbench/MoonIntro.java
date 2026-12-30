package com.lanyue.workbench;

import android.content.Context;
import android.content.res.Configuration;
import android.graphics.*;
import android.os.SystemClock;
import android.provider.Settings;
import android.view.View;

/** Lanyue's own mark: crescent, orbital arc and a single guiding star. */
final class MoonIntro extends View {
    private final long started = SystemClock.uptimeMillis();
    private final Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Path path = new Path();
    private final float density;
    private final boolean motion;
    private boolean finished;
    private final boolean dark;
    private String phase="正在准备本地运行环境…";
    private String failure;
    private LinearGradient backdrop;
    private RadialGradient halo;

    MoonIntro(Context context, boolean cold) {
        super(context);
        density = getResources().getDisplayMetrics().density;
        motion = cold && Settings.Global.getFloat(context.getContentResolver(),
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

    void setPhase(String text) {
        if (finished || failure != null) return;
        phase=text; setContentDescription("懒月工作台，"+text); invalidate();
    }

    void setFailure(String title, String detail) {
        if (finished) return;
        phase=title; failure=detail;
        setContentDescription("懒月工作台，"+title+"。"+detail); invalidate();
    }

    void reveal() {
        if (finished || failure != null) return;
        finished = true;
        // Fade only after the actual app is ready; no minimum display duration.
        animate().alpha(0).setStartDelay(0).setDuration(motion ? 150 : 0)
                .withEndAction(() -> {
                    setVisibility(GONE);
                    android.util.Log.i("Lanyue", "intro finished");
                }).start();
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
        float t = motion && failure==null ? SystemClock.uptimeMillis()-started : 1600;
        fill(Color.WHITE,255);
        if (backdrop != null) { p.setShader(backdrop); c.drawRect(0,0,getWidth(),getHeight(),p); }
        if (halo != null) { p.setShader(halo); c.drawRect(0,0,getWidth(),getHeight(),p); }
        p.setShader(null);

        float scale = Math.min(density,Math.min(getWidth()/340f,getHeight()/415f));
        c.save(); c.translate(getWidth()/2f,getHeight()*.40f); c.scale(scale,scale);
        float draw = ease(t,0,850), mark = .84f+.16f*ease(t,0,540), text = .85f+.15f*ease(t,120,650);
        int a = (int)(255*mark);
        int orbitColor=dark?0xff90b8ff:0xff76a7eb;
        int ink=dark?0xffe4eeff:0xff243e66, quiet=dark?0xffa6b9d6:0xff607fa5;

        // Two faint concentric lunar meridians anchor the brand, rather than a water effect.
        p.setStyle(Paint.Style.STROKE); p.setStrokeWidth(1f); p.setColor(orbitColor);
        p.setAlpha(54); c.drawCircle(0,0,85,p); c.drawCircle(0,0,73,p);
        p.setStrokeWidth(1.6f); p.setStrokeCap(Paint.Cap.ROUND); p.setColor(orbitColor);
        p.setAlpha(140);
        c.save(); c.rotate(-24);
        RectF orbit = new RectF(-95,-43,95,43);
        float arc=65+231*draw;
        c.drawArc(orbit, -152, arc, false, p);
        float angle=(float)Math.toRadians(-152+arc);
        star(c,95*(float)Math.cos(angle),43*(float)Math.sin(angle),4.3f,orbitColor,230);
        c.restore();

        // The moon is the original Lanyue crescent, surrounded by a calm blue disc.
        c.save();
        fill(dark?0xff78a4f0:0xffb5d2ff,dark?48:107); c.drawCircle(0,4,57,p);
        fill(0xff2263d4,255);
        p.setShader(new LinearGradient(-45,-45,45,45,dark?0xff69a7ff:0xff69a5fa,dark?0xff2249b8:0xff1d51c8,Shader.TileMode.CLAMP));
        c.drawCircle(0,0,52,p); p.setShader(null);
        fill(Color.WHITE,a);
        path.reset(); path.addCircle(-5,3,27,Path.Direction.CW);
        Path bite=new Path(); bite.addCircle(8,-7,26,Path.Direction.CW);
        path.op(bite,Path.Op.DIFFERENCE); c.drawPath(path,p);
        star(c,20,-20,7,0xffe3f2ff,a); star(c,30,-5,3.2f,0xfff9fbff,a);
        c.restore();

        star(c,-81,-52,4,orbitColor,166);
        star(c,74,62,3.2f,orbitColor,173);

        int labelAlpha=(int)(255*text);
        Typeface semibold=Typeface.create("sans-serif-medium",Typeface.NORMAL);
        centerText(c,"懒月工作台",126-5*text,27,ink,semibold,labelAlpha);
        centerText(c,"L A N Y U E   W O R K B E N C H",148,10,quiet,
                Typeface.create("sans-serif-medium",Typeface.NORMAL),labelAlpha);

        // An indeterminate shuttle indicates work in progress, not a made-up percentage.
        if (failure==null) {
            fill(orbitColor,54); c.drawRoundRect(-24,169,24,171.4f,1.2f,1.2f,p);
            fill(dark?0xff9fc3ff:0xff447ee4,255);
            float offset=motion ? -15+30*(.5f+.5f*(float)Math.sin(t*.0055)) : 0;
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

