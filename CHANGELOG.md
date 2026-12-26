# Changelog

All notable user-facing changes are documented in this file by release tag.

## v0.35.0 - 2026-12-26

Delta: v0.34.0..v0.35.0

### Highlights

- **Setup no longer installs `xh`, `sd`, `typos` and `tree`.** No option brings them back: install one yourself when you need it. The guide for coding agents now gives `curl` for the work of `xh`, `sed` for `sd` and `fd` for a list of files. It gives nothing in place of `typos`. An update leaves a copy that is there as it is: it does not remove it, does not update it and does not list it (term-rv9ucy.11849).
- **Setup no longer installs `just`, `direnv` and `git-lfs` by default.** To get them, add an option: `--just` for just, `--direnv` for direnv and `--git-lfs` for git-lfs. On Windows, `--just` installs just on Windows and in WSL. `--direnv` and `--git-lfs` install in WSL only. When one of them is already there, a later run updates it, also without the option. The page [What gets installed](docs/what-gets-installed.md) names the copies that setup updates on each platform (term-rv9ucy.11849).
- **Setup installs bubblewrap and socat on a Linux host too.** The sandbox of Claude Code needs both, and Codex asks for bubblewrap. Before, setup installed them only in WSL. It takes them from apt, dnf or pacman, checks that both run, and lists them in `--only report` and `terminal status`. With `--no-sudo`, the printed command names them. macOS has its own sandbox and gets neither. Tested in Ubuntu 24.04 and Debian 12 containers; not tested on Fedora and Arch (term-rv9ucy.37650).
- **Setup installs `actionlint`.** It finds mistakes in GitHub Actions workflow files. It comes from its GitHub release, checked against the sha256 digest that GitHub records, and from Homebrew on macOS. Not tested on macOS, Windows, Fedora and Arch (term-rv9ucy.11849).
- **`terminal status` and the status checks of `terminal update` start setup only from a checked wheel (WSL, Linux and macOS).** The first run after an install or an update downloads the wheel of the installed release and compares it with the published sha256. The command keeps the wheel in `~/.local/share/terminal-setup/release` and compares it again on each run, without a new download. When the wheel is missing or does not match, setup does not start and the command says so. Before, both commands ran a source archive for which GitHub publishes no sha256. The Windows side, and an install from a branch, are still not checked (term-mh3ibc).
- **Setup names the backup of each config file that it replaces.** When `~/.zshrc`, `~/.tmux.conf`, `~/.config/starship.toml` or `~/.config/micro/settings.json` differs from its template, setup keeps your file as `<file>.terminal-setup.bak`. The screen now names that file, and for `~/.zshrc` also `~/.zshrc.local` as the place for your own lines. Before, the name was only in the log, and the screen said "nothing to do" (term-bi2god).
- **Setup no longer tells you to restart WSL.** Inside WSL the end of a run now names a new shell, and only when setup wrote a new `~/.zshrc`. Before, each install and update ended with the advice to restart the WSL session, which ends every program that runs in it. On Windows the line about an updated PATH appears only when the user PATH or the machine PATH changed (term-bi2god).
- **A package from the package manager counts as a change on Linux and macOS.** When setup installed only such a package, it reported that nothing changed and skipped the check that each tool runs. Now the summary names the package and the check runs (term-rv9ucy.37650).
- **A new WezTerm counts as a change on macOS and as an AppImage.** When setup installed only WezTerm, it reported that nothing changed and skipped the check that each tool runs (term-rv9ucy.63295).
- **Setup reads the version of a pacman package, and of an apt package on a system that is not in English.** Before, it could not read that version, so each run installed every such package again (term-rv9ucy.37650).
- **Setup no longer asks to update a Homebrew formula that is current.** Homebrew adds a revision to some versions, such as `1.25.0_2` for wget. Setup compared it with `1.25.0`, so it asked in each run (term-rv9ucy.63295).
- **The `cli-tools` guide for coding agents comes from basicly v0.81.6.** It now names `gh`, `gitleaks`, `hyperfine`, `duckdb`, `podman` and `actionlint`, each with the task it is for. It no longer names `sd`, `xh` and `typos`: it gives `sed` for a replacement and `curl` for an HTTP call. A test now fails when setup installs a command-line tool that neither the guide nor a short list with reasons names (term-rv9ucy.83356).
- **The README is shorter.** It holds what the setup is, the install, the quick setup, the tool list, the build badges and the license. The install folders and the notes about downloads that setup does not check are in [What gets installed](docs/what-gets-installed.md), and all options are in the [User guide](docs/user-guide.md) (term-rv9ucy.39326).
- **Not in this release:** a test of `--just`, `--direnv` and `--git-lfs` with a real install. Only unit tests cover these options. Setup was not tested on Fedora and Arch (term-rv9ucy.80761).
- **For contributors: the repository uses basicly v0.81.6** (term-rv9ucy.83356).

### Commit delta (auto-generated)

- chore(release): bump package version for v0-35-0 (term-rv9ucy.80761) (01e9365)
- docs(readme): correct the first steps after setup (term-rv9ucy.39326) (61f08ca)
- docs(readme): keep only what a new user needs (term-rv9ucy.39326) (bf5e318)
- docs(setup): name the copies that a later run updates (term-rv9ucy.11849) (b96f8c3)
- test(setup): prove that setup passes each requested tool on (term-rv9ucy.11849) (ac78659)
- feat(setup): drop four tools and make three optional (term-rv9ucy.11849) (5c368cc)
- test(guide): read each package list that setup installs from (term-rv9ucy.83356) (0be3c4c)
- chore(basicly): install the released basicly v0-81-6 (term-rv9ucy.83356) (43eaf90)
- test(guide): compare the tools that setup installs with the guide (term-rv9ucy.83356) (af0e210)
- docs(guide): say what a run without sudo installs and updates (term-rv9ucy.63295) (27b78bd)
- fix(setup): compare the homebrew revision and count a wezterm install as a change (term-rv9ucy.63295) (30e30c1)
- test(setup): ask homebrew only for a real update and count a wezterm install (term-rv9ucy.63295) (0029d35)
- docs(readme): join two short paragraphs to stay within the line limit (term-rv9ucy.37650) (2e2ee89)
- fix(setup): report only a package that changed and read each version in english (term-rv9ucy.37650) (684592d)
- fix(setup): check the tools after a package install and show both in status (term-rv9ucy.37650) (abd2aac)
- feat(setup): install bubblewrap and socat on a plain linux host (term-rv9ucy.37650) (c9084bb)
- docs(readme): name the linux host packages and the tools for a person (term-xmmt44) (7b0d375)
- docs(readme): correct the sandbox and fzf and lazygit and ci lines (term-xmmt44) (8a247b8)
- fix(setup): name the new shell at each end of a run (term-bi2god) (55640f0)
- fix(setup): name the new shell also after a failed step and a config run (term-bi2god) (20c3e40)
- fix(setup): name a new shell only after a new zshrc and never a wsl restart (term-bi2god) (b99a8ea)
- fix(setup): name each kept config file and only a changed path (term-bi2god) (a9b90e0)
- fix(terminal): name a failed check after setup and do not claim an update (term-mh3ibc) (01d889b)
- feat(terminal): start the status check only from a checked wheel (term-mh3ibc) (e939963)

## v0.34.0 - 2026-12-24

Delta: v0.33.0..v0.34.0

### Highlights

- **`install.sh` checks setup itself before it starts (WSL, Linux and macOS).** Each release now holds setup as a wheel with its sha256. `install.sh` of a release downloads this wheel, compares the sha256 and stops before setup starts when the wheel is missing or does not match. Before, it ran a source archive for which GitHub publishes no sha256. The first download of `install.sh`, a run from a branch and a run from Windows are still not checked. To install v0.33.0 or older, use the commands on the page of that release (term-ue2dk7).
- **Updates of Codex and Copilot CLI use only a checked download (WSL, Linux and macOS).** `agents update` and setup now update a Codex or Copilot CLI from the vendor installer with the same sha256 check as a first install. `agents update` also updates the Codex daemon with this check; setup does not update the daemon. When the checksum does not match, the step fails by name and the installed version stays. Before, `codex update` and `codex app-server daemon update` ran a script that nobody checked. The Codex daemon still updates itself in the background without this check. A copy from npm, Homebrew or another source keeps its own updater (term-q7x7ab).
- **Not in this release:** `terminal status`, the status checks of `terminal update`, `install.ps1` and the direct `uvx --from` command still start setup from the source archive without this check. Copilot CLI and Claude Code can still update themselves while you use them, without the check of setup. This release was not tested on Windows. On macOS, the install test passed, but the updates of Codex and Copilot CLI were not tried (term-mh3ibc).
- **For contributors: the repository uses basicly v0.81.3** (term-gw6cnd).

### Commit delta (auto-generated)

- chore(release): bump package version for v0-34-0 (term-nvfgdp) (2d1557f)
- docs(readme): name setuptools and leave the unchecked list open (term-nvfgdp) (0e6b51f)
- docs(readme): name the unchecked parts within the line limit (term-ue2dk7) (fb630b1)
- fix(install): name each unchecked source and clean up after a closed terminal (term-ue2dk7) (dafac25)
- feat(install): check the setup wheel of a release before setup starts (term-ue2dk7) (954c677)
- chore(basicly): install the released basicly v0-81-3 (term-gw6cnd) (351a64f)
- docs(changelog): name only agents update for the codex daemon (term-9x7kd5) (e2a33a4)
- fix(agents): check updates behind linked folders and swap copilot in one step (term-q7x7ab) (29f01ba)
- fix(agents): update codex and copilot only from a checked download (term-q7x7ab) (8392cbd)

## v0.33.0 - 2026-12-24

Delta: v0.32.1..v0.33.0

### Highlights

- **Old versions of Copilot CLI no longer stay on the disk (Linux and WSL).** After `agents update`, `agents install`, `terminal update` and setup, the command deletes the version folders in `~/.cache/copilot/pkg` that are older than the version that runs. It keeps the version inside the `copilot` file, a folder with another kind of name, such as `1.0.8-backup` or `1.0.7-20261224`, and each version that a running process uses, as far as the command can see it: a process outside its own container is not seen. A name with 1 to 4 digits after the hyphen, such as `1.0.7-1224`, counts as a version. It deletes nothing when it cannot tell which copy runs, for example for an npm install. `agents status` shows the old versions. On Windows and macOS, nothing is deleted (term-ff81y6).
- **Not in this release:** The cleanup of old Copilot CLI versions on Windows is not started. This release was not tested on Windows or macOS (term-rn1u7r).
- **For contributors: the repository uses basicly v0.81.2** (term-klnur6).

### Commit delta (auto-generated)

- chore(release): bump package version for v0-33-0 (term-rn1u7r) (a7e5f8f)
- chore(basicly): install the current basicly release (term-klnur6) (69e7918)
- docs(agents): say which copilot folder names count as versions (term-ff81y6) (53dab56)
- fix(agents): keep a copilot copy with a date in its name (term-ff81y6) (ca9219f)
- fix(agents): keep copies that a user made of a copilot version (term-ff81y6) (9f6520d)
- fix(agents): check the running copilot again before each delete (term-ff81y6) (190984f)
- feat(agents): delete the old versions of copilot cli on linux (term-ff81y6) (27650a7)

## v0.32.1 - 2026-12-24

Delta: v0.32.0..v0.32.1

### Highlights

- **This release brings everything in v0.32.0 to users.** The install test of v0.32.0 failed, so v0.32.0 was not published. The main change: on WSL, Linux and macOS, setup, `install.sh`, the `agents` command and `terminal update` compare the sha256 of an installer with the published one before they run it. The section v0.32.0 holds the details (term-ob6lo5).
- **The checksum check uses only the checksum of the named file (WSL, Linux and macOS).** Text in release notes or in the label of a file can no longer supply it. GitHub sometimes sends its answer on one line. The check of v0.32.0 then took the checksum of another file and refused a correct installer. It is not proven that this stopped the install test of v0.32.0 (term-ob6lo5).
- **A refused installer shows why.** The message now holds the address that setup read. When the checksums differ, it also holds the published checksum and the checksum of the downloaded file (term-ob6lo5).
- **Not in this release:** Windows still runs its installers without this check. This release was not tested on macOS or Windows (term-ob6lo5).

### Commit delta (auto-generated)

- test(setup): send a complete release answer from the fake servers (term-ob6lo5) (620300c)
- docs(release): describe the stricter checksum check (term-ob6lo5) (31986a5)
- fix(setup): read only the checksum field of the named asset (term-ob6lo5) (f48d31d)
- docs(release): name the checksum repair in the v0-32-1 notes (term-ob6lo5) (d285b00)
- fix(setup): take the checksum only from the entry of the named file (term-ob6lo5) (4630c6d)
- docs(release): update changelog for v0-32-1 (term-ob6lo5) (2b38c1a)
- chore(release): bump package version for v0-32-1 (term-ob6lo5) (515cad3)
- fix(setup): read the installer checksum from a one-line api answer (term-ob6lo5) (0ded339)

## v0.32.0 - 2026-12-24

Delta: v0.31.1..v0.32.0

This version was not published, because its install test failed. Its content reaches users with v0.32.1.

### Highlights

- **Setup checks each installer before it runs it (WSL, Linux and macOS).** Setup, `install.sh` and the `agents` command piped the install scripts of uv, Claude Code, Codex, Copilot CLI and starship into a shell unread. They now download a file, compare its sha256 with the published one, and run it only when both are equal. A missing or wrong checksum stops that step, and setup names it as failed. The checksum comes from the vendor, so it does not protect against a vendor host that an attacker controls (term-oiz0i4).
- **`terminal update` checks `install.sh` before it runs it (WSL, Linux and macOS).** The command compares the sha256 of the file with the one that GitHub publishes for the release. A missing or wrong checksum stops that step, and the summary names it as failed. The check starts with the first update after this release, because the update to this release still runs the old command (term-kcnug9).
- **Copilot CLI goes into `~/.local/bin` for root too.** The old installer put it into a system folder for root (term-oiz0i4).
- **The Claude Code download is larger on a host that has `zstd`.** It is 326 MB, not 131 MB, on x64 (term-oiz0i4).
- **Not in this release:** Windows still runs its installers without this check. This release was not tested on macOS or Windows (term-zlrq9q).
- **For contributors: the repository uses basicly v0.81.1** (term-m0udln).

### Commit delta (auto-generated)

- chore(release): bump package version for v0-32-0 (term-zlrq9q) (050ffc4)
- docs(contributing): name the installed basicly release (term-m0udln) (f4b09a2)
- chore(basicly): install the current basicly release (term-m0udln) (d2db3c0)
- feat(setup): check the release installer in terminal update (term-kcnug9) (2a1b11c)
- fix(setup): stop the agents command on ctrl-c again (term-oiz0i4) (401bb1a)
- fix(setup): clean up a stopped download and keep the sudo guard (term-oiz0i4) (127b023)
- feat(setup): check each linux installer before it runs (term-oiz0i4) (366dfe0)

## v0.31.1 - 2026-12-22

Delta: v0.31.0..v0.31.1

### Highlights

- **The Claude Code status line leaves no git lock behind.** The status line ran `git status` in a way that takes the git index lock. When git was killed at that moment, an empty `.git/index.lock` stayed, and `git pull` and `git commit` failed until you deleted it. The status line now reads without the lock. This needs git 2.15 or newer (term-rv9ucy.72811).
- **This release was not tested on Windows or macOS.** The status line changes there too (term-rv9ucy.72811).

### Commit delta (auto-generated)

- chore(release): bump package version for v0-31-1 (term-rv9ucy.72811) (51d2f0c)
- fix(statusline): read git status without the index lock (term-rv9ucy.72811) (0efeaf5)
- chore(basicly): install the released kit v0-79-0 (term-ngoo3c) (7869b80)

## v0.31.0 - 2026-12-17

Delta: v0.30.1..v0.31.0

### Highlights

- **Old versions of the coding agents no longer stay on the disk (Linux and WSL).** After `agents update`, `agents install`, `terminal update` and setup, only the version in use of Claude Code, Codex and the Codex daemon stays. The command prints each path and its size before it deletes it. It keeps a version that a running process uses, and deletes nothing when it cannot read the version in use. `agents status` shows one line when old versions exist. Windows and macOS: not tested, so nothing is deleted there. A Codex daemon that runs during the cleanup was not tested (term-yh3pfx).
- **Setup tries a slow github.com a second time.** One slow answer made setup skip its GitHub release tools, on Linux, in WSL and on Windows. Setup now tries the check and the release lookup once more after a timeout. When no host answers, each check ends after at most 15 s. Setup then names the host and goes on (term-lmwjgm).
- **Setup does not overwrite a Claude Code settings file that changes during the run.** When another program changes `~/.claude/settings.json` while setup works on it, setup warns and leaves the file as it is. Run setup again to add the missing keys. In WSL, setup also leaves the settings alone when it cannot copy `statusline.sh`. A settings file that is nested too deep no longer stops setup (term-qeuu8k).
- **This release was not tested on Windows or macOS.** The second try for a slow github.com and the safer Claude Code settings step also change the Windows installer (term-yh3pfx).

### Commit delta (auto-generated)

- chore(release): bump package version for v0-31-0 (term-yh3pfx) (d0e6a6d)
- ci(e2e): choose the platforms of a start by hand (term-13k3ic) (5b0fab1)
- feat(agents): name each old version before its delete (term-yh3pfx) (5ccf92f)
- fix(agents): limit the cleanup to linux and stop when the selection changes (term-yh3pfx) (637f71c)
- feat(agents): delete the old versions of the coding agents (term-yh3pfx) (e625a65)
- chore(settings): use the default cache time of the client (term-kw10sa) (dd90a8e)
- test(setup): cover both windows install paths of the second try (term-lmwjgm) (9b1b9d6)
- fix(setup): let a slow github check go on to its limit (term-lmwjgm) (c9f9529)
- docs(changelog): add the claude settings entry (term-qeuu8k) (3500799)
- fix(setup): keep the claude settings when a status line step fails (term-qeuu8k) (1520159)
- fix(setup): try a slow github once more before setup gives up (term-lmwjgm) (1e29e3f)

## v0.30.1 - 2026-12-16

Delta: v0.30.0..v0.30.1

### Highlights

- **`terminal-cache-cleanup` frees disk space from old tool caches.** It finds old pip, Playwright, Puppeteer and uv caches, and folders such as `.venv` and `node_modules` under a folder that you name. It deletes nothing by default: first it writes a plan, then `--apply` deletes only the items that you select. It refuses an item that a running program uses. The plan works on every platform, and `--apply` works on Linux and WSL (term-2ip1j2).
- **Setup turns off the Claude Code attribution by default.** Claude Code then adds no co-author line to commits, no line to pull requests and no session link. Setup keeps your own choice when `~/.claude/settings.json` has an `attribution` key or `includeCoAuthoredBy` is `true`. To get the lines back, set `"attribution": {}`. `--skip-claude` skips this step (term-xl4aqd).
- **Setup keeps a linked Claude Code settings file.** In WSL, setup replaced a link at `~/.claude/settings.json` with a plain file. It now writes to the linked file. When it cannot read or write the settings, it warns and goes on. A write that fails halfway leaves the old settings whole (term-3tq0xi).
- **Setup works on a fresh Debian WSL.** Setup on Windows now installs `xz-utils` in the distro, so the Node.js install no longer fails (term-aeouh).
- **Setup on Windows stops when you press Ctrl-C.** It no longer starts the downloads that still wait (term-y6tvri).
- **The setup log names Windows for a Python that is already present.** The line has the same form as the lines for uv and Node.js (term-1ongj6).
- **For contributors: the repository uses basicly v0.74.11.** The commit hook refuses a co-author line that names an AI tool (term-p9q02t).
- **CI tests setup on Linux only.** CI does not test setup on Windows and macOS any more. Setup still runs there (term-d6i1y5).
- **v0.30.0 was never published.** This release has its content (term-d6i1y5).

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-d6i1y5) (f537330)
- ci(release): run the macos and windows jobs only by hand (term-d6i1y5) (32b6bc3)

## v0.30.0 - 2026-12-16

Delta: v0.29.1..v0.30.0

### Highlights

