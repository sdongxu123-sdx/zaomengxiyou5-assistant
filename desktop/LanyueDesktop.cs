using System;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

[assembly: System.Reflection.AssemblyTitle("懒月工作台")]
[assembly: System.Reflection.AssemblyProduct("懒月工作台")]
[assembly: System.Reflection.AssemblyVersion("1.0.0.0")]
[assembly: System.Reflection.AssemblyFileVersion("1.0.0.0")]
[assembly: System.Reflection.AssemblyInformationalVersion("1.0")]

namespace LanyueDesktop
{
    internal sealed class WorkbenchForm : Form
    {
        [DllImport("user32.dll")]
        private static extern uint GetDpiForSystem();

        private readonly WebView2 browser = new WebView2();
        private readonly MoonIntro loading = new MoonIntro();
        private readonly System.Windows.Forms.Timer watchdog = new System.Windows.Forms.Timer();
        private Process backend;
        private string baseUrl;
        private bool closingConfirmed, closePending;
        private string updateRoot, updateData;

        public WorkbenchForm()
        {
            Text = "懒月工作台 v1.0"; Icon = System.Drawing.Icon.ExtractAssociatedIcon(Application.ExecutablePath);
            StartPosition = FormStartPosition.Manual;
            // Design in logical pixels, then size the physical window explicitly
            // for the active DPI. WebView2 receives the matching rasterisation
            // scale for this PerMonitorV2 process and paints text without bitmap
            // stretching. (An unscaled aware window would be tiny at 200%.)
            uint systemDpi = GetDpiForSystem();
            float scale = systemDpi > 0 ? systemDpi / 96F : 1F;
            // Start from a known client size only to measure this window's native
            // frame. The visible first-launch size is derived from the work area
            // below, so it keeps the same footprint as the DSH first window on
            // both 100% and high-DPI displays.
            ClientSize = new Size((int)Math.Round(1180F * scale), (int)Math.Round(900F * scale));
            Rectangle workArea = Screen.PrimaryScreen.WorkingArea;
            int margin = (int)Math.Round(12F * scale);
            int frameWidth = Width - ClientSize.Width;
            int frameHeight = Height - ClientSize.Height;
            // Measured DSH window on this 3072x1824 work area: 2584x1652,
            // i.e. about 84.1% by 90.6% of the usable desktop (not the whole
            // screen and not a narrow portrait-like panel).
            const float referenceWindowWidthRatio = 0.841F;
            const float referenceWindowHeightRatio = 0.906F;
            int targetOuterWidth = (int)Math.Round(workArea.Width * referenceWindowWidthRatio);
            int targetOuterHeight = (int)Math.Round(workArea.Height * referenceWindowHeightRatio);
            ClientSize = new Size(
                Math.Max(320, targetOuterWidth - frameWidth),
                Math.Max(240, targetOuterHeight - frameHeight));
            int maxClientWidth = Math.Max(320, workArea.Width - 2 * margin - frameWidth);
            int maxClientHeight = Math.Max(240, workArea.Height - 2 * margin - frameHeight);
            if (ClientSize.Width > maxClientWidth || ClientSize.Height > maxClientHeight)
            {
                ClientSize = new Size(Math.Min(ClientSize.Width, maxClientWidth), Math.Min(ClientSize.Height, maxClientHeight));
            }
            MinimumSize = new Size(
                Math.Min((int)Math.Round(960F * scale), workArea.Width - 2 * margin),
                Math.Min((int)Math.Round(680F * scale), workArea.Height - 2 * margin));
            // Centre inside the working area so the bottom log dock stays above the taskbar.
            Location = new Point(
                workArea.Left + Math.Max(0, (workArea.Width - Width) / 2),
                workArea.Top + Math.Max(0, (workArea.Height - Height) / 2));
            BackColor = Color.FromArgb(244, 248, 255);
            Font = new Font("Microsoft YaHei UI", 11F, FontStyle.Regular, GraphicsUnit.Point);

            browser.Dock = DockStyle.Fill;
            browser.Visible = false;
            Controls.Add(browser);

            loading.Dock = DockStyle.Fill;
            loading.SetPhase("正在准备本地运行环境…");
            BackColor = loading.BackColor;
            Controls.Add(loading);
            loading.BringToFront();

            Shown += async delegate { await StartWorkbenchAsync(); };
            FormClosing += OnClosing;
            watchdog.Interval = 700;
            watchdog.Tick += delegate { OnWatchdog(); };
        }

