# terminal

One command sets up the same terminal for coding agents on Windows, WSL, Linux and macOS: WezTerm, zsh, tmux, starship, the command-line tools that agents use, Python 3.14 and Node.js 26. You can run it again at any time. On Windows, setup itself needs no admin rights.

[![quality gates](https://github.com/niksavis/terminal/actions/workflows/quality-gates.yml/badge.svg?branch=main)](https://github.com/niksavis/terminal/actions/workflows/quality-gates.yml?query=branch%3Amain)
[![repository gates](https://github.com/niksavis/terminal/actions/workflows/basicly-gates.yml/badge.svg?branch=main)](https://github.com/niksavis/terminal/actions/workflows/basicly-gates.yml?query=branch%3Amain)
[![install test](https://github.com/niksavis/terminal/actions/workflows/e2e-install.yml/badge.svg?branch=main)](https://github.com/niksavis/terminal/actions/workflows/e2e-install.yml?query=branch%3Amain)

## Install

> **Windows needs WSL.** On Windows, setup installs the Linux tools into WSL 2 with an Ubuntu or Debian distro. Without WSL, setup stops and installs nothing. Installing WSL needs administrator rights once: follow [Windows and WSL setup](docs/windows-wsl-setup.md) first.

`git`, `curl` and `wget` must be present before you run setup. Setup also needs a package manager: `apt`, `pacman` or `dnf` on Linux, and Homebrew on macOS.

Windows (PowerShell or pwsh):

```powershell
irm https://github.com/niksavis/terminal/releases/latest/download/install.ps1 | iex
```

WSL, Linux or macOS:

```bash
curl -LsSf https://github.com/niksavis/terminal/releases/latest/download/install.sh | sh
```

These commands install the latest release. Run from Windows, setup sets up the Windows host and the default WSL distro together. Run inside WSL, it sets up only that distro. For cmd and Git Bash, see [Start commands](docs/what-gets-installed.md#start-commands).

## Quick setup and use

1. To install the coding agents too (Claude Code, Copilot CLI and Codex), add `--agents all`:

   ```powershell
   & ([scriptblock]::Create((irm https://github.com/niksavis/terminal/releases/latest/download/install.ps1))) --agents all
   ```

   ```bash
   curl -LsSf https://github.com/niksavis/terminal/releases/latest/download/install.sh | sh -s -- --agents all
   ```

2. Close your terminal and open WezTerm. On Windows it opens your WSL distro. If you ran setup inside WSL, open a new WSL shell instead.
3. Keep the setup current with these commands:

| Command | What it does |
| --- | --- |
| `terminal status` | shows each tool with its version, and what is out of date |
| `terminal update` | updates the tools and the coding agents |
| `agents status` | shows the version of each coding agent. Setup installs this command when you have a coding agent |

All options are in the [User guide](docs/user-guide.md#cli-options), also `--dry-run`, which shows each step and changes nothing.

## What you get

| Tool | What it is for | Windows host | WSL | Linux, macOS |
| --- | --- | --- | --- | --- |
| WezTerm | Terminal with tabs, panes and a launch menu | ✓ | (1) | ✓ |
| zsh | Shell | ✗ | ✓ | ✓ |
| tmux | Sessions that stay alive after the window closes | ✗ | ✓ | ✓ |
| starship | Prompt with the git branch and state | ✓ | ✓ | ✓ |
| ripgrep (`rg`), fd | Fast search in file contents and file names | ✓ | ✓ | ✓ |
| bat, fzf | bat shows files with line numbers. With fzf, a person finds files and commands | ✓ | ✓ | ✓ |
| ast-grep | Search and replace code safely | ✓ | ✓ | ✓ |
| jq, yq, duckdb, hyperfine | JSON, YAML and SQL over data files, and timing of commands | ✓ | ✓ | ✓ |
| shellcheck, actionlint, gitleaks | Find mistakes in shell scripts and GitHub workflows, and find secrets | ✓ | ✓ | ✓ |
| lazygit, delta, gh | With lazygit, a person reviews and stages changes. delta shows diffs, and gh works with GitHub pull requests | ✓ | ✓ | ✓ |
| just | Project commands, only with `--just` | ✓ | ✓ | ✓ |
| direnv, git-lfs | Per-folder environment and large files in git, only with `--direnv` and `--git-lfs` | ✗ | ✓ | ✓ |
| uv, Python 3.14 | Python and Python tools | ✓ | ✓ | ✓ |
| Node.js 26 | JavaScript runtime and npm | ✓ | ✓ | ✓ |
| img-zoom | Lets an agent read small text in an image | ✓ | ✓ | ✓ |
| podman | Containers | ✗ | ✓ | ✗ |
| bubblewrap, socat | The sandbox of Claude Code and Codex | ✗ | ✓ | (2) |
| Claude Code, Copilot CLI, Codex | Coding agents, only with `--agents` | ✓ | ✓ | ✓ |
| herdr | Keeps coding agents running and shows their state, only with `--herdr` | ✗ | ✓ | ✓ |

1. Run from Windows, setup does not install WezTerm in WSL: the WezTerm on Windows opens WSL. Run inside WSL, setup installs WezTerm there when it is missing.
2. On Linux only. macOS has its own sandbox and needs neither.

## Documentation

[What gets installed](docs/what-gets-installed.md) · [Windows and WSL setup](docs/windows-wsl-setup.md) · [User guide](docs/user-guide.md) · [Cheat sheet](https://niksavis.github.io/terminal/) · [Contributing](docs/contributing.md) · [Releases](docs/releases.md)

## License

Released under the [MIT License](LICENSE).