- **This version was tagged but never published.** Install v0.30.1, which has the same content.

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-q84tal) (0c80ce2)
- fix(setup): keep the owner of the claude settings file (term-mjwfaz) (c0786d5)
- fix(setup): replace the claude settings file only with a whole one (term-3tq0xi) (cbd259a)
- fix(setup): keep a linked claude settings file in the status line step (term-3tq0xi) (386381c)
- chore(basicly): install the released kit v0-74-11 (term-p9q02t) (50d762b)
- fix(setup): go on when the claude settings file is not accessible (term-xl4aqd) (9ca2410)
- feat(setup): turn off the claude code attribution by default (term-xl4aqd) (bbb8c86)
- fix(settings): remove the deny rule that refuses harmless git commands (term-t0ynct) (2b9549a)
- docs(release): say how to rerun check 2 after a failure (term-fnwazd) (8e005e2)
- fix(cleanup): normalize an argument before the length cut (term-vwquac) (26741c8)
- fix(cleanup): protect each folder of a path list and keep all when unreadable (term-vwquac) (9fd6792)
- fix(cleanup): see live use in a path list longer than a path (term-vwquac) (55ede17)
- fix(cleanup): skip arguments longer than a path in the live-use check (term-vs57ad) (37449f9)
- docs(release): make check 2 test the release itself (term-yhl3og) (74c7960)
- chore(basicly): install the released kit (term-rv9ucy.61808) (dc020fd)
- fix(cleanup): see live use in a repository nested in the main folder (term-nxgv8s) (732d997)
- fix(cleanup): compare the git folder of each live path with the target (term-nxgv8s) (99dbf31)
- fix(cleanup): see live use in submodule worktrees and refuse network mounts (term-nxgv8s) (f1c4123)
- fix(cleanup): name a release tag in the guide and add the changelog entry (term-2ip1j2) (726027c)
- fix(cleanup): refuse mounts in a target and see live use in submodules (term-2ip1j2) (fed2e7a)
- fix(cleanup): refuse live parents and host drives and a locked uv cache (term-2ip1j2) (15ee1f3)
- fix(cleanup): close the reviewer findings on refusals (term-2ip1j2) (de1f385)
- feat(cleanup): add terminal-cache-cleanup for tool caches (term-2ip1j2) (3dc0305)
- chore(basicly): install the released kit (term-p9q02t) (4d0c5ca)
- chore(basicly): install the released kit (term-p9q02t) (f09fac8)
- chore(basicly): install the released kit (term-p9q02t) (95894f7)
- chore(basicly): install the released kit (term-p9q02t) (1e9e15a)
- chore(basicly): install the released kit (term-p9q02t) (5436609)
- docs(release): link the consumer proof from the releases page (term-6jjaf3) (9eea182)
- docs(release): add the consumer proof of basicly releases (term-6jjaf3) (9fe3c85)
- chore(basicly): install the released kit (term-p9q02t) (ea2af4c)
- chore(basicly): install the released kit (term-p9q02t) (1c00b44)
- chore(basicly): install the released kit (term-p9q02t) (a186725)
- chore(basicly): install the released kit (term-p9q02t) (949451b)
- chore(basicly): install the released kit (term-p9q02t) (0161a79)
- chore(basicly): install the released kit (term-p9q02t) (518580a)
- fix(setup): install xz-utils in the wsl distro (term-aeouh) (8f43571)
- ci(e2e): run the windows wsl install on debian too (term-aeouh) (d9e4951)
- docs(releases): state the e2e and pull request time limits (term-0xf7uw) (9cc1ccc)
- fix(setup): name windows in the present python line (term-1ongj6) (b52e631)
- ci(e2e): check the wsl versions with the wsl-bash shell (term-p4b5z) (0e286c4)
- ci(e2e): read the full setup log in the bare windows job (term-p4b5z) (2f07d2d)
- ci(e2e): keep native stderr from stopping the bare windows job (term-p4b5z) (a75ade8)
- ci(e2e): prove the unattended install on a bare windows host (term-p4b5z) (9dc2905)
- chore(basicly): install the released kit (term-p9q02t) (99a414f)
- chore(basicly): install the released kit (term-p9q02t) (15eb457)
- chore(basicly): install the released kit (term-p9q02t) (f18d997)
- test(setup): type the ctrl-c batch jobs as a list of objects (term-y6tvri) (f773636)
- fix(setup): cancel queued windows downloads when setup stops (term-y6tvri) (007cf10)
- chore(basicly): install the released kit (term-p9q02t) (ed6a295)
- chore(basicly): install the released kit (term-p9q02t) (5de5c53)
- docs(overlay): trim the quirks to keep agents md under its limit (term-t6wy7n) (3f117a9)
- fix(overlay): drop the replace of the removed catalog-authoring id (term-34kr5f) (b4cad8f)

## v0.29.1 - 2026-12-10

Delta: v0.29.0..v0.29.1

### Highlights

- **Setup installs the WSL and Windows tools at the same time.** In an unattended run on a Windows host, setup installs the Windows release tools while it installs the WSL tools. Each phase still reports its own counts and time. The end-to-end install test on Windows with WSL went from 256 s and 293 s to 221 s and 241 s (term-ujqai4).

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-lvoltu) (62cf071)
- fix(setup): keep windows installer output out of the wsl phase (term-ujqai4) (3345c3a)
- fix(setup): wait for the windows side when the wsl side fails (term-ujqai4) (aa7034e)
- perf(setup): run the wsl and windows tool phases at the same time (term-ujqai4) (7e35a1e)

## v0.29.0 - 2026-12-10

Delta: v0.28.0..v0.29.0

### Highlights

- **Setup installs `hyperfine`.** `hyperfine` times a command over many runs and compares commands. Setup installs it from its GitHub release into `~/.local/bin` in WSL and into `%LOCALAPPDATA%\Programs\terminal-tools\bin` on Windows, with the package manager on a Linux host and with Homebrew on macOS. `terminal status` lists it with its version (term-9dlefi).
- **Setup installs `duckdb`.** `duckdb` runs SQL over JSON, CSV and Parquet files. Setup installs it from its GitHub release into `~/.local/bin` on Linux and in WSL, into `%LOCALAPPDATA%\Programs\terminal-tools\bin` on Windows, and with Homebrew on macOS. `terminal status` lists it with its version (term-dpub2h).
- **Setup installs `gh`.** `gh` is the GitHub CLI. Setup installs it from its GitHub release into `~/.local/bin` on Linux and in WSL, into `%LOCALAPPDATA%\Programs\terminal-tools\bin` on Windows, and with Homebrew on macOS. Each download is checked against the sha256 digest that GitHub records. Setup keeps a machine-wide `gh`, for example one in `C:\Program Files`. `terminal status` lists it with its version (term-qugkov).
- **Setup runs faster.** In WSL, on Linux and on Windows, setup downloads up to 8 GitHub release tools at the same time. A fresh install of the 20 release tools took 9.9 s in place of 25.6 s on one measured machine. Each download is still checked against its sha256 digest. In an unattended run on a Windows host, setup updates the coding agents in WSL and on Windows at the same time. The end-to-end install test on Windows with WSL went from 356 s to 256 s and 293 s (term-ia5ed2).
- **For contributors: the repository uses basicly v0.69.0.** The basicly gates in CI and the local hooks run the v0.69.0 wheel (term-91zs10).

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-tqp5gm) (14a1b7a)
- ci(e2e): drop the redundant git curl wget install in the wsl job (term-ia5ed2) (2ba8491)
- perf(setup): update the agents on both sides at the same time (term-ia5ed2) (839ba9a)
- chore(basicly): install the released kit (term-91zs10) (802cdb8)
- perf(setup): download the windows release tools in parallel (term-ia5ed2) (4c03727)
- perf(setup): download the release tools in parallel (term-ia5ed2) (3c97ed3)
- ci(e2e): check that gh runs after setup (term-qugkov) (8067dcc)
- feat(setup): install gh on every side (term-qugkov) (4e1cd30)
- chore(basicly): install the released kit (term-8occ2f) (f1dedd7)
- test(status): use the measured duckdb version text (term-dpub2h) (8fdaa83)
- ci(e2e): check that duckdb runs (term-dpub2h) (a7a9a83)
- feat(setup): install duckdb on every side (term-dpub2h) (ee6fb65)
- ci(e2e): check that hyperfine runs (term-9dlefi) (d7d71ea)
- feat(setup): install hyperfine on every side (term-9dlefi) (459bcf7)
- test(trun): prove a background run outlives a killed caller group (term-83iudt) (72e30bd)

## v0.28.0 - 2026-12-09

Delta: v0.27.2..v0.28.0

### Highlights

- **Setup installs `gitleaks`.** `gitleaks` finds secrets before a commit. Setup installs it from its GitHub release into `~/.local/bin` on Linux and in WSL, into `%LOCALAPPDATA%\Programs\terminal-tools\bin` on Windows, and with Homebrew on macOS. `terminal status` lists it with its version (term-ctoun9).
- **`terminal` and `agents` answer `--version` and `--help`.** `terminal --version` and `agents --version` print the installed setup release, for example `terminal v0.28.0`. `--help` and `-h` print the usage. Both exit with 0 (term-h37kiz).
- **For contributors: the repository uses basicly v0.68.0.** The basicly gates in CI and the local hooks run the v0.68.0 wheel (term-gzw7t9).

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-8nn1ra) (3f657fe)
- chore(basicly): install the released kit (term-gzw7t9) (473dd32)
- ci(e2e): check the installed gitleaks version and not the state (term-ctoun9) (b599dbf)
- test(cli): cover the short help flag and document the version flags (term-h37kiz) (997ac6e)
- chore(basicly): install the released kit (term-ai8zhh) (85fa687)
- feat(cli): answer version and help in terminal and agents (term-h37kiz) (2bb22d1)
- ci(e2e): put the windows tools folder on path for the gitleaks check (term-ctoun9) (5b5ba48)
- docs(readme): keep the readme within the line limit (term-ctoun9) (dc607ae)
- ci(e2e): check that gitleaks runs and shows its version (term-ctoun9) (4bad3ed)
- feat(setup): install gitleaks on every side (term-ctoun9) (b0ab3be)
- chore(tracker): retire the frozen ledger archive (term-gknosl) (834c5d8)
- chore(basicly): install the released kit (term-ai8zhh) (b24c46b)

## v0.27.2 - 2026-12-08

Delta: v0.27.1..v0.27.2

### Highlights

- **`terminal` and `agents` work in Git Bash on Windows.** Setup also writes a small bash script for each in `~/.local/bin` on Windows. It runs the same `terminal.ps1` and `agents.ps1` as pwsh and cmd, so the commands behave the same in every Windows shell (term-onn3aj).
- **The `cli-tools` skill that setup installs has a new rule.** Before a scripted replacement at several places, state the expected count, compare it afterwards and stop on a mismatch. The repository now uses basicly v0.65.0 (term-bl3p4k).

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-8xyvw9) (446e437)
- chore(basicly): install the released kit (term-bl3p4k) (ba3b442)
- chore(basicly): remove the landing section from the basicly config (term-ph4wia) (cc78d90)
- test(setup): give the git bash shim test only its fake commands (term-onn3aj) (6615bdd)
- fix(setup): run terminal and agents from git bash on windows (term-onn3aj) (f217b34)

## v0.27.1 - 2026-12-08

Delta: v0.27.0..v0.27.1

### Highlights

- **`trun` works in Git Bash on Windows.** Setup also installs `trun` without an extension in `~/.local/bin` on Windows, so Git Bash, such as the Claude Code Bash tool, finds it and runs the command with bash. Its logs go to `%LOCALAPPDATA%\terminal\runs`, the same folder as the pwsh runner. pwsh and cmd still run `trun.ps1` and `trun.cmd` (term-dzxg5d).
- **`terminal status` lists `trun` and `img-zoom` on Windows.** The Windows table now shows both, with state `ok` or `missing`, as the WSL table already did (term-wew1if).
- **For contributors: a macOS test no longer fails at random.** The trun test cleanup accepts a refused process-group stop only when the whole group has ended, so the macOS release check is stable (term-2ffwc7).

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-02ldmf) (7a5bf6d)
- fix(trun): install trun for git bash on windows with one runs folder (term-dzxg5d) (eab365c)
- fix(status): list trun and img-zoom in the windows status table (term-wew1if) (8a3d475)
- fix(trun): accept eperm in test cleanup only when no group member lives (term-2ffwc7) (5337101)
- fix(trun): accept eperm in test cleanup only for a finished group (term-2ffwc7) (6951c63)

## v0.27.0 - 2026-12-08

Delta: v0.26.6..v0.27.0

### Highlights

- **New `trun` command runs one command for a coding agent.** `trun -d DESCRIPTION -a SECONDS COMMAND` runs the command in a new shell in the current folder: `bash -c` on Linux, macOS and WSL, and pwsh 7 on Windows. Nothing it changes stays for the next call.
- **Long runs move to the background.** After `async_after` seconds (default 120, from 0 to 3600), `trun` returns the pid and the log path. Stop the whole run with `kill -- -N`, or `taskkill /T /F /PID N` on Windows.
- **Output stays short and nothing is lost.** The first line states the result. `trun` prints at most 400 lines and 12,000 bytes from the head and from the tail, and saves the full output under `XDG_STATE_HOME/terminal/runs` (Windows: `%LOCALAPPDATA%\terminal\runs`).
- **Setup installs `trun` and its Claude Code skill.** `trun` goes to `~/.local/bin` on each side (on Windows as `trun.cmd` and `trun.ps1`, which need pwsh 7), and `terminal status` lists it. `~/.claude/skills/trun/SKILL.md` tells Claude Code to set the Bash tool timeout above `async_after` and to keep `async_after` at most 590.
- **For contributors: the repository runs basicly v0.51.0.** The kit, the CI gate pins and the contributor docs move from v0.50.0 to v0.51.0, and the bundled `cli-tools` skill follows the new pin (term-p9q02t).
- **For contributors: `basicly.toml` declares the lane, gate and runner settings.** The `[worktree]`, `[policy]` and `[runner]` sections now match the other basicly repositories, so lanes fork from `main` and the engine prints no `type_sections` fallback warning (term-xl9oge).

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-3wq9c5) (f7bc713)
- fix(setup): stub the trun deploy in the run-check test (term-ok7dhr) (c18c2b9)
- feat(setup): install trun and its skill and list it in status (term-ok7dhr) (64caf58)
- test(trun): prove the named tree stop ends a grandchild (term-kjbn0u) (318c6a4)
- fix(trun): name the whole-tree stop for a background run (term-kjbn0u) (a17642c)
- fix(trun): send the pwsh output through the pipeline (term-kjbn0u) (e49ba56)
- feat(trun): add the trun command runner in pwsh 7 (term-kjbn0u) (95bd4f9)
- fix(trun): keep logs out of the working folder and run a dash command (term-6lamu4) (9734098)
- feat(trun): cap the printed output by bytes and state the result first (term-6lamu4) (f3fc942)
- feat(trun): add the trun command runner in bash (term-6lamu4) (61c43cb)
- chore(basicly): install the released kit (term-zgybc2) (aa9523b)
- chore(basicly): install the released kit (term-p9q02t) (8cdf7a4)
- chore(basicly): correct the stale ledger fold comment (term-laok68) (39ffd14)
- chore(basicly): install the released kit (term-laok68) (f2009d6)
- chore(basicly): declare the claude context window (term-xl9oge) (5c94183)
- chore(basicly): adopt the kit lane gate and runner settings (term-xl9oge) (11be9f1)
- chore(basicly): install the released kit (term-sho440) (14b2e56)
- chore(basicly): install the released kit (term-p9q02t) (3ad0fea)

## v0.26.6 - 2026-11-27

Delta: v0.26.5..v0.26.6

### Highlights

- **For contributors: a basicly install refreshes the bundled `cli-tools` skill.** When a commit stages `.basicly/state/install.json`, the pre-commit hook writes the skill of the new basicly pin and stages it, so the bundle check in CI stays green with no manual step (term-9h5t1o).
- **For contributors: the repository runs basicly v0.50.0.** The kit, the CI gate pins and the contributor docs move from v0.49.6 to v0.50.0, and the bundled `cli-tools` skill follows the new pin (term-p9q02t).
- **For contributors: a basicly pin that removes a `cli-tools` file stops the commit with the next steps.** Before, the commit hook failed with a Python error. Now it names each removed file and the commands to refresh, stage and commit by hand (term-nn3yn8).

### Commit delta (auto-generated)

- chore(basicly): install the released kit (term-p9q02t) (9c83037)
- fix(hooks): refuse a bundle refresh that removes files inside the commit hook (term-nn3yn8) (d325292)
- build(hooks): refresh the bundled cli-tools skill when a commit stages the basicly pin (term-9h5t1o) (11fdced)

## v0.26.5 - 2026-11-27

Delta: v0.26.4..v0.26.5

### Highlights

- **A failed img-zoom install names the package host.** When uv cannot reach the package index, setup now prints the URL that failed instead of only `exit code 2`, and each request gives up after 10 s and one retry. Before, uv tried each request 4 times (term-14k9h5).
- **For contributors: the local git hooks are light.** A commit runs ruff and the file checks, and a push runs only the `cli-tools` bundle check. pyright, bandit and the whole test suite run in CI on every pull request (term-jvv2ij).

### Commit delta (auto-generated)

- fix(setup): bound the img-zoom install and name the package host that failed (term-14k9h5) (14b9587)
- build(hooks): keep the local hooks light and run the heavy checks in ci (term-jvv2ij) (1896fcd)

## v0.26.4 - 2026-11-27

Delta: v0.26.3..v0.26.4

### Highlights

- **Setup installs the `cli-tools` skill without a download.** The setup package now carries the skill files of the pinned basicly version (v0.49.6), and setup copies them in WSL and on Windows. Before, each basicly pin change downloaded the basicly wheel from GitHub on each side, and setup skipped the skill when WSL could not reach GitHub (term-iwsmvo).
- **`--only report` shows the `cli-tools` skill.** The report prints one line for `~/.claude/skills/cli-tools/SKILL.md` on each side, so you can see whether setup wrote it (term-34owlh).
- **`install.ps1` no longer waits up to 100 s for GitHub before setup starts.** The check for a newer uv release now gives up after 5 s, names github.com in its warning, and the install goes on with the installed uv (term-3888n4).
- **The WezTerm release lookup on Windows gives up after 5 s.** Before, setup waited up to 100 s when GitHub did not answer. The message now names github.com (term-egznkn).
- **For contributors: a local `git push` runs only the tests of the changed files.** The pre-push hook prints which tests it runs and why. CI still runs the whole suite on every pull request (term-1n0zpt).

### Commit delta (auto-generated)

- feat(report): list the cli-tools skill on each side (term-34owlh) (d12f6c2)
- fix(setup): bound the powershell latest release lookup by 5 s (term-egznkn) (9121414)
- fix(install): bound the uv release lookup of the powershell bootstrap by 5 s (term-3888n4) (61668f8)
- test(setup): keep the bundle test off the installed kit references (term-iwsmvo) (485b436)
- feat(setup): bundle the basicly cli-tools skill in the setup package (term-iwsmvo) (f765a69)
- build(hooks): run only the tests of changed files in the local pre-push (term-1n0zpt) (73b481d)

## v0.26.3 - 2026-11-27

Delta: v0.26.2..v0.26.3

### Highlights