        private static string FindPython(string root)
        {
            string bundled = Path.Combine(root, "runtime", "python", "pythonw.exe");
            if (File.Exists(bundled)) return bundled;
            string configured = Environment.GetEnvironmentVariable("LANYUE_PYTHONW");
            if (!string.IsNullOrEmpty(configured) && File.Exists(configured)) return configured;
            string fromPath = Path.Combine(Path.GetTempPath(), "lanyue-no-pythonw.exe");
            return fromPath;
        }

        private static int AvailablePort()
        {
            TcpListener listener = new TcpListener(IPAddress.Loopback, 0);
            listener.Start();
            int port = ((IPEndPoint)listener.LocalEndpoint).Port;
            listener.Stop();
            return port;
        }

        private static bool Probe(string url)
        {
            try
            {
                WebRequest request = WebRequest.Create(url + "api/bootstrap");
                request.Timeout = 800;
                request.Proxy = null;
                using (WebResponse response = request.GetResponse())
                using (Stream stream = response.GetResponseStream())
                {
                    if (stream == null) return false;
                    using (StreamReader reader = new StreamReader(stream))
                    {
                        string text = reader.ReadToEnd();
                        // A fresh install must reach the login page without a ready account.
                        return text.IndexOf("\"version\":", StringComparison.Ordinal) >= 0
                            && text.IndexOf("\"accounts\":", StringComparison.Ordinal) >= 0
                            && text.IndexOf("\"farm_catalog\":", StringComparison.Ordinal) >= 0;
                    }
                }
            }
            catch
            {
                return false;
            }
        }

