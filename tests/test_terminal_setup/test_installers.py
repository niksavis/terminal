from __future__ import annotations

import hashlib
import html
import io
import json
import re
import shutil
import subprocess
import sys
import tarfile
import textwrap
from pathlib import Path
from typing import Any

import pytest

from terminal_setup import agents, installers, release_install, terminal_command
from terminal_setup.prerequisites import STARSHIP_RELEASE, UV_INSTALL_SCRIPT

ROOT = Path(__file__).resolve().parents[2]
TAG = "v9.9.9"
CLAUDE_BASE = "https://downloads.claude.ai/claude-code-releases"
CLAUDE_PLATFORMS = ("linux-x64", "linux-arm64", "darwin-x64", "darwin-arm64")

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="runs POSIX shell scripts")

_FAKE_CURL = """#!/bin/sh
out=""
prev=""
for arg in "$@"; do
  case "$prev" in -*o) out=$arg ;; esac
  prev=$arg
done
url=$prev
echo "$url" >>"$FAKE_WEB/requests"
case "$url" in
  */releases/latest) printf '%stag/v9.9.9' "${url%latest}"; exit 0 ;;
esac
case "$url" in
  *"${INTERRUPT:-no-interrupt}") echo partial >"$out"; kill -"$SIGNAL" 0; sleep 1 ;;
esac
file="$FAKE_WEB/$(printf '%s' "$url" | tr '/:' '__')"
[ -f "$file" ] || exit 22
if [ -n "$out" ]; then cat "$file" >"$out"; else cat "$file"; fi
"""
_FAKE_UVX = """#!/bin/sh
echo uvx >>"$RAN"
echo "$*" >"$RAN.options"
for arg in "$@"; do
  if [ -f "$arg" ]; then cat "$arg" >"$RAN.wheel"; fi
done
exit "${SETUP_EXIT:-0}"
"""
_TOOLS = [
    "awk",
    "basename",
    "bash",
    "cat",
    "chmod",
    "gzip",
    "mkdir",
    "mktemp",
    "mv",
    "rm",
    "sed",
    "sh",
    "sha256sum",
    "shasum",
    "sleep",
    "tar",
    "tr",
    "uname",
]
_PROGRAM = b'#!/bin/sh\necho "$(basename "$0") $*" >>"$RAN"\n'
_INSTALLER = b'echo "installer $CODEX_NON_INTERACTIVE$UV_NO_MODIFY_PATH" >>"$RAN"\n'


def _archive() -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        member = tarfile.TarInfo("copilot")
        member.size = len(_PROGRAM)
        member.mode = 0o755
        archive.addfile(member, io.BytesIO(_PROGRAM))
    return buffer.getvalue()


_FIRST = ("aaa-first", "sha256:" + "0" * 64)
_LAST = ("zzz-last", "sha256:" + "1" * 64)


def _entries(
    names: tuple[str, ...],
    digest: str | None,
    *,
    before: tuple[str, str] = _FIRST,
    after: tuple[str, str] | None = _LAST,
) -> list[tuple[str, str | None]]:
    return [before, *((name, digest) for name in names), *([after] if after else [])]


def _release_page(
    assets: list[tuple[str, str | None]], repo: str, *, layout: str = "many lines", text: str = ""
) -> bytes:
    api = f"https://api.github.com/repos/{repo}/releases"
    one_line = layout == "one line"
    release: dict[str, Any] = {
        "url": f"{api}/1",
        "name": TAG,
        "assets": [
            {
                "url": f"{api}/assets/{number}",
                "name": name,
                "label": text,
                "uploader": {"login": "someone", "url": "https://api.github.com/users/someone"},
                "content_type": text,
                "digest": value,
                "browser_download_url": f"https://github.com/{repo}/releases/download/{TAG}/{name}",
            }
            for number, (name, value) in enumerate(assets)
        ],
        "tarball_url": f"{api}/tarball/{TAG}",
        "body": text,
    }
    if layout == "reversed fields":
        release["assets"] = [dict(reversed(asset.items())) for asset in release["assets"]]
        release = dict(reversed(release.items()))
    return json.dumps(
        release,
        indent=None if one_line else 2,
        separators=(",", ":") if one_line else None,
        ensure_ascii=False,
    ).encode()


