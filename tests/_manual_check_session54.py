"""Session 54 manual checklist — remembered ComfyUI folder, Guide text,
dead-code sweep.

Automated before this file was written:

    QT_QPA_PLATFORM=offscreen python -m unittest tests.test_history_tab_session3 -v
    -> 36 tests, OK
    python -m unittest tests.test_guide_content_session54 -v
    -> 4 tests, OK
    python _screenshots/probe_restart_image.py
    -> PASS (remembered folder loads; never-connected shows the honest text)
    python _screenshots/live_remember_output_dir.py
    -> PASS (a real connect writes comfy_output_dir to _settings.json)

Screenshots: `_screenshots/session54_restart_remembered.png`,
`session54_restart_unknown.png`.

Run with `python main.py`.

--- 1. The fix: previous session's image after a restart ---
1. Generate one image through ComfyUI (or use an existing entry), then
   close PromptForge AND ComfyUI. Reopen PromptForge only.
   Open History -> `Generated Images`: the image is visible immediately,
   `Open image` and `Open folder` are enabled, and there is no
   "Connect to ComfyUI" text. (Before Session 54 this required
   reconnecting first.)
2. Check `prompt_forge_data/_settings.json`: it now contains
   `"comfy_output_dir": "D:\\ComfyUI\\ComfyUI\\output"` (or your own
   output path). The value is written on every successful connect, so it
   should already be there from step 1.

--- 2. The honest placeholder when the folder is unknown ---
3. BACK UP `_settings.json` first. Then remove just the
   `comfy_output_dir` key (leave everything else) and restart with
   ComfyUI still closed. Select an entry that has an image:
   the preview says "Connect to ComfyUI to view this image", and BOTH
   `Open image` and `Open folder` are disabled. That is correct — the
   app genuinely does not know where the file is yet.
4. Restore the backed-up `_settings.json`, restart: the image is back.
5. With the folder known, temporarily rename one real output file (or
   delete an image you don't need) and reselect its entry:
   "Image file no longer available", `Open folder` enabled,
   `Open image` disabled (Q2 behaviour unchanged).

--- 3. Guide text (all four languages) ---
6. Press F1 (or ❓ Guide) -> "History & Gallery" / "История и Галерея" /
   "历史和画廊" / "履歴とギャラリー". In every language the section now
   describes: images only for ComfyUI generations, the
   `Generated Images / All` filters, per-field clipboard buttons
   (including "Steps has none"), and the remembered output folder.
   Nothing about favorites, stars, or "restore into the Builder" should
   remain.

--- 4. Dead code is really gone ---
7. History shows only `Open image`, `Open folder` and the trash button.
   No Copy / Favorite / Load-into-builder buttons anywhere.
8. Optional console check (from the project folder):
       python -c "import ui.tabs.history_tab as h; print(hasattr(h.HistoryTab, 'restore_history_to_forge'), hasattr(h.HistoryTab, 'favorite_last'))"
   -> `False False`.
   `ui/widgets/copyable_label.py` no longer exists.

--- 5. Build note ---
9. Open `README.md` -> "Building a standalone .exe / Linux binary".
   It now says explicitly: always build with
   `pyinstaller PromptForge.spec`; `pyinstaller main.py` silently drops
   the bundled assets (the original "no sound in the exe" cause).

--- 6. Regression from earlier sessions (quick pass) ---
10. Filter toggle still preserves the selected entry; deleting the last
    entry still lands on a real neighbour (no crash); copy icons still
    show "Copied!" and put the right text on the clipboard; a deliberate
    crash still logs and keeps the app alive
    (`python _screenshots/crash_dialog_demo.py`).

--- 7. Notes ---
- `3 additionalfeatures.md` referenced by the plan does not exist in
  this workspace, so the build note went into `README.md` instead and the
  session notes live in `PromptForge_Plan_Sessions_51-54.md` (§8).
"""
print(__doc__)
