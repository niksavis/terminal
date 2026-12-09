from __future__ import annotations

import contextlib
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import pytest

TEMPLATES = Path(__file__).resolve().parents[1] / "terminal_setup" / "templates"
BASH = shutil.which("bash")
PWSH = shutil.which("pwsh")
ON_WINDOWS = sys.platform == "win32"

LAST_BACKGROUND = re.compile(r"^background pid (\d+) log (.+)$")


@dataclass(frozen=True)
class Runner:
    name: str
    argv: tuple[str, ...]
    state_variable: str
    state_parts: tuple[str, ...]
    stop_hint: str
    tree_stop_hint: str
    tree_stop_argv: tuple[str, ...]
    spawn_grandchild: str
    missing_command_exit: int
    echo: str
    sleep_then_echo: str
    begun_sleep_finished: str
    sleep_long: str
    sleep_then_finished: str
    in_order: str
    count: str
    wide: str
    huge: str
    no_newline: str
    exit_with: str
    set_state: str
    read_state: str

    def state_root(self, base: Path) -> Path:
        return base.joinpath(*self.state_parts)


BASH_RUNNER = Runner(
    name="bash",
    argv=(str(BASH), str(TEMPLATES / "trun.sh")),
    state_variable="XDG_STATE_HOME",
    state_parts=("terminal", "runs"),
    stop_hint="kill -- -{pid}",
    tree_stop_hint="kill -- -{pid}",
    tree_stop_argv=("kill", "--", "-{pid}"),
    spawn_grandchild="sleep 40 & echo child=$!; wait",
    missing_command_exit=127,
    echo="echo {text}",
    sleep_then_echo="sleep {seconds}; echo {text}",
    begun_sleep_finished="echo begun; sleep 30; echo finished",
    sleep_long="sleep 30",
    sleep_then_finished="sleep 1; echo finished",
    in_order="echo one; echo two >&2; echo three; echo four >&2",
    count="seq 1 {n}",
    wide='for i in $(seq 1 1000); do printf "line %04d %070d\\n" "$i" 0; done',
    huge="printf 'a%.0s' $(seq 1 30000); printf 'z%.0s' $(seq 1 30000); echo",
    no_newline="printf 'no newline'",
    exit_with="echo out; exit {code}",
    set_state="pwd; cd /; export TRUN_PROBE=set; alias probe=true; shopt -s expand_aliases",
    read_state="pwd; echo probe=${TRUN_PROBE-unset}; alias probe || echo no-alias",
)

PWSH_RUNNER = Runner(
    name="pwsh",
    argv=(str(PWSH), "-NoProfile", "-NonInteractive", "-File", str(TEMPLATES / "trun.ps1")),
    state_variable="LOCALAPPDATA",
    state_parts=("terminal", "runs"),
    stop_hint="Stop-Process -Id {pid}",
    tree_stop_hint="taskkill /T /F /PID {pid}",
    tree_stop_argv=("taskkill", "/T", "/F", "/PID", "{pid}"),
    spawn_grandchild=(
        "$p = Start-Process ping -ArgumentList '-n', '40', '127.0.0.1' -PassThru -NoNewWindow; "
        "'child=' + $p.Id; $p.WaitForExit()"
    ),
    missing_command_exit=1,
    echo="Write-Output {text}",
    sleep_then_echo="Start-Sleep -Seconds {seconds}; Write-Output {text}",
    begun_sleep_finished="'begun'; Start-Sleep -Seconds 30; 'finished'",
    sleep_long="Start-Sleep -Seconds 30",
    sleep_then_finished="Start-Sleep -Seconds 1; 'finished'",
    in_order=(
        "[Console]::Out.WriteLine('one'); [Console]::Error.WriteLine('two'); "
        "[Console]::Out.WriteLine('three'); [Console]::Error.WriteLine('four')"
    ),
    count="1..{n}",
    wide="1..1000 | ForEach-Object { 'line {0:d4} {1}' -f $_, ('0' * 70) }",
    huge="('a' * 30000) + ('z' * 30000)",
    no_newline="[Console]::Out.Write('no newline')",
    exit_with="'out'; exit {code}",
    set_state=(
        "(Get-Location).ProviderPath; Set-Location \\; $env:TRUN_PROBE = 'set'; "
        "Set-Alias probe Get-Date"
    ),
    read_state=(
        "(Get-Location).ProviderPath; 'probe=' + $(if ($env:TRUN_PROBE) { $env:TRUN_PROBE } "
        "else { 'unset' }); if (-not (Get-Alias probe -ErrorAction SilentlyContinue)) "
        "{ 'no-alias' }"
    ),
)


