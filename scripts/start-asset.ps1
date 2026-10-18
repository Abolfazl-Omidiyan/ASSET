<#
.SYNOPSIS
    Starts the ASSET stack locally: FastAPI (port 8000), Next.js (port 3000) and
    an optional public ngrok tunnel. Each service opens in its own window, so you
    can watch logs and stop any piece by closing its window.

.EXAMPLE
    # Local only (localhost:3000)
    powershell -ExecutionPolicy Bypass -File scripts\start-asset.ps1 -NoTunnel

.EXAMPLE
    # Share at your permanent ngrok URL
    powershell -ExecutionPolicy Bypass -File scripts\start-asset.ps1 -Domain my-app.ngrok-free.app

.EXAMPLE
    # Free the ports from a previous run first
    powershell -ExecutionPolicy Bypass -File scripts\start-asset.ps1 -Clean -Domain my-app.ngrok-free.app
#>
param(
    # Your permanent ngrok domain (from https://dashboard.ngrok.com/domains).
    # Omit it to either use $env:ASSET_PUBLIC_DOMAIN or get a RANDOM URL.
    [string]$Domain = $env:ASSET_PUBLIC_DOMAIN,

    # Email auto-promoted to admin. Pass "" when sharing the link publicly so a
    # stranger cannot sign up with this address and become an admin. Programs
    # spawning this script pass -NoAdmin instead (empty args can be lost there).
    [string]$AdminEmail = "admin@asset.local",

    # Equivalent of -AdminEmail "" — no admin auto-grant at all (safe default
    # for public links; promote admins with `python -m app.cli promote` later).
    [switch]$NoAdmin,

    # Skip the public tunnel entirely (localhost only).
    [switch]$NoTunnel,

    # Free ports 3000/8000 from a previous run before starting.
    [switch]$Clean
)

$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot      # C:\ASSET
$api = Join-Path $root "apps\api"
$web = Join-Path $root "apps\web"

function Resolve-Ngrok {
    $cmd = Get-Command ngrok -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    # Fall back to the WinGet package location (PATH may not be refreshed yet).
    $pkg = Get-ChildItem "$env:LOCALAPPDATA\Microsoft\WinGet\Packages" -Recurse `
        -Filter ngrok.exe -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($pkg) { return $pkg.FullName }
    return $null
}

function Start-AssetWindow {
    param([string]$Title, [string]$Command)
    Start-Process -FilePath "powershell" -ArgumentList @(
        "-NoExit", "-Command", "`$host.UI.RawUI.WindowTitle='$Title'; $Command"
    ) | Out-Null
}

if ($Clean) {
    foreach ($port in 3000, 8000) {
        Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue |
            ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }
    }
    Write-Host "Freed ports 3000 and 8000." -ForegroundColor DarkGray
}

if ($NoAdmin) { $AdminEmail = "" }

# 1) Backend
$apiCmd = "cd '$api'; `$env:ADMIN_EMAILS='$AdminEmail'; python -m uvicorn app.main:app --port 8000"
Start-AssetWindow "ASSET API :8000" $apiCmd

# 2) Web
Start-AssetWindow "ASSET web :3000" "cd '$web'; npm run dev"

# 3) Public tunnel
if (-not $NoTunnel) {
    $ngrok = Resolve-Ngrok
    if (-not $ngrok) {
        Write-Warning "ngrok not found. Install it with: winget install --id Ngrok.Ngrok -e"
    }
    elseif ($Domain) {
        Start-AssetWindow "ASSET tunnel" "& '$ngrok' http --url=https://$Domain 3000"
        Write-Host "Public URL: https://$Domain" -ForegroundColor Green
    }
    else {
        Start-AssetWindow "ASSET tunnel" "& '$ngrok' http 3000"
        Write-Warning "No -Domain given: ngrok will print a RANDOM URL that changes next time."
    }
}

Write-Host ""
Write-Host "API  : http://127.0.0.1:8000/health" -ForegroundColor Cyan
Write-Host "Web  : http://localhost:3000" -ForegroundColor Cyan
if ($AdminEmail) { Write-Host "Admin: sign up with $AdminEmail to get the admin role." -ForegroundColor DarkGray }
Write-Host "Close the three windows (or run scripts\stop-asset.ps1) to stop." -ForegroundColor DarkGray
