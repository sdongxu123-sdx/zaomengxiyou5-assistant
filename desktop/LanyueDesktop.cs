using System;
using System.Diagnostics;
using System.Drawing;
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
[assembly: System.Reflection.AssemblyVersion("1.2.0.0")]
[assembly: System.Reflection.AssemblyFileVersion("1.2.0.0")]
[assembly: System.Reflection.AssemblyInformationalVersion("1.2")]

namespace LanyueDesktop
{
    internal sealed class WorkbenchForm : Form
    {
        [DllImport("user32.dll")]
        private static extern uint GetDpiForSystem();

        private readonly WebView2 browser = new WebView2();
        private readonly Label loading = new Label();
        private readonly System.Windows.Forms.Timer watchdog = new System.Windows.Forms.Timer();
        private Process backend;
        private string baseUrl;
        private bool closingConfirmed;
        private string updateRoot, updateData;

        public WorkbenchForm()
        {
            Text = "懒月工作台 v1.2"; Icon = System.Drawing.Icon.ExtractAssociatedIcon(Application.ExecutablePath);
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
            loading.Text = "懒月工作台\r\n\r\n正在启动内置引擎…";
            loading.TextAlign = ContentAlignment.MiddleCenter;
            loading.ForeColor = Color.FromArgb(37, 91, 180);
            loading.BackColor = Color.FromArgb(244, 248, 255);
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
                browser.CoreWebView2.Navigate(baseUrl);
                loading.Visible = false;
                browser.Visible = true;
                browser.BringToFront();
            }
            catch (Exception ex)
            {
                loading.Text = "懒月工作台未能启动\r\n\r\n" + ex.Message;
                loading.ForeColor = Color.FromArgb(170, 45, 45);
            }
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
            if (backend != null && backend.HasExited && baseUrl != null && loading.Visible)
            {
                loading.Text = "内置引擎已退出，应用未重试。\r\n请重新打开懒月工作台；错误日志位于 data\\desktop\\engine.log。";
            }
        }

        private void OnClosing(object sender, FormClosingEventArgs e)
        {
            if (!closingConfirmed && e.CloseReason == CloseReason.UserClosing)
            {
                DialogResult answer = MessageBox.Show(this, "关闭懒月工作台将同时结束内置引擎。\r\n正在执行的任务不会被重试或回滚，是否关闭？", "退出懒月工作台", MessageBoxButtons.YesNo, MessageBoxIcon.Question, MessageBoxDefaultButton.Button2);
                if (answer != DialogResult.Yes)
                {
                    e.Cancel = true;
                    return;
                }
                closingConfirmed = true;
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

