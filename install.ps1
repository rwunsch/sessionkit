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
    [switch]$Help
)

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
$Exit = @{ Ok = 0; Missing = 1; Refused = 2; NotBuilt = 3 }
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
        [string]$Fix = ''
    )
    [void]$script:Rows.Add([pscustomobject]@{ Name = $Name; State = $State; Detail = $Detail; Fix = $Fix })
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
    $out = & $Path @Arguments 2>&1 | ForEach-Object { "$_" } | Out-String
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
    Add-Row -Name 'Git Bash' -State missing -Detail 'not found (hooks and Claude Code need it)' -Fix 'winget install --scope user Git.Git'
}

# A Session Kit already running in WSL hears the same microphone: both would
# answer. Only asks a distribution that is already running, so it never starts
# WSL itself.
function Test-WslKit {
    $wsl = Find-Tool 'wsl'
    if (-not $wsl) { Add-Row -Name 'Session Kit in WSL' -State info -Detail 'no WSL'; return }
    $env:WSL_UTF8 = '1'
    $running = (Invoke-Tool $wsl @('--list', '--running', '--quiet')).Out -split "`r?`n" | Where-Object { $_.Trim() }
    if (-not $running) { Add-Row -Name 'Session Kit in WSL' -State info -Detail 'WSL is not running'; return }
    $r = Invoke-Tool $wsl @('-e', 'systemctl', '--user', 'is-active', $WslKeeper)
    if ($r.Out.Trim() -eq 'active') {
        Add-Row -Name 'Session Kit in WSL' -State warn -Detail 'running: a native kit would hear and answer too. Listening stays off after install until you choose.'
    } else {
        Add-Row -Name 'Session Kit in WSL' -State info -Detail 'not running'
    }
}

function Test-Claude {
    $c = Find-Tool 'claude'
    if ($c) {
        $v = (Invoke-Tool $c @('--version')).Out.Trim()
        Add-Row -Name 'Claude Code' -State ok -Detail $v
    } else {
        Add-Row -Name 'Claude Code' -State missing -Detail 'not on PATH' -Fix 'Claude Code for Windows: https://claude.ai/download'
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
        Add-Row -Name 'Session Kit' -State missing -Detail 'not installed' -Fix ("uv tool install --python {0} sessionkit" -f $KitPython)
    }
}

# Setup is done when its dry run exits 0; 4 means mail steps are left.
function Test-Setup {
    $sk = Find-Tool 'sessionkit'
    if (-not $sk) { Add-Row -Name 'Session Kit setup' -State missing -Detail 'needs Session Kit first' -Fix 'sessionkit setup'; return }
    $code = (Invoke-Tool $sk @('setup', '--dry-run')).Code
    if ($code -eq 0) {
        Add-Row -Name 'Session Kit setup' -State ok -Detail 'done'
    } elseif ($code -eq $SetupStepsLeft) {
        Add-Row -Name 'Session Kit setup' -State missing -Detail 'mail steps left' -Fix 'sessionkit setup'
    } else {
        Add-Row -Name 'Session Kit setup' -State missing -Detail 'not done' -Fix 'sessionkit setup'
    }
}

# install.sh does not ask the pager in --check either: the installer turns the
# hooks on after setup.
function Test-Hooks {
    Add-Row -Name 'Mail hooks' -State info -Detail 'turned on by the installer after setup; not checked here'
}

function Test-Plugins {
    $c = Find-Tool 'claude'
    if (-not $c) { Add-Row -Name 'Claude Code plugins' -State missing -Detail 'needs Claude Code first' -Fix "claude plugin install $Plugin"; return }
    $out = (Invoke-Tool $c @('plugin', 'list')).Out
    if ($out -match [regex]::Escape($Plugin)) {
        Add-Row -Name 'Claude Code plugins' -State ok -Detail $Plugin
    } else {
        Add-Row -Name 'Claude Code plugins' -State missing -Detail 'missing' -Fix ("claude plugin marketplace add {0}; claude plugin install {1}" -f $Marketplace, $Plugin)
    }
}

function Test-VoiceNote {
    Add-Row -Name 'Speech servers' -State info -Detail 'they run in WSL: after a Windows logon, native voice is deaf and mute until WSL runs'
}

$CheckRows = @(
    'Test-GitBash',
    'Test-WslKit',
    'Test-Claude',
    'Test-Kit',
    'Test-Setup',
    'Test-Hooks',
    'Test-Plugins',
    'Test-VoiceNote'
)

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
        Write-Output 'install.ps1 -Check    the doctor: what is there, what is missing; changes nothing'
        $script:ExitCode = $Exit.Ok; return
    }
    # Folders made from an elevated prompt were closed to the person's own
    # processes (validation log V224, V228), so it never runs as administrator.
    if (Test-IsAdmin) {
        Write-Output 'Please run this from a normal PowerShell, not as administrator.'
        $script:ExitCode = $Exit.Refused; return
    }
    if (-not $Check) {
        Write-Output 'Installing is not built yet. Run with -Check to see what is there.'
        $script:ExitCode = $Exit.NotBuilt; return
    }
    Invoke-Checks
    Write-Rows
    $missing = @($script:Rows | Where-Object { $_.State -eq 'missing' }).Count
    if ($missing -gt 0) {
        Write-Output ''
        Write-Output ('{0} missing.' -f $missing)
        $script:ExitCode = $Exit.Missing; return
    }
    $script:ExitCode = $Exit.Ok
}

Main
exit $script:ExitCode
