# Pi Dock: update this PC's helper to the latest version from GitHub.
# Run it from the pi-dock folder (the one with the "windows" folder in it):
#   powershell -ExecutionPolicy Bypass -File windows\update.ps1
# Your settings (token, name, extension config) are kept.
$ErrorActionPreference = 'Stop'
$Repo = 'justdos1008/pi-dock'

$Root = if ($PSScriptRoot) { Split-Path $PSScriptRoot } else { (Get-Location).Path }
if (-not (Test-Path (Join-Path $Root 'windows\dock_helper_win.py'))) {
  Write-Host "Run this from your pi-dock folder (the one with the 'windows' folder in it)." -ForegroundColor Red
  exit 1
}

Write-Host 'Downloading the latest version...' -ForegroundColor Cyan
$Tmp = Join-Path $env:TEMP ('pi-dock-update-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $Tmp | Out-Null
$Zip = Join-Path $Tmp 'pi-dock.zip'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
Invoke-WebRequest -UseBasicParsing "https://github.com/$Repo/archive/refs/heads/main.zip" -OutFile $Zip
Expand-Archive -Path $Zip -DestinationPath $Tmp
$New = Get-ChildItem $Tmp -Directory | Select-Object -First 1

# Copy over the old files. extension\config.js isn't in the download, so it stays.
Copy-Item -Path (Join-Path $New.FullName '*') -Destination $Root -Recurse -Force
Remove-Item -Recurse -Force $Tmp

Write-Host 'Restarting the helper...' -ForegroundColor Cyan
Get-CimInstance Win32_Process -Filter "Name LIKE 'python%'" |
  Where-Object { $_.CommandLine -like '*dock_helper_win.py*' } |
  ForEach-Object { Invoke-CimMethod -InputObject $_ -MethodName Terminate | Out-Null }
Start-Sleep -Milliseconds 500
$Link = Join-Path ([Environment]::GetFolderPath('Startup')) 'Pi Dock.lnk'
if (Test-Path $Link) {
  Start-Process $Link
} else {
  Write-Host 'No startup shortcut found. Run windows\install.ps1 once.' -ForegroundColor Yellow
  exit 1
}
Write-Host 'Done. If the extension changed, click its reload button in opera://extensions and chrome://extensions.' -ForegroundColor Green