def _public_page(assets: list[tuple[str, str | None]], repo: str, *, text: str = "") -> bytes:
    return "\n".join(
        f'<li>\n<a href="/{repo}/releases/download/{TAG}/{name}" rel="nofollow">\n'
        f"<span>{html.escape(text or name)}</span></a>\n"
        + (f'<span>{value}</span>\n<clipboard-copy value="{value}">\n' if value else "")
        + "</li>"
        for name, value in assets
    ).encode()


COPILOT_FILES = tuple(f"copilot-{platform}.tar.gz" for platform in CLAUDE_PLATFORMS)
RELEASES = {
    "codex": ("openai/codex", ("install.sh",), _INSTALLER),
    "copilot": ("github/copilot-cli", COPILOT_FILES, _archive()),
    "uv": ("astral-sh/uv", ("uv-installer.sh",), _INSTALLER),
    "install.sh": ("astral-sh/uv", ("uv-installer.sh",), _INSTALLER),
}
RUNS = {
    "claude": ["claude install"],
    "codex": ["installer 1"],
    "copilot": ["copilot installed"],
    "uv": ["installer 1"],
    "install.sh": ["installer ", "uvx"],
}


def _script(name: str) -> str:
    if name == "install.sh":
        return (ROOT / "install.sh").read_text(encoding="utf-8")
    if name == "uv":
        return UV_INSTALL_SCRIPT
    return agents.shell_install_script(name, unattended=True)


def _payload(name: str) -> bytes:
    return _PROGRAM if name == "claude" else RELEASES[name][2]


def _pages(name: str, digest: str | None) -> dict[str, bytes]:
    if name == "claude":
        checksum = {} if digest is None else {"checksum": digest.removeprefix("sha256:")}
        platforms = {
            platform + libc: {"binary": "claude", **checksum, "size": 1}
            for platform in CLAUDE_PLATFORMS
            for libc in ("", "-musl")
        }
        manifest = json.dumps({"version": "9.9.9", "platforms": platforms}, indent=2)
        return {
            f"{CLAUDE_BASE}/latest": b"9.9.9",
            f"{CLAUDE_BASE}/9.9.9/manifest.json": manifest.encode(),
            **{f"{CLAUDE_BASE}/9.9.9/{platform}/claude": _PROGRAM for platform in platforms},
        }
    repo, names, payload = RELEASES[name]
    return {
        f"https://api.github.com/repos/{repo}/releases/tags/{TAG}": _release_page(
            _entries(names, digest), repo
        ),
        **{f"https://github.com/{repo}/releases/download/{TAG}/{file}": payload for file in names},
    }


def _run(
    tmp_path: Path,
    name: str,
    pages: dict[str, bytes],
    *,
    without: str = "",
    command: tuple[str, ...] = (),
    **env: str,
) -> tuple[subprocess.CompletedProcess[str], list[str], str]:
    web, stubs, home = tmp_path / "web", tmp_path / "stubs", tmp_path / "home"
    for folder in (web, stubs, home):
        folder.mkdir()
    for url, content in pages.items():
        (web / re.sub("[/:]", "_", url)).write_bytes(content)
    for stub, text in (
        ("curl", _FAKE_CURL),
        ("uvx", _FAKE_UVX),
        ("id", '#!/bin/sh\necho "$' + '{FAKE_UID:-1000}"\n'),
    ):
        (stubs / stub).write_text(text, encoding="utf-8")
        (stubs / stub).chmod(0o755)
    for tool in _TOOLS:
        found = None if without and without in tool else shutil.which(tool)
        if found is not None:
            (stubs / tool).symlink_to(found)
    ran = tmp_path / "ran"
    result = subprocess.run(
        command or ["sh", "-c", _script(name)],
        check=False,
        capture_output=True,
        text=True,
        start_new_session=True,
        env={
            "HOME": str(home),
            "PATH": str(stubs),
            "FAKE_WEB": str(web),
            "RAN": str(ran),
            **env,
        },
    )
    calls = ran.read_text(encoding="utf-8").splitlines() if ran.exists() else []
    log = web / "requests"
    requests = log.read_text(encoding="utf-8") if log.exists() else ""
    if (home / ".local" / "bin" / "copilot").exists():
        calls.append("copilot installed")
    assert list((home / ".cache").glob("*")) == [], "the scratch folder stays"
    return result, calls, requests


