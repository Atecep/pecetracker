# Building Pecetracker

This document covers running Pecetracker from source and producing standalone Windows and Linux builds.

**Your Steam Library, Tamed.** — A Steam library and backlog manager.
Repository: https://github.com/Atecep/pecetracker

## Requirements

The current release build has been tested with:

- Python 3.14
- PyInstaller 6.22.3
- Streamlit 1.64.0

Python dependencies are pinned in:

```text
requirements-build.txt
```

The build environment is intentionally kept separate from the application source.

---

## Running from source

Install the dependencies in a virtual environment and run:

```text
python launcher.py
```

Do **not** run the launcher with:

```text
streamlit run launcher.py
```

The launcher starts Streamlit locally, manages the local port, opens the app in the default web browser and enforces single-instance behaviour.

---

# Linux

## 1. Create a build environment

From the project root:

```bash
python3 -m venv .venv-build
```

### Bash / Zsh

```bash
source .venv-build/bin/activate
```

### Fish

```fish
source .venv-build/bin/activate.fish
```

Confirm the active interpreter:

```bash
which python
python --version
```

## 2. Install dependencies

```bash
python -m pip install -U pip
python -m pip install -r requirements-build.txt
```


## 3. Run from source

```bash
python launcher.py
```

## 4. Build the standalone application

```bash
chmod +x build_linux.sh
./build_linux.sh
```

The single-file result is created at:

```text
dist/Pecetracker-Linux-x86_64.AppImage
```

Run it with:

```bash
./dist/Pecetracker-Linux-x86_64.AppImage
```

## 5. AppImage packaging

`build_linux.sh` requires `appimagetool` on `PATH` (or set `APPIMAGETOOL` to
its executable path). It creates a temporary AppDir under
`build/appimage/Pecetracker.AppDir`, copies the complete PyInstaller onedir
bundle into that AppDir, and adds `AppRun`, a desktop entry, application icons
and the license. The final AppImage is the only distribution artifact; no tar
archive is created. The build host must be x86_64.

The AppImage contains the application and its required dependencies. It does
not require Python or an installer. As with other AppImages, direct execution
can require FUSE support on the target Linux system. The build does not publish
anything.

## Testing a freshly rebuilt Linux bundle

Pecetracker is single-instance.

If an older development or packaged instance is still running, launching a freshly rebuilt copy may reopen the existing process instead of starting the new build.

Close the specific running app normally before testing the new build. For an
isolated smoke, set `HOME`, `XDG_DATA_HOME` and `XDG_CONFIG_HOME` to a temporary
directory before starting it. Do not use broad process-name termination commands.

You can confirm the usual Streamlit ports are free with:

```bash
ss -ltnp | grep -E ':850[1-9]'
```

The launcher holds an operating-system lock for its lifetime. Keep the legacy
`SteamLibraryTracker/instance.lock` and `instance.json` paths; removing a live lock
breaks ownership. Native locks are released on process exit; no manual cleanup
or personal-data migration is part of the rebranding.

Do not remove `config.json` or `library.db` unless you intentionally want to reset the application's local data.

Older launchers without process-identity records must be closed manually before upgrading. The new launcher never terminates a process based only on a recorded PID.

---

# Windows

## 1. Create a build environment

From PowerShell in the project root:

```powershell
py -3.14 -m venv --without-scm-ignore-files .venv-build
```

The `--without-scm-ignore-files` option avoids creating Git ignore files inside the virtual environment.

## 2. Allow local scripts for the current PowerShell session

