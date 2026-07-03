# VoicePaste Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a minimal Windows hotkey voice-input pipeline using local faster-whisper and DeepSeek post-processing.

**Architecture:** Keep the first version in one executable Python module with dependency injection at the LLM and paste boundaries. Load the ASR model once, record through a callback, and serialize toggle/processing state with a lock.

**Tech Stack:** Python 3, sounddevice, faster-whisper, openai, pyperclip, pyautogui, keyboard, python-dotenv, PyYAML, unittest.

---

### Task 1: Configuration and prompt assets

**Files:**
- Create: `config.yaml`
- Create: `.env.example`
- Create: `.gitignore`
- Create: `prompts/runtime_prompt.md`
- Copy: `prompt-v4.md` to `prompts/prompt-v4-source.md`

- [ ] Define the exact requested defaults, correcting the Markdown-formatted URL to `https://api.deepseek.com`.
- [ ] Keep `.env`, recordings, logs, model files, caches, and `.venv` out of version control.
- [ ] Reduce the source prompt to a short system prompt containing only runtime behavior.

### Task 2: Write offline behavior tests

**Files:**
- Create: `tests/test_main.py`

- [ ] Test that `build_llm_messages("raw")` returns exactly one system and one user message, with `TRANSCRIPT: raw`.
- [ ] Test that missing `DEEPSEEK_API_KEY` raises the required message.
- [ ] Test that LLM failure returns the raw transcript when fallback is enabled.
- [ ] Test project-relative path resolution and timing output fields.
- [ ] Run `python -m unittest discover -s tests -v` and verify RED because `main.py` does not exist.

### Task 3: Implement the core pipeline

**Files:**
- Create: `main.py`

- [ ] Add lazy imports for device- and network-dependent packages so offline tests can import the module.
- [ ] Implement UTF-8 YAML and prompt loading with paths rooted at the script directory.
- [ ] Implement `DeepSeekPolisher` with the OpenAI-compatible base URL, configured timeout, and exactly two messages.
- [ ] Implement `WhisperTranscriber` that loads once, stores model data under `models/`, and iterates all returned segments.
- [ ] Implement `AudioRecorder` using a sounddevice callback and `wave` output at 16 kHz mono PCM16.
- [ ] Implement `VoicePasteApp` toggle state, background processing, maximum-duration auto-stop, clipboard write, delayed `Ctrl+V`, and timing output.
- [ ] Implement `--test-llm`, `--test-paste`, and normal hotkey mode.
- [ ] Run the offline suite until GREEN.

### Task 4: Environment and dependency verification

**Files:**
- Create: `requirements.txt`
- Create: `.venv/`

- [ ] Pin direct dependencies to compatible current releases.
- [ ] Create `.venv` with the project Python launcher.
- [ ] Install with the virtual environment pip and disabled pip cache.
- [ ] Run the full offline tests inside `.venv`.
- [ ] Import every direct dependency inside `.venv`.
- [ ] Do not download the Whisper model during automated verification; first normal startup will download it into `models/`.

### Task 5: User documentation

**Files:**
- Create: `README.md`

- [ ] Document `.env` creation without exposing a key.
- [ ] Document PowerShell commands for installation and all three run modes.
- [ ] Explain keyboard permissions, focus-sensitive paste behavior, first-run model download, logs, fallback, and expected bottlenecks.
- [ ] Describe future PyInstaller packaging steps without implementing them.
