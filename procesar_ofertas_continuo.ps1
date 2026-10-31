$Proyecto = "C:\Users\jlcue\Desktop\Gestor\gestor-solicitudes"
$Python = "$Proyecto\venv\Scripts\python.exe"
$Log = "$Proyecto\logs\procesar_ofertas.log"
$MutexNombre = "Global\GestorSolicitudesProcesarOfertas"

New-Item -ItemType Directory -Force -Path "$Proyecto\logs" | Out-Null

$Mutex = New-Object System.Threading.Mutex($false, $MutexNombre)
$TieneControl = $false

try {
    $TieneControl = $Mutex.WaitOne(0)

    if (-not $TieneControl) {
        exit
    }

    Set-Location $Proyecto

    while ($true) {
        try {
            & $Python manage.py procesar_ofertas *>> $Log

            if ($LASTEXITCODE -ne 0) {
                Add-Content $Log "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') - Error ejecutando el comando. Código: $LASTEXITCODE"
            }
        }
        catch {
            Add-Content $Log "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') - Error: $_"
        }

        Start-Sleep -Seconds 2
    }
}
finally {
    if ($TieneControl) {
        $Mutex.ReleaseMutex()
    }

    $Mutex.Dispose()
}