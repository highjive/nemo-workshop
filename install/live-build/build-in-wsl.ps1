# Build the NemoIso image from this repository's HEAD, in WSL, in one go.
#
#   powershell -ExecutionPolicy Bypass -File install\live-build\build-in-wsl.ps1 [-BuildArgs --no-music]
#
# Written 2026-12-07 after one evening of builds lost to the glue around them:
# hand-quoted one-liners mangled by PowerShell -> wsl -> bash (twice), an
# "exit=0" printed for a build that had failed, a too-big image written over
# the last good one, and a build stopped when the PC was switched off.
#
# So this script: refuses to build with uncommitted changes (the image is made
# from a commit), brings the WSL clone to exactly HEAD, runs build-iso.sh from
# a script file (no quoting), keeps the PC from sleeping while it runs, builds
# to NemoIso.new.iso and replaces NemoIso.iso only when the build succeeded,
# and writes NemoIso.commit.txt beside it. The full log is copied to
# C:\Nemo\dist\build-iso.log. Switching the PC off still stops it.
param(
    [string]$Repo = "C:\Nemo\app",
    [string]$Out = "C:\Nemo\dist\NemoIso.iso",
    [string]$Distro = "Debian",
    [string]$Clone = "/root/nemo/app",
    [string[]]$BuildArgs = @()
)
$ErrorActionPreference = "Stop"

function ConvertTo-WslPath([string]$p) {
    $full = [IO.Path]::GetFullPath($p)
    "/mnt/" + $full.Substring(0, 1).ToLower() + $full.Substring(2).Replace("\", "/")
}

$dirty = git -C $Repo status --porcelain -- nemo tests install docs tools CLAUDE.md NemoDoc.ps1
if ($dirty) { throw "uncommitted changes: the image is built from a commit. Commit first:`n$($dirty -join "`n")" }
$commit = (git -C $Repo rev-parse --short HEAD).Trim()
$new = [IO.Path]::ChangeExtension($Out, ".new.iso")
$log = Join-Path (Split-Path $Out) "build-iso.log"
if (Test-Path $new) { Remove-Item $new -Force }

$lines = @(
    "set -u",
    "cd '$Clone' || exit 20",
    "git pull -q --ff-only || exit 21",
    "got=`$(git rev-parse --short HEAD)",
    "[ `"`$got`" = '$commit' ] || { echo `"the WSL clone is at `$got, not $commit`" >&2; exit 22; }",
    "bash install/live-build/build-iso.sh --out '$(ConvertTo-WslPath $new)' $($BuildArgs -join ' ') > /root/build-$commit.log 2>&1",
    "rc=`$?",
    "cp /root/build-$commit.log '$(ConvertTo-WslPath $log)'",
    "grep -E '^squashfs:|FAT32|^Written' /root/build-$commit.log",
    "[ `$rc -eq 0 ] || tail -n 15 /root/build-$commit.log",
    "exit `$rc"
)
$script = Join-Path $env:TEMP "nemo-build-in-wsl.sh"
[IO.File]::WriteAllText($script, ($lines -join "`n") + "`n", (New-Object Text.UTF8Encoding $false))

# Keep the PC awake (not the screen) while the build runs.
Add-Type -Namespace Nemo -Name Power -MemberDefinition '[DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint esFlags);'
$ES_CONTINUOUS = [uint32]"0x80000000"; $ES_SYSTEM_REQUIRED = [uint32]1
[Nemo.Power]::SetThreadExecutionState($ES_CONTINUOUS -bor $ES_SYSTEM_REQUIRED) | Out-Null
$start = Get-Date
try {
    "building $commit in WSL ($Distro); log: $log"
    & wsl.exe -d $Distro -u root -- bash (ConvertTo-WslPath $script)
    $rc = $LASTEXITCODE
} finally {
    [Nemo.Power]::SetThreadExecutionState($ES_CONTINUOUS) | Out-Null
    Remove-Item $script -Force -ErrorAction SilentlyContinue
}
$took = [math]::Round(((Get-Date) - $start).TotalMinutes)
if ($rc -ne 0 -or -not (Test-Path $new)) {
    if (Test-Path $new) { Remove-Item $new -Force }
    throw "the build of $commit failed (exit $rc) after $took min; $Out is unchanged. Log: $log"
}
Move-Item $new $Out -Force
$sha = (Get-FileHash $Out -Algorithm SHA256).Hash.ToLower()
Set-Content -Path ([IO.Path]::ChangeExtension($Out, ".commit.txt")) -Value "$commit $sha" -Encoding utf8
"built $commit in $took min: $Out, $([math]::Round((Get-Item $Out).Length/1GB,2)) GB, sha256 $sha"
