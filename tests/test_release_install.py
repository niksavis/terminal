from __future__ import annotations

import ast
import hashlib
import io
import json
import signal
import socket
import sys
import tarfile
import threading
import time
import typing
import urllib.error
import urllib.request
import zipfile
from email.message import Message
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Literal

import pytest

from terminal_setup import release_install
from terminal_setup.prerequisites import RELEASE_TOOLS

ASSETS_SEEN_2026_09_25 = {
    "fd-find": (
        "fd-v10.5.0-x86_64-unknown-linux-gnu.tar.gz",
        "fd-v10.5.0-x86_64-unknown-linux-musl.tar.gz",
        "fd-v10.5.0-aarch64-unknown-linux-gnu.tar.gz",
    ),
    "bat": (
        "bat-v0.26.1-x86_64-unknown-linux-gnu.tar.gz",
        "bat-v0.26.1-x86_64-unknown-linux-musl.tar.gz",
        "bat-v0.26.1-aarch64-unknown-linux-musl.tar.gz",
    ),
    "ripgrep": (
        "ripgrep-15.2.0-x86_64-unknown-linux-musl.tar.gz",
        "ripgrep-15.2.0-x86_64-unknown-linux-musl.tar.gz.sha256",
        "ripgrep-15.2.0-aarch64-unknown-linux-gnu.tar.gz",
    ),
    "xh": (
        "xh-v0.26.2-x86_64-unknown-linux-musl.tar.gz",
        "xh-v0.26.2-aarch64-unknown-linux-musl.tar.gz",
    ),
    "ast-grep": ("app-x86_64-unknown-linux-gnu.zip", "app-aarch64-unknown-linux-gnu.zip"),
    "sd": (
        "sd-v1.1.0-x86_64-unknown-linux-gnu.tar.gz",
        "sd-v1.1.0-x86_64-unknown-linux-musl.tar.gz",
        "sd-v1.1.0-aarch64-unknown-linux-musl.tar.gz",
    ),
    "just": (
        "just-1.58.0-x86_64-unknown-linux-musl.tar.gz",
        "SHA256SUMS",
        "just-1.58.0-aarch64-unknown-linux-musl.tar.gz",
    ),
    "git-delta": (
        "delta-0.19.2-x86_64-unknown-linux-gnu.tar.gz",
        "delta-0.19.2-x86_64-unknown-linux-musl.tar.gz",
        "delta-0.19.2-aarch64-unknown-linux-gnu.tar.gz",
    ),
    "typos": (
        "typos-v1.50.2-x86_64-unknown-linux-musl.tar.gz",
        "typos-v1.50.2-aarch64-unknown-linux-musl.tar.gz",
    ),
    "hyperfine": (
        "hyperfine-v2.0.0-x86_64-unknown-linux-gnu.tar.gz",
        "hyperfine-v2.0.0-x86_64-unknown-linux-musl.tar.gz",
        "hyperfine-v2.0.0-aarch64-unknown-linux-musl.tar.gz",
        "hyperfine_2.0.0_amd64.deb",
    ),
    "duckdb": (
        "duckdb-cli-linux-amd64.tar.gz",
        "duckdb-cli-linux-amd64-musl.tar.gz",
        "duckdb-cli-linux-arm64-musl.tar.gz",
        "duckdb-cli-osx-universal.tar.gz",
        "duckdb-shared-libs-linux-amd64-musl.tar.gz",
        "duckdb-static-libs-linux-amd64-musl.tar.gz",
    ),
    "gh": (
        "gh_2.106.1_checksums.txt",
        "gh_2.106.1_linux_386.tar.gz",
        "gh_2.106.1_linux_amd64.deb",
        "gh_2.106.1_linux_amd64.tar.gz",
        "gh_2.106.1_linux_arm64.tar.gz",
        "gh_2.106.1_linux_armv6.tar.gz",
        "gh_2.106.1_macOS_amd64.zip",
    ),
    "gitleaks": (
        "gitleaks_8.30.1_checksums.txt",
        "gitleaks_8.30.1_linux_armv7.tar.gz",
        "gitleaks_8.30.1_linux_x32.tar.gz",
        "gitleaks_8.30.1_linux_arm64.tar.gz",
        "gitleaks_8.30.1_linux_x64.tar.gz",
        "gitleaks_8.30.1_darwin_x64.tar.gz",
    ),
    "fzf": ("fzf-0.74.4-linux_amd64.tar.gz", "fzf-0.74.4-linux_arm64.tar.gz"),
    "jq": ("jq-linux-amd64", "jq-linux-arm64", "sha256sum.txt"),
    "yq": ("yq_linux_amd64", "yq_linux_amd64.tar.gz", "yq_linux_arm64"),
    "shellcheck": (
        "shellcheck-v0.11.0.linux.x86_64.tar.gz",
        "shellcheck-v0.11.0.linux.x86_64.tar.xz",
        "shellcheck-v0.11.0.linux.aarch64.tar.xz",
    ),
    "git-lfs": ("git-lfs-linux-amd64-v3.8.0.tar.gz", "git-lfs-linux-arm64-v3.8.0.tar.gz"),
    "direnv": ("direnv.linux-amd64", "direnv.linux-arm64"),
    "lazygit": (
        "lazygit_0.66.3_linux_32-bit.tar.gz",
        "lazygit_0.66.3_linux_arm64.tar.gz",
        "lazygit_0.66.3_linux_x86_64.tar.gz",
    ),
}
EXPECTED_X86_64 = {
    "fd-find": "fd-v10.5.0-x86_64-unknown-linux-musl.tar.gz",
    "bat": "bat-v0.26.1-x86_64-unknown-linux-musl.tar.gz",
    "ripgrep": "ripgrep-15.2.0-x86_64-unknown-linux-musl.tar.gz",
    "xh": "xh-v0.26.2-x86_64-unknown-linux-musl.tar.gz",
    "ast-grep": "app-x86_64-unknown-linux-gnu.zip",
    "sd": "sd-v1.1.0-x86_64-unknown-linux-musl.tar.gz",
    "just": "just-1.58.0-x86_64-unknown-linux-musl.tar.gz",
    "git-delta": "delta-0.19.2-x86_64-unknown-linux-musl.tar.gz",
    "typos": "typos-v1.50.2-x86_64-unknown-linux-musl.tar.gz",
    "gitleaks": "gitleaks_8.30.1_linux_x64.tar.gz",
    "duckdb": "duckdb-cli-linux-amd64-musl.tar.gz",
    "gh": "gh_2.106.1_linux_amd64.tar.gz",
    "hyperfine": "hyperfine-v2.0.0-x86_64-unknown-linux-musl.tar.gz",
    "fzf": "fzf-0.74.4-linux_amd64.tar.gz",
    "jq": "jq-linux-amd64",
    "yq": "yq_linux_amd64",
    "shellcheck": "shellcheck-v0.11.0.linux.x86_64.tar.xz",
    "git-lfs": "git-lfs-linux-amd64-v3.8.0.tar.gz",
    "direnv": "direnv.linux-amd64",
    "lazygit": "lazygit_0.66.3_linux_x86_64.tar.gz",
}
LAZYGIT_VERSION_LINE = (
    "commit=e0fbfd50c36e1ef88c52297ca34750e640b4f5f4, build date=2026-11-07T23:20:44Z, "
    "build source=binaryRelease, version=0.66.3, os=linux, arch=amd64, git version=2.55.0"
)


