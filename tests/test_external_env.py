"""External-process environment isolation from PyInstaller's bundle.

PyInstaller prepends the bundle's ``_internal`` directory to
``LD_LIBRARY_PATH`` and saves the previous value in
``LD_LIBRARY_PATH_ORIG``. External system processes (``xdg-open``,
``kde-open``, ``/bin/sh``, browsers, ``lspci``, ``nvidia-smi``) must see
the pre-bundle environment, while internal processes keep the bundled one.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import external_env
import launcher
import protondb_service as protondb

BUNDLE = "/bundle/_internal"
ORIGINAL = "/usr/lib:/opt/orig/lib"


def _contaminated_environ(**extra):
    env = {
        "LD_LIBRARY_PATH": BUNDLE,
        "LD_LIBRARY_PATH_ORIG": ORIGINAL,
        "PECETRACKER_MARKER": "kept",
    }
    env.update(extra)
    return env


class ExternalProcessEnvTests(unittest.TestCase):
    def test_restores_original_library_path_and_drops_marker(self):
        with patch.dict(os.environ, _contaminated_environ(), clear=False):
            result = external_env.external_process_env()
            # The parent (internal) environment is untouched.
            self.assertEqual(os.environ.get("LD_LIBRARY_PATH"), BUNDLE)
            self.assertEqual(os.environ.get("LD_LIBRARY_PATH_ORIG"), ORIGINAL)
        self.assertEqual(result["LD_LIBRARY_PATH"], ORIGINAL)
        self.assertNotIn("LD_LIBRARY_PATH_ORIG", result)
        self.assertEqual(result["PECETRACKER_MARKER"], "kept")
        self.assertNotIn(BUNDLE, result["LD_LIBRARY_PATH"])

    def test_frozen_without_original_unsets_library_path(self):
        with patch.dict(os.environ, {"LD_LIBRARY_PATH": BUNDLE}, clear=False), \
                patch.object(sys, "frozen", True, create=True), \
                patch.object(sys, "_MEIPASS", BUNDLE, create=True):
            result = external_env.external_process_env()
        self.assertIsNotNone(result)
        self.assertNotIn("LD_LIBRARY_PATH", result)
        self.assertNotIn("LD_LIBRARY_PATH_ORIG", result)

    def test_frozen_with_empty_original_unsets_library_path(self):
        with patch.dict(os.environ, {"LD_LIBRARY_PATH": BUNDLE, "LD_LIBRARY_PATH_ORIG": ""}, clear=False), \
                patch.object(sys, "frozen", True, create=True), \
                patch.object(sys, "_MEIPASS", BUNDLE, create=True):
            result = external_env.external_process_env()
        self.assertNotIn("LD_LIBRARY_PATH", result)

    def test_unfrozen_without_marker_inherits_unchanged(self):
        with patch.dict(os.environ, {"LD_LIBRARY_PATH": "/user/lib"}, clear=False), \
                patch.dict(os.environ, {}, clear=False):
            # Ensure no marker leaks in from the test environment.
            os.environ.pop("LD_LIBRARY_PATH_ORIG", None)
            result = external_env.external_process_env()
        self.assertIsNone(result)

    def test_windows_is_unchanged(self):
        with patch.dict(os.environ, _contaminated_environ(), clear=False), \
                patch.object(os, "name", "nt"):
            self.assertIsNone(external_env.external_process_env())


class CleanExternalEnvContextTests(unittest.TestCase):
    def test_context_restores_library_path_inside_and_after(self):
        with patch.dict(os.environ, _contaminated_environ(), clear=False):
            with external_env.clean_external_env():
                self.assertEqual(os.environ["LD_LIBRARY_PATH"], ORIGINAL)
                self.assertNotIn("LD_LIBRARY_PATH_ORIG", os.environ)
            self.assertEqual(os.environ["LD_LIBRARY_PATH"], BUNDLE)
            self.assertEqual(os.environ["LD_LIBRARY_PATH_ORIG"], ORIGINAL)

    def test_context_restores_exactly_on_error_and_when_unset(self):
        with patch.dict(os.environ, {"LD_LIBRARY_PATH": BUNDLE}, clear=False), \
                patch.object(sys, "frozen", True, create=True), \
                patch.object(sys, "_MEIPASS", BUNDLE, create=True):
            os.environ.pop("LD_LIBRARY_PATH_ORIG", None)
            with self.assertRaises(RuntimeError):
                with external_env.clean_external_env():
                    self.assertNotIn("LD_LIBRARY_PATH", os.environ)
                    raise RuntimeError("fixture")
            self.assertEqual(os.environ["LD_LIBRARY_PATH"], BUNDLE)
            self.assertNotIn("LD_LIBRARY_PATH_ORIG", os.environ)


class ProtonDBExternalProbeTests(unittest.TestCase):
    def test_lspci_and_nvidia_smi_receive_cleaned_environment(self):
        completed = Mock(stdout="")
        with patch.dict(os.environ, _contaminated_environ(), clear=False), \
                patch.object(protondb.shutil, "which", return_value="/usr/bin/tool"), \
                patch.object(protondb, "_read_os_release", return_value={}), \
                patch.object(protondb, "_read_text_file", return_value=""), \
                patch.object(protondb.subprocess, "run", return_value=completed) as run:
            protondb.detect_local_system_profile()
            # The internal process keeps its bundled environment.
            self.assertEqual(os.environ["LD_LIBRARY_PATH"], BUNDLE)

        self.assertEqual(run.call_count, 2)
        commands = [call.args[0] for call in run.call_args_list]
        self.assertEqual(commands[0], ["lspci", "-nnk"])
        self.assertEqual(commands[1][0], "nvidia-smi")
        for call in run.call_args_list:
            env = call.kwargs["env"]
            self.assertEqual(env["LD_LIBRARY_PATH"], ORIGINAL)
            self.assertNotIn("LD_LIBRARY_PATH_ORIG", env)
            self.assertNotIn(BUNDLE, env["LD_LIBRARY_PATH"])


class LauncherReopenIsolationTests(unittest.TestCase):
    def test_reopen_spawns_browser_with_cleaned_environment(self):
        identity = {"created_at": 1, "executable": "/app/Pecetracker",
                    "command": ["/app/Pecetracker"]}
        seen = {}

        def fake_open(url):
            seen["url"] = url
            seen["library_path"] = os.environ.get("LD_LIBRARY_PATH")
            seen["marker"] = os.environ.get("LD_LIBRARY_PATH_ORIG")

        with tempfile.TemporaryDirectory() as scratch:
            state = Path(scratch) / "instance.json"
            state.write_text(json.dumps({
                "pid": 12345, "port": 8501, "version": launcher.APP_VERSION,
                "protocol": 2, "identity": identity,
            }))
            with patch.dict(os.environ, _contaminated_environ(), clear=False), \
                    patch.object(launcher, "INSTANCE_STATE_PATH", state), \
                    patch.object(launcher, "pid_is_running", return_value=True), \
                    patch.object(launcher, "process_identity", return_value=identity), \
                    patch.object(launcher, "server_is_healthy", return_value=True), \
                    patch.object(launcher.webbrowser, "open", side_effect=fake_open):
                self.assertTrue(launcher.reopen_existing_instance())
                # The internal process keeps its bundled environment.
                self.assertEqual(os.environ["LD_LIBRARY_PATH"], BUNDLE)
                self.assertEqual(os.environ["LD_LIBRARY_PATH_ORIG"], ORIGINAL)
        self.assertEqual(seen["url"], "http://localhost:8501")
        self.assertEqual(seen["library_path"], ORIGINAL)
        self.assertIsNone(seen["marker"])


class StreamlitBrowserIsolationTests(unittest.TestCase):
    def setUp(self):
        from streamlit import cli_util
        self.cli_util = cli_util
        self._original_command = cli_util._open_browser_with_command
        self._original_webbrowser = cli_util._open_browser_with_webbrowser
        self.addCleanup(self._restore)

    def _restore(self):
        self.cli_util._open_browser_with_command = self._original_command
        self.cli_util._open_browser_with_webbrowser = self._original_webbrowser
        self.cli_util.__dict__.pop("_pecetracker_external_env_isolation", None)

    def test_command_launch_passes_cleaned_env_to_xdg_open(self):
        launcher.install_external_browser_isolation()
        # Idempotent: a second install must not stack wrappers.
        launcher.install_external_browser_isolation()
        with patch.dict(os.environ, _contaminated_environ(), clear=False), \
                patch.object(subprocess, "Popen") as popen:
            self.cli_util._open_browser_with_command("xdg-open", "http://localhost:8501")
            self.assertEqual(os.environ["LD_LIBRARY_PATH"], BUNDLE)
        self.assertEqual(popen.call_args.args[0], ["xdg-open", "http://localhost:8501"])
        env = popen.call_args.kwargs["env"]
        self.assertEqual(env["LD_LIBRARY_PATH"], ORIGINAL)
        self.assertNotIn("LD_LIBRARY_PATH_ORIG", env)

    def test_webbrowser_fallback_spawns_with_cleaned_environment(self):
        launcher.install_external_browser_isolation()
        seen = {}

        def fake_open(url):
            seen["library_path"] = os.environ.get("LD_LIBRARY_PATH")
            seen["marker"] = os.environ.get("LD_LIBRARY_PATH_ORIG")

        with patch.dict(os.environ, _contaminated_environ(), clear=False), \
                patch("webbrowser.open", side_effect=fake_open):
            self.cli_util._open_browser_with_webbrowser("http://localhost:8501")
            self.assertEqual(os.environ["LD_LIBRARY_PATH"], BUNDLE)
        self.assertEqual(seen["library_path"], ORIGINAL)
        self.assertIsNone(seen["marker"])


if __name__ == "__main__":
    unittest.main()
