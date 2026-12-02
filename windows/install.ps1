# Pi Dock installer for Windows (full mode: apps + browser tabs).
# Run from the repo folder in PowerShell:
#   powershell -ExecutionPolicy Bypass -File windows\install.ps1
#
#   1. Starts the PC helper now and at every sign-in
#   2. Prepares the Opera/Chrome extension (you add it to the browser once)
#   3. Copies the dock to the Pi and adds this PC to it

$ErrorActionPreference = 'Stop'
$OutputEncoding = New-Object System.Text.UTF8Encoding $false   # send plain UTF-8 to ssh
$Here = $PSScriptRoot
$Root = Split-Path $Here -Parent
$Helper = Join-Path $Here 'dock_helper_win.py'
$ExtDir = Join-Path $Here 'extension'

function Say($text) { Write-Host ''; Write-Host $text -ForegroundColor Cyan }

Say '1/4  Checking Python'
try { $Py = (& python -c "import sys; print(sys.executable)").Trim() } catch { $Py = $null }
if (-not $Py -or -not (Test-Path $Py)) {
  Write-Host 'Python 3 was not found. Install it from python.org (tick "Add python.exe to PATH"), then run this again.'
  exit 1
}
$PyW = Join-Path (Split-Path $Py) 'pythonw.exe'
if (-not (Test-Path $PyW)) { $PyW = $Py }
Write-Host "Using $Py"

Say '2/4  Setting up this PC'
$Name = Read-Host 'Name for this PC on the dock [PC]'
if (-not $Name) { $Name = 'PC' }
$Cfg = (& $Py $Helper --print-config) | ConvertFrom-Json
$ConfigPath = Join-Path $env:APPDATA 'pi-dock\config.json'
$Full = Get-Content $ConfigPath -Raw | ConvertFrom-Json
$Full | Add-Member -NotePropertyName name -NotePropertyValue $Name -Force
$Full | ConvertTo-Json | Set-Content $ConfigPath -Encoding UTF8

# The extension's settings: the helper's port and the extension's own token
"export const PORT = $($Cfg.port);`nexport const TOKEN = '$($Cfg.ext_token)';`n" |
  Set-Content (Join-Path $ExtDir 'config.js') -Encoding ASCII

# Start the helper now and at every sign-in (pythonw = no console window)
Get-CimInstance Win32_Process -Filter "Name LIKE 'python%'" |
  Where-Object { $_.CommandLine -like '*dock_helper_win.py*' } |
  ForEach-Object { Invoke-CimMethod -InputObject $_ -MethodName Terminate | Out-Null }
$Startup = [Environment]::GetFolderPath('Startup')
$Shell = New-Object -ComObject WScript.Shell
$Link = $Shell.CreateShortcut((Join-Path $Startup 'Pi Dock.lnk'))
$Link.TargetPath = $PyW
$Link.Arguments = "`"$Helper`""
$Link.WorkingDirectory = $Here
$Link.Save()
Start-Process -FilePath $PyW -ArgumentList "`"$Helper`"" -WorkingDirectory $Here
Write-Host 'If Windows asks whether Python may use the network, tick Private networks and click Allow.'

$ok = $false
for ($i = 0; $i -lt 15; $i++) {
  try { Invoke-RestMethod "http://127.0.0.1:$($Cfg.port)/api/ping?t=$($Cfg.token)" | Out-Null; $ok = $true; break }
  catch { Start-Sleep -Seconds 1 }
}
if (-not $ok) { Write-Host "The helper didn't start. Log: $env:APPDATA\pi-dock\pi-dock.log"; exit 1 }
Write-Host "Helper is running on port $($Cfg.port)."

$NetProfile = Get-NetConnectionProfile | Where-Object { $_.IPv4Connectivity -ne 'Disconnected' } | Select-Object -First 1
if ($NetProfile -and $NetProfile.NetworkCategory -eq 'Public') {
  Write-Host "Your network '$($NetProfile.Name)' is set to Public, which blocks the Pi from reaching this PC." -ForegroundColor Yellow
  Write-Host 'Fix: Settings > Network & internet > Wi-Fi (or Ethernet) > your network > Network profile type: Private.' -ForegroundColor Yellow
}

Say '3/4  Setting up the Pi'
$Target = Join-Path $Root '.pi-target'
$PiDefault = if (Test-Path $Target) { (Get-Content $Target -Raw).Trim() } else { 'pi@raspberrypi.local' }
$Pi = Read-Host "Pi login, as user@address [$PiDefault]"
if (-not $Pi) { $Pi = $PiDefault }
Set-Content $Target $Pi

$Ip = (Get-NetIPConfiguration | Where-Object { $_.IPv4DefaultGateway -and $_.NetAdapter.Status -eq 'Up' } |
  Select-Object -First 1).IPv4Address.IPAddress
$Urls = @("http://$($env:COMPUTERNAME.ToLower()).local:$($Cfg.port)")
if ($Ip) { $Urls += "http://$($Ip):$($Cfg.port)" }
$Entry = @{ name = $Name; token = $Cfg.token; urls = $Urls } | ConvertTo-Json -Compress

Write-Host 'Copying the dock to the Pi (enter your Pi password when asked)...'
# A small batch file pipes the tar stream untouched; PowerShell's own pipe would not
$Copy = Join-Path $env:TEMP 'pi-dock-copy.cmd'
Set-Content $Copy "@tar -C `"$Root\pi`" --exclude www/config.js -cf - . | ssh $Pi `"mkdir -p ~/pi-dock && tar -C ~/pi-dock -xf -`"" -Encoding ASCII
& cmd /c $Copy
if ($LASTEXITCODE -ne 0) { Write-Host 'Copying to the Pi failed. Is the Pi on, and is the address right?'; exit 1 }
Write-Host "Adding $Name to the dock..."
$Entry | ssh $Pi 'python3 ~/pi-dock/merge-config.py'
ssh $Pi 'test -f ~/.config/autostart/pi-dock.desktop'
$FirstSetup = $LASTEXITCODE -ne 0
if ($FirstSetup) {
  Write-Host 'Running first-time Pi setup (enter your Pi password again if asked)...'
  ssh -t $Pi 'bash ~/pi-dock/setup-pi.sh'
} else {
  Write-Host 'Restarting the dock...'
  ssh $Pi 'bash ~/pi-dock/restart-dock.sh'
}

Say '4/4  Add the extension to your browsers (once per browser)'
Write-Host 'In Opera:  go to opera://extensions   In Chrome:  go to chrome://extensions'
Write-Host '  1. Turn on Developer mode (top right).'
Write-Host '  2. Click "Load unpacked" and choose this folder:'
Write-Host "       $ExtDir" -ForegroundColor Green
Write-Host '  3. Your tabs appear on the dock within a few seconds.'
Write-Host ''
Write-Host "Done. $Name is on the dock with apps and tabs." -ForegroundColor Green
if ($FirstSetup) {
  Write-Host "Restart the Pi to start the dock:   ssh -t $Pi 'sudo reboot'" -ForegroundColor Yellow
}