@pytest.fixture(
    params=[
        pytest.param(
            BASH_RUNNER,
            id="bash",
            marks=pytest.mark.skipif(
                ON_WINDOWS or BASH is None,
                reason="trun.sh is the runner on Linux, WSL and macOS",
            ),
        ),
        pytest.param(
            PWSH_RUNNER,
            id="pwsh",
            marks=pytest.mark.skipif(
                not ON_WINDOWS or PWSH is None,
                reason="trun.ps1 is the runner on Windows and needs pwsh 7",
            ),
        ),
    ]
)
def runner(request: pytest.FixtureRequest) -> Runner:
    return request.param


@pytest.fixture
def work(tmp_path: Path) -> Path:
    folder = tmp_path / "work"
    folder.mkdir()
    return folder


@pytest.fixture
def state(tmp_path: Path) -> Path:
    return tmp_path / "state"


def clean_environment() -> dict[str, str]:
    return {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("GIT_", "TRUN_")) and key not in ("TRUN_PROBE",)
    }


def call(
    runner: Runner,
    work: Path,
    environment: dict[str, str],
    *arguments: str,
    timeout: float = 60,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [*runner.argv, *arguments],
        cwd=work,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=timeout,
        check=False,
    )


def run_trun(
    runner: Runner,
    work: Path,
    state: Path,
    *arguments: str,
    timeout: float = 60,
    extra: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    environment = clean_environment()
    environment[runner.state_variable] = str(state)
    environment.update(extra or {})
    return call(runner, work, environment, *arguments, timeout=timeout)


def lines_of(result: subprocess.CompletedProcess[str]) -> list[str]:
    return result.stdout.splitlines()


def body_of(result: subprocess.CompletedProcess[str]) -> list[str]:
    return lines_of(result)[1:]


def saved_path(result: subprocess.CompletedProcess[str]) -> Path:
    for line in lines_of(result):
        if line.startswith("[trun] output saved: "):
            return Path(line.removeprefix("[trun] output saved: "))
    raise AssertionError(f"no saved output path in: {result.stdout!r}")


def saved_lines(path: Path) -> list[bytes]:
    return path.read_bytes().splitlines(keepends=True)


def record_of(log: Path) -> dict[str, str]:
    fields: dict[str, str] = {}
    for line in log.with_suffix(".cmd").read_text(encoding="utf-8").splitlines():
        key, _, value = line.partition(": ")
        fields.setdefault(key, value)
    return fields


def alive(pid: int) -> bool:
    if ON_WINDOWS:
        listing = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}", "/NH", "/FO", "CSV"],
            capture_output=True,
            text=True,
            check=False,
        )
        return f'"{pid}"' in listing.stdout
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def stop(pid: int) -> None:
    if ON_WINDOWS:
        subprocess.run(
            [
                str(PWSH),
                "-NoProfile",
                "-Command",
                f"Stop-Process -Id {pid} -ErrorAction SilentlyContinue",
            ],
            capture_output=True,
            check=False,
        )
        return
    try:
        os.killpg(pid, signal.SIGKILL)
    except ProcessLookupError:
        return
    except PermissionError:
        if not gone_or_zombie(pid):
            raise


