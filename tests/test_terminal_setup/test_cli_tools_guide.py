from __future__ import annotations

import re

import pytest

from terminal_setup import cli, configs, prerequisites, status, windows_tools

LEAVES_SETUP = "leaves setup with term-rv9ucy.11849"
OWN_SKILL = "has a skill of its own"
SANDBOX = "the sandbox of the coding agent starts it"
DEPENDENCY = "another tool needs it"
NOT_IN_GUIDE = {
    "bat": "shows a file to a person",
    "herdr": "optional screen for a person",
    "img-zoom": OWN_SKILL,
    "trun": OWN_SKILL,
    "python3": "the guide runs Python through uv",
    "node": "runs programs, has no task of its own",
    "bwrap": SANDBOX,
    "socat": SANDBOX,
    "libatomic1": DEPENDENCY,
    "xz-utils": DEPENDENCY,
    "sd": LEAVES_SETUP,
    "tree": LEAVES_SETUP,
    "typos": LEAVES_SETUP,
    "xh": LEAVES_SETUP,
}


def _guide() -> dict[str, str]:
    text = (configs.cli_tools_bundle() / "SKILL.md").read_text(encoding="utf-8")
    tasks: dict[str, str] = {}
    for line in text.splitlines():
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if not line.startswith("|") or len(cells) != 4:
            continue
        for call in re.findall(r"`([^`]+)`", cells[1]):
            words = call.split()
            tasks[words[0]] = cells[0]
            tasks["-".join(words[:2])] = cells[0]
    return tasks


def _installed() -> set[str]:
    command_of = {package: command for command, package in status.APT_TOOLS.items()}
    return {
        "wezterm",
        *cli.SHELL_TOOLS,
        *cli.AGENT_SANDBOX_TOOLS,
        *status.release_repos(),
        *(binary for _, binary, _ in prerequisites.RELEASE_TOOLS.values()),
        *(tool.command for tool in windows_tools.WINDOWS_TOOLS),
        *(command_of.get(package, package) for package in prerequisites.WSL_SYSTEM_PACKAGES),
    }


def test_the_guide_names_each_tool_that_setup_installs() -> None:
    assert sorted(_installed() - _guide().keys() - NOT_IN_GUIDE.keys()) == []


def test_each_exception_is_installed_and_missing_from_the_guide() -> None:
    assert sorted(NOT_IN_GUIDE.keys() - (_installed() - _guide().keys())) == []


@pytest.mark.parametrize("command", ["gh", "gitleaks", "hyperfine", "duckdb"])
def test_the_guide_gives_the_task_of_a_tool(command: str) -> None:
    assert _guide().get(command)
