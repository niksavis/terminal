from __future__ import annotations

import re

import pytest

from terminal_setup import agents, cli, configs, prerequisites, status, windows_tools

LEAVES_SETUP = "leaves setup with term-rv9ucy.11849"
OWN_SKILL = "has a skill of its own"
SANDBOX = "the sandbox of the coding agent starts it"
DEPENDENCY = "another tool needs it"
READER = "a coding agent reads the guide"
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
    "libatomic": DEPENDENCY,
    "xz": DEPENDENCY,
    "gpg": "setup reads the WezTerm package key with it",
    "wget": "the guide gives curl for a download",
    "podman-docker": "gives podman the name docker",
    **dict.fromkeys(agents.AGENTS, READER),
    "sd": LEAVES_SETUP,
    "tree": LEAVES_SETUP,
    "typos": LEAVES_SETUP,
    "xh": LEAVES_SETUP,
}


def _guide() -> dict[str, str]:
    text = (configs.cli_tools_bundle() / "SKILL.md").read_text(encoding="utf-8")
    installed = _installed()
    tasks: dict[str, str] = {}
    for line in text.splitlines():
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if not line.startswith("|") or len(cells) != 4:
            continue
        for call in re.findall(r"`([^`]+)`", cells[1]):
            words = call.split()
            joined = "-".join(words[:2])
            tasks[joined if joined in installed else words[0]] = cells[0]
    return tasks


def _command(package: str) -> str:
    command_of = {package: command for command, package in status.APT_TOOLS.items()}
    return command_of.get(package) or prerequisites._command_for_package(package)


def _packages() -> set[str]:
    return {
        *prerequisites.WSL_SYSTEM_PACKAGES,
        prerequisites.PODMAN_DOCKER_PACKAGE,
        *prerequisites.WSL_TOOL_PACKAGES,
        *prerequisites.HOST_RELEASE_TOOLS,
        *(name for names in prerequisites.SHELL_PACKAGES.values() for name in names),
        *(name for names in prerequisites.HOST_EXTRA_PACKAGES.values() for name in names),
    }


def _installed() -> set[str]:
    return {
        "wezterm",
        *cli.SHELL_TOOLS,
        *cli.AGENT_SANDBOX_TOOLS,
        *status.release_repos(),
        *(binary for _, binary, _ in prerequisites.RELEASE_TOOLS.values()),
        *(tool.command for tool in windows_tools.WINDOWS_TOOLS),
        *agents.AGENTS,
        *map(_command, _packages()),
    }


def test_the_guide_names_each_tool_that_setup_installs() -> None:
    assert sorted(_installed() - _guide().keys() - NOT_IN_GUIDE.keys()) == []


def test_each_exception_is_installed_and_missing_from_the_guide() -> None:
    assert sorted(NOT_IN_GUIDE.keys() - (_installed() - _guide().keys())) == []


@pytest.mark.parametrize("command", ["gh", "gitleaks", "hyperfine", "duckdb"])
def test_the_guide_gives_the_task_of_a_tool(command: str) -> None:
    assert _guide().get(command)
