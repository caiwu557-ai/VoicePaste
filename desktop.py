from __future__ import annotations

import ctypes
import logging
import logging.handlers
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from copy import deepcopy
from ctypes import wintypes
from datetime import datetime
from pathlib import Path
from typing import Any

import main


USER_ROOT = Path(os.environ.get("LOCALAPPDATA", main.PROJECT_ROOT)) / "VoicePaste"
USER_CONFIG = USER_ROOT / "config.yaml"
CREDENTIALS = USER_ROOT / "credentials.dat"
LOG_PATH = USER_ROOT / "voicepaste.log"
SUPPORTED_MODELS = {"deepseek-v4-flash", "deepseek-v4-pro"}
CRYPTPROTECT_UI_FORBIDDEN = 0x1
HISTORY_TIME_FONT = ("Microsoft YaHei UI", 11)
HISTORY_TEXT_FONT = ("Microsoft YaHei UI", 18)


class DataBlob(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD),
        ("data", ctypes.POINTER(ctypes.c_char)),
    ]


def _blob(value: bytes) -> tuple[DataBlob, Any]:
    buffer = ctypes.create_string_buffer(value)
    return (
        DataBlob(len(value), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char))),
        buffer,
    )


def protect(value: str) -> bytes:
    if sys.platform != "win32":
        raise RuntimeError("DPAPI is only available on Windows.")
    source, source_buffer = _blob(value.encode("utf-8"))
    encrypted = DataBlob()
    if not ctypes.windll.crypt32.CryptProtectData(
        ctypes.byref(source),
        "VoicePaste",
        None,
        None,
        None,
        CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(encrypted),
    ):
        raise ctypes.WinError()
    try:
        return ctypes.string_at(encrypted.data, encrypted.size)
    finally:
        ctypes.windll.kernel32.LocalFree(encrypted.data)
        del source_buffer


def unprotect(value: bytes) -> str:
    if sys.platform != "win32":
        raise RuntimeError("DPAPI is only available on Windows.")
    source, source_buffer = _blob(value)
    decrypted = DataBlob()
    if not ctypes.windll.crypt32.CryptUnprotectData(
        ctypes.byref(source),
        None,
        None,
        None,
        None,
        CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(decrypted),
    ):
        raise ctypes.WinError()
    try:
        return ctypes.string_at(decrypted.data, decrypted.size).decode("utf-8")
    finally:
        ctypes.windll.kernel32.LocalFree(decrypted.data)
        del source_buffer


def validate_settings(settings: dict[str, Any]) -> None:
    if not str(settings.get("hotkey", "")).strip():
        raise ValueError("hotkey is required")
    if settings.get("model") not in SUPPORTED_MODELS:
        raise ValueError("model is invalid")
    if not str(settings.get("api_key", "")).strip():
        raise ValueError("api_key is required")
    if int(settings.get("max_record_seconds", 0)) <= 0:
        raise ValueError("max_record_seconds must be positive")
    device = settings.get("device")
    if device is not None and (not isinstance(device, int) or device < 0):
        raise ValueError("device is invalid")


def ensure_user_config(
    source: Path = main.DEFAULT_CONFIG_PATH,
    target: Path = USER_CONFIG,
) -> Path:
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    return target


def save_api_key(value: str, path: Path = CREDENTIALS) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        dir=path.parent,
        delete=False,
    ) as handle:
        handle.write(protect(value))
        temporary = Path(handle.name)
    os.replace(temporary, path)


def load_api_key(path: Path = CREDENTIALS) -> str:
    return unprotect(path.read_bytes()) if path.exists() else ""


def save_config(config: dict[str, Any], path: Path = USER_CONFIG) -> None:
    import yaml

    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        dir=path.parent,
        delete=False,
    ) as handle:
        yaml.safe_dump(config, handle, allow_unicode=True, sort_keys=False)
        temporary = Path(handle.name)
    os.replace(temporary, path)


