$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$render = Join-Path $root 'tmp\pdfs'
$pdf = Join-Path $root 'output\pdf'
New-Item -ItemType Directory -Force -Path $render,$pdf | Out-Null
$chrome = Join-Path $env:ProgramFiles 'Google\Chrome\Application\chrome.exe'
if (-not (Test-Path -LiteralPath $chrome)) {
    $chrome = Join-Path ([System.Environment]::GetFolderPath('ProgramFilesX86')) 'Microsoft\Edge\Application\msedge.exe'
}
$html = Join-Path $PSScriptRoot 'reports\model_report.html'
$target = Join-Path $pdf 'ashare60-report.pdf'
$profile = Join-Path $render 'print-profile'
$uri = ([uri]$html).AbsoluteUri
$arguments = @('--headless','--disable-gpu','--disable-background-networking','--disable-sync','--no-first-run','--no-default-browser-check','--no-pdf-header-footer',("--user-data-dir=""$profile"""),("--print-to-pdf=""$target"""),$uri)
$p = Start-Process -FilePath $chrome -ArgumentList $arguments -PassThru -WindowStyle Hidden
if (-not $p.WaitForExit(45000)) { throw 'PDF creation timed out' }
if (($p.ExitCode -ne 0) -or (-not (Test-Path -LiteralPath $target))) {throw 'Failed to create PDF'}
Get-Item -LiteralPath $target | Select-Object FullName,LastWriteTime,Length
