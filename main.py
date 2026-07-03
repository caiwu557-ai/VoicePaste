from __future__ import annotations

import argparse
import logging
import os
import re
import sys
import threading
import time
import wave
from datetime import date
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parent
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config.yaml"
POWER_PROMPT_SOURCE_PATH = PROJECT_ROOT / "prompts" / "prompt-v4-source.md"
TEST_LLM_TEXT = "請檢查當前的項目結構指讀文件不要修改任何內容先告訴我你看到了什麼"
TEST_CLEANUP_TEXT = (
    "警察当前目录结构，只读文本，不要修改任何内容，"
    "比如PowerShout，先告诉我你看到的什么。"
)
TEST_PASTE_TEXT = "VoicePaste paste test: 如果你看到这段文字，说明自动粘贴正常。"
MISSING_KEY_MESSAGE = (
    "Missing DEEPSEEK_API_KEY. Create .env from .env.example."
)


def resolve_project_path(project_root: Path, configured_path: str) -> Path:
    root = project_root.resolve()
    candidate = Path(configured_path)
    if not candidate.is_absolute():
        candidate = root / candidate
    candidate = candidate.resolve()
    if candidate != root and root not in candidate.parents:
        raise ValueError(f"Configured path must stay inside project: {configured_path}")
    return candidate


def load_config(path: Path = DEFAULT_CONFIG_PATH) -> dict[str, Any]:
    try:
        import yaml
    except ImportError as exc:
        raise RuntimeError(
            "Missing dependency PyYAML. Install requirements.txt in .venv."
        ) from exc

    with path.open("r", encoding="utf-8") as handle:
        config = yaml.safe_load(handle)
    if not isinstance(config, dict):
        raise ValueError("config.yaml must contain a YAML mapping.")
    return config


def extract_xml_prompt(markdown: str) -> str:
    match = re.search(
        r"```xml\s*(.*?)\s*```",
        markdown,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if match is None or not match.group(1).strip():
        raise ValueError("Power prompt source has no non-empty XML block.")
    return match.group(1).strip()


def load_runtime_prompt(
    path: Path = POWER_PROMPT_SOURCE_PATH,
    *,
    today: date | None = None,
) -> str:
    source = path.read_text(encoding="utf-8")
    prompt = extract_xml_prompt(source)
    current_date = (today or date.today()).isoformat()
    return re.sub(
        r"今天\s*→\s*\d{4}-\d{2}-\d{2}",
        f"今天 → {current_date}",
        prompt,
    )


def load_environment() -> None:
    try:
        from dotenv import load_dotenv
    except ImportError as exc:
        raise RuntimeError(
            "Missing dependency python-dotenv. Install requirements.txt in .venv."
        ) from exc
    load_dotenv(PROJECT_ROOT / ".env")


def require_api_key() -> str:
    api_key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if not api_key or api_key == "your_api_key_here":
        raise RuntimeError(MISSING_KEY_MESSAGE)
    return api_key


def build_llm_messages(
    system_prompt: str,
    transcript: str,
) -> list[dict[str, str]]:
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": f"TRANSCRIPT: {transcript}"},
    ]


def convert_to_simplified(text: str) -> str:
    try:
        import opencc
    except ImportError as exc:
        raise RuntimeError(
            "Missing dependency OpenCC. Install requirements.txt in .venv."
        ) from exc
    converter = opencc.OpenCC("t2s.json")
    return converter.convert(text)


def clean_asr_text(text: str) -> str:
    return convert_to_simplified(text)


def format_timings(
    *,
    recording_seconds: float,
    asr_seconds: float,
    cleanup_seconds: float,
    llm_seconds: float,
    paste_seconds: float,
    total_seconds: float,
) -> str:
    return (
        f"recording_seconds={recording_seconds:.3f} "
        f"asr_seconds={asr_seconds:.3f} "
        f"cleanup_seconds={cleanup_seconds:.3f} "
        f"llm_seconds={llm_seconds:.3f} "
        f"paste_seconds={paste_seconds:.3f} "
        f"total_seconds={total_seconds:.3f}"
    )