def _digest(payload: bytes) -> str:
    return "sha256:" + hashlib.sha256(payload).hexdigest()


@pytest.mark.parametrize("name", sorted(RUNS))
def test_an_installer_runs_when_the_published_checksum_matches(tmp_path: Path, name: str) -> None:
    result, calls, _requests = _run(tmp_path, name, _pages(name, _digest(_payload(name))))

    assert result.returncode == 0, result.stderr
    assert calls == RUNS[name]


@pytest.mark.parametrize("name", sorted(RUNS))
@pytest.mark.parametrize(
    ("digest", "reason"),
    [
        ("sha256:" + "a" * 64, "the sha256 does not match the published one"),
        (None, "the vendor publishes no sha256"),
    ],
)
def test_an_installer_without_a_valid_checksum_never_runs(
    tmp_path: Path, name: str, digest: str | None, reason: str
) -> None:
    result, calls, requests = _run(tmp_path, name, _pages(name, digest))

    assert result.returncode != 0
    assert reason in result.stderr
    assert calls == []
    assert not re.search(r"claude\.ai/install|gh\.io|chatgpt\.com|astral\.sh/uv", requests)


@pytest.mark.parametrize("digest", ["sha256:" + "a" * 64, ""])
def test_starship_without_a_valid_checksum_is_not_installed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, digest: str
) -> None:
    repo, binary, patterns = STARSHIP_RELEASE
    file = "starship-x86_64-unknown-linux-musl.tar.gz"
    url = f"https://github.com/{repo}/releases/download/{TAG}/{file}"
    release = {"assets": [{"name": file, "browser_download_url": url, "digest": digest}]}
    monkeypatch.setattr(release_install, "_tag_of", lambda _repo: TAG)
    monkeypatch.setattr(release_install, "release_of", lambda _repo, _tag: release)
    monkeypatch.setattr(release_install, "fetch", lambda _url: _archive())
    monkeypatch.setattr(release_install.platform, "machine", lambda: "x86_64")

    with pytest.raises(release_install.InstallError, match=r"refusing it|checksum mismatch"):
        release_install.run(repo, binary, True, list(patterns), tmp_path / "bin", tmp_path / "s")

    assert not (tmp_path / "bin").exists()


@pytest.mark.parametrize(
    ("digest", "runs"), [(_digest(_INSTALLER), True), ("sha256:" + "a" * 64, False)]
)
def test_the_public_release_page_gives_the_checksum_when_the_api_refuses(
    tmp_path: Path, digest: str, *, runs: bool
) -> None:
    repo, names, payload = RELEASES["codex"]
    pages = {
        f"https://github.com/{repo}/releases/expanded_assets/{TAG}": _public_page(
            _entries(names, digest), repo
        ),
        f"https://github.com/{repo}/releases/download/{TAG}/install.sh": payload,
    }

    result, calls, _requests = _run(tmp_path, "codex", pages)

    assert (result.returncode == 0) is runs, result.stderr
    assert calls == (RUNS["codex"] if runs else [])


_CHECKED = ["codex", "copilot", "uv", "install.sh"]
_LAYOUTS = [
    "many lines",
    "one line",
    "reversed fields",
    "public page",
    "public page on one line",
]


def _pages_in(
    layout: str, name: str, digest: str | None, *, text: str = "", **places: Any
) -> dict[str, bytes]:
    repo, names, _payload_of_name = RELEASES[name]
    pages = _pages(name, digest)
    assets = _entries(names, digest, **places)
    api = f"https://api.github.com/repos/{repo}/releases/tags/{TAG}"
    if layout.startswith("public page"):
        del pages[api]
        page = _public_page(assets, repo, text=text)
        if layout.endswith("one line"):
            page = page.replace(b"\n", b"")
        pages[f"https://github.com/{repo}/releases/expanded_assets/{TAG}"] = page
    else:
        pages[api] = _release_page(assets, repo, layout=layout, text=text)
    return pages


