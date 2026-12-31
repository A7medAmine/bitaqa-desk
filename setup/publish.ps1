<#
.SYNOPSIS
Publishes a new version of Bitaqa Desk, of the phone app, or of both.

.DESCRIPTION
Raises the version, commits what changed, puts it on main and pushes the tag. GitHub then tests, builds and publishes it
(.github/workflows/release.yml), and this waits until that is done. Every installed copy offers the new version within a day,
so test before you publish. It asks before it changes anything.

If GitHub finds a mistake, nothing is published: correct it and run this again with the same version.

.EXAMPLE
.\setup\publish.ps1
Asks which versions to publish.

.EXAMPLE
.\setup\publish.ps1 -Desk 1.3.0 -Phone 1.1.0

.EXAMPLE
.\setup\publish.ps1 -Desk 1.3.0 -DryRun
Only looks and says what it would do.
#>
[CmdletBinding()]
param(
    [string]$Desk,         # new version of the PC program
    [string]$Phone,        # new version of the phone app
    [string]$PhoneFolder,  # where the phone app is, when it is not next to this repository
    [switch]$DryRun
)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
$root = Split-Path $PSScriptRoot -Parent

function Write-Step([string]$text) { Write-Host "`n== $text" -ForegroundColor Cyan }
function Confirm-Yes([string]$question) { (Read-Host "$question (y/n)") -match '^\s*y' }

# Invoke-Git <folder> <arguments>. Stops the script when git fails.
function Invoke-Git {
    $folder, $rest = $args
    & git -C $folder -c core.safecrlf=false @rest
    if ($LASTEXITCODE) { throw "git $($rest -join ' ') failed in $folder" }
}

function Read-Text([string]$path) { [IO.File]::ReadAllText($path) }
function Write-Text([string]$path, [string]$text) { [IO.File]::WriteAllText($path, $text, (New-Object Text.UTF8Encoding $false)) }

# What GitHub answers to anyone, or nothing when it is not there. Needs no sign-in.
function Get-Public([string]$path) {
    try { Invoke-RestMethod "https://api.github.com/repos/$path" -Headers @{ 'User-Agent' = 'publish' } -TimeoutSec 30 }
    catch {
        if ($_.Exception.Response -and [int]$_.Exception.Response.StatusCode -eq 404) { return $null }
        throw "GitHub can't be reached, or asks to wait: $($_.Exception.Message)"
    }
}

function Connect-GitHub {
    $said = & { $ErrorActionPreference = 'Continue'; gh auth status -h github.com 2>&1 | Out-String }
    if ($LASTEXITCODE) {
        Write-Host 'GitHub asks you to sign in. Follow the steps in the browser.'
        gh auth login -h github.com -p https -w -s workflow
        if ($LASTEXITCODE) { throw 'Not signed in' }
    } elseif ($said -match 'Token scopes' -and $said -notmatch "'workflow'") {
        Write-Host 'GitHub asks you once more: changes to the build steps need their own permission.'
        gh auth refresh -h github.com -s workflow
        if ($LASTEXITCODE) { throw 'The permission was not given' }
    }
}

# The phone app may be checked out in more than one folder (git worktree). Which one is to be published?
function Find-PhoneFolder {
    if ($PhoneFolder) { return (Resolve-Path $PhoneFolder).Path }
    $home1 = Join-Path (Split-Path $root -Parent) 'bitaqa-desk-app'
    if (-not (Test-Path $home1)) { throw "The phone app is not in $home1. Say where with -PhoneFolder" }
    $all = @(Invoke-Git $home1 worktree list --porcelain | Where-Object { $_ -like 'worktree *' } | ForEach-Object { $_.Substring(9) } | Where-Object { Test-Path $_ })
    if ($all.Count -lt 2) { return $home1 }
    Write-Host "`nThe phone app is in $($all.Count) folders:"
    $best = 1
    for ($i = 0; $i -lt $all.Count; $i++) {
        $branch = Invoke-Git $all[$i] rev-parse --abbrev-ref HEAD
        $changes = @(Invoke-Git $all[$i] status --porcelain).Count
        if ($changes -and $best -eq 1) { $best = $i + 1 }
        Write-Host "  $($i + 1)  $($all[$i])  (branch $branch, $changes changed files)"
    }
    $n = Read-Host "Which one is published? Enter = $best"
    if (-not $n) { $n = $best }
    if ($n -notmatch '^\d+$' -or [int]$n -lt 1 -or [int]$n -gt $all.Count) { throw "There is no folder $n" }
    return $all[[int]$n - 1]
}