- **Setup no longer hangs when WSL cannot reach GitHub.** Before, setup waited up to 60 s for each of the 17 release tools. Now a check of at most 8 s names the host that fails. Setup then skips the GitHub release tools, herdr, starship and the `cli-tools` skill install in WSL, and the other steps run as usual. When Windows reaches GitHub, the message says to run `wsl --shutdown` first. [Windows and WSL setup](docs/windows-wsl-setup.md#wsl-networking-behind-a-vpn) has the next steps (term-djk9n0).
- **The harness is basicly 0.49.6.** Setup installs the basicly `cli-tools` skill from the basicly v0.49.6 wheel, once after this update (term-dfpe1d).

### Commit delta (auto-generated)

- fix(setup): bound the github probe by one deadline and keep presence answers offline (term-djk9n0) (dfd7136)
- fix(setup): name the wsl restart first and probe the release asset host (term-djk9n0) (c0d468d)
- fix(setup): probe github once so a blocked wsl network fails fast (term-djk9n0) (a8a2c61)
- chore(basicly): install the released kit (term-dfpe1d) (dfe84fe)

## v0.26.2 - 2026-11-26

Delta: v0.26.1..v0.26.2

### Highlights

- **The harness is basicly 0.49.5.** Setup installs the basicly `cli-tools` skill from the basicly v0.49.5 wheel, once after this update. Landings in this repository now wait for all three required workflows: quality-gates, basicly-gates and quality-gates-macos (term-p9q02t).
- **A setup run that changes nothing is faster.** Setup reads the latest tool releases from the GitHub redirect and no longer loads each release page. It checks all release tools at once. It checks the WSL system packages and base commands with 2 WSL calls instead of 16, and it reads the 3 agent versions at the same time. img-zoom is now reinstalled when its source changes or when its last install is older than 30 days, not at each terminal release. In a dry run on a Windows host with WSL, setup made 32 calls in 6 s, against 48 calls in 10 s before (term-uuvvl7).

### Commit delta (auto-generated)

- fix(setup): keep the agent prefetch and the bin folder failure-safe (term-uuvvl7) (a9e75b2)
- perf(setup): cut the wsl and network calls of a no-change run (term-uuvvl7) (eaba23c)
- chore(basicly): land on all three required workflows (term-p9q02t) (6c57bc2)
- chore(basicly): install the released kit (term-p9q02t) (5ef786b)

## v0.26.1 - 2026-11-26

Delta: v0.26.0..v0.26.1

### Highlights

- **Setup keeps a wrapper around the Claude Code status line.** `terminal update` replaced a `statusLine` command such as the `orch-statusline-tap` wrapper with the plain `bash ~/.claude/statusline.sh`. Setup now leaves a command that wraps `statusline.sh` as it is. With no wrapper set and `orch-statusline-tap` on `PATH`, it writes the wrapped command, which falls back to the plain script (term-edpbfd).
- **A Windows setup run with nothing to do is about 1 s faster.** Setup no longer starts `code --install-extension` when the Remote - WSL extension is in `%USERPROFILE%\.vscode\extensions`. The 5 s for the basicly cli-tools skill comes back only once after a basicly pin change (term-uuvvl7).

### Commit delta (auto-generated)

- perf(configs): skip an installed vscode wsl extension (term-uuvvl7) (55e0854)
- fix(configs): keep the wrapper around the claude status line (term-edpbfd) (42c46bb)

## v0.26.0 - 2026-11-26

Delta: v0.25.4..v0.26.0

### Highlights

- **The agents command on macOS.** With `--agents`, setup now installs the `agents` command on macOS too, in `~/.local/bin/agents`. It runs with the bash 3.2 that ships with macOS, and shows and updates Claude Code, Codex, the Codex daemon and Copilot CLI as on Linux (term-558myn).
- **The harness is basicly 0.49.4.** Setup installs the basicly `cli-tools` skill from the basicly v0.49.4 wheel. The first setup after this update installs the skill once, then skips it while it is current. The tracker path scan now checks only the queued vault events of this repository (term-16d14b).
- **install.ps1 installs uv in the running PowerShell.** On a machine without uv, `install.ps1` now runs the uv installer in the same PowerShell session, as it already did for a uv update. It no longer starts a second PowerShell with `-ExecutionPolicy Bypass`, which did not change how the installer ran. When the installer fails, or uv is not in `~/.local/bin` after it, setup stops with that reason (term-4gqvp4).
- **terminal status shows the shellcheck version.** shellcheck prints its name on the first line and its version on the second, so the status showed `present` and the state `unknown`. Status now reads the version from the first output line that holds a number, in WSL, on Linux, on macOS and on Windows (term-co890y).

### Commit delta (auto-generated)

- docs(basicly): pin the docs to the released kit (term-p9q02t) (8370047)
- chore(basicly): install the released kit (term-16d14b) (4b08eb1)
- fix(bootstrap): install uv in the running powershell (term-4gqvp4) (e744d5d)
- fix(status): read a version from the first line with a number (term-co890y) (e20a9e4)
- test(agents): check the exec bit only where files have one (term-558myn) (fad75d4)
- feat(agents): run the agents command with the macos system bash (term-558myn) (19762fd)

## v0.25.4 - 2026-11-26

Delta: v0.25.3..v0.25.4

### Highlights

- **The harness is basicly 0.49.3.** Setup installs the basicly `cli-tools` skill from the basicly v0.49.3 wheel. The first setup after this update installs the skill once, then skips it while it is current (term-p9q02t).
- **A setup run on Windows makes fewer `wsl.exe` and PowerShell calls.** Setup checks herdr and starship in WSL in one `wsl.exe` call, and that call also finds out whether herdr is installed. The Codex daemon check reuses the codex version that the agent update has just read, and on Windows it reads the daemon link without PowerShell. Setup asks WSL for the path of each drive once, not once for each configuration file (term-uuvvl7).

### Commit delta (auto-generated)

- perf(setup): batch herdr and starship and reuse the codex and wslpath probes (term-uuvvl7) (31444a0)
- docs(basicly): pin the docs to the released kit (term-p9q02t) (55cceb8)
- chore(basicly): install the released kit (term-p9q02t) (e1776c4)

## v0.25.3 - 2026-11-25

Delta: v0.25.2..v0.25.3

### Highlights

- **WSL setup checks lazygit and uv with the other release tools.** Setup reads the installed and latest lazygit and uv in the same `wsl.exe` call as the 15 release tools, instead of 4 more calls. In WSL, lazygit now updates like the other release tools, without a question before the update. A lazygit copy that is only in `/usr/local/bin` gets a user-local copy in `~/.local/bin`, and setup then reports the two copies. The same holds for a uv that is on the WSL PATH but not in `~/.local/bin` (term-uuvvl7).
- **Setup skips a current img-zoom.** A rerun no longer rebuilds img-zoom in WSL and on Windows each time. Setup keeps a stamp of the img-zoom source and the setup version next to its copy of the source, and installs again only when the stamp differs or `img-zoom` is missing. The dependencies (Pillow, OpenCV) are now refreshed once for each new terminal-setup release, not on every run (term-uuvvl7).
- **Setup on Windows starts PowerShell only to change the user PATH.** Setup reads the user PATH from the registry first, and skips the PowerShell call when the folder is already there. A no-change run on a Windows host starts 4 fewer PowerShell processes (term-uuvvl7).
- **Setup checks a WSL starship and herdr with fewer `wsl.exe` calls.** The release check for starship now also finds a system copy, so 2 probe calls are gone. Setup asks WSL once per run whether herdr is installed, not twice (term-uuvvl7).

### Commit delta (auto-generated)

- fix(setup): count only release lines of the batch jobs (term-uuvvl7) (daeb28e)
- perf(setup): check wsl starship and herdr with fewer calls (term-uuvvl7) (965ea8b)
- perf(setup): read the user path before starting powershell (term-uuvvl7) (a558d0b)
- perf(setup): skip a current img-zoom install (term-uuvvl7) (99178ec)
- perf(setup): check lazygit and uv in the wsl release batch (term-uuvvl7) (ebf61f8)

## v0.25.2 - 2026-11-24

Delta: v0.25.1..v0.25.2

### Highlights

- **A setup run that changes nothing is faster.** Setup checks the WSL release tools in one `wsl.exe` call and looks up their latest releases in parallel, on Windows too. It finds duplicate system copies in one call, and skips the basicly `cli-tools` skill install when the recorded harness version is current. On a Windows host with WSL, a second setup run in a row went from 33 s to 23 s (term-uuvvl7).

### Commit delta (auto-generated)

- docs(release): give the measured setup times in the term-uuvvl7 note (term-uuvvl7) (2299c6e)
- perf(setup): check release tools in one call and skip a current skill (term-uuvvl7) (e1fcbb5)
- chore(deps): upgrade the harness to basicly 0-49-2 (term-p9q02t) (3ecb189)
- chore(deps): upgrade the harness to basicly 0-49-1 (term-6rm91m) (94f6ea1)

## v0.25.1 - 2026-11-21

Delta: v0.25.0..v0.25.1

### Highlights

- **`terminal update` shows only what needs action, and setup skips the run checks when nothing changed.** The status check and the agents step list only rows that are not ok; when everything is current each side prints one line. The setup summary counts tools in the same unit on both sides and lists managed copies by name (term-uuvvl7).

### Commit delta (auto-generated)

- fix(update): show only rows that need action and skip unneeded run checks (term-uuvvl7) (c15039a)

## v0.25.0 - 2026-11-21

Delta: v0.24.2..v0.25.0

### Highlights

- **The Windows install ends with a command that starts WezTerm.** Copy it into Windows Terminal or PowerShell to start WezTerm the first time, then pin it to the taskbar (term-mws2l4).
- **Setup prints one line per phase and writes the detail to a log file.** Each phase (prerequisites, tools, agents and commands, configuration, run checks) ends with one line that counts what is ok, updated and managed; warnings, failures and questions still print as their own lines. A summary per side and the log path follow at the end. In a terminal the current phase shows a live spinner (rich); plain lines are printed when the output is not a terminal or `NO_COLOR` is set. `--verbose` keeps the full output (term-5q0178).
- **Setup has one way to do each task.** `--user-install` (a no-op), `--report` (run setup, then `terminal-setup --only report`) and `--only check` (`--only report` runs the same check first) are removed; each is refused by name with the command to use instead. `--only status` stays for the `terminal status` command and is no longer in the help (term-pxkb6g).
- **`terminal status` rows say what they mean.** Each side prints one heading for its tools and agents. A nightly WezTerm build shows `nightly` instead of an older stable tag. An unknown argument names a newer terminal release and its install command, so a user on an old command learns how to get the new one (term-yjthfr).
- **On a WSL host the test suite also runs with WSL detection forced off**, so a Windows-host fault shows locally before CI (term-9tlb9t).

### Commit delta (auto-generated)

- ci(e2e): check the setup log file instead of the screen output (term-5q0178) (97cc1d8)
- test(platform): run every test with wsl detection forced off on a wsl host (term-9tlb9t) (0536727)
- fix(setup): count continuing failures and accept any wezterm path value (term-5q0178) (536a381)
- chore(release): prepare the v0-25-0 release (term-5q0178) (2802c55)
- refactor(cli): remove the duplicate setup options (term-pxkb6g) (78be062)
- feat(setup): print a copyable command that starts wezterm on windows (term-mws2l4) (8bfccce)
- fix(status): make the status rows say what they mean (term-yjthfr) (fe42122)
- feat(setup): print one line per phase and write the detail to a log file (term-5q0178) (4a4851e)
- chore(deps): upgrade the harness to basicly 0-48-0 (term-v0tg4a) (37b9179)
- build(deps): add rich for the setup progress view (term-5q0178) (c38ba61)

## v0.24.2 - 2026-11-21

Delta: v0.24.1..v0.24.2

### Highlights

- **`terminal update` no longer reruns setup or reinstalls agents that are current.** The Windows status reads the release that setup recorded in `%LOCALAPPDATA%\terminal-setup\releases`, so a tool such as sd, whose binary prints another version than its release tag, shows ok. Setup runs an agent's installer or updater only when that agent is not current. After setup runs, `terminal update` checks again and names what changed, or says that nothing changed; every path ends with a summary line. The agents table shows the Codex daemon under codex (term-vj6sv8).

### Commit delta (auto-generated)

- No user-visible changes.

## v0.24.1 - 2026-11-21

Delta: v0.24.0..v0.24.1

### Highlights

- **The README and the cheat sheet name `terminal status`, `terminal update` and the `agents` command.** A move from a release older than v0.24.0 uses the install command once (term-gb2vn4).
- **`terminal update` checks first and runs only what is not up to date.** It runs the setup install only for a newer setup release or a tool that needs it, and updates only the agents that need it. When everything is current it prints one line and runs no updater. Each step shows its name, its own output and a result line; on Windows, the setup and agents output now reaches the console, and a failed step now exits with code 1. `terminal status` shows progress while it runs, reads the release that setup recorded on Windows too, and shows a machine-wide copy as `managed` instead of `update` (term-wtgqas).

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-p61wg5) (10809f3)
- test(update): read the side name instead of assuming wsl (term-wtgqas) (d0366de)
- fix(update): check first and run only what is not up to date (term-wtgqas) (48ffa48)
- docs(readme): keep the update line within the readme limits (term-gb2vn4) (f592167)
- docs(readme): name the terminal and agents commands for updates (term-gb2vn4) (cbc588c)

## v0.24.0 - 2026-11-21

Delta: v0.23.0..v0.24.0

### Highlights

- **`terminal update` updates every installed tool in one step.** It prints the installed and the target setup release, runs the install script of the latest terminal release, then `agents update`, which also updates the Codex app-server daemon. `--pinned` keeps the installed release. Setup ends with the `terminal status` hint, and names `agents update` when the Codex daemon is older than codex (term-ighf17).
- **The basicly pin follows the installed harness.** Setup reads the basicly version from `.basicly/state/install.json`, and a built package carries it as `terminal_setup/_harness.json`, so the pin and the harness cannot differ. A missing or malformed version stops setup with the file name and the expected form (term-gxn11k).
- **`terminal update` runs on macOS.** bash 3.2 reported an empty argument list as unbound under `set -u`; the script now passes the WSL side as an optional word (term-ighf17).

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-285pte) (7528ca2)
- fix(setup): derive the basicly pin from the installed harness (term-gxn11k) (3b4e24a)
- fix(update): pass the agents side without an empty array on old bash (term-ighf17) (a660ac6)
- test(guard): block network tools in every test unless a stub replaces them (term-ighf17) (570ec89)
- feat(update): add the terminal update command for every installed tool (term-ighf17) (017959f)

## v0.23.0 - 2026-11-21

Delta: v0.22.0..v0.23.0

### Highlights

- **`terminal status` shows which tools need an update.** Setup installs the `terminal` command on every run. `terminal status` prints a table for WSL and for Windows with each tool, its installed version, its latest release and a state: `ok`, `update`, `missing` or `unknown`. It also prints the `agents status` table when the agents command is installed. `terminal-setup --only status` prints the same tool table (term-jim1nd).
- **Running the install again updates every tool that setup installed.** A plain install now updates each tool that setup put in your user profile to its latest release, and the agents and herdr that are already installed, without `--update`. Machine-wide copies and copies from other installers stay as they are. `--update` now only adds the upgrade of every installed WSL distro package. Setup installs the `agents` command whenever an agent is installed. On Windows, `install.ps1` updates uv with the uv installer before setup starts, never with `uv self update`, which a group policy can block (term-6ltbzq).

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-t9juf1) (288583b)
- fix(setup): update uv in the running powershell without a policy flag (term-6ltbzq) (46f687f)
- feat(setup): update the tools that setup owns on every install (term-6ltbzq) (a2c5bab)
- fix(status): check for another terminal command in wsl by exit code (term-jim1nd) (04f82d3)
- ci(e2e): run terminal status after the consumer install (term-jim1nd) (5e9b619)
- fix(status): pin the terminal command to the ref that setup ran from (term-jim1nd) (e99ffd5)
- feat(status): add the terminal status command for every installed tool (term-jim1nd) (9f02655)

## v0.22.0 - 2026-11-21

Delta: v0.21.2..v0.22.0

### Highlights

- **The `agents` command shows and updates the coding agents.** With `--agents`, setup installs `agents` in WSL and on Linux, and `agents.cmd` with `agents.ps1` on Windows. `agents status` compares each installed version of Claude Code, Codex, the Codex daemon and Copilot CLI with the latest release. `agents update` runs only the updaters that are needed, and `agents uninstall` removes the programs and keeps their configuration. The command does not change an agent that npm or Homebrew installed, and prints the command to use instead (term-595bpm).
- **The `cli-tools` skill comes from basicly v0.47.1.** Setup installs the Claude Code `cli-tools` skill from the basicly v0.47.1 release, and the repository harness is basicly 0.47.1 (term-r3v45w, term-uai89y).
- **Setup upgrades the WSL distro only with `--update`.** When WSL system packages are missing, setup now updates the package lists and installs only those packages. Before, it also ran `apt-get upgrade -y` on every installed package without being asked. With `--update`, setup still upgrades the whole distro (term-x7lq0b).
- **A Windows `agents` run prints each heading and the done line once.** Before, a run on Windows or from WSL printed the heading of the other side twice and `All done.` twice (term-zba70k).

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-hf99uc) (5089574)
- ci(quality): run the macos tests in their own workflow (term-6t8vys) (21429ae)
- ci(release): run the fresh install test inside the release workflow (term-6t8vys) (a45b0e9)
- fix(agents): print each side heading and the done line once (term-zba70k) (fd4e0e3)
- chore(deps): upgrade the harness and the cli-tools pin to basicly 0-47-1 (term-uai89y) (e7dc7b1)
- docs(agents): note that a restricted policy needs powershell 7 (term-595bpm) (2fdde98)
- ci(e2e): run agents status after the consumer install (term-595bpm) (4c28ed8)
- feat(agents): add the agents command to show and update coding agents (term-595bpm) (79e2206)
- chore(tracker): move terminal into the backlog vault (term-r3v45w) (0d494b0)
- chore(tracker): record the basicly 0-47-0 upgrade landing (term-r3v45w) (39c1043)
- chore(deps): upgrade the harness and the cli-tools pin to basicly 0-47-0 (term-r3v45w) (0c5fd28)
- chore(tracker): sync tracker state for the harness loop (term-r3v45w) (463faba)
- chore(tracker): file and claim the basicly 0-47-0 upgrade record (term-r3v45w) (5354e2e)
- chore(tracker): close the basicly 0-47-0 consumer proof record (term-njd64j) (0ec6632)
- chore(tracker): file and claim the basicly 0-47-0 consumer proof record (term-njd64j) (5b06ae5)
- chore(tracker): record the install speed landing (term-x7lq0b) (d9da609)
- fix(setup): upgrade the wsl distro only with update and quiet the wezterm download (term-x7lq0b) (e9ceee9)
- chore(tracker): sync tracker state for the harness loop (term-x7lq0b) (e5838a4)
- chore(tracker): file and claim the install speed record (term-x7lq0b) (11aa54d)
- chore(tracker): record the v0-21-2 release (term-ahizq0) (b36b91e)

## v0.21.2 - 2026-11-19

Delta: v0.21.1..v0.21.2

### Highlights

- **Setup works on a bare Ubuntu or Debian.** Setup installs gpg, xz and libatomic with the shell tools, so the WezTerm and Node.js steps no longer fail on a machine without them. On Debian 12, delta comes from its release because apt has no package. A failed step in unattended mode names the last lines of its error output (term-dxusgy).
- **`Setup complete.` means every tool runs.** After the installs, setup runs each tool's version command and counts a tool that is missing or does not start as a failed step (term-dxusgy).
- **Setup finds Codex on Windows.** Setup now looks in `%LOCALAPPDATA%\Programs\OpenAI\Codex\bin`, where the Codex installer puts it, so a re-run no longer installs Codex again and the report no longer calls it missing (term-dxusgy).

### Commit delta (auto-generated)

- chore(release): bump package version for v0-21-2 (term-ahizq0) (e2c694c)
- fix(tests): run the posix probe tests only on posix hosts (term-14v4ep) (c2c900d)
- chore(tracker): record closed records (term-dxusgy) (0158ad1)
- fix(setup): find codex on windows and name a present node (term-dxusgy) (4d29f86)
- fix(setup): install libatomic and check that each tool runs (term-dxusgy) (cdc6137)
- fix(setup): install gpg and xz on bare linux and show step errors (term-dxusgy) (3e9964b)
- chore(tracker): record the v0-21-1 release (term-kc9nbf) (5578f99)
- fix(ci): install the documented wget prerequisite in the container job (term-3osnol) (9edcc2d)
- ci(e2e): prove the bare linux install in fresh containers (term-3osnol) (03a5872)

## v0.21.1 - 2026-11-19

Delta: v0.21.0..v0.21.1

### Highlights

- **The `cli-tools` skill comes from basicly v0.46.6.** Setup installs the Claude Code `cli-tools` skill from the basicly v0.46.6 release, and the repository harness runs basicly 0.46.6 (term-vx2g0e).

### Commit delta (auto-generated)

- chore(release): bump package version for v0-21-1 (term-kc9nbf) (d880152)
- chore(tracker): defer the bare-machine test and file the container install record (term-3osnol) (1fa51b8)
- chore(tracker): record review and owner test steps (term-p4b5z) (f55e55d)
- chore(tracker): record closed records (term-tc8jca) (bb97ac3)
- fix(tests): keep hook git variables out of test git runs (term-tc8jca) (6711dfe)
- build(hooks): run the test suite before every push (term-md6pgh) (2932c36)
- fix(basicly): move the cli-tools skill pin to the installed harness (term-vx2g0e) (5e316e1)
- chore(basicly): install basicly kit with ci migration (term-vx2g0e) (d64c33b)
- chore(tracker): record verified release publication (term-1xzen9) (c23d32e)

## v0.21.0 - 2026-11-14

Delta: v0.20.3..v0.21.0

### Highlights

- **Keep your own terminal preferences.** Setup preserves `wezterm-local.lua` and `starship.local.toml` across installation and updates, applying your values after the shared defaults.
- **Faster prompts on Windows and WSL.** Starship uses native Git status and detects Windows Starship for Windows-drive checkouts inside WSL. Ubuntu initializes shell completions once while retaining their security checks.
- **Optional navy colors inspired by Tokyo Night.** The local preset provides readable text and softer application-painted backgrounds. Shared renderer, refresh-rate and Kitty graphics workarounds remain unchanged.

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-1xzen9) (ca908c1)
- docs(terminal): record prompt and local palette validation (term-3f1acg) (8a0d9fa)
- fix(terminal): speed prompts and preserve local preferences (term-xxy82r.1, term-xxy82r.2, term-xxy82r.3) (8c946ed)
- chore(tracker): record the session handover (term-iej94y) (f3aa199)

