# VoicePaste Windows Desktop Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn the working VoicePaste CLI into a lightweight Windows tray application with settings, DPAPI-protected credentials, a portable build, and an installer.

**Architecture:** Keep `main.py` as the tested speech pipeline. Add one `desktop.py` shell for Windows user storage, DPAPI, Tkinter settings, tray lifecycle, and hotkey registration. Build the same PyInstaller `onedir` output first as a portable app, then wrap that directory with Inno Setup.

**Tech Stack:** Python 3, Tkinter, ctypes/Windows DPAPI, pystray, Pillow, PyInstaller, Inno Setup.

---

## File map

- Modify `main.py`: remove deterministic corrections; allow the desktop shell to supply API key, data directory, microphone, and state callback.
- Modify `config.yaml`: remove `corrections`; keep DeepSeek V4 Pro and 180-second recording limit.
- Modify `tests/test_main.py`: replace correction tests with simplified-ASR fallback and configurable device tests.
- Create `desktop.py`: DPAPI, per-user config, settings window, tray menu, pause/restart/exit.
- Create `tests/test_desktop.py`: DPAPI round-trip, config validation, user config creation.
- Modify `requirements.txt`: add `pystray` and `Pillow`.
- Create `requirements-build.txt`: add PyInstaller without making it a runtime dependency.
- Create `VoicePaste.spec`: reproducible `onedir`, windowed build.
- Create `installer/VoicePaste.iss`: standard per-user installer and uninstaller.
- Modify `README.md`: desktop usage, storage, portable build, installation.

### Task 1: Remove deterministic corrections

**Files:**
- Modify: `main.py`
- Modify: `config.yaml`
- Modify: `tests/test_main.py`
- Modify: `README.md`

- [ ] Replace tests for `apply_corrections()` with a pipeline assertion:

```python
def test_asr_cleanup_only_converts_to_simplified():
    assert main.clean_asr_text("現在開始") == "现在开始"
```

- [ ] Run the focused test and confirm it fails because `clean_asr_text` does not exist:

```powershell
& '.\.venv\Scripts\python.exe' -m unittest tests.test_main.VoicePasteTests.test_asr_cleanup_only_converts_to_simplified -v
```

- [ ] Replace `apply_corrections()` with the single shared function:

```python
def clean_asr_text(text: str) -> str:
    return convert_to_simplified(text)
```

- [ ] In `_process_recording()` and `run_test_cleanup()`, pass `clean_asr_text(transcript)` directly to `DeepSeekPolisher`; rename timing/output from `corrected_asr` to `cleanup`.

- [ ] Rename fallback messages and config:

```yaml
fallback_to_asr_on_error: true
```

```python
print("LLM timeout, pasted ASR.")
```

- [ ] Delete the entire `corrections:` block from `config.yaml` and all correction-specific tests/documentation.

- [ ] Run all existing tests:

```powershell
& '.\.venv\Scripts\python.exe' -m unittest discover -s tests -v
```

Expected: all tests pass.

### Task 2: Make the core reusable by the desktop shell

**Files:**
- Modify: `main.py`
- Modify: `tests/test_main.py`

- [ ] Add tests that verify microphone and writable data directory propagation:

```python
def test_audio_recorder_passes_selected_device():
    recorder = main.AudioRecorder(
        {"sample_rate": 16000, "channels": 1, "device": 3},
        Path("last.wav"),
    )
    assert recorder.config["device"] == 3
```

- [ ] Add optional `device` to `sd.RawInputStream`:

```python
device=self.config.get("device"),
```

- [ ] Change `WhisperTranscriber.warmup()` to accept `warmup_path: Path`; never write warmup data beside an installed EXE.

- [ ] Extend `VoicePasteApp.__init__` without changing CLI defaults:

```python
def __init__(
    self,
    config,
    logger,
    *,
    api_key=None,
    data_root=PROJECT_ROOT,
    on_state_change=None,
):
```

- [ ] Resolve recording and warmup paths below `data_root`; continue loading the bundled model and prompt from `PROJECT_ROOT`.

- [ ] Add `_set_state(value)` as the one state mutation point and invoke `on_state_change(value)` after updating the lock-protected state.

- [ ] Add `shutdown()` that cancels the timer and stops an active recorder without deleting data.

- [ ] Run all tests and one normal CLI smoke start.

### Task 3: Add DPAPI and per-user settings

**Files:**
- Create: `desktop.py`
- Create: `tests/test_desktop.py`

- [ ] Write tests for config validation and DPAPI round-trip:

```python
def test_validate_settings_accepts_supported_model():
    desktop.validate_settings({
        "hotkey": "ctrl+q",
        "max_record_seconds": 180,
        "model": "deepseek-v4-pro",
        "api_key": "secret",
    })

@unittest.skipUnless(sys.platform == "win32", "Windows DPAPI")
def test_dpapi_round_trip():
    assert desktop.unprotect(desktop.protect("secret")) == "secret"
```

- [ ] Implement `protect()` and `unprotect()` with stdlib `ctypes`, `CryptProtectData`, `CryptUnprotectData`, and `LocalFree`. Never log or return the encrypted blob as text.

