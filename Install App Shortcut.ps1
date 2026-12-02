$appDir = $PSScriptRoot
$pyw = "C:\Users\Smart-tech\AppData\Local\Programs\Python\Python312\pythonw.exe"
if (-not (Test-Path $pyw)) { $pyw = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source }
$ico = Join-Path $appDir "app.ico"
$script = Join-Path $appDir "laptop_control.py"

$wsh = New-Object -ComObject WScript.Shell
$targets = @(
  (Join-Path ([Environment]::GetFolderPath("Desktop")) "AI Laptop Control.lnk"),
  (Join-Path ([Environment]::GetFolderPath("Programs")) "AI Laptop Control.lnk")
)

foreach ($lnkPath in $targets) {
  $s = $wsh.CreateShortcut($lnkPath)
  $s.TargetPath = $pyw
  $s.Arguments = "`"$script`""
  $s.WorkingDirectory = $appDir
  if (Test-Path $ico) { $s.IconLocation = $ico }
  $s.Description = "AI Laptop Control (Hand Gesture Tray App)"
  $s.Save()
  Write-Host "Created shortcut: $lnkPath"
}

$startupDir = Join-Path ([Environment]::GetFolderPath("Startup")) "AI-Laptop-Control.vbs"
Copy-Item (Join-Path $appDir "Launch Laptop Control.vbs") $startupDir -Force
Write-Host "Enabled Startup: $startupDir"
