# terminal

One command sets up the same terminal for coding agents on Windows, WSL, Linux and macOS: WezTerm, zsh, tmux, starship, the command-line tools that agents use, Python 3.14 and Node.js 26. It needs no admin rights, and you can run it again at any time.

> **Windows needs WSL.** On Windows, setup installs the Linux tools into WSL 2 with an Ubuntu or Debian distro. Without WSL, setup stops and installs nothing. Installing WSL needs administrator rights once: follow [Windows and WSL setup](docs/windows-wsl-setup.md) first.

## Install

Windows (PowerShell or pwsh):

```powershell
irm https://github.com/niksavis/terminal/releases/latest/download/install.ps1 | iex
```

WSL, Linux or macOS:

```bash
curl -LsSf https://github.com/niksavis/terminal/releases/latest/download/install.sh | sh
```

These commands install the latest release. CI tests setup on Linux only: since v0.30.1, it does not test setup on Windows and macOS. Run from Windows, setup sets up the Windows host and the default WSL distro together. Run inside WSL, it sets up only that distro. For cmd and Git Bash, see [Start commands](docs/what-gets-installed.md#start-commands).

To add options, put them at the end of the command. This example asks no questions and installs all coding agents (Claude Code, Copilot CLI, Codex):

```powershell
& ([scriptblock]::Create((irm https://github.com/niksavis/terminal/releases/latest/download/install.ps1))) --unattended --agents all
```

```bash
curl -LsSf https://github.com/niksavis/terminal/releases/latest/download/install.sh | sh -s -- --unattended --agents all
```

| Option | What it does |
| --- | --- |
| `--update` | also upgrade the WSL distro packages; every run already updates the tools that setup installed |
| `--unattended` | never ask a question and take the safe answer |
| `--agents all` | also install Claude Code, Copilot CLI and Codex, or name some: `--agents claude,codex`. Setup also installs the `agents` command, on macOS too |
| `--herdr` | also install herdr in WSL, on Linux and on macOS. With `--agents`, also link herdr to each named agent |
| `--only report` | show what is installed, with versions, then stop |
| `--dry-run` | show each step and change nothing |

All options are in the [User guide](docs/user-guide.md#cli-options). To update later, run `terminal update` (from v0.24.0 on); `terminal status` shows what is out of date, and `agents status` and `agents update` cover the coding agents ([details](docs/user-guide.md#the-agents-command)). In WSL, on Linux and on macOS, setup checks the sha256 of the agent installers, but the Codex daemon also updates itself in the background with a script that setup cannot check ([details](docs/what-gets-installed.md#checked-downloads)). To free disk space from old tool caches, see [the cache cleanup command](docs/user-guide.md#the-cache-cleanup-command).

In WSL, on Linux and on macOS, `install.sh` of a release downloads setup as a wheel (a Python package file) and checks its sha256 before setup starts. These parts are not checked:

- the first download of `install.sh` itself
- a run from a branch or a commit, for example with `TERMINAL_SETUP_REF=main`
- a run from Windows with `install.ps1`, and a run with `uvx --from`

Setup also takes packages from PyPI that this repository does not pin: PyYAML, the packages that Rich needs, and for img-zoom Pillow, opencv-python-headless, NumPy, the build tool hatchling and the packages that hatchling needs. Rich has a fixed version, but no checksum ([details](docs/what-gets-installed.md#checked-downloads)).

## What you get

| Tool | What it is for | Windows host | WSL | Linux, macOS |
| --- | --- | --- | --- | --- |
| WezTerm | Terminal with tabs, panes and a launch menu | ✓ | (1) | ✓ |
| zsh | Shell | ✗ | ✓ | ✓ |
| tmux | Sessions that stay alive after the window closes | ✗ | ✓ | ✓ |
| starship | Prompt with the git branch and state | ✓ | ✓ | ✓ |
| ripgrep (`rg`), fd | Fast search in file contents and file names | ✓ | ✓ | ✓ |
| bat, fzf | Read files with line numbers, find files and commands | ✓ | ✓ | ✓ |
| tree | See a folder as a tree | ✗ | ✓ | ✓ |
| ast-grep, sd | Search and replace code safely | ✓ | ✓ | ✓ |
| jq, yq, xh, duckdb | JSON, YAML, HTTP and SQL over data files from the command line | ✓ | ✓ | ✓ |
| typos, shellcheck, gitleaks | Find spelling mistakes, shell script bugs and secrets | ✓ | ✓ | ✓ |
| lazygit, delta, gh | Review diffs and stage changes, and work with GitHub pull requests | ✓ | ✓ | ✓ |
| just, hyperfine | Project commands, and timing commands | ✓ | ✓ | ✓ |
| git-lfs, direnv | Large files in git, per-folder environment | ✗ | ✓ | ✓ |
| uv, Python 3.14 | Python and Python tools | ✓ | ✓ | ✓ |
| Node.js 26 | JavaScript runtime and npm | ✓ | ✓ | ✓ |
| img-zoom | Lets an agent read small text in an image | ✓ | ✓ | ✓ |
| podman, bubblewrap, socat | Containers, and the Claude Code sandbox | ✗ | ✓ | ✗ |
| Claude Code, Copilot CLI, Codex | Coding agents, only with `--agents` | ✓ | ✓ | ✓ |
| herdr | Keeps coding agents running and shows their state, only with `--herdr` | ✗ | ✓ | ✓ |

1. Run from Windows, setup does not install WezTerm in WSL: the WezTerm on Windows opens WSL. Run inside WSL, setup installs WezTerm there when it is missing.

Where setup puts the tools:

| Platform | Folder |
| --- | --- |
| Windows host | command-line tools and starship: `%LOCALAPPDATA%\Programs\terminal-tools\bin`. WezTerm: `%LOCALAPPDATA%\Programs\WezTerm`, with a WezTerm entry in the Start menu. Node.js: `%LOCALAPPDATA%\Programs\nodejs`. uv, Python and Claude Code: `%USERPROFILE%\.local\bin`. Codex: `%LOCALAPPDATA%\Programs\OpenAI\Codex\bin`. Copilot CLI: the Node.js folder |
| WSL | `~/.local/bin`, also for the coding agents. zsh, tmux, tree and the container packages come from apt |
| Linux | the package manager. uv, Python, yq and the tools that the package manager does not have: `~/.local/bin`. Node.js: `~/.local`. lazygit: `/usr/local/bin` |
| macOS | Homebrew. uv and Python: `~/.local/bin`. Node.js: `~/.local`. lazygit: `/usr/local/bin` |

On Windows, setup adds each of these folders to your user PATH. It installs no second WezTerm when one is already on PATH or in `C:\Program Files`. At the end, setup prints where WezTerm is installed. A copy that winget installed stays as it is. To replace it with the setup copy, add `--winget-versions replace`. Setup never changes a copy that needs administrator rights.

`git`, `curl` and `wget` must be present before you run setup. Setup also writes the config files for these tools. When the `~/.claude` folder exists, it adds a status line and two skills for Claude Code.

To see the path of each installed tool, run setup with `--only report`.

[What gets installed](docs/what-gets-installed.md) gives each tool's version, its source on each platform, and how a coding agent benefits from it.

## Documentation

| Document | For |
| --- | --- |
| [What gets installed](docs/what-gets-installed.md) | Every tool and config file, versions, sources, and what each shell sets up |
| [Windows and WSL setup](docs/windows-wsl-setup.md) | Prerequisites, and how to install WSL and Ubuntu |
| [User guide](docs/user-guide.md) | Update and check, all options, shortcuts, the prompt, the Claude status line, troubleshooting |
| [Cheat sheet](https://niksavis.github.io/terminal/) | Linux commands, and shell, tmux and WezTerm shortcuts on one page |
| [Contributing](docs/contributing.md) | Change this repository: setup, tests, layout |
| [Releases](docs/releases.md) | Cut a release, and test unreleased `main` |

## License

Released under the [MIT License](LICENSE).
