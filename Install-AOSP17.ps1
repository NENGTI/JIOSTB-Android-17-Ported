# Android 17 for the Jio JHSC200 / JHSD200. Usage: .\Install-AOSP17.ps1 [run|update|check|tests|rollback] [--box 192.168.x.y]
# "python3" on Windows is often only a Microsoft Store shortcut, so each candidate is tried for real.
$ErrorActionPreference = 'Stop'
$py = $null
foreach ($c in @(@('py', '-3'), @('python'), @('python3'))) {
    if (-not (Get-Command $c[0] -ErrorAction SilentlyContinue)) { continue }
    $extra = @($c | Select-Object -Skip 1)
    try { $v = & $c[0] @extra -c 'import sys; print(sys.version_info >= (3, 8))' } catch { $v = '' }
    if ("$v".Trim() -eq 'True') { $py = $c; break }
}
if (-not $py) { Write-Host '[!] Python 3.8 or newer is needed: https://www.python.org/downloads/'; exit 1 }
$extra = @($py | Select-Object -Skip 1)
& $py[0] @extra (Join-Path $PSScriptRoot 'install.py') @args
exit $LASTEXITCODE
