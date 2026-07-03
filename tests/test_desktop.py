import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import desktop
import main


class DesktopTests(unittest.TestCase):
    def test_validate_settings_accepts_supported_model(self):
        desktop.validate_settings(
            {
                "hotkey": "ctrl+q",
                "max_record_seconds": 180,
                "model": "deepseek-v4-pro",
                "api_key": "secret",
                "device": None,
            }
        )

    def test_validate_settings_rejects_unknown_model(self):
        with self.assertRaisesRegex(ValueError, "model"):
            desktop.validate_settings(
                {
                    "hotkey": "ctrl+q",
                    "max_record_seconds": 180,
                    "model": "unknown",
                    "api_key": "secret",
                    "device": None,
                }
            )

    @unittest.skipUnless(sys.platform == "win32", "Windows DPAPI")
    def test_dpapi_round_trip(self):
        self.assertEqual(
            desktop.unprotect(desktop.protect("secret")),
            "secret",
        )

    def test_ensure_user_config_does_not_overwrite_existing_file(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "default.yaml"
            target = root / "user" / "config.yaml"
            source.write_text("model: default\n", encoding="utf-8")
            target.parent.mkdir()
            target.write_text("model: custom\n", encoding="utf-8")

            desktop.ensure_user_config(source, target)

            self.assertEqual(
                target.read_text(encoding="utf-8"),
                "model: custom\n",
            )

    @unittest.skipUnless(sys.platform == "win32", "Windows DPAPI")
    def test_credentials_are_not_saved_as_plaintext(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "credentials.dat"

            desktop.save_api_key("secret-value", path)

            self.assertNotIn(b"secret-value", path.read_bytes())
            self.assertEqual(desktop.load_api_key(path), "secret-value")

    def test_save_config_round_trip(self):
        config = {
            "app": {"hotkey": "ctrl+q"},
            "audio": {"max_record_seconds": 180},
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "config.yaml"

            desktop.save_config(config, path)

            self.assertEqual(main.load_config(path), config)

    def test_apply_settings_updates_only_exposed_values(self):
        config = deepcopy(main.load_config())

        updated = desktop.apply_settings(
            config,
            {
                "hotkey": "ctrl+shift+q",
                "max_record_seconds": 120,
                "model": "deepseek-v4-flash",
                "api_key": "secret",
                "device": 3,
                "auto_paste": False,
                "beep": False,
            },
        )

        self.assertEqual(updated["app"]["hotkey"], "ctrl+shift+q")
        self.assertFalse(updated["app"]["beep"])
        self.assertEqual(updated["audio"]["max_record_seconds"], 120)
        self.assertEqual(updated["audio"]["device"], 3)
        self.assertEqual(updated["llm"]["model"], "deepseek-v4-flash")
        self.assertFalse(updated["paste"]["auto_paste"])
        self.assertEqual(updated["asr"], config["asr"])

    def test_desktop_logger_uses_one_small_rotating_file(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "voicepaste.log"

            logger = desktop.setup_desktop_logger(path)

            self.assertEqual(len(logger.handlers), 1)
            handler = logger.handlers[0]
            self.assertIsInstance(
                handler,
                desktop.logging.handlers.RotatingFileHandler,
            )
            self.assertEqual(handler.maxBytes, 1_000_000)
            self.assertEqual(handler.backupCount, 1)
            handler.close()
            logger.handlers.clear()

    def test_state_change_uses_icons_without_notifications(self):
        app = desktop.DesktopApp.__new__(desktop.DesktopApp)
        app.exiting = False
        app.paused = False
        app.icon = Mock()
        app.previous_state = "idle"

        app._engine_state_changed("recording")
        app._engine_state_changed("processing")
        app._engine_state_changed("idle")

        app.icon.notify.assert_not_called()

    def test_history_text_uses_readable_font_size(self):
        self.assertEqual(desktop.HISTORY_TIME_FONT[-1], 11)
        self.assertEqual(desktop.HISTORY_TEXT_FONT[-1], 18)

    def test_record_result_keeps_only_time_and_final_text_in_memory(self):
        app = desktop.DesktopApp.__new__(desktop.DesktopApp)
        app.records = []
        app.history_window = None
        app._refresh_history = Mock()

        app._record_result("最终文本")

        self.assertEqual(len(app.records), 1)
        self.assertEqual(set(app.records[0]), {"time", "text"})
        self.assertEqual(app.records[0]["text"], "最终文本")
        app._refresh_history.assert_called_once_with()

    def test_tray_ball_colors_match_states(self):
        app = desktop.DesktopApp.__new__(desktop.DesktopApp)

        self.assertEqual(
            app._make_icon("idle").getpixel((32, 20)),
            (255, 255, 255, 255),
        )
        self.assertEqual(
            app._make_icon("processing").getpixel((32, 20)),
            (245, 158, 11, 255),
        )
        self.assertEqual(
            app._make_icon("success").getpixel((32, 20)),
            (34, 197, 94, 255),
        )
        self.assertEqual(
            app._make_icon("failure").getpixel((32, 20)),
            (239, 68, 68, 255),
        )
        self.assertEqual(
            app._make_icon("startup_error").getpixel((32, 10)),
            (0, 0, 0, 255),
        )


if __name__ == "__main__":
    unittest.main()