def apply_settings(
    config: dict[str, Any],
    settings: dict[str, Any],
) -> dict[str, Any]:
    updated = deepcopy(config)
    updated["app"]["hotkey"] = settings["hotkey"]
    updated["app"]["beep"] = bool(settings["beep"])
    updated["audio"]["max_record_seconds"] = int(
        settings["max_record_seconds"]
    )
    updated["audio"]["device"] = settings["device"]
    updated["llm"]["model"] = settings["model"]
    updated["paste"]["auto_paste"] = bool(settings["auto_paste"])
    return updated


def setup_desktop_logger(path: Path = LOG_PATH) -> logging.Logger:
    path.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("voicepaste")
    for old_handler in logger.handlers:
        old_handler.close()
    logger.handlers.clear()
    logger.setLevel(logging.INFO)
    logger.propagate = False
    handler = logging.handlers.RotatingFileHandler(
        path,
        maxBytes=1_000_000,
        backupCount=1,
        encoding="utf-8",
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
    return logger


class DesktopApp:
    COLORS = {
        "loading": "#94a3b8",
        "idle": "#ffffff",
        "recording": "#ffffff",
        "recording_dim": "#64748b",
        "processing": "#f59e0b",
        "success": "#22c55e",
        "failure": "#ef4444",
        "paused": "#94a3b8",
        "startup_error": "#000000",
    }

    def __init__(self) -> None:
        import tkinter as tk

        ensure_user_config()
        self.config = main.load_config(USER_CONFIG)
        self.api_key = load_api_key()
        self.logger = setup_desktop_logger()
        self.engine: main.VoicePasteApp | None = None
        self.hotkey_handle: Any | None = None
        self.icon: Any | None = None
        self.settings_window: Any | None = None
        self.history_window: Any | None = None
        self.history_container: Any | None = None
        self.records: list[dict[str, str]] = []
        self.paused = False
        self.exiting = False
        self.previous_state = "loading"
        self.tray_state = "loading"
        self.blink_job: Any | None = None
        self.blink_on = True
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.protocol("WM_DELETE_WINDOW", self.root.withdraw)

    def _make_icon(self, state: str) -> Any:
        from PIL import Image, ImageDraw

        image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        draw.ellipse(
            (20, 8, 44, 32),
            fill=self.COLORS.get(state, self.COLORS["idle"]),
        )
        draw.rounded_rectangle((27, 30, 37, 48), radius=4, fill="#e2e8f0")
        draw.rectangle((20, 53, 44, 58), fill="#e2e8f0")
        draw.rectangle((29, 46, 35, 54), fill="#e2e8f0")
        if state == "startup_error":
            draw.line((26, 14, 38, 26), fill="#ffffff", width=3)
            draw.line((38, 14, 26, 26), fill="#ffffff", width=3)
        return image

    def _set_tray_state(self, state: str) -> None:
        self.tray_state = state
        if state != "recording":
            self._cancel_blink()
        if self.icon is not None:
            self.icon.icon = self._make_icon(state)
            self.icon.title = f"VoicePaste - {state}"
        if state == "recording" and hasattr(self, "root"):
            self._cancel_blink()
            self.blink_on = True
            self.blink_job = self.root.after(500, self._blink_recording)

    def _cancel_blink(self) -> None:
        job = getattr(self, "blink_job", None)
        if job is not None and hasattr(self, "root"):
            try:
                self.root.after_cancel(job)
            except Exception:
                pass
        self.blink_job = None

    def _blink_recording(self) -> None:
        if self.tray_state != "recording":
            return
        self.blink_on = not self.blink_on
        if self.icon is not None:
            state = "recording" if self.blink_on else "recording_dim"
            self.icon.icon = self._make_icon(state)
        self.blink_job = self.root.after(500, self._blink_recording)

    def _restore_ready(self, expected_state: str) -> None:
        if self.tray_state == expected_state and not self.paused:
            self._set_tray_state("idle")

    def _engine_state_changed(self, state: str) -> None:
        if self.exiting:
            return
        previous = self.previous_state
        if self.paused:
            self._set_tray_state("paused")
        elif state == "error":
            self._set_tray_state("failure")
            if hasattr(self, "root"):
                self.root.after(4000, self._restore_ready, "failure")
        elif state == "idle" and previous == "processing":
            self._set_tray_state("success")
            if hasattr(self, "root"):
                self.root.after(2000, self._restore_ready, "success")
        elif state == "idle" and previous == "error":
            pass
        else:
            self._set_tray_state(state)
        self.previous_state = state

    def _queue_result(self, text: str) -> None:
        self.root.after(0, self._record_result, text)

    def _record_result(self, text: str) -> None:
        self.records.insert(
            0,
            {
                "time": datetime.now().strftime("%H:%M:%S"),
                "text": text,
            },
        )
        self._refresh_history()

    def _toggle_from_hotkey(self) -> None:
        if not self.paused and self.engine is not None:
            self.engine.toggle()

    def _start_engine(self) -> None:
        def worker() -> None:
            try:
                import keyboard

                self._set_tray_state("loading")
                self.engine = main.VoicePasteApp(
                    self.config,
                    self.logger,
                    api_key=self.api_key,
                    data_root=USER_ROOT,
                    on_state_change=self._engine_state_changed,
                    on_result=self._queue_result,
                )
                self.hotkey_handle = keyboard.add_hotkey(
                    self.config["app"]["hotkey"],
                    self._toggle_from_hotkey,
                    suppress=False,
                )
                self._set_tray_state("idle")
            except Exception as exc:
                self.logger.exception("Desktop startup failed: %s", type(exc).__name__)
                self._set_tray_state("startup_error")
                self.root.after(
                    0,
                    lambda: self._show_error(
                        "VoicePaste 启动失败",
                        f"{type(exc).__name__}: {exc}",
                    ),
                )

        threading.Thread(target=worker, daemon=True).start()

    def _show_error(self, title: str, message: str) -> None:
        from tkinter import messagebox

        messagebox.showerror(title, message, parent=self.settings_window)

    def toggle_pause(self) -> None:
        self.paused = not self.paused
        state = "paused"
        if not self.paused:
            state = self.engine.state if self.engine is not None else "loading"
        self._set_tray_state(state)

    def _microphones(self) -> list[tuple[int, str]]:
        import sounddevice as sd

        return [
            (index, str(device["name"]))
            for index, device in enumerate(sd.query_devices())
            if int(device["max_input_channels"]) > 0
        ]

    def open_settings(self) -> None:
        import tkinter as tk
        from tkinter import ttk

        if self.settings_window is not None and self.settings_window.winfo_exists():
            self.settings_window.deiconify()
            self.settings_window.lift()
            return

        window = tk.Toplevel(self.root)
        window.title("VoicePaste 设置")
        window.resizable(False, False)
        window.protocol("WM_DELETE_WINDOW", window.withdraw)
        self.settings_window = window

        frame = ttk.Frame(window, padding=16)
        frame.grid()
        api_key = tk.StringVar(value=self.api_key)
        model = tk.StringVar(value=self.config["llm"]["model"])
        hotkey = tk.StringVar(value=self.config["app"]["hotkey"])
        seconds = tk.StringVar(
            value=str(self.config["audio"]["max_record_seconds"])
        )
        auto_paste = tk.BooleanVar(value=self.config["paste"]["auto_paste"])
        beep = tk.BooleanVar(value=self.config["app"].get("beep", True))
        status = tk.StringVar(value="")

        microphones = self._microphones()
        microphone_labels = {
            f"{index}: {name}": index for index, name in microphones
        }
        configured_device = self.config["audio"].get("device")
        selected_microphone = next(
            (
                label
                for label, index in microphone_labels.items()
                if index == configured_device
            ),
            next(iter(microphone_labels), ""),
        )
        microphone = tk.StringVar(value=selected_microphone)

        rows = [
            ("DeepSeek API key", ttk.Entry(frame, textvariable=api_key, width=42, show="•")),
            (
                "模型",
                ttk.Combobox(
                    frame,
                    textvariable=model,
                    values=sorted(SUPPORTED_MODELS),
                    state="readonly",
                    width=39,
                ),
            ),
            ("快捷键", ttk.Entry(frame, textvariable=hotkey, width=42)),
            (
                "麦克风",
                ttk.Combobox(
                    frame,
                    textvariable=microphone,
                    values=list(microphone_labels),
                    state="readonly",
                    width=39,
                ),
            ),
            ("最长录音（秒）", ttk.Spinbox(frame, from_=1, to=3600, textvariable=seconds, width=40)),
        ]
        for row, (label, widget) in enumerate(rows):
            ttk.Label(frame, text=label).grid(
                row=row,
                column=0,
                sticky="w",
                padx=(0, 12),
                pady=5,
            )
            widget.grid(row=row, column=1, sticky="ew", pady=5)

        ttk.Checkbutton(frame, text="自动粘贴", variable=auto_paste).grid(
            row=5, column=1, sticky="w", pady=4
        )
        ttk.Checkbutton(frame, text="提示音", variable=beep).grid(
            row=6, column=1, sticky="w", pady=4
        )
        ttk.Label(frame, textvariable=status, foreground="#475569").grid(
            row=7, column=0, columnspan=2, sticky="w", pady=(8, 4)
        )

        def collect() -> dict[str, Any]:
            settings = {
                "api_key": api_key.get().strip(),
                "model": model.get(),
                "hotkey": hotkey.get().strip().lower(),
                "device": microphone_labels.get(microphone.get()),
                "max_record_seconds": int(seconds.get()),
                "auto_paste": auto_paste.get(),
                "beep": beep.get(),
            }
            validate_settings(settings)
            return settings

        def test_api() -> None:
            try:
                settings = collect()
            except Exception as exc:
                self._show_error("设置无效", str(exc))
                return
            status.set("正在测试 DeepSeek…")

            def worker() -> None:
                try:
                    llm_config = deepcopy(self.config["llm"])
                    llm_config["model"] = settings["model"]
                    llm_config["fallback_to_asr_on_error"] = False
                    polisher = main.DeepSeekPolisher(
                        config=llm_config,
                        system_prompt=main.load_runtime_prompt(),
                        api_key=settings["api_key"],
                    )
                    result = polisher.polish("請把這句轉成簡體中文。")
                    message = f"连接成功：{result}"
                except Exception as exc:
                    message = f"测试失败：{type(exc).__name__}"
                self.root.after(0, lambda: status.set(message))

            threading.Thread(target=worker, daemon=True).start()

        def save() -> None:
            from tkinter import messagebox

            try:
                settings = collect()
                updated = apply_settings(self.config, settings)
                save_config(updated)
                save_api_key(settings["api_key"])
            except Exception as exc:
                self._show_error("保存失败", str(exc))
                return
            if messagebox.askyesno(
                "设置已保存",
                "需要重启 VoicePaste 才能应用设置。现在重启吗？",
                parent=window,
            ):
                self.restart()

        buttons = ttk.Frame(frame)
        buttons.grid(row=8, column=0, columnspan=2, sticky="e", pady=(12, 0))
        ttk.Button(buttons, text="测试 API", command=test_api).grid(
            row=0, column=0, padx=(0, 8)
        )
        ttk.Button(buttons, text="保存并重启", command=save).grid(
            row=0, column=1
        )

    def open_history(self) -> None:
        import tkinter as tk
        from tkinter import ttk

        if self.history_window is not None and self.history_window.winfo_exists():
            self.history_window.deiconify()
            self.history_window.lift()
            return

        window = tk.Toplevel(self.root)
        window.title("VoicePaste 转录记录")
        window.geometry("720x520")
        window.minsize(520, 360)
        window.protocol("WM_DELETE_WINDOW", window.withdraw)
        self.history_window = window

        outer = ttk.Frame(window, padding=12)
        outer.pack(fill="both", expand=True)
        canvas = tk.Canvas(outer, highlightthickness=0)
        scrollbar = ttk.Scrollbar(
            outer,
            orient="vertical",
            command=canvas.yview,
        )
        self.history_container = ttk.Frame(canvas)
        canvas_window = canvas.create_window(
            (0, 0),
            window=self.history_container,
            anchor="nw",
        )
        canvas.configure(yscrollcommand=scrollbar.set)
        self.history_container.bind(
            "<Configure>",
            lambda event: canvas.configure(scrollregion=canvas.bbox("all")),
        )
        canvas.bind(
            "<Configure>",
            lambda event: canvas.itemconfigure(
                canvas_window,
                width=event.width,
            ),
        )
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        self._refresh_history()

    def _refresh_history(self) -> None:
        if self.history_container is None:
            return
        from tkinter import ttk
        import pyperclip

        for child in self.history_container.winfo_children():
            child.destroy()
        if not self.records:
            ttk.Label(
                self.history_container,
                text="本次运行还没有转录记录。",
                foreground="#64748b",
            ).pack(anchor="w", padx=8, pady=8)
            return

        for record in self.records:
            card = ttk.Frame(self.history_container, padding=10)
            card.pack(fill="x", padx=4, pady=5)
            ttk.Label(
                card,
                text=record["time"],
                font=HISTORY_TIME_FONT,
                foreground="#64748b",
            ).grid(row=0, column=0, sticky="w")
            ttk.Button(
                card,
                text="复制",
                command=lambda text=record["text"]: pyperclip.copy(text),
            ).grid(row=0, column=1, sticky="e")
            ttk.Label(
                card,
                text=record["text"],
                font=HISTORY_TEXT_FONT,
                wraplength=580,
                justify="left",
            ).grid(
                row=1,
                column=0,
                columnspan=2,
                sticky="ew",
                pady=(8, 0),
            )
            card.columnconfigure(0, weight=1)

    def restart(self) -> None:
        if getattr(sys, "frozen", False):
            command = [sys.executable, *sys.argv[1:]]
        else:
            command = [sys.executable, str(Path(__file__).resolve()), *sys.argv[1:]]
        subprocess.Popen(command)
        self.quit()

    def quit(self) -> None:
        self.exiting = True
        try:
            import keyboard

            if self.hotkey_handle is not None:
                keyboard.remove_hotkey(self.hotkey_handle)
        except Exception:
            pass
        if self.engine is not None:
            try:
                self.engine.shutdown()
            except Exception:
                self.logger.exception("Shutdown failed.")
        if self.icon is not None:
            self.icon.stop()
        self.root.quit()

    def run(self) -> None:
        import pystray

        menu = pystray.Menu(
            pystray.MenuItem(
                "转录记录",
                lambda icon, item: self.root.after(0, self.open_history),
                default=True,
            ),
            pystray.MenuItem(
                "设置",
                lambda icon, item: self.root.after(0, self.open_settings),
            ),
            pystray.MenuItem(
                "暂停/恢复",
                lambda icon, item: self.root.after(0, self.toggle_pause),
            ),
            pystray.MenuItem(
                "退出",
                lambda icon, item: self.root.after(0, self.quit),
            ),
        )
        self.icon = pystray.Icon(
            "VoicePaste",
            self._make_icon("loading"),
            "VoicePaste",
            menu,
        )
        self.icon.run_detached()
        if self.api_key:
            self._start_engine()
        else:
            self.root.after(0, self.open_settings)
        self.root.mainloop()


def run_desktop() -> None:
    DesktopApp().run()


if __name__ == "__main__":
    run_desktop()
