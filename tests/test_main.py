import io
import os
import sys
import tempfile
import types
import unittest
from copy import deepcopy
from contextlib import redirect_stdout
from datetime import date
from pathlib import Path
from unittest.mock import Mock, patch

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import main


class VoicePasteTests(unittest.TestCase):
    def test_build_llm_messages_has_no_history(self):
        messages = main.build_llm_messages("系统提示", "原始文本")

        self.assertEqual(
            messages,
            [
                {"role": "system", "content": "系统提示"},
                {"role": "user", "content": "TRANSCRIPT: 原始文本"},
            ],
        )

    def test_require_api_key_uses_required_error_message(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(
                RuntimeError,
                r"^Missing DEEPSEEK_API_KEY\. Create \.env from \.env\.example\.$",
            ):
                main.require_api_key()

    def test_convert_to_simplified_converts_whisper_traditional_text(self):
        result = main.convert_to_simplified(
            "現在你給我去 Codex 看看我們自己做的項目，"
            "然後把匯報的匯總方案發給我。"
        )

        self.assertEqual(
            result,
            "现在你给我去 Codex 看看我们自己做的项目，"
            "然后把汇报的汇总方案发给我。",
        )

    def test_clean_asr_text_only_converts_to_simplified(self):
        result = main.clean_asr_text("現在開始，不要修改 PowerShell。")

        self.assertEqual(result, "现在开始，不要修改 PowerShell。")

    def test_transcriber_passes_simplified_prompt_and_hotwords(self):
        captured = {}

        class Segment:
            text = "测试"

        class FakeModel:
            @staticmethod
            def transcribe(path, **kwargs):
                captured["path"] = path
                captured.update(kwargs)
                return [Segment()], object()

        transcriber = main.WhisperTranscriber.__new__(
            main.WhisperTranscriber
        )
        transcriber.config = {
            "language": "zh",
            "beam_size": 1,
            "vad_filter": True,
            "initial_prompt": "以下内容使用简体中文。",
            "hotwords": "Codex project 汇报 汇总方案",
        }
        transcriber.model = FakeModel()

        result = transcriber.transcribe(Path("test.wav"))

        self.assertEqual(result, "测试")
        self.assertEqual(captured["initial_prompt"], "以下内容使用简体中文。")
        self.assertEqual(
            captured["hotwords"],
            "Codex project 汇报 汇总方案",
        )

    def test_transcriber_preserves_segment_boundaries(self):
        class Segment:
            def __init__(self, text):
                self.text = text

        class FakeModel:
            @staticmethod
            def transcribe(path, **kwargs):
                return [
                    Segment("先处理堂食"),
                    Segment("外卖订单先注释掉"),
                ], object()

        transcriber = main.WhisperTranscriber.__new__(
            main.WhisperTranscriber
        )
        transcriber.config = {
            "language": "zh",
            "beam_size": 1,
            "vad_filter": True,
        }
        transcriber.model = FakeModel()

        result = transcriber.transcribe(Path("test.wav"))

        self.assertEqual(result, "先处理堂食\n外卖订单先注释掉")

    def test_audio_recorder_passes_selected_input_device(self):
        stream = Mock()
        raw_input_stream = Mock(return_value=stream)
        sounddevice = types.SimpleNamespace(RawInputStream=raw_input_stream)
        recorder = main.AudioRecorder(
            {
                "sample_rate": 16000,
                "channels": 1,
                "device": 3,
            },
            Path("last.wav"),
        )

        with patch.dict(sys.modules, {"sounddevice": sounddevice}):
            recorder.start()

        self.assertEqual(raw_input_stream.call_args.kwargs["device"], 3)

    def test_voicepaste_app_uses_supplied_data_root_and_api_key(self):
        config = deepcopy(main.load_config())
        config["performance"]["warmup_on_start"] = False
        logger = Mock()

        with tempfile.TemporaryDirectory() as temp_dir:
            data_root = Path(temp_dir)
            with (
                patch.object(main, "AudioRecorder") as recorder_class,
                patch.object(main, "WhisperTranscriber"),
                patch.object(main, "DeepSeekPolisher") as polisher_class,
            ):
                main.VoicePasteApp(
                    config,
                    logger,
                    api_key="secret",
                    data_root=data_root,
                )

        self.assertEqual(
            recorder_class.call_args.args[1],
            data_root / "temp" / "last_recording.wav",
        )
        self.assertEqual(polisher_class.call_args.kwargs["api_key"], "secret")

    def test_voicepaste_app_notifies_state_changes(self):
        app = main.VoicePasteApp.__new__(main.VoicePasteApp)
        app.state = "idle"
        app.state_lock = main.threading.Lock()
        states = []
        app.on_state_change = states.append

        app._set_state("recording")

        self.assertEqual(app.state, "recording")
        self.assertEqual(states, ["recording"])

    def test_voicepaste_app_shutdown_stops_active_recording(self):
        app = main.VoicePasteApp.__new__(main.VoicePasteApp)
        app.state = "recording"
        app.state_lock = main.threading.Lock()
        app.on_state_change = None
        app.max_record_timer = Mock()
        app.recorder = Mock()

        app.shutdown()

        app.max_record_timer.cancel.assert_called_once_with()
        app.recorder.stop.assert_called_once_with()
        self.assertEqual(app.state, "idle")

    def test_processing_error_emits_visible_error_state(self):
        app = main.VoicePasteApp.__new__(main.VoicePasteApp)
        app.state = "processing"
        app.state_lock = main.threading.Lock()
        states = []
        app.on_state_change = states.append
        app.transcriber = Mock()
        app.transcriber.transcribe.side_effect = RuntimeError("broken ASR")
        app.logger = Mock()

        app._process_recording(Path("missing.wav"), 1.0)

        self.assertEqual(states[-2:], ["error", "idle"])

    def test_successful_processing_emits_final_text_once(self):
        app = main.VoicePasteApp.__new__(main.VoicePasteApp)
        app.state = "processing"
        app.state_lock = main.threading.Lock()
        app.on_state_change = None
        results = []
        app.on_result = results.append
        app.transcriber = Mock()
        app.transcriber.transcribe.return_value = "原始文本"
        app.polisher = Mock()
        app.polisher.polish.return_value = "最终文本"
        app.logger = Mock()
        app.config = {
            "paste": {
                "auto_paste": True,
                "paste_delay_ms": 150,
            }
        }

        with patch.object(main, "paste_text", return_value=0.1):
            app._process_recording(Path("recording.wav"), 1.0)

        self.assertEqual(results, ["最终文本"])

    def test_success_result_callback_runs_after_paste(self):
        events = []
        app = main.VoicePasteApp.__new__(main.VoicePasteApp)
        app.state = "processing"
        app.state_lock = main.threading.Lock()
        app.on_state_change = None
        app.on_result = lambda text: events.append(("result", text))
        app.transcriber = Mock()
        app.transcriber.transcribe.return_value = "測試文字"
        app.polisher = Mock()
        app.polisher.polish.return_value = "测试文字。"
        app.logger = Mock()
        app.config = {
            "paste": {
                "auto_paste": True,
                "paste_delay_ms": 0,
            }
        }

        with patch.object(
            main,
            "paste_text",
            side_effect=lambda *args, **kwargs: events.append(("paste", args[0]))
            or 0.01,
        ):
            app._process_recording(Path("recording.wav"), 1.0)

        self.assertEqual(
            events,
            [
                ("paste", "测试文字。"),
                ("result", "测试文字。"),
            ],
        )

    def test_project_config_uses_ctrl_l_toggle_hotkey(self):
        config = main.load_config()

        self.assertEqual(config["app"]["hotkey"], "ctrl+l")
        self.assertEqual(config["app"]["mode"], "toggle")

    def test_project_config_uses_small_model_and_power_llm_limits(self):
        config = main.load_config()

        self.assertEqual(config["asr"]["model"], "small")
        self.assertEqual(config["asr"]["device"], "cpu")
        self.assertEqual(config["asr"]["compute_type"], "int8")
        self.assertEqual(config["asr"]["beam_size"], 1)
        self.assertEqual(config["llm"]["max_tokens"], 1200)
        self.assertEqual(config["llm"]["timeout_seconds"], 15)
        self.assertTrue(config["llm"]["fallback_to_asr_on_error"])

    def test_extract_xml_prompt_returns_only_first_xml_block(self):
        markdown = (
            "# 用法\n不要发送这部分。\n\n"
            "```xml\n<role>Power</role>\n```\n\n"
            "## 设计依据\n也不要发送。\n"
        )

        prompt = main.extract_xml_prompt(markdown)

        self.assertEqual(prompt, "<role>Power</role>")

    def test_load_runtime_prompt_uses_power_prompt_and_dynamic_date(self):
        prompt = main.load_runtime_prompt(today=date(2026, 6, 21))

        self.assertTrue(prompt.startswith("<role>"))
        self.assertIn("<quality_dimensions>", prompt)
        self.assertIn("<precision>", prompt)
        self.assertIn("<density>", prompt)
        self.assertIn("<clarity>", prompt)
        self.assertIn("<output_directive>", prompt)
        self.assertIn("今天 → 2026-06-21", prompt)
        self.assertNotIn("今天 → 2026-05-14", prompt)
        self.assertNotIn("与 v3 的关键改动", prompt)
        self.assertNotIn("设计依据", prompt)

    def test_runtime_power_prompt_is_full_quality_prompt(self):
        prompt = main.load_runtime_prompt(today=date(2026, 6, 21))

        self.assertGreater(len(prompt), 4000)
        self.assertIn("不是只清理填充词，是主动提升表达质量", prompt)
        self.assertIn("你不是对话 AI，是文本润色器", prompt)
        self.assertIn("不主动加 Markdown 标题", prompt)

    def test_polish_falls_back_to_asr_on_error(self):
        class BrokenClient:
            class Chat:
                class Completions:
                    @staticmethod
                    def create(**kwargs):
                        raise ConnectionError("offline")

                completions = Completions()

            chat = Chat()

        config = {
            "model": "deepseek-v4-flash",
            "temperature": 0,
            "max_tokens": 300,
            "fallback_to_asr_on_error": True,
        }
        polisher = main.DeepSeekPolisher(
            config=config,
            system_prompt="系统提示",
            client=BrokenClient(),
        )

        with redirect_stdout(io.StringIO()):
            result = polisher.polish("纠错后文本")

        self.assertEqual(result, "纠错后文本")

    def test_resolve_project_path_keeps_relative_files_inside_root(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            resolved = main.resolve_project_path(root, "temp/last.wav")

        self.assertEqual(resolved, root / "temp" / "last.wav")

    def test_format_timings_contains_all_required_fields(self):
        output = main.format_timings(
            recording_seconds=1.25,
            asr_seconds=0.5,
            cleanup_seconds=0.01,
            llm_seconds=0.75,
            paste_seconds=0.1,
            total_seconds=2.6,
        )

        for field in (
            "recording_seconds",
            "asr_seconds",
            "cleanup_seconds",
            "llm_seconds",
            "paste_seconds",
            "total_seconds",
        ):
            self.assertIn(f"{field}=", output)

    def test_timeout_fallback_prints_required_notice(self):
        class APITimeoutError(Exception):
            pass

        class TimeoutClient:
            class Chat:
                class Completions:
                    @staticmethod
                    def create(**kwargs):
                        raise APITimeoutError("slow")

                completions = Completions()

            chat = Chat()

        polisher = main.DeepSeekPolisher(
            config={
                "model": "deepseek-v4-flash",
                "temperature": 0,
                "max_tokens": 300,
                "fallback_to_asr_on_error": True,
            },
            system_prompt="系统提示",
            client=TimeoutClient(),
        )
        captured = io.StringIO()

        with redirect_stdout(captured):
            result = polisher.polish("纠错后文本")

        self.assertEqual(result, "纠错后文本")
        self.assertIn(
            "LLM timeout, pasted ASR.",
            captured.getvalue(),
        )

    def test_create_openai_client_disables_sdk_retries(self):
        factory = Mock(return_value=object())
        config = {
            "base_url": "https://api.deepseek.com",
            "timeout_seconds": 5,
        }

        main.create_openai_client(config, "secret", client_factory=factory)

        factory.assert_called_once_with(
            api_key="secret",
            base_url="https://api.deepseek.com",
            timeout=5.0,
            max_retries=0,
        )

    def test_polish_explicitly_disables_thinking_mode(self):
        captured = {}

        class SuccessfulClient:
            class Chat:
                class Completions:
                    @staticmethod
                    def create(**kwargs):
                        captured.update(kwargs)
                        message = type("Message", (), {"content": "清理后文本"})()
                        choice = type("Choice", (), {"message": message})()
                        return type("Response", (), {"choices": [choice]})()

                completions = Completions()

            chat = Chat()

        polisher = main.DeepSeekPolisher(
            config={
                "model": "deepseek-v4-flash",
                "temperature": 0,
                "max_tokens": 300,
                "fallback_to_asr_on_error": True,
            },
            system_prompt="系统提示",
            client=SuccessfulClient(),
        )

        result = polisher.polish("纠错后文本")

        self.assertEqual(result, "清理后文本")
        self.assertEqual(
            captured["extra_body"],
            {"thinking": {"type": "disabled"}},
        )

    def test_parse_args_supports_cleanup_and_paste_delay(self):
        cleanup_args = main.parse_args(["--test-cleanup"])
        paste_args = main.parse_args(["--test-paste", "--delay", "7"])

        self.assertTrue(cleanup_args.test_cleanup)
        self.assertTrue(paste_args.test_paste)
        self.assertEqual(paste_args.delay, 7)

    def test_run_test_paste_copies_before_countdown_then_pastes(self):
        events = []

        result = main.run_test_paste(
            {"paste": {"paste_delay_ms": 150}},
            delay=3,
            clipboard_copy=lambda text: events.append(("copy", text)),
            hotkey=lambda *keys: events.append(("hotkey", keys)),
            sleep=lambda seconds: events.append(("sleep", seconds)),
            output=lambda text: events.append(("output", text)),
        )

        self.assertEqual(result, 0)
        self.assertEqual(events[0], ("copy", main.TEST_PASTE_TEXT))
        self.assertEqual(
            [event for event in events if event[0] == "output"],
            [
                (
                    "output",
                    "Paste test will run in 3 seconds. "
                    "Switch focus to your target input box now.",
                ),
                ("output", "3..."),
                ("output", "2..."),
                ("output", "1..."),
                ("output", "Pasted test text."),
            ],
        )
        self.assertEqual(events[-1], ("output", "Pasted test text."))
        self.assertIn(("hotkey", ("ctrl", "v")), events)

    def test_setup_logging_does_not_create_file_handler(self):
        logger = main.setup_logging(
            {
                "performance": {
                    "log_timings": True,
                    "log_transcript": False,
                }
            }
        )

        self.assertEqual(len(logger.handlers), 1)
        self.assertNotIsInstance(logger.handlers[0], main.logging.FileHandler)


if __name__ == "__main__":
    unittest.main()
