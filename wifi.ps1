param([string]$Port, [string]$ComputerIP)
$ErrorActionPreference='Stop'
$exe = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $exe)) {throw 'Install requirements.txt in the project .venv first.'}
$folder=Join-Path $PSScriptRoot 'host'
if (-not $Port) {
    Get-PnpDevice -PresentOnly -Class Ports | Where-Object { $_.InstanceId -like 'USB\VID_303A&PID_1001*' } | Select-Object -ExpandProperty FriendlyName
    $Port=Read-Host 'Enter the COM port for your ESP32-C3 display'
}
if ($Port -notmatch '^COM[0-9]+$') {throw 'Specify a COM port, e.g. COM5'}
if (-not $ComputerIP) {
    $addresses = @(Get-NetIPConfiguration | Where-Object { $_.IPv4DefaultGateway -and $_.NetAdapter.Status -eq 'Up' } | ForEach-Object { $_.IPv4Address.IPAddress } | Where-Object { $_ -match '^(192\.168\.|10\.|172\.(1[6-9]|2\d|3[0-1])\.)' } | Sort-Object -Unique)
    if ($addresses.Count -eq 1) {
        $ComputerIP=$addresses[0]
    } else {
        $addresses
        $ComputerIP=Read-Host 'Enter the IPv4 address of this PC on the display LAN'
    }
}
if ($ComputerIP -notin @(Get-NetIPAddress -AddressFamily IPv4 | Select-Object -ExpandProperty IPAddress)) {throw 'The IPv4 address must belong to this computer'}
$pending=Join-Path $env:LOCALAPPDATA 'CodexRoundMonitor\setup.dpapi'
$started=Get-Date
& $exe (Join-Path $folder 'wifi_setup.py')
if($LASTEXITCODE -ne 0){exit $LASTEXITCODE}
if(-not (Test-Path -LiteralPath $pending) -or (Get-Item -LiteralPath $pending).LastWriteTime -lt $started){exit 0}
& $exe (Join-Path $folder 'install.py') --host $ComputerIP --port $Port
if($LASTEXITCODE -ne 0){exit $LASTEXITCODE}
& (Join-Path $PSScriptRoot 'start.ps1')
