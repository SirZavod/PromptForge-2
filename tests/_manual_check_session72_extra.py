"""Session 72 extra manual checklist — model files are picked, not typed.

Automated before this file was written:

    QT_QPA_PLATFORM=offscreen python -m pytest tests/test_model_presets_session72_extra.py -q
    -> 38 passed, 2 subtests passed
    QT_QPA_PLATFORM=offscreen python -m pytest tests/test_model_presets_session71.py -q
    -> 56 passed
    QT_QPA_PLATFORM=offscreen python -m pytest tests/test_model_presets_session72.py -q
    -> 70 passed
    QT_QPA_PLATFORM=offscreen python -m pytest tests/test_lora_models_ui_session66.py -q
    -> 48 passed

Run with `python main.py` against a COPY of real data and a real ComfyUI
with the 1.2.0 nodes (the file lists need the pack; older packs are the
last section).

--- 1. Placeholder while disconnected ---
1. Start PromptForge without connecting ComfyUI, open Settings: the last
   card still says "Models", but its body is one centred dim line,
   "Connect to ComfyUI to manage models". No Active model selector, no
   rows, no Add model button.
2. Connect ComfyUI: the normal card body appears at once (Active model,
   rows, Add model), without leaving Settings.
3. Disconnect: the placeholder comes back. Reconnect: the body returns
   with the same expanded rows as before.

--- 2. Picker fields (ComfyUI running, pack 1.2.0) ---
4. Add/expand a model. Diffusion model / Text encoder / VAE are wide
   dropdowns that read "Workflow default" when empty, and each spans the
   free width of the row; Steps and CFG stay short and line up with the
   file fields' left edge.
5. Click a file field: exactly two rows, "Workflow default" and
   "Assign…". There is no text cursor and nothing can be typed anywhere
   in the field.
6. Choose "Assign…": a dialog opens with the current value highlighted,
   real files from ComfyUI including subfolder names, a search box, a
   full-name line under the list and Assign / Cancel.
7. Type in the search box: the list filters; clearing it restores the
   full list and the previous highlight. Long names are cut in the
   middle so the tail survives; the full name is visible in the line
   under the list and in the row tooltip.
8. Pick a file and press Assign: the field shows it (middle-elided if
   narrow), the model summary updates (Steps / CFG parts unchanged) and
   `prompt_forge_data/_lora_profiles.json` has the name.
9. Open Assign, then press Cancel or close the dialog: the previous
   value stays and nothing is written.
10. Assign a base model and its KV variant (two near-identical names):
    both can be told apart in the dialog and the chosen one is readable
    in the field.
11. Restart PromptForge: the saved names are shown even before ComfyUI
    answers. Choose "Workflow default": the field empties and the JSON
    value becomes "".
12. Mouse-wheel over a file field: the value does not change; the
    Settings page scrolls instead.

--- 3. Missing / offline / old pack ---
13. Save a name, rename that file on disk, reopen Settings, expand the
    row: the stored name is still shown but tinted warning-coloured,
    with "not found in ComfyUI's list" in the tooltip. It is not
    silently cleared.
14. With ComfyUI connected, stop ComfyUI (do not press Disconnect in
    PromptForge), leave Settings and open it again: the card is still
    shown, the note says the lists are unavailable, the stored value is
    still visible and Assign is disabled. "Workflow default" still
    clears. Start ComfyUI, reopen Settings: lists load again without
    restarting PromptForge.
15. With a pack older than 1.2.0: the card shows the update note and all
    three file fields (and their Assign rows) are disabled; saved values
    remain visible and nothing crashes.

--- 4. Regression ---
16. The Default row behaves the same: its three fields use the picker,
    it has no Name / Duplicate / Delete / LoRA-list selector, and its
    Steps / CFG work as before.
17. Steps / CFG validation, Duplicate / Delete, the LoRA list selector,
    Active model switching, and the Library "Model:" selector are
    unchanged by this session.
18. Library → Assign LoRA still opens the old LoRA dialog (title
    "Assign LoRA", plain list, no full-name line) and saves correctly.
19. The rest of Settings (connection, appearance, sounds, prompt
    assembly) and the LoRA page placeholder are unchanged.
"""
print(__doc__)
