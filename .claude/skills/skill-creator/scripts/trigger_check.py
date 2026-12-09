from __future__ import annotations

import argparse
import contextlib
import json
import os
import queue
import re
import secrets
import shutil
import subprocess  # nosec B404
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import IO

PROBE_ROOT = Path(".claude") / "skills"
_NAME_LINE = re.compile(r"^name:.*$", re.MULTILINE)


@dataclass(frozen=True)
class Case:
    prompt: str
    should_trigger: bool


@dataclass(frozen=True)
class RunResult:
    triggered: bool
    error: str | None


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Check which prompts make claude -p load a skill.")
    parser.add_argument("skill_dir", type=Path, help="skill folder that holds SKILL.md")
    parser.add_argument("cases", type=Path, help='JSON list of {"prompt", "should_trigger"}')
    parser.add_argument("--runs", type=int, default=1, help="runs per prompt (default 1)")
    parser.add_argument("--timeout", type=float, default=60.0, help="seconds per run (default 60)")
    parser.add_argument("--model", default=None, help="model passed to claude --model")
    args = parser.parse_args(argv)
    if args.runs < 1:
        parser.error("--runs must be 1 or more")
    if args.timeout <= 0:
        parser.error("--timeout must be more than 0")
    return args


def _fail(message: str) -> int:
    print(f"trigger_check: {message}", file=sys.stderr)
    return 2


def _skill_name(skill_md: str, fallback: str) -> str:
    if not skill_md.startswith("---"):
        return fallback
    head = skill_md.split("---", 2)[1] if skill_md.count("---") >= 2 else ""
    found = _NAME_LINE.search(head)
    if found is None:
        return fallback
    value = found.group(0).split(":", 1)[1].strip().strip("\"'")
    return value or fallback


def _with_name(skill_md: str, name: str) -> str:
    if skill_md.startswith("---") and skill_md.count("---") >= 2:
        _, head, body = skill_md.split("---", 2)
        if _NAME_LINE.search(head):
            head = _NAME_LINE.sub(f"name: {name}", head, count=1)
        else:
            head = f"\nname: {name}" + head
        return f"---{head}---{body}"
    return f"---\nname: {name}\n---\n\n{skill_md}"


def _load_cases(path: Path) -> list[Case]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError(f"{path} must hold a JSON list")
    cases: list[Case] = []
    for index, item in enumerate(data):
        if (
            not isinstance(item, dict)
            or not isinstance(item.get("prompt"), str)
            or not isinstance(item.get("should_trigger"), bool)
        ):
            raise ValueError(
                f'{path} item {index} needs "prompt" (string) and "should_trigger" (true or false)'
            )
        cases.append(Case(item["prompt"], item["should_trigger"]))
    return cases


def _skill_value(tool_input: object) -> str:
    if isinstance(tool_input, dict):
        value = tool_input.get("skill") or tool_input.get("command") or ""
        return value if isinstance(value, str) else ""
    return ""


def _names_probe(value: str, probe: str) -> bool:
    value = value.strip().lstrip("/")
    return value == probe or value.endswith(f":{probe}")


class _StreamReader:
    def __init__(self, probe: str) -> None:
        self.probe = probe
        self.triggered = False
        self.skill_block: dict[int, list[str]] = {}

    def feed(self, line: str) -> None:
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            return
        if not isinstance(message, dict):
            return
        if message.get("type") == "stream_event":
            self._stream_event(message.get("event"))
        elif message.get("type") == "assistant":
            self._assistant(message.get("message"))

    def _stream_event(self, event: object) -> None:
        if not isinstance(event, dict):
            return
        index = event.get("index", 0)
        index = index if isinstance(index, int) else 0
        kind = event.get("type")
        if kind == "content_block_start":
            block = event.get("content_block")
            if (
                isinstance(block, dict)
                and block.get("type") == "tool_use"
                and block.get("name") == "Skill"
            ):
                self.skill_block[index] = []
                if _names_probe(_skill_value(block.get("input")), self.probe):
                    self.triggered = True
        elif kind == "content_block_delta" and index in self.skill_block:
            delta = event.get("delta")
            if isinstance(delta, dict) and delta.get("type") == "input_json_delta":
                part = delta.get("partial_json")
                if isinstance(part, str):
                    self.skill_block[index].append(part)
                    self._check_partial(index)
        elif kind == "content_block_stop" and index in self.skill_block:
            self._check_partial(index)
            del self.skill_block[index]

    def _check_partial(self, index: int) -> None:
        text = "".join(self.skill_block[index])
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            if re.search(rf'"{re.escape(self.probe)}"', text) or re.search(
                rf':{re.escape(self.probe)}"', text
            ):
                self.triggered = True
            return
        if _names_probe(_skill_value(parsed), self.probe):
            self.triggered = True

    def _assistant(self, message: object) -> None:
        if not isinstance(message, dict):
            return
        content = message.get("content")
        if not isinstance(content, list):
            return
        for block in content:
            if (
                isinstance(block, dict)
                and block.get("type") == "tool_use"
                and block.get("name") == "Skill"
                and _names_probe(_skill_value(block.get("input")), self.probe)
            ):
                self.triggered = True


