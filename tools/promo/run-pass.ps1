# Run one capture pass: start the dev server, join it, shoot the shot list.
#
#   .\tools\promo\run-pass.ps1 -Pass 16x9
#   .\tools\promo\run-pass.ps1 -Pass still16x9 -Vanilla
#   .\tools\promo\run-pass.ps1 -Pass 16x9 -Server 127.0.0.1:25565
#
# -Server joins an already-running server (split cloud-server / local-GPU-client)
# instead of starting a local dev server.
# Outputs land in promo/clips/<pass>/ and promo/stills/<pass>/.

param(
    [ValidateSet('16x9', '9x16', 'still16x9', 'still9x16')]
    [string]$Pass = '16x9',
    [string]$ShotsFile = '',
    [switch]$Vanilla,
    [switch]$Local,
    [switch]$SkipBuild,
    [int]$TimeoutMinutes = 120,
    [string]$Server = '',
    [string]$RconHost = '',
    [ValidateRange(1, 65535)]
    [int]$RconPort = 25575,
    [string]$RconPassword = 'promo'
)

. (Join-Path $PSScriptRoot 'env.ps1')

$ErrorActionPreference = 'Stop'
if (-not $Ffmpeg) { throw 'ffmpeg missing; run tools\promo\prepare.ps1 first' }
if (-not $ShotsFile) { $ShotsFile = Join-Path $PromoRoot 'shots.json' }
if (-not (Test-Path $ShotsFile)) { throw "shot list missing: $ShotsFile" }
if ($Local -and $Server) { throw '-Local cannot be combined with -Server' }
if ($Server -and $Server -notmatch '^.+:\d+$') { throw '-Server must be HOST:PORT' }
if (-not $RconHost) {
    if ($Server) {
        $RconHost = ($Server -replace ':\d+$', '') -replace '^\[|\]$', ''
    } else {
        $RconHost = '127.0.0.1'
    }
}

# Two passes at once share the dev server port and each kills "new" java
# processes when it ends, which silently murders the other pass mid-shot.
# A PID scan races when both launches happen together, so take an atomic lock.
$lockPath = Join-Path (Split-Path (Split-Path $PSScriptRoot -Parent) -Parent) '.tmp\run-pass.lock'
New-Item -ItemType Directory -Force -Path (Split-Path $lockPath) | Out-Null
$lockStream = $null
for ($attempt = 0; $attempt -lt 3 -and -not $lockStream; $attempt++) {
    try {
        $lockStream = [System.IO.File]::Open($lockPath, 'CreateNew', 'Write', 'None')
    } catch {
        $owner = 0
        try { $owner = [int]((Get-Content $lockPath -ErrorAction Stop | Select-Object -First 1)) } catch { }
        $alive = $owner -gt 0 -and (Get-Process -Id $owner -ErrorAction SilentlyContinue)
        if ($alive) { throw "another run-pass.ps1 is already running (pid $owner); wait for it or stop it first" }
        Remove-Item $lockPath -Force -ErrorAction SilentlyContinue
    }
}
if (-not $lockStream) { throw 'could not acquire the run-pass lock' }
$lockBytes = [System.Text.Encoding]::ASCII.GetBytes("$PID")
$lockStream.Write($lockBytes, 0, $lockBytes.Length)
$lockStream.Flush()

$runShots = Join-Path $RunRoot 'promo-shots.json'
$doneFlag = Join-Path $PromoRoot 'capture\done.flag'
$readyFlag = Join-Path $RunRoot 'promo-ready.flag'
$serverLog = Join-Path $ServerRoot 'logs\latest.log'
Copy-Item $ShotsFile $runShots -Force
New-Item -ItemType Directory -Force -Path (Join-Path $RunRoot 'logs'), (Join-Path $ServerRoot 'logs') | Out-Null
New-Item -ItemType Directory -Force -Path (Split-Path $doneFlag) | Out-Null
Remove-Item $doneFlag, $readyFlag -ErrorAction SilentlyContinue
# The server only rotates its log once it actually starts; a stale log would let
# the readiness and join checks below match lines from the previous run.
Remove-Item $serverLog -ErrorAction SilentlyContinue

