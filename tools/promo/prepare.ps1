# One-time preparation for the promo capture pipeline.
#
#   .\tools\promo\prepare.ps1
#
# Installs ffmpeg (static), downloads the Lumenite shaderpack, and writes the
# dev server/client config under run/ (run/ is gitignored).
# Idempotent: existing files are kept.

param(
    [switch]$Force
)

. (Join-Path $PSScriptRoot 'env.ps1')

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

function Download-File([string]$Url, [string]$OutFile) {
    Write-Host "download $Url"
    Invoke-WebRequest -Uri $Url -OutFile $OutFile -UseBasicParsing
    if (-not (Test-Path $OutFile) -or (Get-Item $OutFile).Length -eq 0) {
        throw "download failed: $Url"
    }
}

function Ensure-Ffmpeg {
    if (-not $Force -and $Ffmpeg) {
        Write-Host "ffmpeg ok: $Ffmpeg"
        return
    }
    # GitHub/gyan direct downloads crawl on this network; PyPI is fast and the
    # imageio-ffmpeg wheel ships a static gyan build (libx264 + h264_qsv).
    $pyDir = Join-Path $RepoRoot '.tmp\pyffmpeg'
    if (-not (Test-Path $pyDir)) {
        & $Py -m pip install --disable-pip-version-check --target $pyDir 'imageio-ffmpeg'
        if ($LASTEXITCODE -ne 0) { throw 'pip install imageio-ffmpeg failed' }
    }
    $binary = Get-ChildItem (Join-Path $pyDir 'imageio_ffmpeg\binaries') -Filter 'ffmpeg-win-*.exe' |
        Select-Object -First 1
    if (-not $binary) { throw 'no ffmpeg binary in imageio-ffmpeg wheel' }
    $target = Join-Path $ToolRoot 'ffmpeg\bin'
    New-Item -ItemType Directory -Force -Path $target | Out-Null
    Copy-Item $binary.FullName (Join-Path $target 'ffmpeg.exe') -Force
    & (Join-Path $target 'ffmpeg.exe') -version | Select-Object -First 1
}

function Ensure-Lumenite {
    $shaderDir = Join-Path $RunRoot 'shaderpacks'
    New-Item -ItemType Directory -Force -Path $shaderDir | Out-Null
    $version = (Invoke-RestMethod 'https://api.modrinth.com/v2/project/lumenite-shaders/version') | Select-Object -First 1
    $file = $version.files | Where-Object { $_.primary } | Select-Object -First 1
    if (-not $file) { $file = $version.files | Select-Object -First 1 }
    $target = Join-Path $shaderDir $file.filename
    if (-not $Force -and (Test-Path $target)) {
        Write-Host "shader ok: $target"
    } else {
        Download-File $file.url $target
    }
    $lock = Join-Path $PromoRoot 'assets.lock.json'
    $payload = [ordered]@{
        shader = [ordered]@{
            project = 'lumenite-shaders'
            version = $version.version_number
            file = $file.filename
            sha512 = $file.hashes.sha512
            url = $file.url
        }
    }
    New-Item -ItemType Directory -Force -Path $PromoRoot | Out-Null
    $payload | ConvertTo-Json -Depth 5 | Set-Content -Path $lock -Encoding UTF8
    return $file.filename
}

function Write-TextFile([string]$Path, [string]$Content, [switch]$Overwrite) {
    if ((Test-Path $Path) -and -not ($Overwrite -or $Force)) {
        Write-Host "keep $Path"
        return
    }
    New-Item -ItemType Directory -Force -Path (Split-Path $Path) | Out-Null
    Set-Content -Path $Path -Value $Content -Encoding ASCII
    Write-Host "wrote $Path"
}

function Get-OfflineUuid([string]$Name) {
    $md5 = [System.Security.Cryptography.MD5]::Create()
    $hash = $md5.ComputeHash([Text.Encoding]::UTF8.GetBytes("OfflinePlayer:$Name"))
    $hash[6] = ($hash[6] -band 0x0F) -bor 0x30
    $hash[8] = ($hash[8] -band 0x3F) -bor 0x80
    return ([guid]::new($hash)).ToString()
}

# Loom picks a random "Player###" dev username on every launch, so op all of them;
# the capture harness needs /gamemode, /time, /weather and one /tp per shot.
function Ensure-Ops {
    $entries = 0..999 | ForEach-Object {
        $name = 'Player{0:D3}' -f $_
        [ordered]@{ uuid = (Get-OfflineUuid $name); name = $name; level = 4; bypassesPlayerLimit = $true }
    }
    $path = Join-Path $ServerRoot 'ops.json'
    New-Item -ItemType Directory -Force -Path $ServerRoot | Out-Null
    $entries | ConvertTo-Json -Depth 3 | Set-Content $path -Encoding UTF8
    Write-Host "wrote $path ($($entries.Count) entries)"
}

function Ensure-RunConfig([string]$ShaderFile) {
    Write-TextFile (Join-Path $ServerRoot 'eula.txt') "eula=true`n"
    Write-TextFile (Join-Path $ServerRoot 'server.properties') @"
online-mode=false
enforce-secure-profile=false
level-name=promo
level-seed=12345
spawn-protection=0
allow-flight=true
view-distance=12
simulation-distance=10
max-tick-time=-1
sync-chunk-writes=false
max-players=2
motd=IsparkTerrain promo
"@
    Write-TextFile (Join-Path $RunRoot 'options.txt') @"
version:3955
fullscreen:false
pauseOnLostFocus:false
maxFps:120
renderDistance:12
simulationDistance:10
bobView:false
fov:0.0
guiScale:2
gamma:1.0
renderClouds:"true"
"@
    Write-TextFile (Join-Path $RunRoot 'config\iris.properties') @"
shaderPack=$ShaderFile
enableShaders=true
"@
}

Ensure-Ffmpeg
$shader = Ensure-Lumenite
Ensure-RunConfig $shader
Ensure-Ops

Write-Host ''
Write-Host "ffmpeg : $Ffmpeg"
Write-Host "shader : run\shaderpacks\$shader"
Write-Host "run dir: $RunRoot"
Write-Host 'prepare: OK'