        private async Task StartWorkbenchAsync()
        {
            watchdog.Start();
            try
            {
                string root = Directory.GetParent(Application.StartupPath).Parent.FullName;
                string script = Path.Combine(root, "run.py");
                if (!File.Exists(script)) throw new InvalidOperationException("未找到内置引擎入口 run.py。");
                string python = FindPython(root);
                if (!File.Exists(python)) throw new InvalidOperationException("未找到应用内置的 Python 运行环境。");
                int port = AvailablePort();
                baseUrl = "http://127.0.0.1:" + port + "/";
                string dataDir = Environment.GetEnvironmentVariable("LANYUE_DATA_DIR");
                if (string.IsNullOrWhiteSpace(dataDir)) dataDir = Path.Combine(root, "data");
                Directory.CreateDirectory(dataDir); updateRoot=root; updateData=dataDir;
                string logDir = Path.Combine(dataDir, "desktop");
                Directory.CreateDirectory(logDir);

                ProcessStartInfo info = new ProcessStartInfo();
                info.FileName = python;
                info.Arguments = "-X utf8 -u \"" + script + "\" --no-browser --port " + port + " --data-dir \"" + dataDir + "\"";
                info.WorkingDirectory = root;
                info.UseShellExecute = false;
                info.CreateNoWindow = true;
                info.EnvironmentVariables["LANYUE_DESKTOP"] = "1";
                info.EnvironmentVariables["PYTHONUTF8"] = "1";
                info.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
                info.EnvironmentVariables["PYTHONUNBUFFERED"] = "1";
                // pythonw 没有控制台；将引擎启动/错误信息写入应用数据目录，不经过浏览器或外部终端。
                info.RedirectStandardOutput = true;
                info.RedirectStandardError = true;
                info.StandardOutputEncoding = Encoding.UTF8;
                info.StandardErrorEncoding = Encoding.UTF8;
                backend = new Process();
                backend.StartInfo = info;
                backend.OutputDataReceived += delegate(object sender, DataReceivedEventArgs e)
                {
                    if (e.Data != null) AppendLog(logDir, e.Data);
                };
                backend.ErrorDataReceived += delegate(object sender, DataReceivedEventArgs e)
                {
                    if (e.Data != null) AppendLog(logDir, e.Data);
                };
                if (!backend.Start()) throw new InvalidOperationException("无法启动内置引擎。");
                backend.BeginOutputReadLine();
                backend.BeginErrorReadLine();

                loading.SetPhase("正在启动内置引擎…");
                bool ready = false;
                for (int i = 0; i < 100; i++)
                {
                    if (backend.HasExited) break;
                    if (await Task.Run(delegate { return Probe(baseUrl); }))
                    {
                        ready = true;
                        break;
                    }
                    await Task.Delay(220);
                }
                if (!ready) throw new InvalidOperationException("内置引擎未能在预期时间内就绪。请查看 data\\desktop\\engine.log。");

                loading.SetPhase("正在打开工作台…");
                CoreWebView2Environment environment = await CoreWebView2Environment.CreateAsync(null, Path.Combine(dataDir, "desktop-webview2"));
                await browser.EnsureCoreWebView2Async(environment);
                CoreWebView2Settings settings = browser.CoreWebView2.Settings;
                settings.IsStatusBarEnabled = false;
                settings.AreDevToolsEnabled = false;
                settings.AreDefaultContextMenusEnabled = true;
                settings.IsZoomControlEnabled = true;
                browser.ZoomFactor = 1.0;
                settings.AreBrowserAcceleratorKeysEnabled = true;
                browser.CoreWebView2.NavigationStarting += OnNavigationStarting;
                browser.CoreWebView2.NewWindowRequested += OnNewWindowRequested;
                browser.CoreWebView2.WebMessageReceived += ApplySoftwareUpdate;
                await browser.CoreWebView2.AddScriptToExecuteOnDocumentCreatedAsync("window.__LANYUE_DESKTOP__ = true; window.__LANYUE_SHELL__ = 'webview2-winforms';");
                browser.CoreWebView2.NavigationCompleted += OnFirstNavigationCompleted;
                browser.CoreWebView2.Navigate(baseUrl);
            }
            catch (Exception ex)
            {
                loading.SetFailure("懒月工作台未能启动", ex.Message);
            }
        }

        private async void OnFirstNavigationCompleted(object sender, CoreWebView2NavigationCompletedEventArgs e)
        {
            browser.CoreWebView2.NavigationCompleted -= OnFirstNavigationCompleted;
            if (IsDisposed || Disposing) return;
            if (!e.IsSuccess)
            {
                loading.SetFailure("懒月工作台未能打开", "本地页面未加载：" + e.WebErrorStatus + "。请关闭后重试。");
                return;
            }
            // Continue displaying the introduction until the actual application
            // chrome has mounted. The bounded fallback exposes the browser's
            // own error screen if the page itself does not finish mounting.
            try
            {
                for (int i = 0; i < 36 && !IsDisposed && !Disposing; i++)
                {
                    string ready = await browser.CoreWebView2.ExecuteScriptAsync("Boolean(document.querySelector('.lx-topbar'))");
                    if (ready == "true") break;
                    await Task.Delay(85);
                }
            }
            catch { }
            if (IsDisposed || Disposing || loading.Failed) return;
            // Keep at most the brief remaining entrance beats when startup is
            // faster than the artwork, then dissolve it into the live page.
            await loading.RevealAsync();
            if (IsDisposed || Disposing || loading.Failed) return;
            loading.Finish();
            browser.Visible = true;
            browser.BringToFront();
            loading.Visible = false;
        }

