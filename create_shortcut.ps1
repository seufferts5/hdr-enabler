# Creates a Desktop shortcut for HDR Enabler that can be pinned to the taskbar.

$appDir   = Split-Path -Parent $MyInvocation.MyCommand.Definition
$iconPath = Join-Path $appDir "icon.ico"
$script   = Join-Path $appDir "hdr_enabler.py"

# Find pythonw (no console window) or fall back to python (PS 5.1 compatible)
$pythonwCmd = Get-Command pythonw -ErrorAction SilentlyContinue
if ($pythonwCmd) {
    $pythonw = $pythonwCmd.Source
} else {
    $pythonCmd = Get-Command python -ErrorAction SilentlyContinue
    if ($pythonCmd) {
        $pythonw = $pythonCmd.Source
    } else {
        Write-Host "ERROR: Python not found in PATH."
        exit 1
    }
}

$desktop = [System.Environment]::GetFolderPath("Desktop")
$lnkPath = Join-Path $desktop "HDR Enabler.lnk"

$shell    = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($lnkPath)
$shortcut.TargetPath       = $pythonw
$shortcut.Arguments        = "`"$script`""
$shortcut.WorkingDirectory = $appDir
$shortcut.Description      = "HDR Enabler - auto-enables HDR for games"
if (Test-Path $iconPath) {
    $shortcut.IconLocation = $iconPath
}
$shortcut.Save()

Write-Host "Shortcut created: $lnkPath"
