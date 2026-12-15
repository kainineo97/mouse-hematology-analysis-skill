# Copy only the portable skill. TargetDir is a parent skills directory.
[CmdletBinding()]
param([string]$TargetDir)

$ErrorActionPreference = "Stop"
$Source = (Get-Item -LiteralPath (Join-Path $PSScriptRoot "..")).FullName
$SkillName = "mouse-hematology-analysis"
$Parts = @("SKILL.md", "agents", "references", "scripts", "assets", "examples")
$Skip = @(".git", ".worktrees", ".test_tmp", "__pycache__", ".pytest_cache", "output", "outputs")

function Copy-SkillItem {
    param([string]$From, [string]$To)
    $Entry = Get-Item -Force -LiteralPath $From
    if ($Entry.Name -in $Skip -or $Entry.Name -match '\.(pyc|tmp)$' -or
        ($Entry.Attributes -band [IO.FileAttributes]::ReparsePoint)) { return }
    if (Test-Path -LiteralPath $To) {
        $Existing = Get-Item -Force -LiteralPath $To
        if ($Existing.Attributes -band [IO.FileAttributes]::ReparsePoint) {
            throw "Refusing to write through a link: $To"
        }
    }
    if ($Entry.PSIsContainer) {
        [IO.Directory]::CreateDirectory($To) | Out-Null
        foreach ($Child in Get-ChildItem -LiteralPath $From -Force) {
            Copy-SkillItem -From $Child.FullName -To (Join-Path $To $Child.Name)
        }
    } else {
        Copy-Item -LiteralPath $From -Destination $To -Force
    }
}

if ($TargetDir) {
    $Targets = @($TargetDir)
} else {
    $Targets = @(
        foreach ($Location in ".codex/skills", ".gemini/config/skills", ".agents/skills", ".claude/skills") {
            $Candidate = Join-Path $HOME $Location
            if (Test-Path -LiteralPath $Candidate -PathType Container) { $Candidate }
        }
    )
}
if (-not $Targets) { throw "No existing skills directory found. Specify -TargetDir PATH." }
foreach ($Target in $Targets) {
    $Root = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Target)
    $Dest = Join-Path $Root $SkillName
    if ($Dest -eq $Source -or $Dest.StartsWith($Source + [IO.Path]::DirectorySeparatorChar,
                                              [StringComparison]::OrdinalIgnoreCase)) {
        throw "Choose a skills directory outside the source tree."
    }
    if ((Test-Path -LiteralPath $Dest) -and
        ((Get-Item -LiteralPath $Dest -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw "Refusing to install through a link: $Dest"
    }
    [IO.Directory]::CreateDirectory($Dest) | Out-Null
    foreach ($Part in $Parts) {
        Copy-SkillItem -From (Join-Path $Source $Part) -To (Join-Path $Dest $Part)
    }
    Write-Output "Installed $Dest"
}
