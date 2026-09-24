# Creates a "Toolshed" shortcut on your Desktop that opens the launcher with
# no console window. Run via "Install Desktop Shortcut.bat" (double-click),
# or from the launcher's Setup tutorial.
$ErrorActionPreference = 'Stop'
$Root     = Split-Path -Parent $PSScriptRoot
$Launcher = Join-Path $PSScriptRoot 'toolshed_launcher.pyw'
$Icon     = Join-Path $PSScriptRoot 'toolshed.ico'

function Find-PythonW {
    foreach ($name in 'pythonw.exe', 'pyw.exe') {
        $cmd = Get-Command $name -ErrorAction SilentlyContinue
        # skip the Microsoft Store "install Python" stubs
        if ($cmd -and $cmd.Source -notmatch '\\WindowsApps\\') { return $cmd.Source }
    }
    $found = Get-ChildItem "$env:LOCALAPPDATA\Programs\Python\Python3*\pythonw.exe", "$env:ProgramFiles\Python3*\pythonw.exe" `
             -ErrorAction SilentlyContinue | Sort-Object FullName -Descending | Select-Object -First 1
    if ($found) { return $found.FullName }
    return $null
}

$PyW = Find-PythonW
if (-not $PyW) {
    Write-Host 'Python 3 was not found. Install Python 3.10+ from python.org (tick "Add python.exe to PATH"), then run this again.' -ForegroundColor Red
    exit 1
}

$Console = if ($PyW -match 'pyw\.exe$') { $PyW -replace 'pyw\.exe$', 'py.exe' } else { $PyW -replace 'pythonw\.exe$', 'python.exe' }
& $Console -c "import tkinter" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host 'Python was found but tkinter is missing. Re-run the Python installer and keep "tcl/tk and IDLE" ticked.' -ForegroundColor Red
    exit 1
}

$Desktop = [Environment]::GetFolderPath('Desktop')
$Link    = Join-Path $Desktop 'Toolshed.lnk'
$shell   = New-Object -ComObject WScript.Shell
$sc      = $shell.CreateShortcut($Link)
$sc.TargetPath       = $PyW
$sc.Arguments        = "`"$Launcher`""
$sc.WorkingDirectory = $Root
$sc.IconLocation     = "$Icon,0"
$sc.Description      = 'Toolshed - skill launcher and deployment dashboard'
$sc.Save()
Write-Host "Created $Link" -ForegroundColor Green
Write-Host "Launcher: $Launcher"
Write-Host "Python:   $PyW"