## v0.20.3 - 2026-11-11

Delta: v0.20.2..v0.20.3

### Highlights

- **Setup names the Ubuntu release your WSL distro runs.** WSL keeps a distro's name after an in-place upgrade, so a distro named `Ubuntu-24.04` can run Ubuntu 26.04. The check now prints both, for example: the default WSL distro 'Ubuntu-24.04' runs Ubuntu 26.04.1 LTS (term-fym1vm).

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-fym1vm) (9cee8bb)
- chore(tracker): close the wsl release name record (term-fym1vm) (a020a0e)
- fix(setup): name the release the wsl distro runs (term-fym1vm) (9fcc0a9)

## v0.20.2 - 2026-11-11

Delta: v0.20.1..v0.20.2

### Highlights

- **A PowerShell run also updates the WezTerm config in WSL.** When WSL has its own WezTerm or a `~/.config/wezterm/wezterm.lua`, setup now copies the new Windows config there. Before, that file kept the old colors until you also ran setup inside WSL (term-xre3ty).
- **Fresh Linux and WSL installs get an ast-grep that starts.** ast-grep 0.51.2 added a musl build that cannot start on glibc systems. Setup installed it, so `ast-grep` failed and the install report stopped with an error. Setup now starts each downloaded tool and uses the next release file when one cannot start. If you installed or updated on 2026-11-11 and `ast-grep` fails with "No such file or directory", run setup again (term-y8cmv4).

### Commit delta (auto-generated)

- chore(tracker): close the release asset fallback record (term-y8cmv4) (4077235)
- fix(setup): fall back to a release asset that starts (term-y8cmv4) (35ddc0c)
- docs(release): update changelog for v0-20-2 (term-xre3ty) (82193ca)
- chore(release): bump package version for next release (term-xre3ty) (8cadf44)
- chore(tracker): close the wsl wezterm config record (term-xre3ty) (bd84430)
- fix(setup): refresh the wsl wezterm config from a windows run (term-xre3ty) (fa41b42)

## v0.20.1 - 2026-11-11

Delta: v0.20.0..v0.20.1

### Highlights

- **Codex prompt text is readable in WezTerm.** Before, some machines showed the Codex prompt as white text on a near-white light blue box. WezTerm bright black is now `#516077`, so light text on that box has 4.5:1 contrast and gray hint text stays visible at 2.7:1. Tests now check the contrast of each palette color on Windows, Linux and macOS (term-iej94y).
- **The `cli-tools` skill comes from basicly v0.44.1.** Setup installs the Claude Code `cli-tools` skill from the basicly v0.44.1 release (term-fqkule).

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-iej94y) (0a58748)
- chore(tracker): close the wezterm bright black record (term-iej94y) (2c78842)
- fix(wezterm): keep prompt boxes and gray hints readable (term-iej94y) (55783c1)
- chore(tracker): close the basicly upgrade record (term-fqkule) (4044946)
- feat(kit): upgrade basicly to the current release (term-fqkule) (4d498a1)
- chore(tracker): record the decision not to post upstream (term-3ntji0) (c754125)
- chore(tracker): link the related herdr and codex issues (term-3ntji0) (1ba98ea)
- chore(tracker): close the herdr codex restore bug as upstream (term-3ntji0) (e5e27f1)
- chore(tracker): link the upstream herdr issue (term-3ntji0) (fc8871d)
- chore(tracker): record the proven codex daemon cause (term-3ntji0) (d09656b)
- chore(tracker): record the codex daemon cause (term-3ntji0) (deace50)
- chore(tracker): record the codex pane session results (term-3ntji0) (9a4085f)
- chore(tracker): record the second machine checks (term-3ntji0) (83e4626)
- chore(tracker): file the herdr codex restore bug (term-3ntji0) (b845ade)
- fix(wezterm): darken reply backgrounds for readable contrast (term-ymr5se) (c95bccf)
- chore(tracker): close the wezterm new tab button record (term-nuzi5i) (c33bdd6)
- chore(tracker): close the release and record the session handover (term-fqdvf6) (0f6285c)
- chore(tracker): record terminal stability acceptance (term-8a8h02) (3e009c3)
- fix(wezterm): use native tab title formatting (term-8a8h02) (8fda75c)
- fix(starship): skip per-prompt diff metrics (term-n2htwr) (f1d29ec)

## v0.20.0 - 2026-10-29

Delta: v0.19.1..v0.20.0

### Highlights

- **The WezTerm `+` button opens a WSL tab on Windows.** It opens a WSL tab in your home folder, the same as Ctrl+Shift+T. Before, it failed with a WSL `chdir` error when the active WSL pane reported its folder as `//wsl.localhost/...`. The status bar now shows the folder name also when the path ends with a slash (term-nuzi5i).
- **The `cli-tools` skill comes from basicly v0.32.0.** Setup installs the Claude Code `cli-tools` skill from the basicly v0.32.0 release (term-jxrndt).

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-fqdvf6) (3bd001d)
- test(zsh): keep the parent fpath out of the herdr completion probe (term-2e6fb3) (59b1dab)
- feat(kit): upgrade basicly to the current release (term-jxrndt) (a8ba671)
- fix(wezterm): open the wsl home tab from the new tab button on windows (term-nuzi5i) (02c1e31)
- chore(tracker): add the retro to the session handover (term-p4b5z) (a07f3fa)
- chore(tracker): close the session retro record (term-mt5eqv) (8b41283)
- docs(release): run the e2e test before the tag and name the clone run command (term-mt5eqv) (eed2ae4)
- chore(tracker): close the release and record the session handover (term-yu3cgd) (ab974b4)

## v0.19.1 - 2026-10-27

Delta: v0.19.0..v0.19.1

### Highlights

- **A fresh install with `--herdr --agents all` ends with no failed step.** In v0.19.0, herdr refused the Copilot CLI integration on a new machine, because `~/.copilot` did not exist yet. Setup now creates the folder of each agent before it installs the integration (term-0u4brb).
- **The user guide shows how to check Nerd Font icons.** WezTerm draws each icon in one column with its built-in Symbols Nerd Font Mono. Troubleshooting > Nerd Font icons has the check command for bash and PowerShell (term-uy9muk).

### Commit delta (auto-generated)

- docs(install): use the new release tag in the examples (term-yu3cgd) (6a54a3c)
- chore(release): bump package version for next release (term-yu3cgd) (88ed0a7)
- chore(tracker): close the release and the copilot and nerd font records (term-rez6ip) (f8aaf5b)
- test(wezterm): lock nerd font icons to one cell and document the check (term-uy9muk) (6eeb101)
- fix(herdr): create the agent folder before the integration (term-0u4brb) (b046394)
- docs(install): describe the herdr integrations and the report versions (term-rez6ip) (6caf99c)

## v0.19.0 - 2026-10-27

Delta: v0.18.0..v0.19.0

### Highlights

- **Setup links herdr to your coding agents.** With `--herdr` and `--agents`, setup installs the herdr integration for each named agent, so herdr shows whether the agent is working, blocked or idle. The report lists each integration (term-uf9jj5).
- **zsh completes herdr commands with Tab.** The completion file is written once and again only after herdr changes, so a new shell does not slow down (term-yphpem).
- **WezTerm opens your default WSL distro.** Before, WezTerm preferred Ubuntu even when another distro was the default. The launch menu now names the distro (term-kxpm5r).
- **The report shows more.** Each tool in WSL, on Linux and on macOS shows its version. The report warns about Python older than 3.14 and Node.js older than v26. On Windows, characters such as the copyright sign from WSL tools show correctly (term-9ye8ib, term-s2bd4y, term-sxem98).
- **The cheat sheet shows herdr,** with its install command, its tool row and its integrations (term-fvuajc).

### Commit delta (auto-generated)

- docs(install): use the new release tag in the examples (term-rez6ip) (ad98e57)
- chore(release): bump package version for next release (term-rez6ip) (f076e0b)
- chore(tracker): close the herdr integration record (term-uf9jj5) (ae668e4)
- chore(tracker): close the wsl decoding record (term-sxem98) (5ab10ae)
- fix(runner): decode wsl command output as utf-8 (term-sxem98) (fda80b0)
- chore(tracker): record the integration check still open (term-uf9jj5) (f58392e)
- feat(herdr): install the integration for each named agent (term-uf9jj5) (dcb026f)
- chore(tracker): file the single-width nerd font icon request (term-uy9muk) (a776d70)
- chore(tracker): close the fragments record (term-xor5z3) (27b4afd)
- feat(release): fold changelog fragments into the release highlights (term-xor5z3) (b0db873)
- chore(tracker): close the herdr completion record (term-yphpem) (6944fd5)
- feat(zsh): complete herdr commands from a cached file (term-yphpem) (bcaed1c)
- chore(tracker): close the report records (term-s2bd4y) (b83c039)
- fix(report): show versions and warn below the runtime target (term-s2bd4y) (f8430f7)
- chore(tracker): note the wezterm part of the distro check as fixed (term-aeouh) (3d80998)
- chore(tracker): close the wezterm distro and herdr records (term-kxpm5r) (fdb62c4)
- docs(wezterm): name the default distro in the launch menu (term-kxpm5r) (7870114)
- fix(wezterm): open the default wsl distro (term-kxpm5r) (05d937f)
- ci(e2e): install herdr in the consumer install test (term-cupi7f) (8a99363)
- docs(cheat-sheet): show the herdr install command and tool (term-fvuajc) (6689971)
- chore(tracker): close the shipped release (term-pj2cil) (af1122e)
- docs(readme): list the common setup options (term-pj2cil) (3893295)

## v0.18.0 - 2026-10-27

Delta: v0.17.1..v0.18.0

### Highlights

- **Setup can install herdr.** herdr keeps coding agents running in terminals that stay alive after the window closes, and it shows whether each agent is working, blocked or idle. Add `--herdr` to install it in WSL, on Linux and on macOS. Setup does not install it on the Windows host. When herdr is installed, the WezTerm launch menu has a **herdr (WSL)** entry on Windows and a **herdr** entry on Linux and macOS. To show the agent state, run `herdr integration install claude` once for each agent, as the user guide shows (term-ffbqpz).
- **The docs use v0.18.0 in the fixed-release examples** (term-pj2cil).

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-pj2cil) (150f68b)
- chore(tracker): record the session handover (term-vbemoo) (84772fa)
- chore(tracker): close the herdr feature (term-ffbqpz) (c85fd9f)
- feat(setup): add herdr as an opt-in tool (term-ffbqpz) (c36e83c)
- chore(tracker): close the shipped release (term-k6rm0e) (6f46551)

## v0.17.1 - 2026-10-27

Delta: v0.17.0..v0.17.1

### Highlights

- **`--no-sudo` runs no sudo command on a Linux host.** Setup skips zsh, tmux, git, curl and wget and prints the command that installs them. On pacman and dnf, WezTerm installs as the AppImage (term-hfmqvp).
- **The docs say what goes where on each platform.** The README and the docs name the install folders on Windows, WSL, Linux and macOS, the user PATH entries, the WezTerm Start menu entry and the folder of each coding agent (term-dbhru2, term-z0jvce, term-da37zj).

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-k6rm0e) (d5617db)
- chore(tracker): close the validation record cleanup (term-3la8jo) (70783e4)
- docs(validation): delete the old basicly validation records (term-3la8jo) (90b5a34)
- chore(tracker): close the docs alignment (term-da37zj) (97d8eec)
- docs(install): bring the docs up to date with the readme and the code (term-da37zj) (e2cd1df)
- chore(tracker): close the agent docs record (term-z0jvce) (c50cb18)
- docs(install): name where each coding agent installs (term-z0jvce) (9af4d19)
- fix(setup): make no-sudo skip every sudo step on a linux host (term-hfmqvp) (034f33e)
- chore(tracker): confirm and close the session records (term-dbhru2) (3cefa46)
- docs(install): correct where setup installs each tool (term-dbhru2) (d64a47f)
- chore(tracker): close the shipped release (term-vbemoo) (f532f0a)

## v0.17.0 - 2026-10-27

Delta: v0.16.3..v0.17.0

### Highlights

- **Windows setup no longer stops at the "add to the user PATH" step.** The step told every open window that the environment changed and waited up to 5 seconds for each window that did not answer. That message now goes out in the background, and the step skips the user PowerShell profile (term-n9i7ur).
- **The Claude Code status line works in WSL right after a fresh install.** Setup installs jq into `~/.local/bin`, and the WSL status line step now finds it there, so it writes the `statusLine` setting (term-ktjvv2).
- **WezTerm has a Start menu entry.** When setup installs WezTerm for one user from the release zip, it adds WezTerm to the Start menu. At the end, setup prints where WezTerm is installed (term-3ssu8z).
- **The agent harness uses basicly v0.29.0** (term-xxvycv).

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-vbemoo) (563ed75)
- fix(configs): find the local jq when setting the wsl statusline (term-ktjvv2) (da827f8)
- chore(tracker): file the missing statusline report (term-ktjvv2) (be335f3)
- feat(windows): add the user wezterm install to the start menu (term-3ssu8z) (559960c)
- fix(windows): stop the user path step from waiting on the environment broadcast (term-n9i7ur) (35d7d90)
- feat(kit): upgrade basicly to the current release (term-xxvycv) (91a73c1)
- chore(tracker): fold pending writer shards into the trunk log (term-shwsbp) (718ca50)
- chore(tracker): close the shipped track (term-qok9vm) (094765f)

## v0.16.3 - 2026-10-20

Delta: v0.16.2..v0.16.3

### Highlights

- **Full setup installs the shared cli-tools skill without a source build.** It uses the published Basicly v0.26.11 wheel on native hosts and in WSL. The Git source used by v0.16.2 lacks required runtime archives and could fail this step (term-qok9vm).
- **Includes the responsiveness fixes from v0.16.2.** WezTerm keeps native tab titles and Software rendering on Windows and WSL. Starship skips per-prompt line metrics, and zsh initializes fzf once (term-71hhgg, term-w53b6v).

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-qok9vm)
- fix(setup): install shared skills from the published basicly wheel (term-qok9vm)
- chore(tracker): record the claim before provisioning (term-qok9vm) (bb28a9a)
- chore(tracker): close the shipped track (term-kkqcfe) (d1b1439)

## v0.16.2 - 2026-10-20

Delta: v0.16.1..v0.16.2

### Highlights

- **WezTerm uses native tab titles.** Removing the custom Lua formatter avoids repeated conversion of the full configuration on the GUI thread. Windows and WSL retain Software rendering; native Linux and macOS use WezTerm's renderer default. Kitty graphics are disabled to avoid known image-handling crash paths in older builds, so applications using that protocol lose those images (term-71hhgg, term-w53b6v).
- **Starship avoids a diff on every prompt.** Git line metrics are disabled, which avoids invoking content clean filters for those metrics. Branch and status information remain available (term-71hhgg).
- **zsh initializes fzf once.** The configuration reuses the generated integration instead of starting fzf twice, and keeps the fallback for older versions (term-w53b6v).
- **The repository harness and shared skill pin use basicly v0.26.11.** The upgrade keeps Codex shell repair reachable when the hook runtime is missing and documents the recovery commands (term-21t2uw, term-56sb6g).

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-kkqcfe) (85f2220)
- chore(tracker): record the claim before provisioning (term-kkqcfe) (d6ef197)
- chore(tracker): record the upgrade handover (term-56sb6g) (f3ae108)
- chore(tracker): close the shipped track (term-56sb6g) (d3ea6c8)
- chore(harness): upgrade basicly for codex hook recovery (term-56sb6g) (41710ef)
- chore(tracker): sync tracker state for the harness loop (term-56sb6g) (0a5d59f)
- chore(tracker): close the shipped track (term-w53b6v) (29271c6)
- fix(terminal): reduce terminal startup work and avoid known crash paths (term-w53b6v) (c39b6ac)
- chore(tracker): sync tracker state for the harness loop (term-w53b6v) (c7488e2)
- chore(tracker): record the claim before provisioning (term-56sb6g) (70a83fc)
- chore(tracker): record the claim before provisioning (term-w53b6v) (4d6d03d)
- docs(starship): align the prompt example with disabled metrics (term-e54g8k) (cc3c97f)
- chore(tracker): close the shipped track (term-71hhgg) (c793574)
- fix(config): avoid per-prompt diff metrics and custom tab title conversion (term-71hhgg) (3037e46)
- chore(tracker): sync tracker state for the harness loop (term-71hhgg) (d81d3a5)
- chore(tracker): record the claim before provisioning (term-71hhgg) (f7cbf1d)
- chore(harness): update basicly and remove generated codex permissions (term-21t2uw) (1aa5443)
- chore(tracker): fold pending writer shards into the trunk log (term-bzfgkl) (328bbad)
- chore(harness): upgrade basicly patch and validate protected writes (term-bzfgkl) (6bf2067)
- chore(tracker): sync tracker state for the harness loop (term-bzfgkl) (0be2966)
- chore(tracker): record the claim before provisioning (term-bzfgkl) (f4e05f4)
- chore(tracker): fold pending writer shards into the trunk log (term-qe8sm3) (00c435d)
- chore(tracker): close the shipped track (term-qe8sm3) (610d950)
- chore(tracker): fold pending writer shards into the trunk log (term-qe8sm3) (1485961)
- docs(harness): identify sandbox landing refusal (term-qe8sm3) (3d66c8e)
- docs(harness): record upgrade landing findings (term-qe8sm3) (fae9205)
- chore(harness): upgrade basicly and validate live hooks (term-qe8sm3) (40d8204)
- chore(tracker): sync tracker state for the harness loop (term-qe8sm3) (496dec8)
- chore(tracker): sync tracker state for the harness loop (term-qe8sm3) (dbc7956)
- chore(tracker): sync tracker state for the harness loop (term-qe8sm3) (b29230f)
- chore(tracker): fold pending writer shards into the trunk log (term-qe8sm3) (949412a)
- chore(tracker): fold pending writer shards into the trunk log (term-p4b5z) (935be5e)
- chore(tracker): record the terminal session handover (term-p4b5z) (4e3e593)
- chore(tracker): close the patch release and record the handover (term-3tpo8h) (9258e63)
- chore(tracker): close the verified release installer bug (term-87rbae) (8ad99f3)

## v0.16.1 - 2026-10-15

Delta: v0.16.0..v0.16.1

### Highlights

- **Release tools install when the GitHub API is rate-limited.** Setup falls back to the public release asset page for download links and SHA-256 digests. Windows tool installs and the shared WSL/Linux installer keep checksum verification without requiring a GitHub token (term-87rbae).
- **Setup installs basicly v0.23.1** instead of v0.23.0 (term-j6firh).

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-3tpo8h) (6a99a21)
- chore(tracker): record the verified fix and patch release claim (term-3tpo8h) (cb86533)
- fix: install verified release assets when the api is rate limited (term-87rbae) (aa61d66)
- chore(tracker): record the approved bug fix and release claims (term-87rbae) (0893648)
- chore(tracker): close the basicly v0-23-1 record and write the handover (term-j6firh) (ec51fa4)
- build(basicly): update the basicly kit and pins to v0-23-1 (term-j6firh) (a3db6cf)
- chore(tracker): close the v0-16-0 release records (term-lrskq3) (834b2f5)

## v0.16.0 - 2026-10-13

Delta: v0.15.0..v0.16.0

### Highlights

- **`--update` no longer reinstalls a current Python patch.** Setup asks uv for its newest Python 3.14 patch and skips the upgrade when that patch is installed. Before a real upgrade, setup warns that running Python sessions switch interpreter and can fail, so you can restart them (term-ms2jsq).
- **Setup data on Windows follows a redirected `%LOCALAPPDATA%`.** The img-zoom stage, the release state and the PATH backups now use one folder, `%LOCALAPPDATA%\terminal-setup` (term-3hhjrx).
- **Setup installs basicly v0.23.0** instead of v0.20.2 (term-j0l4sb).

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-lrskq3) (04467a7)
- chore(claude): drop the git push ask rule that overrides auto mode (term-m1e1gt) (3019885)
- build(basicly): update the basicly kit and pins to v0-23-0 (term-j0l4sb) (3716175)
- fix(platform): derive the setup data folder from one localappdata rule (term-3hhjrx) (202680e)
- test(readme): gate the readme length and the tool table position (term-4q729o) (410f3d4)
- fix(setup): skip a current python patch and warn before the upgrade (term-ms2jsq) (0583d71)
- chore(tracker): defer the non-ubuntu wsl check (term-aeouh) (8316e4f)
- chore(tracker): file the retro findings (term-p4b5z) (be73b47)
- chore(tracker): write the session handover (term-p4b5z) (6d1b7da)
- chore(tracker): close the v0-15-0 release record (term-8vvg1w) (2800a4a)

