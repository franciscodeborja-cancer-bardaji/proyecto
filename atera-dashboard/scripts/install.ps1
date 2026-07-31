$ErrorActionPreference = "Stop"
Set-StrictMode -Version 2.0

$projectRoot = Split-Path -Parent $PSScriptRoot
$logPath = Join-Path $projectRoot "instalacion.log"
$uvVersion = "0.11.28"
$localUvDirectory = Join-Path $projectRoot ".uv-bin"
$localUvPath = Join-Path $localUvDirectory "uv.exe"
$uvInstallerUrl = "https://astral.sh/uv/$uvVersion/install.ps1"
$transcriptStarted = $false
$powerShellExecutable = Join-Path $PSHOME "powershell.exe"

function Write-Step {
    param([string]$Message)
    Write-Host ""
    Write-Host "==> $Message" -ForegroundColor Cyan
}

function Invoke-Native {
    param(
        [Parameter(Mandatory = $true)][string]$Executable,
        [Parameter(Mandatory = $true)][string[]]$Arguments,
        [Parameter(Mandatory = $true)][string]$FailureMessage
    )

    & $Executable @Arguments | ForEach-Object { Write-Host $_ }
    $nativeExitCode = $LASTEXITCODE
    if ($nativeExitCode -ne 0) {
        throw "$FailureMessage (codigo $nativeExitCode)."
    }
}

function Test-UvVersion {
    param([string]$Executable)

    try {
        $versionText = & $Executable --version 2>$null
        if ($LASTEXITCODE -ne 0 -or -not $versionText) {
            return $false
        }
        $match = [regex]::Match(($versionText -join " "), "uv\s+(\d+)\.(\d+)\.(\d+)")
        if (-not $match.Success) {
            return $false
        }
        $version = [version]::new(
            [int]$match.Groups[1].Value,
            [int]$match.Groups[2].Value,
            [int]$match.Groups[3].Value
        )
        return $version -ge [version]"0.11.0"
    } catch {
        return $false
    }
}

function Get-UsableUv {
    if ((Test-Path -LiteralPath $localUvPath) -and (Test-UvVersion $localUvPath)) {
        return $localUvPath
    }

    $systemUv = Get-Command "uv.exe" -CommandType Application -ErrorAction SilentlyContinue |
        Select-Object -First 1
    if ($null -ne $systemUv -and (Test-UvVersion $systemUv.Source)) {
        return $systemUv.Source
    }

    return $null
}

function Install-LocalUv {
    Write-Step "No hay un uv compatible; instalando uv $uvVersion de forma local"
    New-Item -ItemType Directory -Path $localUvDirectory -Force | Out-Null

    $installerPath = Join-Path ([System.IO.Path]::GetTempPath()) (
        "atera-dashboard-uv-installer-{0}.ps1" -f [guid]::NewGuid().ToString("N")
    )
    try {
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        Write-Host "Descargando instalador oficial: $uvInstallerUrl"
        Invoke-WebRequest -UseBasicParsing -Uri $uvInstallerUrl -OutFile $installerPath
        if ((Get-Item -LiteralPath $installerPath).Length -lt 1000) {
            throw "La descarga del instalador de uv esta vacia o incompleta."
        }

        $env:UV_UNMANAGED_INSTALL = $localUvDirectory
        $env:UV_NO_MODIFY_PATH = "1"
        Invoke-Native `
            -Executable $powerShellExecutable `
            -Arguments @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", $installerPath) `
            -FailureMessage "El instalador oficial de uv ha fallado"
    } catch {
        throw (
            "No se pudo instalar uv. Comprueba Internet, proxy, antivirus y acceso HTTPS a " +
            "astral.sh y GitHub. Tambien puedes colocar uv.exe manualmente en " +
            "'$localUvDirectory'. Detalle: $($_.Exception.Message)"
        )
    } finally {
        Remove-Item -LiteralPath $installerPath -Force -ErrorAction SilentlyContinue
    }

    if (-not (Test-Path -LiteralPath $localUvPath) -or -not (Test-UvVersion $localUvPath)) {
        throw "uv se ha instalado, pero '$localUvPath' no existe o no se puede ejecutar."
    }
    return $localUvPath
}

