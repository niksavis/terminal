from __future__ import annotations

import sys
from pathlib import Path

import pytest

from terminal_setup import platform
from terminal_setup.platform import (
    SETUP_ARCHIVES,
    SETUP_SOURCE,
    OperatingSystem,
    installed_source,
    rerun_command,
    setup_command,
)

ROOT = Path(__file__).resolve().parents[2]


def test_a_clone_run_names_the_clone_command() -> None:
    assert setup_command("--only report", argv0="/repo/setup-terminal.py") == (
        "uv run python setup-terminal.py --only report"
    )


@pytest.mark.parametrize(
    "argv0",
    [
        "/home/dev/.cache/uv/archive-v0/x/bin/terminal-setup",
        "C:\\Users\\dev\\AppData\\Local\\uv\\cache\\archive-v0\\x\\Scripts\\terminal-setup",
    ],
)
def test_a_uvx_run_names_the_uvx_command(argv0: str) -> None:
    assert setup_command("--only report", argv0=argv0) == (
        f"uvx --refresh-package terminal --from {SETUP_SOURCE} terminal-setup --only report"
    )


def test_a_release_run_names_the_release_it_ran_from() -> None:
    release = f"{SETUP_ARCHIVES}v0.12.3.zip"

    assert setup_command("--only report", argv0="terminal-setup", source=release) == (
        f"uvx --from {release} terminal-setup --only report"
    )


def test_a_branch_run_refreshes_the_branch_it_ran_from() -> None:
    branch = f"{SETUP_ARCHIVES}feature.zip"

    assert setup_command("--only report", argv0="terminal-setup", source=branch) == (
        f"uvx --refresh-package terminal --from {branch} terminal-setup --only report"
    )


def test_installed_source_reads_the_archive_that_uv_installed() -> None:
    release = f"{SETUP_ARCHIVES}v0.12.3.zip"
    record = f'{{"url":"{release}","archive_info":{{}}}}'

    assert installed_source(record) == release


@pytest.mark.parametrize(
    ("system", "command"),
    [
        (
            OperatingSystem.LINUX,
            "curl -LsSf https://github.com/niksavis/terminal/releases/download/v0.12.3/install.sh"
            " | sh -s -- --only report",
        ),
        (
            OperatingSystem.WINDOWS,
            f"uvx --from {SETUP_ARCHIVES}v0.12.3.zip terminal-setup --only report",
        ),
    ],
)
def test_a_run_from_a_release_wheel_names_the_command_of_that_release(
    monkeypatch: pytest.MonkeyPatch, system: OperatingSystem, command: str
) -> None:
    monkeypatch.setattr(platform, "detect_os", lambda: system)
    url = "file:///home/dev/.cache/terminal-setup.x/terminal-0.12.3-py3-none-any.whl"
    source = installed_source(f'{{"url":"{url}","archive_info":{{}}}}')

    assert setup_command("--only report", argv0="terminal-setup", source=source) == command


@pytest.mark.parametrize(
    "record",
    [
        "",
        "not json",
        "[]",
        '{"url":"file:///repo","dir_info":{"editable":true}}',
        '{"url":"https://example.com/archive/v1.0.0.zip","archive_info":{}}',
        '{"url":"https://github.com/niksavis/terminal","vcs_info":{"vcs":"git"}}',
    ],
)
def test_installed_source_falls_back_to_main_for_any_other_install(record: str) -> None:
    assert installed_source(record) == SETUP_SOURCE


def test_rerun_command_repeats_the_options(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["terminal-setup", "--unattended", "--agents", "all"])

    base = f"uvx --refresh-package terminal --from {SETUP_SOURCE} terminal-setup"
    assert rerun_command() == f"{base} --unattended --agents all"


@pytest.mark.parametrize("module", ["cli", "prerequisites", "configs", "agents", "release_install"])
def test_no_hint_names_a_command_that_is_not_on_path(module: str) -> None:
    source = (ROOT / "terminal_setup" / f"{module}.py").read_text(encoding="utf-8").lower()

    for stale in (
        "re-run this setup",
        "re-run terminal-setup",
        "rerun with --",
        "with: terminal-setup",
    ):
        assert stale not in source


def test_the_fallback_setup_source_is_named_only_for_maintainers() -> None:
    assert platform.SETUP_SOURCE in (ROOT / "docs" / "releases.md").read_text(encoding="utf-8")
    for document in ("README.md", "docs/user-guide.md", "docs/what-gets-installed.md"):
        assert platform.SETUP_SOURCE not in (ROOT / document).read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "document",
    [
        "README.md",
        "docs/user-guide.md",
        "docs/what-gets-installed.md",
        "terminal-cheat-sheet.md",
        "terminal_setup/templates/img-zoom-skill.md",
    ],
)
def test_user_documents_need_no_git_to_run_setup(document: str) -> None:
    text = (ROOT / document).read_text(encoding="utf-8")

    assert "--from git+" not in text


def test_the_user_guide_shows_the_command_that_a_release_run_prints() -> None:
    guide = (ROOT / "docs" / "user-guide.md").read_text(encoding="utf-8")
    release = "https://github.com/niksavis/terminal/archive/v0.19.1.zip"

    assert setup_command("--only report", argv0="terminal-setup", source=release) in guide