def setup_logging(config: dict[str, Any]) -> logging.Logger:
    logger = logging.getLogger("voicepaste")
    for handler in logger.handlers:
        handler.close()
    logger.handlers.clear()
    logger.setLevel(logging.INFO)
    logger.propagate = False

    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(console)

    return logger


def create_openai_client(
    config: dict[str, Any],
    api_key: str,
    *,
    client_factory: Any | None = None,
) -> Any:
    if client_factory is None:
        try:
            from openai import OpenAI
        except ImportError as exc:
            raise RuntimeError(
                "Missing dependency openai. Install requirements.txt in .venv."
            ) from exc
        client_factory = OpenAI
    return client_factory(
        api_key=api_key,
        base_url=config["base_url"],
        timeout=float(config["timeout_seconds"]),
        max_retries=0,
    )


class DeepSeekPolisher:
    def __init__(
        self,
        *,
        config: dict[str, Any],
        system_prompt: str,
        client: Any | None = None,
        api_key: str | None = None,
    ) -> None:
        self.config = config
        self.system_prompt = system_prompt
        if client is None:
            client = create_openai_client(
                config,
                api_key or require_api_key(),
            )
        self.client = client

    def polish(self, transcript: str) -> str:
        try:
            response = self.client.chat.completions.create(
                model=self.config["model"],
                messages=build_llm_messages(self.system_prompt, transcript),
                temperature=self.config["temperature"],
                max_tokens=self.config["max_tokens"],
                stream=False,
                extra_body={"thinking": {"type": "disabled"}},
            )
            content = response.choices[0].message.content
            if not content or not content.strip():
                raise ValueError("LLM returned empty text.")
            return content.strip()
        except Exception as exc:
            if not self.config.get(
                "fallback_to_asr_on_error",
                True,
            ):
                raise
            if "timeout" in type(exc).__name__.lower():
                print("LLM timeout, pasted ASR.")
            else:
                print(f"LLM error, pasted ASR: {type(exc).__name__}")
            return transcript


class WhisperTranscriber:
    def __init__(self, config: dict[str, Any]) -> None:
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise RuntimeError(
                "Missing dependency faster-whisper. Install requirements.txt in .venv."
            ) from exc

        model_dir = PROJECT_ROOT / "models"
        model_dir.mkdir(parents=True, exist_ok=True)
        self.config = config
        self.model = WhisperModel(
            config["model"],
            device=config["device"],
            compute_type=config["compute_type"],
            download_root=str(model_dir),
        )

    def transcribe(self, wav_path: Path) -> str:
        segments, _ = self.model.transcribe(
            str(wav_path),
            language=self.config["language"],
            beam_size=int(self.config["beam_size"]),
            vad_filter=bool(self.config["vad_filter"]),
            initial_prompt=self.config.get("initial_prompt"),
            hotwords=self.config.get("hotwords"),
        )
        return "\n".join(
            segment.text.strip()
            for segment in segments
            if segment.text.strip()
        )

    def warmup(self, sample_rate: int, warmup_path: Path) -> None:
        warmup_path.parent.mkdir(parents=True, exist_ok=True)
        frame_count = max(1, int(sample_rate * 0.15))
        with wave.open(str(warmup_path), "wb") as wav_file:
            wav_file.setnchannels(1)
            wav_file.setsampwidth(2)
            wav_file.setframerate(sample_rate)
            wav_file.writeframes(b"\x00\x00" * frame_count)
        segments, _ = self.model.transcribe(
            str(warmup_path),
            language=self.config["language"],
            beam_size=1,
            vad_filter=False,
        )
        list(segments)