def _assets(names: tuple[str, ...]) -> list[dict]:
    return [{"name": name} for name in names]


def test_the_script_parses_as_python_3_12_which_ubuntu_24_04_ships() -> None:
    source = Path(release_install.__file__).read_text(encoding="utf-8")

    ast.parse(source, feature_version=(3, 12))


def test_every_release_tool_has_an_asset_fixture() -> None:
    assert sorted(ASSETS_SEEN_2026_09_25) == sorted(RELEASE_TOOLS)


@pytest.mark.parametrize("package", sorted(RELEASE_TOOLS))
def test_each_tool_selects_its_x86_64_asset_preferring_musl(package: str) -> None:
    patterns = list(RELEASE_TOOLS[package][2])
    asset = release_install.select_asset(
        _assets(ASSETS_SEEN_2026_09_25[package]), patterns, "x86_64"
    )

    assert asset["name"] == EXPECTED_X86_64[package]


@pytest.mark.parametrize("package", sorted(RELEASE_TOOLS))
def test_each_tool_selects_an_arm64_asset(package: str) -> None:
    patterns = list(RELEASE_TOOLS[package][2])
    asset = release_install.select_asset(
        _assets(ASSETS_SEEN_2026_09_25[package]), patterns, "aarch64"
    )

    assert "aarch64" in asset["name"] or "arm64" in asset["name"]


def test_select_asset_refuses_an_unknown_cpu_by_name() -> None:
    with pytest.raises(release_install.InstallError, match="riscv64"):
        release_install.select_asset(_assets(("jq-linux-amd64",)), ["jq-linux-{arch}"], "riscv64")


def test_verified_refuses_a_checksum_mismatch() -> None:
    with pytest.raises(release_install.InstallError, match="checksum mismatch"):
        release_install.verified(b"payload", "sha256:" + "0" * 64)


def test_verified_refuses_an_asset_without_a_digest() -> None:
    with pytest.raises(release_install.InstallError, match="no sha256 digest"):
        release_install.verified(b"payload", "")


def test_verified_accepts_the_matching_digest() -> None:
    digest = "sha256:" + hashlib.sha256(b"payload").hexdigest()

    assert release_install.verified(b"payload", digest) == b"payload"


def _tar(member: str, content: bytes, mode: Literal["w:gz", "w:xz"]) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode=mode) as archive:
        info = tarfile.TarInfo(member)
        info.size = len(content)
        archive.addfile(info, io.BytesIO(content))
    return buffer.getvalue()


def test_extract_finds_the_binary_in_each_archive_kind() -> None:
    zipped = io.BytesIO()
    with zipfile.ZipFile(zipped, "w") as archive:
        archive.writestr("ast-grep", b"zip")

    assert release_install.extract("a.tar.gz", _tar("fd-v1/fd", b"gz", "w:gz"), "fd") == b"gz"
    assert (
        release_install.extract("a.tar.xz", _tar("s/shellcheck", b"xz", "w:xz"), "shellcheck")
        == b"xz"
    )
    assert release_install.extract("app.zip", zipped.getvalue(), "ast-grep") == b"zip"
    assert release_install.extract("jq-linux-amd64", b"raw", "jq") == b"raw"


def test_extract_refuses_an_archive_without_the_binary() -> None:
    with pytest.raises(release_install.InstallError, match="no file named rg"):
        release_install.extract("a.tar.gz", _tar("fd-v1/fd", b"gz", "w:gz"), "rg")


