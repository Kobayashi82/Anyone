# Arranca el worker de Anyone sin ventana (genera para el VPS por WireGuard). Si ya estaba en marcha, no hace nada.
Set-Location $PSScriptRoot
$marcha = Get-CimInstance Win32_Process -Filter "Name='python.exe'" | ForEach-Object CommandLine
if ($marcha -match "-m pc\.worker") { "El worker de Anyone ya estaba en marcha"; exit }
New-Item -ItemType Directory -Force data | Out-Null
$cmd = "cmd /c set PYTHONUTF8=1&& .venv\Scripts\python.exe -m pc.worker >> data\worker.log 2>&1"
$inicio = New-CimInstance -ClassName Win32_ProcessStartup -ClientOnly -Property @{ ShowWindow = [uint16]0 }
$r = Invoke-CimMethod Win32_Process -MethodName Create -Arguments @{ CommandLine = $cmd; CurrentDirectory = $PSScriptRoot; ProcessStartupInformation = $inicio }
"Worker de Anyone: arrancado ($($r.ReturnValue))"
