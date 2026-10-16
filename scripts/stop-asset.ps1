<#
.SYNOPSIS
    Stops the ASSET stack started by scripts\start-asset.ps1: frees ports 3000 and
    8000 and stops any ngrok tunnel.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\stop-asset.ps1
#>

$ErrorActionPreference = "SilentlyContinue"

foreach ($port in 3000, 8000) {
    Get-NetTCPConnection -LocalPort $port -State Listen |
        Select-Object -ExpandProperty OwningProcess -Unique |
        ForEach-Object {
            try {
                Stop-Process -Id $_ -Force -ErrorAction Stop
                Write-Host "Stopped PID $_ (port $port)" -ForegroundColor DarkGray
            }
            catch {
                Write-Warning "Could not stop PID $_ (port $port): $($_.Exception.Message)"
            }
        }
}

Get-Process ngrok -ErrorAction SilentlyContinue | ForEach-Object {
    Stop-Process -Id $_.Id -Force
    Write-Host "Stopped ngrok (PID $($_.Id))" -ForegroundColor DarkGray
}

Write-Host "Done." -ForegroundColor Green
