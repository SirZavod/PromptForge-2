"""Session 52 manual smoke-test checklist — History tab redesign, part 1.

Unlike Sessions 3–51, PyQt6 IS installed on this machine now, so the
layout was rendered for real before this checklist was written:

    python _screenshots/harness.py _screenshots/session52_after.png 0
    python _screenshots/harness.py _screenshots/session52_missing.png 1
    python _screenshots/harness.py _screenshots/session52_light.png 0 light
    python _screenshots/probe.py 1        # widget rects, for layout math

The harness boots the real `MainWindow` against a throwaway data dir in
`%TEMP%`, so nothing in your real `prompt_forge_data/` is touched. The
new widget-logic suite also passes headless:

    QT_QPA_PLATFORM=offscreen python -m unittest tests.test_history_tab_session3 -v
    -> 25 tests, OK

What still needs human eyes is listed below. Run with:

    python main.py

Use a COPY of `prompt_forge_data/` for steps 3–4 (missing-file case),
or just delete one image that you don't need.

--- 1. Layout vs. mockup ---
1. Open History. Expect: list on the left (starts at 400 px wide, and
   the divider between list and right column can be dragged); right
   column top-to-bottom = image preview (grows), prompt text (fixed
   ~150 px, scrolls), three cards (LoRA | Generation | Negative, fixed
   195 px, Generation exactly 220 px wide), action row
   [Open image] [Open folder] [🗑].
2. Resize the window narrower and wider. Nothing overlaps, the prompt
   box stays ~150 px, the cards row stays 195 px, the list keeps its
   width. Drag the splitter to its limits (320–560 px for the list).
3. Select an entry with LoRAs and a negative prompt. Cards show a
   visible background + border (D7). Long LoRA lists / long negative
   prompts scroll inside their card instead of being clipped.

--- 2. Filter toggle ---
4. On launch the pill shows `Generated Images` active, and only entries
   that have an `image_ref` are listed.
5. Click `All` -> text-only entries appear too. Click `Generated
   Images` -> they disappear again. The selected entry stays selected
   across both toggles (not "row 3" — the same entry).
6. With `Generated Images` active and no generated entries at all, the
   list shows a single non-clickable hint: "No generated images yet".
   With `All` and an empty history: "No history entries yet".
7. Q1 (deliberate): restart the app. The filter is back on `Generated
   Images`; the choice is not persisted.
7a. With `Generated Images` active and nothing to show, a dim hint sits
    under the list: "Images are added to History when a generation runs
    through ComfyUI. Plain "Generate prompt and copy" entries are listed
    under All." It disappears as soon as a generated entry exists or the
    filter is switched to `All`.

--- 3. Image preview (incl. Q2) ---
8. Generated entry: the image fills the preview area, aspect ratio kept.
9. Video entry (if you have one): the embedded player appears, not a
   broken image.
10. Entry with NO image_ref (only reachable under `All`): preview says
    "No image for this entry"; `Open image` and `Open folder` are both
    greyed out.
11. Entry whose image file was deleted from disk: it is STILL listed
    under `Generated Images` (Q2), the preview says "Image file no
    longer available", `Open image` is disabled, `Open folder` stays
    enabled (it opens the now-empty folder).
12. Arrow-key through 20+ entries quickly. No visible freeze: the
    preview only re-decodes when the path actually changes.

--- 4. Details cards ---
13. Old entry from before Session 35 (no `lora_used`, no `generation`):
    the whole cards row is hidden, no exceptions in the console.
14. LoRA card lists one line per LoRA as `name — strength`; with no
    LoRAs it shows "—" (only when the entry has a `generation` dict but
    no LoRA data).
15. Generation card shows `Resolution: WxH`, `Seed: N`, `Steps: N`
    only for the fields that exist. Negative card shows the stored
    negative prompt (or "—").
16. The old "Click any value above to copy it" hint is GONE, and so is
    click-anywhere copying. Values are plain, selectable text with a
    small clipboard icon next to each one (Session 53 — see
    `tests/_manual_check_session53.py`).

--- 5. Actions ---
17. `Open image` opens the same full-view dialog Gallery uses (zoom/
    pan works). `Open folder` reveals the file in Explorer, preferring
    ComfyUI's real output folder over the local cache copy.
18. Delete asks for confirmation; Yes removes the entry, No keeps it.
    After deleting, the list selection lands on a real neighbouring
    entry.
19. **Regression found and fixed in this session:** delete the ONLY
    entry under `All` (or the last row). The tab must end up empty with
    the "No history entries yet" hint — no crash. (Deleting used to
    index past the end of `self.history` while refreshing.)
20. Delete an entry while `Generated Images` is active: the filter stays
    on, the list stays filtered, nothing re-appears that shouldn't.

--- 6. Theme / data compatibility ---
21. Switch dark <-> light in Settings. The list panel, pill, cards and
    the image placeholder all re-color; no white/black patches.
22. Custom theme with a background image + card opacity: cards are
    translucent like the rest of the app (no opaque rectangle behind
    the card text).
23. Close and reopen the app: `_history.json` is intact. Entries still
    carry their `favorite` key (additive-only rule) even though no
    button writes it any more. Compare with a backup if in doubt.

--- 7. Known leftovers (NOT bugs, scheduled) ---
- Guide text mentioning Favorites / "Load into builder" was rewritten in
  Session 54 — the Guide now describes the two filters and the copy
  icons.
- Dead code from the removed buttons (`copy_selected_history`,
  `restore_history_to_forge`, `toggle_selected_favorite`, `favorite_last`,
  `ui/widgets/copyable_label.py`) was removed in Session 54 — nothing to
  look for any more.
- Copy icons on LoRA/Seed/Resolution/Negative/prompt, the
  `copy_to_clipboard()` helper and the global `sys.excepthook` were
  added in Session 53 — see `tests/_manual_check_session53.py` for those
  steps.
"""
print(__doc__)