- [ ] Define user paths:

```python
USER_ROOT = Path(os.environ["LOCALAPPDATA"]) / "VoicePaste"
USER_CONFIG = USER_ROOT / "config.yaml"
CREDENTIALS = USER_ROOT / "credentials.dat"
```

- [ ] Implement `ensure_user_config()` using `shutil.copy2(DEFAULT_CONFIG_PATH, USER_CONFIG)` only when the user file does not exist.

- [ ] Implement `validate_settings()` with exact allowed models, non-empty hotkey/key, positive recording limit, and optional numeric microphone device.

- [ ] Implement atomic YAML save using `tempfile.NamedTemporaryFile` in `USER_ROOT` followed by `os.replace`.

- [ ] Run `tests/test_desktop.py`, then all tests.

### Task 4: Add settings window and tray lifecycle

**Files:**
- Modify: `desktop.py`
- Modify: `requirements.txt`

- [ ] Add runtime dependencies:

```text
pystray
Pillow
```

- [ ] Build a Tkinter settings window with only:
  - API key
  - DeepSeek Flash/Pro
  - hotkey
  - microphone
  - maximum recording seconds
  - auto-paste
  - beep
  - Test API
  - Save and restart

- [ ] List microphones through `sounddevice.query_devices()` and store the selected input device index.

- [ ] Implement the API test by creating the existing `DeepSeekPolisher` and polishing a fixed short sentence in a worker thread; update Tkinter only via `root.after()`.

- [ ] Create one generated tray icon with Pillow; use color changes for idle, recording, processing, paused, and error rather than adding five asset files.

- [ ] Add tray actions:

```text
设置
暂停/恢复
退出
```

- [ ] Register the configured hotkey with existing `keyboard`; when paused, ignore it. Do not interrupt an in-flight recording-processing cycle.

- [ ] On save, atomically persist config and DPAPI credentials, then restart the executable using `subprocess.Popen([sys.executable, *sys.argv[1:]])` and exit the old tray process cleanly.

- [ ] If no credentials exist, start the tray and immediately open settings instead of loading Whisper.

- [ ] Run all automated tests and manually verify tray/settings without packaging.

### Task 5: Add desktop-safe logging and error display

**Files:**
- Modify: `desktop.py`
- Modify: `main.py`
- Modify: `tests/test_desktop.py`

- [ ] Add a rotating log at `%LOCALAPPDATA%\VoicePaste\voicepaste.log` with `maxBytes=1_000_000`, `backupCount=1`.

- [ ] Log state, timings, and exception types only. Keep `Raw ASR`, final text, API key, and encrypted key bytes out of file logs.

- [ ] Show blocking startup errors through `tkinter.messagebox.showerror`; keep transient errors in tray notifications when supported.

- [ ] Add one test asserting the file log formatter receives no transcript value.

### Task 6: Build and verify the portable application

**Files:**
- Create: `requirements-build.txt`
- Create: `VoicePaste.spec`
- Modify: `.gitignore`
- Modify: `README.md`

- [ ] Put only PyInstaller in `requirements-build.txt`:

```text
PyInstaller
```

- [ ] Add `build/`, `dist/`, and `*.spec.bak` to `.gitignore`.

- [ ] Create a windowed `VoicePaste.spec` with entry `desktop.py`, icon generated at build time only if an approved app icon exists, and data entries for:

```python
datas = [
    ("config.yaml", "."),
    ("prompts/prompt-v4-source.md", "prompts"),
    ("models", "models"),
]
```

- [ ] Use PyInstaller collection helpers only for packages that fail the first build; do not blanket-collect the whole environment.

- [ ] Install build dependency into `.venv`, never globally:

```powershell
& '.\.venv\Scripts\python.exe' -m pip install -r requirements-build.txt
```

- [ ] Build:

```powershell
& '.\.venv\Scripts\python.exe' -m PyInstaller --clean VoicePaste.spec
```

- [ ] Verify `dist\VoicePaste\VoicePaste.exe`:
  - no console window
  - tray appears
  - settings persist
  - API key is not plaintext
  - microphone records
  - DeepSeek Pro returns text
  - text pastes without Enter
  - pause and exit work

### Task 7: Build and verify the installer

**Files:**
- Create: `installer/VoicePaste.iss`
- Modify: `README.md`

- [ ] Confirm an existing trusted Inno Setup installation; if absent, stop and request permission before downloading or installing it.

- [ ] Create a per-user installer using `PrivilegesRequired=lowest`, copying the already-tested `dist\VoicePaste` directory.

- [ ] Create Start Menu and optional desktop shortcuts. Do not create startup tasks, services, PATH entries, firewall rules, or registry settings beyond Inno Setup uninstall metadata.

- [ ] Build the installer and calculate SHA-256.

- [ ] Test install, launch, upgrade-over-install, uninstall, and residual paths. Preserve `%LOCALAPPDATA%\VoicePaste` on uninstall by default so credentials are not silently destroyed; document manual removal for a full purge.

- [ ] Record final package size, hash, unsigned SmartScreen expectation, and exact usage instructions.
