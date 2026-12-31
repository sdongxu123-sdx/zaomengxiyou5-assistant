"""Static packaging checks for the native Windows desktop entry.

These tests do not open a window or contact the game. The runtime smoke test is
performed separately against the disposable workbench data directory.
"""
from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class DesktopShellPackagingTests(unittest.TestCase):
    def setUp(self):
        self.bin = ROOT / "desktop" / "bin"
        self.source = (ROOT / "desktop" / "LanyueDesktop.cs").read_text(encoding="utf-8")

    def test_native_executable_and_private_webview_are_present(self):
        binary = self.bin / "LanyueWorkbench.exe"
        self.assertTrue(binary.is_file(), "native launcher has not been built")
        self.assertEqual(binary.read_bytes()[:2], b"MZ")
        self.assertGreater(binary.stat().st_size, 10000)
        for name in ("Microsoft.Web.WebView2.Core.dll",
                     "Microsoft.Web.WebView2.WinForms.dll", "WebView2Loader.dll"):
            self.assertGreater((self.bin / name).stat().st_size, 10000, name)
        self.assertFalse((self.bin / "懒月工作台.exe").exists(), "obsolete Unicode launcher name")

    def test_official_bat_prefers_native_shell_not_browser(self):
        raw = (ROOT / "启动懒月工作台.bat").read_bytes()
        # cmd.exe may parse literal Chinese in a UTF-8 batch file as CP936. Keep
        # the command path ASCII; the visible native window title remains Chinese.
        raw.decode("ascii")
        bat = raw.decode("ascii")
        native = 'if exist "%~dp0desktop\\bin\\LanyueWorkbench.exe"'
        fallback = 'set "PYW=%~dp0runtime\\python\\pythonw.exe"'
        self.assertIn(native, bat)
        self.assertLess(bat.index(native), bat.index(fallback))
        self.assertIn('start "" "%~dp0desktop\\bin\\LanyueWorkbench.exe"', bat)
        self.assertNotIn("msedge", bat.lower())

    def test_shell_owns_a_real_webview_and_bundled_python_child(self):
        for token in (
            "using Microsoft.Web.WebView2.Core;",
            "using Microsoft.Web.WebView2.WinForms;",
            "new WebView2()",
            "CoreWebView2Environment.CreateAsync",
            "EnsureCoreWebView2Async",
            "window.__LANYUE_DESKTOP__ = true",
            'EnvironmentVariables["LANYUE_DESKTOP"] = "1"',
            'Path.Combine(root, "runtime", "python", "pythonw.exe")',
            'Path.Combine(root, "run.py")',
            '"-X utf8 -u \\""',
            '" --no-browser --port "',
            "info.UseShellExecute = false;",
            "info.CreateNoWindow = true;",
            "StandardOutputEncoding = Encoding.UTF8",
            "Application.EnableVisualStyles();",
        ):
            self.assertIn(token, self.source)
        self.assertLess(self.source.index('Path.Combine(root, "runtime", "python", "pythonw.exe")'),
                        self.source.index('Environment.GetEnvironmentVariable("LANYUE_PYTHONW")'))
        # A source checkout doesn't contain the distributable interpreter.
        # Verify the actual package in release audits, or a local runtime if present.
        import os,zipfile
        archive=os.getenv('LANYUE_TEST_PORTABLE_ARCHIVE')
        if archive:
            with zipfile.ZipFile(archive) as package:
                self.assertTrue({'runtime/python/pythonw.exe','runtime/python/python312.dll','desktop/bin/LanyueWorkbench.exe'} <= set(package.namelist()))
        elif (ROOT / 'runtime').is_dir():
            self.assertTrue((ROOT / 'runtime/python/pythonw.exe').is_file())
            self.assertTrue((ROOT / 'runtime/python/python312.dll').is_file())

    def test_navigation_and_process_tree_cleanup_are_bounded(self):
        for token in (
            "browser.CoreWebView2.NavigationStarting += OnNavigationStarting;",
            "browser.CoreWebView2.NewWindowRequested += OnNewWindowRequested;",
            "if (baseUrl == null || !e.Uri.StartsWith(baseUrl, StringComparison.OrdinalIgnoreCase)) e.Cancel = true;",
            "e.Handled = true;",
            "CloseReason.UserClosing",
            "AskClose();",
            "closePending=true;",
            "e.Cancel=true;",
            "taskkill",
            "killer.WaitForExit(3000)",
            "Local\\\\LanyueWorkbenchDesktopRealOnly",
        ):
            self.assertIn(token, self.source)
        self.assertNotIn("UseShellExecute = true", self.source)
        self.assertNotIn("HttpListener", self.source)

    def test_desktop_shell_loads_the_local_showcase_without_a_remote_dependency(self):
        html = (ROOT / "lanyue" / "static" / "index.html").read_text(encoding="utf-8")
        css = (ROOT / "lanyue" / "static" / "studio.css").read_text(encoding="utf-8")
        js = (ROOT / "lanyue" / "static" / "studio.js").read_text(encoding="utf-8")
        self.assertIn('href="/studio.css"', html)
        self.assertIn('src="/studio.js"', html)
        self.assertIn('id="lxApp"', html)
        self.assertIn(".lx-sidebar", css)
        self.assertNotIn("https://", html)
        self.assertNotIn('虚拟示例昵称', html, "the bottom account label must come from saved sessions, not a hard-coded persona")
        for marker in ('今日任务', '周常副本', '角色养成', '游戏与配置', '任务管理', '运行记录', '逐关扫荡清单', '背包与仓库'):
            self.assertIn(marker, js)
        # The native shell serves the same-origin local workbench API.  Only
        # the local API is used; there is still no browser
        # storage, socket or other network primitive in the page.
        self.assertEqual(1, js.count('fetch('))
        for forbidden in ('http://', 'https://', 'XMLHttpRequest', 'WebSocket', 'sendBeacon', 'localStorage'):
            self.assertNotIn(forbidden, js, "the local showcase must not acquire a remote or persistent sample path")
        self.assertIn("credentials: 'same-origin'", js)
        # The marker is injected only by the native shell C# source, not by an unrestricted query parameter.
        self.assertIn("AddScriptToExecuteOnDocumentCreatedAsync(\"window.__LANYUE_DESKTOP__ = true;", self.source)

    def test_native_shell_is_per_monitor_dpi_aware_for_crisp_webview_text(self):
        manifest = (ROOT / "desktop" / "app.manifest").read_text(encoding="utf-8")
        for token in ("PerMonitorV2", "true/pm", "asInvoker", "WindowsSettings"):
            self.assertIn(token, manifest)
        self.assertIn("SetProcessDpiAwarenessContext(new IntPtr(-4))", self.source)
        self.assertIn("GetDpiForSystem()", self.source)
        self.assertIn("referenceWindowWidthRatio = 0.841F", self.source)
        self.assertIn("referenceWindowHeightRatio = 0.906F", self.source)
        self.assertIn("targetOuterWidth - frameWidth", self.source)
        self.assertIn("targetOuterHeight - frameHeight", self.source)
        self.assertIn("Screen.PrimaryScreen.WorkingArea", self.source)
        self.assertIn("Math.Min(ClientSize.Width, maxClientWidth)", self.source)
        self.assertIn("browser.ZoomFactor = 1.0;", self.source)
        self.assertLess(self.source.index("SetProcessDpiAwarenessContext(new IntPtr(-4))"),
                        self.source.index("Application.Run(new WorkbenchForm())"))
        build = (ROOT / "desktop" / "build.ps1").read_text(encoding="utf-8")
        self.assertIn("/win32manifest:", build)
        binary_text = (self.bin / "LanyueWorkbench.exe").read_bytes().decode("utf-8", "ignore")
        self.assertIn("PerMonitorV2", binary_text)


if __name__ == "__main__":
    unittest.main()