@pytest.mark.parametrize("layout", _LAYOUTS)
@pytest.mark.parametrize("name", _CHECKED)
def test_the_checksum_of_the_named_file_is_read_in_each_layout(
    tmp_path: Path, name: str, layout: str
) -> None:
    pages = _pages_in(layout, name, _digest(_payload(name)))

    result, calls, _requests = _run(tmp_path, name, pages)

    assert result.returncode == 0, result.stderr
    assert calls == RUNS[name]


@pytest.mark.parametrize("place", ["before", "after", "body"])
@pytest.mark.parametrize("layout", _LAYOUTS)
@pytest.mark.parametrize("name", _CHECKED)
def test_a_checksum_of_another_place_is_never_used(
    tmp_path: Path, name: str, layout: str, place: str
) -> None:
    right = _digest(_payload(name))
    if place == "body":
        entries: dict[str, Any] = {"after": None}
        if not layout.startswith("public page"):
            entries["text"] = f'notes, "digest": "{right}", <b>{right}</b>, {right}'
    else:
        entries = {place: ("neighbour", right)}

    result, calls, _requests = _run(tmp_path, name, _pages_in(layout, name, None, **entries))

    assert result.returncode != 0
    assert "the vendor publishes no sha256 for it" in result.stderr
    assert calls == []


_AUTHOR_TEXTS = [
    "DIGEST",
    ">DIGEST",
    "<b>DIGEST</b>",
    '", "digest": "DIGEST", "name": "FILE',
    '"}, {"name": "FILE", "digest": "DIGEST"}, {"name": "',
    "/releases/download/v1/FILE",
    "notes >DIGEST /releases/download/v1/FILE",
    '<li><a href="/o/r/releases/download/v1/FILE"><clipboard-copy value="DIGEST">',
    'value="DIGEST" \\',
    'ends with a quote \\"',
    "],}{[: ü",
]


@pytest.mark.parametrize("text", _AUTHOR_TEXTS)
@pytest.mark.parametrize("layout", _LAYOUTS)
@pytest.mark.parametrize("name", ["codex", "install.sh"])
def test_text_of_a_release_author_never_changes_the_checksum(
    tmp_path: Path, name: str, layout: str, text: str
) -> None:
    right = _digest(_payload(name))
    file = RELEASES[name][1][0]
    for number, (digest, neighbour, runs) in enumerate([
        (None, right, []),
        ("sha256:" + "a" * 64, right, []),
        (right, "sha256:" + "b" * 64, RUNS[name]),
    ]):
        folder = tmp_path / str(number)
        folder.mkdir()
        author = text.replace("DIGEST", neighbour).replace("FILE", file)
        places = {"before": ("aaa", neighbour), "after": ("zzz", neighbour)}

        result, calls, _requests = _run(
            folder, name, _pages_in(layout, name, digest, text=author, **places)
        )

        assert calls == runs, result.stderr
        assert (result.returncode == 0) is bool(runs)


@pytest.mark.parametrize("name", sorted(RUNS))
def test_a_refusal_shows_both_checksums_and_the_source(tmp_path: Path, name: str) -> None:
    pages = _pages(name, "sha256:" + "a" * 64)
    source = (
        f"{CLAUDE_BASE}/9.9.9/manifest.json"
        if name == "claude"
        else f"https://api.github.com/repos/{RELEASES[name][0]}/releases/tags/{TAG}"
    )

    result, _calls, _requests = _run(tmp_path, name, pages)

    assert "a" * 64 in result.stderr
    assert _digest(_payload(name)).removeprefix("sha256:") in result.stderr
    assert source in result.stderr


def test_a_refusal_without_a_published_checksum_names_the_source(tmp_path: Path) -> None:
    result, calls, _requests = _run(tmp_path, "codex", _pages("codex", None))

    assert f"https://api.github.com/repos/openai/codex/releases/tags/{TAG}" in result.stderr
    assert calls == []