## v0.15.0 - 2026-10-13

Delta: v0.14.1..v0.15.0

### Highlights

- **`--update` no longer touches an agent that you did not name.** Before, it updated every Claude Code, Copilot CLI or Codex it found. Now setup installs and updates only the agents in `--agents`, for example `--update --agents claude` (term-xrypvb).
- **Codex installs with its vendor installer, not npm.** Setup runs `chatgpt.com/codex/install.sh` or `install.ps1`, which OpenAI lists first. It needs no Node.js and installs per user. With `--unattended`, setup sets `CODEX_NON_INTERACTIVE=1`, so the installer asks nothing and keeps an existing npm copy (term-xrypvb).
- **Copilot CLI installs with `gh.io/copilot-install` in WSL, Linux and macOS.** GitHub shows that script first on its product page. It installs into `~/.local/bin` and needs no Node.js. On Windows, setup keeps `npm install -g @github/copilot`, because the script only calls winget there (term-xrypvb).
- **Claude Code is unchanged.** It keeps its native installer, which Anthropic marks as recommended (term-xrypvb).

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-8vvg1w) (67e6397)
- chore(tracker): record the agent install record (term-xrypvb) (dbd7da0)
- feat(agents): install each agent with its vendor method and only when named (term-xrypvb) (789c1a6)
- chore(tracker): close the v0-14-1 release record (term-iebd7p) (31d2ce0)

## v0.14.1 - 2026-10-13

Delta: v0.14.0..v0.14.1

### Highlights

- **Setup finds winget copies that never run.** When a machine-wide copy of a tool runs first, a winget copy behind it in your user profile is unused. Setup now asks to uninstall it, and `--winget-versions replace` uninstalls it without asking. It installs no copy of its own in that case (term-owy1he).
- **The report shows more for each Windows tool.** Each line now shows the path, the version, and where the copy came from: `terminal-tools`, `winget`, `machine-wide` or `user profile`. The report also warns about an unused winget copy (term-amp4r4).
- **Windows without winget no longer stops setup.** Setup needs winget only to replace or remove copies that winget installed (term-k5uhi8).
- **Setup installs tmux in WSL.** tmux is now one of the WSL system packages, with zsh and tree (term-myw708).
- **A dry run on Windows without WSL no longer shows a WSL install step that a real run never takes.** Setup stops at the prerequisite check and names `wsl --install` (term-aaakua).

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-iebd7p) (774f36e)
- docs(install): describe the windows and wsl changes for v0-14-1 (term-owy1he) (ebeb720)
- fix(wsl): install tmux with the other wsl system packages (term-myw708) (56107fc)
- fix(setup): let windows without winget pass the package manager check (term-k5uhi8) (b09f74a)
- fix(cli): remove the wsl install branch that never runs (term-aaakua) (9912c38)
- feat(report): show the version and origin of each windows tool (term-amp4r4) (dbd8521)
- fix(windows): find winget copies behind the first copy and offer to remove them (term-owy1he) (c1c4e4c)
- chore(tracker): close the v0-14-0 release record (term-o0zex6) (3996a23)

## v0.14.0 - 2026-10-13

Delta: v0.13.0..v0.14.0

### Highlights

- **The command-line tools now install on the Windows host too.** Run from Windows, setup installs rg, fd, bat, fzf, jq, yq, xh, ast-grep, sd, typos, shellcheck, lazygit, delta, just and starship into `%LOCALAPPDATA%\Programs\terminal-tools\bin`, with one entry in your user PATH. An agent in PowerShell, cmd or Git Bash now has the same tools as in WSL. zsh, tmux, tree, git-lfs and direnv stay WSL-only (term-0741zo).
- **New option `--winget-versions keep|replace`.** For each tool that winget installed in your user profile, setup asks whether to replace it. `replace` installs the setup copy, checks that it runs, uninstalls the winget copy with `--scope user`, and removes its PATH entry after it saves a backup of your user PATH. `keep` and `--unattended` keep the winget copy. Setup never touches a machine-wide copy, because that needs administrator rights (term-0741zo).
- **starship on Windows moves.** A starship that an earlier setup put into `%LOCALAPPDATA%\Programs\starship` moves into `terminal-tools\bin`, and the old folder and its PATH entry go away (term-0741zo).
- **`--update` no longer installs a second WezTerm.** Before, a WezTerm that setup did not install got a second, unused copy beside it. Now setup leaves it and says so (term-d7wbzj).
- **A WSL run names the next step.** At the end of a run inside WSL, setup prints the PowerShell command that sets up the Windows host (term-0741zo).
- **The README is short.** It holds the install commands and the tool table. The details moved to the [User guide](docs/user-guide.md), [What gets installed](docs/what-gets-installed.md) and [Contributing](docs/contributing.md) (term-6k5d2j).

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-o0zex6) (1b5076b)
- docs(windows): describe the native tools and the winget replace option (term-0741zo) (41f43a1)
- feat(windows): install the cli tools natively and replace winget copies on request (term-0741zo) (d3480bb)
- docs(readme): split the readme into a short user page and docs per reader (term-6k5d2j) (5f1a746)
- chore(tracker): close the v0-13-0 release record (term-u1zjaq) (ef0ebfc)

## v0.13.0 - 2026-10-13

Delta: v0.12.7..v0.13.0

### Highlights

- **The install commands changed. They now install the latest release, not `main`.** Use `irm https://github.com/niksavis/terminal/releases/latest/download/install.ps1 | iex` in PowerShell, or `curl -LsSf https://github.com/niksavis/terminal/releases/latest/download/install.sh | sh` in WSL, Linux or macOS. Each release carries its own `install.ps1` and `install.sh`, and that copy installs that release. The old `raw.githubusercontent.com/.../main/...` commands still work, but they install unreleased code (term-28vrff).
- **Node.js, Copilot CLI and Codex now work in a fresh WSL Ubuntu.** Setup installs `libatomic1` with the other WSL system packages. Before, `node` failed with `libatomic.so.1: cannot open shared object file` (term-jfajlp).
- **A Linux host install no longer stops at the first failed package.** Setup runs `apt-get update` once before it installs, and a failed package costs only that package (term-gilsgp).
- **Setup installs xh and WezTerm on a Linux host without a terminal attached.** xh comes from its GitHub release. A `sudo` step runs when `sudo` needs no password (term-fj8x84, term-amacw9).
- **Windows now tells running programs about a PATH change.** The broadcast code did not compile before, so only a new sign-in showed the new PATH (term-7hm595).
- **New docs:** [What gets installed](docs/what-gets-installed.md) lists each tool, its version rule and its source on each platform and shell. [Windows and WSL setup](docs/windows-wsl-setup.md) gives the prerequisites and the WSL steps. Windows needs WSL: without it, setup stops and installs nothing (term-bg4h2a).

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-u1zjaq) (000ba59)
- fix(setup): allow a sudo step when sudo needs no password (term-amacw9) (12dc966)
- fix(setup): install xh from its release instead of a tty script (term-fj8x84) (d1c4c08)
- feat(release): point install commands at the latest release (term-28vrff) (a631f67)
- fix(windows): name the path broadcast type apart from its method (term-7hm595) (b7ca6d2)
- fix(wsl): install libatomic1 so node runs on a fresh distro (term-jfajlp) (3630457)
- fix(setup): refresh apt lists and continue after a failed host package (term-gilsgp) (9938820)
- ci(e2e): keep stderr from stopping the no-wsl check (term-bg4h2a) (5d80788)
- docs(install): correct the machine-wide wezterm and starship row (term-bg4h2a) (e406e0f)
- ci(e2e): add an on-demand end-to-end install workflow (term-bg4h2a) (3f3170f)
- docs(install): document what each platform and shell installs (term-bg4h2a) (fbdad0a)
- chore(tracker): write the session handover (term-p4b5z) (88a55f5)
- chore(tracker): close the v0-12-7 release record (term-f877zc) (02906b5)

## v0.12.7 - 2026-10-08

Delta: v0.12.6..v0.12.7

### Highlights

- **The starship prompt shows the stash symbol again.** Before, in a git repo with a stash, starship printed `Error parsing format string git_status.stashed` and showed no stash symbol. The template now escapes the dollar sign. To get the fix, run setup again, for example with `--only config`. Setup keeps your old file as `~/.config/starship.toml.terminal-setup.bak` (term-zqcxlb).
- **WezTerm installs from its current GitHub repository.** Setup now downloads WezTerm and checks its latest release at `wezterm/wezterm`, not at the old `wez/wezterm` name (term-sgdyv2).

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-f877zc) (6261ee9)
- chore(tracker): close the starship stash record (term-zqcxlb) (2912b65)
- fix(starship): escape the stashed dollar sign (term-zqcxlb) (bb5e634)
- chore(tracker): write the session handover (term-p4b5z) (e4a0de0)
- docs(project-defaults): name the uvx archive entry point (term-u7w4o7) (b9f7c41)
- fix(prerequisites): use the current wezterm repository name (term-sgdyv2) (b3d7d74)
- chore(tracker): write the session handover (term-p4b5z) (53f42c1)
- docs(quirks): name the record id and egg-info probe traps (term-qpc3z0) (cf1a554)
- chore(tracker): write the session handover (term-p4b5z) (b88c1f2)
- docs(quality-gate): check rendered output by rendering it (term-yydt7c) (873ed2d)
- docs(quirks): name the uvx cache and wsl share build and pages cache traps (term-htspi4) (24e70c3)
- chore(tracker): record the v0-12-6 post-release check and handover (term-3tiokv) (e15b01a)
- chore(tracker): close the v0-12-6 release record (term-3tiokv) (d697c65)

## v0.12.6 - 2026-10-07

Delta: v0.12.5..v0.12.6

### Highlights

- **`--update` now updates starship and WezTerm.** In WSL, starship comes from its GitHub release, like the other tools, and `--update` moves it to the latest release. On Windows, a starship or WezTerm in your user profile is checked against the latest release and replaced only when it is older. A running WezTerm does not block the update: setup renames the files in use and removes them on a later run. A machine-wide copy under `C:\Program Files` is left as it is, with one info line (term-atfna).
- **Setup started from PowerShell 7 no longer breaks Windows PowerShell steps.** Before, a `powershell` step that setup or a tool started could not find `Get-FileHash`, so for example `update codex on Windows` failed. Setup now gives those steps the Windows PowerShell module path (term-szpfx3).
- **The uv installer no longer adds a line to `~/.zshrc`.** Before, every `--update` run changed `~/.zshrc`, so setup replaced the `~/.zshrc.terminal-setup.bak` backup each time and could lose an older line of yours in it (term-2r1vlb).

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-3tiokv) (0baedf0)
- chore(tracker): close the starship and wezterm update record (term-atfna) (97ba7c2)
- fix(prerequisites): stop the uv installer from editing shell files (term-2r1vlb) (d2ee0ed)
- fix(cli): give windows powershell children their own module path (term-szpfx3) (f7cc7b1)
- feat(setup): update starship and wezterm with the update option (term-atfna) (f797702)
- chore(tracker): close the v0-12-5 release record (term-apnbv8) (7611664)

## v0.12.5 - 2026-10-07

Delta: v0.12.4..v0.12.5

### Highlights

- **A re-run of setup keeps your changed config files.** When `~/.zshrc`, `~/.tmux.conf`, `~/.config/starship.toml` or `~/.config/micro/settings.json` differs from the template, setup keeps the old file as `<file>.terminal-setup.bak` and names it in the output. Before, a tool installer's line in `~/.zshrc` was lost on the next run. Put your own shell lines in `~/.zshrc.local`, which setup never overwrites. This applies inside WSL, from Windows into WSL, and on a native Linux or macOS host (term-0h6k6d).
- **A native Linux host gets the same `yq` as WSL.** Setup installs `yq` from the mikefarah release into `~/.local/bin`, and no longer installs the apt, pacman or dnf `yq` package. On Debian and Ubuntu that package is a different tool with a different syntax. Homebrew keeps its `yq`, which is the same mikefarah tool (term-j4lf0e).
- **`fd` and `bat` work by these names on native Debian and Ubuntu.** Setup links `~/.local/bin/fd` to `fdfind` and `~/.local/bin/bat` to `batcat`, as it already did in WSL. An existing link or file stays (term-aqebu9).

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-apnbv8) (af57b81)
- fix(prerequisites): give a native linux host the release yq and the fd and bat links (term-j4lf0e) (6c36dab)
- chore(tracker): write the session handover (term-p4b5z) (2467d46)
- fix(configs): keep a changed config file as a backup on redeploy (term-0h6k6d) (1dad787)
- chore(tracker): close the v0-12-2 and v0-12-3 release records (term-aegvkx) (2c88371)
- chore(tracker): close the v0-12-4 release record (term-k0eusd) (a5b7150)

## v0.12.4 - 2026-10-07

Delta: v0.12.3..v0.12.4

### Highlights

- **Setup hints name the release that you installed.** After `uvx --from https://github.com/niksavis/terminal/archive/v0.12.4.zip terminal-setup`, the last line now says `Verify anytime with: uvx --from https://github.com/niksavis/terminal/archive/v0.12.4.zip terminal-setup --only report`. Before, every hint named `main.zip`, so a verify, retry or dry-run command ran other code than the release you installed. An install from `main.zip` keeps `--refresh-package terminal` in its hints. Releases before v0.12.4 still print `main.zip` (term-nt1a9z).

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-k0eusd) (1388009)
- fix(setup): name the archive that setup ran from in every hint (term-nt1a9z) (46ccc4c)

## v0.12.3 - 2026-10-07

Delta: v0.12.2..v0.12.3

### Highlights

- **WezTerm uses the accepted navy palette and readable text defaults.** Windows uses regular Cascadia Mono at 12 pt with readable dim text and grayscale smoothing. Ligatures are disabled and line height is 1.2; existing non-Windows font choices stay unchanged (term-8tt0zd).
- **WezTerm limits rendering work during coding sessions.** Windows and WSL use software rendering, with 30 FPS, 10 animation FPS, no cursor blinking, 10,000 scrollback lines and a three-second status interval. Tab and status callbacks no longer poll foreground processes. Software rendering remains a workaround under evaluation; sustained heavy-load stability has not been established (term-8tt0zd).
- **The current Windows shell launcher fixes are retained.** PowerShell, Git Bash, Command Prompt and the config editor keep their explicit local domain (term-8tt0zd).

### Commit delta (auto-generated)

- fix(wezterm): publish accepted defaults for v0-12-3 (term-8tt0zd) (5174b08)

## v0.12.2 - 2026-10-05

Delta: v0.12.1..v0.12.2

### Highlights

- **AI coding agents get plain `cd`, `cat` and `ls` again.** The zsh config now sets its aliases only in an interactive shell. Before, an agent shell that loads `~/.zshrc` got `cd=z` and `cat=bat`, so `cd` to a missing folder could jump to another folder with no error. Your own terminal keeps every alias (term-dusvn9).
- **The `cli-tools` skill shows the correct yq command to convert JSON to YAML**: `yq -o yaml file.json`. `-P` only pretty-prints and does not change the format. Setup installs the skill from basicly v0.20.2 (term-lonez0).
- **The cheat-sheet page selects a command when you click it**, and shows the copy hint inside the code block (term-a5ah9).
- **Maintainers: the harness moves to basicly v0.20.2.** The deny-list is unchanged (term-lonez0).
- **To pick it up on Windows**, run `$env:TERMINAL_SETUP_ARGS = '--unattended --update'; irm https://raw.githubusercontent.com/niksavis/terminal/main/install.ps1 | iex`.

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-aegvkx) (4148131)
- chore(harness): upgrade basicly to v0-20-2 for the corrected yq reference (term-lonez0) (45f7b08)
- chore(tracker): close the ledger name record as an accepted risk (term-7w72br) (d3b461c)
- fix(zsh): define the aliases only in an interactive shell (term-dusvn9) (ce14cc5)
- chore(tracker): file five setup and ledger defects (term-7w72br) (04c6640)
- chore(tracker): file the session retro findings (term-p4b5z) (2fc3f1a)
- chore(tracker): write the session handover (term-p4b5z) (8160ff4)
- fix(docs): show the copy hint inside the code block (term-a5ah9) (77581db)
- fix(docs): select a command on click instead of writing the clipboard (term-a5ah9) (b185891)
- chore(tracker): record the v0-12-1 post-release check (term-sw46w) (c88ad17)
- chore(tracker): close the v0-12-1 release record (term-sw46w) (fab20f3)

## v0.12.1 - 2026-10-02

Delta: v0.12.0..v0.12.1

### Highlights

- **Setup now installs the `cli-tools` skill from basicly v0.20.1**, the latest release. The skill is the same for you as in v0.12.0: one skill with 25 tool references (term-jxyts).
- **Maintainers: the harness moves to basicly v0.20.1.** It removes a `# noqa` from the projected `skill-creator` scripts that failed this repository's ruff gate, so ruff now checks the projected skills again. The deny-list is unchanged (term-jxyts).
- **To pick it up on Windows**, run `$env:TERMINAL_SETUP_ARGS = '--unattended --update'; irm https://raw.githubusercontent.com/niksavis/terminal/main/install.ps1 | iex`.

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-sw46w) (e45c3f6)
- chore(harness): upgrade basicly to v0-20-1 and lint the projected skills again (term-jxyts) (d01eac0)
- chore(tracker): close the v0-12-0 release record (term-e7yt8) (efd0820)

## v0.12.0 - 2026-10-02

Delta: v0.11.4..v0.12.0

### Highlights

- **One Claude Code skill for the command-line tools.** Setup now installs the basicly `cli-tools` skill from basicly v0.20.0, with one reference file for each of 25 tools. Before, it installed one `tool-<name>` skill for each tool, 28 in WSL and 12 on Windows on the test machine. Now both sides get the same single skill. The skill list stays short, and the agent reads a tool's reference only when it needs it (term-8lass).
- **The next setup run removes the old `tool-<name>` skills** that setup wrote before. A skill that you wrote yourself stays (term-8lass).
- **The cheat-sheet page shows the install commands as copyable blocks.** Before, each code fence showed as broken, empty boxes (term-wq42p).
- **Maintainers: the harness moves to basicly v0.20.0.** The deny-list is unchanged. `python-guidelines` is now part of the `python` skill (term-8lass).
- **To pick it up on Windows**, run `$env:TERMINAL_SETUP_ARGS = '--unattended --update'; irm https://raw.githubusercontent.com/niksavis/terminal/main/install.ps1 | iex`.

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-e7yt8) (6f00e62)
- chore(harness): upgrade basicly to v0-20-0 and install only the cli-tools skill (term-8lass) (a5d9bcf)
- fix(docs): render fenced code blocks on the cheat-sheet page (term-wq42p) (c753002)
- chore(tracker): close the v0-11-4 release record and write the handover (term-nol6i) (e074d79)

## v0.11.4 - 2026-10-02

Delta: v0.11.3..v0.11.4

### Highlights

- **The verification report now shows every tool that setup manages.** On Windows it lists uv, Python and Node.js, and the coding agents Claude Code, Copilot CLI and Codex. Each line has the path, the version and whether the tool is in your user profile or machine-wide. The WSL part lists the three agents too (term-8xjxk).
- **A missing uv, Python or Node.js is a warning. A missing agent is an info line** that names the command to install it, because the agents are optional (term-8xjxk).
- **To check your machine**, run `uvx --refresh-package terminal --from https://github.com/niksavis/terminal/archive/main.zip terminal-setup --only report`.

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-nol6i) (ee5ddfe)
- feat(setup): list runtimes and agents with version and scope in the report (term-8xjxk) (68461be)
- chore(tracker): record the cli-tools reference answer from basicly (term-8lass) (bdd8ba7)
- chore(tracker): close the v0-11-3 release record and write the handover (term-ty3m2) (9c0a93d)

## v0.11.3 - 2026-10-02

Delta: v0.11.2..v0.11.3

### Highlights