def gone_or_zombie(pid: int) -> bool:
    listing = subprocess.run(
        ["ps", "-A", "-o", "pgid=,stat="],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    states = [
        fields[1]
        for fields in (line.split() for line in listing.splitlines())
        if len(fields) == 2 and fields[0] == str(pid)
    ]
    return all(state.startswith("Z") for state in states)


def wait_until_gone(pid: int, seconds: float) -> None:
    deadline = time.monotonic() + seconds
    while alive(pid) and time.monotonic() < deadline:
        time.sleep(0.1)


def test_rule1_refuses_an_async_after_outside_zero_to_3600(
    runner: Runner, work: Path, state: Path
) -> None:
    for wrong in ("3601", "-1", "abc", "1.5", ""):
        result = run_trun(runner, work, state, "-a", wrong, runner.echo.format(text="hi"))
        assert result.returncode == 2, wrong
        assert "async_after" in result.stderr, wrong
        assert "trun -a SECONDS" in result.stderr, wrong
        assert "hi" not in result.stdout, wrong


def test_rule1_accepts_the_bounds_and_a_description(
    runner: Runner, work: Path, state: Path
) -> None:
    command = runner.echo.format(text="hi")
    result = run_trun(runner, work, state, "-d", "say hi", "-a", "3600", command)
    assert result.returncode == 0
    assert body_of(result)[0] == "hi"
    assert lines_of(result)[-1] == "exit 0"
    record = record_of(saved_path(result))
    assert record["description"] == "say hi"
    assert record["command"] == command
    assert record["folder"] == str(work)


def test_rule1_default_async_after_is_120_seconds(runner: Runner, work: Path, state: Path) -> None:
    help_text = run_trun(runner, work, state, "--help")
    assert help_text.returncode == 0
    assert "default 120" in help_text.stdout
    result = run_trun(runner, work, state, runner.sleep_then_echo.format(seconds=2, text="late"))
    assert body_of(result)[0] == "late"
    assert lines_of(result)[-1] == "exit 0"
    assert record_of(saved_path(result))["async_after"] == "120"


def test_rule1_refuses_a_missing_command(runner: Runner, work: Path, state: Path) -> None:
    result = run_trun(runner, work, state)
    assert result.returncode == 2
    assert "trun" in result.stderr


def test_rule1_runs_a_command_that_starts_with_a_dash(
    runner: Runner, work: Path, state: Path
) -> None:
    result = run_trun(runner, work, state, "--", "-x")
    assert "option requires an argument" not in result.stdout
    assert "ambiguous" not in result.stderr
    assert lines_of(result)[-1] == f"exit {runner.missing_command_exit}"


def test_rule2_runs_in_the_caller_folder_and_nothing_survives(
    runner: Runner, work: Path, state: Path
) -> None:
    first = run_trun(runner, work, state, runner.set_state)
    assert body_of(first)[0] == str(work)
    second = run_trun(runner, work, state, runner.read_state)
    output = body_of(second)
    assert output[0] == str(work)
    assert output[1] == "probe=unset"
    assert "no-alias" in output


def test_rule3_moves_a_slow_command_to_the_background(
    runner: Runner, work: Path, state: Path
) -> None:
    started = time.monotonic()
    result = run_trun(runner, work, state, "-a", "1", runner.begun_sleep_finished, timeout=30)
    elapsed = time.monotonic() - started
    match = LAST_BACKGROUND.match(lines_of(result)[-1])
    assert match, result.stdout
    pid = int(match.group(1))
    log = Path(match.group(2))
    try:
        assert elapsed < 15
        assert result.returncode == 0
        assert alive(pid)
        assert runner.stop_hint.format(pid=pid) in result.stdout
        assert record_of(log)["pid"] == str(pid)
        deadline = time.monotonic() + 10
        while not log.read_bytes().strip() and time.monotonic() < deadline:
            time.sleep(0.1)
        assert log.read_text(encoding="utf-8").splitlines()[0] == "begun"
        stop(pid)
        wait_until_gone(pid, 10)
        assert not alive(pid)
    finally:
        stop(pid)


def test_rule3_background_and_help_name_the_whole_tree_stop(
    runner: Runner, work: Path, state: Path
) -> None:
    help_text = run_trun(runner, work, state, "--help")
    assert runner.tree_stop_hint.format(pid="N") in help_text.stdout
    result = run_trun(runner, work, state, "-a", "0", runner.sleep_long, timeout=30)
    match = LAST_BACKGROUND.match(lines_of(result)[-1])
    assert match, result.stdout
    pid = int(match.group(1))
    try:
        assert runner.tree_stop_hint.format(pid=pid) in result.stdout
    finally:
        stop(pid)


def test_rule3_the_tree_stop_ends_a_grandchild(runner: Runner, work: Path, state: Path) -> None:
    result = run_trun(runner, work, state, "-a", "0", runner.spawn_grandchild, timeout=30)
    match = LAST_BACKGROUND.match(lines_of(result)[-1])
    assert match, result.stdout
    pid = int(match.group(1))
    log = Path(match.group(2))
    child = 0
    try:
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            found = re.search(r"child=(\d+)", log.read_text(encoding="utf-8", errors="replace"))
            if found:
                child = int(found.group(1))
                break
            time.sleep(0.2)
        assert child, log.read_text(encoding="utf-8", errors="replace")
        assert alive(child)
        assert runner.tree_stop_hint.format(pid=pid) in result.stdout
        subprocess.run(
            [part.format(pid=pid) for part in runner.tree_stop_argv],
            capture_output=True,
            check=False,
        )
        wait_until_gone(child, 10)
        assert not alive(child)
        wait_until_gone(pid, 10)
        assert not alive(pid)
    finally:
        stop(pid)
        if child and alive(child):
            stop(child)


def test_rule3_async_after_zero_starts_in_the_background_at_once(
    runner: Runner, work: Path, state: Path
) -> None:
    started = time.monotonic()
    result = run_trun(runner, work, state, "-a", "0", runner.sleep_long, timeout=30)
    match = LAST_BACKGROUND.match(lines_of(result)[-1])
    assert match, result.stdout
    pid = int(match.group(1))
    try:
        assert time.monotonic() - started < 10
        assert alive(pid)
    finally:
        stop(pid)


def test_rule3_a_background_command_finishes_into_its_log(
    runner: Runner, work: Path, state: Path
) -> None:
    result = run_trun(runner, work, state, "-a", "0", runner.sleep_then_finished, timeout=30)
    match = LAST_BACKGROUND.match(lines_of(result)[-1])
    assert match, result.stdout
    pid = int(match.group(1))
    log = Path(match.group(2))
    wait_until_gone(pid, 20)
    assert log.read_text(encoding="utf-8").splitlines() == ["finished"]


def test_rule3_a_background_run_outlives_a_killed_caller_group(
    runner: Runner, work: Path, state: Path
) -> None:
    if runner.name != "bash":
        pytest.skip("process groups and SIGHUP are POSIX")
    environment = clean_environment()
    environment[runner.state_variable] = str(state)
    caller = subprocess.Popen(
        [str(BASH), "-c", 'exec "$@"', "caller", *runner.argv, "-a", "0", "sleep 2; echo finished"],
        cwd=work,
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        start_new_session=True,
    )
    out, _ = caller.communicate(timeout=30)
    match = LAST_BACKGROUND.match(out.splitlines()[-1])
    assert match, out
    pid = int(match.group(1))
    log = Path(match.group(2))
    try:
        for signal_number in (signal.SIGHUP, signal.SIGKILL):
            with contextlib.suppress(ProcessLookupError):
                os.killpg(caller.pid, signal_number)
        assert alive(pid)
        wait_until_gone(pid, 20)
        assert log.read_text(encoding="utf-8").splitlines() == ["finished"]
    finally:
        stop(pid)


def test_rule4_merges_stdout_and_stderr_in_order(runner: Runner, work: Path, state: Path) -> None:
    result = run_trun(runner, work, state, runner.in_order)
    assert body_of(result)[:4] == ["one", "two", "three", "four"]
    assert result.stderr == ""


def test_rule4_cuts_long_output_to_400_head_and_400_tail_lines(
    runner: Runner, work: Path, state: Path
) -> None:
    result = run_trun(runner, work, state, runner.count.format(n=1000))
    output = body_of(result)
    saved = saved_path(result)
    omitted_bytes = sum(len(line) for line in saved_lines(saved)[400:600])
    assert output[:400] == [str(number) for number in range(1, 401)]
    assert output[400] == f"[trun] 200 lines, {omitted_bytes} bytes omitted; full output: {saved}"
    assert output[401:801] == [str(number) for number in range(601, 1001)]
    assert saved.read_text(encoding="utf-8").splitlines() == [str(n) for n in range(1, 1001)]


def test_rule4_prints_800_lines_whole_with_no_marker(
    runner: Runner, work: Path, state: Path
) -> None:
    result = run_trun(runner, work, state, runner.count.format(n=800))
    output = body_of(result)
    assert output[:800] == [str(number) for number in range(1, 801)]
    assert not any("omitted" in line for line in output)


def test_rule4_saves_short_output_and_ends_a_partial_line(
    runner: Runner, work: Path, state: Path
) -> None:
    result = run_trun(runner, work, state, runner.no_newline)
    output = body_of(result)
    assert output[0] == "no newline"
    assert saved_path(result).read_text(encoding="utf-8") == "no newline"


def test_rule4_caps_head_and_tail_at_24000_bytes(runner: Runner, work: Path, state: Path) -> None:
    result = run_trun(runner, work, state, runner.wide)
    output = body_of(result)
    saved = saved_path(result)
    line_size = len(saved_lines(saved)[0])
    marker = next(index for index, line in enumerate(output) if "omitted" in line)
    head = output[:marker]
    tail = output[marker + 1 : -2]
    assert len(result.stdout.encode()) < 30000
    assert len(head) * line_size <= 12000
    assert len(tail) * line_size <= 12000
    assert head[0].startswith("line 0001 ")
    assert tail[-1].startswith("line 1000 ")
    omitted = 1000 - len(head) - len(tail)
    assert output[marker] == (
        f"[trun] {omitted} lines, {omitted * line_size} bytes omitted; full output: {saved}"
    )
    assert len(saved_lines(saved)) == 1000


def test_rule4_cuts_one_huge_line_by_bytes(runner: Runner, work: Path, state: Path) -> None:
    result = run_trun(runner, work, state, runner.huge)
    output = body_of(result)
    total = saved_path(result).stat().st_size
    assert len(result.stdout.encode()) < 30000
    assert output[0] == "a" * 12000
    assert output[1].startswith(f"[trun] 0 lines, {total - 24000} bytes omitted; full output: ")
    assert output[2].rstrip("\r").endswith("z" * 11000)


def test_rule4_limits_follow_trun_lines_and_trun_max_bytes(
    runner: Runner, work: Path, state: Path
) -> None:
    result = run_trun(
        runner,
        work,
        state,
        runner.count.format(n=20),
        extra={"TRUN_LINES": "3", "TRUN_MAX_BYTES": "1000"},
    )
    output = body_of(result)
    assert output[:3] == ["1", "2", "3"]
    assert output[3].startswith("[trun] 14 lines, ")
    assert output[4:7] == ["18", "19", "20"]


def test_rule4_refuses_a_wrong_limit_by_name(runner: Runner, work: Path, state: Path) -> None:
    for name in ("TRUN_LINES", "TRUN_MAX_BYTES"):
        result = run_trun(runner, work, state, runner.echo.format(text="hi"), extra={name: "many"})
        assert result.returncode == 2, name
        assert name in result.stderr, name
        assert "hi" not in result.stdout, name


def test_rule5_first_line_states_the_result(runner: Runner, work: Path, state: Path) -> None:
    result = run_trun(runner, work, state, runner.exit_with.format(code=3))
    saved = saved_path(result)
    size = saved.stat().st_size
    assert lines_of(result)[0] == f"[trun] exit 3 | 1 lines, {size} bytes | saved {saved}"
    background = run_trun(runner, work, state, "-a", "0", runner.sleep_long, timeout=30)
    match = LAST_BACKGROUND.match(lines_of(background)[-1])
    assert match, background.stdout
    pid = int(match.group(1))
    try:
        assert lines_of(background)[0] == f"[trun] background pid {pid} | log {match.group(2)}"
    finally:
        stop(pid)


def test_rule5_pwsh_output_reaches_the_pipeline(work: Path, state: Path) -> None:
    if not ON_WINDOWS or PWSH is None:
        pytest.skip("trun.ps1 is the runner on Windows and needs pwsh 7")
    script = TEMPLATES / "trun.ps1"
    environment = clean_environment()
    environment["LOCALAPPDATA"] = str(state)
    result = subprocess.run(
        [
            str(PWSH),
            "-NoProfile",
            "-Command",
            f"$o = & '{script}' 'Write-Output hi'; 'count=' + $o.Count; 'last=' + $o[-1]",
        ],
        cwd=work,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        check=False,
    )
    assert result.stdout.splitlines() == ["count=4", "last=exit 0"]


def test_rule5_last_line_states_the_exit_code(runner: Runner, work: Path, state: Path) -> None:
    for code in (0, 1, 7):
        result = run_trun(runner, work, state, runner.exit_with.format(code=code))
        assert lines_of(result)[-1] == f"exit {code}"
        assert result.returncode == code


def test_rule5_records_the_pid_of_every_run(runner: Runner, work: Path, state: Path) -> None:
    result = run_trun(runner, work, state, runner.echo.format(text="hi"))
    record = record_of(saved_path(result))
    assert record["pid"].isdigit()
    assert list(record) == ["description", "folder", "async_after", "pid", "command"]


def test_rule6_keeps_runs_under_the_state_folder(runner: Runner, work: Path, state: Path) -> None:
    result = run_trun(runner, work, state, runner.echo.format(text="kept"))
    assert saved_path(result).is_relative_to(runner.state_root(state))
    assert list(work.iterdir()) == []


def test_rule6_ignores_a_relative_state_folder(runner: Runner, work: Path, tmp_path: Path) -> None:
    environment = clean_environment()
    environment[runner.state_variable] = "relstate"
    if runner is BASH_RUNNER:
        home = tmp_path / "home"
        home.mkdir()
        environment["HOME"] = str(home)
        expected = runner.state_root(home / ".local" / "state")
    else:
        expected = runner.state_root(Path(os.environ["LOCALAPPDATA"]))
    result = call(runner, work, environment, runner.echo.format(text="kept"))
    assert saved_path(result).is_relative_to(expected)
    assert list(work.iterdir()) == []


def test_rule6_bash_falls_back_to_home_local_state(work: Path, tmp_path: Path) -> None:
    if ON_WINDOWS or BASH is None:
        pytest.skip("trun.sh is the runner on Linux, WSL and macOS")
    home = tmp_path / "home"
    home.mkdir()
    environment = clean_environment()
    environment.pop("XDG_STATE_HOME", None)
    environment["HOME"] = str(home)
    result = call(BASH_RUNNER, work, environment, "echo kept")
    assert saved_path(result).is_relative_to(home / ".local" / "state" / "terminal" / "runs")
    assert list(work.iterdir()) == []


def test_rule6_bash_refuses_by_name_with_no_home_and_no_state_home(work: Path) -> None:
    if ON_WINDOWS or BASH is None:
        pytest.skip("trun.sh is the runner on Linux, WSL and macOS")
    environment = clean_environment()
    environment.pop("HOME", None)
    environment.pop("XDG_STATE_HOME", None)
    result = call(BASH_RUNNER, work, environment, "echo hi")
    assert result.returncode == 2
    assert "HOME" in result.stderr
    assert "XDG_STATE_HOME" in result.stderr
    assert "unbound" not in result.stderr
    assert list(work.iterdir()) == []


@pytest.mark.skipif(ON_WINDOWS, reason="process groups and ps are POSIX")
def test_stop_accepts_eperm_only_for_a_gone_or_zombie_group(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(_pid: int, _sig: int) -> None:
        raise PermissionError(1, "Operation not permitted")

    zombie = subprocess.Popen(["true"], start_new_session=True)
    live = subprocess.Popen(["sleep", "30"], start_new_session=True)
    try:
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            state = subprocess.run(
                ["ps", "-o", "stat=", "-p", str(zombie.pid)],
                capture_output=True,
                text=True,
                check=False,
            ).stdout.strip()
            if state.startswith("Z"):
                break
            time.sleep(0.05)
        assert state.startswith("Z"), state
        monkeypatch.setattr(os, "killpg", refuse)
        stop(zombie.pid)
        with pytest.raises(PermissionError):
            stop(live.pid)
    finally:
        monkeypatch.undo()
        live.kill()
        live.wait()
        zombie.wait()
    stop(zombie.pid)


@pytest.mark.skipif(ON_WINDOWS, reason="process groups and ps are POSIX")
def test_stop_refuses_eperm_while_a_group_member_lives(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(_pid: int, _sig: int) -> None:
        raise PermissionError(1, "Operation not permitted")

    leader = subprocess.Popen(["sh", "-c", "sleep 30 & exit 0"], start_new_session=True)
    try:
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            state = subprocess.run(
                ["ps", "-o", "stat=", "-p", str(leader.pid)],
                capture_output=True,
                text=True,
                check=False,
            ).stdout.strip()
            if state.startswith("Z"):
                break
            time.sleep(0.05)
        assert state.startswith("Z"), state
        monkeypatch.setattr(os, "killpg", refuse)
        with pytest.raises(PermissionError):
            stop(leader.pid)
    finally:
        monkeypatch.undo()
        stop(leader.pid)
        leader.wait()
    assert gone_or_zombie(leader.pid)


def fake_msys(tmp_path: Path) -> Path:
    fakes = tmp_path / "fakes"
    fakes.mkdir()
    (fakes / "uname").write_text("#!/bin/sh\necho MINGW64_NT-10.0-26300\n", encoding="utf-8")
    (fakes / "cygpath").write_text(
        '#!/bin/sh\n[ "$1" = -u ] || exit 9\nprintf "%s\\n" "$2"\n', encoding="utf-8"
    )
    for fake in fakes.iterdir():
        fake.chmod(0o755)
    return fakes


def test_rule6_bash_in_git_bash_keeps_logs_with_the_pwsh_runner(work: Path, tmp_path: Path) -> None:
    if ON_WINDOWS or BASH is None:
        pytest.skip("trun.sh is the runner on Linux, WSL and macOS")
    local = tmp_path / "localappdata"
    environment = clean_environment()
    environment["XDG_STATE_HOME"] = str(tmp_path / "xdg")
    environment["LOCALAPPDATA"] = str(local)
    environment["PATH"] = f"{fake_msys(tmp_path)}{os.pathsep}{environment['PATH']}"
    result = call(BASH_RUNNER, work, environment, "echo kept")
    assert result.returncode == 0, result.stdout + result.stderr
    assert saved_path(result).is_relative_to(local / "terminal" / "runs")
    assert list(work.iterdir()) == []


def test_rule6_bash_outside_git_bash_ignores_localappdata(work: Path, tmp_path: Path) -> None:
    if ON_WINDOWS or BASH is None:
        pytest.skip("trun.sh is the runner on Linux, WSL and macOS")
    environment = clean_environment()
    environment["XDG_STATE_HOME"] = str(tmp_path / "xdg")
    environment["LOCALAPPDATA"] = str(tmp_path / "localappdata")
    result = call(BASH_RUNNER, work, environment, "echo kept")
    assert saved_path(result).is_relative_to(tmp_path / "xdg" / "terminal" / "runs")