function Test-ProjectWriteAccess {
    $probe = Join-Path $projectRoot (".install-write-test-{0}" -f [guid]::NewGuid().ToString("N"))
    try {
        [System.IO.File]::WriteAllText($probe, "ok")
    } catch {
        throw "No hay permiso de escritura en '$projectRoot'. Copia el proyecto a una carpeta del usuario o corrige sus permisos."
    } finally {
        Remove-Item -LiteralPath $probe -Force -ErrorAction SilentlyContinue
    }
}

function Get-EnvironmentPythonVersion {
    param([string]$EnvironmentPath)

    $environmentPython = Join-Path $EnvironmentPath "Scripts\python.exe"
    if (-not (Test-Path -LiteralPath $environmentPython)) {
        return $null
    }
    try {
        $currentVersion = & $environmentPython -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>$null
        if ($LASTEXITCODE -eq 0 -and $currentVersion) {
            return $currentVersion.Trim()
        }
    } catch { }
    return $null
}

function Select-EnvironmentPath {
    $requiredVersion = (Get-Content -Raw -LiteralPath (Join-Path $projectRoot ".python-version")).Trim()
    $preferredPath = Join-Path $projectRoot ".venv"
    if (-not (Test-Path -LiteralPath $preferredPath)) {
        return $preferredPath
    }
    if ((Get-EnvironmentPythonVersion $preferredPath) -eq $requiredVersion) {
        return $preferredPath
    }

    Write-Host "AVISO: .venv esta incompleto o usa otra version de Python." -ForegroundColor Yellow
    Write-Host "Se conservara intacto y se preparara un entorno operativo separado." -ForegroundColor Yellow
    $fallbackPath = Join-Path $projectRoot ".venv-runtime"
    if (-not (Test-Path -LiteralPath $fallbackPath)) {
        return $fallbackPath
    }
    if ((Get-EnvironmentPythonVersion $fallbackPath) -eq $requiredVersion) {
        return $fallbackPath
    }

    $suffix = Get-Date -Format "yyyyMMdd-HHmmss"
    return Join-Path $projectRoot ".venv-runtime-$suffix"
}

function Write-RuntimeMarker {
    param([string]$EnvironmentPath)

    $markerPath = Join-Path $projectRoot ".atera-runtime"
    $temporaryMarkerPath = "$markerPath.tmp"
    $environmentName = Split-Path -Leaf $EnvironmentPath
    [System.IO.File]::WriteAllText(
        $temporaryMarkerPath,
        $environmentName,
        [System.Text.UTF8Encoding]::new($false)
    )
    Move-Item -LiteralPath $temporaryMarkerPath -Destination $markerPath -Force
}