@pytest.mark.skipif(shutil.which("dash") is None, reason="only dash expands escapes in echo")
def test_a_refusal_prints_no_control_character_of_the_vendor(tmp_path: Path) -> None:
    pages = {
        url.replace("9.9.9", r"9\033c"): content
        for url, content in _pages("claude", "sha256:" + "a" * 64).items()
    }
    pages[f"{CLAUDE_BASE}/latest"] = rb"9\033c"
    script = (str(shutil.which("dash")), "-c", _script("claude"))

    result, calls, _requests = _run(tmp_path, "claude", pages, command=script)

    assert "does not match" in result.stderr
    assert "\033" not in result.stderr
    assert calls == []


def test_a_refusal_names_the_public_page_when_the_checksum_came_from_it(tmp_path: Path) -> None:
    repo, names, payload = RELEASES["codex"]
    page = f"https://github.com/{repo}/releases/expanded_assets/{TAG}"
    pages = {
        page: _public_page(_entries(names, "sha256:" + "a" * 64), repo),
        f"https://github.com/{repo}/releases/download/{TAG}/install.sh": payload,
    }

    result, calls, _requests = _run(tmp_path, "codex", pages)

    assert page in result.stderr
    assert "api.github.com" not in result.stderr
    assert calls == []


def test_a_host_without_a_hash_tool_runs_no_installer(tmp_path: Path) -> None:
    pages = _pages("codex", _digest(_INSTALLER))

    result, calls, _requests = _run(tmp_path, "codex", pages, without="sha")

    assert result.returncode != 0
    assert "sha256sum and shasum are missing" in result.stderr
    assert calls == []


@pytest.mark.parametrize("signal", ["HUP", "INT", "TERM"])
@pytest.mark.parametrize("name", ["claude", "codex"])
def test_a_stopped_download_leaves_no_scratch_folder(
    tmp_path: Path, name: str, signal: str
) -> None:
    pages = _pages(name, _digest(_payload(name)))
    file = "/install.sh" if name == "codex" else "/claude"

    result, calls, _requests = _run(tmp_path, name, pages, INTERRUPT=file, SIGNAL=signal)

    assert result.returncode != 0
    assert calls == []


@pytest.mark.skipif(shutil.which("bash") is None, reason="the agents command needs bash")
@pytest.mark.parametrize("signal", ["INT", "TERM"])
def test_ctrl_c_stops_the_agents_command_before_the_next_agent(tmp_path: Path, signal: str) -> None:
    pages = _pages("codex", _digest(_INSTALLER))
    template = (ROOT / "terminal_setup" / "templates" / "agents.sh").read_text(encoding="utf-8")
    step = template[template.index("step() {") : template.index("semver() {")]
    script = "\n".join([
        "set -uo pipefail",
        "FAILED=()",
        'say() { echo "$1"; }',
        step,
        installers.CHECKED_DOWNLOAD,
        f"install_codex() {{ {installers.AGENT_INSTALLS['codex']}; }}",
        'next_agent() { echo "next agent" >>"$RAN"; }',
        "step Codex install_codex",
        "step Next next_agent",
    ])

    result, calls, _requests = _run(
        tmp_path,
        "codex",
        pages,
        command=("bash", "-c", script),
        INTERRUPT="/install.sh",
        SIGNAL=signal,
    )

    assert result.returncode != 0
    assert calls == []


def test_claude_is_not_installed_for_root_through_sudo(tmp_path: Path) -> None:
    pages = _pages("claude", _digest(_PROGRAM))

    result, calls, _requests = _run(tmp_path, "claude", pages, FAKE_UID="0", SUDO_USER="someone")

    assert result.returncode != 0
    assert "do not install it with sudo" in result.stderr
    assert calls == []


def test_the_bootstrap_carries_the_same_check_as_setup() -> None:
    text = (ROOT / "install.sh").read_text(encoding="utf-8")

    assert installers.CHECKED_DOWNLOAD in text
    assert textwrap.indent(installers.uv_install(), "  ") in text


_WHEEL = "terminal-9.9.9-py3-none-any.whl"
_WHEEL_BYTES = b"the wheel of the release"


