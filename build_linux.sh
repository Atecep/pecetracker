#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

python_bin="${PYTHON:-python}"
artifact_name="Pecetracker-Linux-x86_64.AppImage"

echo "== Pecetracker: Linux AppImage build =="

if ! "$python_bin" -c "import PyInstaller" >/dev/null 2>&1; then
    echo
    echo "PyInstaller is not installed in the active Python environment."
    echo "Install it with:"
    echo "  $python_bin -m pip install -r requirements-build.txt"
    exit 1
fi

if ! "$python_bin" -c "import streamlit, pandas, altair, requests, pyarrow, psutil" >/dev/null 2>&1; then
    echo
    echo "One or more application dependencies are missing from the active environment."
    echo "Install them with:"
    echo "  $python_bin -m pip install -r requirements-build.txt"
    exit 1
fi

machine="$("$python_bin" -c 'import platform; print(platform.machine().lower())')"
if [[ "$machine" != "x86_64" && "$machine" != "amd64" ]]; then
    echo "This target requires an x86_64 build host; detected: $machine" >&2
    exit 1
fi

echo "Python:      $("$python_bin" --version 2>&1)"
echo "PyInstaller: $("$python_bin" -c 'import PyInstaller; print(PyInstaller.__version__)')"
echo "Streamlit:   $("$python_bin" -c 'import streamlit; print(streamlit.__version__)')"
echo

"$python_bin" -m PyInstaller \
    --clean \
    --noconfirm \
    Pecetracker.spec

if [[ ! -d dist/Pecetracker ]]; then
    echo "PyInstaller did not produce the expected dist/Pecetracker bundle." >&2
    exit 1
fi

appimage_tool="${APPIMAGETOOL:-}"
if [[ -z "$appimage_tool" ]]; then
    for candidate in appimagetool appimagetool-bin; do
        if command -v "$candidate" >/dev/null 2>&1; then
            appimage_tool="$(command -v "$candidate")"
            break
        fi
    done
elif [[ "$appimage_tool" != */* ]]; then
    appimage_tool="$(command -v "$appimage_tool" 2>/dev/null || true)"
fi

if [[ -z "$appimage_tool" || ! -x "$appimage_tool" ]]; then
    echo "appimagetool is required to create $artifact_name." >&2
    echo "Install appimagetool, or set APPIMAGETOOL to its executable path." >&2
    exit 1
fi

if ! "$appimage_tool" --version >/dev/null 2>&1; then
    echo "Could not execute appimagetool: $appimage_tool" >&2
    echo "Install FUSE or set APPIMAGETOOL to an extracted appimagetool AppRun." >&2
    exit 1
fi

appdir="build/appimage/Pecetracker.AppDir"
rm -rf "$appdir"
mkdir -p "$appdir"

# Keep the complete PyInstaller onedir tree, including _internal and its
# relative native-library symlinks, at the AppDir root.
cp -a dist/Pecetracker/. "$appdir/"
cp packaging/AppRun "$appdir/AppRun"
cp packaging/Pecetracker.desktop "$appdir/Pecetracker.desktop"
cp assets/pecetracker.png "$appdir/pecetracker.png"
cp assets/pecetracker.png "$appdir/.DirIcon"
mkdir -p "$appdir/usr/share/icons/hicolor/256x256/apps"
cp assets/pecetracker.png "$appdir/usr/share/icons/hicolor/256x256/apps/pecetracker.png"
cp LICENSE "$appdir/LICENSE"
chmod +x "$appdir/AppRun" "$appdir/Pecetracker"

rm -f "dist/$artifact_name"
ARCH=x86_64 "$appimage_tool" "$appdir" "dist/$artifact_name"

echo
echo "Build complete."
echo
echo "Run it with:"
echo "  ./dist/$artifact_name"
echo "Artifact: dist/$artifact_name (local artifact only; nothing published)"
