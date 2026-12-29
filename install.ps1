# Session Kit's installer for native Windows (draft: -Check only so far).
#
#   powershell -ExecutionPolicy Bypass -File install.ps1 -Check
#
# A fresh Windows has Windows PowerShell 5.1 with execution policy Restricted,
# so a downloaded .ps1 does not run by itself. The line above lets this one
# file run; the policy itself is never changed.
#
# It is install.sh's counterpart (docs-local install-ps1-map.md). With -Check
# it is the kit's doctor: it runs the checks, prints what is missing and how to
# add it, installs nothing and asks nothing. Installing is not built yet.
#
# Rules for this file: Windows PowerShell 5.1 and PowerShell 7 both run it.
# ASCII only. No ??, no ?: and no && (5.1 has none of them). Every file it
# writes gets an explicit encoding. The whole script is functions and its last
# line calls Main, so a download cut off part-way runs nothing.

param(
    [switch]$Check,
    [switch]$DryRun,
    [switch]$Yes,
    [string]$Source = '',
    [switch]$Help
)

# What PowerShell could not bind to a parameter above (an unknown or mistyped option).
$script:Unknown = @($args)

Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'

# --- Each decision is one constant ------------------------------------------

$KitPython = '3.14'
$Marketplace = 'sessionkit/sessionkit'
$Plugin = 'sessionkit@sessionkit'
# `sessionkit setup --dry-run` exits 4 when the operator is set and mail steps
# are left for the person.
$SetupStepsLeft = 4
# The WSL kit's keeper: when it runs, a native kit would hear and answer too.
$WslKeeper = 'dev.sessionkit.voice.ears-keeper.service'
# The voice jobs: the keeper, the mouth, the mail job, the sounds. The speech
# servers stay in WSL for now. Get-VoiceArguments adds who is woken and who gets
# the keeper's notices: on a first install install.sh's first seat, on an
# upgrade exactly what is set up already.
$VoiceArguments = @('services', 'install', '--only', 'keeper,mouth,mail,sounds')
$FirstSeat = 'claude'
# Set by Test-Voice: the wake file's seats, the keeper's EARS_NOTIFY, and
# whether any voice job is installed (then this run is an upgrade).
$script:VoiceSeats = @()
$script:VoiceNotify = $null
$script:VoiceInstalled = $false
$Exit = @{ Ok = 0; Missing = 1; Refused = 2; Failed = 3 }
# Main sets this; its own Write-Output lines must not become its return value.
$script:ExitCode = 0

# --- Rows ---------------------------------------------------------------------
#
# A check row is one function named Test-<Thing>, listed in $CheckRows below in
# the order they print. It calls Add-Row once (or more) and returns nothing:
#
#   Add-Row -Name 'Git Bash' -State ok      -Detail 'C:\Program Files\Git\bin\bash.exe'
#   Add-Row -Name 'uv'       -State missing -Detail 'not on PATH' -Fix 'winget install --scope user astral-sh.uv'
#
# A missing row that an install step adds names it with -Step (a name in
# $InstallSteps below); -DryRun lists those steps.
#
# States: ok, missing (counts toward the exit code, Fix says how to add it),
# warn (worth knowing, never fails the check), info (a plain fact).
# A row must not change anything: no installs, no settings, no files written.
# Each row catches its own errors and reports them as warn, so one broken probe
# never stops the rest.

$script:Rows = New-Object System.Collections.ArrayList

function Add-Row {
    param(
        [Parameter(Mandatory = $true)][string]$Name,
        [Parameter(Mandatory = $true)][ValidateSet('ok', 'missing', 'warn', 'info')][string]$State,
        [string]$Detail = '',
        [string]$Fix = '',
        [string]$Step = ''
    )
    [void]$script:Rows.Add([pscustomobject]@{ Name = $Name; State = $State; Detail = $Detail; Fix = $Fix; Step = $Step })
}

# A command on PATH, or $null. Never the WSL launcher for bash.
function Find-Tool {
    param([string]$Name)
    $c = Get-Command $Name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($null -eq $c) { return $null }
    return $c.Source
}

# Runs a tool, returns @{ Code; Out } with stdout and stderr together.
# 5.1 turns a program's stderr into error records, which Stop would make fatal.
function Invoke-Tool {
    param([string]$Path, [string[]]$Arguments)
    $ErrorActionPreference = 'Continue'
    $out = & $Path @Arguments 2>&1 | ForEach-Object {
        # 5.1 names an empty stderr line after its class
        if ("$_" -eq 'System.Management.Automation.RemoteException') { '' } else { "$_" }
    } | Out-String
    return @{ Code = $LASTEXITCODE; Out = $out }
}

