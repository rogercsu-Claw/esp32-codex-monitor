$ErrorActionPreference='Stop'
$folder=Join-Path $PSScriptRoot 'host'
$exe=Join-Path $PSScriptRoot '.venv\Scripts\pythonw.exe'
$service=Join-Path $folder 'bridge.py'
$state=Join-Path $env:LOCALAPPDATA 'CodexRoundMonitor'
$listener=Get-NetTCPConnection -State Listen -LocalPort 17432 -ErrorAction SilentlyContinue
if($listener){
  $live=Get-CimInstance Win32_Process -Filter "ProcessId = $($listener[0].OwningProcess)"
  if ($live.CommandLine -notlike "*$service*") {throw 'TCP 17432 is already occupied by a different application'}
  'Codex Round Monitor is already running.'
  exit 0
}
$proc=Start-Process -FilePath $exe -ArgumentList @("`"$service`"") -WorkingDirectory $folder -WindowStyle Hidden -PassThru
$until=(Get-Date).AddSeconds(15)
do {
  Start-Sleep -Milliseconds 350
  $proc.Refresh()
  if($proc.HasExited){throw 'Codex Round Monitor did not start. Check monitor.log.'}
  if(Test-Path -LiteralPath "$state/status.json"){
    $online=Get-Content -LiteralPath "$state/status.json" -Raw | ConvertFrom-Json
    if($online.updated -ge ([DateTimeOffset]::UtcNow.ToUnixTimeSeconds()-2)){
      'Codex Round Monitor started.'
      exit 0
    }
  }
} while ((Get-Date) -lt $until)
throw 'Monitor startup not confirmed.'