        private static readonly object LogLock = new object();
        private static void AppendLog(string directory, string line)
        {
            try
            {
                // Keep startup diagnostics bounded; never mirror engine output into a console window.
                string path = Path.Combine(directory, "engine.log");
                lock (LogLock)
                {
                    FileInfo file = new FileInfo(path);
                    UTF8Encoding utf8 = new UTF8Encoding(false);
                    if (file.Exists && file.Length > 1024 * 512) File.WriteAllText(path, "", utf8);
                    File.AppendAllText(path, DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss ") + line + Environment.NewLine, utf8);
                }
            }
            catch { }
        }

        private void OnNavigationStarting(object sender, CoreWebView2NavigationStartingEventArgs e)
        {
            if (baseUrl == null || !e.Uri.StartsWith(baseUrl, StringComparison.OrdinalIgnoreCase)) e.Cancel = true;
        }

        private void OnNewWindowRequested(object sender, CoreWebView2NewWindowRequestedEventArgs e)
        {
            e.Handled = true;
        }

        private void ApplySoftwareUpdate(object sender, CoreWebView2WebMessageReceivedEventArgs e)
        {
            if (baseUrl == null || !e.Source.StartsWith(baseUrl, StringComparison.OrdinalIgnoreCase)) return;
            try
            {
                if(e.TryGetWebMessageAsString()=="ly-confirmed-close" && closePending){closingConfirmed=true;Close();return;}
                if(e.TryGetWebMessageAsString()=="ly-cancel-close"){closePending=false;return;}
                if (e.TryGetWebMessageAsString() != "lanyue-apply-update") return;
                if (updateData == null || updateRoot == null) return;
                if (!File.Exists(Path.Combine(updateData, "software-update", "ready.json"))) return;
                // Run a copy outside the installation being replaced.
                string helper = Path.Combine(Path.GetTempPath(), "lanyue-update-"+Guid.NewGuid().ToString("N")+".py");
                File.Copy(Path.Combine(updateRoot,"desktop","apply_update.py"),helper);
                string python = FindPython(updateRoot);
                if (!File.Exists(python)) throw new InvalidOperationException("缺少内置 Python");
                var info=new ProcessStartInfo(python,
                    "-X utf8 \""+helper+"\" \""+updateRoot+"\" \""+updateData+"\" "+Process.GetCurrentProcess().Id);
                info.UseShellExecute=false;info.CreateNoWindow=true;info.WorkingDirectory=updateRoot;
                info.EnvironmentVariables["PYTHONUTF8"]="1";
                Process.Start(info);
                closingConfirmed=true;
                Close();
            }
            catch(Exception ex){MessageBox.Show(this,"启动更新失败："+ex.Message,"懒月工作台");}
        }


        private void OnWatchdog()
        {
            if (backend != null && backend.HasExited && baseUrl != null && loading.Visible && !loading.Failed)
            {
                loading.SetFailure("内置引擎已退出", "请重新打开懒月工作台；错误日志位于 data\\desktop\\engine.log。");
            }
        }

        private async void AskClose()
        {
            try {
                string result=await browser.CoreWebView2.ExecuteScriptAsync("(()=>{if(!window.lyAsk)return false; window.lyAsk('关闭后内置引擎将停止。已提交的操作不会撤销，尚未执行的任务不会继续。','退出懒月工作台','退出').then(ok=>chrome.webview.postMessage(ok?'ly-confirmed-close':'ly-cancel-close'));return true})()");
                if(result=="true")return;
            } catch(Exception) {}
            closePending=false;
            if(!IsDisposed){closingConfirmed=true;Close();}
        }
        private void OnClosing(object sender, FormClosingEventArgs e)
        {
            if (!closingConfirmed && !loading.Visible && e.CloseReason == CloseReason.UserClosing)
            {
                if(browser.CoreWebView2!=null && !closePending){
                    closePending=true;
                    e.Cancel=true;
                    AskClose();
                    return;
                }
                if(closePending){e.Cancel=true;return;}
            }
            watchdog.Stop();
            StopBackend();
        }

        private void StopBackend()
        {
            try
            {
                if (browser.CoreWebView2 != null) browser.CoreWebView2.Navigate("about:blank");
            }
            catch { }
            try
            {
                if (backend != null && !backend.HasExited)
                {
                    int pid = backend.Id;
                    ProcessStartInfo info = new ProcessStartInfo("taskkill", "/PID " + pid + " /T /F");
                    info.CreateNoWindow = true;
                    info.UseShellExecute = false;
                    info.RedirectStandardOutput = true;
                    info.RedirectStandardError = true;
                    using (Process killer = Process.Start(info))
                    {
                        if (killer != null) killer.WaitForExit(3000);
                    }
                }
            }
            catch { }
            try { if (backend != null) backend.Dispose(); }
            catch { }
        }
    }