- **Every hint in the setup log now names a command that runs as copied.** Before, the last line said `terminal-setup --only report`, which is not on PATH after a `uvx` or bootstrap run. Now the verify, retry, preview and update hints print the full command for the way you started setup (term-4wygj).
- **A missing WSL prerequisite names its fix**, for example `sudo apt-get install -y curl`. Before, the hint said that a re-run adds it, but setup stops first (term-4wygj).
- **The documented commands need no git.** `uvx --from git+…` fails on a Windows host without git. The README, the cheat sheet, the img-zoom skill, every setup hint and the install line on each release page now use the GitHub archive, for example `uvx --refresh-package terminal --from https://github.com/niksavis/terminal/archive/main.zip terminal-setup --only report` (term-elaei, term-8c589).
- **The README CLI options work in any shell.** A table lists the options, with 4 forms that run as copied: PowerShell, sh, uvx and a clone (term-elaei).
- **Windows hints say where to run them.** The apt hint adds a PowerShell form that needs no password (`wsl.exe -d <distro> -u root -- …`), and the shell-change hint names `chsh -s /usr/bin/zsh` (term-elaei).
- **A bootstrap run no longer prints the uv self-update hint**, because `install.ps1` has already updated uv (term-8c589).
- **To pick it up on Windows**, run `$env:TERMINAL_SETUP_ARGS = '--unattended --update'; irm https://raw.githubusercontent.com/niksavis/terminal/main/install.ps1 | iex`.

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-ty3m2) (fd8d547)
- fix(release): show the archive install command and drop the bootstrap uv hint (term-8c589) (ad37ab1)
- fix(docs): make every documented command run without git and in either shell (term-elaei) (344a851)
- fix(setup): name a runnable command in every hint (term-4wygj) (f464ef0)
- chore(tracker): close the v0-11-2 release record and write the handover (term-e0kuj) (bf1353b)

## v0.11.2 - 2026-10-02

Delta: v0.11.1..v0.11.2

### Highlights

- **Fixed: `--update` on Windows no longer fails on the uv step.** Setup runs under `uvx.exe`, and Windows does not let a program replace its own running file, so `uv self update` failed with "being used by another process". Now `install.ps1` runs `uv self update` before it starts setup, when its options hold `--update` and uv is in your user profile (term-immwo).
- **`TERMINAL_SETUP_ARGS` no longer stays set.** `install.ps1` clears the variable after it reads it, so a later `irm | iex` in the same window starts without options (term-immwo).
- **To pick it up on Windows**, run `$env:TERMINAL_SETUP_ARGS = '--unattended --update'; irm https://raw.githubusercontent.com/niksavis/terminal/main/install.ps1 | iex`.

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-e0kuj) (c8fb1ec)
- fix(setup): update windows uv from the bootstrap before uvx runs (term-immwo) (7908dd9)
- chore(tracker): close the v0-11-1 release record and write the handover (term-m2b80) (59ff24a)

## v0.11.1 - 2026-10-02

Delta: v0.11.0..v0.11.1

### Highlights

- **Fixed: on a machine with no Python 3.14, setup now installs it.** In v0.11.0 the Python check found the Python of the setup's own `uvx` environment and reported "present", so a bare machine got no Python. Setup now removes its own environment from PATH before every check (term-eh23e).
- **Fixed: `--update` now moves `python` and `python3` to the new patch.** Before, links from an older uv stayed on the old patch, and only `python3.14` moved (term-eh23e).
- **Managed Windows machines: setup changes only what is in your user profile.** A tool in your user profile is updated with `--update`. This now includes uv on Windows, through `uv self update`. A machine-wide tool, for example from Software Center under `C:\Program Files`, is left as it is. Setup prints one info line, or a warning that tells you to ask IT when the tool is too old. Setup never runs as administrator (term-a18kn).
- **A failed agent update on Windows names the command to run by hand**, for example `codex update` in Windows PowerShell (term-a18kn).
- **The README and the cheat-sheet page work as copied.** The install and update commands need no clone. The README says that only `wsl --install` needs administrator rights. The cheat-sheet page now starts with the install and update commands (term-ifffm).
- **To pick it up**, run `uvx --from git+https://github.com/niksavis/terminal@v0.11.1 terminal-setup --update`.

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-m2b80) (a8c8f62)
- docs: make the readme and the cheat sheet idiot-proof for a bare machine (term-ifffm) (9473bdc)
- chore(tracker): close the windows scope and python detection records (term-a18kn) (68fdf8d)
- feat(setup): update user-scope windows tools and only advise on machine-wide ones (term-a18kn) (2c4f83e)
- chore(tracker): close the v0-11-0 release record and write the handover (term-58xco) (b41f248)

## v0.11.0 - 2026-10-02

Delta: v0.10.2..v0.11.0

### Highlights

- **A bare machine now needs one command.** `install.ps1` (PowerShell) and `install.sh` (WSL, Linux, macOS) install uv user-locally when it is missing, then run the setup with Python 3.14. They build from the GitHub archive, so git is not needed. Windows: `irm https://raw.githubusercontent.com/niksavis/terminal/main/install.ps1 | iex`. WSL: `curl -LsSf https://raw.githubusercontent.com/niksavis/terminal/main/install.sh | sh` (term-om0ot).
- **`--unattended` runs the setup with no questions**, for scripts and coding agents. It answers `no` to every question and keeps the system versions of tools. Commands that it runs get an empty stdin, so they cannot wait for an answer. Run from Windows, the WSL system packages install through `wsl -u root` with no password. Inside WSL, setup uses passwordless sudo or prints the apt command (term-rueup).
- **Python 3.14 is installed when it is missing**, with `uv python install 3.14 --default`, in WSL, natively on Windows and on Linux or macOS. A Python 3.14 or newer that is already there is skipped. `--update` upgrades a uv-managed 3.14 to the latest patch (term-vces1).
- **Node.js 26 is now installed natively on Windows too**, from the official zip into `%LOCALAPPDATA%\Programs\nodejs`, checked against its sha256 and with no admin rights. A Node.js 26 or newer that is already there is skipped, and global npm packages stay when Node.js is updated (term-0obrx).
- **Coding agents on request.** `--agents claude,copilot,codex` (or `all`) installs Claude Code, GitHub Copilot CLI and OpenAI Codex where they are missing, in WSL and on Windows. `--update` runs each present agent's own `update` command (term-c57uk).
- **To pick it up**, run the bootstrap command above, or `uvx --from git+https://github.com/niksavis/terminal@v0.11.0 terminal-setup --update`.

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-58xco) (05a284b)
- fix(setup): warn when an older windows python stays first on path (term-p4b5z) (bb8585a)
- feat(setup): add bootstrap scripts that install uv and run setup (term-om0ot) (66c62fc)
- feat(setup): add opt-in install and update of the coding agents (term-c57uk) (a167d67)
- feat(setup): install node 26 natively on windows without admin (term-0obrx) (c36b663)
- feat(setup): install python 3-14 with uv when it is absent (term-vces1) (d4e70b7)
- feat(setup): add an unattended mode that never prompts (term-rueup) (bf9d1db)
- chore(tracker): write the session handover (term-99z) (8303bb4)
- chore(tracker): close the v0-10-2 release record and write the handover (term-0ti5t) (1548465)

## v0.10.2 - 2026-09-30

Delta: v0.10.1..v0.10.2

### Highlights

- **`--update` no longer fails while a coding agent runs in WSL.** Before, the Node.js step overwrote `~/.local/bin/node` in place, and a running node, for example from a Claude Code session, made it fail with "Text file busy". It now replaces the files so that a running node keeps working (term-ybwi3).
- **`--update` skips Node.js and uv when they are already current.** Before, it downloaded and reinstalled both on every run. When the latest release cannot be read, setup says so and keeps the installed tool (term-ybwi3).
- **To pick it up**, run `uvx --from git+https://github.com/niksavis/terminal@v0.10.2 terminal-setup --update`.

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-0ti5t) (c3c1cb7)
- fix(setup): skip a current node or uv and replace a running node (term-ybwi3) (9bf74d8)
- chore(tracker): record the v0-10-1 post-release check (term-0h528) (baadf59)
- chore(tracker): close the v0-10-1 release record and write the handover (term-0h528) (db3d0b1)

## v0.10.1 - 2026-09-30

Delta: v0.10.0..v0.10.1

### Highlights

- **Setup now installs Claude Code skills from basicly v0.19.2**, the latest release. The 26 skills it installs for you are byte-identical to v0.10.0 (term-hfnm6).
- **Maintainers: the agent deny-list closes a commit gate bypass.** The basicly harness moves from 0.19.1 to 0.19.2. It adds 6 deny rules, which refuse a skip of the commit hooks also when a config option comes before the git subcommand. The allow and ask lists are unchanged. The agent rules also gain four shell traps in the quirks fragment (term-hfnm6, term-peqwn).
- **To pick it up**, run `uvx --from git+https://github.com/niksavis/terminal@v0.10.1 terminal-setup --only config`.

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-0h528) (fc2bc08)
- chore(harness): upgrade basicly to v0-19-2 and repin setup skills (term-hfnm6) (6c8c17d)
- chore(tracker): record the approval for the follow-up release (term-hfnm6) (c99213a)
- chore(tracker): record the approval for the deny-list upgrade (term-hfnm6) (3705c2d)
- chore(tracker): record the basicly fix for the deny-list gap (term-hfnm6) (0fb1506)
- chore(tracker): link the deny-list record to its basicly record (term-hfnm6) (dbc7377)
- docs(overlay): add four shell traps to the quirks fragment (term-peqwn) (c0f9b71)
- chore(tracker): file the session retro records and write the handover (term-peqwn) (38a462f)
- chore(tracker): close the v0-10-0 release record (term-oo1u3) (672cb39)

## v0.10.0 - 2026-09-30

Delta: v0.9.8..v0.10.0

### Highlights

- **Setup accepts any Debian-family WSL distro, not only Ubuntu.** It reads `/etc/os-release` of the default distro and accepts `ubuntu` or `debian` in `ID` or `ID_LIKE`, so Debian, Kali and Pengwin pass. Before, it accepted only a distro whose name contains "Ubuntu". Only Ubuntu is tested so far (term-k0jvf).
- **Setup refuses any other distro before it installs anything.** The message names the distro and its ID, and gives the `wsl --install -d Ubuntu` and `wsl --set-default Ubuntu` commands. The same check now also runs when you start setup inside a WSL guest. Before, a run inside a guest that is not Debian-family could fail partway (term-k0jvf).
- **To pick it up**, run `uvx --from git+https://github.com/niksavis/terminal@v0.10.0 terminal-setup`. On an Ubuntu machine nothing else changes, and `--only config` skips this check.

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-oo1u3) (f383b1f)
- feat(setup): accept any debian family wsl distro by os-release (term-k0jvf) (2e6d5c5)
- chore(tracker): update the session handover (term-99z) (6691fde)
- chore(tracker): close the v0-9-8 release record (term-km8fg) (b5af1a1)

## v0.9.8 - 2026-09-30

Delta: v0.9.7..v0.9.8

### Highlights

- **Setup now installs Claude Code skills from basicly v0.19.1**, the latest release. The 26 skills it installs for you are byte-identical to v0.9.7 (term-vz6vw, term-hjft4).
- **The release binary installer refuses a malformed repository name.** Before, a value such as `jq lang/jq` ended in a Python traceback. Now it names the value, prints the usage and exits with code 2, before any network call (term-cjepe).
- **Maintainers: the basicly harness moves from 0.18.15 to 0.19.1.** The commit gates now name an unstaged ledger as the cause of an unknown record id. The agent rules gain three checks for a claim of absence and for a retired source. A new overlay fragment lists three traps of the agent shell and this machine (term-0x6hd).
- **To pick it up**, run `uvx --from git+https://github.com/niksavis/terminal@v0.9.8 terminal-setup --only config`.

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-km8fg) (815cefd)
- chore(harness): upgrade basicly to v0-19-1 and repin setup skills (term-hjft4) (503dd21)
- chore(tracker): close the records that basicly v0-19-0 shipped (term-vz6vw) (7e39766)
- chore(harness): upgrade basicly to v0-19-0 and repin setup skills (term-vz6vw) (0372894)
- chore(tracker): link the open records to their basicly records (term-55w0h) (c138e6d)
- chore(tracker): write the session handover (term-99z) (30d9be1)
- fix(release-install): refuse a malformed repo argument by name (term-cjepe) (866f2e3)
- docs(overlay): add the environment quirks fragment (term-0x6hd) (3fe2053)
- chore(tracker): close the docs record file retro records and write the handover (term-jgkkd) (1532123)
- docs(readme): show the uvx update and new windows machine commands (term-jgkkd) (1c55893)
- chore(tracker): close the v0-9-7 upgrade record (term-1sg0i) (55cbf25)

## v0.9.7 - 2026-09-25

Delta: v0.9.6..v0.9.7

### Highlights

- **Setup now installs Claude Code skills from basicly v0.18.15**, the latest release. The skills it installs for you are unchanged from v0.9.6 (term-1sg0i).
- **Maintainers: every tool skill in this repository now has a description.** The basicly harness moves from 0.18.14 to 0.18.15. Before, the tool skills projected into `.claude/skills` and `.agents/skills` had no `description` line, so Claude Code could not tell when to use them. Now each one has the same one-line description that setup writes for your personal skills. `basicly catalog lint` now warns that the skill listing is over its token budget; this does not block anything. The repository's permission rules are unchanged (term-1sg0i).
- **To pick it up**, run `uvx --from git+https://github.com/niksavis/terminal@v0.9.7 terminal-setup --only config`.

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-1sg0i) (b6c2bdc)
- chore(harness): upgrade basicly to v0-18-15 and repin setup skills (term-1sg0i) (dab2c69)
- chore(tracker): record the session handover (term-99z) (e243b0b)
- chore(tracker): close the v0-9-4 to v0-9-6 upgrade records (term-jmj2d) (3372dd7)

## v0.9.6 - 2026-09-25

Delta: v0.9.5..v0.9.6

### Highlights

- **Setup now installs Claude Code skills from basicly v0.18.14**, the latest release. The skills are unchanged from v0.9.5 (term-jmj2d).
- **Maintainers: a safer auto-mode trust suggestion.** The basicly harness moves from 0.18.13 to 0.18.14. `basicly permissions-check` now suggests keeping `"$defaults"` and naming each trusted repository, not trusting the whole account, which would mix private and public repositories. The repository's permission rules are unchanged (term-jmj2d).
- **To pick it up**, run `uvx --from git+https://github.com/niksavis/terminal@v0.9.6 terminal-setup --only config`.

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-jmj2d) (99e675f)
- chore(harness): upgrade basicly to v0-18-14 and repin setup skills (term-jmj2d) (366d985)

## v0.9.5 - 2026-09-25

Delta: v0.9.4..v0.9.5

### Highlights

- **Setup now installs Claude Code skills from basicly v0.18.13**, the latest release. The skills are unchanged from v0.9.4 (term-k83wc).
- **Maintainers: fewer permission prompts in this repository.** The basicly harness moves from 0.18.12 to 0.18.13, which adds 22 narrow allow rules to `.claude/settings.json` for read-only git and basicly check commands; these still apply in Claude Code's auto mode. None of the repository's own rules were removed. `basicly permissions-check` now also warns when your personal auto-mode settings trust only one repository (term-k83wc).
- **To pick it up**, run `uvx --from git+https://github.com/niksavis/terminal@v0.9.5 terminal-setup --only config`.

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-k83wc) (d66f788)
- chore(harness): upgrade basicly to v0-18-13 and repin setup skills (term-k83wc) (434f5a6)

## v0.9.4 - 2026-09-25

Delta: v0.9.3..v0.9.4

### Highlights

- **Setup now installs Claude Code skills from basicly v0.18.12**, the latest release. The skills themselves are unchanged from v0.9.3, with a description for every tool skill (term-ekes8).
- **Maintainers: the basicly harness moves from 0.18.10 to 0.18.12.** v0.18.11 was skipped, because its own CI failed on macOS. The tracker's id prefix (`term`) moved from `basicly.toml` to `.basicly/ledger/template.json`, and new records still get `term-` ids (term-ekes8).
- **To pick it up**, run `uvx --from git+https://github.com/niksavis/terminal@v0.9.4 terminal-setup --only config`.

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-ekes8) (0ad1f29)
- chore(harness): upgrade basicly to v0-18-12 and repin setup skills (term-ekes8) (1724bec)

## v0.9.3 - 2026-09-25

Delta: v0.9.2..v0.9.3

### Highlights

- **Fixed: on Windows, Claude Code lost its `tool-curl` skill in v0.9.0.** The fix that stopped counting the Windows built-in `tree.com` as `tree` also stopped counting the `curl.exe` that Windows ships, which is real curl. Setup now ignores only `tree` under the Windows system directory, so `tool-curl` is written again (term-2irs1).
- **To pick it up** on Windows, run `uvx --from git+https://github.com/niksavis/terminal@v0.9.3 terminal-setup --only config`, then start a new Claude Code session.

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-2irs1) (08960cb)
- fix(setup): keep the windows curl skill and skip only the tree impostor (term-2irs1) (63e51a0)

## v0.9.2 - 2026-09-25

Delta: v0.9.1..v0.9.2

### Highlights

- **Fixed: installing WezTerm or starship on Windows could fail after a few runs.** Both looked up their latest release through the GitHub API, which allows 60 requests an hour without a token. They now read the release page's redirect, which has no such limit, and they follow WezTerm's move from `wez/wezterm` to `wezterm/wezterm` (term-l7fym).
- **Maintainers: the local commit hook now runs pyright and bandit**, the same checks CI runs, so a commit that CI would refuse is refused before the push. The changelog generator now writes the `### Commit delta (auto-generated)` heading with the blank line markdownlint requires (term-l7fym).

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-l7fym) (c301732)
- fix(setup): gate pyright and bandit locally and read windows releases without the api (term-l7fym) (a9445b6)
- chore(tracker): close the v0-9-0 and v0-9-1 release records (term-hfntv) (8b8739d)

## v0.9.1 - 2026-09-25

Delta: v0.9.0..v0.9.1

### Highlights

- **Claude Code's tool skills now say when to use them.** Each `tool-*` skill that setup writes into `~/.claude/skills` carries a one-line description, taken from the skill's opening paragraph. For example, `tool-git` now reads "Read the working tree state and history, review diffs, and stage focused changes", where before it was just "git". Agents no longer report the tool skills as unusable. This comes from basicly v0.18.10 (term-gifrh).
- **To pick it up**, run `uvx --from git+https://github.com/niksavis/terminal@v0.9.1 terminal-setup --only config`, then start a new Claude Code session; a running session keeps the old skill list.

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-gifrh) (1a7b941)
- chore(harness): upgrade basicly to v0-18-10 and repin setup skills (term-gifrh) (27edebd)

## v0.9.0 - 2026-09-25

Delta: v0.8.1..v0.9.0

### Highlights

- **A fresh Ubuntu WSL now gets every tool in one run.** Nine tools used to be compiled with `cargo`, which fails on a fresh distro because it has no C compiler. Now fd, bat, ripgrep, xh, ast-grep, sd, just, delta, typos, fzf, jq, yq, shellcheck, git-lfs and direnv come from each project's latest release binary. Each binary is checked against the sha256 digest GitHub records for it. Installs take seconds instead of minutes, and rustup and cargo are no longer installed (term-hfntv).
- **Re-runs tell you what is out of date.** A tool at the latest release is skipped with "is up to date". An older one is left alone with "rerun with --update", and `--update` installs the latest. Checking for a new release no longer uses the GitHub API, so repeated runs do not hit its rate limit; if a download does, set `GITHUB_TOKEN` (term-hfntv).
- **New: one sudo step for the system packages a fresh WSL lacks.** When `zsh`, `tree`, `podman`, `bubblewrap` or `socat` are missing, setup asks once to run `sudo apt-get update && sudo apt-get upgrade -y && sudo apt-get install -y` for exactly those packages. If you decline, if the run cannot prompt, or with `--no-sudo`, it prints the command instead. `podman` lets you run container images; `bubblewrap` and `socat` are what the Claude Code sandbox (`/sandbox`) needs on WSL2. `podman-docker`, which adds a `docker` command backed by podman, is added only when no Docker is installed, because it would replace an existing `docker.io` (term-hfntv).
- **Fixed: on Windows, setup wrote a `tool-tree` skill for the built-in `tree.com`**, which is not GNU tree. Programs under the Windows system directory no longer count as installed tools (term-hfntv).
- **To pick it up**, run the full setup (not `--only config`): `uvx --from git+https://github.com/niksavis/terminal@v0.9.0 terminal-setup`. On a fresh WSL, answer yes to the apt prompt, or run the command it prints.

### Commit delta (auto-generated)

- fix(setup): check release download urls and satisfy pyright and bandit (term-hfntv) (c296b85)
- docs(release): update changelog for v0-9-0 (term-hfntv) (bf59c00)
- chore(release): bump package version for next release (term-hfntv) (fe71b70)
- feat(setup): prepare a fresh wsl without a compiler and in one apt step (term-hfntv) (83630b1)

## v0.8.1 - 2026-09-25

Delta: v0.8.0..v0.8.1

### Highlights

