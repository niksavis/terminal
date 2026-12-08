$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$Usage = @'
usage: trun [-d DESCRIPTION] [-a SECONDS] [--] COMMAND

Runs COMMAND with pwsh -NoProfile -Command in a new process in the current folder.
  -d DESCRIPTION  a short description, saved with the run
  -a SECONDS      async_after: move the command to the background after
                  this many seconds, 0 to 3600 (default 120; 0 starts it
                  in the background at once)
The first line states the result: "[trun] exit N | L lines, B bytes | saved
PATH" or "[trun] background pid N | log PATH". Then come at most 400 lines and
12000 bytes from the head and the same from the tail of the merged output,
with one marker line for what is left out. The full output is saved under
LOCALAPPDATA\terminal\runs. The last line is "exit N" or "background pid N
log PATH". Stop a background run with Stop-Process -Id N; that stops the pwsh
that runs the command, not the programs it started. Stop the whole tree with
taskkill /T /F /PID N.
  TRUN_LINES      lines from the head and from the tail (default 400)
  TRUN_MAX_BYTES  bytes from the head and the tail together (default 24000)
Inside Claude Code, set the Bash tool timeout above async_after and keep
async_after at most 590, or Claude moves trun to its own background task.
'@

function Stop-WithRefusal([string]$Reason) {
    [Console]::Error.WriteLine("trun: $Reason")
    [Console]::Error.WriteLine('usage: trun -a SECONDS -d DESCRIPTION -- COMMAND (see trun --help)')
    exit 2
}

function Write-Raw([byte[]]$Bytes, [int]$Count) {
    if ($Count -le 0) {
        return
    }
    $text = [Text.Encoding]::UTF8.GetString($Bytes, 0, $Count)
    if ($text.EndsWith("`n")) {
        $text = $text.Substring(0, $text.Length - 1)
    }
    foreach ($line in $text.Split("`n")) {
        Write-Output $line.TrimEnd("`r")
    }
}

function Write-Line([string]$Text) {
    Write-Output $Text
}

function Get-WholeNumber([string]$Name, [string]$Value) {
    if ($Value -notmatch '^[0-9]{1,9}$') {
        Stop-WithRefusal "$Name must be a whole number, not '$Value'"
    }
    return [int]$Value
}

$Description = ''
$AsyncAfter = '120'
$rest = [Collections.Generic.List[string]]::new()
$index = 0
while ($index -lt $args.Count) {
    $word = [string]$args[$index]
    if ($word -in @('-h', '--help', '-?', '/?')) {
        [Console]::Out.Write($Usage + [Environment]::NewLine)
        exit 0
    } elseif ($word -eq '-d') {
        if ($index + 1 -ge $args.Count) { Stop-WithRefusal '-d needs a description' }
        $Description = [string]$args[$index + 1]
        $index += 2
    } elseif ($word -eq '-a') {
        if ($index + 1 -ge $args.Count) { Stop-WithRefusal '-a needs async_after seconds' }
        $AsyncAfter = [string]$args[$index + 1]
        $index += 2
    } elseif ($word -eq '--') {
        $index += 1
        break
    } elseif ($word.StartsWith('-')) {
        Stop-WithRefusal "unknown option $word"
    } else {
        break
    }
}
while ($index -lt $args.Count) {
    $rest.Add([string]$args[$index])
    $index += 1
}
$Command = $rest.ToArray()

if ($AsyncAfter -notmatch '^[0-9]{1,4}$' -or [int]$AsyncAfter -gt 3600) {
    Stop-WithRefusal "async_after must be a whole number of seconds from 0 to 3600, not '$AsyncAfter'"
}
$asyncSeconds = [int]$AsyncAfter

if (-not $Command -or $Command.Count -ne 1) {
    Stop-WithRefusal 'give the command as one argument'
}
$commandText = $Command[0]
if ([string]::IsNullOrEmpty($commandText)) {
    Stop-WithRefusal 'the command is empty'
}

$sideLines = Get-WholeNumber 'TRUN_LINES' ($(if ($null -ne $env:TRUN_LINES) { $env:TRUN_LINES } else { '400' }))
$maxBytes = Get-WholeNumber 'TRUN_MAX_BYTES' ($(if ($null -ne $env:TRUN_MAX_BYTES) { $env:TRUN_MAX_BYTES } else { '24000' }))
$sideBytes = [int][Math]::Floor($maxBytes / 2)