def _setup_pages(digest: str | None, *files: str) -> dict[str, bytes]:
    repo = "niksavis/terminal"
    return {
        **_pages("install.sh", _digest(_INSTALLER)),
        f"https://api.github.com/repos/{repo}/releases/tags/{TAG}": _release_page(
            _entries(files, digest), repo
        ),
        **{f"https://github.com/{repo}/releases/download/{TAG}/{f}": _WHEEL_BYTES for f in files},
    }


def _bootstrap(*options: str) -> tuple[str, ...]:
    return ("sh", "-c", _script("install.sh"), "install.sh", *options)


@pytest.mark.parametrize("code", [0, 7])
def test_a_release_starts_setup_from_its_checked_wheel(tmp_path: Path, code: int) -> None:
    result, calls, _requests = _run(
        tmp_path,
        "install.sh",
        _setup_pages(_digest(_WHEEL_BYTES), _WHEEL),
        command=_bootstrap("--only", "report"),
        TERMINAL_SETUP_REF=TAG,
        SETUP_EXIT=str(code),
    )

    assert result.returncode == code, result.stderr
    assert calls == RUNS["install.sh"]
    assert (tmp_path / "ran.wheel").read_bytes() == _WHEEL_BYTES
    options = (tmp_path / "ran.options").read_text(encoding="utf-8").strip()
    assert options.endswith(f"/{_WHEEL} terminal-setup --only report")


@pytest.mark.parametrize(
    ("digest", "files", "reason"),
    [
        ("sha256:" + "a" * 64, (_WHEEL,), "the sha256 does not match the published one"),
        (None, (_WHEEL,), "the vendor publishes no sha256"),
        (None, (), "setup did not start"),
    ],
)
def test_a_release_without_a_valid_wheel_never_starts_setup(
    tmp_path: Path, digest: str | None, files: tuple[str, ...], reason: str
) -> None:
    result, calls, _requests = _run(
        tmp_path, "install.sh", _setup_pages(digest, *files), TERMINAL_SETUP_REF=TAG
    )

    assert result.returncode != 0
    assert reason in result.stderr
    assert "setup did not start" in result.stderr
    assert "uvx" not in calls


@pytest.mark.parametrize(
    ("checksum", "runs"),
    [(hashlib.sha256(_WHEEL_BYTES).hexdigest(), True), ("a" * 64, False), (None, False)],
)
def test_a_wheel_on_disk_starts_setup_only_with_its_checksum(
    tmp_path: Path, checksum: str | None, *, runs: bool
) -> None:
    wheel = tmp_path / _WHEEL
    wheel.write_bytes(_WHEEL_BYTES)
    if checksum is not None:
        Path(f"{wheel}.sha256").write_text(f"{checksum}  {_WHEEL}\n", encoding="utf-8")

    result, calls, _requests = _run(
        tmp_path,
        "install.sh",
        _pages("install.sh", _digest(_INSTALLER)),
        TERMINAL_SETUP_WHEEL=str(wheel),
    )

    assert (result.returncode == 0) is runs, result.stderr
    assert ("uvx" in calls) is runs


@pytest.mark.parametrize("ref", ["main", "v9.9.9-fix", "harness/version-9", "0" * 40])
def test_a_ref_that_is_no_release_says_that_it_is_not_checked(tmp_path: Path, ref: str) -> None:
    result, calls, _requests = _run(
        tmp_path,
        "install.sh",
        _pages("install.sh", _digest(_INSTALLER)),
        TERMINAL_SETUP_REF=ref,
    )

    assert result.returncode == 0, result.stderr
    assert calls == RUNS["install.sh"]
    assert f"setup runs from the ref {ref} without a check" in result.stderr
    options = (tmp_path / "ran.options").read_text(encoding="utf-8")
    assert f"https://github.com/niksavis/terminal/archive/{ref}.zip" in options


def test_no_linux_installer_pipes_a_download_into_a_shell() -> None:
    texts = [_script(name) for name in RUNS]
    texts += [agents.render_agents_command("agents")]
    texts += [terminal_command.render_terminal_command("terminal").replace('install.sh | sh"', "")]

    for text in texts:
        assert not re.search(r"curl[^\n]*\|\s*(?:\S+=\S+\s+)*(?:ba)?sh\b", text)
