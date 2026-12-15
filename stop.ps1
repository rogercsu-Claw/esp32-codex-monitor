$ErrorActionPreference='Stop'
$service=Join-Path $PSScriptRoot 'host\bridge.py'
$listener=Get-NetTCPConnection -State Listen -LocalPort 17432 -ErrorAction SilentlyContinue
if($listener) {
  $process=Get-CimInstance Win32_Process -Filter "ProcessId = $($listener[0].OwningProcess)"
  if($process.Name -notin @('pythonw.exe','python.exe') -or $process.CommandLine -notlike "*$service*"){throw 'Unrelated listener. Did not stop it.'}
  Stop-Process -Id $process.ProcessId -ErrorAction Stop
  'Codex Round Monitor stopped.'
}