def _release(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, installed: str) -> list[str]:
    content = b"#!/bin/sh\n"
    release = {
        "tag_name": "v2.0.0",
        "assets": [
            {
                "name": "jq-linux-amd64",
                "browser_download_url": "https://github.com/jqlang/jq/releases/download/v2.0.0/jq-linux-amd64",
                "digest": "sha256:" + hashlib.sha256(content).hexdigest(),
            }
        ],
    }
    fetched: list[str] = []

    def fetch(url: str) -> bytes:
        fetched.append(url)
        return json.dumps(release).encode() if "api.github.com" in url else content

    monkeypatch.setattr(release_install, "fetch", fetch)
    monkeypatch.setattr(release_install, "latest_tag", lambda _repo: release["tag_name"])
    monkeypatch.setattr(release_install, "BIN_DIR", tmp_path)
    monkeypatch.setattr(release_install, "STATE_DIR", tmp_path / "state")
    monkeypatch.setattr(release_install, "installed_version", lambda _path: installed)
    monkeypatch.setattr(release_install, "starts", lambda _path: True)
    monkeypatch.setattr(release_install.platform, "machine", lambda: "x86_64")
    return fetched


def test_run_skips_a_tool_at_the_latest_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fetched = _release(tmp_path, monkeypatch, "2.0.0")

    message = release_install.run("jqlang/jq", "jq", False, ["jq-linux-{arch}"])

    assert message == "jq 2.0.0 is up to date"
    assert fetched == []


def test_run_names_the_update_flag_for_an_older_tool(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _release(tmp_path, monkeypatch, "1.0.0")

    message = release_install.run("jqlang/jq", "jq", False, ["jq-linux-{arch}"])

    assert message == "jq 1.0.0 is installed; 2.0.0 is available"
    assert not (tmp_path / "jq").exists()


@pytest.mark.parametrize(("installed", "update"), [("", False), ("1.0.0", True)])
def test_run_installs_a_missing_tool_or_updates_on_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, installed: str, *, update: bool
) -> None:
    _release(tmp_path, monkeypatch, installed)

    message = release_install.run("jqlang/jq", "jq", update, ["jq-linux-{arch}"])

    assert message == f"installed jq 2.0.0 into {tmp_path / 'jq'}"
    assert (tmp_path / "jq").read_bytes() == b"#!/bin/sh\n"


def test_the_lazygit_version_line_reads_as_its_release_version() -> None:
    assert release_install.version_of(LAZYGIT_VERSION_LINE) == "0.66.3"


@pytest.mark.parametrize(
    ("installed", "expected"),
    [
        ("", ("missing", "jq is not installed; 2.0.0 is available")),
        ("2.0.0", ("current", "jq 2.0.0 is up to date")),
        ("1.0.0", ("stale", "jq 1.0.0 is installed; 2.0.0 is available")),
    ],
)
def test_check_reports_the_state_and_never_downloads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, installed: str, expected: tuple[str, str]
) -> None:
    fetched = _release(tmp_path, monkeypatch, installed)

    assert release_install.check("jqlang/jq", "jq") == expected
    assert fetched == []
    assert not (tmp_path / "jq").exists()


@pytest.mark.parametrize(
    ("option", "local", "on_path", "status"),
    [
        ("keep_system", False, True, "skip"),
        ("keep_system", True, True, "ok"),
        ("keep_system", False, False, "ok"),
        ("present_only", False, False, "absent"),
        ("present_only", False, True, "ok"),
        ("present_only", True, False, "ok"),
    ],
)
def test_a_presence_option_answers_from_the_local_and_the_system_copy(  # noqa: PLR0913
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    option: str,
    local: bool,
    on_path: bool,
    status: str,
) -> None:
    _release(tmp_path, monkeypatch, "2.0.0")
    if local:
        (tmp_path / "jq").write_text("", encoding="utf-8")
    monkeypatch.setattr(
        release_install.shutil, "which", lambda _b: "/usr/bin/jq" if on_path else None
    )
    job = {"repo": "jqlang/jq", "binary": "jq", "update": True, "patterns": ["jq-linux-{arch}"]}

    line = release_install._batch_line({**job, option: True})

    assert line.split("\t")[0] == status


def test_a_batch_looks_up_no_tag_for_a_tool_that_is_absent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(release_install, "BIN_DIR", tmp_path)
    monkeypatch.setattr(release_install.shutil, "which", lambda _b: None)

    def no_lookup(repo: str) -> str:
        raise AssertionError(f"looked up {repo} for an absent tool")

    monkeypatch.setattr(release_install, "latest_tag", no_lookup)
    job = {"repo": "herdrdev/herdr", "binary": "herdr", "update": True, "patterns": []}

    assert release_install.run_batch([{**job, "present_only": True}]) == [
        "absent\therdr\therdr is not installed"
    ]


def test_main_refuses_bad_arguments_with_the_usage() -> None:
    assert release_install.main(["jqlang/jq", "jq", "yes", "jq-linux-{arch}"]) == 2


