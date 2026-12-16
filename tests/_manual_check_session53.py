"""Session 53 manual smoke-test checklist — per-field copy, crash logging,
and the real ComfyUI round trip.

Everything that can be checked without eyes already was:

    QT_QPA_PLATFORM=offscreen python -m unittest tests.test_history_tab_session3 -v
    -> 34 tests, OK          (27 from Session 52 + 7 copy-icon tests)

    python -m unittest tests.test_crash_log_session53 -v
    -> 8 tests, OK

    QT_QPA_PLATFORM=offscreen python _screenshots/excepthook_check.py
    -> survived: True / log_exists: True / exit 0

    python _screenshots/live_check.py
    -> 13/13 checks passed   (real MainWindow, copy of real data)

    python _screenshots/live_generation.py
    -> RESULT: PASS          (real ComfyUI generation, 57 s, 1024x1024)

This file is what is left for a human. Run with:

    python main.py

Steps 1-8 need no ComfyUI. Steps 9-11 need ComfyUI running and its
workflow loaded with the connector node.

--- 1. Copy icons: presence and shape ---
1. Select an entry that has LoRAs, a generation dict and a negative
   prompt. Expect a small 28x28 rounded-square clipboard icon at:
   - the right end of EVERY LoRA line,
   - the right of `Resolution: WxH`,
   - the right of `Seed: N`,
   - the right end of the "Negative prompt" card heading,
   - the top-right corner INSIDE the prompt text box.
   `Steps: N` has NO icon (Q5: nothing useful to copy).
2. The prompt icon must not sit on top of text: let the prompt wrap to
   several lines — no character of any line is hidden under the icon,
   and the vertical scrollbar (if any) is to the right of the icon.
3. Hover an icon: border and glyph switch to the accent color; the
   cursor is a pointing hand. No tooltip on hover beyond "Copy ...".

--- 2. Copy icons: behaviour ---
4. Click the prompt icon. The glyph turns into a check mark, the
   tooltip says "Copied!", and after ~1.2 s it returns to the clipboard
   glyph. Paste into Notepad: it is exactly the prompt text shown.
5. Click a LoRA icon -> clipboard = `name — strength` (e.g.
   `Koori Multicharacter.safetensors — 1.0`). Click the Resolution icon
   -> `Resolution: 1024×1024`. Seed icon -> bare number, no `Seed:`
   prefix. Negative heading icon -> the raw negative prompt.
6. Select an entry with an EMPTY negative prompt (card shows "—").
   Click the negative icon: tooltip "Nothing to copy", the glyph does
   NOT turn into a check, and the clipboard keeps whatever it had.
7. Select an old entry with no `generation` / `lora_used` (cards row
   hidden). Nothing to click, no console errors.
8. Switch dark <-> light in Settings, and a custom theme with card
   opacity < 100. Every copy icon re-colors with the theme; none stays
   black-on-black or white-on-white. Same check after a restart.

--- 3. Crash logging (Q3) ---
9. `prompt_forge_data/crash.log` does not exist (or is old). Trigger a
   real unexpected error in the running app. The honest way to see the
   dialog without breaking anything:
       python _screenshots/crash_dialog_demo.py
   (boots the real MainWindow against a throwaway data dir and raises
   from a Qt slot after 1 s). Expect: a themed "Unexpected error"
   dialog naming `RuntimeError` and the log path, the app still alive
   behind it, and a new timestamped traceback in that data dir's
   `crash.log`. Close the dialog; the app keeps working.
   In normal use this dialog should never appear — if it does, the log
   file is the thing to send along with a bug report.
10. Ctrl+C in a console run still quits normally; it is not written to
    `crash.log`.

--- 4. Real ComfyUI round trip ---
11. With ComfyUI connected (Builder: "Connected", workflow OK), press
    "Generate in ComfyUI". After the image arrives:
    - Builder shows the result and the `✓ <filename>` status;
    - History switches to the new entry (filter `Generated Images`);
    - the preview shows the new image, `Open image` is enabled;
    - the new entry has copy icons on prompt/LoRA/Resolution/Seed and,
      if a negative prompt was sent, on the negative card.
    Copy the prompt and compare with what Builder sent.
12. `Open folder` on that fresh entry opens ComfyUI's real output
    folder (the `remote_subfolder` from the response is respected), not
    the local `_comfy_previews` cache.

--- 5. Known issue found in this session (FIXED in Session 54) ---
- After a restart, an entry whose image lived only in ComfyUI's output
  folder showed "Image file no longer available" until ComfyUI was
  connected in that session. Session 54 remembers the output folder in
  `_settings.json` and seeds it at startup, so the image now appears
  immediately; when the folder has never been learned the preview says
  "Connect to ComfyUI to view this image" instead of claiming the file
  is gone. See `tests/_manual_check_session54.py` and
  `_screenshots/probe_restart_image.py`.

--- 6. Known leftovers (NOT bugs, scheduled) ---
- Removed in Session 54: `ui/widgets/copyable_label.py`,
  `copy_selected_history`, `restore_history_to_forge`,
  `toggle_selected_favorite`, `favorite_last`, `restore_requested`.
- Guide text no longer mentions Favorites / "Load into builder"
  (rewritten in Session 54).
"""
print(__doc__)
