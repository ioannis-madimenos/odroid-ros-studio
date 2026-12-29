# Installs ODROID ROS Studio from this folder on Windows 10 or 11 (easier: the setup.exe on the release page):
#   * a private Python environment (.venv) with everything it needs
#   * an entry in the Start menu ("ODROID ROS Studio")
#
#   powershell -ExecutionPolicy Bypass -File install.ps1               install / update
#   powershell -ExecutionPolicy Bypass -File install.ps1 -NoDesktop    skip the window (about 400 MB); the app then opens in your browser
#   powershell -ExecutionPolicy Bypass -File install.ps1 -Uninstall    remove the menu entry (your files and settings stay)
param([switch]$NoDesktop, [switch]$Uninstall)
$ErrorActionPreference = "Stop"
$App = $PSScriptRoot
$Link = Join-Path ([Environment]::GetFolderPath("Programs")) "ODROID ROS Studio (source).lnk"

if ($Uninstall) {
  if (Test-Path $Link) { Remove-Item $Link }
  Write-Host "Removed the menu entry."
  Write-Host "Saved robots and programs are in $env:APPDATA\odroid-ros-studio (delete it to forget them)."
  exit 0
}

function Run($exe) { & $exe @args; if ($LASTEXITCODE -ne 0) { throw "$exe $args failed ($LASTEXITCODE)" } }

$Py = "$App\.venv\Scripts\python.exe"
Write-Host "==> Preparing the Python environment (.venv)"
# not the one from the Microsoft Store: Windows hides the files its programs write, and "python" without Python is only a link to the Store
$new = "import sys; sys.exit(sys.version_info < (3, 10) or 'WindowsApps' in sys.base_prefix)"
$works = $false
if (Test-Path $Py) { & $Py -c $new; $works = $LASTEXITCODE -eq 0 }
if (-not $works) {
  if ((Get-Command py -ErrorAction SilentlyContinue) -and $(py -3 -c $new; $LASTEXITCODE -eq 0)) { Run py -3 -m venv --clear "$App\.venv" }
  elseif ((Get-Command python -ErrorAction SilentlyContinue) -and $(python -c $new; $LASTEXITCODE -eq 0)) { Run python -m venv --clear "$App\.venv" }
  else { Write-Host "Python 3.10 or newer is required (not the one from the Microsoft Store): https://www.python.org/downloads/ or  winget install Python.Python.3.13"; exit 1 }
}
Run $Py -m pip install --quiet --disable-pip-version-check -r "$App\requirements.txt"
$window = -not $NoDesktop
if ($window) {
  Write-Host "==> Installing the desktop window (Qt WebEngine, one-time download)"
  & $Py -m pip install --quiet --disable-pip-version-check -r "$App\requirements-desktop.txt"
  if ($LASTEXITCODE -ne 0) { $window = $false; Write-Host "    Could not install it; the app will open in your web browser instead." }
}

Write-Host "==> Adding the menu entry"
try {
  $s = (New-Object -ComObject WScript.Shell).CreateShortcut($Link)
  # in the browser it keeps its console window: closing that ends the app
  $s.TargetPath = if ($window) { "$App\.venv\Scripts\pythonw.exe" } else { $Py }
  $s.Arguments = "-X utf8 `"$App\studio.py`"" + $(if ($window) { "" } else { " --browser" })
  $s.WorkingDirectory = $env:USERPROFILE
  $s.IconLocation = "$App\static\icons\odroid-ros-studio.ico,0"
  $s.Description = "Program your robot with building blocks"
  $s.Save()
} catch {      # it can't write every alphabet
  Write-Host "Could not add the menu entry ($($_.Exception.Message)). Start the app with $App\run.bat"
  exit 1
}

Write-Host ""
Write-Host "Done. Start it from the Start menu: ODROID ROS Studio (source)"