class AudioRecorder:
    def __init__(self, config: dict[str, Any], output_path: Path) -> None:
        self.config = config
        self.output_path = output_path
        self._stream: Any | None = None
        self._frames: list[bytes] = []
        self._started_at = 0.0

    def start(self) -> None:
        try:
            import sounddevice as sd
        except ImportError as exc:
            raise RuntimeError(
                "Missing dependency sounddevice. Install requirements.txt in .venv."
            ) from exc

        self._frames = []
        self._started_at = time.perf_counter()

        def callback(
            indata: Any,
            frames: int,
            callback_time: Any,
            status: Any,
        ) -> None:
            if status:
                print(f"Audio status: {status}")
            self._frames.append(bytes(indata))

        self._stream = sd.RawInputStream(
            samplerate=int(self.config["sample_rate"]),
            channels=int(self.config["channels"]),
            device=self.config.get("device"),
            dtype="int16",
            callback=callback,
        )
        self._stream.start()

    def stop(self) -> tuple[Path, float]:
        if self._stream is None:
            raise RuntimeError("Recorder is not running.")
        self._stream.stop()
        self._stream.close()
        self._stream = None
        recording_seconds = time.perf_counter() - self._started_at

        self.output_path.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(self.output_path), "wb") as wav_file:
            wav_file.setnchannels(int(self.config["channels"]))
            wav_file.setsampwidth(2)
            wav_file.setframerate(int(self.config["sample_rate"]))
            wav_file.writeframes(b"".join(self._frames))
        self._frames = []
        return self.output_path, recording_seconds


def paste_text(
    text: str,
    *,
    auto_paste: bool,
    paste_delay_ms: int,
) -> float:
    try:
        import pyautogui
        import pyperclip
    except ImportError as exc:
        raise RuntimeError(
            "Missing paste dependencies. Install requirements.txt in .venv."
        ) from exc

    started_at = time.perf_counter()
    pyperclip.copy(text)
    if auto_paste:
        time.sleep(max(0, paste_delay_ms) / 1000)
        pyautogui.hotkey("ctrl", "v")
    return time.perf_counter() - started_at


def play_beep(frequency: int) -> None:
    try:
        import winsound

        winsound.Beep(frequency, 80)
    except Exception:
        pass


def pretty_hotkey(hotkey: str) -> str:
    return "+".join(part.capitalize() for part in hotkey.split("+"))


