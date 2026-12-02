# Set up branch national-data and its ruleset R-N (ADR 0013 decision 6; docs/tasks/daylight-national.md D1 and D-ISO
# nit e; docs/ops/u3-positive-control.md "national-data"; runbook docs/ops/digest-switch-on.md step 1). Brian runs
# this one; scripts/national-data-setup.sh is its tested bash twin (same writes, same checks, same lines). Brian's PC
# only: ruleset writes are his (U3-0 = no), so it refuses to run in a cloud session or CI, except -Seed, which reads
# and writes nothing on GitHub.
#
# The seed: one parentless commit whose tree is exactly data/national/health.json "{}\n" and
#   data/national/proposals.json "[]\n" (what the national CLI writes for a directory with nothing to read), built
#   from git alone (hash-object, a temporary index, write-tree, commit-tree) with a fixed author, committer, date and
#   message, so every machine builds the same commit. national-update.yml's gate accepts it only while its listing's
#   sha256 (git ls-tree -r -z <seed> -- data) equals the gate's NATIONAL_DATA_SEED_DIGEST, so this refuses unless the
#   tree, the commit and the listing digest equal the pins below and main's national-update.yml pins that digest.
#   (Here the listing's bytes are rebuilt from git ls-tree -r's lines, each followed by a NUL: the same bytes as -z for
#   the seed's two plain ASCII paths, and the pinned tree sha fixes them anyway; no raw-byte pipe under 5.1.)
# Writes, in this order (each only if missing; a re-run changes nothing that is already right):
#   R-N  scripts\national-data-ruleset.json   national-data: no deletion, no force push, no bypass (created, or updated
#        if one of that name differs: that is how Brian restores it after lifting it for a reset)
#   the branch national-data at the seed, pushed as a new branch (never forced). The ruleset goes first, so the branch
#        is never on GitHub without it (records-data's seed had that window: data-off-main/seed-window).
# Refuses, changing nothing: a cloud session or CI; an origin (fetch or push URL, as git expands it) that is not
#   github.com/gn0sh/clarksville-records (git reads main and pushes the seed there; gh writes that repository); a seed that differs from the pins; main's pin not this seed's
#   digest; a scripts\national-data-ruleset.json that is not main's copy, or that is not exactly "no deletion, no force
#   push, no bypass, national-data only"; gh signed in as anyone but gn0sh; more than one ruleset of R-N's name, or one
#   that is not for branch national-data alone (never written over); a national-data whose history does not start at the seed (its one
#   root commit must be the seed: anything else is the team's to check, and a reset is Brian's, hard stop 2); a failed
#   read.
# Then it reads everything back: exactly one ruleset of R-N's name, equal to the file; the rules on national-data, from
#   every ruleset, exactly deletion and non_fast_forward (any other rule could stop the national update's fast-forward
#   push); national-data the seed, or commits on it that the gate accepts: only the national collector's files, and a
#   listing attested by national-update.yml on main from a commit on main's first-parent line (the gate's own check;
#   a head this run cannot show that for is NOT OK: the gate decides). A ruleset read without its bypass_actors (an
#   answer to a caller without admin rights), or any other refused or failed read, is NOT OK.
# After this run's own writes, each read that confirms one is read until it shows what was written (up to 10 reads,
#   3 s apart: docs/architecture/read-after-write-invariant.md); with -Check every read is read once.
# -Check: no writes on GitHub, only the checks. -Seed: only the seed and main's pin (git fetch of main; nothing on
#   GitHub read through gh, nothing pushed), allowed in a cloud session.
# The seed's objects and the fetched refs refs/national-setup/main and refs/national-setup/national-data are written to
# this checkout's own repository only.
# Exit: 0 OK; 1 refused or NOT OK, with nothing changed on GitHub by this run; 2 stopped or NOT OK after this run
#   changed something on GitHub (the last lines say what).
#
# Needs: git, GitHub CLI (winget install GitHub.cli) signed in as gn0sh (gh auth login), and git able to push to
#   origin (as for the cutover's records-data seed).
# Run (PowerShell, in the repository folder, on main; local scripts are allowed in Settings > For developers, never
#   with an execution-policy bypass):
#   powershell -NoProfile -File scripts\national-data-setup.ps1 [-Check | -Seed]
# No double quotes are passed to gh (Windows PowerShell 5.1 mangles them): strings come in through $ENV.
# Named parameters only: an unknown or .sh-style argument (--check) stops here, never binds to a parameter by position
# (data-off-main/ps-unknown-args).
[CmdletBinding(PositionalBinding = $false)]
param([switch]$Check, [switch]$Seed)
$ErrorActionPreference = 'Continue'   # 'Stop' turns gh's stderr into errors in PowerShell 5.1; exit codes are checked
# Any error PowerShell itself raises and nothing here catches (a runtime error, not a native command's exit code) ends
# the run NOT OK, never with exit 0: without this, such an error ended a -File run with git's last exit code, 0
# (national-setup/ps1-fails-under-pwsh). The finally block at the end has already removed the temporary folder.
trap {
    Write-Host "STOPPED ($([DateTime]::UtcNow.ToString('yyyy-MM-ddTHH:mm:ssZ'))): a PowerShell error this script does not expect: $_"
    if ($script:changed -or $script:writing) {
        Write-Host ('This run changed: ' + $(if ($script:changed) { $script:changed } else { 'nothing it could confirm' }) + '.')
        Write-Host 'NOT OK: run this again with -Check; send this output to the team.'
        exit 2
    }
    Write-Host 'NOT OK: nothing was changed on GitHub. Send this output to the team.'
    exit 1
}
$script:changed = ''
$script:writing = $false
if ($Check -and $Seed) { Write-Host 'Usage: powershell -NoProfile -File scripts\national-data-setup.ps1 [-Check | -Seed]'; exit 1 }
$repo = 'gn0sh/clarksville-records'
$owner = 'gn0sh'
$branch = 'national-data'
$rsfile = Join-Path $PSScriptRoot 'national-data-ruleset.json'
# The pins (the same values in the .sh twin; a test keeps SEED_DIGEST equal to national-update.yml's
# NATIONAL_DATA_SEED_DIGEST and rebuilds the tree and the commit with git):
$SEED_DIGEST = 'daf2f7c6e65e95d605b37b567eb7084337b9a27c4651b2ded3fb70ab291dcdd8'   # sha256 of git ls-tree -r -z <seed> -- data
$SEED_TREE = '33c4c281823987d03598934ef17c735602c00e76'
$SEED_COMMIT = '3eba78a54bd4ab88fbbe49affa9992dcaadc38d7'
$SEED_WHO = 'clarksville-records'
$SEED_EMAIL = 'seed@national-data.invalid'
$SEED_DATE = '1795132800 +0000'   # 2026-11-20T00:00:00Z
$SEED_MSG = 'national-data seed: data/national/health.json {} and proposals.json [] (ADR 0013 decision 6)'
$utf8 = New-Object Text.UTF8Encoding $false
$ascii = [Text.Encoding]::ASCII
function Refuse([string]$m) { Write-Host "REFUSED: $m. Nothing was changed on GitHub."; exit 1 }
if (-not $Seed) {
    foreach ($v in @('CLAUDE_CODE_REMOTE', 'GITHUB_ACTIONS', 'CI')) {
        if ([Environment]::GetEnvironmentVariable($v)) {
            Refuse "$v is set: national-data-setup runs only from Brian's PC (ruleset writes are his; -Seed runs anywhere)"
        }
    }
}
$gitCmd = Get-Command git -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $gitCmd) { Refuse 'git not found: install it, then run this again' }
$gitExe = $gitCmd.Source
# git's stdout lines into $script:gitOut and its exit code into $script:gitCode; $true on exit 0. Every value read
# here is ASCII (shas, ref names, the seed's listing lines, the workflow's pin line).
function GitDo([string[]]$GitArgs) {
    $script:gitOut = @(& $gitExe @GitArgs)
    $script:gitCode = $LASTEXITCODE
    return ($script:gitCode -eq 0)
}
if (-not (GitDo @('rev-parse', '--show-toplevel')) -or $script:gitOut.Count -ne 1) { Refuse 'run this inside the clarksville-records checkout' }
$top = [string]$script:gitOut[0]
try { Set-Location -LiteralPath $top -ErrorAction Stop } catch { Refuse "could not enter $top" }
# origin is this repository (national-setup/origin-not-pinned): git fetches main's pin and pushes the seed to origin,
# while gh reads and writes $repo, so every fetch and push URL (insteadOf and pushInsteadOf expanded) must be it
$originRe = '^(git@github\.com:|https://github\.com/|ssh://git@github\.com/)gn0sh/clarksville-records(\.git)?/?$'
foreach ($how in @('fetch URL', 'push URL')) {
    if ($how -ceq 'fetch URL') { $ok = GitDo @('remote', 'get-url', '--all', 'origin') } else { $ok = GitDo @('remote', 'get-url', '--push', '--all', 'origin') }
    if (-not $ok -or $script:gitOut.Count -lt 1) { Refuse "this checkout has no remote origin: run this in a clone of github.com/$repo" }
    foreach ($u in $script:gitOut) {
        if ([string]$u -cnotmatch $originRe) { Refuse "origin's $how is '$u', not github.com/${repo}: run this in a clone of github.com/$repo" }
    }
}
$work = Join-Path ([IO.Path]::GetTempPath()) ('national-setup-' + [Guid]::NewGuid().ToString('N'))
try { New-Item -ItemType Directory -Path $work -ErrorAction Stop | Out-Null } catch { Refuse 'could not make a temporary folder' }
# Everything after this runs inside try, so the finally block at the end removes $work on every exit (an exit, a
# Refuse or Stopped, an error, Ctrl+C), as the .sh's EXIT trap does. Not indented, so the shared helpers keep the text
# the tests compare with protect-main's.
try {
function Sha256Hex([byte[]]$b) {
    $h = [Security.Cryptography.SHA256]::Create().ComputeHash($b)
    return (-join @($h | ForEach-Object { $_.ToString('x2') }))
}

# ---------------------------------------------------------------------------------------------- the seed (git only)
function SetEnv([string]$name, $value) {   # $null removes it
    if ($null -eq $value) { Remove-Item -LiteralPath "Env:$name" -ErrorAction SilentlyContinue }
    else { Set-Item -LiteralPath "Env:$name" -Value $value }
}
function BuildSeed {   # sets $script:seedTree, $script:seedSha and $script:seedDigest; $false on any failure
    $hf = Join-Path $work 'health.json'; $pf = Join-Path $work 'proposals.json'
    [IO.File]::WriteAllBytes($hf, [byte[]](0x7B, 0x7D, 0x0A))   # {} and a newline
    [IO.File]::WriteAllBytes($pf, [byte[]](0x5B, 0x5D, 0x0A))   # [] and a newline
    if (-not (GitDo @('hash-object', '-w', '--no-filters', $hf)) -or $script:gitOut.Count -ne 1) { return $false }
    $h = [string]$script:gitOut[0]
    if (-not (GitDo @('hash-object', '-w', '--no-filters', $pf)) -or $script:gitOut.Count -ne 1) { return $false }
    $p = [string]$script:gitOut[0]
    $names = @('GIT_INDEX_FILE', 'GIT_AUTHOR_NAME', 'GIT_AUTHOR_EMAIL', 'GIT_AUTHOR_DATE', 'GIT_COMMITTER_NAME', 'GIT_COMMITTER_EMAIL', 'GIT_COMMITTER_DATE')
    $saved = @{}
    foreach ($n in $names) { $saved[$n] = [Environment]::GetEnvironmentVariable($n) }
    try {
        SetEnv 'GIT_INDEX_FILE' (Join-Path $work 'seed.index')
        if (-not (GitDo @('update-index', '--add', '--cacheinfo', "100644,$h,data/national/health.json"))) { return $false }
        if (-not (GitDo @('update-index', '--add', '--cacheinfo', "100644,$p,data/national/proposals.json"))) { return $false }
        if (-not (GitDo @('write-tree')) -or $script:gitOut.Count -ne 1) { return $false }
        $script:seedTree = [string]$script:gitOut[0]
        SetEnv 'GIT_INDEX_FILE' $saved['GIT_INDEX_FILE']
        foreach ($n in @('GIT_AUTHOR_NAME', 'GIT_COMMITTER_NAME')) { SetEnv $n $SEED_WHO }
        foreach ($n in @('GIT_AUTHOR_EMAIL', 'GIT_COMMITTER_EMAIL')) { SetEnv $n $SEED_EMAIL }
        foreach ($n in @('GIT_AUTHOR_DATE', 'GIT_COMMITTER_DATE')) { SetEnv $n $SEED_DATE }
        if (-not (GitDo @('-c', 'commit.gpgSign=false', '-c', 'i18n.commitEncoding=UTF-8', 'commit-tree', '--no-gpg-sign', $script:seedTree, '-m', $SEED_MSG)) -or $script:gitOut.Count -ne 1) { return $false }
        $script:seedSha = [string]$script:gitOut[0]
    } finally {
        foreach ($n in $names) { SetEnv $n $saved[$n] }
    }
    if (-not (GitDo @('ls-tree', '-r', $script:seedSha, '--', 'data'))) { return $false }
    $listing = ''
    foreach ($l in $script:gitOut) {
        if ([string]$l -cnotmatch '^[0-9]{6} blob [0-9a-f]{40}\t[A-Za-z0-9./_-]+$') { return $false }   # plain paths only
        $listing += [string]$l + [char]0
    }
    $script:seedDigest = Sha256Hex ($ascii.GetBytes($listing))
    return $true
}
if (-not (BuildSeed)) { Refuse 'could not build the seed commit with git' }
Write-Host "Seed: commit $($script:seedSha), tree $($script:seedTree), listing sha256 $($script:seedDigest) (git ls-tree -r -z <seed> -- data)."
if ($script:seedTree -cne $SEED_TREE) { Refuse "the seed's tree is $($script:seedTree), not the pinned $SEED_TREE" }
if ($script:seedDigest -cne $SEED_DIGEST) { Refuse "the seed's listing sha256 is $($script:seedDigest), not the pinned $SEED_DIGEST" }
if ($script:seedSha -cne $SEED_COMMIT) { Refuse "git built the seed commit $($script:seedSha), not the pinned $SEED_COMMIT (a git setting changed the commit; send this output to the team)" }
# main's pin: exactly one env line NATIONAL_DATA_SEED_DIGEST: "<64 hex>" in main's national-update.yml (anchored, so
# the bash "${NATIONAL_DATA_SEED_DIGEST:-}" lines never count)
if (-not (GitDo @('fetch', '-q', '--no-tags', 'origin', '+refs/heads/main:refs/national-setup/main'))) { Refuse 'could not fetch main from origin' }
if (-not (GitDo @('rev-parse', '--verify', '-q', 'refs/national-setup/main^{commit}')) -or $script:gitOut.Count -ne 1) { Refuse 'could not read the fetched main' }
$mainSha = [string]$script:gitOut[0]
if (-not (GitDo @('show', 'refs/national-setup/main:.github/workflows/national-update.yml'))) { Refuse "main ($mainSha) has no .github/workflows/national-update.yml" }
$pinLines = @($script:gitOut | Where-Object { [string]$_ -cmatch '^\s*NATIONAL_DATA_SEED_DIGEST:' })
$pin = ''
if ($pinLines.Count -eq 1 -and [string]$pinLines[0] -cmatch '^\s*NATIONAL_DATA_SEED_DIGEST:\s*"([0-9a-f]{64})"') { $pin = $Matches[1] }
if (-not $pin) { Refuse "main ($mainSha)'s national-update.yml pins no single 64-hex NATIONAL_DATA_SEED_DIGEST" }
Write-Host "Main ($mainSha) pins NATIONAL_DATA_SEED_DIGEST $pin."
if ($pin -cne $SEED_DIGEST) { Refuse "main's national-update.yml pins $pin, not this seed's ${SEED_DIGEST}: the gate would refuse this seed" }
if ($Seed) {
    Write-Host "OK: the seed is commit $SEED_COMMIT and its listing sha256 equals main's NATIONAL_DATA_SEED_DIGEST (nothing was pushed; nothing on GitHub was written)."
    exit 0
}

# The one whitelist (the same as scripts\protect-main.ps1): every comparison goes through it.
function Wl($o) {
    $actors = @(foreach ($a in $o.bypass_actors) {
        [ordered]@{ actor_id = $a.actor_id; actor_type = $a.actor_type; bypass_mode = $a.bypass_mode } })
    $actors = @($actors | Sort-Object -Property @{ Expression = { [string]$_.actor_type } }, @{ Expression = { [int64]$_.actor_id } }, @{ Expression = { [string]$_.bypass_mode } })
    $rules = @(foreach ($x in $o.rules) {
        if ($null -eq $x.parameters) { [ordered]@{ type = $x.type } }
        else { [ordered]@{ type = $x.type; parameters = $x.parameters } } })
    $rules = @($rules | Sort-Object -Property @{ Expression = { [string]$_.type } })
    return [ordered]@{ name = $o.name; target = $o.target; enforcement = $o.enforcement; conditions = $o.conditions;
                       bypass_actors = $actors; rules = $rules }
}
# A canonical text of a value (keys sorted), for exact comparisons.
function Canon($v) {
    if ($null -eq $v) { return 'null' }
    if ($v -is [bool]) { if ($v) { return 'true' } else { return 'false' } }
    if ($v -is [string]) { return '"' + $v.Replace('\', '\\').Replace('"', '\"') + '"' }
    if ($v -is [System.Collections.IDictionary]) {
        $keys = @(@($v.Keys | ForEach-Object { [string]$_ }) | Sort-Object -CaseSensitive)
        return '{' + (@(foreach ($k in $keys) { (Canon $k) + ':' + (Canon $v[$k]) }) -join ',') + '}'
    }
    if ($v -is [System.Management.Automation.PSCustomObject]) {
        $keys = @(@($v.PSObject.Properties | ForEach-Object { $_.Name }) | Sort-Object -CaseSensitive)
        return '{' + (@(foreach ($k in $keys) { (Canon $k) + ':' + (Canon $v.$k) }) -join ',') + '}'
    }
    if ($v -is [System.Collections.IEnumerable]) { return '[' + (@(foreach ($x in $v) { Canon $x }) -join ',') + ']' }
    return [string]$v
}
function CanonRs($o) { return (Canon (Wl $o)) }
# read-only or unknown fields inside a rule or bypass actor (the whitelist would hide them in a comparison)
function Extras($o) {
    $bad = @()
    foreach ($x in $o.rules) { foreach ($p in $x.PSObject.Properties) {
        if ($p.Name -cne 'type' -and $p.Name -cne 'parameters') { $bad += ('rules.' + $p.Name) } } }
    foreach ($a in $o.bypass_actors) { foreach ($p in $a.PSObject.Properties) {
        if (@('actor_id', 'actor_type', 'bypass_mode') -cnotcontains $p.Name) { $bad += ('bypass_actors.' + $p.Name) } } }
    return ($bad -join ',')
}

# ---------------------------------------------------------------------------------------------- the ruleset file
# R-N is written from this checkout's file, so it must be main's reviewed copy (the bytes git would commit: a CRLF
# checkout still matches) and say exactly what R-N is for, whatever else is in it (national-setup/local-ruleset-trusted).
if (-not (GitDo @('rev-parse', '--verify', '-q', 'refs/national-setup/main:scripts/national-data-ruleset.json')) -or $script:gitOut.Count -ne 1) { Refuse "main ($mainSha) has no scripts\national-data-ruleset.json (merge the reviewed setup first)" }
$mainRs = [string]$script:gitOut[0]
if (-not (GitDo @('hash-object', '--', $rsfile)) -or $script:gitOut.Count -ne 1) { Refuse 'could not read scripts\national-data-ruleset.json' }
if ([string]$script:gitOut[0] -cne $mainRs) { Refuse "scripts\national-data-ruleset.json differs from main's copy ($mainSha): check out main, then run this again" }
function ReadJsonFile($path) {
    try { return ([IO.File]::ReadAllText($path, $utf8) | ConvertFrom-Json) } catch { return $null }
}
$rsBody = ReadJsonFile $rsfile
if ($null -eq $rsBody -or [string]::IsNullOrEmpty([string]$rsBody.name)) { Refuse 'could not read scripts\national-data-ruleset.json' }
$rsHas = @($rsBody.PSObject.Properties | ForEach-Object { $_.Name })
if ([string]$rsBody.target -cne 'branch' -or [string]$rsBody.enforcement -cne 'active' -or $rsHas -cnotcontains 'bypass_actors' -or
    (Canon $rsBody.bypass_actors) -cne '[]' -or (Canon $rsBody.rules) -cne '[{"type":"deletion"},{"type":"non_fast_forward"}]' -or
    (Canon $rsBody.conditions.ref_name.include) -cne '["refs/heads/national-data"]' -or (Canon $rsBody.conditions.ref_name.exclude) -cne '[]') {
    Refuse 'scripts\national-data-ruleset.json is not exactly: active, branch national-data only, rules deletion and non_fast_forward, no bypass actors'
}
$env:ND_NAME = [string]$rsBody.name

# ---------------------------------------------------------------------------------------------- GitHub reads
if (-not (Get-Command gh -ErrorAction SilentlyContinue)) { Refuse 'GitHub CLI not found: install it (winget install GitHub.cli), run gh auth login, then run this again' }
gh auth status *> $null
if ($LASTEXITCODE -ne 0) { Refuse "not signed in: run gh auth login (as $owner)" }
# the repository's owner: another account could not write R-N, and could read it without its bypass list
$login = (gh api user --jq '.login' 2> $null) -join "`n"
if ($LASTEXITCODE -ne 0) { Refuse "could not read who gh is signed in as: run gh auth login (as $owner)" }
if ($login -cne $owner) { Refuse "gh is signed in as '$login', not ${owner}: run gh auth login (as $owner), then run this again" }
function IdsLine {   # the ids of the rulesets named R-N's name (any target), sorted, joined by ','; $null if unread
    $ids = @(gh api --paginate "repos/$repo/rulesets?per_page=100" --jq '.[] | select(.name == $ENV.ND_NAME) | .id' | Where-Object { $_ })
    if ($LASTEXITCODE -ne 0) { return $null }
    return ((@(@($ids | ForEach-Object { [string]$_ }) | Sort-Object)) -join ',')
}
function LiveWl([string]$id) {   # the live ruleset into $script:liveRs, returned whitelisted; $null if unread
    $script:liveRs = $null
    $raw = (gh api "repos/$repo/rulesets/$id" 2> $null) -join "`n"
    if ($LASTEXITCODE -ne 0) { return $null }
    try { $o = $raw | ConvertFrom-Json } catch { return $null }
    if ($null -eq $o -or $null -eq $o.id) { return $null }
    # without bypass_actors in the answer (a caller without admin rights) the bypass list is unknown: not read
    if (@($o.PSObject.Properties | ForEach-Object { $_.Name }) -cnotcontains 'bypass_actors') { return $null }
    $script:liveRs = $o
    return (CanonRs $o)
}
function NdTypes {   # the rule types on national-data from every active ruleset, sorted and joined by ','; $null if unread
    $t = @(gh api "repos/$repo/rules/branches/$branch" --jq '.[].type' | Where-Object { $_ -ne '' })
    if ($LASTEXITCODE -ne 0) { return $null }
    return ((@($t | Sort-Object -Unique)) -join ',')
}
function ReadBranch {   # national-data's head on origin; '' when there is none; $null when it could not be read
    $null = GitDo @('ls-remote', '--exit-code', 'origin', "refs/heads/$branch")
    if ($script:gitCode -eq 2) { return '' }
    if ($script:gitCode -ne 0) { return $null }
    # a pattern matches the end of a ref name, so only the line naming exactly refs/heads/national-data counts
    $got = ''
    foreach ($l in $script:gitOut) {
        $parts = ([string]$l) -split "`t"
        if ($parts.Count -eq 2 -and $parts[1] -ceq "refs/heads/$branch") { $got = $parts[0] }
    }
    if ($got -and $got -cnotmatch '^[0-9a-f]{40}$') { return $null }
    return $got
}
# read-after-write (docs/architecture/read-after-write-invariant.md): after a write to GitHub, its confirming read may
# lag. ReadUntil runs $read up to 10 times, 3 s apart (never after the last), and returns $true on the first read that
# returns exactly $want (-ceq); $null (a failed read) or any other value is "not yet". Else it says what it read last
# and returns $false. The write is never retried. $read returns one [string] (multi-line output joined with "`n") or
# $null, so $LASTEXITCODE is never trusted across the call; it must not use the names $what, $want, $read or $i (this
# function's). Sets $script:readLast. The same text in every script that uses it (tests pin that).
function ReadUntil([string]$what, [string]$want, [scriptblock]$read) {
    $script:readLast = $null
    for ($i = 1; $i -le 10; $i++) {
        $script:readLast = & $read
        if ($null -ne $script:readLast -and ([string]$script:readLast) -ceq $want) { return $true }
        if ($i -lt 10) { Start-Sleep -Seconds 3 }
    }
    if ($null -eq $script:readLast) { Write-Host "${what}: could not read the state, not '$want', after 10 reads." }
    else { Write-Host "$what reads '$($script:readLast)', not '$want', after 10 reads." }
    return $false
}
# where an existing national-data stands: sets $script:baseOk ($true when its one root commit is the seed) and
# $script:desc; $false when it could not be read
function BaseOf([string]$h) {
    $script:baseOk = $false; $script:desc = 'unread'
    if (-not (GitDo @('fetch', '-q', '--no-tags', 'origin', "+refs/heads/${branch}:refs/national-setup/$branch"))) { return $false }
    if (-not (GitDo @('rev-parse', '--verify', '-q', "refs/national-setup/$branch^{commit}")) -or $script:gitOut.Count -ne 1) { return $false }
    $got = [string]$script:gitOut[0]
    if ($got -cne $h) { $script:desc = "moved while this ran ($h, then $got)"; return $true }
    if (-not (GitDo @('rev-list', '--max-parents=0', $got))) { return $false }
    $roots = (@($script:gitOut | Where-Object { $_ }) -join ',')
    if (-not (GitDo @('rev-list', '--count', $got)) -or $script:gitOut.Count -ne 1) { return $false }
    $n = [int]$script:gitOut[0]
    if ($roots -cne $SEED_COMMIT) { $script:desc = "$n commit(s) whose root commit(s) $roots are not the pinned seed $SEED_COMMIT"; return $true }
    $script:baseOk = $true
    if ($got -ceq $SEED_COMMIT) { $script:desc = "the pinned seed (no parents; listing sha256 $SEED_DIGEST)" }
    else { $script:desc = "$($n - 1) commit(s) on the pinned seed $SEED_COMMIT" }
    return $true
}
# national-data's head when it is not the seed: national-update.yml's gate check, run here (national-setup/
# ok-on-unattested-head). Its tree holds only data/, data/ only the national collector's files (the gate's NPATHS),
# and its listing is attested by national-update.yml on main from a commit on main's first-parent line. The listing's
# bytes are rebuilt from ls-tree's lines (each a plain path, then a NUL), as the seed's are. Sets $script:gateDigest;
# $script:gateWhy when it returns $false.
$NPATHS = '^100644 blob [0-9a-f]{40}\tdata/national/(health\.json|proposals\.json|requests\.json|bodies/(place-[0-9]{7}|county-[0-9]{5}|cousub-[0-9]{10}|(sdu|sds|sde)-[0-9]{7})\.json|cache/(place-[0-9]{7}|county-[0-9]{5}|cousub-[0-9]{10}|(sdu|sds|sde)-[0-9]{7})/[0-9]{1,12}\.json)$'
$env:ND_SIGNER = 'https://github.com/gn0sh/clarksville-records/.github/workflows/national-update.yml@refs/heads/main'
$env:ND_SOURCE_REF = 'refs/heads/main'
function GateOk([string]$h) {
    $script:gateDigest = ''; $script:gateWhy = "could not read the tree of $h"
    if (-not (GitDo @('ls-tree', $h))) { return $false }
    if ($script:gitOut.Count -ne 1 -or [string]$script:gitOut[0] -cnotmatch "^040000 tree [0-9a-f]{40}`tdata$") { $script:gateWhy = 'data/ is not the only entry of its tree'; return $false }
    if (-not (GitDo @('ls-tree', '-r', $h, '--', 'data'))) { return $false }
    $lines = @($script:gitOut)
    $matched = @($lines | Where-Object { [string]$_ -cmatch $NPATHS }).Count
    if ($lines.Count -lt 1 -or $matched -ne $lines.Count) { $script:gateWhy = "data/ holds files that are not the national collector's: $matched of $($lines.Count) entries fit"; return $false }
    $bytes = $ascii.GetBytes((@($lines | ForEach-Object { [string]$_ + [char]0 })) -join '')
    $script:gateDigest = Sha256Hex $bytes
    $f = Join-Path $work 'head-listing'
    [IO.File]::WriteAllBytes($f, $bytes)
    $src = @(gh attestation verify $f --repo $repo --cert-identity $env:ND_SIGNER --source-ref $env:ND_SOURCE_REF --predicate-type https://slsa.dev/provenance/v1 --deny-self-hosted-runners --limit 1000 --format json --jq '.[] | .verificationResult.signature.certificate | select(.buildSignerURI == $ENV.ND_SIGNER and .sourceRepositoryRef == $ENV.ND_SOURCE_REF) | .sourceRepositoryDigest')
    if ($LASTEXITCODE -ne 0) { $script:gateWhy = "its listing (sha256 $($script:gateDigest)) is not attested by national-update.yml on main (or gh could not verify it)"; return $false }
    if (-not (GitDo @('rev-parse', '--is-shallow-repository')) -or ([string]$script:gitOut[0]) -cne 'false') { $script:gateWhy = "this checkout is shallow, so main's first-parent line is unknown (git fetch --unshallow origin)"; return $false }
    if (-not (GitDo @('rev-list', '--first-parent', 'refs/national-setup/main'))) { $script:gateWhy = "could not read main's history"; return $false }
    $mainline = @($script:gitOut | ForEach-Object { [string]$_ })
    foreach ($x in $src) {
        if ([string]$x -cmatch '^[0-9a-f]{40}$' -and $mainline -ccontains [string]$x) { return $true }
    }
    $script:gateWhy = "its listing (sha256 $($script:gateDigest)) is attested by national-update.yml on main, but by no run of a commit on main's first-parent line"
    return $false
}

$head = ReadBranch
if ($null -eq $head) { Refuse "could not read branch $branch on origin" }
Write-Host ('national-data before: ' + $(if ($head) { $head } else { 'none' }))
$script:baseOk = $false; $script:desc = 'none'
if ($head) {
    if (-not (BaseOf $head)) { Refuse 'could not fetch national-data' }
    Write-Host "national-data is $($script:desc)."
}
$ids = IdsLine
if ($null -eq $ids) { Refuse "could not list the rulesets (signed in as ${owner}?)" }
Write-Host ("Rulesets named '$($env:ND_NAME)' before: " + $(if ($ids) { $ids } else { 'none' }))
$nIds = @($ids -split ',' | Where-Object { $_ }).Count

# ---------------------------------------------------------------------------------------------- writes
$script:changed = ''
$pushed = $false
$wantIds = ''
function Stopped([string]$m) {
    Write-Host "STOPPED ($([DateTime]::UtcNow.ToString('yyyy-MM-ddTHH:mm:ssZ'))): $m"
    Write-Host ('This run changed: ' + $(if ($script:changed) { $script:changed } else { 'nothing it could confirm' }) + '.')
    Write-Host 'NOT OK: run this again (it writes only what is missing or different); send this output to the team if it repeats.'
    exit 2
}
if ($Check) {
    Write-Host 'CHECK ONLY: nothing is written; the checks below read the live state.'
} else {
    $script:writing = $true   # from here an unexpected error may follow a write (the trap above exits 2)
    if ($nIds -gt 1) { Refuse "$nIds rulesets are named '$($env:ND_NAME)' ($ids): delete the extra ones in Settings > Rules > Rulesets first, then run this again" }
    if ($head -and -not $script:baseOk) {
        Refuse "national-data exists at $head, $($script:desc): nothing is protected or pushed by this script; send this output to the team (a reset of national-data is Brian's decision, hard stop 2)"
    }
    if ($nIds -eq 0) {
        Write-Host 'R-N: no ruleset yet, creating it from scripts\national-data-ruleset.json.'
        # a 2xx write is its own read (read-after-write rule 6): the new id comes from the answer, not from a list
        $newId = (gh api -X POST "repos/$repo/rulesets" --input $rsfile --jq '.id') -join "`n"
        if ($LASTEXITCODE -ne 0) { Stopped 'creating R-N failed (see the message above)' }
        if ($newId -cnotmatch '^[0-9]+$') { Stopped "creating R-N: GitHub's answer names no ruleset id ('$newId'); check Settings > Rules > Rulesets" }
        $script:changed = "created ruleset $newId (R-N)"
        $wantIds = $newId
    } else {
        $liveNow = LiveWl $ids
        if ($null -eq $liveNow) { Refuse "could not read ruleset $ids" }
        if (-not (Extras $script:liveRs) -and $liveNow -ceq (CanonRs $rsBody)) {
            Write-Host "R-N: ruleset $ids matches scripts\national-data-ruleset.json; not written."
        } else {
            # a ruleset of R-N's name that is not for national-data alone is not R-N: never written over (national-setup/
            # put-over-same-name)
            $tLive = Canon $script:liveRs.target; $incLive = Canon $script:liveRs.conditions.ref_name.include
            if ($tLive -cne '"branch"' -or $incLive -cne '["refs/heads/national-data"]') {
                Refuse "ruleset $ids is named '$($env:ND_NAME)' but is not for branch national-data alone (target $($tLive.Trim('"')), include $incLive): it is not R-N, so it is not written over; rename or delete it in Settings > Rules > Rulesets, then run this again"
            }
            Write-Host "R-N: ruleset $ids differs from scripts\national-data-ruleset.json, updating it."
            gh api -X PUT "repos/$repo/rulesets/$ids" --input $rsfile --silent
            if ($LASTEXITCODE -ne 0) { Stopped "updating R-N (ruleset $ids) failed (see the message above); it may be unchanged" }
            $script:changed = "updated ruleset $ids (R-N)"
        }
        $wantIds = $ids
    }
    if (-not $head) {
        Write-Host "national-data: none yet, pushing the seed $SEED_COMMIT as a new branch (never forced)."
        if (-not (GitDo @('push', '--quiet', 'origin', "${SEED_COMMIT}:refs/heads/$branch"))) { Stopped "could not push the seed to national-data (see git's message above)" }
        $pushed = $true
        $script:changed = $(if ($script:changed) { $script:changed + '; ' } else { '' }) + "created branch national-data at the seed $SEED_COMMIT"
    } else {
        Write-Host "national-data exists ($($script:desc)): not pushed."
    }
}

# ---------------------------------------------------------------------------------------------- checks
$script:problems = 0
function Problem($why) { Write-Host "  NOT OK: $why"; $script:problems++ }
function Unread($what) { Problem "could not read $what (a refused or failed read counts as NOT OK)" }
# a read that confirms this run's writes waits for them (ReadUntil); -Check reads once. Sets $script:readLast.
function Settled([string]$what, [string]$want, [scriptblock]$read) {
    if ($Check) { $script:readLast = & $read; return }
    $null = ReadUntil $what $want $read
}
$rsId = ''
# read-after-write row 4: after a POST a lagging list shows no id, after a PUT a lagging GET the old body
Settled "R-N: the rulesets named '$($env:ND_NAME)'" $wantIds { IdsLine }
if ($null -eq $script:readLast) { Unread 'the rulesets' } else {
    $idsNow = [string]$script:readLast
    $n = @($idsNow -split ',' | Where-Object { $_ }).Count
    if (-not $Check -and $idsNow -cne $wantIds) {
        Problem "R-N: the rulesets named '$($env:ND_NAME)' read '$idsNow', not the ruleset this run wrote or kept ($wantIds)"
    } elseif ($n -eq 0) {
        Problem "R-N: no ruleset named '$($env:ND_NAME)' (run this without -Check to create it)"
    } elseif ($n -ne 1) {
        Problem "R-N: $n rulesets named '$($env:ND_NAME)', expected exactly 1"
    } else {
        $script:rsIdNow = $idsNow
        Settled "R-N: ruleset $idsNow" (CanonRs $rsBody) { LiveWl $script:rsIdNow }
        $live = $script:liveRs
        if ($null -eq $script:readLast -or $null -eq $live) { Unread "ruleset $idsNow (R-N)" }
        elseif (Extras $live) { Problem "R-N: ruleset $idsNow has fields this script does not write: $(Extras $live)" }
        elseif ((CanonRs $live) -ceq (CanonRs $rsBody)) {
            $rsId = $idsNow
            Write-Host "R-N: ruleset $idsNow matches scripts\national-data-ruleset.json (no deletion, no force push, no bypass)."
        } else {
            Write-Host '  It differs from national-data-ruleset.json:'
            Write-Host "    expected: $(CanonRs $rsBody)"
            Write-Host "    live:     $(CanonRs $live)"
            Problem "R-N: ruleset $idsNow does not match scripts\national-data-ruleset.json"
        }
    }
}
# read-after-write row 5: the branch's rules come from every active ruleset, so the listing must equal the whole
# expected string (a view while the rulesets propagate never matches)
Settled 'Rules on national-data' 'deletion,non_fast_forward' { NdTypes }
if ($null -ne $script:readLast) {
    $rules = [string]$script:readLast
    Write-Host ('Rules on national-data: ' + $(if ($rules) { $rules } else { 'none' }))
    if ($rules -cne 'deletion,non_fast_forward') {
        Problem "national-data's rules must be exactly deletion,non_fast_forward (from every ruleset: no force push, no deletion, and nothing that could stop the national update's fast-forward push)"
    }
} else { Unread 'the rules on national-data' }
# read-after-write row 7: after the push, a lagging read shows no branch
if ($pushed) { $null = ReadUntil 'national-data' $SEED_COMMIT { ReadBranch } } else { $script:readLast = ReadBranch }
$now = $script:readLast
if ($null -eq $now) { Unread 'branch national-data' }
elseif (-not $now) { Problem 'national-data does not exist (run this without -Check to create it)' }
elseif ($now -cne $head -and -not $pushed) { Problem "national-data moved while this ran ($head, then $now): run this again" }
elseif ($pushed -and $now -ceq $SEED_COMMIT) {
    $script:desc = "the pinned seed (no parents; listing sha256 $SEED_DIGEST)"
    Write-Host "national-data: $now, $($script:desc)."
}
elseif ($pushed) { Problem "national-data reads $now after the push, not the seed $SEED_COMMIT" }
elseif ($script:baseOk -and $now -ceq $SEED_COMMIT) { Write-Host "national-data: $now, $($script:desc)." }
elseif ($script:baseOk -and (GateOk $now)) {
    $script:desc = "$($script:desc), its listing (sha256 $($script:gateDigest)) attested by national-update.yml on main from a commit on main's first-parent line"
    Write-Host "national-data: $now, $($script:desc)."
}
elseif ($script:baseOk) { Problem "national-data at $now is $($script:desc), and head is not the seed: the gate decides, and this run could not show it would accept this head: $($script:gateWhy)" }
else { Problem "national-data at $now is $($script:desc) (a reset is Brian's decision, hard stop 2)" }

if ($script:problems -eq 0) {
    Write-Host "OK: national-data is ready for the national update: $now, $($script:desc); ruleset $rsId blocks its deletion and force pushes with no bypass, and its rules are exactly deletion,non_fast_forward."
    exit 0
}
if ($script:changed) {
    Write-Host "This run changed: $($script:changed)."
    Write-Host "NOT OK: $($script:problems) problem(s) above. Run this again with -Check in a minute; send this output to the team if it repeats."
    exit 2
}
Write-Host "NOT OK: $($script:problems) problem(s) above. Nothing was changed on GitHub. Send this output to the team."
exit 1
} finally {
    Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue
}
