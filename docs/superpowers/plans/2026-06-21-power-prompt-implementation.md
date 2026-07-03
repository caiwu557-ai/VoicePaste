# VoicePaste Power Prompt Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the complete user-supplied v4 enhancement prompt the permanent default LLM system prompt with a dynamic current date.

**Architecture:** Treat `prompts/prompt-v4-source.md` as the immutable prompt source. Add a loader that extracts the first XML fenced block and replaces the stale date example at runtime before constructing the existing two-message request.

**Tech Stack:** Python 3 standard library, unittest, YAML.

---

### Task 1: Lock Power Prompt behavior with failing tests

**Files:**
- Modify: `tests/test_main.py`

- [ ] Test XML extraction from a Markdown source.
- [ ] Test dynamic replacement of `今天 → 2026-05-14`.
- [ ] Test that the loaded prompt contains v4 quality sections and excludes documentation sections.
- [ ] Test that project LLM limits are `max_tokens: 1200` and `timeout_seconds: 15`.
- [ ] Run the test suite and verify the new tests fail against the short runtime prompt implementation.

### Task 2: Implement Power Prompt loading

**Files:**
- Modify: `main.py`

- [ ] Point the runtime loader at `prompts/prompt-v4-source.md`.
- [ ] Extract the first fenced XML block and reject a missing or empty block.
- [ ] Replace the fixed date example with the supplied or current local date.
- [ ] Keep `build_llm_messages` unchanged so no history is added.
- [ ] Run the full unit test suite until green.

### Task 3: Apply quality-first configuration

**Files:**
- Modify: `config.yaml`
- Modify: `README.md`

- [ ] Set `max_tokens: 1200` and `timeout_seconds: 15`.
- [ ] Document always-on Power mode, dynamic date handling, latency trade-off, and fallback behavior.
- [ ] Run syntax compilation, dependency checks, and all tests.
