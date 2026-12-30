param(
    [switch]$NoBrowser,
    [switch]$CheckOnly
)

$ErrorActionPreference = 'Stop'
$projectDir = Split-Path -Parent $PSScriptRoot
$outerDir = Split-Path -Parent $projectDir
$frontendDir = Join-Path $projectDir 'frontend'
$siblingRuntime = Join-Path $outerDir 'MMADS_runtime'
$splitLayout = Test-Path -LiteralPath $siblingRuntime -PathType Container
$runtimeDir = if ($splitLayout) { $siblingRuntime } else { $projectDir }
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:YOLO_AUTOINSTALL = 'false'

function Get-ApplicationPath($name) {
    $command = Get-Command $name -CommandType Application -ErrorAction SilentlyContinue |
        Select-Object -First 1
    if ($command) { $command.Source }
}

function Update-InstalledProgramPath {
    $installedPath = [Environment]::GetEnvironmentVariable('Path', 'Machine')
    $userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
    $env:Path = "$env:Path;$installedPath;$userPath"
}

function Install-WindowsPackage($packageId, $label) {
    $winget = Get-ApplicationPath 'winget.exe'
    if (!$winget) { throw "$label is missing. Install it or enable Windows App Installer, then start MMADS again." }
    Write-Host "Installing $label with Windows Package Manager..."
    & $winget install --id $packageId --exact --source winget --architecture x64 | Out-Host
    if ($LASTEXITCODE -ne 0) { throw "$label installation did not finish. Start MMADS again after installation succeeds." }
    Update-InstalledProgramPath
}

function Test-MmadsPython($path) {
    $ErrorActionPreference = 'Continue'
    if (!$path -or !(Test-Path -LiteralPath $path -PathType Leaf)) { return $false }
    & $path -B -c "import sys; assert sys.maxsize > 2**32; import cv2, fastapi, pydicom, reportlab, uvicorn, dotenv, ultralytics, multipart; from fastapi.sse import EventSourceResponse; from torchvision.ops import roi_align" 2>$null | Out-Null
    return $LASTEXITCODE -eq 0
}

