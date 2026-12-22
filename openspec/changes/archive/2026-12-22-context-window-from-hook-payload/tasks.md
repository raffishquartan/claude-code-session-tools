# Tasks

Red/green throughout: each task's tests are written and seen failing before the code. Tests feed
`main()` JSON on stdin through the existing `_run_main` helper or call the helpers directly; every
id, path and session value is invented (`s1`, `tmp_path`). Existing tests must keep passing
unchanged. Each task ends with
`CCST_NO_AUTO_SYNC=1 uv run --extra dev pytest tests/test_context_window_warning.py tests/test_model_info.py tests/test_pricing.py < /dev/null`.

## 1. Usable-window predicate

- [x] 1.1 Red: tests for `_payload_window(stdin_obj, tokens)`: returns the size for an int in
  `[tokens, 10_000_000]` (including equal to tokens); `None` for missing `context_window`, `null`,
  list, string; `context_window_size` missing, `null`, `True`, `1000000.0`, `"1000000"`, `0`,
  negative, `tokens - 1`, `10_000_001`.
- [x] 1.2 Green: implement `_payload_window` and `MAX_REPORTED_WINDOW = 10_000_000` (D1).

## 2. Window choice and known-model message

- [x] 2.1 Red: through `main()`: `claude-opus-4-6`, payload 200000, 180,000 tokens -> known form,
  `90%`, `200k`; `claude-sonnet-5-5`, payload 200000, 180,000 tokens -> Sonnet 5.5, `90%`, `200k`;
  `claude-sonnet-5-5`, payload 1000000 -> output identical to the no-payload run; 200,000 tokens with
  payload 200000 -> `100%`; each unusable class from 1.1 -> table window, exit 0, empty stderr;
  140,000 tokens with payload 150000 -> silent.
- [x] 2.2 Green: in `main()` use the payload window, else `model_info.context_window(model_id)` (D2).

## 3. Unknown model with a reported window

- [x] 3.1 Red: `claude-haiku-5-5` at 162,000 tokens with payload 1000000 -> both texts quote the id
  and say `window Claude Code reports`, `16%`, `1M`; visible line `assumes the default $0.50/MTok
  cache-read price`, `~$0.08/turn`, `src/hooks/model_info.py`; no `ASSUMED`, `may be much larger`,
  `unreliable`. No model id anywhere with payload 1000000 -> `no model id was recorded`, `window
  Claude Code reports`, no `not in ccst's model table`, no `src/hooks/model_info.py`. Unknown id with
  payload `"1000000"` -> assumed-window wording. Cache-expiry: unknown id, payload 1000000, 200,000
  tokens, one-hour lifetime -> `cached till`, `assumes the default $10.00/MTok cache-write price`,
  `~$2.00/turn uncached`, no `ASSUMED`.
- [x] 3.2 Green: add `_reason_reported` (D2 wording, with and without an id) and the three-way branch.

## 4. Model id fallback from the payload

- [x] 4.1 Red: transcript entry with no model + payload `model` `claude-opus-4-6[1m]` and
  `claude-opus-4-6[1M]` -> Opus 4.6 and its prices; transcript `claude-sonnet-5-5` + payload
  `claude-haiku-5-5` -> Sonnet 5.5; payload `model` a number or object, no transcript model and no
  usable `context_window` -> `no model id was recorded` in the assumed-window wording.
- [x] 4.2 Green: `_payload_model_id(stdin_obj)` (non-empty string, one trailing `[1m]` removed
  case-insensitively), used only when the transcript id is empty (D3).

## 5. Robustness and label

- [x] 5.1 Red: stdin `[]` and `"x"` -> exit 0, no output; `transcript_path: 123` -> exit 0, no output;
  `session_id: 123` above threshold -> `_is_overridden` called with the transcript stem and the
  warning fires; `_window_label(1_500_000) == "1500k"`, `(400_000) == "400k"`,
  `(999_600) == "1M"`, `(1_000_400) == "1M"`, existing `1M`/`200k` assertions unchanged; payload
  1500000 shows `1500k` in the message.
- [x] 5.2 Green: non-dict stdin as `{}`, non-string `transcript_path` as absent, `session_id`
  fallback (D6); `_window_label` rounding (D7).

## 6. Captured-shape end-to-end test

- [x] 6.1 Test feeding `main()` a payload with every key of the captured Stop payload (`session_id`,
  `transcript_path`, `cwd`, `prompt_id`, `permission_mode`, `effort: {"level": ...}`,
  `hook_event_name: "Stop"`, `stop_hook_active: false`, `last_assistant_message`,
  `background_tasks: []`, `session_crons: []`, `model: "claude-haiku-5-5"`,
  `context_window: {"context_window_size": 1000000}`) with invented values and a transcript above
  150,000 tokens -> block decision, percentage of the 1M window.

## 7. Docs

- [x] 7.1 Module docstrings: `context_window_warning.py` says the window comes from the hook input
  first and the table second; `model_info.py` says its window is the fallback.
- [x] 7.2 README `context-window-warning` bullet: the percentage uses the window Claude Code reports
  to the hook (v2.1.345+), falling back to ccst's model table.

## 8. Full checks, specs

- [x] 8.1 `CI=true CCST_NO_AUTO_SYNC=1 uv run --extra dev pytest < /dev/null` and
  `uv run --extra dev mypy src` both exit 0.
- [x] 8.2 `openspec validate context-window-from-hook-payload --strict`, then
  `openspec archive context-window-from-hook-payload`; edit the Purpose line of
  `openspec/specs/hooks/context-window-model-recognition/spec.md` by hand to say the window comes from
  the hook input first, the transcript model id's table entry second.
- [x] 8.3 `python3 scripts/check_pii.py --require-terms`.

## 9. Release prep (5.4.1, patch)

- [x] 9.1 `pyproject.toml` version 5.4.1; `uv lock`; commit `uv.lock` with it.
- [x] 9.2 CHANGELOG: new `## [5.4.1] - 2026-12-22` above 5.4.0 with `### Fixed` (the wrong window for
  sessions with 1M context disabled, `[1m]` ids and model ids not in ccst's table; the non-object
  stdin and non-string `transcript_path` tracebacks; the window label for sizes that are not whole
  millions) and `### Changed` (the window comes from Claude Code's hook input with the table as
  fallback; honest wording for an unknown model with a reported window); fresh empty
  `## [Unreleased]`; compare links `[Unreleased]: .../compare/v5.4.1...HEAD` and
  `[5.4.1]: .../compare/v5.4.0...v5.4.1`.
- [x] 9.3 README version mentions: recheck `grep -n "5\.4\.0" README.md` (none at proposal time).
- [x] 9.4 Commits (conventional, imperative, why; no attribution): feature, tests, release prep,
  archive. Do not push, tag or open a PR.