If PowerShell blocks activation or build scripts:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
```

This affects only the current PowerShell session.

## 3. Activate the environment

```powershell
.\.venv-build\Scripts\Activate.ps1
```

Confirm the interpreter:

```powershell
python --version
where.exe python
```

The first `python` path should point inside:

```text
.venv-build\Scripts\
```

## 4. Install dependencies

```powershell
python -m pip install -U pip
python -m pip install -r requirements-build.txt
```


Confirm PyInstaller is available:

```powershell
python -m PyInstaller --version
```

## 5. Run from source

```powershell
python launcher.py
```

## 6. Build the standalone application

```powershell
.\build_windows.ps1
```

The single-file result is created at:

```text
dist-windows\Pecetracker-Windows-x86_64.exe
```

Run it with:

```powershell
.\dist-windows\Pecetracker-Windows-x86_64.exe
```

The Windows build is configured with `console=False`, so the final executable
opens without a terminal window. It contains Python, the application and its
dependencies; neither Python nor an installer is required. The executable uses
the application icon in `assets/pecetracker.ico`.

## 7. Single-file updates and validation

To update, replace only `Pecetracker-Windows-x86_64.exe`. User data remains in
`%LOCALAPPDATA%\SteamLibraryTracker\`; no ZIP archive is created. The build host
must be x86_64. A Linux build or Wine is not a substitute for native Windows
validation: test startup, windowed behavior, single-instance reopening and
persistent data on Windows before publishing.

---

# Build files

The standalone builds use these project files:

```text
Pecetracker.spec
Pecetracker.windows.spec
build_linux.sh
build_windows.ps1
requirements-build.txt
hooks/hook-pyarrow.py
packaging/AppRun
packaging/Pecetracker.desktop
assets/pecetracker.png
assets/pecetracker.ico
```

The custom PyArrow hook reduces unnecessary bundled components while retaining the Arrow functionality required by Streamlit and Pandas. The AppDir resources provide desktop integration and icons; the Windows icon is embedded in the one-file executable.

---

# Application data

Packaged builds store user data outside the application directory.

## Linux

```text
~/.local/share/SteamLibraryTracker/
```

## Windows

```text
%LOCALAPPDATA%\SteamLibraryTracker\
```

This allows the executable or AppImage to be replaced during an update without overwriting user settings, notes or statuses.

These historical paths are a compatibility contract and remain the defaults for
new installations too. `library.db`, its schema, settings/backup, `slt.log` and its
rotations, instance filenames/protocol/ownership records, and bootstrap state keys
are unchanged. Versions sharing the same data home share the same instance lock.

---

# Versioning

The application version is defined in:

```text
version.py
```

For example:

```python
APP_NAME = "Pecetracker"
APP_VERSION = "1.7.0"
GITHUB_REPOSITORY = "Atecep/pecetracker"
```

Release tags should use the corresponding `v` prefix:

```text
v1.0.0
v1.0.1
v1.1.0
```

1.6.0 was published on 2026-10-23 and is the latest release; the current source
tree is developing 1.7.0, which has not yet been tagged or published. The
build scripts create local artifacts only; do not retag, rename, or republish
the published 1.6.0 release or its assets. Keep `global-db` and all
`global_metadata.db*` filenames stable.

The update checker compares versions using the new repository. Old installed
builds continue through GitHub's repository-rename redirects, so the old repository
name must not be reused. An unreleased 1.7.0 build is not advertised as an
upgrade until its release is published; compare behaviour using an isolated data
home or close the existing instance normally.

## Release builds

`.github/workflows/release-build.yml` is manually triggered only. It verifies
that `version.py` matches the requested version, runs the offline suite, builds
the Linux AppImage on `ubuntu-22.04` and the Windows EXE on `windows-2022`
using the existing build scripts, and uploads each artifact with its `.sha256`
checksum. It does not create tags, GitHub Releases, or published assets.

## Regression tests

Run the offline suite using the installed build environment:

```bash
python -B tests/run_tests.py
```

The runner redirects application data/configuration paths to temporary directories before importing Pecetracker and blocks real HTTP. Tests cover SQLite migration/rollback and concurrent writers, launcher ownership, settings recovery, workers, caches, HLTB matching, personal edits and real Streamlit widget behavior. GitHub Actions runs the same suite on Linux and Windows; a workflow definition alone is not evidence of a completed Windows run.

An optional Linux rendered smoke uses an installed Chromium-family browser, a private temporary browser profile, temporary SQLite and simulated metadata:

```bash
python -B tests/linux_browser_smoke.py --browser /path/to/chromium --output /tmp/slt-browser-validation
```

It checks literal search, game details, the Linux ProtonDB dialog/back navigation and explicit note saving, and writes screenshots/logs to the output directory. It does not validate a frozen executable or live metadata services.

After building on Linux, a separate smoke exercises the actual AppImage and
renders its onboarding page in the browser:

```bash
python -B tests/linux_bundle_smoke.py \
  --executable dist/Pecetracker-Linux-x86_64.AppImage \
  --browser /path/to/chromium \
  --output /tmp/pecetracker-bundle-validation
```

It uses a temporary legacy data directory, blocks external metadata requests,
checks SQLite/config hashes and a manual HLTB ID, and verifies that a second
launch reopens the authenticated owner without replacing its native lock inode.
Linux build/runtime evidence does not validate a Windows binary or portability
to Linux distributions with an older glibc than the build host. AppImage mounting
also depends on the target system's FUSE/AppImage support.