# Absolute paths are not required: the client's working directory is run\,
# so the shot list and output root are passed relative to it.
$props = @(
    '-Dissparkterrain.capture=promo-shots.json',
    '-Dissparkterrain.capture.out=..\promo',
    "-Dissparkterrain.capture.pass=$Pass"
)
if ($Local) {
    # -Local opens a copy of the dev server's save in singleplayer: the integrated
    # server streams chunks in-process, unlike the loopback socket that stalled.
    $props += '-Dissparkterrain.capture.world=promo'
} else {
    $serverAddress = if ($Server) { $Server } else { '127.0.0.1:25565' }
    $props += "-Dissparkterrain.capture.server=$serverAddress"
}
if ($Vanilla) { $props += '-Dissparkterrain.capture.vanilla=true' }
# h264_qsv ran out of memory after ~60 frames under the HQ shader load, so the
# software encoder is used: the virtual clock keeps output timing independent of
# how fast libx264 encodes.
$env:JAVA_TOOL_OPTIONS = $props -join ' '
$env:PATH = (Split-Path $Ffmpeg) + ';' + $env:PATH
Write-Host "JAVA_TOOL_OPTIONS=$env:JAVA_TOOL_OPTIONS"

if (-not $SkipBuild) {
    & $Gradle build @GradleArgs
    if ($LASTEXITCODE -ne 0) { throw 'gradle build failed' }
}

$before = @(Get-Process java -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Id)

if ($Local) {
    $saves = Join-Path $RunRoot 'saves'
    New-Item -ItemType Directory -Force -Path (Join-Path $saves 'promo') | Out-Null
    & robocopy (Join-Path $ServerRoot 'promo') (Join-Path $saves 'promo') /MIR /XF session.lock /NFL /NDL /NJH /NJS /NP | Out-Null
    $clientJob = Start-Job -ScriptBlock {
        param($gradle, $root, $arguments, $logPath)
        Set-Location $root
        & $gradle runClient @arguments *> $logPath
    } -ArgumentList $Gradle, $RepoRoot, $GradleArgs, (Join-Path $RunRoot 'logs\promo-client.out')
    Write-Host 'capturing (singleplayer)...'
    $clientDeadline = (Get-Date).AddMinutes($TimeoutMinutes)
    while ((Get-Date) -lt $clientDeadline) {
        if (Test-Path $doneFlag) { break }
        if ($clientJob.State -ne 'Running') { break }
        Start-Sleep -Seconds 3
    }
    $ok = Test-Path $doneFlag
    if ($ok) { Write-Host 'capture finished (done flag found)' } else { Write-Warning 'capture did not finish; inspect run-client\logs\latest.log' }
    Stop-Job $clientJob -ErrorAction SilentlyContinue
    Remove-Job $clientJob -Force -ErrorAction SilentlyContinue
    Get-Process java -ErrorAction SilentlyContinue |
        Where-Object { $before -notcontains $_.Id } |
        Stop-Process -Force -ErrorAction SilentlyContinue
    try { $lockStream.Dispose() } catch { }
    Remove-Item $lockPath -Force -ErrorAction SilentlyContinue
    if (-not $ok) { exit 1 }
    exit 0
}

$serverJob = $null
if (-not $Server) {
    $serverJob = Start-Job -ScriptBlock {
        param($gradle, $root, $arguments, $logPath)
        Set-Location $root
        & $gradle runServer @arguments *> $logPath
    } -ArgumentList $Gradle, $RepoRoot, $GradleArgs, (Join-Path $RunRoot 'logs\promo-server.out')

    Write-Host 'waiting for the dev server...'
    function Test-RconPort {
        $client = New-Object System.Net.Sockets.TcpClient
        try {
            $client.Connect($RconHost, $RconPort)
            return $true
        } catch {
            return $false
        } finally {
            $client.Dispose()
        }
    }

    $deadline = (Get-Date).AddMinutes(5)
    $ready = $false
    while ((Get-Date) -lt $deadline) {
        if ((Test-Path $serverLog) -and (Select-String -Path $serverLog -Pattern 'Done \(' -Quiet) -and (Test-RconPort)) {
            $ready = $true
            break
        }
        if ($serverJob.State -ne 'Running') { break }
        Start-Sleep -Seconds 3
    }
    if (-not $ready) {
        Stop-Job $serverJob -ErrorAction SilentlyContinue
        throw 'dev server did not reach Done ('
    }
}

