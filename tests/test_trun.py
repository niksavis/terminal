from __future__ import annotations

import contextlib
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

TRUN = Path(__file__).resolve().parents[1] / "terminal_setup" / "templates" / "trun.sh"
BASH = shutil.which("bash")

pytestmark = pytest.mark.skipif(
    sys.platform == "win32" or BASH is None,
    reason="trun.sh is the bash runner; the pwsh runner covers Windows",
)

LAST_EXIT = re.compile(r"^exit (\d+)$")
LAST_BACKGROUND = re.compile(r"^background pid (\d+) log (.+)$")


@pytest.fixture
def work(tmp_path: Path) -> Path:
    folder = tmp_path / "work"
    folder.mkdir()
    return folder


@pytest.fixture
def state(tmp_path: Path) -> Path:
    return tmp_path / "state"


def run_trun(
    work: Path,
    state: Path,
    *arguments: str,
    timeout: float = 60,
    extra: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    environment = {
        key: value for key, value in os.environ.items() if not key.startswith(("GIT_", "TRUN_"))
    }
    environment["XDG_STATE_HOME"] = str(state)
    environment.update(extra or {})
    return subprocess.run(
        [str(BASH), str(TRUN), *arguments],
        cwd=work,
        env=environment,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def lines_of(result: subprocess.CompletedProcess[str]) -> list[str]:
    return result.stdout.splitlines()


def body_of(result: subprocess.CompletedProcess[str]) -> list[str]:
    return lines_of(result)[1:]


def saved_path(result: subprocess.CompletedProcess[str]) -> Path:
    for line in lines_of(result):
        if line.startswith("[trun] output saved: "):
            return Path(line.removeprefix("[trun] output saved: "))
    raise AssertionError(f"no saved output path in: {result.stdout!r}")


def stop_group(pid: int) -> None:
    with contextlib.suppress(ProcessLookupError):
        os.killpg(pid, signal.SIGKILL)


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_rule1_refuses_an_async_after_outside_zero_to_3600(work: Path, state: Path) -> None:
    for wrong in ("3601", "-1", "abc", "1.5", ""):
        result = run_trun(work, state, "-a", wrong, "echo hi")
        assert result.returncode == 2, wrong
        assert "async_after" in result.stderr, wrong
        assert "trun -a SECONDS" in result.stderr, wrong
        assert "hi" not in result.stdout, wrong


def test_rule1_accepts_the_bounds_and_a_description(work: Path, state: Path) -> None:
    result = run_trun(work, state, "-d", "say hi", "-a", "3600", "echo hi")
    assert result.returncode == 0
    assert body_of(result)[0] == "hi"
    assert lines_of(result)[-1] == "exit 0"
    record = saved_path(result).with_suffix(".cmd").read_text(encoding="utf-8")
    assert "say hi" in record
    assert "echo hi" in record


def test_rule1_default_async_after_is_120_seconds(work: Path, state: Path) -> None:
    help_text = run_trun(work, state, "--help")
    assert help_text.returncode == 0
    assert "default 120" in help_text.stdout
    result = run_trun(work, state, "sleep 2; echo late")
    assert body_of(result)[0] == "late"
    assert lines_of(result)[-1] == "exit 0"


def test_rule1_refuses_a_missing_command(work: Path, state: Path) -> None:
    result = run_trun(work, state)
    assert result.returncode == 2
    assert "trun" in result.stderr


def test_rule2_runs_in_the_caller_folder_and_nothing_survives(work: Path, state: Path) -> None:
    first = run_trun(
        work,
        state,
        "pwd; cd /; export TRUN_PROBE=set; alias probe=true; shopt -s expand_aliases",
    )
    assert body_of(first)[0] == str(work)
    second = run_trun(
        work, state, "pwd; echo probe=${TRUN_PROBE-unset}; alias probe || echo no-alias"
    )
    output = body_of(second)
    assert output[0] == str(work)
    assert output[1] == "probe=unset"
    assert "no-alias" in output


def test_rule3_moves_a_slow_command_to_the_background(work: Path, state: Path) -> None:
    started = time.monotonic()
    result = run_trun(work, state, "-a", "1", "echo begun; sleep 30; echo finished", timeout=20)
    elapsed = time.monotonic() - started
    match = LAST_BACKGROUND.match(lines_of(result)[-1])
    assert match, result.stdout
    pid = int(match.group(1))
    log = Path(match.group(2))
    try:
        assert elapsed < 10
        assert result.returncode == 0
        assert alive(pid)
        assert f"kill -- -{pid}" in result.stdout
        assert log.read_text(encoding="utf-8").splitlines()[0] == "begun"
        subprocess.run(["kill", "--", f"-{pid}"], check=True)
        deadline = time.monotonic() + 5
        while alive(pid) and time.monotonic() < deadline:
            time.sleep(0.1)
        assert not alive(pid)
    finally:
        stop_group(pid)


def test_rule3_async_after_zero_starts_in_the_background_at_once(work: Path, state: Path) -> None:
    started = time.monotonic()
    result = run_trun(work, state, "-a", "0", "sleep 30", timeout=20)
    match = LAST_BACKGROUND.match(lines_of(result)[-1])
    assert match, result.stdout
    pid = int(match.group(1))
    try:
        assert time.monotonic() - started < 3
        assert alive(pid)
    finally:
        stop_group(pid)


def test_rule3_a_background_command_finishes_into_its_log(work: Path, state: Path) -> None:
    result = run_trun(work, state, "-a", "0", "sleep 1; echo finished")
    match = LAST_BACKGROUND.match(lines_of(result)[-1])
    assert match, result.stdout
    pid = int(match.group(1))
    log = Path(match.group(2))
    deadline = time.monotonic() + 10
    while alive(pid) and time.monotonic() < deadline:
        time.sleep(0.1)
    assert log.read_text(encoding="utf-8").splitlines() == ["finished"]


def test_rule4_merges_stdout_and_stderr_in_order(work: Path, state: Path) -> None:
    result = run_trun(work, state, "echo one; echo two >&2; echo three; echo four >&2")
    assert body_of(result)[:4] == ["one", "two", "three", "four"]
    assert result.stderr == ""


def test_rule4_cuts_long_output_to_400_head_and_400_tail_lines(work: Path, state: Path) -> None:
    result = run_trun(work, state, "seq 1 1000")
    output = body_of(result)
    saved = saved_path(result)
    assert output[:400] == [str(number) for number in range(1, 401)]
    assert output[400] == f"[trun] 200 lines, 800 bytes omitted; full output: {saved}"
    assert output[401:801] == [str(number) for number in range(601, 1001)]
    assert saved.read_text(encoding="utf-8").splitlines() == [str(n) for n in range(1, 1001)]


def test_rule4_prints_800_lines_whole_with_no_marker(work: Path, state: Path) -> None:
    result = run_trun(work, state, "seq 1 800")
    output = body_of(result)
    assert output[:800] == [str(number) for number in range(1, 801)]
    assert not any("omitted" in line for line in output)


def test_rule4_saves_short_output_and_ends_a_partial_line(work: Path, state: Path) -> None:
    result = run_trun(work, state, "printf 'no newline'")
    output = body_of(result)
    assert output[0] == "no newline"
    assert saved_path(result).read_text(encoding="utf-8") == "no newline"


WIDE_LINES = 'for i in $(seq 1 1000); do printf "line %04d %070d\\n" "$i" 0; done'


def test_rule4_caps_head_and_tail_at_24000_bytes(work: Path, state: Path) -> None:
    result = run_trun(work, state, WIDE_LINES)
    output = body_of(result)
    saved = saved_path(result)
    marker = next(index for index, line in enumerate(output) if "omitted" in line)
    head = output[:marker]
    tail = output[marker + 1 : -2]
    assert len(result.stdout.encode()) < 30000
    assert sum(len(line) + 1 for line in head) <= 12000
    assert sum(len(line) + 1 for line in tail) <= 12000
    assert head[0].startswith("line 0001 ")
    assert tail[-1].startswith("line 1000 ")
    omitted = 1000 - len(head) - len(tail)
    omitted_bytes = 81000 - 81 * (len(head) + len(tail))
    assert output[marker] == (
        f"[trun] {omitted} lines, {omitted_bytes} bytes omitted; full output: {saved}"
    )
    assert len(saved.read_text(encoding="utf-8").splitlines()) == 1000


def test_rule4_cuts_one_huge_line_by_bytes(work: Path, state: Path) -> None:
    result = run_trun(
        work, state, "printf 'a%.0s' $(seq 1 30000); printf 'z%.0s' $(seq 1 30000); echo"
    )
    output = body_of(result)
    assert len(result.stdout.encode()) < 30000
    assert output[0] == "a" * 12000
    assert output[1].startswith("[trun] 0 lines, 36001 bytes omitted; full output: ")
    assert output[2] == "z" * 12000


def test_rule4_limits_follow_trun_lines_and_trun_max_bytes(work: Path, state: Path) -> None:
    result = run_trun(work, state, "seq 1 20", extra={"TRUN_LINES": "3", "TRUN_MAX_BYTES": "1000"})
    output = body_of(result)
    assert output[:3] == ["1", "2", "3"]
    assert output[3].startswith("[trun] 14 lines, ")
    assert output[4:7] == ["18", "19", "20"]


def test_rule4_refuses_a_wrong_limit_by_name(work: Path, state: Path) -> None:
    for name in ("TRUN_LINES", "TRUN_MAX_BYTES"):
        result = run_trun(work, state, "echo hi", extra={name: "many"})
        assert result.returncode == 2, name
        assert name in result.stderr, name
        assert "hi" not in result.stdout, name


def test_rule6_ignores_a_relative_xdg_state_home(work: Path, tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    environment = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    environment["XDG_STATE_HOME"] = "relstate"
    environment["HOME"] = str(home)
    result = subprocess.run(
        [str(BASH), str(TRUN), "echo kept"],
        cwd=work,
        env=environment,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert saved_path(result).is_relative_to(home / ".local" / "state" / "terminal" / "runs")
    assert list(work.iterdir()) == []


def test_rule6_refuses_by_name_with_no_home_and_no_state_home(work: Path) -> None:
    environment = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("GIT_") and key not in ("HOME", "XDG_STATE_HOME")
    }
    result = subprocess.run(
        [str(BASH), str(TRUN), "echo hi"],
        cwd=work,
        env=environment,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 2
    assert "HOME" in result.stderr
    assert "XDG_STATE_HOME" in result.stderr
    assert "unbound" not in result.stderr
    assert list(work.iterdir()) == []


def test_rule1_runs_a_command_that_starts_with_a_dash(work: Path, state: Path) -> None:
    result = run_trun(work, state, "--", "-x")
    assert "option requires an argument" not in result.stdout
    assert lines_of(result)[-1] == "exit 127"


def test_rule5_first_line_states_the_result(work: Path, state: Path) -> None:
    result = run_trun(work, state, "echo out; exit 3")
    saved = saved_path(result)
    assert lines_of(result)[0] == f"[trun] exit 3 | 1 lines, 4 bytes | saved {saved}"
    background = run_trun(work, state, "-a", "0", "sleep 30", timeout=20)
    match = LAST_BACKGROUND.match(lines_of(background)[-1])
    assert match, background.stdout
    pid = int(match.group(1))
    try:
        assert lines_of(background)[0] == f"[trun] background pid {pid} | log {match.group(2)}"
    finally:
        stop_group(pid)


def test_rule5_last_line_states_the_exit_code(work: Path, state: Path) -> None:
    for code in (0, 1, 7):
        result = run_trun(work, state, f"echo out; exit {code}")
        assert lines_of(result)[-1] == f"exit {code}"
        assert result.returncode == code


def test_rule6_keeps_runs_under_xdg_state_home(work: Path, state: Path) -> None:
    result = run_trun(work, state, "echo kept")
    saved = saved_path(result)
    assert saved.is_relative_to(state / "terminal" / "runs")
    assert list(work.iterdir()) == []


def test_rule6_falls_back_to_home_local_state(work: Path, tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    environment = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    environment.pop("XDG_STATE_HOME", None)
    environment["HOME"] = str(home)
    result = subprocess.run(
        [str(BASH), str(TRUN), "echo kept"],
        cwd=work,
        env=environment,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert saved_path(result).is_relative_to(home / ".local" / "state" / "terminal" / "runs")
    assert list(work.iterdir()) == []
