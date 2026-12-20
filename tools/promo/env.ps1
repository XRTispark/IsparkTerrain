# Shared environment for the promo capture pipeline.
# Dot-source from any script:  . $PSScriptRoot\env.ps1
#
# Resolves the JDK Gradle should use, the Python interpreter that has
# numpy/Pillow, ffmpeg (installed later by prepare.ps1) and the promo paths.

$ErrorActionPreference = 'Stop'

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$PromoRoot = Join-Path $RepoRoot 'promo'
$RunRoot = Join-Path $RepoRoot 'run-client'
$ServerRoot = Join-Path $RepoRoot 'run-server'
$ToolRoot = Join-Path $RepoRoot 'toolchain'

function Resolve-JavaHome {
    $candidates = @(
        (Join-Path $ToolRoot 'java-runtime-delta'),
        (Join-Path $env:APPDATA '.minecraft\runtime\java-runtime-delta')
    )
    if ($env:JAVA_HOME) { $candidates += $env:JAVA_HOME }
    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path (Join-Path $candidate 'bin\java.exe'))) { return $candidate }
    }
    throw 'No JDK 21 found (looked in toolchain\, %APPDATA%\.minecraft\runtime and JAVA_HOME).'
}

function Resolve-Python {
    $candidates = @(
        'C:\Users\34784\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe',
        'C:\Users\34784\AppData\Local\Python\pythoncore-3.15-64\python.exe'
    )
    foreach ($candidate in $candidates) {
        if (-not (Test-Path $candidate)) { continue }
        & $candidate -c "import numpy, PIL" 2>$null
        if ($LASTEXITCODE -eq 0) { return $candidate }
    }
    throw 'No Python with numpy + Pillow found.'
}

function Resolve-Ffmpeg {
    $local = Join-Path $ToolRoot 'ffmpeg\bin\ffmpeg.exe'
    if (Test-Path $local) { return $local }
    $onPath = Get-Command ffmpeg.exe -ErrorAction SilentlyContinue
    if ($onPath) { return $onPath.Source }
    return $null
}

$env:JAVA_HOME = Resolve-JavaHome
$env:ISSPARK_USE_GLOBAL_CACHE = '1'
$env:PATH = (Join-Path $env:JAVA_HOME 'bin') + ';' + $env:PATH

$Py = Resolve-Python
$Ffmpeg = Resolve-Ffmpeg
$Ffprobe = if ($Ffmpeg) { Join-Path (Split-Path $Ffmpeg) 'ffprobe.exe' } else { $null }
$Gradle = Join-Path $RepoRoot 'gradlew.bat'

# Minecraft's runtime JDK is a full JDK but Gradle still needs a modest heap.
$GradleArgs = @(
    '--no-daemon',
    '--console=plain',
    '-Dorg.gradle.jvmargs=-Xmx512m -XX:MaxMetaspaceSize=320m -XX:+UseSerialGC -XX:ReservedCodeCacheSize=96m'
)