try {
    Set-Location -LiteralPath $projectRoot
    try {
        Start-Transcript -LiteralPath $logPath -Append | Out-Null
        $transcriptStarted = $true
    } catch {
        Write-Host "AVISO: no se ha podido iniciar el registro en '$logPath'." -ForegroundColor Yellow
    }

    Write-Host ""
    Write-Host "=== Atera Dashboard: instalacion robusta ===" -ForegroundColor Green
    Write-Host "Directorio: $projectRoot"
    Write-Host "Registro:   $logPath"

    Write-Step "Comprobando el paquete recibido"
    foreach ($requiredFile in @("pyproject.toml", "uv.lock", ".python-version", ".env.example", "app\main.py")) {
        $requiredPath = Join-Path $projectRoot $requiredFile
        if (-not (Test-Path -LiteralPath $requiredPath)) {
            throw "Falta el archivo obligatorio '$requiredFile'. La copia del proyecto esta incompleta."
        }
    }
    Test-ProjectWriteAccess

    $projectDrive = Get-PSDrive -Name ([System.IO.Path]::GetPathRoot($projectRoot).TrimEnd("\").TrimEnd(":")) `
        -ErrorAction SilentlyContinue
    if ($null -ne $projectDrive -and $projectDrive.Free -gt 0 -and $projectDrive.Free -lt 750MB) {
        Write-Host "AVISO: quedan menos de 750 MB libres. La instalacion puede fallar por falta de espacio." -ForegroundColor Yellow
    }
    if ($projectRoot.Length -gt 180) {
        Write-Host "AVISO: la ruta es muy larga. Si Windows falla al crear archivos, mueve el proyecto a C:\atera-dashboard." -ForegroundColor Yellow
    }

    $env:UV_CACHE_DIR = Join-Path $projectRoot ".uv-cache"
    $env:UV_PYTHON_INSTALL_DIR = Join-Path $projectRoot ".uv-python"
    $env:UV_PYTHON_DOWNLOADS = "automatic"
    $env:UV_PYTHON_PREFERENCE = "managed"
    $env:UV_NO_MODIFY_PATH = "1"

    $uvPath = Get-UsableUv
    if ($null -eq $uvPath) {
        $uvPath = Install-LocalUv
    }
    Write-Host "uv: $uvPath"
    Invoke-Native -Executable $uvPath -Arguments @("--version") -FailureMessage "uv no se puede ejecutar"

    $environmentPath = Select-EnvironmentPath
    $env:UV_PROJECT_ENVIRONMENT = $environmentPath
    Write-Host "Entorno operativo: $environmentPath"

    Write-Step "Creando Python y sincronizando las dependencias bloqueadas"
    Invoke-Native `
        -Executable $uvPath `
        -Arguments @("sync", "--frozen") `
        -FailureMessage "No se pudo crear el entorno o instalar las dependencias"

    $environmentPython = Join-Path $environmentPath "Scripts\python.exe"
    if (-not (Test-Path -LiteralPath $environmentPython)) {
        throw "La sincronizacion termino sin crear '$environmentPython'."
    }

    $envPath = Join-Path $projectRoot ".env"
    if (-not (Test-Path -LiteralPath $envPath)) {
        Copy-Item -LiteralPath (Join-Path $projectRoot ".env.example") -Destination $envPath
        Write-Host "Se ha creado .env desde .env.example. Debe revisarse antes de usar datos reales." -ForegroundColor Yellow
    } else {
        Write-Host "Se conserva el archivo .env existente."
    }
    New-Item -ItemType Directory -Path (Join-Path $projectRoot "data") -Force | Out-Null

    Write-Step "Comprobando el entorno y la aplicacion"
    Invoke-Native `
        -Executable $environmentPython `
        -Arguments @("-c", "import sys; print(sys.version); from app.main import app; print('OK:', app.title)") `
        -FailureMessage "Python existe, pero la aplicacion no se puede importar"

    & $environmentPython -c "from app.config import get_settings; p=get_settings().monthly_report_template_path; print(f'Plantilla Word: {p}'); raise SystemExit(0 if p.is_file() else 4)"
    $templateExitCode = $LASTEXITCODE
    if ($templateExitCode -ne 0) {
        Write-Host "AVISO: falta la plantilla Word configurada. La aplicacion arrancara, pero no podra generar informes Word." -ForegroundColor Yellow
        Write-Host "Restaura empresa.mes.202X.docx dentro de la carpeta atera-dashboard o cambia MONTHLY_REPORT_TEMPLATE en .env." -ForegroundColor Yellow
    }

    Write-RuntimeMarker $environmentPath

    Write-Host ""
    Write-Host "INSTALACION COMPLETADA" -ForegroundColor Green
    Write-Host "1. Revisa el archivo .env."
    Write-Host "2. Ejecuta iniciar.bat."
    Write-Host "3. Abre http://127.0.0.1:8000"
    exit 0
} catch {
    Write-Host ""
    Write-Host "INSTALACION NO COMPLETADA" -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red
    Write-Host "Consulta el registro: $logPath" -ForegroundColor Yellow
    exit 1
} finally {
    if ($transcriptStarted) {
        try { Stop-Transcript | Out-Null } catch { }
    }
}