class VoicePasteApp:
    def __init__(
        self,
        config: dict[str, Any],
        logger: logging.Logger,
        *,
        api_key: str | None = None,
        data_root: Path = PROJECT_ROOT,
        on_state_change: Any | None = None,
        on_result: Any | None = None,
    ) -> None:
        self.config = config
        self.logger = logger
        self.state = "idle"
        self.state_lock = threading.Lock()
        self.on_state_change = on_state_change
        self.on_result = on_result
        self.max_record_timer: threading.Timer | None = None

        wav_path = resolve_project_path(
            data_root,
            config["audio"]["temp_wav"],
        )
        self.recorder = AudioRecorder(config["audio"], wav_path)

        self.logger.info("Loading faster-whisper model...")
        self.transcriber = WhisperTranscriber(config["asr"])
        self.logger.info("faster-whisper model loaded.")

        if config["performance"].get("warmup_on_start", True):
            warmup_started = time.perf_counter()
            self.transcriber.warmup(
                int(config["audio"]["sample_rate"]),
                data_root / "temp" / "warmup.wav",
            )
            self.logger.info(
                "ASR warmup_seconds=%.3f",
                time.perf_counter() - warmup_started,
            )

        self.polisher = DeepSeekPolisher(
            config=config["llm"],
            system_prompt=load_runtime_prompt(),
            api_key=api_key or require_api_key(),
        )

    def _set_state(self, state: str) -> None:
        with self.state_lock:
            self.state = state
        if self.on_state_change is not None:
            self.on_state_change(state)

    def shutdown(self) -> None:
        if self.max_record_timer is not None:
            self.max_record_timer.cancel()
        with self.state_lock:
            recording = self.state == "recording"
        if recording:
            self.recorder.stop()
        self._set_state("idle")

    def toggle(self) -> None:
        with self.state_lock:
            state = self.state
        if state == "idle":
            self.start_recording()
        elif state == "recording":
            self.stop_recording()
        else:
            self.logger.info("VoicePaste is processing. Hotkey ignored.")

    def start_recording(self) -> None:
        with self.state_lock:
            if self.state != "idle":
                return
            self.state = "starting"
        try:
            self.recorder.start()
        except Exception:
            self.logger.exception("Could not start recording.")
            self._set_state("error")
            self._set_state("idle")
            return

        self._set_state("recording")
        if self.config["app"].get("beep", True):
            play_beep(880)
        self.logger.info("Recording started. Press the hotkey again to stop.")

        max_seconds = float(self.config["audio"]["max_record_seconds"])
        self.max_record_timer = threading.Timer(
            max_seconds,
            self._stop_at_limit,
        )
        self.max_record_timer.daemon = True
        self.max_record_timer.start()

    def _stop_at_limit(self) -> None:
        self.logger.info("Maximum recording time reached; stopping.")
        self.stop_recording()

    def stop_recording(self) -> None:
        with self.state_lock:
            if self.state != "recording":
                return
            self.state = "processing"
        if self.on_state_change is not None:
            self.on_state_change("processing")
        if self.max_record_timer is not None:
            self.max_record_timer.cancel()
            self.max_record_timer = None
        if self.config["app"].get("beep", True):
            play_beep(660)

        try:
            wav_path, recording_seconds = self.recorder.stop()
        except Exception:
            self.logger.exception("Could not stop recording.")
            self._set_state("error")
            self._set_state("idle")
            return

        self.logger.info("Recording stopped. Processing...")
        worker = threading.Thread(
            target=self._process_recording,
            args=(wav_path, recording_seconds),
            daemon=True,
        )
        worker.start()

    def _process_recording(
        self,
        wav_path: Path,
        recording_seconds: float,
    ) -> None:
        process_started = time.perf_counter()
        asr_seconds = 0.0
        cleanup_seconds = 0.0
        llm_seconds = 0.0
        paste_seconds = 0.0
        try:
            started = time.perf_counter()
            transcript = self.transcriber.transcribe(wav_path)
            asr_seconds = time.perf_counter() - started
            if not transcript:
                self.logger.info("No speech detected.")
                return
            print(f"Raw ASR: {transcript}")

            started = time.perf_counter()
            cleaned_transcript = clean_asr_text(transcript)
            cleanup_seconds = time.perf_counter() - started
            print(f"Simplified ASR: {cleaned_transcript}")

            started = time.perf_counter()
            final_text = self.polisher.polish(cleaned_transcript)
            llm_seconds = time.perf_counter() - started
            print(f"Final text: {final_text}")

            paste_seconds = paste_text(
                final_text,
                auto_paste=bool(self.config["paste"]["auto_paste"]),
                paste_delay_ms=int(self.config["paste"]["paste_delay_ms"]),
            )
            if self.on_result is not None:
                self.on_result(final_text)
            total_seconds = time.perf_counter() - process_started
            timings = format_timings(
                recording_seconds=recording_seconds,
                asr_seconds=asr_seconds,
                cleanup_seconds=cleanup_seconds,
                llm_seconds=llm_seconds,
                paste_seconds=paste_seconds,
                total_seconds=total_seconds,
            )
            self.logger.info(timings)

            bottleneck_name, bottleneck_value = max(
                (
                    ("asr", asr_seconds),
                    ("cleanup", cleanup_seconds),
                    ("llm", llm_seconds),
                    ("paste", paste_seconds),
                ),
                key=lambda item: item[1],
            )
            self.logger.info(
                "bottleneck=%s bottleneck_seconds=%.3f",
                bottleneck_name,
                bottleneck_value,
            )
        except Exception:
            self.logger.exception("Processing failed.")
            self._set_state("error")
        finally:
            self._set_state("idle")
            self.logger.info("VoicePaste ready.")