$clientJob = Start-Job -ScriptBlock {
    param($gradle, $root, $arguments, $logPath)
    Set-Location $root
    & $gradle runClient @arguments *> $logPath
} -ArgumentList $Gradle, $RepoRoot, $GradleArgs, (Join-Path $RunRoot 'logs\promo-client.out')

if ($Server) {
    Write-Host 'capturing (remote server)...'
} else {
    Write-Host 'capturing...'
}

# The dev client picks a random username on every launch, so ops.json cannot
# grant it permission before the fact. Wait for the join line, then hand the
# player operator rights over RCON and only afterwards let the director shoot.
$player = $null
$joinDeadline = (Get-Date).AddMinutes(5)
if ($Server) {
    while ((Get-Date) -lt $joinDeadline) {
        $list = & $Py (Join-Path $PSScriptRoot 'rcon.py') --host $RconHost --port $RconPort --password $RconPassword --raw 'list' 2>$null
        if ($LASTEXITCODE -eq 0 -and $list) {
            $text = ($list | Out-String)
            if ($text -match 'online:\s*([A-Za-z0-9_]+)') { $player = $Matches[1]; break }
        }
        if ($clientJob.State -ne 'Running') { break }
        Start-Sleep -Seconds 2
    }
} else {
    while ((Get-Date) -lt $joinDeadline) {
        if (Test-Path $serverLog) {
            $match = Select-String -Path $serverLog -Pattern '([A-Za-z0-9_]+) joined the game' |
                Select-Object -Last 1
            if ($match) { $player = $match.Matches[0].Groups[1].Value; break }
        }
        if ($clientJob.State -ne 'Running') { break }
        Start-Sleep -Seconds 2
    }
}
if ($player) {
    Write-Host "granting operator to $player"
    & $Py (Join-Path $PSScriptRoot 'rcon.py') --host $RconHost --port $RconPort --password $RconPassword `
        "op $player" `
        "gamemode spectator $player" `
        'gamerule doDaylightCycle false' `
        'gamerule doWeatherCycle false' `
        'gamerule doMobSpawning false' `
        'gamerule randomTickSpeed 0' `
        'gamerule doFireTick false' `
        'gamerule sendCommandFeedback false' `
        'weather clear' `
        'time set 0'
    if ($LASTEXITCODE -ne 0) { Write-Warning 'some rcon commands failed; commands may be rejected' }
    New-Item -ItemType File -Force -Path $readyFlag | Out-Null
} else {
    Write-Warning 'no player joined; capture will never start'
}

if ($player) {
    $clientDeadline = (Get-Date).AddMinutes($TimeoutMinutes)
} else {
    # Nothing will ever start the capture, so do not sit here for the full timeout.
    $clientDeadline = Get-Date
}
while ((Get-Date) -lt $clientDeadline) {
    if (Test-Path $doneFlag) { break }
    if ($clientJob.State -ne 'Running') { break }
    Start-Sleep -Seconds 3
}

$ok = Test-Path $doneFlag
if ($ok) { Write-Host 'capture finished (done flag found)' } else { Write-Warning 'capture did not finish; inspect run\logs\latest.log' }

$jobs = @($clientJob)
if ($serverJob) { $jobs += $serverJob }
Stop-Job $jobs -ErrorAction SilentlyContinue
Remove-Job $jobs -Force -ErrorAction SilentlyContinue
Get-Process java -ErrorAction SilentlyContinue |
    Where-Object { $before -notcontains $_.Id } |
    Stop-Process -Force -ErrorAction SilentlyContinue
try { $lockStream.Dispose() } catch { }
Remove-Item $lockPath -Force -ErrorAction SilentlyContinue

if (-not $ok) { exit 1 }