    // Native startup artwork. It never blocks the engine or adds a minimum splash
    // duration: it is only visible while useful work is actually taking place.
    internal sealed class MoonIntro : Control
    {
        private readonly System.Windows.Forms.Timer frames = new System.Windows.Forms.Timer();
        private readonly Stopwatch clock = new Stopwatch();
        private float fadeStarted = -1;
        private readonly bool motion;
        private readonly bool dark;
        private string phase = "正在准备本地运行环境…";
        private string failure;
        public bool Failed { get { return failure != null; } }

        public MoonIntro()
        {
            SetStyle(ControlStyles.UserPaint | ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer | ControlStyles.ResizeRedraw, true);
            dark = IsDark();
            motion = ClientMotionEnabled();
            BackColor = dark ? Color.FromArgb(16, 24, 42) : Color.FromArgb(244, 248, 255);
            AccessibleName = "懒月工作台";
            AccessibleRole = AccessibleRole.Animation;
            AccessibleDescription = phase;
            frames.Interval = 16;
            frames.Tick += delegate { Invalidate(); };
            if (motion) frames.Start();
        }

        [DllImport("user32.dll", SetLastError = true)]
        private static extern bool SystemParametersInfo(uint action, uint param,
            [MarshalAs(UnmanagedType.Bool)] out bool result, uint flags);

        private static bool ClientMotionEnabled()
        {
            // Windows' accessibility "Animation effects" setting governs
            // client-area animation, rather than the unrelated menu animation.
            bool enabled;
            try { return !SystemParametersInfo(0x1042, 0, out enabled, 0) || enabled; }
            catch { return true; }
        }

        private static bool IsDark()
        {
            if (SystemInformation.HighContrast) return SystemColors.Window.GetBrightness() < .5f;
            try
            {
                object value = Microsoft.Win32.Registry.GetValue(@"HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize", "AppsUseLightTheme", 1);
                return value is int && (int)value == 0;
            }
            catch { return false; }
        }

        public void SetPhase(string text)
        {
            if (Failed) return;
            phase = text;
            AccessibleDescription = text;
            Invalidate();
        }

        public void SetFailure(string title, string detail)
        {
            phase = title;
            failure = detail ?? "";
            AccessibleDescription = title + "。" + failure;
            frames.Stop();
            Invalidate();
        }

        public async Task RevealAsync()
        {
            if (!motion || Failed || IsDisposed) return;
            if (!clock.IsRunning) clock.Start();
            int remaining=Math.Max(0, 840-(int)clock.ElapsedMilliseconds);
            if (remaining>0) await Task.Delay(remaining);
            if (Failed || IsDisposed || Disposing) return;
            fadeStarted=clock.ElapsedMilliseconds;
            Invalidate();
            await Task.Delay(155);
        }

