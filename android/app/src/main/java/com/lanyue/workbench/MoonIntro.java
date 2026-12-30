package com.lanyue.workbench;

import android.content.Context;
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
    private LinearGradient backdrop;
    private RadialGradient halo;

    MoonIntro(Context context, boolean cold) {
        super(context);
        density = getResources().getDisplayMetrics().density;
        motion = cold && Settings.Global.getFloat(context.getContentResolver(),
                Settings.Global.ANIMATOR_DURATION_SCALE, 1f) > 0f;
        setBackgroundColor(0xfff4f8fe);
        setClickable(true);
        setContentDescription("正在打开懒月工作台");
    }

    private static float ease(float t, float a, float b) {
        float k = Math.max(0, Math.min(1, (t-a)/(b-a)));
        return k*k*(3-2*k);
    }

    void reveal() {
        if (finished) return;
        finished = true;
        long delay = motion ? Math.max(0, 1380-(SystemClock.uptimeMillis()-started)) : 0;
        animate().alpha(0).setStartDelay(delay).setDuration(motion ? 180 : 0)
                .withEndAction(() -> {
                    setVisibility(GONE);
                    android.util.Log.i("Lanyue", "intro finished");
                }).start();
    }

    @Override protected void onSizeChanged(int w, int h, int oldw, int oldh) {
        if (w > 0 && h > 0) {
            backdrop = new LinearGradient(0, 0, w, h,
                    new int[]{0xffe5effe, 0xfffafcff, 0xffedf4fc},
                    new float[]{0, .52f, 1}, Shader.TileMode.CLAMP);
            halo = new RadialGradient(w*.5f, h*.38f, Math.min(w,h)*.52f,
                    new int[]{0x55b3d2ff, 0x00ffffff}, null, Shader.TileMode.CLAMP);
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
        float t = motion ? SystemClock.uptimeMillis()-started : 1600;
        fill(Color.WHITE,255);
        if (backdrop != null) { p.setShader(backdrop); c.drawRect(0,0,getWidth(),getHeight(),p); }
        if (halo != null) { p.setShader(halo); c.drawRect(0,0,getWidth(),getHeight(),p); }
        p.setShader(null);

        float scale = density * Math.min(1f, getWidth()/(density*310f));
        c.save(); c.translate(getWidth()/2f,getHeight()*.41f); c.scale(scale,scale);
        float draw = ease(t,50,850), mark = ease(t,120,580), text = ease(t,440,930);
        int a = (int)(255*mark);

        // Two faint concentric lunar meridians anchor the brand, rather than a water effect.
        p.setStyle(Paint.Style.STROKE); p.setStrokeWidth(1f); p.setColor(0xffa8c8f4);
        p.setAlpha((int)(70*draw));
        c.drawCircle(0,0,91,p); c.drawCircle(0,0,78,p);
        p.setStrokeWidth(1.8f); p.setStrokeCap(Paint.Cap.ROUND); p.setColor(0xff6c9de8);
        p.setAlpha((int)(170*draw));
        c.save(); c.rotate(-24);
        RectF orbit = new RectF(-100,-46,100,46);
        c.drawArc(orbit, -152, 296*draw, false, p);
        float angle=(float)Math.toRadians(-152+296*draw);
        star(c,100*(float)Math.cos(angle),46*(float)Math.sin(angle),4.3f,0xff4889eb,(int)(230*draw));
        c.restore();

        // The moon is the original Lanyue crescent, surrounded by a calm blue disc.
        c.save(); c.scale(.92f+.08f*mark,.92f+.08f*mark);
        fill(0xffd2e4fc,(int)(155*mark)); c.drawCircle(0,4,60,p);
        fill(0xff2263d4,a);
        p.setShader(new LinearGradient(-45,-45,45,45,0xff5299f9,0xff174dc8,Shader.TileMode.CLAMP));
        c.drawCircle(0,0,52,p); p.setShader(null);
        fill(Color.WHITE,a);
        path.reset(); path.addCircle(-5,3,27,Path.Direction.CW);
        Path bite=new Path(); bite.addCircle(8,-7,26,Path.Direction.CW);
        path.op(bite,Path.Op.DIFFERENCE); c.drawPath(path,p);
        star(c,20,-20,7,0xffe3f2ff,a); star(c,30,-5,3.2f,0xfff9fbff,a);
        c.restore();

        star(c,-83,-53,4,0xff80aef0,(int)(200*draw));
        star(c,78,65,3.3f,0xff80aef0,(int)(170*draw));

        int labelAlpha=(int)(255*text);
        Typeface semibold=Typeface.create("sans-serif-medium",Typeface.NORMAL);
        centerText(c,"懒月工作台",126-5*text,26,0xff243e66,semibold,labelAlpha);
        centerText(c,"L A N Y U E   W O R K B E N C H",149-5*text,9.7f,0xff6084ad,
                Typeface.create("sans-serif-medium",Typeface.NORMAL),labelAlpha);

        // A short animated dot indicates activity, not a fabricated completion percentage.
        fill(0xffd5e4f7,labelAlpha); c.drawRoundRect(-23,169,23,172,1.5f,1.5f,p);
        fill(0xff4a86e9,labelAlpha);
        float offset = motion ? -13 + 26*(.5f+.5f*(float)Math.sin(t*.006)) : 0;
        c.drawRoundRect(offset-8,169,offset+8,172,1.5f,1.5f,p);
        c.restore();
        if (!finished || t<1380) { if (motion) postInvalidateOnAnimation(); }
    }
}