- **Fixed: setup output no longer prints shell scripts that look like warnings.** Each step that runs an inline script used to echo the whole script, so a run from Windows showed lines such as `Claude Code not detected ($HOME/.claude missing)` even when Claude Code was there and the step succeeded. Setup now prints one short line per step, for example `wsl -d Ubuntu-24.04 --exec sh: install the basicly cli-tools skills` or `pwsh -NoProfile: add the starship prompt to the PowerShell profile`. What the steps do, and any message or error they print, is unchanged (term-77zcv).
- **To pick it up**, nothing is needed beyond running setup from this version: `uvx --from git+https://github.com/niksavis/terminal@v0.8.1 terminal-setup`.

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-77zcv) (083db4b)
- fix(setup): print a label for scripted steps instead of the script (term-77zcv) (a5b6be1)
- chore(tracker): record the first real v0-8-0 setup run (term-h88v7) (f7a6239)
- chore(tracker): close the v0-8-0 release record (term-h88v7) (bfb68c6)

## v0.8.0 - 2026-09-25

Delta: v0.7.0..v0.8.0

### Highlights

- **New: Claude Code gets a skill for each command-line tool setup installs.** Setup now writes the basicly `cli-tools` skill and one `tool-<name>` skill per tool it finds (`rg`, `fd`, `jq`, `bat`, `yq` and the rest) into `~/.claude/skills`. An agent in any repository then picks the fast installed tool instead of a slower default, and knows its flags. Run from Windows, setup writes them both in WSL and in `%USERPROFILE%\.claude`, each side with the tools present there; run inside WSL or on Linux or macOS, there. A tool that is not installed gets no skill, and a rerun removes the skill of a tool that is gone while leaving your other skills alone. It needs network access to fetch basicly v0.18.9 with `uv`, is skipped when `~/.claude` is missing, and `--skip-claude` skips it. A failure is reported as a failed step and does not stop the rest of the config deploy (term-h88v7).
- **To pick it up, run the setup again**; `--only config` is enough, because the skills are written during config deploy.
- **Maintainers: the basicly harness moves from 0.18.2 to 0.18.9.** Tracker claims record the holder from git identity, which works on any forge, and identity-guard refuses a commit that adds the git user name anywhere else; the old ledger prose was scrubbed accordingly (term-uqs3o, term-gatuy, term-z8sd4). basicly `skills-user` now refuses a skill name it does not know instead of skipping it. A test fails whenever the basicly version setup installs skills from drifts from the harness version, or when basicly adds a tool skill that setup does not map (term-h88v7).

### Commit delta (auto-generated)

- chore(harness): upgrade basicly to v0-18-9 and repin setup skills (term-h88v7) (633ea5e)
- docs(release): update changelog for v0-8-0 (term-h88v7) (da6f4f2)
- chore(release): bump package version for next release (term-h88v7) (1c32fc8)
- feat(setup): install the basicly cli-tools skills for the tools it finds (term-h88v7) (332c14b)
- docs(overlay): require setup features to cover windows and wsl via clone and uvx (term-n5hj3) (27084c6)
- chore(tracker): close the held fold record (term-z8sd4) (447a61b)
- chore(tracker): redact the git user name from old ledger prose (term-z8sd4) (3613557)
- chore(tracker): fold pending writer shards into the trunk log (term-ftosv) (6240efc)
- chore(harness): upgrade basicly to v0-18-8 (term-z8sd4) (3b32c35)
- chore(tracker): close the v0-18-7 upgrade record (term-gatuy) (e05a4cb)
- chore(harness): upgrade basicly to v0-18-7 (term-gatuy) (c8f00e5)
- chore(tracker): file the v0-18-7 upgrade for next session (term-99z) (846a432)
- chore(tracker): file the approved retro proposals for next session (term-99z) (518712f)
- chore(tracker): record the session handover (term-99z) (bd5173b)
- chore(tracker): close the v0-18-6 upgrade record (term-uqs3o) (a5a8252)
- chore(harness): upgrade basicly to v0-18-6 (term-uqs3o) (fec9781)
- chore(tracker): close the v0-7-0 release record (term-m1ubo) (25aed9a)

## v0.7.0 - 2026-09-24

Delta: v0.6.1..v0.7.0

### Highlights

- **New: `img-zoom`, an image zoom command for coding agents.** Agents read dense images - screenshots, charts, technical drawings - more accurately when they can crop part of the full-resolution original and look at it enlarged. `img-zoom IMAGE X1 Y1 X2 Y2 -o OUT.png` does that and prints the image size and the crop box, so the agent can check its coordinates; `img-zoom --info IMAGE` prints the size first. It works on image files only. Setup installs it with `uv tool install`: run from Windows, both in WSL and natively on Windows, with its folder added to your user PATH; run inside WSL or on Linux or macOS, there. `img-zoom --python` prints a Python that has Pillow and OpenCV, for an agent's own measuring scripts (Pillow only on Windows on ARM, where OpenCV has no build) (term-u1hdq, term-534cp).
- **Claude Code learns that `img-zoom` exists.** Setup writes a skill to `~/.claude/skills/img-zoom/SKILL.md` - in WSL, and in `%USERPROFILE%\.claude` when run from Windows - only where Claude Code is installed and `img-zoom` is present, so the skill never points at a missing command. `--skip-claude` skips it, as it skips the status line (term-u1hdq, term-534cp).
- **`uv tool upgrade` keeps working after `uv cache clean`.** Setup installs `img-zoom` from a copy it keeps in `~/.local/share/terminal-setup` (Windows: `%LOCALAPPDATA%\terminal-setup`), not from uv's cache, which a cache clean removes (term-9bmbl).
- **Fixed: the Claude Code status line was blank on a stock Mac.** macOS ships bash 3.2, and the script used bash 4 features, so it failed without a word. It now runs on bash 3.2 or newer; its output is unchanged everywhere else. The README now documents `STATUSLINE_NERDFONT` and `STATUSLINE_WIDTH` (term-zb5lg).
- **Maintainers: CI now runs the tests on Windows and macOS too**, not only on Ubuntu. The first run is what found the macOS status line bug (term-7yv4e). The basicly harness moves from 0.15.0 to 0.18.2, and ruff no longer requires docstrings, because basicly's no-comments gate forbids them (term-dq7l5, term-np3i3, term-rdfqj).
- **To pick it up, run the full setup** (not `--only config`): `img-zoom` is an install step, and the skill is written only where `img-zoom` is present. On Windows, restart the terminal afterwards so the new PATH entry applies.

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-m1ubo) (3c2f8ad)
- chore(tracker): close the cross-platform ci and macos bash records (term-zb5lg) (d5c429a)
- fix(statusline): run on the old bash that ships with macos (term-zb5lg) (de19a88)
- ci: run the test suite on windows and macos (term-7yv4e) (569ed14)
- chore(tracker): close the stable-copy record (term-9bmbl) (b0bae95)
- fix(agents): install img-zoom from a stable copy (term-9bmbl) (1d6aeac)
- chore(tracker): record the full windows setup run (term-534cp) (d76d89a)
- chore(tracker): close the uvx and windows img-zoom record (term-534cp) (5e26fd4)
- fix(agents): ship img-zoom in the package and install it on windows (term-534cp) (ba322f7)
- chore(tracker): close img-zoom after a real setup run (term-u1hdq) (edfead9)
- chore(tracker): close the v0-18-2 upgrade record (term-np3i3) (d2797a4)
- chore(harness): upgrade basicly to v0-18-2 (term-np3i3) (f3faacc)
- chore(tracker): close the upgrade and gate conflict records (term-rdfqj) (f99107f)
- feat(agents): add img-zoom image crop-and-zoom command (term-u1hdq) (8de6768)
- chore(lint): follow no-comments over ruff pydocstyle (term-rdfqj) (923095a)
- chore(harness): upgrade basicly to v0-18-1 (term-dq7l5) (ade64ce)
- chore(harness): upgrade basicly to v0-15-0 (term-1050f) (9d77586)
- chore(tracker): record the v0-15-0 pre-upgrade findings (term-1050f) (2e40bcf)
- chore(tracker): file the unconditional install advice (term-ip2wz) (596c993)
- chore(tracker): propose the positive-control refinement (term-2vkce) (b8492cc)
- chore(tracker): close the markdownlint blocker (term-fawxo) (d4e0b15)
- chore(harness): upgrade basicly to v0-14-2 (term-fawxo) (539d37b)
- chore(tracker): file the unannounced ci scaffold writes (term-42xuc) (43a9b9e)
- chore(tracker): file the ledger merge-driver gaps (term-n3rzn) (6ccd6d4)
- chore(tracker): correct the wezterm staleness premise (term-31j) (700f997)
- chore(tracker): record the session handover (term-99z) (62f8290)

## v0.6.1 - 2026-09-12

Delta: v0.6.0..v0.6.1

### Highlights

- **A failing tool no longer ends the whole setup.** Installing a tool reaches the network and someone else's release assets, so it fails for reasons unrelated to everything queued behind it - an outage, a renamed asset, an API rate limit. Until now any one of those aborted the run, taking with it every step not yet reached, config deployment included, which needs no network at all. Each tool install is now isolated: the failure is reported with the tool's own error, the run carries on, and the end of the run names every failed step. The exit status is still non-zero, so a script is never told a partial setup succeeded (term-jet6e).
- **Refresh runs no longer rebuild Rust tools that are already current.** `cargo install --force` rebuilds from source whether or not anything changed, spending minutes of compilation to land an identical binary. The version is now checked against crates.io first - which is what cargo would install, and not always a project's newest git tag: `sd`'s latest release is tagged v1.1.0 while only 1.0.0 was ever published, so comparing against tags would rebuild for ever. An unreachable crate or a missing binary still installs (term-jet6e).

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-jet6e) (1f36882)
- fix(install): keep one failing tool from ending the whole setup (term-jet6e) (b2b756c)

## v0.6.0 - 2026-09-12

Delta: v0.5.1..v0.6.0

### Highlights

- **Node.js in WSL/Linux/macOS moves from v24 to v26.** This setup installs Node into WSL but leaves Windows-native Node alone, so the pinned major is what keeps the two sides on one line - and that had lapsed: a machine with Windows on v26.8.2 still got v24 in WSL. v26 is the Current line for another six weeks and becomes Active LTS on 2026-10-28, eight days after v24 drops to maintenance, so the old pin was behind rather than conservatively stable. Pick it up with `terminal-setup --update`, which refreshes Node and the other user-local tools to their latest releases; `--only config` does not touch runtimes (term-uhxvn).
- The README no longer claims the two sides match automatically. Windows-native Node is outside this setup's control, so it now says where to check (`node --version` on each) rather than asserting a match it cannot enforce.

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-uhxvn) (64af247)
- feat(node): track the node line the windows runtime is on (term-uhxvn) (00b4a26)

## v0.5.1 - 2026-09-12

Delta: v0.5.0..v0.5.1

### Highlights

- **The Fable gauge now fades as its reading ages, instead of looking current when it is not.** That figure is a snapshot: it comes from the usage snapshot Claude Code caches, and only `/usage` and `/cost` write that cache - using Fable does not refresh it. A reading from 55 minutes ago therefore looked identical to one from a second ago. It now renders in full colour for ten minutes after a refresh, in the dim colour after that, and disappears once past the cache's own one-hour lifetime. Colour alone carries it, so no duration is added that could be misread as a countdown (term-sinhx).
- **Fixed: the package reported version 0.1.0.** `terminal_setup.__version__` had sat at 0.1.0 through every release since, because the release bumps `pyproject.toml` alone and nothing compared the two. Nothing reads the attribute today, so there is no behaviour change - but it was wrong, and anyone reading it would have believed it (term-4ph26).
- **Maintainers: a release can no longer publish a version nobody bumped.** A new pre-flight compares the tag against `pyproject.toml`, `terminal_setup/__init__.py`, `uv.lock` and the changelog heading, naming every disagreement in one run, and the release workflow runs the same check before publishing - so skipping the pre-flight is harmless rather than silent. Publishing is now also gated on the full `quality-gates` suite passing against the tagged tree: neither gate workflow triggered on tags before, so a published tag inherited its green from `main` having been pushed first. CI also passes `uv sync --locked`, because a bare `uv sync` rewrites a stale lockfile rather than failing on it, masking the drift (term-l0ym3, term-0bl0c).
- Re-apply with `terminal-setup --only config`. No restart is needed on any platform.

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-sinhx) (f859e5b)
- fix(statusline): fade the per-model gauge as its sample ages (term-sinhx) (0ad58c9)
- ci(release): gate publishing on the gates and refuse a stale lockfile (term-0bl0c) (adea098)
- ci(release): refuse a tag that disagrees with the declared version (term-l0ym3) (ac1eb15)
- fix(version): bring the package version attribute into step with pyproject (term-4ph26) (d53e47b)

## v0.5.0 - 2026-09-12

Delta: v0.4.6..v0.5.0

### Highlights

- **The status line now shows both of Claude Code's weekly limits.** Claude bills some models against a weekly window of their own on top of the all-models one - `/usage` calls it "Current week (Fable)" - and the status line only ever rendered the all-models figure. The binding constraint could therefore sit at 83% while the visible gauge read 61%. Both now render side by side under one shared reset, since the two windows are the same week and reset within a microsecond of each other: `wk 61% - fable 83% 4d`. When a model has no window of its own the segment collapses to the all-models gauge alone, so nothing needs changing if that distinction ever goes away (term-4dnxa).
- **That per-model figure is sampled, not live.** Claude Code holds the window in its own rate-limit store but does not put it on the status line's stdin, so it is read from the usage snapshot Claude Code caches in its config file - which only `/usage` and `/cost` refresh. A sample past the one-hour lifetime Claude Code itself gives that cache is dropped rather than shown, so the gauge goes quiet instead of going wrong. Run `/usage` to refresh it (term-4dnxa).
- **The universal (`--no-nerd-font`) build now renders outside a Nerd Font terminal.** Four of its glyphs - the worktree, branch, reset and model markers - are in no Windows console font and appeared as tofu boxes in PowerShell and Git Bash, and the gauge blocks were absent from Consolas and Lucida Console, which blanked the bar outright. Every glyph is now chosen against the cmap of Consolas, Cascadia Mono, Lucida Console and DejaVu Sans Mono, and a test asserts it over the rendered output rather than trusting that a codepoint looks ordinary. The worktree marker turned out to be in none of those fonts, so it was tofu in WezTerm too (term-4dnxa).
- **The gauges resolve to half a cell rather than a whole one**, so 60% no longer looks like 70% and 83% no longer looks like 97%. They are also drawn as one solid block in two colours instead of a solid fill against a dithered trough, whose texture read as a break in the bar (term-4dnxa).
- Re-apply with `terminal-setup --only config`. No restart is needed on any platform: the status line script is executed afresh on every render, so a replaced file takes effect immediately.

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-4dnxa) (486d944)
- feat(statusline): show the per-model weekly limit and repair the glyph set (term-4dnxa) (7a91f39)
- chore(tracker): file the session retro findings and handover (term-99z) (a6d6933)
- chore(tracker): correct the wezterm upgrade scope on term-31j (term-31j) (af1c758)
- chore(tracker): record the migration and close the release record (term-99z) (c9eb38c)
- chore(tracker): cut over from beads to the owned ledger (term-99z) (a6b3f6d)

## v0.4.6 - 2026-09-11

Delta: v0.4.5..v0.4.6

### Highlights

- **Windows: the launch menu now opens Windows shells on Windows.** PowerShell, Git Bash, and Command Prompt had no `domain` on their launcher entries, so WezTerm fell back to `CurrentPaneDomain` — and since the default tab on Windows is the WSL domain, picking one of them started it *inside WSL*. Git Bash died immediately (its Windows path is not in the WSL filesystem namespace); pwsh and cmd limped along through WSL interop with WSL cwd semantics. All three are now pinned to the `local` domain, as is the "open config in notepad" action (term-tqk).
- **Windows: a WSL-only startup command no longer leaks onto the local domain.** `config.default_prog` was set globally, so it applied to the local domain too and `wezterm cli spawn --domain-name local` (with no explicit program) tried to run `zsh -lc …` on the Windows side. The spawn returned a pane id and exit 0 while the shell died at once with "didn't exit cleanly" and the pane reported an empty cwd — a failure that looked like success. The startup args now live only on the WSL domain entry (term-o2u).
- Each launcher entry opens as its own tab, so WSL, PowerShell, and Git Bash can run side by side. The launcher is reachable by right-clicking the `+` button in the tab bar as well as with `Ctrl + Shift + l`; both are now documented in the README and the cheat sheet.
- Internal only, no effect on installed terminals: the packaged basicly harness moved from 0.5.1 to a clean v0.12.1 install. This retires the vendored-engine era — `.scripts/sync-basicly.py` and its tests are gone, CI and the VS Code tasks are pinned to a released tag instead of tracking a branch, and the agent guidance, skills, and git hooks were regenerated from the 0.12.1 catalog (term-99z).
- Re-apply with `terminal-setup --only config`. Restart WezTerm on Windows to pick up the launcher and domain changes; on Linux and macOS there is nothing to re-apply.

### Commit delta (auto-generated)

- chore(basicly): upgrade the harness to v0-12-1 and re-pin the gates (term-99z) (bec2643)
- chore(release): bump package version for next release (term-99z) (7840802)
- chore(basicly): retire the vendoring script and ignore br sidecar files (term-99z) (77ded78)
- chore(beads): record the upstream reply and close the release-page wait (term-99z) (9ce896a)
- chore(beads): record the post-install state of play for pickup (term-99z) (5ede3c4)
- chore(basicly): replace the harness with a clean v0-12-0 install (term-99z) (0e0a97a)
- chore(beads): record the v0-12-0 clean-install runbook from basicly (term-99z) (22c677c)
- chore(beads): record the decision to wait for the basicly release (term-99z) (5be1c92)
- chore(beads): correct the recorded ci failure cause (term-99z) (6f6c5af)
- chore(beads): switch to a clean-install plan and file the broken build task (term-99z) (51bf628)
- chore(beads): record the br-to-new-tracker migration checklist (term-99z) (28e2269)
- chore(beads): record the catalog-lint root cause and close the launcher bug (term-99z) (49d1b9a)
- fix(wezterm): pin windows launcher profiles to the local domain (term-tqk) (b6a5c53)
- chore(beads): track the basicly upgrade and release follow-up (term-99z) (f599f97)
- chore(beads): close the wezterm local domain tracker issue (term-o2u) (35b863a)
- fix(wezterm): scope wsl startup args to the wsl domain (term-o2u) (44767a0)

## v0.4.5 - 2026-07-23

Delta: v0.4.4..v0.4.5

### Highlights

- Internal only, no effect on installed terminals: the packaged basicly harness was restamped from 0.3.0 to 0.5.1 (regenerated `CLAUDE.md` / `AGENTS.md` / copilot-instructions, new secret-scan and protect-generated-commit hooks, refreshed permissions and skills), converging `basicly check` in CI. A follow-up to v0.4.4, which shipped the starship `scan_timeout` fix but landed just before this restamp.
- Also internal: a Windows-portability test fix (bash path narrowed to satisfy pyright), completing the v0.4.4 test work.
- Nothing to re-apply — no change to any deployed terminal config.

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-irs) (b09322f)
- chore(beads): close the harness restamp tracker issue (term-irs) (e3864f7)
- fix(tests): narrow bash path to satisfy pyright (term-h65) (a4d0412)
- chore(basicly): restamp the install for the 0-5-1 harness upgrade (term-irs) (3ea38c0)
- chore(beads): close starship and test-portability issues (term-f0z) (d12ae68)

## v0.4.4 - 2026-07-23

Delta: v0.4.3..v0.4.4

### Highlights

- **No more "Scanning current directory timed out" warnings on shell startup.** Starship's `scan_timeout` was at the 30ms default, which is too low wherever directory scanning is slow — WSL drvfs (`/mnt/c`), large repos, or a cold filesystem cache — so Starship aborted the module-detection scan and printed the warning (seen in WSL and Git Bash). The timeout is now 500ms, letting the scan finish; the fast path is unaffected since the ceiling only bites when a scan is genuinely slow. Mirrors the earlier `command_timeout` fix.
- Internal, no effect on installed terminals: the statusline and runner tests are now portable on Windows (they had assumed Linux tool paths, the WSL `bash` stub, and a non-UTF-8 encoding), and the packaged basicly install was re-stamped for a harness upgrade.
- Re-apply with `terminal-setup --only config`; no WezTerm restart is needed.

### Commit delta (auto-generated)

- fix(tests): make statusline and runner tests portable on windows (term-h65) (bc89c2a)
- chore(release): bump package version for next release (term-f0z) (f7b9095)
- fix(starship): raise scan timeout to stop directory scan warnings (term-f0z) (842befd)
- chore(beads): close restamp tracker issue (term-1r0) (1a0eba1)
- chore(basicly): restamp the install for the harness upgrade (term-1r0) (641428a)

## v0.4.3 - 2026-07-17

Delta: v0.4.2..v0.4.3

### Highlights