function Test-IsAdmin {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    $p = New-Object Security.Principal.WindowsPrincipal($id)
    return $p.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

# --- The rows (SessionKit-WIN: Git Bash, WSL kit, Claude Code, kit, setup,
# --- hooks, plugins, voice note; SessionKit-NATIVE adds packages, uv, voice)

# Git Bash, found the way sessionplatform.shell.bash() finds it. System32's
# bash.exe is WSL's launcher and never counts.
function Test-GitBash {
    $tried = @()
    if ($env:CLAUDE_CODE_GIT_BASH_PATH) { $tried += $env:CLAUDE_CODE_GIT_BASH_PATH }
    $git = Find-Tool 'git'
    if ($git) {
        $d = Split-Path -Parent $git
        $tried += (Join-Path (Split-Path -Parent $d) 'bin\bash.exe')
        $tried += (Join-Path (Split-Path -Parent (Split-Path -Parent $d)) 'bin\bash.exe')
    }
    if ($env:ProgramFiles) { $tried += (Join-Path $env:ProgramFiles 'Git\bin\bash.exe') }
    if ($env:LOCALAPPDATA) { $tried += (Join-Path $env:LOCALAPPDATA 'Programs\Git\bin\bash.exe') }
    foreach ($p in $tried) {
        if ($p -and (Test-Path -LiteralPath $p -PathType Leaf) -and ($p -notlike '*\System32\*')) {
            Add-Row -Name 'Git Bash' -State ok -Detail $p
            return
        }
    }
    Add-Row -Name 'Git Bash' -State missing -Detail 'not found (hooks and Claude Code need it)' -Fix 'winget install --scope user Git.Git' -Step 'git'
}

# A Session Kit already running in WSL hears the same microphone: both would
# answer. Only asks a distribution that is already running, so it never starts
# WSL itself. An answer it cannot read counts as running: a failed probe must
# never let two kits listen at once ($script:WslKitMaybe, read before any step
# that would turn listening on).
$WslNotRunning = @('inactive', 'failed', 'unknown')
$script:WslKitMaybe = $false

# A program with a time limit. Returns @{ Code; Out }, Code -1 when it did not
# finish in time (then it is stopped).
function Invoke-ToolTimed {
    param([string]$Path, [string[]]$Arguments, [int]$Seconds = 8)
    $pi = New-Object System.Diagnostics.ProcessStartInfo
    $pi.FileName = $Path
    $pi.Arguments = (@($Arguments | ForEach-Object { if ($_ -match '\s') { '"{0}"' -f $_ } else { $_ } }) -join ' ')
    $pi.UseShellExecute = $false
    $pi.RedirectStandardOutput = $true
    $pi.RedirectStandardError = $true
    # wsl.exe waits on an inherited input; give it a closed one.
    $pi.RedirectStandardInput = $true
    $pi.StandardOutputEncoding = [Text.Encoding]::UTF8
    $pi.CreateNoWindow = $true
    $p = [System.Diagnostics.Process]::Start($pi)
    $p.StandardInput.Close()
    $outTask = $p.StandardOutput.ReadToEndAsync()
    $errTask = $p.StandardError.ReadToEndAsync()
    if (-not $p.WaitForExit($Seconds * 1000)) {
        try { $p.Kill() } catch { }
        return @{ Code = -1; Out = '' }
    }
    $p.WaitForExit()
    return @{ Code = $p.ExitCode; Out = ($outTask.Result + $errTask.Result) }
}

function Add-WslUnsure {
    param([string]$Why)
    $script:WslKitMaybe = $true
    Add-Row -Name 'Session Kit in WSL' -State warn -Detail ('could not be asked ({0}); if a kit runs in WSL, both would answer. Listening stays off after install.' -f $Why)
}

function Test-WslKit {
    $wsl = Find-Tool 'wsl'
    if (-not $wsl) { Add-Row -Name 'Session Kit in WSL' -State info -Detail 'no WSL'; return }
    $env:WSL_UTF8 = '1'
    $l = Invoke-ToolTimed $wsl @('--list', '--running', '--quiet')
    if ($l.Code -eq -1) { Add-WslUnsure 'wsl --list gave no answer in time'; return }
    if ($l.Code -ne 0) {
        # WSL's own words for "nothing running" (English Windows); any other
        # failure, or another language, stays unsure.
        if ($l.Out -match 'no running distributions') { Add-Row -Name 'Session Kit in WSL' -State info -Detail 'WSL is not running'; return }
        # A PC without WSL, or without a distribution: no WSL kit can run there.
        # Without WSL its stub answers in UTF-16, WSL_UTF8 or not: a NUL per letter.
        if (($l.Out -replace "`0", '') -match 'no installed distributions|is not installed') { Add-Row -Name 'Session Kit in WSL' -State info -Detail 'no WSL distribution installed'; return }
        Add-WslUnsure ('wsl --list exit {0}' -f $l.Code); return
    }
    $running = @($l.Out -split "`r?`n" | Where-Object { $_.Trim() })
    if ($running.Count -eq 0) { Add-Row -Name 'Session Kit in WSL' -State info -Detail 'WSL is not running'; return }
    $r = Invoke-ToolTimed $wsl @('-e', 'systemctl', '--user', 'is-active', $WslKeeper)
    $said = $r.Out.Trim()
    if ($r.Code -eq -1) { Add-WslUnsure 'WSL gave no answer in time'; return }
    if ($said -eq 'active') {
        $script:WslKitMaybe = $true
        Add-Row -Name 'Session Kit in WSL' -State warn -Detail 'running: a native kit would hear and answer too. Listening stays off after install until you choose.'
    } elseif ($WslNotRunning -contains $said) {
        Add-Row -Name 'Session Kit in WSL' -State info -Detail ('not running ({0})' -f $said)
    } else {
        $short = $said
        if ($short.Length -gt 60) { $short = $short.Substring(0, 60) + '...' }
        Add-WslUnsure ('answer: {0}' -f $short)
    }
}

function Test-Claude {
    $c = Find-Tool 'claude'
    if ($c) {
        $v = (Invoke-Tool $c @('--version')).Out.Trim()
        Add-Row -Name 'Claude Code' -State ok -Detail $v
    } else {
        Add-Row -Name 'Claude Code' -State missing -Detail 'not on PATH' -Fix 'Claude Code for Windows: https://claude.ai/download' -Step 'claude'
    }
}

function Test-Kit {
    $uv = Find-Tool 'uv'
    $line = $null
    if ($uv) {
        $line = (Invoke-Tool $uv @('tool', 'list')).Out -split "`r?`n" | Where-Object { $_ -like 'sessionkit v*' } | Select-Object -First 1
    }
    if ($line) {
        Add-Row -Name 'Session Kit' -State ok -Detail $line.Substring('sessionkit v'.Length)
    } else {
        Add-Row -Name 'Session Kit' -State missing -Detail 'not installed' -Fix ("uv tool install --python {0} sessionkit" -f $KitPython) -Step 'kit'
    }
}

# Mail search (notmuch) is not on Windows yet (Robert's decision for the
# start), so on Windows these setup steps are always left: setup counts as
# done when they are the only ones, and an info row says search is missing.
$MailSearchSteps = @('notmuch-profile', 'notmuch-index', 'notmuch-hook')

# The ids of the steps setup leaves, from its "  N. ID (STATE): DETAIL" lines.
function Get-SetupLeft {
    param([string]$Out)
    return ,@($Out -split "`r?`n" | ForEach-Object { if ($_ -match '^\s*\d+\.\s+(\S+)\s+\(') { $Matches[1] } })
}

# True when setup left steps and every one of them is mail search.
function Test-OnlySearchLeft {
    param([string[]]$Ids)
    if ($Ids.Count -eq 0) { return $false }
    return (@($Ids | Where-Object { $MailSearchSteps -notcontains $_ }).Count -eq 0)
}

# Setup is done when its dry run exits 0; 4 means mail steps are left.
function Test-Setup {
    $sk = Find-Tool 'sessionkit'
    if (-not $sk) { Add-Row -Name 'Session Kit setup' -State missing -Detail 'needs Session Kit first' -Fix 'sessionkit setup' -Step 'setup'; return }
    $r = Invoke-Tool $sk @('setup', '--dry-run')
    $code = $r.Code
    if ($code -eq 0) {
        Add-Row -Name 'Session Kit setup' -State ok -Detail 'done'
    } elseif (($code -eq $SetupStepsLeft) -and (Test-OnlySearchLeft (Get-SetupLeft $r.Out))) {
        Add-Row -Name 'Session Kit setup' -State ok -Detail 'done'
        Add-Row -Name 'Mail search' -State info -Detail 'not available on Windows yet (notmuch); mail itself works'
    } elseif ($code -eq $SetupStepsLeft) {
        Add-Row -Name 'Session Kit setup' -State missing -Detail 'mail steps left' -Fix 'sessionkit setup' -Step 'setup'
    } else {
        Add-Row -Name 'Session Kit setup' -State missing -Detail 'not done' -Fix 'sessionkit setup' -Step 'setup'
    }
}

# install.sh does not ask the pager in --check either: the installer turns the
# hooks on after setup.
function Test-Hooks {
    Add-Row -Name 'Mail hooks' -State info -Detail 'turned on by every install run; not checked here'
}

function Test-Plugins {
    $c = Find-Tool 'claude'
    if (-not $c) { Add-Row -Name 'Claude Code plugins' -State missing -Detail 'needs Claude Code first' -Fix "claude plugin install $Plugin" -Step 'plugins'; return }
    $out = (Invoke-Tool $c @('plugin', 'list')).Out
    if ($out -match [regex]::Escape($Plugin)) {
        Add-Row -Name 'Claude Code plugins' -State ok -Detail $Plugin
    } else {
        Add-Row -Name 'Claude Code plugins' -State missing -Detail 'missing' -Fix ("claude plugin marketplace add {0}; claude plugin install {1}" -f $Marketplace, $Plugin) -Step 'plugins'
    }
}

# Said only when a speech port does not answer (Test-SpeechPorts runs first).
function Test-VoiceNote {
    $silent = @($script:Rows | Where-Object { (@('Speech to text', 'Text to speech') -contains $_.Name) -and $_.State -ne 'ok' }).Count
    if ($silent -eq 0) { return }
    Add-Row -Name 'Speech servers' -State info -Detail 'they run in WSL: after a Windows logon, native voice is deaf and mute until WSL runs'
}

# --- Packages, uv and voice (SessionKit-NATIVE)

function Test-Uv {
    $uv = Find-Tool 'uv'
    if ($uv) { Add-Row -Name 'uv' -State ok -Detail (Invoke-Tool $uv @('--version')).Out.Trim() }
    else { Add-Row -Name 'uv' -State missing -Detail 'not on PATH' -Fix 'winget install --scope user astral-sh.uv' -Step 'uv' }
}

# winget lists the Visual C++ runtime as something uv needs. Whether adding it
# asks for an administrator is not tested, so this only says what is there.
function Test-VcRuntime {
    $k = 'HKLM:\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\X64'
    $v = $null
    if (Test-Path $k) { $v = Get-ItemProperty $k }
    if ($v -and $v.Installed -eq 1) { Add-Row -Name 'Visual C++ runtime' -State info -Detail $v.Version }
    else { Add-Row -Name 'Visual C++ runtime' -State info -Detail 'not installed: winget may add it together with uv' }
}

function Test-Packages {
    $p = Find-Tool 'psmux'
    if ($p) { Add-Row -Name 'psmux' -State ok -Detail $p }
    else { Add-Row -Name 'psmux' -State missing -Detail 'not on PATH (sessions run in it)' -Fix 'winget install --scope user marlocarlo.psmux' -Step 'psmux' }
    $f = Find-Tool 'ffmpeg'
    if ($f) { Add-Row -Name 'ffmpeg' -State ok -Detail $f }
    else { Add-Row -Name 'ffmpeg' -State info -Detail 'not on PATH: voices play, but not at one loudness (winget install --scope user Gyan.FFmpeg)' }
}

# The kit's own python: $env:SESSIONTOOLS_PYTHON (what the hooks use), else uv's
# tool environment. $null when there is no kit.
function Get-KitPython {
    if ($env:SESSIONTOOLS_PYTHON -and (Test-Path -LiteralPath $env:SESSIONTOOLS_PYTHON)) { return $env:SESSIONTOOLS_PYTHON }
    $uv = Find-Tool 'uv'
    if (-not $uv) { return $null }
    $r = Invoke-Tool $uv @('tool', 'dir')
    if ($r.Code -ne 0) { return $null }
    $py = Join-Path $r.Out.Trim() 'sessionkit\Scripts\python.exe'
    if (Test-Path -LiteralPath $py) { return $py }
    return $null
}

# One python answers every voice row: KEY<tab>VALUE lines. It only reads. No
# double quote in it: 5.1 drops them from a program's arguments.
$VoiceProbe = @'
import os, sys
sys.stdout.reconfigure(encoding='utf-8')
def say(key, f):
    try: print(key, f(), sep='\t')
    except Exception as e: print('error', key + ': ' + type(e).__name__ + ': ' + str(e).replace('\n', ' ')[:160], sep='\t')
from ears import message_bin, services, winaudio
from sessionplatform import procs
from sessionplatform.services import current
say('mic', lambda: winaudio.default_input_name() or '')
say('speaker', lambda: winaudio.default_output_name() or '')
say('model', lambda: str(services._silero_want()) if services._silero_want().is_file() else '')
say('message', lambda: message_bin.find() or '')
def job(name):
    p = current().printed(services._label(name))
    return 'absent' if p is None else p.state
for name in ('keeper', 'mouth', 'mail', 'ears-sounds', 'mouth-sounds'): say('job ' + name, lambda: job(name))
say('keepers', lambda: len(procs.without_launchers(q for q in procs.running() if 'ears.keeper' in q.argv)))
def version():
    from importlib.metadata import version as v
    return v('sessionmail')
say('mail version', version)
def notify():
    j = current().job(services._label('keeper')) or {}
    return (j.get('EnvironmentVariables') or {}).get('EARS_NOTIFY') or ''
say('seat notify', notify)
def seats():
    from ears import wake
    return ','.join(sorted(wake.seats()))
say('seats', seats)
def tasks():
    from sessionplatform.services import schtasks
    for name in ('keeper', 'mouth', 'mail', 'ears-sounds', 'mouth-sounds'):
        print('task ' + name, schtasks.task_name(services._label(name)), sep='\t')
    return schtasks.PRIORITY
if os.name == 'nt': say('priority want', tasks)
'@

# Who is woken and who gets the keeper's notices. --agent NAME sets both: it
# ADDS NAME as a wake seat and sends notices to it. So an upgrade (any voice job
# there) never passes --agent: it keeps the wake file's seats as they are (or
# --no-agent when there are none, a setup meant to wake nobody) and passes the
# notice address it had with --notify; left out, EARS_NOTIFY would be dropped.
# A first install wakes the one seat the wake file names, else the first seat.
function Get-VoiceArguments {
    $more = @()
    if ($script:VoiceInstalled) {
        if ($script:VoiceSeats.Count -eq 0) { $more += '--no-agent' }
        if ($script:VoiceNotify) { $more += @('--notify', $script:VoiceNotify) }
    }
    elseif ($script:VoiceSeats.Count -eq 1) { $more = @('--agent', $script:VoiceSeats[0]) }
    elseif ($script:VoiceSeats.Count -eq 0) { $more = @('--agent', $FirstSeat) }
    return ,@($VoiceArguments + $more)
}

function Set-VoiceSeat {
    param($Said)
    $script:VoiceSeats = @(($Said['seats'] -split ',') | Where-Object { $_ })
    if ($Said['seat notify']) { $script:VoiceNotify = $Said['seat notify'] }
}

# Task Scheduler's priority of each kit voice task, against the one the kit
# registers (sessionplatform's schtasks.PRIORITY). Windows leaves <Priority>
# out of a task's XML when it is 7, so ask Get-ScheduledTask, not the XML.
function Get-OutdatedVoiceTasks {
    param($Said)
    if (-not $Said['priority want']) { return ,@() }
    $want = [int]$Said['priority want']
    $old = @()
    foreach ($k in @($Said.Keys | Where-Object { $_ -like 'task *' })) {
        $full = $Said[$k]
        $at = $full.LastIndexOf('\')
        try { $t = Get-ScheduledTask -TaskPath $full.Substring(0, $at + 1) -TaskName $full.Substring($at + 1) -ErrorAction Stop }
        catch { continue }
        $p = [int]$t.Settings.Priority
        if ($p -ne $want) { $old += ('{0} priority {1}' -f $k.Substring(5), $p) }
    }
    return ,$old
}

function Test-Voice {
    $py = Get-KitPython
    if (-not $py) {
        Add-Row -Name 'Speech detector' -State missing -Detail 'needs Session Kit first' -Fix 'ears install' -Step 'detector'
        Add-Row -Name 'Voice services' -State missing -Detail 'needs Session Kit first' -Fix ('ears {0}' -f ((Get-VoiceArguments) -join ' ')) -Step 'voice'
        return
    }
    $r = Invoke-Tool $py @('-B', '-c', $VoiceProbe)
    $said = @{}
    foreach ($line in ($r.Out -split "`r?`n")) {
        $at = $line.IndexOf("`t")
        if ($at -gt 0) {
            if ($line.Substring(0, $at) -eq 'error') { Add-Row -Name 'Voice' -State warn -Detail $line.Substring($at + 1) }
            else { $said[$line.Substring(0, $at)] = $line.Substring($at + 1).Trim() }
        }
    }
    if ($r.Code -ne 0) {
        $last = @($r.Out -split "`r?`n" | Where-Object { $_.Trim() })[-1]
        Add-Row -Name 'Voice' -State warn -Detail ('the kit could not be asked: {0}' -f $last); return
    }
    foreach ($d in @(@('mic', 'Microphone'), @('speaker', 'Speaker'))) {
        if ($said[$d[0]]) { Add-Row -Name $d[1] -State ok -Detail $said[$d[0]] }
        elseif ($said.ContainsKey($d[0])) { Add-Row -Name $d[1] -State warn -Detail 'Windows has no default one' }
    }
    if ($said['model']) { Add-Row -Name 'Speech detector' -State ok -Detail $said['model'] }
    elseif ($said.ContainsKey('model')) { Add-Row -Name 'Speech detector' -State missing -Detail 'the Silero model is not there' -Fix 'ears install' -Step 'detector' }
    Add-MailProgramRow $said
    Set-VoiceSeat $said
    Add-VoiceServiceRow $said
}

# An older message.exe found first makes mail folders the services cannot open.
function Add-MailProgramRow {
    param($Said)
    if (-not $Said.ContainsKey('message')) { return }
    if (-not $Said['message']) { Add-Row -Name 'Mail program' -State missing -Detail 'voice does not find message.exe' -Fix ("uv tool install --python {0} sessionkit" -f $KitPython) -Step 'kit'; return }
    $v = (Invoke-Tool $Said['message'] @('--version')).Out.Trim()
    if ($Said['mail version'] -and ($v -notlike ('*' + $Said['mail version'] + '*'))) {
        Add-Row -Name 'Mail program' -State warn -Detail ('{0} says "{1}", the kit has {2}: another copy comes first' -f $Said['message'], $v, $Said['mail version'])
    } else { Add-Row -Name 'Mail program' -State ok -Detail ('{0} ({1})' -f $Said['message'], $v) }
}

# What the supervisor says, not only that a task is there: Task Scheduler
# answers SUCCESS even when the program never starts.
function Add-VoiceServiceRow {
    param($Said)
    $jobs = @($Said.Keys | Where-Object { $_ -like 'job *' } | Sort-Object)
    if ($jobs.Count -eq 0) { return }
    $there = @($jobs | Where-Object { $Said[$_] -ne 'absent' })
    $script:VoiceInstalled = ($there.Count -gt 0)
    if ($there.Count -eq 0) { Add-Row -Name 'Voice services' -State missing -Detail 'none installed' -Fix ('ears {0}' -f ((Get-VoiceArguments) -join ' ')) -Step 'voice'; return }
    $absent = @($jobs | Where-Object { $Said[$_] -eq 'absent' } | ForEach-Object { $_.Substring(4) })
    if ($absent.Count -gt 0) {
        # A voice step that stopped half way: install the rest on the next run.
        Add-Row -Name 'Voice services' -State missing -Detail ('partly installed, not there: {0}' -f ($absent -join ', ')) -Fix ('ears {0}' -f ((Get-VoiceArguments) -join ' ')) -Step 'voice'
        return
    }
    $old = Get-OutdatedVoiceTasks $Said
    if ($old.Count -gt 0) {
        # Installed by an older kit: the voice step registers them again (it
        # replaces a task; the microphone is off for a few seconds meanwhile).
        Add-Row -Name 'Voice services' -State missing -Detail ('installed by an older kit: {0} (wants {1})' -f ($old -join ', '), $Said['priority want']) -Fix ('ears {0}' -f ((Get-VoiceArguments) -join ' ')) -Step 'voice'
        return
    }
    $bad = @($jobs | Where-Object { $Said[$_] -ne 'running' } | ForEach-Object { '{0} {1}' -f $_.Substring(4), $Said[$_] })
    if ($bad.Count -gt 0) { Add-Row -Name 'Voice services' -State warn -Detail ('not all running: {0} (ears services status)' -f ($bad -join ', ')) }
    else { Add-Row -Name 'Voice services' -State ok -Detail ('{0} running' -f $jobs.Count) }
    if ($Said['keepers'] -and ([int]$Said['keepers'] -gt 1)) { Add-Row -Name 'Voice keeper' -State warn -Detail ('{0} run at once: everything is heard twice' -f $Said['keepers']) }
}

# Only a connection, nothing is sent.
function Test-SpeechPorts {
    foreach ($s in @(@('Speech to text', 2022), @('Text to speech', 8880))) {
        $c = New-Object System.Net.Sockets.TcpClient
        try {
            $up = $c.ConnectAsync('127.0.0.1', $s[1]).Wait(1500)
        } catch { $up = $false } finally { $c.Close() }
        if ($up) { Add-Row -Name $s[0] -State ok -Detail ('127.0.0.1:{0} answers' -f $s[1]) }
        else { Add-Row -Name $s[0] -State warn -Detail ('nothing answers on 127.0.0.1:{0}' -f $s[1]) }
    }
}

# The voice's capture libraries, imported in the kit's own python: a kit can be
# installed and still never listen when they are missing.
function Test-KitImports {
    $py = Get-KitPython
    if (-not $py) { return }
    $r = Invoke-Tool $py @('-c', 'import scipy, onnxruntime, webrtcvad')
    if ($r.Code -eq 0) {
        Add-Row -Name 'Voice libraries' -State ok -Detail 'scipy, onnxruntime, webrtcvad'
    } else {
        $why = @($r.Out -split "`r?`n" | Where-Object { $_ -match 'Error' } | Select-Object -Last 1)
        Add-Row -Name 'Voice libraries' -State missing -Detail ('the kit cannot listen: {0}' -f ($why -join '')) -Fix ("uv tool install --reinstall --python {0} sessionkit" -f $KitPython) -Step 'kit'
    }
}

$CheckRows = @(
    'Test-Uv',
    'Test-VcRuntime',
    'Test-Packages',
    'Test-GitBash',
    'Test-WslKit',
    'Test-Claude',
    'Test-Kit',
    'Test-Setup',
    'Test-Hooks',
    'Test-Plugins',
    'Test-Voice',
    'Test-KitImports',
    'Test-SpeechPorts',
    'Test-VoiceNote'
)

# --- Install steps ------------------------------------------------------------
#
# One function Install-<Step> per name in $InstallSteps, in the order they run.
# Each says its command through Invoke-Step, which only prints under -DryRun
# and otherwise prints it and runs it. Nothing runs before the one question.
# A step runs when a missing row names it; hooks runs whenever setup does
# (install.sh turns the hooks on after setup).

$InstallSteps = @('uv', 'psmux', 'git', 'claude', 'kit', 'plugins', 'setup', 'hooks', 'detector', 'voice')

function Invoke-Step {
    param([string]$Say, [scriptblock]$Run)
    if ($DryRun) { Write-Output ('        would run: {0}' -f $Say); return }
    Write-Output ('        running: {0}' -f $Say)
    & $Run
}

# Claude Code's installer and uv both put programs in %USERPROFILE%\.local\bin
# and neither adds it to PATH (code.claude.com/docs/en/troubleshoot-install).
# This adds it to the user's own PATH, once; the question says so first.
function Add-LocalBinToPath {
    $bin = Join-Path $env:USERPROFILE '.local\bin'
    $expanded = [Environment]::GetEnvironmentVariable('Path', 'User')
    if (-not $expanded) { $expanded = '' }
    $have = @($expanded -split ';' | ForEach-Object { $_.TrimEnd('\') }) -contains $bin.TrimEnd('\')
    if ($have) { return }
    Invoke-Step ('add {0} to your user PATH' -f $bin) {
        # The raw value, %VAR% entries unexpanded, written back as an expandable
        # string: [Environment]::SetEnvironmentVariable would freeze %USERPROFILE%
        # and %JAVA_HOME% entries into fixed paths.
        $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey('Environment', $true)
        try {
            $raw = $key.GetValue('Path', '', [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames)
            $key.SetValue('Path', (($raw.TrimEnd(';') + ';' + $bin).TrimStart(';')), [Microsoft.Win32.RegistryValueKind]::ExpandString)
        } finally { $key.Close() }
        # Tell running programs (Explorer) that the environment changed: setting a
        # dummy user variable broadcasts WM_SETTINGCHANGE, then it is removed.
        [Environment]::SetEnvironmentVariable('SESSIONKIT_PATH_REFRESH', '1', 'User')
        [Environment]::SetEnvironmentVariable('SESSIONKIT_PATH_REFRESH', $null, 'User')
        Update-Path
    }
}

function Test-LocalBinOnPath {
    $bin = (Join-Path $env:USERPROFILE '.local\bin').TrimEnd('\')
    $user = [Environment]::GetEnvironmentVariable('Path', 'User')
    if (-not $user) { return $false }
    return (@($user -split ';' | ForEach-Object { $_.TrimEnd('\') }) -contains $bin)
}

# A winget package for this account alone: no administrator. All three have a
# user-scope installer (winget show --scope user, 2026-12-24).
function Install-Package {
    param([string]$Id)
    $a = @('install', '--id', $Id, '--exact', '--source', 'winget', '--scope', 'user', '--silent',
           '--accept-package-agreements', '--accept-source-agreements', '--disable-interactivity')
    Invoke-Step ('winget {0}' -f ($a -join ' ')) {
        $w = Find-Tool 'winget'
        if (-not $w) { throw 'winget is not here: install "App Installer" from the Microsoft Store, then run this again' }
        $r = Invoke-Tool $w $a
        Update-Path
        if ($r.Code -ne 0) { throw ('winget exit {0}: {1}' -f $r.Code, $r.Out.Trim()) }
    }
}

# What an installer added to PATH reaches new windows, not this one: read it
# again from where Windows keeps it. .local\bin is where uv puts its tools.
function Update-Path {
    $all = @($env:PATH -split ';')
    foreach ($scope in @('User', 'Machine')) { $all += @([Environment]::GetEnvironmentVariable('Path', $scope) -split ';') }
    $all += (Join-Path $env:USERPROFILE '.local\bin')
    $seen = @{}
    $env:PATH = (@($all | Where-Object { $_ -and -not $seen.ContainsKey($_.TrimEnd('\')) } | ForEach-Object { $seen[$_.TrimEnd('\')] = 1; $_ }) -join ';')
}

function Install-Uv { Install-Package 'astral-sh.uv' }
function Install-Psmux { Install-Package 'marlocarlo.psmux' }
function Install-Git { Install-Package 'Git.Git' }

function Invoke-Ears {
    param([string[]]$Arguments)
    $e = Find-Tool 'ears'
    if (-not $e) { throw 'ears is not on PATH: the kit step did not finish' }
    $r = Invoke-Tool $e $Arguments
    Write-Output $r.Out
    if ($r.Code -ne 0) { throw ('ears {0}: exit {1}' -f ($Arguments -join ' '), $r.Code) }
}

# The Silero speech detector (2.3 MB), pinned by its checksum in ears itself.
function Install-Detector { Invoke-Step 'ears install' { Invoke-Ears @('install') } }

# Listening stays off: no --listen here, ever. The microphone check waits for a
# sound nobody is asked to make, so it is off for this one command (install.sh).
function Install-Voice {
    if ($script:VoiceInstalled) { Write-Output '  The voice jobs are replaced: the microphone stops listening for a few seconds.' }
    Invoke-Step ('ears {0}' -f ((Get-VoiceArguments) -join ' ')) {
        $env:EARS_MIC_CHECK_S = '0'
        try { Invoke-Ears (Get-VoiceArguments) } finally { Remove-Item Env:\EARS_MIC_CHECK_S }
    }
}

# Runs a tool found on PATH, shows its output, fails on a non-zero exit unless
# that exit is in -Allowed. Returns the exit code.
function Invoke-Shown {
    param([string]$Name, [string[]]$Arguments, [int[]]$Allowed = @(0))
    $t = Find-Tool $Name
    if (-not $t) { throw ('{0} is not on PATH' -f $Name) }
    $r = Invoke-Tool $t $Arguments
    # Write-Host: its callers throw this function's output away or read its
    # exit code, and a tool that fails must be seen saying why.
    if ($r.Out.Trim()) { Write-Host $r.Out.TrimEnd() }
    if ($Allowed -notcontains $r.Code) { throw ('{0} {1}: exit {2}' -f $Name, ($Arguments -join ' '), $r.Code) }
    return $r.Code
}

# Claude Code's own Windows installer, the line its docs give
# (code.claude.com/docs/en/setup, read 2026-12-24); no administrator needed.
# It runs in a child PowerShell so its variables stay out of this script.
function Install-Claude {
    Invoke-Step 'irm https://claude.ai/install.ps1 | iex' {
        $ps = Join-Path $PSHOME 'powershell.exe'
        if (-not (Test-Path -LiteralPath $ps)) { $ps = Join-Path $PSHOME 'pwsh.exe' }
        & $ps -NoProfile -ExecutionPolicy Bypass -Command 'irm https://claude.ai/install.ps1 | iex'
        if ($LASTEXITCODE -ne 0) { throw ('the Claude Code installer: exit {0}' -f $LASTEXITCODE) }
    }
    Add-LocalBinToPath
    if (-not $DryRun) { Update-Path }
}

# The extras sessionkit asks for (sessionvoice[capture], sessionphone[media],
# settled[kit]). An override line replaces the requirement whole, so without its
# extras the voice's capture libraries (scipy, onnxruntime, webrtcvad) are left
# out (SessionKit-NATIVE, VM, 2026-12-25). Read from the source's own sessionkit
# pyproject.toml when it is there, else these.
$KitExtrasDefault = @{ sessionvoice = 'capture'; sessionphone = 'media'; settled = 'kit' }

function Get-KitExtras {
    param([string]$Root)
    $out = @{}
    foreach ($k in $KitExtrasDefault.Keys) { $out[$k] = $KitExtrasDefault[$k] }
    $pp = Join-Path $Root 'sessionkit\pyproject.toml'
    if (Test-Path -LiteralPath $pp) {
        foreach ($m in [regex]::Matches([IO.File]::ReadAllText($pp), '"([A-Za-z0-9_.-]+)\[([A-Za-z0-9_,.-]+)\]')) {
            $out[$m.Groups[1].Value] = $m.Groups[2].Value
        }
    }
    return $out
}

# From PyPI, or with -Source FOLDER from local package folders (one folder per
# package with a pyproject.toml, as docs-local kit-src.sh makes them): each one
# overrides the package of its name, and a sessionkit folder is installed itself.
function Get-KitArguments {
    # --reinstall: the kit step also runs when the kit is there but incomplete
    # (Test-KitImports); a plain install would say "already installed" and do nothing.
    $a = @('tool', 'install', '--reinstall', '--python', $KitPython)
    if (-not $Source) { return ,($a + @('sessionkit')) }
    $root = (Resolve-Path -LiteralPath $Source).Path
    $pkgs = @(Get-ChildItem -LiteralPath $root -Directory | Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName 'pyproject.toml') })
    if ($pkgs.Count -eq 0) { throw ('no package folders (with pyproject.toml) in {0}' -f $root) }
    $extras = Get-KitExtras $root
    $lines = @($pkgs | ForEach-Object {
        $name = $_.Name
        if ($extras.ContainsKey($name)) { $name = '{0}[{1}]' -f $name, $extras[$name] }
        '{0} @ file:///{1}' -f $name, ($_.FullName -replace '\\', '/')
    })
    $over = Join-Path $env:TEMP 'sessionkit-overrides.txt'
    $a += @('--overrides', $over)
    $kit = @($pkgs | Where-Object { $_.Name -eq 'sessionkit' })
    if ($kit.Count -gt 0) { $a += $kit[0].FullName } else { $a += 'sessionkit' }
    $script:OverrideLines = $lines
    $script:OverrideFile = $over
    return ,$a
}

function Install-Kit {
    $a = Get-KitArguments
    $say = 'uv {0}' -f ($a -join ' ')
    if ($Source) { $say = '{0}  (overrides: {1})' -f $say, (($script:OverrideLines | ForEach-Object { ($_ -split ' ')[0] }) -join ', ') }
    Invoke-Step $say {
        if ($Source) { [IO.File]::WriteAllLines($script:OverrideFile, [string[]]$script:OverrideLines, (New-Object Text.UTF8Encoding($false))) }
        [void](Invoke-Shown 'uv' $a)
        Update-Path
    }
    Add-LocalBinToPath
}

function Install-Plugins {
    Invoke-Step ('claude plugin marketplace add {0}  (only when not listed yet)' -f $Marketplace) {
        $list = (Invoke-Tool (Find-Tool 'claude') @('plugin', 'marketplace', 'list')).Out
        if ($list -notmatch [regex]::Escape(($Marketplace -split '/')[0])) { [void](Invoke-Shown 'claude' @('plugin', 'marketplace', 'add', $Marketplace)) }
    }
    Invoke-Step ('claude plugin install {0}' -f $Plugin) { [void](Invoke-Shown 'claude' @('plugin', 'install', $Plugin)) }
}

# Exit 4 is not a failure: the operator is set and mail steps are left for the
# person, which the end says.
function Install-Setup {
    Invoke-Step 'sessionkit setup' {
        $code = Invoke-Shown 'sessionkit' @('setup') -Allowed @(0, $SetupStepsLeft)
        if ($code -eq $SetupStepsLeft) {
            $ids = Get-SetupLeft (Invoke-Tool (Find-Tool 'sessionkit') @('setup', '--dry-run')).Out
            if (Test-OnlySearchLeft $ids) { $script:Left += 'mail search is not available on Windows yet (notmuch); mail itself works' }
            else { $script:Left += 'mail steps from sessionkit setup (listed above)' }
        }
    }
}

# Never fails the install (install.sh): a refusal is left for the person.
function Install-Hooks {
    Invoke-Step 'pager settings hooks on' {
        try { [void](Invoke-Shown 'pager' @('settings', 'hooks', 'on')) }
        catch { $script:Left += ('mail hooks: {0}; or set "hooks": true in %USERPROFILE%\.sessionkit\mail\settings\mail.json' -f $_.Exception.Message) }
    }
}

function Get-NeededSteps {
    $named = @($script:Rows | Where-Object { $_.State -eq 'missing' -and $_.Step } | ForEach-Object { $_.Step })
    # -Source means "install these folders": the kit step runs even over a kit
    # that is there, or the old code would stay.
    if ($Source) { $named += 'kit' }
    # New code may register its tasks differently: re-register voice jobs that
    # are there (never install voice for the first time only because of -Source).
    if ($Source -and $script:VoiceInstalled) { $named += 'voice' }
    # The hooks step is cheap and never fails: it runs with any other step, so a
    # setup finished by hand (or a window closed after setup) still gets it.
    if ($named.Count -gt 0) { $named += 'hooks' }
    $need = @($InstallSteps | Where-Object { $named -contains $_ })
    return ,$need
}

function Write-Plan {
    $need = Get-NeededSteps
    if ($need.Count -eq 0) { Write-Output 'Nothing to install.'; return }
    Write-Output ('It would install these {0}, in this order (nothing runs: -DryRun):' -f $need.Count)
    $i = 0
    foreach ($s in $need) {
        $i++
        Write-Output ('{0,4}. {1}' -f $i, $s)
        & ('Install-' + $s)
    }
}

# The one question, then every needed step in order; the first failure stops.
# Enter means yes, as in install.sh. It reads the console, and with no console
# (input redirected) it refuses unless -Yes is given.
function Invoke-Install {
    $need = Get-NeededSteps
    Write-Output ''
    if ($need.Count -eq 0) { Write-Output 'Nothing to install.'; $script:ExitCode = $Exit.Ok; return }
    Write-Output ('It will install these {0}, in this order:' -f $need.Count)
    $i = 0
    foreach ($s in $need) { $i++; Write-Output ('{0,4}. {1}' -f $i, $s) }
    Write-Output ''
    if (@($need | Where-Object { @('uv', 'psmux', 'git') -contains $_ }).Count -gt 0) {
        Write-Output 'winget installs for your account only and accepts each package''s licence terms for you (--accept-package-agreements).'
    }
    if ((@($need | Where-Object { @('claude', 'kit') -contains $_ }).Count -gt 0) -and -not (Test-LocalBinOnPath)) {
        Write-Output ('It adds {0} to your user PATH.' -f (Join-Path $env:USERPROFILE '.local\bin'))
    }
    Write-Output 'Nothing else in Windows changes, and listening stays off.'
    if (-not $Yes) {
        if ([Console]::IsInputRedirected) {
            Write-Output 'No console to ask in: run it in a PowerShell window, or add -Yes.'
            $script:ExitCode = $Exit.Refused; return
        }
        $a = Read-Host 'Install? [Y/n]'
        if ($a -and ($a.Trim() -notmatch '^(y|yes)$')) { Write-Output 'Nothing installed.'; $script:ExitCode = $Exit.Refused; return }
    }
    $script:Left = @()
    $i = 0
    foreach ($s in $need) {
        $i++
        Write-Output ''
        Write-Output ('{0}/{1}. {2}' -f $i, $need.Count, $s)
        try { & ('Install-' + $s) }
        catch {
            Write-Output ('Stopped at {0}: {1}' -f $s, $_.Exception.Message)
            Write-Output 'What ran before it stays installed; run this again to go on.'
            $script:ExitCode = $Exit.Failed; return
        }
    }
    Write-Output ''
    Write-Output 'Done.'
    foreach ($l in $script:Left) { Write-Output ('  left for you: {0}' -f $l) }
    $script:ExitCode = $Exit.Ok
}

# --- Main -------------------------------------------------------------------

function Write-Rows {
    $mark = @{ ok = '[ok]  '; missing = '[--]  '; warn = '[!!]  '; info = '[  ]  ' }
    foreach ($r in $script:Rows) {
        $line = '{0}{1}' -f $mark[$r.State], $r.Name
        if ($r.Detail) { $line = '{0}: {1}' -f $line, $r.Detail }
        Write-Output $line
        if ($r.State -eq 'missing' -and $r.Fix) { Write-Output ('        add it: {0}' -f $r.Fix) }
    }
}

function Invoke-Checks {
    foreach ($name in $CheckRows) {
        try { & $name }
        catch { Add-Row -Name $name -State warn -Detail ('the check failed: {0}' -f $_.Exception.Message) }
    }
}

function Main {
    if ($Help) {
        Write-Output 'Start it with:  powershell -ExecutionPolicy Bypass -File install.ps1 -Check'
        Write-Output '(that lets this one file run; your execution policy is not changed)'
        Write-Output ''
        Write-Output 'install.ps1 -Check    the doctor: what is there, what is missing; changes nothing'
        Write-Output 'install.ps1 -DryRun   the checks, then each install step it would run; runs none'
        Write-Output 'install.ps1           the checks, one question, then the install (-Yes answers it)'
        Write-Output '  -Source FOLDER      install the kit from local package folders instead of PyPI'
        $script:ExitCode = $Exit.Ok; return
    }
    # Without [CmdletBinding()] PowerShell puts an unknown option in $args and runs on,
    # (captured at the top as $script:Unknown),
    # so a typo such as -Chek would reach the install question. Refuse it instead.
    if ($script:Unknown.Count -gt 0) {
        Write-Output ('Unknown option: {0}. See: install.ps1 -Help' -f ($script:Unknown -join ' '))
        $script:ExitCode = $Exit.Refused; return
    }
    if ($Source -and -not (Test-Path -LiteralPath $Source -PathType Container)) {
        Write-Output ('-Source {0}: no such folder. Give the folder that holds the package folders (each with a pyproject.toml).' -f $Source)
        $script:ExitCode = $Exit.Refused; return
    }
    if ($Source -and -not @(Get-ChildItem -LiteralPath $Source -Directory | Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName 'pyproject.toml') })) {
        Write-Output ('-Source {0}: no package folders in it (folders with a pyproject.toml, such as sessionkit).' -f $Source)
        $script:ExitCode = $Exit.Refused; return
    }
    # Folders made from an elevated prompt were closed to the person's own
    # processes (validation log V224, V228), so it never runs as administrator.
    if (Test-IsAdmin) {
        Write-Output 'Please run this from a normal PowerShell, not as administrator.'
        $script:ExitCode = $Exit.Refused; return
    }
    # A window opened before an earlier run added tools still has the old PATH;
    # this changes only this process's copy.
    Update-Path
    Invoke-Checks
    Write-Rows
    if ($DryRun) {
        Write-Output ''
        Write-Plan
        $script:ExitCode = $Exit.Ok; return
    }
    if (-not $Check) { Invoke-Install; return }
    $missing = @($script:Rows | Where-Object { $_.State -eq 'missing' }).Count
    if ($missing -gt 0) {
        Write-Output ''
        Write-Output ('{0} missing. To add them: install.ps1   (or install.ps1 -DryRun to see each step first)' -f $missing)
        $script:ExitCode = $Exit.Missing; return
    }
    $script:ExitCode = $Exit.Ok
}

Main
exit $script:ExitCode
