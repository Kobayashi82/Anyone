# Cierra el worker de Anyone. El juego sigue en el VPS; las respuestas esperan a que vuelva.
Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -match "-m pc\.worker" } | ForEach-Object {
	Stop-Process -Id $_.ProcessId -Force
}