def _command(prompt: str, model: str | None) -> list[str]:
    claude = shutil.which("claude")
    if claude is None:
        raise FileNotFoundError("claude is not on PATH")
    command = [
        claude,
        "-p",
        prompt,
        "--output-format",
        "stream-json",
        "--verbose",
        "--include-partial-messages",
    ]
    if model:
        command += ["--model", model]
    return command


def _pump(stream: IO[str] | None, lines: queue.Queue[str | None]) -> None:
    try:
        for line in stream or ():
            lines.put(line)
    finally:
        lines.put(None)


def _stop(process: subprocess.Popen[str]) -> None:
    if process.poll() is None:
        process.kill()
    with contextlib.suppress(subprocess.TimeoutExpired):
        process.wait(timeout=10)


def _run_claude(prompt: str, probe: str, timeout: float, model: str | None) -> RunResult:
    env = {key: value for key, value in os.environ.items() if key != "CLAUDECODE"}
    process = subprocess.Popen(  # nosec B603
        _command(prompt, model),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )
    reader = _StreamReader(probe)
    lines: queue.Queue[str | None] = queue.Queue()
    threading.Thread(target=_pump, args=(process.stdout, lines), daemon=True).start()
    deadline = time.monotonic() + timeout
    try:
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return RunResult(reader.triggered, None if reader.triggered else "timed out")
            try:
                line = lines.get(timeout=remaining)
            except queue.Empty:
                continue
            if line is None:
                break
            reader.feed(line)
            if reader.triggered:
                return RunResult(True, None)
        code = process.wait(timeout=max(deadline - time.monotonic(), 1))
        if code != 0 and not reader.triggered:
            return RunResult(False, f"claude exited {code}")
        return RunResult(reader.triggered, None)
    except subprocess.TimeoutExpired:
        return RunResult(reader.triggered, None if reader.triggered else "timed out")
    finally:
        _stop(process)


def _one_run(
    skill_dir: Path, name: str, case: Case, timeout: float, model: str | None
) -> RunResult:
    probe = f"{name}-probe-{secrets.token_hex(4)}"
    target = PROBE_ROOT / probe
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(skill_dir, target, ignore=shutil.ignore_patterns("__pycache__"))
        skill_md = target / "SKILL.md"
        skill_md.write_text(
            _with_name(skill_md.read_text(encoding="utf-8"), probe), encoding="utf-8"
        )
        return _run_claude(case.prompt, probe, timeout, model)
    except (OSError, ValueError) as error:
        return RunResult(False, str(error))
    finally:
        shutil.rmtree(target, ignore_errors=True)


def main(argv: list[str]) -> int:
    args = _parse_args(argv)
    skill_md = args.skill_dir / "SKILL.md"
    if not skill_md.is_file():
        return _fail(f"{args.skill_dir} has no SKILL.md; pass the folder of a built skill")
    try:
        cases = _load_cases(args.cases)
    except (OSError, ValueError) as error:
        return _fail(str(error))
    name = _skill_name(skill_md.read_text(encoding="utf-8"), args.skill_dir.resolve().name)
    results: list[dict[str, object]] = []
    for case in cases:
        triggers = 0
        failures = 0
        passes = 0
        for _ in range(args.runs):
            run = _one_run(args.skill_dir, name, case, args.timeout, args.model)
            if run.error is not None:
                failures += 1
                print(
                    f"warning: run failed for prompt {case.prompt!r}: {run.error}", file=sys.stderr
                )
                continue
            triggers += int(run.triggered)
            passes += int(run.triggered == case.should_trigger)
        results.append({
            "prompt": case.prompt,
            "should_trigger": case.should_trigger,
            "runs": args.runs,
            "triggers": triggers,
            "failed_runs": failures,
            "trigger_rate": triggers / args.runs,
            "passed": passes * 2 > args.runs,
        })
    passed = sum(1 for result in results if result["passed"])
    summary = {"total": len(results), "passed": passed, "failed": len(results) - passed}
    print(json.dumps({"skill": name, "results": results, "summary": summary}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