$deskApp = @{
    Name = 'Bitaqa Desk'; Repo = 'A7medAmine/bitaqa-desk'; File = 'app/__init__.py'; Asset = 'BitaqaDesk-Setup-{0}.exe'
    Pattern = '(?m)^VERSION = "(\d+\.\d+\.\d+)"'
}
$phoneApp = @{
    Name = 'Bitaqa for Android'; Repo = 'A7medAmine/bitaqa-desk-app'; File = 'pubspec.yaml'; Asset = 'Bitaqa-{0}.apk'
    Pattern = '(?m)^version: *(\d+\.\d+\.\d+)\+(\d+)'
}

function Get-Version($app) {
    $m = [regex]::Match((Read-Text (Join-Path $app.Folder $app.File)), $app.Pattern)
    if (-not $m.Success) { throw "No version found in $($app.File)" }
    return $m
}

function Set-Version($app) {
    $m = Get-Version $app
    if ($m.Groups[1].Value -eq $app.Version) { return }
    # Android only takes an update whose second number is higher too
    $new = if ($app.File -eq 'pubspec.yaml') { "version: $($app.Version)+$([int]$m.Groups[2].Value + 1)" } else { "VERSION = `"$($app.Version)`"" }
    $path = Join-Path $app.Folder $app.File
    $text = Read-Text $path
    Write-Text $path ($text.Substring(0, $m.Index) + $new + $text.Substring($m.Index + $m.Length))
}

function Read-Version($app) {
    $now = (Get-Version $app).Groups[1].Value
    $release = Get-Public "$($app.Repo)/releases/latest"
    $last = if ($release) { $release.tag_name.TrimStart('v') } else { '0.0.0' }
    $next = if ([version]$now -gt [version]$last) { $now } else { $v = [version]$last; "$($v.Major).$($v.Minor + 1).0" }
    $said = Read-Host "$($app.Name): $last is published. New version? Enter = $next, - = leave it"
    if ($said -eq '-') { return '' }
    if ($said) { return $said.Trim() }
    return $next
}

# Everything that can be wrong, before anything is changed.
function Test-App($app) {
    Write-Step "$($app.Name) $($app.Version): looking"
    $folder = $app.Folder
    if ($app.Version -notmatch '^\d+\.\d+\.\d+$') { throw "$($app.Version) is not a version such as 1.3.0" }
    $app.Tag = "v$($app.Version)"
    $origin = Invoke-Git $folder config --get remote.origin.url
    if ($origin -notmatch "github\.com[:/]$([regex]::Escape($app.Repo))(\.git)?/?$") { throw "$folder belongs to $origin, not to $($app.Repo)" }
    $now = (Get-Version $app).Groups[1].Value
    if ([version]$now -gt [version]$app.Version) { throw "$($app.File) already says $now" }

    $release = Get-Public "$($app.Repo)/releases/latest"
    $app.Last = if ($release) { $release.tag_name } else { '' }
    if ($app.Last -and [version]$app.Version -le [version]$app.Last.TrimStart('v')) { throw "$($app.Last) is already published. Choose a higher version" }

    Invoke-Git $folder fetch --quiet origin main
    if ($app.Last) { Invoke-Git $folder fetch --quiet origin "refs/tags/$($app.Last):refs/tags/$($app.Last)" }
    & git -C $folder merge-base --is-ancestor origin/main HEAD
    if ($LASTEXITCODE) { throw "main on GitHub has commits that $folder does not have. Run: git -C `"$folder`" merge origin/main" }
    $app.Retry = [bool](Invoke-Git $folder ls-remote origin "refs/tags/$($app.Tag)")

    $app.Changes = @(Invoke-Git $folder -c core.quotepath=false status --porcelain --untracked-files=all)
    $secret = @($app.Changes | Where-Object { $_ -match '\.(jks|keystore|key|crt|pem|db|env)"?$|key\.properties|(^|[ /])\.env' })
    if ($secret) { throw "These must never be on GitHub:`n$($secret -join "`n")" }

    if ($app.File -eq 'app/__init__.py') { Test-Extension $app }
}

# The panel only tells people to restart the extension when its version is another one.
function Test-Extension($app) {
    $folder = $app.Folder
    $version = (Read-Text (Join-Path $folder 'extension/manifest.json') | ConvertFrom-Json).version
    if ((Read-Text (Join-Path $folder 'extension/fill.js')) -notmatch "VERSION = '$([regex]::Escape($version))'") {
        throw "extension/manifest.json says $version, extension/fill.js says something else"
    }
    if (-not $app.Last) { return }
    $changed = @(Invoke-Git $folder diff --name-only $app.Last extension) + @(Invoke-Git $folder ls-files --others --exclude-standard extension)
    $before = (Invoke-Git $folder show "$($app.Last):extension/manifest.json" | Out-String | ConvertFrom-Json).version
    if ($changed -and [version]$version -le [version]$before) {
        throw "The extension changed but still has version $before. Raise it in extension/manifest.json and extension/fill.js"
    }
}

function Show-Plan($app) {
    Write-Step "$($app.Name) $($app.Version), from $($app.Folder)"
    $last = if ($app.Last) { $app.Last } else { 'nothing' }
    Write-Host "Published until now: $last"
    if ($app.Retry) { Write-Host "$($app.Tag) is on GitHub but was never published: it is taken away and made again." -ForegroundColor Yellow }
    $commits = @(Invoke-Git $app.Folder log --oneline --no-decorate 'origin/main..HEAD')
    if ($commits) { Write-Host "Commits that are new on main:"; $commits | ForEach-Object { Write-Host "  $_" } }
    if ($app.Changes) { Write-Host 'Changes that are not committed yet, ALL of them go in:'; $app.Changes | ForEach-Object { Write-Host "  $_" } }
}

# What people read in the app before they update. Written in Notepad, starting from the commits.
function Read-Notes($app) {
    $file = Join-Path ([IO.Path]::GetTempPath()) "bitaqa-notes-$($app.Tag).txt"
    $hint = '>>> What is new in {0} {1}? Users read this before they update. Save and close. Lines with >>> are left out.'
    $old = if ($app.Retry) {
        Invoke-Git $app.Folder fetch --quiet --force origin "refs/tags/$($app.Tag):refs/tags/$($app.Tag)"
        Invoke-Git $app.Folder tag --list '--format=%(contents)' $app.Tag
    } else {
        $since = if ($app.Last) { "$($app.Last)..HEAD" } else { 'HEAD' }
        @($app.Message) + @(Invoke-Git $app.Folder log --no-merges '--format=%s' $since) | Where-Object { $_ } | ForEach-Object { '- ' + ($_ -replace '^\w+(\([^)]*\))?!?: *', '') }
    }
    Write-Text $file ((@($hint -f $app.Name, $app.Version) + @($old)) -join "`r`n")
    $editor = if ($env:EDITOR) { $env:EDITOR } else { 'notepad.exe' }
    Start-Process $editor "`"$file`""
    Read-Host "Write the notes of $($app.Name) $($app.Version), save them, then press Enter here" | Out-Null
    $text = ((Read-Text $file) -split '\r?\n' | Where-Object { $_ -notmatch '^>>>' }) -join "`n"
    if (-not $text.Trim()) { $text = "$($app.Name) $($app.Version)" }
    Write-Text $file ($text.Trim() + "`n")
    return $file
}

# The newest build of this tag. After a failed one, the same tag has more than one.
function Get-Run($app) { gh run list -R $app.Repo --workflow release.yml --branch $app.Tag --limit 1 --json databaseId --jq '.[0].databaseId // empty' }

function Publish-App($app) {
    $folder = $app.Folder
    Write-Step "$($app.Name) $($app.Version): sending to GitHub"
    Set-Version $app
    Invoke-Git $folder add --all
    if (Invoke-Git $folder status --porcelain) { Invoke-Git $folder commit --quiet -m $app.Message }

    # Signs in as gh does, only for these commands; the settings of git stay as they are.
    $as = '-c', 'credential.helper=', '-c', 'credential.helper=!gh auth git-credential'
    $before = Get-Run $app
    if ($LASTEXITCODE) { throw 'GitHub does not answer. Nothing was sent' }
    if ($app.Retry) { Invoke-Git $folder @as push --quiet origin ":refs/tags/$($app.Tag)" }
    Invoke-Git $folder tag --force --annotate --cleanup=whitespace --file $app.Notes $app.Tag
    Invoke-Git $folder @as push --atomic origin 'HEAD:refs/heads/main' "refs/tags/$($app.Tag)"

    Write-Step "$($app.Name) $($app.Version): GitHub tests and builds it. This takes several minutes"
    $run = $null
    for ($i = 0; $i -lt 30 -and (-not $run -or $run -eq $before); $i++) { Start-Sleep 4; $run = Get-Run $app }
    if (-not $run -or $run -eq $before) { throw "GitHub did not start building. Look at https://github.com/$($app.Repo)/actions" }
    gh run watch $run -R $app.Repo --interval 15 --exit-status
    if ($LASTEXITCODE) {
        throw "Not published. What went wrong: gh run view $run -R $($app.Repo) --log-failed`nCorrect it, then run this again with the same version."
    }

    $release = Get-Public "$($app.Repo)/releases/latest"
    $name = $app.Asset -f $app.Version
    $asset = $release.assets | Where-Object { $_.name -eq $name }
    if ($release.tag_name -ne $app.Tag -or -not $asset -or $asset.digest -notmatch '^sha256:') {
        throw "GitHub finished, but installed copies would not find $name. Look at https://github.com/$($app.Repo)/releases"
    }
    Write-Host "Published: $($release.html_url)" -ForegroundColor Green
}

$encoding = $null
try { $encoding = [Console]::OutputEncoding; [Console]::OutputEncoding = New-Object Text.UTF8Encoding $false } catch { $encoding = $null }
try {
    foreach ($tool in 'git', 'gh') { if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) { throw "$tool is not installed" } }
    $ask = -not $Desk -and -not $Phone
    $deskApp.Folder = $root
    if ($ask) { $Desk = Read-Version $deskApp }
    if ($ask -or $Phone) { $phoneApp.Folder = Find-PhoneFolder }
    if ($ask) { $Phone = Read-Version $phoneApp }
    $deskApp.Version, $phoneApp.Version = $Desk, $Phone

    # Bitaqa Desk first: the tests of the phone app run against the one on main.
    $apps = @($deskApp, $phoneApp | Where-Object { $_.Version })
    if (-not $apps) { Write-Host 'Nothing to publish.'; return }
    foreach ($app in $apps) { Test-App $app }
    foreach ($app in $apps) { Show-Plan $app }
    if ($DryRun) { Write-Host "`nOnly looked. Nothing was changed." -ForegroundColor Green; return }

    if (-not (Confirm-Yes "`nPublish this for everyone?")) { Write-Host 'Nothing was changed.'; return }
    Connect-GitHub
    foreach ($app in $apps) {
        $app.Message = "feat: $($app.Name) $($app.Version)"
        if ($app.Changes) {
            $said = Read-Host "$($app.Name), message of the commit? Enter = $($app.Message)"
            if ($said) { $app.Message = $said }
        }
        $app.Notes = Read-Notes $app
    }
    foreach ($app in $apps) { Publish-App $app }
    Write-Host "`nDone. Installed copies offer it within a day, or at once with Look for updates." -ForegroundColor Green
} catch {
    Write-Host "`n$($_.Exception.Message)" -ForegroundColor Red
    exit 1
} finally {
    if ($encoding) { [Console]::OutputEncoding = $encoding }
}
