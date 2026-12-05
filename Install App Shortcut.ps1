$appDir = $PSScriptRoot
$pyw = "C:\Users\Smart-tech\AppData\Local\Programs\Python\Python312\pythonw.exe"
if (-not (Test-Path $pyw)) { $pyw = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source }
$ico = Join-Path $appDir "app.ico"
$script = Join-Path $appDir "laptop_control.py"

$wsh = New-Object -ComObject WScript.Shell
$desktopLnk = Join-Path ([Environment]::GetFolderPath("Desktop")) "Magic Hand.lnk"
$progLnk = Join-Path ([Environment]::GetFolderPath("Programs")) "Magic Hand.lnk"
$oldDesktop = Join-Path ([Environment]::GetFolderPath("Desktop")) "AI Laptop Control.lnk"
$oldProg = Join-Path ([Environment]::GetFolderPath("Programs")) "AI Laptop Control.lnk"
$oldStartup = Join-Path ([Environment]::GetFolderPath("Startup")) "AI-Laptop-Control.vbs"
Remove-Item $oldDesktop, $oldProg, $oldStartup -Force -ErrorAction SilentlyContinue

$targets = @($desktopLnk, $progLnk)

foreach ($lnkPath in $targets) {
  $s = $wsh.CreateShortcut($lnkPath)
  $s.TargetPath = $pyw
  $s.Arguments = "`"$script`""
  $s.WorkingDirectory = $appDir
  if (Test-Path $ico) { $s.IconLocation = $ico }
  $s.Description = "Magic Hand (Hand Gesture Laptop Control)"
  $s.Save()
  Write-Host "Created shortcut: $lnkPath"
}

$startupDir = Join-Path ([Environment]::GetFolderPath("Startup")) "Magic-Hand.vbs"
$vbs = (Get-Content (Join-Path $appDir "Launch Laptop Control.vbs") -Raw).Replace('laptop_control.py"""', 'laptop_control.py"" --tray"')
[System.IO.File]::WriteAllText($startupDir, $vbs, [System.Text.Encoding]::ASCII)
Write-Host "Enabled Startup: $startupDir"