        public void Finish() { frames.Stop(); }
        protected override void Dispose(bool disposing)
        {
            if (disposing) { frames.Stop(); frames.Dispose(); }
            base.Dispose(disposing);
        }
        private static float Ease(float t, float a, float b)
        {
            float k = Math.Max(0f, Math.Min(1f, (t-a)/(b-a)));
            return k*k*(3f-2f*k);
        }
        private static float Pulse(float t, float phase, float period)
        {
            return .5f+.5f*(float)Math.Sin((t+phase)*Math.PI*2/period);
        }
        private static Color A(Color c, float alpha) { return Color.FromArgb(Math.Max(0,Math.Min(255,(int)(255*alpha))), c); }
        private static Color C(int hex) { return Color.FromArgb(255,(hex>>16)&255,(hex>>8)&255,hex&255); }
        private static void Star(Graphics g, float x, float y, float r, Color color)
        {
            using (GraphicsPath p = new GraphicsPath())
            using (SolidBrush b = new SolidBrush(color))
            {
                p.StartFigure();
                p.AddBezier(x,y-r,x+r*.20f,y-r*.20f,x+r*.20f,y-r*.20f,x+r,y);
                p.AddBezier(x+r,y,x+r*.20f,y+r*.20f,x+r*.20f,y+r*.20f,x,y+r);
                p.AddBezier(x,y+r,x-r*.20f,y+r*.20f,x-r*.20f,y+r*.20f,x-r,y);
                p.AddBezier(x-r,y,x-r*.20f,y-r*.20f,x-r*.20f,y-r*.20f,x,y-r);
                p.CloseFigure(); g.FillPath(b,p);
            }
        }
        private static void TextAt(Graphics g, string text, float y, float size, FontStyle style, Color color)
        {
            using (Font f=new Font("Microsoft YaHei UI",size,style,GraphicsUnit.Pixel))
            using (SolidBrush b=new SolidBrush(color))
            using (StringFormat sf=new StringFormat { Alignment=StringAlignment.Center, LineAlignment=StringAlignment.Center })
                g.DrawString(text,f,b,new RectangleF(-220,y-16,440,32),sf);
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            base.OnPaint(e);
            if (ClientSize.Width < 1 || ClientSize.Height < 1) return;
            Graphics g=e.Graphics;
            g.SmoothingMode=SmoothingMode.AntiAlias;
            g.PixelOffsetMode=PixelOffsetMode.HighQuality;
            g.TextRenderingHint=System.Drawing.Text.TextRenderingHint.AntiAliasGridFit;
            // Begin the first beat on the first rendered frame, rather than
            // losing it while the native window is being created.
            if (!clock.IsRunning) clock.Start();
            bool moving=motion && !Failed;
            float t=moving ? clock.ElapsedMilliseconds : 1600;
            float fade=moving&&fadeStarted>=0?Ease(t,fadeStarted,fadeStarted+155):0;
            Color top=C(dark?0x10182A:0xE7F0FF), mid=C(dark?0x17233C:0xFBFDFF), bottom=C(dark?0x121C31:0xEDF4FC);
            using(LinearGradientBrush bg=new LinearGradientBrush(ClientRectangle,top,bottom,LinearGradientMode.ForwardDiagonal))
            {
                bg.InterpolationColors=new ColorBlend { Colors=new Color[]{top,mid,bottom}, Positions=new float[]{0,.52f,1} };
                g.FillRectangle(bg,ClientRectangle);
            }
            float cx=ClientSize.Width*.5f, cy=ClientSize.Height*.40f, radius=Math.Min(ClientSize.Width,ClientSize.Height)*.48f;
            using(GraphicsPath oval=new GraphicsPath())
            {
                oval.AddEllipse(cx-radius,cy-radius,radius*2,radius*2);
                using(PathGradientBrush halo=new PathGradientBrush(oval))
                {
                    float glow=moving?(.68f+.32f*Ease(t,0,640))*(.88f+.12f*Pulse(t,250,2150)):1f;
                    halo.CenterColor=A(C(dark?0x4276C7:0xA8CAFC),(dark?.22f:.42f)*glow);
                    halo.SurroundColors=new Color[]{Color.Transparent};
                    g.FillPath(halo,oval);
                }
            }
            float unit=Math.Max(.60f,Math.Min(g.DpiX/96f*1.18f, Math.Min(ClientSize.Width/340f,ClientSize.Height/415f)));
            g.TranslateTransform(cx,cy); g.ScaleTransform(unit,unit);
            float drawn=Ease(t,0,760), arrival=Ease(t,0,510);
            float discScale=.58f+.47f*arrival-.05f*Ease(t,510,820);
            float discAlpha=.24f+.76f*Ease(t,0,480), moonAlpha=.10f+.90f*Ease(t,80,650);
            float title=Ease(t,230,870), tagline=Ease(t,410,960);
            float travel=moving?-152f+t*360f/2550f:37f;
            float pulse=moving?Pulse(t,180,1650):.70f;
            Color orbit=C(dark?0x9BC4FF:0x649CEB);
            Color starColor=C(dark?0xC5DDFF:0x4286E7);
            // A low-contrast orbital track and a bright moving comet are separate.
            // The comet keeps travelling for the entire engine startup.
            using(Pen pen=new Pen(A(orbit,.13f+.10f*drawn),1f))
            {
                g.DrawEllipse(pen,-85,-85,170,170);
                g.DrawEllipse(pen,-73,-73,146,146);
                GraphicsState gs=g.Save(); g.RotateTransform(-24);
                pen.Color=A(orbit,.25f+.18f*drawn); pen.Width=1.25f;
                pen.StartCap=LineCap.Round; pen.EndCap=LineCap.Round;
                g.DrawArc(pen,-100,-58,200,116,-152,35+325*drawn);
                for(int i=0;i<10;i++)
                {
                    pen.Color=A(orbit,.07f+.052f*i);
                    pen.Width=1.4f+.07f*i;
                    g.DrawArc(pen,-100,-58,200,116,travel-90+9*i,8.8f);
                }
                g.Restore(gs);
            }
            GraphicsState discState=g.Save();
            g.TranslateTransform(0,(1-arrival)*14); g.ScaleTransform(discScale,discScale);
            using(SolidBrush ring=new SolidBrush(A(C(dark?0x78A4F0:0xB5D2FF),(dark?.19f:.42f)*discAlpha))) g.FillEllipse(ring,-57,-53,114,114);
            using(LinearGradientBrush disc=new LinearGradientBrush(new RectangleF(-52,-52,104,104),A(C(dark?0x69A7FF:0x69A5FA),discAlpha),A(C(dark?0x2249B8:0x1D51C8),discAlpha),45f))
                g.FillEllipse(disc,-52,-52,104,104);
            GraphicsState lunar=g.Save();
            g.RotateTransform(-21f*(1-Ease(t,80,710)));
            float opening=.76f+.24f*Ease(t,80,710); g.ScaleTransform(opening,opening);
            using(GraphicsPath moon=new GraphicsPath())
            using(SolidBrush pearl=new SolidBrush(A(C(0xFFFFFF),moonAlpha)))
            {
                moon.AddArc(-32,-24,54,54,31,223);
                moon.AddArc(-18,-33,52,52,218,-151);
                moon.CloseFigure(); g.FillPath(pearl,moon);
            }
            g.Restore(lunar);
            Star(g,20,-20,5.7f+2.5f*pulse,A(C(0xE5F2FF),moonAlpha*(.70f+.30f*pulse)));
            float second=moving?Pulse(t,770,1950):.60f;
            Star(g,30,-5,2.4f+1.2f*second,A(C(0xF9FBFF),moonAlpha*(.58f+.42f*second)));
            g.Restore(discState);

            // Place the guiding star above the disc so it remains visibly in
            // motion through the near orbital pass.
            GraphicsState comet=g.Save(); g.RotateTransform(-24);
            double angle=travel*Math.PI/180;
            float sx=100*(float)Math.Cos(angle), sy=58*(float)Math.Sin(angle);
            using(SolidBrush bloom=new SolidBrush(A(starColor,.12f+.09f*pulse))) g.FillEllipse(bloom,sx-10,sy-10,20,20);
            Star(g,sx,sy,4.6f+1.4f*pulse,A(starColor,.80f+.20f*pulse));
            g.Restore(comet);
            float other=moving?Pulse(t,580,2250):.65f;
            Star(g,-81,-52,2.8f+2f*other,A(orbit,.28f+.55f*other));
            Star(g,74,62,2.4f+1.8f*(1-other),A(orbit,.25f+.55f*(1-other)));

            Color ink=C(dark?0xE4EEFF:0x243E66), quiet=C(dark?0xA6B9D6:0x607FA5);
            TextAt(g,"懒月工作台",117+(1-title)*11,27,FontStyle.Bold,A(ink,.12f+.88f*title));
            TextAt(g,"L A N Y U E   W O R K B E N C H",144+(1-tagline)*7,10f,FontStyle.Regular,A(quiet,tagline));
            if (!Failed)
            {
                using(SolidBrush rail=new SolidBrush(A(orbit,.21f))) g.FillRectangle(rail,-24,169,48,2.4f);
                float offset=moving ? -15+30*Pulse(t,0,1180):0;
                using(SolidBrush dot=new SolidBrush(C(dark?0x9FC3FF:0x447EE4))) g.FillRectangle(dot,offset-7,168.5f,14,3.4f);
                TextAt(g,phase,190,12,FontStyle.Regular,quiet);
            }
            else
            {
                Color error=C(dark?0xFFB6AE:0xA53333);
                TextAt(g,phase,174,15,FontStyle.Bold,error);
                using(Font f=new Font("Microsoft YaHei UI",12,FontStyle.Regular,GraphicsUnit.Pixel))
                using(SolidBrush b=new SolidBrush(ink))
                using(StringFormat sf=new StringFormat{Alignment=StringAlignment.Center,LineAlignment=StringAlignment.Near})
                    g.DrawString(failure,f,b,new RectangleF(-154,190,308,110),sf);
            }
            if (fade>0)
            {
                g.ResetTransform();
                using(LinearGradientBrush dissolve=new LinearGradientBrush(ClientRectangle,A(top,fade),A(bottom,fade),LinearGradientMode.ForwardDiagonal))
                {
                    dissolve.InterpolationColors=new ColorBlend{Colors=new Color[]{A(top,fade),A(mid,fade),A(bottom,fade)},Positions=new float[]{0,.52f,1}};
                    g.FillRectangle(dissolve,ClientRectangle);
                }
            }
        }
    }

    internal static class Program
    {
        [DllImport("user32.dll", SetLastError = true)]
        private static extern bool SetProcessDpiAwarenessContext(IntPtr dpiContext);

        [STAThread]
        private static void Main()
        {
            // Manifest requests PerMonitorV2. Apply the same context before any
            // window or message box exists as a runtime guard against bitmap DPI
            // virtualisation (which made the former unscaled window look fuzzy).
            try { SetProcessDpiAwarenessContext(new IntPtr(-4)); }
            catch { }
            bool first = false;
            using (Mutex mutex = new Mutex(true, "Local\\LanyueWorkbenchDesktopRealOnly", out first))
            {
                if (!first)
                {
                    MessageBox.Show("懒月工作台已在运行。", "懒月工作台", MessageBoxButtons.OK, MessageBoxIcon.Information);
                    return;
                }
                Application.EnableVisualStyles();
                Application.SetCompatibleTextRenderingDefault(false);
                Application.Run(new WorkbenchForm());
                GC.KeepAlive(mutex);
            }
        }
    }
}

