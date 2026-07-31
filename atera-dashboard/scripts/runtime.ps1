function Get-AteraRuntimePython {
    param([Parameter(Mandatory = $true)][string]$ProjectRoot)

    $candidateNames = @()
    $markerPath = Join-Path $ProjectRoot ".atera-runtime"
    if (Test-Path -LiteralPath $markerPath) {
        $markerValue = (Get-Content -Raw -LiteralPath $markerPath).Trim()
        $isSafeName = (
            $markerValue -and
            -not [System.IO.Path]::IsPathRooted($markerValue) -and
            [System.IO.Path]::GetFileName($markerValue) -eq $markerValue -and
            $markerValue.StartsWith(".venv", [System.StringComparison]::OrdinalIgnoreCase)
        )
        if ($isSafeName) {
            $candidateNames += $markerValue
        }
    }
    $candidateNames += @(".venv-runtime", ".venv")

    foreach ($candidateName in ($candidateNames | Select-Object -Unique)) {
        $candidatePath = Join-Path $ProjectRoot $candidateName
        $pythonPath = Join-Path $candidatePath "Scripts\python.exe"
        if (Test-Path -LiteralPath $pythonPath) {
            return $pythonPath
        }
    }

    throw "No existe un entorno operativo. Ejecuta instalar.bat."
}
