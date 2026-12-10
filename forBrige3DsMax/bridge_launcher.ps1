# Runtime discovery for bridge.cmd. Standard output contains only the selected
# executable path. Never execute or retry a real bridge request in this file.
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$candidates = New-Object 'System.Collections.Generic.List[string]'

function Add-MaxRuntime([string] $installPath) {
    if ($installPath) { $candidates.Add((Join-Path $installPath 'Python\python.exe')) }
}

function Test-Runtime([string] $executable, [string[]] $prefix = @()) {
    if (-not (Test-Path -LiteralPath $executable -PathType Leaf)) { return $null }
    try {
        $probe = 'import sys, pathlib, json; assert sys.version_info >= (3, 8); print(json.dumps(sys.executable))'
        $lines = @(& $executable @prefix -I -c $probe 2>$null)
        if ($LASTEXITCODE -eq 0 -and $lines.Count -eq 1) {
            $path = [string] ($lines[0] | ConvertFrom-Json)
            if (Test-Path -LiteralPath $path -PathType Leaf) { return $path }
        }
    } catch { }
    return $null
}

if ($env:BENCGN_BRIDGE_PYTHON) {
    $selected = Test-Runtime $env:BENCGN_BRIDGE_PYTHON
    if (-not $selected) {
        [Console]::Error.WriteLine('BENCGN_BRIDGE_PYTHON must point to a working Python 3.8+ executable.')
        exit 1
    }
    Write-Output $selected
    exit 0
}

# A running Max can be installed anywhere, including a drive other than C:.
foreach ($process in @(Get-Process -Name '3dsmax' -ErrorAction SilentlyContinue)) {
    try {
        if ($process.Path) { Add-MaxRuntime (Split-Path -Parent $process.Path) }
    } catch { }
}

# Installed Max locations are available even when Max is not running.
foreach ($registryRoot in @('HKLM:\SOFTWARE\Autodesk\3dsMax', 'HKCU:\SOFTWARE\Autodesk\3dsMax')) {
    foreach ($key in @(Get-ChildItem -LiteralPath $registryRoot -ErrorAction SilentlyContinue | Sort-Object PSChildName -Descending)) {
        $info = Get-ItemProperty -LiteralPath $key.PSPath -ErrorAction SilentlyContinue
        if ($info) {
            foreach ($property in @('Installdir', 'InstallPath')) { Add-MaxRuntime ([string] $info.$property) }
        }
    }
}
if ($env:ProgramFiles) {
    $autodesk = Join-Path $env:ProgramFiles 'Autodesk'
    foreach ($folder in @(Get-ChildItem -LiteralPath $autodesk -Directory -Filter '3ds Max *' -ErrorAction SilentlyContinue | Sort-Object Name -Descending)) {
        Add-MaxRuntime $folder.FullName
    }
}

foreach ($candidate in @($candidates | Select-Object -Unique)) {
    $selected = Test-Runtime $candidate
    if ($selected) { Write-Output $selected; exit 0 }
}

# Resolve the Python launcher to the actual interpreter executable.
foreach ($name in @('py.exe', 'python.exe', 'python3.exe')) {
    $command = Get-Command $name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($command -and $command.Source -notlike '*\WindowsApps\*') {
        $prefix = @()
        if ($name -eq 'py.exe') { $prefix = @('-3') }
        $selected = Test-Runtime $command.Source $prefix
        if ($selected) { Write-Output $selected; exit 0 }
    }
}

[Console]::Error.WriteLine('No Python 3.8+ runtime found. Open 3ds Max and try again, or set BENCGN_BRIDGE_PYTHON to python.exe. No Python packages are required.')
exit 1
