# Put a NemoIso image's files on the Rufus-made stick, file by file.
#
#   powershell -ExecutionPolicy Bypass -File install\live-build\write-stick.ps1 [-DryRun]
#
# Kept as they are: NemoData (the owner's work), bench, Nemo (dist and the
# Composer's music models), Rufus's ldlinux.sys and autorun files, chkdsk's
# FOUND.* folders, System Volume Information. Nothing on the stick is deleted.
#
# Before anything is written (2026-12-07, a read-only chkdsk found 22 lost
# cluster chains on the stick): the stick must be labelled NEMOISO, its file
# system must check clean, no file of the image may be 4 GiB or more (FAT32),
# and the files that differ must fit in the room left. Every file copied is
# then read back and checked by sha256 against the image.
param(
    [string]$Iso = "C:\Nemo\dist\NemoIso.iso",
    [string]$Stick = "D:\",
    [switch]$DryRun,
    [switch]$SkipCheck
)
$ErrorActionPreference = "Stop"
$letter = $Stick.Substring(0, 1)
$vol = Get-Volume -DriveLetter $letter
if ($vol.FileSystemLabel -ne "NEMOISO") { throw "${letter}: is labelled '$($vol.FileSystemLabel)', not NEMOISO" }
if (-not (Test-Path $Iso)) { throw "no image at $Iso" }

if (-not $SkipCheck) {
    # Read-only: chkdsk without /f changes nothing. 0 means clean.
    $report = chkdsk "${letter}:" 2>&1
    if ($LASTEXITCODE -ne 0) {
        $report | Select-String -Pattern "lost|recoverable|problems|errors" | ForEach-Object { "  chkdsk: $($_.Line.Trim())" }
        throw "the stick's file system has problems (chkdsk exit $LASTEXITCODE). In a terminal run as administrator: chkdsk ${letter}: /f   then run this again."
    }
    "chkdsk ${letter}: clean"
}

$keep = @("NemoData", "bench", "Nemo", "System Volume Information", "ldlinux.sys", "autorun.inf", "autorun.ico")
$img = Mount-DiskImage -ImagePath $Iso -PassThru
try {
    $src = ($img | Get-Volume).DriveLetter + ":\"
    $files = Get-ChildItem $src -Recurse -File -Force
    $big = $files | Where-Object { $_.Length -ge 4GB }
    if ($big) { throw "too big for FAT32: $($big.FullName -join ', ')" }

    # First pass: what differs, and does it fit.
    $todo = @(); $same = 0; $grow = 0
    foreach ($f in $files) {
        $rel = $f.FullName.Substring($src.Length)
        $top = $rel.Split("\")[0]
        if ($keep -contains $top -or $top -like "FOUND.*") { "kept as it is: $rel"; continue }
        $dst = Join-Path $Stick $rel
        $h = (Get-FileHash $f.FullName -Algorithm SHA256).Hash
        $old = 0
        if (Test-Path $dst) {
            $old = (Get-Item $dst -Force).Length
            if ($old -eq $f.Length -and (Get-FileHash $dst -Algorithm SHA256).Hash -eq $h) { $same++; continue }
        }
        $todo += [pscustomobject]@{ File = $f; Rel = $rel; Dst = $dst; Hash = $h }
        $grow += $f.Length - $old
    }
    $free = (Get-Volume -DriveLetter $letter).SizeRemaining
    "image: $($files.Count) files; $($todo.Count) to copy, $same already the same; " +
        "the stick grows by $([math]::Round($grow/1MB)) MB of $([math]::Round($free/1MB)) MB free"
    if ($grow -gt $free) { throw "not enough room on the stick: $([math]::Round($grow/1MB)) MB more needed, $([math]::Round($free/1MB)) MB free" }

    foreach ($t in $todo) {
        "copy: $($t.Rel) ($([math]::Round($t.File.Length/1MB,1)) MB)"
        if ($DryRun) { continue }
        New-Item -ItemType Directory -Force (Split-Path $t.Dst) | Out-Null
        if (Test-Path $t.Dst) { Set-ItemProperty $t.Dst -Name IsReadOnly -Value $false }
        Copy-Item $t.File.FullName $t.Dst -Force
        $back = (Get-FileHash $t.Dst -Algorithm SHA256).Hash
        if ($back -ne $t.Hash) { throw "hash differs after copying $($t.Rel)" }
    }
    if ($DryRun) { "dry run: nothing written" }
    else { "copied $($todo.Count), already the same $same, every copy checked by sha256" }
} finally {
    Dismount-DiskImage -ImagePath $Iso | Out-Null
}
