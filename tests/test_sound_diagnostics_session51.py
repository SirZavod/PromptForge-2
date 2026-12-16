"""Session 51 tests — bundled-sound diagnostics.

Pure logic, no Qt: `backend/sound_manager.py` imports QtMultimedia
inside a try/except, so the whole module (and every helper added this
session) imports and runs fine in a headless sandbox with no PyQt6
installed. Nothing here plays audio — the point of the session was to
make *why* a "Default" sound doesn't play visible, and that decision is
made entirely by `bundled_sounds_status()` / `resolve_sound_path()` /
`_log_once()`, all of which are plain functions.

The real defect (an auto-generated `pyinstaller main.py` spec with an
empty `datas`) can't be reproduced here — that needs an actual frozen
build on the user's machine. What's covered here is that a missing
bundled file is now *reported* exactly once instead of being a silent
no-op, and that the reporting can never break playback or startup.

Run with:  python -m unittest tests.test_sound_diagnostics_session51 -v
"""
import os
import tempfile
import unittest
from unittest.mock import patch

from backend import sound_manager
from backend.constants import SETTINGS_FILE_NAME, SOUND_ACTIONS
from backend.file_manager import load_json, save_json


def _write_settings(data_dir: str, sounds: dict, volumes: dict | None = None) -> str:
    path = os.path.join(data_dir, SETTINGS_FILE_NAME)
    payload = {"sounds": sounds}
    if volumes is not None:
        payload["sound_volumes"] = volumes
    save_json(path, payload)
    return path


class SoundDiagnosticsSession51Tests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.data_dir = self._tmp.name
        # Every test starts from a clean "log once per session" state.
        sound_manager._LOGGED_KEYS.clear()

    def tearDown(self):
        self._tmp.cleanup()
        sound_manager._LOGGED_KEYS.clear()

    # ------------------------------------------------------------------
    # The repo checkout itself must be complete -- this is the baseline
    # the whole session assumed (spec + constants + three wavs).
    # ------------------------------------------------------------------
    def test_repo_checkout_ships_all_bundled_wavs(self):
        status = sound_manager.bundled_sounds_status()

        self.assertFalse(status["frozen"])
        self.assertEqual(set(status["actions"]), set(SOUND_ACTIONS))
        for action_key, present in status["actions"].items():
            self.assertTrue(
                present,
                f"assets/sounds/{action_key}.wav is missing from the repo "
                f"checkout (looked in {status['sounds_dir']})",
            )
        self.assertTrue(os.path.isdir(status["sounds_dir"]))

    # ------------------------------------------------------------------
    # Missing bundled default -> reported once, still a silent no-op for
    # playback, and settings are NOT rewritten (unlike a dangling
    # custom:N selection, which deliberately resets to "none").
    # ------------------------------------------------------------------
    def test_missing_bundled_default_is_logged_once_and_keeps_settings(self):
        settings_path = _write_settings(
            self.data_dir, {"gen_ready": {"selected": "default"}})
        missing = os.path.join(self.data_dir, "definitely-not-here.wav")

        with patch.object(sound_manager, "_bundled_default_path", return_value=missing):
            first = sound_manager.resolve_sound_path(self.data_dir, "gen_ready")
            second = sound_manager.resolve_sound_path(self.data_dir, "gen_ready")

        self.assertEqual(first, (None, 0.0))
        self.assertEqual(second, (None, 0.0))

        log_path = os.path.join(self.data_dir, sound_manager.DEBUG_LOG_NAME)
        with open(log_path, encoding="utf-8") as fh:
            lines = [ln for ln in fh.read().splitlines() if ln.strip()]
        self.assertEqual(len(lines), 1, f"expected exactly one diagnostic line, got {lines!r}")
        self.assertIn("gen_ready", lines[0])
        self.assertIn("PromptForge.spec", lines[0])

        # A missing *bundled* file is a build problem, not a user choice
        # to fix up -- the selection must stay "default".
        self.assertEqual(
            load_json(settings_path, {}).get("sounds", {}).get("gen_ready", {}).get("selected"),
            "default",
        )

    # ------------------------------------------------------------------
    # Present bundled default -> normal path + volume, and no log noise.
    # ------------------------------------------------------------------
    def test_present_bundled_default_resolves_without_logging(self):
        _write_settings(
            self.data_dir,
            {"gen_ready": {"selected": "default"}},
            volumes={"gen_ready": {"default": 50}},
        )
        real_wav = os.path.join(self.data_dir, "gen_ready.wav")
        with open(real_wav, "wb") as fh:
            fh.write(b"RIFF....WAVEfmt ")

        with patch.object(sound_manager, "_bundled_default_path", return_value=real_wav):
            path, volume = sound_manager.resolve_sound_path(self.data_dir, "gen_ready")

        self.assertEqual(path, real_wav)
        self.assertAlmostEqual(volume, 0.5)
        self.assertFalse(
            os.path.exists(os.path.join(self.data_dir, sound_manager.DEBUG_LOG_NAME)),
            "the success path must never create sound_debug.log",
        )

    # ------------------------------------------------------------------
    # Startup check: reports every missing action key, logs once even if
    # called repeatedly (MainWindow calls it exactly once, but the
    # dedupe is what keeps a future second call harmless).
    # ------------------------------------------------------------------
    def test_startup_assets_check_reports_missing_and_logs_once(self):
        empty_root = os.path.join(self.data_dir, "empty_bundle")
        os.makedirs(empty_root)

        with patch.object(sound_manager, "bundled_assets_dir", return_value=empty_root):
            first = sound_manager.startup_assets_check(self.data_dir)
            second = sound_manager.startup_assets_check(self.data_dir)

        self.assertEqual(set(first), set(SOUND_ACTIONS))
        self.assertEqual(second, first)

        log_path = os.path.join(self.data_dir, sound_manager.DEBUG_LOG_NAME)
        with open(log_path, encoding="utf-8") as fh:
            lines = [ln for ln in fh.read().splitlines() if ln.strip()]
        self.assertEqual(len(lines), 1)
        for action_key in SOUND_ACTIONS:
            self.assertIn(action_key, lines[0])

    def test_startup_assets_check_is_quiet_when_everything_is_present(self):
        self.assertEqual(sound_manager.startup_assets_check(self.data_dir), [])
        self.assertFalse(
            os.path.exists(os.path.join(self.data_dir, sound_manager.DEBUG_LOG_NAME)))

    # ------------------------------------------------------------------
    # Diagnostics must never be able to raise -- they run on the
    # playback path and at startup.
    # ------------------------------------------------------------------
    def test_log_once_swallows_unwritable_destination(self):
        blocker = os.path.join(self.data_dir, "not_a_dir")
        with open(blocker, "w", encoding="utf-8") as fh:
            fh.write("x")

        sound_manager._log_once(blocker, "unwritable", "should not raise")
        # Dedupe still applied even though nothing was written.
        self.assertIn("unwritable", sound_manager._LOGGED_KEYS)


if __name__ == "__main__":
    unittest.main(verbosity=2)