function Find-Python313 {
    $ErrorActionPreference = 'Continue'
    $launcher = Get-ApplicationPath 'py.exe'
    if ($launcher) {
        $path = & $launcher -3.13-64 -c 'import sys; print(sys.executable)' 2>$null
        if ($LASTEXITCODE -eq 0 -and $path -and (Test-Path -LiteralPath $path -PathType Leaf)) { return $path }
    }
    foreach ($path in @(
        (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python313\python.exe'),
        (Join-Path $env:ProgramFiles 'Python313\python.exe'),
        (Get-ApplicationPath 'python.exe')
    )) {
        if (!$path -or $path -match '\\WindowsApps\\' -or !(Test-Path -LiteralPath $path -PathType Leaf)) { continue }
        & $path -c 'import sys; assert sys.version_info[:2] == (3, 13) and sys.maxsize > 2**32' 2>$null
        if ($LASTEXITCODE -eq 0) { return $path }
    }
}

function Get-MmadsPython {
    $venv = Join-Path $runtimeDir '.venv'
    $venvPython = Join-Path $venv 'Scripts\python.exe'
    foreach ($path in (@(
        $venvPython,
        (Join-Path $runtimeDir '.conda\python.exe'),
        (Join-Path $projectDir '.venv\Scripts\python.exe'),
        (Join-Path $projectDir '.conda\python.exe')
    ) | Select-Object -Unique)) {
        if (Test-MmadsPython $path) { return $path }
    }

    $basePython = Find-Python313
    if (!$basePython) {
        Install-WindowsPackage 'Python.Python.3.13' 'Python 3.13 x64'
        $basePython = Find-Python313
    }
    if (!$basePython) { throw 'Python 3.13 x64 is not available. Reopen this launcher after Python setup.' }

    Write-Host 'Setting up Python dependencies. The first setup may take several minutes.'
    & $basePython -m venv $venv | Out-Host
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the local Python environment.' }
    & $venvPython -m pip install --disable-pip-version-check --no-input -r (Join-Path $projectDir 'requirements.txt') | Out-Host
    if ($LASTEXITCODE -ne 0 -or !(Test-MmadsPython $venvPython)) { throw 'Python dependency setup failed. Check the installer output and network connection.' }
    return $venvPython
}

function Find-Node {
    $ErrorActionPreference = 'Continue'
    foreach ($path in (@(
        (Join-Path $runtimeDir 'node\node.exe'),
        (Join-Path $env:ProgramFiles 'nodejs\node.exe'),
        (Get-ApplicationPath 'node.exe')
    ) | Select-Object -Unique)) {
        if (!$path -or !(Test-Path -LiteralPath $path -PathType Leaf)) { continue }
        $npm = Join-Path (Split-Path -Parent $path) 'npm.cmd'
        if (!(Test-Path -LiteralPath $npm -PathType Leaf)) { continue }
        & $path -e "process.exit(process.arch==='x64' && Number(process.versions.node.split('.')[0])>=22 ? 0 : 1)" 2>$null
        if ($LASTEXITCODE -eq 0) { return $path }
    }
}

function Test-FrontendDependencies($node, $modulesDir) {
    $ErrorActionPreference = 'Continue'
    $vite = Join-Path $modulesDir 'vite\bin\vite.js'
    if (!(Test-Path -LiteralPath $vite -PathType Leaf)) { return $false }
    & $node -e "for (const name of ['vue', 'element-plus', 'axios', '@vitejs/plugin-vue', 'vite-plugin-vue-devtools']) require.resolve(name, {paths:[process.argv[1]]})" (Split-Path -Parent $modulesDir) 2>$null
    if ($LASTEXITCODE -ne 0) { return $false }
    & $node $vite --version 2>$null | Out-Null
    return $LASTEXITCODE -eq 0
}

function Get-ViteEntry($node) {
    $projectModules = Join-Path $frontendDir 'node_modules'
    $sharedModules = Join-Path $outerDir 'node_modules'
    if (Test-FrontendDependencies $node $projectModules) {
        return (Join-Path $projectModules 'vite\bin\vite.js')
    }
    if ($splitLayout -and (Test-FrontendDependencies $node $sharedModules)) {
        return (Join-Path $sharedModules 'vite\bin\vite.js')
    }
    $env:Path = (Split-Path -Parent $node) + ';' + $env:Path
    $npm = Join-Path (Split-Path -Parent $node) 'npm.cmd'
    $installDir = $frontendDir
    if ($splitLayout) {
        $installDir = Join-Path $runtimeDir 'frontend-dependencies'
        New-Item -ItemType Directory -Path $installDir -Force | Out-Null
        foreach ($name in @('package.json', 'package-lock.json')) {
            Copy-Item -LiteralPath (Join-Path $frontendDir $name) -Destination (Join-Path $installDir $name) -Force
        }
    }
    Write-Host 'Installing front-end dependencies from package-lock.json...'
    & $npm ci --prefix $installDir --include=dev --no-audit --no-fund | Out-Host
    if ($LASTEXITCODE -ne 0) { throw 'Front-end dependency setup failed. Check npm output and your network connection.' }
    $installed = Join-Path $installDir 'node_modules'
    if (!(Test-FrontendDependencies $node $installed)) { throw 'Front-end dependency validation failed.' }
    if ($splitLayout) {
        $previous = $null
        if (Test-Path -LiteralPath $sharedModules) {
            $previous = Join-Path $runtimeDir ('node_modules-backup-' + [DateTime]::UtcNow.ToString('yyyyMMdd-HHmmssfff'))
            [IO.Directory]::Move($sharedModules, $previous)
        }
        try { [IO.Directory]::Move($installed, $sharedModules) }
        catch {
            if ($previous -and !(Test-Path -LiteralPath $sharedModules)) { [IO.Directory]::Move($previous, $sharedModules) }
            throw
        }
        $installed = $sharedModules
    }
    return (Join-Path $installed 'vite\bin\vite.js')
}

function Test-MmadsApi($origin) {
    try {
        $response = Invoke-WebRequest -UseBasicParsing -Uri "$origin/api/registrationCapabilities" -TimeoutSec 2
        $payload = $response.Content | ConvertFrom-Json
        return $payload.code -eq 0 -and $payload.doctorRequiresApproval -eq $true -and $payload.roles -contains 'patient'
    } catch { return $false }
}

function Start-MmadsService($executable, $arguments, $workDir, $name) {
    $launchDir = Join-Path $runtimeDir '.local-run\startup'
    New-Item -ItemType Directory -Path $launchDir -Force | Out-Null
    $stamp = [DateTime]::UtcNow.ToString('yyyyMMdd-HHmmssfff')
    Start-Process -FilePath $executable -ArgumentList $arguments -WorkingDirectory $workDir -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $launchDir "$name-$stamp.out.log") `
        -RedirectStandardError (Join-Path $launchDir "$name-$stamp.err.log")
}

Set-Location -LiteralPath $projectDir
$started = @()
try {
    $databasePath = Join-Path $runtimeDir 'backend\medical_system.db'
    if ($splitLayout -and !(Test-Path -LiteralPath $databasePath -PathType Leaf)) {
        throw "The copied database is missing: $databasePath"
    }
    $envFile = Join-Path $runtimeDir '.env'
    if (!(Test-Path -LiteralPath $envFile) -and !(Test-Path -LiteralPath (Join-Path $projectDir '.env'))) {
        Copy-Item -LiteralPath (Join-Path $projectDir '.env.example') -Destination $envFile
    }
    $python = Get-MmadsPython
    if ($splitLayout) {
        & $python -B -c "import sqlite3,sys; from pathlib import Path; db=Path(sys.argv[1]); conn=sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True); conn.execute('SELECT 1 FROM users LIMIT 1').fetchone(); conn.close()" $databasePath
        if ($LASTEXITCODE -ne 0) { throw 'Could not read the copied MMADS database.' }
        if (!$env:MMADS_DB_PATH) { $env:MMADS_DB_PATH = $databasePath }
    }
    $node = Find-Node
    if (!$node) {
        Install-WindowsPackage 'OpenJS.NodeJS.LTS' 'Node.js LTS x64'
        $node = Find-Node
    }
    if (!$node) { throw 'Node.js x64 (22 or newer) is not available. Reopen this launcher after Node.js setup.' }
    $vite = Get-ViteEntry $node
    Write-Host 'MMADS environment and project dependencies are ready.'
    if ($CheckOnly) { exit 0 }

    $backend = 'http://127.0.0.1:8000'
    $frontend = 'http://127.0.0.1:8092'
    if (!(Test-MmadsApi $backend)) {
        $started += Start-MmadsService $python '-B -m uvicorn main:app --app-dir backend --host 127.0.0.1 --port 8000' $projectDir 'backend'
    }
    $env:MMADS_API_PROXY_TARGET = $backend
    $hasFrontend = $false
    try {
        $page = Invoke-WebRequest -UseBasicParsing -Uri $frontend -TimeoutSec 2
        $hasFrontend = $page.StatusCode -eq 200 -and $page.Content.Contains('/src/main.js')
    } catch {}
    if (!$hasFrontend) {
        $started += Start-MmadsService $node ('"{0}" --host 127.0.0.1 --port 8092 --strictPort' -f $vite) $frontendDir 'frontend'
    }
    Write-Host 'Loading AI models (ResNet18 + YOLO + fusion). First startup may take 1-2 minutes...'
    $deadline = [DateTime]::UtcNow.AddSeconds(180)
    do {
        if ($started | Where-Object { $_.HasExited }) { throw "A service exited early. Check $runtimeDir\.local-run\startup." }
        if ((Test-MmadsApi $backend) -and (Test-MmadsApi $frontend)) {
            Write-Host "MMADS is ready at $frontend"
            if (!$NoBrowser) { Start-Process $frontend }
            exit 0
        }
        Start-Sleep -Seconds 1
    } while ([DateTime]::UtcNow -lt $deadline)
    throw "Startup timed out after 180 seconds. Check $runtimeDir\.local-run\startup."
} catch {
    foreach ($process in $started) {
        if (!$process.HasExited) { Stop-Process -Id $process.Id -ErrorAction SilentlyContinue }
    }
    [Console]::Error.WriteLine($_.Exception.Message)
    exit 1
}