def run_test_llm(config: dict[str, Any]) -> int:
    load_environment()
    polisher = DeepSeekPolisher(
        config=config["llm"],
        system_prompt=load_runtime_prompt(),
        api_key=require_api_key(),
    )
    started = time.perf_counter()
    result = polisher.polish(TEST_LLM_TEXT)
    elapsed = time.perf_counter() - started
    print(result)
    print(f"llm_seconds={elapsed:.3f}")
    return 0


def run_test_cleanup(config: dict[str, Any]) -> int:
    load_environment()
    print(f"Raw ASR: {TEST_CLEANUP_TEXT}")
    started = time.perf_counter()
    cleaned = clean_asr_text(TEST_CLEANUP_TEXT)
    cleanup_seconds = time.perf_counter() - started
    print(f"Simplified ASR: {cleaned}")

    polisher = DeepSeekPolisher(
        config=config["llm"],
        system_prompt=load_runtime_prompt(),
        api_key=require_api_key(),
    )
    started = time.perf_counter()
    final_text = polisher.polish(cleaned)
    llm_seconds = time.perf_counter() - started
    print(f"Final text: {final_text}")
    print(f"cleanup_seconds={cleanup_seconds:.3f}")
    print(f"llm_seconds={llm_seconds:.3f}")
    return 0


def run_test_paste(
    config: dict[str, Any],
    *,
    delay: int = 5,
    clipboard_copy: Any | None = None,
    hotkey: Any | None = None,
    sleep: Any = time.sleep,
    output: Any = print,
) -> int:
    if clipboard_copy is None or hotkey is None:
        try:
            import pyautogui
            import pyperclip
        except ImportError as exc:
            raise RuntimeError(
                "Missing paste dependencies. Install requirements.txt in .venv."
            ) from exc
        clipboard_copy = clipboard_copy or pyperclip.copy
        hotkey = hotkey or pyautogui.hotkey

    clipboard_copy(TEST_PASTE_TEXT)
    output(
        f"Paste test will run in {delay} seconds. "
        "Switch focus to your target input box now."
    )
    for remaining in range(delay, 0, -1):
        output(f"{remaining}...")
        sleep(1)
    hotkey("ctrl", "v")
    output("Pasted test text.")
    return 0


def run_normal(config: dict[str, Any]) -> int:
    load_environment()
    require_api_key()
    logger = setup_logging(config)
    app = VoicePasteApp(config, logger)
    try:
        import keyboard
    except ImportError as exc:
        raise RuntimeError(
            "Missing dependency keyboard. Install requirements.txt in .venv."
        ) from exc

    hotkey = config["app"]["hotkey"]
    keyboard.add_hotkey(hotkey, app.toggle, suppress=False)
    print(
        "VoicePaste ready. Press "
        f"{pretty_hotkey(hotkey)} to start/stop recording."
    )
    try:
        keyboard.wait()
    except KeyboardInterrupt:
        print("VoicePaste stopped.")
    finally:
        keyboard.unhook_all_hotkeys()
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="VoicePaste voice input tool")
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--test-llm",
        action="store_true",
        help="Send a fixed transcript to DeepSeek without recording.",
    )
    group.add_argument(
        "--test-paste",
        action="store_true",
        help="Paste fixed text into the focused window.",
    )
    group.add_argument(
        "--test-cleanup",
        action="store_true",
        help="Run simplified-ASR and DeepSeek cleanup.",
    )
    parser.add_argument(
        "--delay",
        type=int,
        default=5,
        help="Countdown seconds before --test-paste (default: 5).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        config = load_config()
        if args.test_llm:
            return run_test_llm(config)
        if args.test_cleanup:
            return run_test_cleanup(config)
        if args.test_paste:
            return run_test_paste(config, delay=max(0, args.delay))
        return run_normal(config)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("VoicePaste stopped.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
