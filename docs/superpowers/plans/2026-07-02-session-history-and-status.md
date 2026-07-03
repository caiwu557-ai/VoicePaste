# VoicePaste Session History and Status Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add expressive tray states and an in-memory window containing only message time, final text, and a copy button.

**Architecture:** Reuse the existing `VoicePasteApp` state callback and add one optional final-text callback. Keep the session list and Tkinter window entirely inside `DesktopApp`; no persistence or new module.

**Tech Stack:** Python, Tkinter, pystray, Pillow, unittest.

---

### Task 1: Emit successful final text

**Files:**
- Modify: `main.py`
- Modify: `tests/test_main.py`

- [ ] Add a failing test constructing `VoicePasteApp` with `on_result=results.append`, then process a mocked transcript and assert the final text is emitted once after paste succeeds.
- [ ] Add optional `on_result` to `VoicePasteApp.__init__`.
- [ ] Call `on_result(final_text)` immediately after `paste_text()` succeeds.
- [ ] Run focused and complete tests.

### Task 2: Add session records window

**Files:**
- Modify: `desktop.py`
- Modify: `tests/test_desktop.py`

- [ ] Add a failing test for `_record_result("文本")`; assert one memory record containing only `time` and `text`.
- [ ] Store `records` as a process-local list.
- [ ] Schedule result callbacks onto Tkinter with `root.after`.
- [ ] Add `转录记录` as the first tray menu item.
- [ ] Build a scrollable Tkinter window; each card shows time, final text, and one `复制` button.
- [ ] Copy with the existing `pyperclip` dependency.
- [ ] Run focused and complete tests.

### Task 3: Implement tray status timing

**Files:**
- Modify: `desktop.py`
- Modify: `tests/test_desktop.py`

- [ ] Add failing icon-render tests for ready white, processing yellow, success green, failure red, and engine-error black with X.
- [ ] Render the existing stand with a state-specific top ball.
- [ ] Blink recording every 0.5 seconds using Tkinter `after`.
- [ ] Hold success for 2 seconds and failure for 4 seconds, then restore ready.
- [ ] Keep paused gray and startup failure black-X.
- [ ] Rebuild the portable app, verify tests, launch, and perform one user-visible smoke test.