if ($PWD.Provider.Name -ne 'FileSystem') {
    Stop-WithRefusal "the current location $PWD is not a folder; Set-Location to a folder first"
}
$folder = $PWD.ProviderPath

$stateHome = $env:LOCALAPPDATA
if ([string]::IsNullOrEmpty($stateHome) -or -not [IO.Path]::IsPathFullyQualified($stateHome)) {
    $stateHome = [Environment]::GetFolderPath([Environment+SpecialFolder]::LocalApplicationData)
    $env:LOCALAPPDATA = $stateHome
}
if ([string]::IsNullOrEmpty($stateHome) -or -not [IO.Path]::IsPathFullyQualified($stateHome)) {
    Stop-WithRefusal 'set LOCALAPPDATA to an absolute folder; it is not one, so trun has no place for its logs'
}
$runs = Join-Path (Join-Path $stateHome 'terminal') 'runs'
try {
    [void][IO.Directory]::CreateDirectory($runs)
} catch {
    Stop-WithRefusal "cannot create $runs"
}
$runId = '{0}-{1}-{2}' -f [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssZ'), $PID, (Get-Random -Maximum 32768)
$log = Join-Path $runs "$runId.log"
if ($log -match '[%"]') {
    Stop-WithRefusal "the log path $log holds a % or a quote; set LOCALAPPDATA to a plain folder"
}

$quotedFolder = $folder -replace "'", "''"
$script = "Set-Location -LiteralPath '$quotedFolder'; [Console]::OutputEncoding = [Text.UTF8Encoding]::new(`$false); `$PSStyle.OutputRendering = 'PlainText'`n" + $commandText
$encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($script))
$pwshPath = [Environment]::ProcessPath
$inner = '"{0}" -NoProfile -NonInteractive -OutputFormat Text -EncodedCommand {1} <NUL >"{2}" 2>&1' -f $pwshPath, $encoded, $log
$arguments = '/d /s /c "' + $inner + '"'
if ($arguments.Length -gt 32000) {
    Stop-WithRefusal 'the command is too long for one Windows command line; put it in a .ps1 file and run that file'
}

$start = [Diagnostics.ProcessStartInfo]::new($env:ComSpec, $arguments)
$start.UseShellExecute = $true
$start.WindowStyle = [Diagnostics.ProcessWindowStyle]::Hidden
$start.WorkingDirectory = $runs
$shell = [Diagnostics.Process]::Start($start)

$runPid = $shell.Id
$deadline = [DateTime]::UtcNow.AddSeconds(5)
while ([DateTime]::UtcNow -lt $deadline) {
    $child = Get-CimInstance Win32_Process -Filter "ParentProcessId = $($shell.Id) AND Name = 'pwsh.exe'" -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($child) {
        $runPid = [int]$child.ProcessId
        break
    }
    if ($shell.HasExited) {
        break
    }
    Start-Sleep -Milliseconds 50
}

$record = @(
    "description: $Description"
    "folder: $folder"
    "async_after: $asyncSeconds"
    "pid: $runPid"
    "command: $commandText"
) -join "`n"
[IO.File]::WriteAllText((Join-Path $runs "$runId.cmd"), $record + "`n", [Text.UTF8Encoding]::new($false))

