# Rebuild the native Windows shell using the .NET Framework C# compiler already on Windows.
# The bundled WebView2 assemblies and loader remain in desktop\bin beside the executable.
$ErrorActionPreference = 'Stop'
$bin = Join-Path $PSScriptRoot 'bin'
$csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path -LiteralPath $csc)) { throw '未找到 Windows 自带的 x64 C# 编译器。' }
foreach ($name in @('Microsoft.Web.WebView2.Core.dll','Microsoft.Web.WebView2.WinForms.dll','WebView2Loader.dll')) {
    if (-not (Test-Path -LiteralPath (Join-Path $bin $name))) { throw "缺少桌面运行组件：$name" }
}
& $csc /nologo /target:winexe /optimize+ /platform:x64 /win32icon:"$PSScriptRoot\Lanyue.ico" /out:"$bin\LanyueWorkbench.exe" `
    /win32manifest:"$(Join-Path $PSScriptRoot 'app.manifest')" `
    /reference:System.dll /reference:System.Drawing.dll /reference:System.Windows.Forms.dll `
    /reference:"$bin\Microsoft.Web.WebView2.Core.dll" /reference:"$bin\Microsoft.Web.WebView2.WinForms.dll" `
    (Join-Path $PSScriptRoot 'LanyueDesktop.cs')
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host "已构建：$bin\LanyueWorkbench.exe"