- **Refined status-line model icons.** The per-model glyphs now match the models' literary/musical naming: Opus is a music note (an "opus" is a musical work), and Fable gets a book. Haiku (leaf), Sonnet (pencil), and the unknown-model microchip fallback are unchanged. All icons stay in the portable Font Awesome v4 range, so they render on every Nerd Font version.
- Internal housekeeping, no effect on installed terminals: the packaged basicly install was re-stamped for the upstream 0.2.0 harness release.
- Re-apply with `terminal-setup --only config`; no WezTerm restart is needed — Claude Code re-reads the status line on its next render.

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-zpj) (82dcaf0)
- feat(statusline): use music note for opus and add fable book icon (term-6m7) (e2078c5)
- chore(basicly): restamp the install for the harness upgrade (term-8kv) (f113ecb)

## v0.4.2 - 2026-07-17

Delta: v0.4.1..v0.4.2

### Highlights

- **The status line renders on every Nerd Font again.** The per-model icons now use classic Font Awesome v4 glyphs (Opus → star, Sonnet → pencil, Haiku → leaf) instead of Nerd Fonts v3-only codepoints. This fixes WezTerm's "no fonts contain glyphs for these codepoints `\u{ed62}`" notification that appeared when switching the model to Opus on machines whose bundled Nerd Font predates v3 — no font install or WezTerm update required. The default (unknown model) microchip glyph was already portable and is unchanged.
- Internal housekeeping, no effect on installed terminals: the packaged basicly install was refreshed.
- Re-apply with `terminal-setup --only config`; no WezTerm restart is needed — Claude Code re-reads the status line on its next render.

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-trp) (90abe8f)
- fix(statusline): use portable font awesome v4 glyphs for model icons (term-86x) (eaf8c3f)
- chore(basicly): refresh the install at the third release (term-20c) (7e0b396)

## v0.4.1 - 2026-07-16

Delta: v0.4.0..v0.4.1

### Highlights

- **Mouse wheel scrolling is back to WezTerm defaults.** The custom 6-line wheel bindings and alternate-screen scroll speed introduced in v0.3.1 are removed: they showed no benefit in real agentic sessions and risked odd interactions with full-screen apps. The wheel now scrolls the standard 3 lines per tick everywhere.
- README usability: the quick install and config-only commands now lead the page, with a direct link to the latest release for pinned installs, and the keybinding tables match the v0.4.0 scheme (leader `Ctrl+Shift+Space`, jump-to-prompt on `Ctrl+Shift+Up/Down`, tmux pane navigation rows).
- Internal housekeeping, no effect on installed terminals: the packaged basicly harness converged to 0.1.2, the legacy CI workflows were retired in favor of the basicly gates, and the retired hand-rolled commit-message validator was deleted.
- Re-apply with `terminal-setup --only config` and restart WezTerm.

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-mp4) (b176312)
- chore(basicly): restamp the install at the fixed release (term-pak) (a3732f0)
- docs(readme): put quick install first and fix stale keybindings (term-5ng) (a3f7815)
- chore(scripts): remove the retired commit message validator (term-v1v) (da60c82)
- ci(workflows): retire the legacy gates superseded by basicly-gates (term-hg3) (988a0dc)
- chore(basicly): converge the packaged harness to the newest release (term-hg3) (32815b9)
- chore(beads): close the wheel scroll removal (term-1q7) (22eb489)
- chore(wezterm): remove custom mouse wheel scroll speed (term-1q7) (2dee690)
- chore(beads): file the basicly update track (term-hg3) (ac50104)
- chore(beads): close the release track (term-k9e) (100972d)

## v0.4.0 - 2026-07-15

Delta: v0.3.1..v0.4.0

### Highlights

- **Breaking (muscle memory) — the WezTerm leader moved to `Ctrl+Shift+Space`.** Plain `Ctrl+Space` now reaches the tmux prefix from inside WezTerm (previously the leader shadowed it, making tmux bindings unusable). The no-confirmation `Ctrl+Shift+Q` quit binding is gone, vim-tmux-navigator is dropped so `Ctrl+L` works again (shell clear and Claude Code), and tmux pane navigation is prefix + `h/j/k/l` with repeatable resize on the capitals.
- **Jump between prompts in huge scrollback**: the deployed zshrc now emits OSC 133 prompt marks and OSC 7 cwd reports, so `Ctrl+Shift+Up/Down` jumps prompt-to-prompt in WezTerm and tab titles show the working directory for WSL panes again.
- **tmux copy reaches the system clipboard**: copy-mode `y` now uses OSC 52, crossing the WSL boundary to the Windows clipboard without clip.exe.
- Setup correctness fixes: the WSL guest home is resolved as `$HOME` instead of guessed from the Windows profile name (crashed when usernames differed), deployed files always get LF endings (the Windows-native status line was broken by CRLF), starship now installs into the WSL guest when setup runs from Windows, the VS Code fallback writes to a settings path VS Code actually reads, GitHub release lookups fail with a clear message when rate limited, and the Windows PATH update is idempotent and preserves `%VAR%` entries.
- New `--update` flag refreshes user-local tools (and Node) to their latest releases; plain re-runs keep the fast presence check. Failures now print the failing command's stderr instead of a bare traceback.
- Status line hardening: cost math and glyph rendering survive comma-decimal and non-UTF-8 locales, and a malformed `resets_at` no longer aborts the render. The template test suite grew from 127 to 153 tests.
- Internal: the repo adopted the packaged basicly harness (YAML catalog, beads tracker `term-*`, commit gates); no effect on installed terminals.
- Re-apply with `terminal-setup --only config`, restart WezTerm, and reload tmux (prefix + `r`).

### Commit delta (auto-generated)

- chore(release): bump package version for next release (term-k9e) (54fb20f)
- chore(beads): close the packaged basicly adoption (term-7xk) (53ed404)
- chore(beads): close the overlay trim track (term-m3a) (211a400)
- chore(overlay): trim fragment bodies so generated agent files fit the 8000 cap (term-m3a) (15f6130)
- chore(beads): record m3a filing and claim (term-m3a) (7cf0c3c)
- chore(harness): adopt packaged basicly install and migrate the overlay to yaml (term-7xk) (ed0efff)
- chore(beads): close the review remediation epic (2f20a82)
- docs(cheat-sheet): reflect the new keybinding scheme and navigation (971a3e2)
- test(cli): cover report probes and runner matrix and generated scripts (942f3d8)
- feat(cli): add update flag to refresh user-local tools on re-run (ce17bee)
- feat(cli): surface child stderr and clean errors on every exit path (9dbd925)
- docs(prerequisites): state the deliberate checksum omission for shellcheck (1db559f)
- fix(prerequisites): make the windows path update idempotent and lossless (39addd7)
- fix(configs): reject shell metacharacters in wsl terminal cwd (15b3c21)
- fix(cli): probe user-local bin in the host verification report (17ff6b9)
- fix(platform): fall back to a real vscode user settings path (9f40d31)
- fix(prerequisites): validate github release lookups before building urls (a6e7c3a)
- fix(prerequisites): install starship into the wsl guest from windows (057b792)
- chore(starship): raise command timeout for git metrics on large repos (8c1200f)
- fix(statusline): locale-proof number parsing and glyph slicing (30bdf80)
- fix(tmux): guard the tpm bootstrap with an install hint (a39bbe5)
- fix(zshrc): bind ss3 application-mode key variants and prefer micro (8e5edfb)
- feat(shell-integration): osc 7 and 133 marks with jump-to-prompt keys (6b4e65b)
- fix(tmux): copy selections to the system clipboard via osc 52 (9b1522e)
- fix(tmux): vim-style pane navigation without stealing root-table keys (e2f67aa)
- fix(wezterm): move leader off the tmux prefix and drop quit binding (12c326d)
- fix(configs): resolve wsl guest home from the distro not windows profile (3a72dce)
- fix(runner): force lf newlines when writing deployed files (ae9889d)
- chore(beads): init tracker and file 2026-07 review remediation epic (bf9bd83)
- chore(claude): forbid exit-code-masking pipes on state-changing commands (9d31183)

## v0.3.1 - 2026-07-15

Delta: v0.3.0..v0.3.1

### Highlights

- WezTerm no longer shows the "Unable to load a font specified in your font config" notification on startup. The config named fonts the setup never installs (MesloLGS Nerd Font Mono everywhere, Noto Sans Mono on Linux/WSL); it now names only fonts guaranteed to resolve. Nerd Font glyphs for starship and the status line still render via WezTerm's bundled Symbols Nerd Font Mono, and the visible font is unchanged (Consolas/Cascadia Mono on Windows, DejaVu Sans Mono on Linux).
- Mouse wheel scrolling is twice as fast: 6 lines per wheel tick instead of 3, in both the scrollback and alternate-screen apps. Full-screen apps that handle the wheel themselves (tmux, less) are unaffected.
- Re-apply with `terminal-setup --only config` and restart WezTerm.

### Commit delta (auto-generated)

- chore(release): bump package version for next release (fa6bf1a)
- feat(wezterm): double mouse wheel scroll speed (2182a00)
- fix(wezterm): drop unresolvable fonts causing the startup warning toast (ce18f8d)

## v0.3.0 - 2026-07-15

Delta: v0.2.2..v0.3.0

### Highlights

- **Breaking — install default flipped to user-local.** Running with no flags now installs tools user-locally without admin rights (on Windows and inside WSL). `--user-install` is a deprecated no-op kept for compatibility; use the new `--system-install` for a system-wide install via apt/brew. Re-running the setup is still the update path.
- git-lfs and direnv now install user-locally in WSL (previously skipped in no-admin mode). The system-vs-user reconciliation also resolves apt ownership correctly when run from Windows, so it can offer to remove duplicate system copies instead of mislabeling them.
- Native Windows shells are first-class: the WezTerm launch menu gains an auto-detected Git Bash entry, and Starship is wired into PowerShell 7 (`$PROFILE`) and Git Bash, sharing one `~/.config/starship.toml`.
- The Claude Code status line is now installed for the Windows-native Claude too (not just WSL) and renders correctly there: a UTF-8-locale fix removes the mangled (`�`) gauges from Windows `jq`'s CRLF output, the build falls back to universal glyphs when no Nerd Font is present, and the git segment shows the repo name for Windows backslash paths.

### Commit delta (auto-generated)

- chore(release): bump package version for next release (46077d5)
- fix(statusline): show repo name for windows backslash paths (b5f2dae)
- fix(setup): windows statusline glyphs and accurate no-sudo message (9f0357f)
- docs: align install docs with the user-local default (fc42bb2)
- feat(cli): default to user-local install with opt-in --system-install (4ce17bc)
- fix(statusline): force utf-8 locale under git bash on windows (ce08328)
- fix(setup): reconcile wsl tool ownership via apt from windows (f894b62)
- feat(setup): give windows-native shells starship and claude status line (2f422be)
- feat(setup): add user-local git-lfs and direnv installers (e8a90e4)
- feat(cli): add prompt level and refine install log markers (94b03df)
- refactor(runner): quiet read-only probe echo in install output (281ada2)
- feat(cli): make install output symbol-based and color-aware (46ac29e)
- docs(readme): consolidate setup instructions and fix config-file naming (3dfc793)
- refactor(cli): align setup flag names and group the help output (f932899)
- chore(scripts): remove unrelated wsl ubuntu upgrade script (2f3437f)
- feat(cli): add claude and config-only setup flags (4822511)
- feat(configs): install claude code status line during setup (9bf051e)
- chore(claude): adopt trusted-workstation permission model (5138e7a)
- ci: extend bandit gate to scan terminal-setup package (59a0840)
- fix(vscode): scope bandit task to first-party source like the gate (ab62b99)
- fix(vscode): use pythonpath env for basicly tasks (6fc0ca8)
- feat(scripts): add sync-basicly script and refresh vendored engine (e88bad1)
- chore: add claude code permission allowlist for repo gates (91b013d)
- refactor(basicly): adopt core catalog layout with vendored engine bridge (7c4e0b6)

## v0.2.2 - 2026-07-13

Delta: v0.2.1..v0.2.2

### Highlights

- All remaining tool downloads are now sha256-verified before installing: fzf, jq, and yq against their published checksum files, and the WezTerm Windows archive, WezTerm AppImage, and starship Windows archive against their `.sha256` release assets. (shellcheck publishes no checksum file; the uv/rustup vendor installers stay as-is by design.)
- The Windows verification report now probes the known install directories, so freshly installed WezTerm/starship show `OK` with a restart hint instead of `MISSING` before the PATH refresh.
- `wsl --install` now warns up front that administrator rights are required and fails with clear guidance instead of an opaque error.
- Docs refreshed: portable Windows installs and user-local mode documented as the default behavior, and the release runbook now covers the version bump and commit-message constraints.

### Commit delta (auto-generated)

- chore(release): bump package version for next release (5dbc80c)
- docs: refresh install notes and release runbook (905090f)
- feat(setup): verify remaining downloads and improve reporting (acfe6c5)

## v0.2.1 - 2026-07-13

Delta: v0.2.0..v0.2.1

### Highlights

- Windows installs no longer use winget/MSI: WezTerm and starship always install from portable release archives into `%LOCALAPPDATA%\Programs\`, so the setup works without admin rights in every mode. Existing winget installs are still detected and kept.
- Node.js and lazygit downloads are now sha256-verified against the published checksum files before installing.
- `--no-sudo` is honored on native Linux/macOS hosts for CLI extras: package-manager installs are skipped with a warning and lazygit installs user-locally.
- Documented the managed Node runtime, the single-source `--user-install` model, and the versioned system-vs-user conflict report in the README and cheat sheet.

### Commit delta (auto-generated)

- chore(release): bump package version for next release (431aa46)
- docs: document node runtime and single-source install model (ac0e21f)
- feat(setup): portable windows installs with checksums and no-sudo extras (4d179e3)

## v0.2.0 - 2026-07-13

Delta: v0.1.0..v0.2.0

### Highlights

- Fixed the core Windows-to-WSL failure: WSL commands now run via `wsl --exec`, so the guest shell no longer expands variables inside install scripts (the "Unsupported OS" error). `--user-install` now implies no-sudo for WSL/Linux tools.
- Node.js is now installed and managed user-locally in WSL/Linux, matching the Windows major version; the setup report includes it.
- Single-source tool model: `--user-install` installs user-local copies even when a system copy exists, then reports each conflict with both versions and reconciles it. Removal is interactive by default, automatic with `--uninstall-system-versions`, or report-only with `--keep-system-versions`.
- More reliable Windows installs: WezTerm and starship install from release archives directly onto PATH, and setup templates are packaged into the wheel so `uvx` installs work.
- Safer runs: headless/no-TTY runs fail fast instead of hanging on hidden sudo prompts, and a failing VS Code extension install warns instead of aborting setup.
- Overhauled the terminal cheat sheet: full WezTerm and tmux shortcut reference, a modern CLI tool guide, click-to-copy commands, jump-to-section navigation, and a mobile-friendly responsive layout.
- Scoped the starship Kubernetes prompt segment to Kubernetes directories so it no longer implies a cluster connection everywhere.

### Commit delta (auto-generated)

- fix(setup): detect system tool copies shadowed by user-local ones (91c97f7)
- feat(setup): force user-local installs and show versions in conflict report (2202f85)
- feat(setup): report and reconcile system-vs-userlocal tool conflicts (a5c3f5e)
- feat(setup): install user-local nodejs matching windows major (cfc0536)
- feat(cheat-sheet): click-to-copy commands and header polish (9a1e93f)
- feat(cheat-sheet): full shortcut reference and smarter html page (a1e25b6)
- fix(setup): fail fast on headless sudo and honor skip-starship in wsl (d59519d)
- fix(config): scope starship kubernetes segment to k8s directories (432c926)
- fix(setup): use appimage fallback for wezterm when user-install is set (b090e00)
- fix(setup): warn instead of abort when vscode extension install fails (3f76158)
- fix(packaging): ship terminal-setup templates in the wheel (f7bc4fb)
- fix(setup): repair windows user installs and wsl tool detection (989178f)
- fix(setup): run wsl commands via --exec to stop shell re-parsing (4ab9173)
- chore(plans): move projector plans to basicly and keep wezterm status only (7c6c022)
- docs(skills): add release-process skill (516e074)

## v0.1.0 - 2026-07-12

Delta: initial..v0.1.0

### Highlights

- Added one-command user install via `uvx --from git+https://github.com/niksavis/terminal@main terminal-setup`.
- Improved setup safety and idempotency: installed tools are skipped, updates are user-confirmed (`y/n`), and lazygit release handling is version-aware.
- Expanded no-sudo and Windows-to-WSL behavior for more reliable installs in restricted environments.
- Strengthened WSL apt setup by cleaning legacy WezTerm sources before package operations.
- Added `--report-only` and clearer command reporting for verification without applying setup changes.
- Standardized local and CI quality gates: commit message checks, lint/type/security checks, and pre-push test enforcement.
- Added a changelog-driven release pipeline where release notes are sourced from this file by semantic tag.

### Commit delta (auto-generated)

- feat(release): add changelog-driven release pipeline (0a01a6a)
- ci(workflows): add yaml schema hints and tighten release vars (a9016a1)
- test: stabilize wsl detection mocks in hook-sensitive tests (3d1af61)
- fix(hooks): tighten commit message validation (5683ca5)
- chore: refresh release docs and remove unused verbose flag (d9dd765)
- ci: add quality gates workflow and hook parity (2359aa2)
- Refine setup guide and cheat sheet scope (8243d3b)
- Add report-only mode and improve command logging (2352e11)
- Fix lazygit installed version parsing (73c7d09)
- Fix lazygit tag parsing quoting (3091569)
- Make tool installs idempotent with update prompts (6c6bf40)
- Fix lazygit installer shell syntax for WSL sh (8213e6f)
- Enhance terminal UX and keep tooling agnostic (5ae26b0)
- Document safety rationale for legacy apt source cleanup (ea22711)
- Fix WSL apt cleanup script quoting in Windows flow (807bbd1)
- Remove legacy WezTerm apt source files in WSL preinstall step (d8bcd7d)
- Normalize WSL apt cleanup quoting (aab48d0)
- Remove stale fury.wez.dev apt sources before WSL updates (9f2fb19)
- Clean legacy WezTerm apt source during WSL apt installs (d922f09)
- Configure language-specific formatters for Python, TOML, and JSONC (196f578)
- Fix Windows-to-WSL no-sudo idempotent tool detection (073137a)
- Improve WSL no-sudo flow, keybindings, and prompt docs (97f5ab8)
- docs(skills): add skill-creator to basicly catalog (fb6baf9)
- chore(basicly): update generated manifest (7482aae)
- feat(skills): add and normalize terminal tool skills (3f92bf6)
- feat(basicly): add skill projection workflow infrastructure (86cecfb)
- fix(setup): batch apt installs and restore xh fallback (fe44727)
- fix(setup): remove xh from install baseline (78d9fb1)
- fix(scripts): run WSL upgrade commands as root (522f07e)
- docs(skill-creator): harden scope, guardrails, and validation (30692a5)
- feat(scripts): add WSL Ubuntu 26.04 upgrade script (1300fa3)
- fix: use robust fallback installers for unavailable apt tools (09bf755)
- feat: enforce agent-first tool baseline and add skill creator scaffold (5e70370)
- feat(setup): curate extra CLI tools and stabilize micro config test (0d99802)
- feat(setup): add micro config and useful CLI extras (45773a7)
- fix(zsh): guard bat theme export when theme is unavailable (da5eb5e)
- fix(vscode): pin Ruff binary path in workspace settings (bf429a8)
- Fix cross-platform Python interpreter settings (19d0055)
- feat(cheat-sheet): improve html rendering and add clear search (5e4e4eb)
- docs(readme): add quick cheat-sheet access links (ab64ed5)
- fix(ci): deploy pages on manual cheat-sheet runs (ecb8699)
- fix(basicly): normalize manifest paths for cross-platform CI (d1edb99)
- chore(basicly): refresh generated manifest (617f20f)
- ci(cheat-sheet): add manual workflow trigger (65e6716)
- ci(cheat-sheet): deploy github pages and refresh README (ceebd1d)
- fix(terminal-setup): stop deploying cheat sheet to user homes (207cdef)
- refactor(terminal-setup): move package to root and fix vscode cwd defaults (09ec2e0)
- fix(terminal-setup): harden WSL profiles and prompt UX (8ad5c60)
- feat(setup): interactive sudo, --user-install, and dry-run consistency (b582e28)
- feat: add terminal cheat sheet renderer, setup script, and automated HTML build (20e09f0)
- fix(basicly): make agent config files standalone (4d0cc68)
- feat(basicly): add source-of-truth projector for agent configs (9dfffe7)
- feat(devtools): add workspace tooling, git hooks, and plans (89aaab4)
