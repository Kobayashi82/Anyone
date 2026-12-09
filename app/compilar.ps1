# Anyone? para Android: compila el APK firmado y lo deja en app\dist\Anyone-<versión>.apk (app\README.md).
# Versión nueva: sube «version» en app\package.json (la app instalada solo se actualiza a una mayor).
#   powershell -ExecutionPolicy Bypass -File app\compilar.ps1                 compila
#   powershell -ExecutionPolicy Bypass -File app\compilar.ps1 -Publicar       compila y lo sube a https://anyone.<dominio>/app/
#   powershell -ExecutionPolicy Bypass -File app\compilar.ps1 -SoloPublicar   sube el último compilado, sin compilar
# Publicar usa «ssh VPS» (tu usuario, con doas) y deja el APK en /var/lib/anyone/app con su version.json.
param([switch]$Publicar, [switch]$SoloPublicar)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$version = (Get-Content package.json -Raw | ConvertFrom-Json).version
$apk = "dist\Anyone-$version.apk"

if (-not $SoloPublicar) {
	$env:JAVA_HOME = [Environment]::GetEnvironmentVariable('JAVA_HOME', 'User')
	$env:ANDROID_HOME = [Environment]::GetEnvironmentVariable('ANDROID_HOME', 'User')
	if (-not $env:JAVA_HOME -or -not $env:ANDROID_HOME) { throw 'Faltan JAVA_HOME o ANDROID_HOME (app\README.md)' }
	if (-not (Test-Path android\keystore.properties)) { throw 'Falta android\keystore.properties (la firma, en Vaultwarden)' }
	if (-not (Test-Path android\app\google-services.json)) { throw 'Falta android\app\google-services.json (Firebase)' }

	Write-Host '== Capacitor (copia www y la configuración) ==' -ForegroundColor Cyan
	npx cap sync android
	if ($LASTEXITCODE) { throw 'Falló cap sync' }

	Write-Host '== El APK (Gradle; la primera vez descarga lo que falte) ==' -ForegroundColor Cyan
	Push-Location android
	# -- Lo mismo que gradlew.bat, llamando a Java directamente (gradlew.bat no arranca en algunas consolas).
	# -- --no-daemon: si no, el demonio de Gradle se queda vivo y la llamada no termina.
	& "$env:JAVA_HOME\bin\java.exe" '-Dorg.gradle.appname=gradlew' -classpath gradle\wrapper\gradle-wrapper.jar org.gradle.wrapper.GradleWrapperMain assembleRelease --console=plain --no-daemon
	$code = $LASTEXITCODE
	Pop-Location
	if ($code) { throw 'Falló Gradle' }

	New-Item -ItemType Directory -Force dist | Out-Null
	Copy-Item android\app\build\outputs\apk\release\app-release.apk $apk -Force
	Write-Host "Compilado: $((Resolve-Path $apk).Path)" -ForegroundColor Green
}

if ($Publicar -or $SoloPublicar) {
	if (-not (Test-Path $apk)) { throw "No existe ${apk}: compila primero" }
	Write-Host '== Publicar en el VPS (anyone.<dominio>/app/) ==' -ForegroundColor Cyan
	# -- version.json: lo leen la página de descarga y el actualizador de la app (compara «code», el versionCode)
	$p = $version.Split('.') | ForEach-Object { [int]$_ }
	$codigo = $p[0] * 10000 + $p[1] * 100 + $p[2]
	$sha = (Get-FileHash $apk -Algorithm SHA256).Hash.ToLower()
	$info = [ordered]@{ version = $version; code = $codigo; size = (Get-Item $apk).Length; sha256 = $sha; date = (Get-Date).ToString('o') } | ConvertTo-Json -Compress
	$tmp = Join-Path $env:TEMP 'anyone-version.json'
	[IO.File]::WriteAllText($tmp, $info, (New-Object Text.UTF8Encoding $false))
	scp -q $apk VPS:/tmp/Anyone.apk
	if ($LASTEXITCODE) { throw 'No se pudo subir el APK' }
	scp -q $tmp VPS:/tmp/anyone-version.json
	# -- Primero el APK y después version.json: nadie ve la versión nueva antes de que esté su APK
	ssh VPS 'doas install -d -m 755 -g nogroup /var/lib/anyone/app && doas install -m 644 /tmp/Anyone.apk /var/lib/anyone/app/Anyone.apk && doas install -m 644 /tmp/anyone-version.json /var/lib/anyone/app/version.json && rm -f /tmp/Anyone.apk /tmp/anyone-version.json'
	if ($LASTEXITCODE) { throw 'No se pudo instalar en /var/lib/anyone/app' }
	Remove-Item $tmp
	Write-Host "Publicado: Anyone $version en https://anyone.kobayashi82.net/app/" -ForegroundColor Green
}