if ([Console]::IsOutputRedirected) {
    [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
}

if (-not $shell.WaitForExit([int]($asyncSeconds * 1000))) {
    Write-Line "[trun] background pid $runPid | log $log"
    Write-Line "[trun] still running after $asyncSeconds s; moved to the background"
    Write-Line "[trun] read: Get-Content -Tail 50 $log   stop: Stop-Process -Id $runPid   stop the whole tree: taskkill /T /F /PID $runPid"
    Write-Line "background pid $runPid log $log"
    exit 0
}
$shell.WaitForExit()
$status = $shell.ExitCode

$stream = [IO.File]::Open($log, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::ReadWrite)
try {
    $totalBytes = $stream.Length
    $totalLines = 0
    $buffer = [byte[]]::new(65536)
    $last = -1
    while (($read = $stream.Read($buffer, 0, $buffer.Length)) -gt 0) {
        $totalLines += [Linq.Enumerable]::Count([ArraySegment[byte]]::new($buffer, 0, $read), [Func[byte, bool]] { param($b) $b -eq 10 })
        $last = $buffer[$read - 1]
    }
    if ($totalBytes -gt 0 -and $last -ne 10) {
        $totalLines += 1
    }

    Write-Line "[trun] exit $status | $totalLines lines, $totalBytes bytes | saved $log"

    if ($totalLines -le ($sideLines * 2) -and $totalBytes -le $maxBytes) {
        $all = [byte[]]::new($totalBytes)
        [void]$stream.Seek(0, [IO.SeekOrigin]::Begin)
        $got = 0
        while ($got -lt $totalBytes) {
            $n = $stream.Read($all, $got, $totalBytes - $got)
            if ($n -le 0) { break }
            $got += $n
        }
        Write-Raw $all $got
    } else {
        $headSize = [int][Math]::Min($totalBytes, [long]$sideBytes)
        $head = [byte[]]::new($headSize)
        [void]$stream.Seek(0, [IO.SeekOrigin]::Begin)
        $got = 0
        while ($got -lt $headSize) {
            $n = $stream.Read($head, $got, $headSize - $got)
            if ($n -le 0) { break }
            $got += $n
        }
        $headFull = 0
        $headUsed = 0
        for ($i = 0; $i -lt $got -and $headFull -lt $sideLines; $i++) {
            if ($head[$i] -eq 10) {
                $headFull += 1
                $headUsed = $i + 1
            }
        }
        $headPartial = 0
        if ($headFull -eq 0 -and $sideBytes -gt 0) {
            $headUsed = $got
            $headPartial = 1
        }

        $room = [Math]::Min([long]$sideLines, $totalLines - $headFull - $headPartial)
        $tailStart = [Math]::Max([long]$headUsed, $totalBytes - $sideBytes - 1)
        $tailSize = [int]($totalBytes - $tailStart)
        $tail = [byte[]]::new($tailSize)
        [void]$stream.Seek($tailStart, [IO.SeekOrigin]::Begin)
        $got = 0
        while ($got -lt $tailSize) {
            $n = $stream.Read($tail, $got, $tailSize - $got)
            if ($n -le 0) { break }
            $got += $n
        }
        $ends = $got
        $scan = $got - 1
        if ($scan -ge 0 -and $tail[$scan] -eq 10) {
            $scan -= 1
        }
        $tailFull = 0
        $tailFrom = $ends
        while ($tailFull -lt $room -and $scan -ge -1) {
            $cut = $scan
            while ($cut -ge 0 -and $tail[$cut] -ne 10) {
                $cut -= 1
            }
            if ($cut -lt 0 -and $tailStart -gt $headUsed) {
                break
            }
            if ($ends - ($cut + 1) -gt $sideBytes) {
                break
            }
            $tailFrom = $cut + 1
            $tailFull += 1
            $scan = $cut - 1
            if ($cut -lt 0) {
                break
            }
        }
        $tailPartial = 0
        if ($tailFull -eq 0 -and $room -gt 0 -and $sideBytes -gt 0) {
            $tailFrom = [Math]::Max(0, $ends - $sideBytes)
            $tailPartial = 1
        } elseif ($tailFull -eq 0 -and $headPartial -eq 1 -and $totalLines -eq 1 -and $sideBytes -gt 0) {
            $tailFrom = [Math]::Max(0, $ends - $sideBytes)
        }
        $tailUsed = $ends - $tailFrom

        Write-Raw $head $headUsed
        $shown = $headFull + $tailFull + $headPartial + $tailPartial
        $omittedBytes = $totalBytes - $headUsed - $tailUsed
        Write-Line "[trun] $($totalLines - $shown) lines, $omittedBytes bytes omitted; full output: $log"
        $tailBytes = [byte[]]::new($tailUsed)
        [Array]::Copy($tail, $tailFrom, $tailBytes, 0, $tailUsed)
        Write-Raw $tailBytes $tailUsed
    }
} finally {
    $stream.Dispose()
}
Write-Line "[trun] output saved: $log"
Write-Line "exit $status"
exit $status