@pytest.mark.parametrize("repo", ["jq lang/jq", "jqlang", "jqlang/jq/releases", "../jq", ""])
def test_main_refuses_a_malformed_repo_by_name_without_a_network_call(
    repo: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def no_network(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("a malformed repo reached the network")

    monkeypatch.setattr(release_install.urllib.request, "urlopen", no_network)
    monkeypatch.setattr(release_install.urllib.request, "build_opener", no_network)

    assert release_install.main([repo, "jq", "0", "jq-linux-{arch}"]) == 2
    assert f"REPO must be OWNER/NAME on GitHub, got {repo!r}" in capsys.readouterr().err


def test_batch_looks_up_each_tag_once_and_reports_every_tool_in_order(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    looked_up: list[str] = []

    def latest(repo: str) -> str:
        looked_up.append(repo)
        if repo == "sharkdp/fd":
            raise OSError("timed out")
        return "v1.2.0"

    monkeypatch.setattr(release_install, "latest_tag", latest)
    monkeypatch.setattr(release_install, "unreachable_reason", lambda *_probe: "")
    monkeypatch.setattr(release_install, "current_version", lambda *_a: "1.2.0")
    jobs = [
        {"repo": "jqlang/jq", "binary": "jq", "update": False, "patterns": ["jq-linux-{arch}"]},
        {"repo": "sharkdp/fd", "binary": "fd", "update": False, "patterns": ["fd"]},
        {"repo": "../jq", "binary": "bad", "update": False, "patterns": ["x"]},
        {"repo": "astral-sh/uv", "binary": "uv", "check": True, "patterns": []},
    ]

    assert release_install.main(["--batch", json.dumps(jobs)]) == 0

    assert capsys.readouterr().out.splitlines() == [
        "ok\tjq\tjq 1.2.0 is up to date",
        "fail\tfd\tdownload failed: timed out",
        "fail\tbad\tREPO must be OWNER/NAME on GitHub, got '../jq'",
        "current\tuv\tuv 1.2.0 is up to date",
    ]
    assert sorted(looked_up) == ["astral-sh/uv", "jqlang/jq", "sharkdp/fd"]
    assert release_install._PREFETCHED == {}
    assert release_install._UNREACHED == {}


def test_batch_downloads_the_tools_at_the_same_time(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    together = threading.Barrier(3, timeout=5)

    def download(_repo: str, binary: str, *_args: object, **_kwargs: object) -> str:
        try:
            together.wait()
        except threading.BrokenBarrierError:
            return f"{binary} ran alone"
        return f"installed {binary}"

    monkeypatch.setattr(release_install, "latest_tag", lambda _repo: "v1.2.0")
    monkeypatch.setattr(release_install, "unreachable_reason", lambda *_probe: "")
    monkeypatch.setattr(release_install, "run", download)
    jobs = [
        {"repo": f"owner/tool{index}", "binary": f"tool{index}", "patterns": ["x"]}
        for index in range(3)
    ]

    assert release_install.main(["--batch", json.dumps(jobs)]) == 0

    assert capsys.readouterr().out.splitlines() == [
        "ok\ttool0\tinstalled tool0",
        "ok\ttool1\tinstalled tool1",
        "ok\ttool2\tinstalled tool2",
    ]


@pytest.mark.skipif(sys.platform == "win32", reason="sends SIGINT to the main thread")
def test_a_batch_stopped_by_ctrl_c_starts_no_queued_download(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started: list[str] = []
    main_thread = threading.main_thread().ident
    assert main_thread is not None

    def download(_repo: str, binary: str, *_args: object, **_kwargs: object) -> str:
        started.append(binary)
        if binary == "tool0":
            time.sleep(0.2)
            signal.pthread_kill(main_thread, signal.SIGINT)
            time.sleep(0.5)
        return f"installed {binary}"

    monkeypatch.setattr(release_install, "BATCH_WORKERS", 1)
    monkeypatch.setattr(release_install, "latest_tag", lambda _repo: "v1.2.0")
    monkeypatch.setattr(release_install, "unreachable_reason", lambda *_probe: "")
    monkeypatch.setattr(release_install, "run", download)
    jobs: list[object] = [
        {"repo": f"owner/tool{index}", "binary": f"tool{index}", "patterns": ["x"]}
        for index in range(3)
    ]

    with pytest.raises(KeyboardInterrupt):
        release_install.run_batch(jobs)

    assert started == ["tool0"]


def test_an_unreachable_github_skips_every_tool_with_one_message_and_no_retry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    looked_up: list[str] = []
    reason = "cannot reach release-assets.githubusercontent.com (timed out) within 8 s"

    def latest(repo: str) -> str:
        looked_up.append(repo)
        raise OSError("timed out")

    monkeypatch.setattr(release_install, "latest_tag", latest)
    monkeypatch.setattr(release_install, "unreachable_reason", lambda *_probe: reason)
    monkeypatch.setattr(release_install, "BIN_DIR", tmp_path)
    monkeypatch.setattr(release_install.shutil, "which", lambda _b: None)
    jobs = [
        {"repo": "jqlang/jq", "binary": "jq", "update": True, "patterns": ["jq-linux-{arch}"]},
        {"repo": "astral-sh/uv", "binary": "uv", "check": True, "patterns": []},
        {"repo": "herdrdev/herdr", "binary": "herdr", "patterns": [], "present_only": True},
    ]

    assert release_install.main(["--batch", json.dumps(jobs)]) == 0
    assert sorted(looked_up) == ["astral-sh/uv", "jqlang/jq"]
    looked_up.clear()
    assert release_install.main(["jqlang/jq", "jq", "1", "jq-linux-{arch}"]) == 1
    assert looked_up == ["jqlang/jq"]

    captured = capsys.readouterr()
    lines = captured.out.splitlines()
    assert lines[0].startswith(f"offline\t\t{reason}, so setup skips the GitHub release tools.")
    assert "HTTPS_PROXY" in lines[0]
    assert lines[1:] == [
        "unreached\tjq\tskipped, because GitHub is unreachable",
        "unreached\tuv\tskipped, because GitHub is unreachable",
        "absent\therdr\therdr is not installed",
    ]
    assert captured.err == f"jq: {reason}\n"


def test_answered_lookups_do_not_wait_for_a_slow_probe(monkeypatch: pytest.MonkeyPatch) -> None:
    release = threading.Event()
    monkeypatch.setattr(release_install, "_probe_one", lambda _url: release.wait(5) and "")
    monkeypatch.setattr(release_install, "latest_tag", lambda _repo: "v1.0.0")
    started = time.monotonic()
    try:
        with release_install.prefetched(["jqlang/jq", "sharkdp/fd"]) as reason:
            tags = dict(release_install._PREFETCHED)
    finally:
        release.set()

    assert time.monotonic() - started < 2
    assert reason == ""
    assert tags == {"jqlang/jq": "v1.0.0", "sharkdp/fd": "v1.0.0"}


def test_an_offline_batch_answers_presence_without_a_probe_or_lookup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def no_network(*_args: object) -> str:
        raise AssertionError("an offline batch reached the network")

    monkeypatch.setattr(release_install, "latest_tag", no_network)
    monkeypatch.setattr(release_install, "unreachable_reason", no_network)
    monkeypatch.setattr(release_install, "BIN_DIR", tmp_path)
    monkeypatch.setattr(release_install.shutil, "which", lambda _b: None)
    jobs = [
        {"repo": "herdrdev/herdr", "binary": "herdr", "patterns": [], "present_only": True},
        {"repo": "starship/starship", "binary": "starship", "patterns": [], "keep_system": True},
    ]

    assert release_install.main(["--batch", json.dumps(jobs), "--offline"]) == 0

    assert capsys.readouterr().out.splitlines() == [
        "absent\therdr\therdr is not installed",
        "unreached\tstarship\tskipped, because GitHub is unreachable",
    ]


def test_the_probe_ends_at_its_deadline_and_names_the_silent_host(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    release = threading.Event()
    monkeypatch.setattr(release_install, "_probe_one", lambda _url: release.wait(5) and "")
    monkeypatch.setattr(release_install, "PROBE_LIMIT", 0.2)
    started = time.monotonic()
    try:
        reason = release_install.unreachable_reason()
    finally:
        release.set()

    assert time.monotonic() - started < 2
    assert reason.startswith("cannot reach github.com (no answer), api.github.com (no answer)")
    assert reason.endswith("within 0.2 s")


class _Proxy(BaseHTTPRequestHandler):
    tunnels: typing.ClassVar[list[str]] = []

    def do_CONNECT(self) -> None:
        self.tunnels.append(self.path)
        self.send_response(403)
        self.end_headers()

    def log_message(self, *_args: object) -> None:
        return


def _serve(handler: type[BaseHTTPRequestHandler]) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def test_the_probe_goes_through_the_https_proxy_and_names_the_host(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _Proxy.tunnels = []
    server = _serve(_Proxy)
    for name in ("NO_PROXY", "no_proxy", "https_proxy"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HTTPS_PROXY", f"http://127.0.0.1:{server.server_address[1]}")
    try:
        reason = release_install.unreachable_reason()
    finally:
        server.shutdown()
        server.server_close()

    assert sorted(_Proxy.tunnels) == [
        "api.github.com:443",
        "github.com:443",
        "release-assets.githubusercontent.com:443",
    ]
    assert reason.startswith("cannot reach ")
    assert "github.com (" in reason
    assert "api.github.com (" in reason


def test_the_probe_names_the_redirect_host_that_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy"):
        monkeypatch.delenv(name, raising=False)
    closed = ThreadingHTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
    dead = f"http://localhost:{closed.server_address[1]}/asset"
    closed.server_close()

    class Redirect(BaseHTTPRequestHandler):
        def do_HEAD(self) -> None:
            self.send_response(302)
            self.send_header("Location", dead)
            self.end_headers()

        def log_message(self, *_args: object) -> None:
            return

    server = _serve(Redirect)
    base = f"http://127.0.0.1:{server.server_address[1]}"
    monkeypatch.setattr(release_install, "PROBE_URLS", (f"{base}/download",) * 3)
    try:
        reason = release_install.unreachable_reason()
    finally:
        server.shutdown()
        server.server_close()

    assert reason.startswith("cannot reach localhost (")
    assert "127.0.0.1" not in reason.split(" within ")[0]


def _silent_server(
    silent_rounds: int,
) -> tuple[ThreadingHTTPServer, dict[str, int], threading.Event]:
    asked: dict[str, int] = {}
    release = threading.Event()

    class Silent(BaseHTTPRequestHandler):
        def do_HEAD(self) -> None:
            asked[self.path] = asked.get(self.path, 0) + 1
            if asked[self.path] <= silent_rounds:
                release.wait(10)
                return
            self.send_response(200)
            self.end_headers()

        def log_message(self, *_args: object) -> None:
            return

    return _serve(Silent), asked, release


def _probe_local(monkeypatch: pytest.MonkeyPatch, server: ThreadingHTTPServer) -> None:
    for name in ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy"):
        monkeypatch.delenv(name, raising=False)
    base = f"http://127.0.0.1:{server.server_address[1]}"
    monkeypatch.setattr(release_install, "PROBE_URLS", tuple(f"{base}/{n}" for n in "abc"))
    monkeypatch.setattr(release_install, "PROBE_TIMEOUT", 0.2)
    monkeypatch.setattr(release_install, "PROBE_DEADLINE", 0.5)
    monkeypatch.setattr(release_install, "PROBE_LIMIT", 1.0)


def test_addresses_that_time_out_once_and_answer_the_second_try_count_as_reached(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server, asked, release = _silent_server(silent_rounds=1)
    _probe_local(monkeypatch, server)
    tries: list[str] = []

    def latest(repo: str) -> str:
        tries.append(repo)
        if tries.count(repo) == 1:
            time.sleep(0.8)
            raise urllib.error.URLError(TimeoutError("timed out"))
        return "v1.0.0"

    monkeypatch.setattr(release_install, "latest_tag", latest)
    try:
        with release_install.prefetched(["jqlang/jq", "sharkdp/fd"]) as reason:
            tags = [release_install._tag_of(repo) for repo in ("jqlang/jq", "sharkdp/fd")]
    finally:
        release.set()
        server.shutdown()
        server.server_close()

    assert reason == ""
    assert tags == ["v1.0.0", "v1.0.0"]
    assert asked == {"/a": 2, "/b": 2, "/c": 2}
    assert sorted(tries) == ["jqlang/jq", "jqlang/jq", "sharkdp/fd", "sharkdp/fd"]


def test_addresses_that_stay_silent_get_two_tries_within_the_total_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server, asked, release = _silent_server(silent_rounds=9)
    _probe_local(monkeypatch, server)
    monkeypatch.setattr(release_install, "latest_tag", lambda _repo: release.wait(10) and "")
    started = time.monotonic()
    try:
        with release_install.prefetched(["jqlang/jq"]) as reason:
            waited = time.monotonic() - started
            with pytest.raises(release_install.InstallError, match="cannot reach"):
                release_install._tag_of("jqlang/jq")
    finally:
        release.set()
        server.shutdown()
        server.server_close()

    assert asked == {"/a": 2, "/b": 2, "/c": 2}
    assert waited < 1.5
    assert reason.startswith("cannot reach 127.0.0.1 (timed out)")
    assert reason.endswith("within 1.0 s")


@pytest.mark.parametrize(
    "cause",
    [ConnectionRefusedError(111, "Connection refused"), socket.gaierror(-2, "Name not known")],
)
def test_a_clear_refusal_gets_no_second_try(
    monkeypatch: pytest.MonkeyPatch, cause: OSError
) -> None:
    probed: list[str] = []
    looked_up: list[str] = []

    class Opener:
        def open(self, request: urllib.request.Request, timeout: float) -> typing.NoReturn:
            assert timeout
            probed.append(request.full_url)
            raise urllib.error.URLError(cause)

    def latest(repo: str) -> str:
        looked_up.append(repo)
        raise urllib.error.URLError(cause)

    monkeypatch.setattr(release_install.urllib.request, "build_opener", lambda *_h: Opener())
    monkeypatch.setattr(release_install, "latest_tag", latest)
    started = time.monotonic()
    with release_install.prefetched(["jqlang/jq"]) as reason:
        assert reason.startswith("cannot reach github.com (")

    assert time.monotonic() - started < 2
    assert sorted(probed) == sorted(release_install.PROBE_URLS)
    assert looked_up == ["jqlang/jq"]


def test_a_slow_probe_that_still_works_at_the_first_deadline_counts_as_reached(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    probed: list[str] = []

    def slow(url: str) -> str:
        probed.append(url)
        time.sleep(0.6)
        return ""

    def latest(repo: str) -> str:
        if repo == "jqlang/jq":
            raise urllib.error.URLError(ConnectionResetError("reset"))
        return "v1.0.0"

    monkeypatch.setattr(release_install, "_probe_one", slow)
    monkeypatch.setattr(release_install, "PROBE_DEADLINE", 0.3)
    monkeypatch.setattr(release_install, "PROBE_LIMIT", 5)
    monkeypatch.setattr(release_install, "latest_tag", latest)
    with release_install.prefetched(["jqlang/jq", "sharkdp/fd"]) as reason:
        assert reason == ""
        assert release_install._tag_of("sharkdp/fd") == "v1.0.0"

    assert sorted(probed) == sorted(release_install.PROBE_URLS)


def test_only_the_host_that_times_out_gets_a_second_try(monkeypatch: pytest.MonkeyPatch) -> None:
    probed: list[str] = []
    refused, *others = release_install.PROBE_URLS

    class Opener:
        def open(self, request: urllib.request.Request, timeout: float) -> typing.NoReturn:
            assert timeout
            probed.append(request.full_url)
            if request.full_url == refused:
                raise urllib.error.URLError(ConnectionRefusedError(111, "Connection refused"))
            raise urllib.error.URLError(TimeoutError("timed out"))

    monkeypatch.setattr(release_install.urllib.request, "build_opener", lambda *_h: Opener())
    reason = release_install.unreachable_reason()

    assert sorted(probed) == sorted([refused, *others, *others])
    assert "github.com ([Errno 111] Connection refused)" in reason
    assert "api.github.com (timed out)" in reason


def test_batch_refuses_input_that_is_not_a_job_list() -> None:
    assert release_install.main(["--batch", "{}"]) == 2
    assert release_install.main(["--batch"]) == 2


def test_every_release_tool_repo_is_a_well_formed_repo() -> None:
    assert [
        repo for repo, _, _ in RELEASE_TOOLS.values() if not release_install.REPO.fullmatch(repo)
    ] == []


def test_a_binary_that_misreports_its_version_is_up_to_date_after_install(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _release(tmp_path, monkeypatch, "1.0.0")

    release_install.run("jqlang/jq", "jq", True, ["jq-linux-{arch}"])
    message = release_install.run("jqlang/jq", "jq", False, ["jq-linux-{arch}"])

    assert message == "jq 2.0.0 is up to date"


def test_the_record_is_ignored_once_the_binary_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _release(tmp_path, monkeypatch, "1.0.0")
    release_install.run("jqlang/jq", "jq", True, ["jq-linux-{arch}"])
    monkeypatch.setattr(release_install, "installed_version", lambda _path: "1.5.0")

    message = release_install.run("jqlang/jq", "jq", False, ["jq-linux-{arch}"])

    assert message == "jq 1.5.0 is installed; 2.0.0 is available"


@pytest.mark.parametrize("status", [403, 429])
@pytest.mark.parametrize("digest", ["valid", "missing", "wrong"])
def test_rate_limited_install_keeps_checksum_verification(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, status: int, digest: str
) -> None:
    content = b"downloaded executable"
    checksum = "sha256:" + hashlib.sha256(content).hexdigest()
    if digest == "wrong":
        checksum = "sha256:" + "0" * 64
    metadata = (
        f'<clipboard-copy value="{checksum}"></clipboard-copy>' if digest != "missing" else ""
    )
    download = "https://github.com/jqlang/jq/releases/download/v2.0.0/jq-linux-amd64"
    page = (
        '<ul><li><a href="/other/tool/releases/download/v2.0.0/other">other</a>'
        '<clipboard-copy value="sha256:' + "1" * 64 + '"></clipboard-copy></li>'
        '<li><div><a href="/jqlang/jq/releases/download/v2.0.0/jq-linux-amd64">'
        "<span>jq-linux-amd64</span></a></div>" + metadata + "</li></ul>"
    )
    fetched: list[str] = []

    def fetch(url: str) -> bytes:
        fetched.append(url)
        if url.startswith("https://api.github.com/"):
            headers = Message()
            headers["x-ratelimit-remaining"] = "0"
            raise release_install.urllib.error.HTTPError(url, status, "limited", headers, None)
        if url == "https://github.com/jqlang/jq/releases/expanded_assets/v2.0.0":
            return page.encode()
        assert url == download
        return content

    monkeypatch.setattr(release_install, "fetch", fetch)
    monkeypatch.setattr(release_install, "latest_tag", lambda _repo: "v2.0.0")
    monkeypatch.setattr(release_install, "installed_version", lambda _path: "")
    monkeypatch.setattr(release_install, "starts", lambda _path: True)
    monkeypatch.setattr(release_install.platform, "machine", lambda: "x86_64")
    if digest == "valid":
        message = release_install.run(
            "jqlang/jq", "jq", False, ["jq-linux-{arch}"], tmp_path, tmp_path / "state"
        )
        assert "installed jq 2.0.0" in message
        assert (tmp_path / "jq").read_bytes() == content
    else:
        with pytest.raises(
            release_install.InstallError, match=r"no sha256 digest|checksum mismatch"
        ):
            release_install.run(
                "jqlang/jq", "jq", False, ["jq-linux-{arch}"], tmp_path, tmp_path / "state"
            )
        assert not (tmp_path / "jq").exists()
        assert not (tmp_path / "state").exists()
    assert len(fetched) == 3


@pytest.mark.parametrize("status", [401, 403, 404, 500])
def test_non_rate_limit_errors_do_not_use_the_public_page(
    monkeypatch: pytest.MonkeyPatch, status: int
) -> None:
    def denied(url: str) -> bytes:
        assert url.startswith("https://api.github.com/")
        raise release_install.urllib.error.HTTPError(url, status, "denied", Message(), None)

    monkeypatch.setattr(release_install, "fetch", denied)
    with pytest.raises(release_install.urllib.error.HTTPError) as caught:
        release_install.release_of("jqlang/jq", "v2.0.0")
    assert caught.value.code == status


def test_run_refuses_a_download_outside_the_repositorys_releases(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _release(tmp_path, monkeypatch, "")
    original = release_install.release_of

    def moved(repo: str, tag: str) -> dict:
        release = original(repo, tag)
        release["assets"][0]["browser_download_url"] = "https://evil.invalid/jq"
        return release

    monkeypatch.setattr(release_install, "release_of", moved)

    with pytest.raises(release_install.InstallError, match="outside jqlang/jq's releases"):
        release_install.run("jqlang/jq", "jq", False, ["jq-linux-{arch}"])
    assert not (tmp_path / "jq").exists()


@pytest.mark.parametrize(
    "headers, body", [({"retry-after": "60"}, b""), ({}, b'{"message":"API rate limit exceeded"}')]
)
def test_secondary_rate_limits_use_public_metadata(
    monkeypatch: pytest.MonkeyPatch, headers: dict[str, str], body: bytes
) -> None:
    fetched: list[str] = []

    def fetch(url: str) -> bytes:
        fetched.append(url)
        if url.startswith("https://api.github.com/"):
            message = Message()
            for key, value in headers.items():
                message[key] = value
            raise release_install.urllib.error.HTTPError(
                url, 403, "limited", message, io.BytesIO(body)
            )
        return b'<li><a href="/jqlang/jq/releases/download/v2.0.0/jq-linux-amd64">jq</a></li>'

    monkeypatch.setattr(release_install, "fetch", fetch)
    release = release_install.release_of("jqlang/jq", "v2.0.0")
    assert release["assets"][0]["name"] == "jq-linux-amd64"
    assert len(fetched) == 2


def test_public_metadata_refuses_an_empty_or_changed_page(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(release_install, "fetch", lambda _url: b"<html>Unavailable</html>")
    with pytest.raises(release_install.InstallError, match="holds no download assets"):
        release_install.public_release_of("jqlang/jq", "v2.0.0")


def test_public_page_failure_is_not_reported_as_a_success(monkeypatch: pytest.MonkeyPatch) -> None:
    def fetch(url: str) -> bytes:
        status = 429 if url.startswith("https://api.github.com/") else 503
        raise release_install.urllib.error.HTTPError(url, status, "unavailable", Message(), None)

    monkeypatch.setattr(release_install, "fetch", fetch)
    with pytest.raises(release_install.urllib.error.HTTPError) as caught:
        release_install.release_of("jqlang/jq", "v2.0.0")
    assert caught.value.code == 503


def _two_asset_release(monkeypatch: pytest.MonkeyPatch, musl: bytes, gnu: bytes) -> None:
    base = "https://github.com/ast-grep/ast-grep/releases/download/0.51.2/"
    payloads = {}
    for name, binary in (
        ("app-x86_64-unknown-linux-musl.zip", musl),
        ("app-x86_64-unknown-linux-gnu.zip", gnu),
    ):
        zipped = io.BytesIO()
        with zipfile.ZipFile(zipped, "w") as archive:
            archive.writestr("ast-grep", binary)
        payloads[base + name] = zipped.getvalue()
    release = {
        "tag_name": "0.51.2",
        "assets": [
            {
                "name": url.rsplit("/", 1)[-1],
                "browser_download_url": url,
                "digest": "sha256:" + hashlib.sha256(payload).hexdigest(),
            }
            for url, payload in payloads.items()
        ],
    }
    monkeypatch.setattr(
        release_install,
        "fetch",
        lambda url: json.dumps(release).encode() if "api.github.com" in url else payloads[url],
    )
    monkeypatch.setattr(release_install, "latest_tag", lambda _repo: "0.51.2")
    monkeypatch.setattr(release_install.platform, "machine", lambda: "x86_64")


_RUST = [
    r"[^/]*-{arch}-unknown-linux-musl\.(?:tar\.gz|zip)",
    r"[^/]*-{arch}-unknown-linux-gnu\.(?:tar\.gz|zip)",
]
_UNSTARTABLE = b"\x7fELF this binary cannot start"
_STARTS = b"#!/bin/sh\necho ast-grep 0.51.2\n"
_OLDER = b"#!/bin/sh\necho ast-grep 0.51.1\n"


@pytest.mark.skipif(sys.platform == "win32", reason="runs a POSIX shell script")
def test_an_asset_that_cannot_start_falls_back_to_the_next_asset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _two_asset_release(monkeypatch, musl=_UNSTARTABLE, gnu=_STARTS)

    message = release_install.run(
        "ast-grep/ast-grep", "ast-grep", False, _RUST, tmp_path, tmp_path / "state"
    )

    assert message == f"installed ast-grep 0.51.2 into {tmp_path / 'ast-grep'}"
    assert (tmp_path / "ast-grep").read_bytes() == _STARTS
    assert sorted(path.name for path in tmp_path.iterdir()) == ["ast-grep", "state"]


@pytest.mark.skipif(sys.platform == "win32", reason="runs a POSIX shell script")
def test_no_startable_asset_keeps_the_installed_binary_and_names_the_assets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _two_asset_release(monkeypatch, musl=_UNSTARTABLE, gnu=_UNSTARTABLE)
    (tmp_path / "ast-grep").write_bytes(_OLDER)

    with pytest.raises(release_install.InstallError, match="starts on this machine; tried: app-"):
        release_install.run(
            "ast-grep/ast-grep", "ast-grep", True, _RUST, tmp_path, tmp_path / "state"
        )

    assert (tmp_path / "ast-grep").read_bytes() == _OLDER
    assert [path.name for path in tmp_path.iterdir()] == ["ast-grep"]


def test_latest_release_url_follows_a_rename_and_stops_at_the_tag_redirect() -> None:
    requested: list[str] = []
    redirects = {
        "/old/x/releases/latest": "/new/x/releases/latest",
        "/new/x/releases/latest": "/new/x/releases/tag/v1.2.3",
    }

    class Handler(BaseHTTPRequestHandler):
        def do_HEAD(self) -> None:
            requested.append(self.path)
            target = redirects.get(self.path)
            self.send_response(301 if self.path.startswith("/old/") else 302 if target else 404)
            if target:
                self.send_header("Location", target)
            self.end_headers()

        def log_message(self, *_args: object) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        url = release_install.latest_release_url(f"{base}/old/x/releases/latest")
        with pytest.raises(urllib.error.HTTPError):
            release_install.latest_release_url(f"{base}/missing/releases/latest")
    finally:
        server.shutdown()
        server.server_close()

    assert url == f"{base}/new/x/releases/tag/v1.2.3"
    assert requested == [
        "/old/x/releases/latest",
        "/new/x/releases/latest",
        "/missing/releases/latest",
    ]
