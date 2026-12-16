"""Session 71 manual checklist — Settings' "Models" card.

Automated before this file was written:

    QT_QPA_PLATFORM=offscreen python -m unittest tests.test_model_presets_session71 -v
    -> 56 tests, OK
    QT_QPA_PLATFORM=offscreen python -m unittest tests.test_lora_models_ui_session66 -v
    -> 48 tests, OK
    QT_QPA_PLATFORM=offscreen python -m unittest tests.test_builder_lora_models_session67 -v
    -> 25 tests, OK

Run with `python main.py` (ComfyUI running with the 1.2.0 nodes for the
file-list parts; the card itself works offline too).

--- 1. Card and rows ---
1. Settings -> the last card is "Models". There is no "Default model is
   called" row any more.
2. With no saved models, the card shows exactly one row, "Default",
   collapsed. Hover it: a `>` appears. Click: it expands.
3. Active model still lists Default first; choosing a model is saved
   immediately (check `prompt_forge_data/_settings.json`).

--- 2. Default row ---
4. Expand Default: Diffusion model / Text encoder / VAE, Steps and CFG
   are visible. There is no Name field, no Duplicate and no Delete, and
   no LoRA-list selector.
5. Type 30 in Steps and leave the field: the collapsed summary becomes
   "Default · 30 steps". Close and reopen PromptForge: the value stays.
6. Clear Steps: the summary drops the part, the file `_lora_profiles.json`
   has no `steps` for `default` (or the value is null).

--- 3. Model rows ---
7. Add "Anima 2.9b": one collapsed row appears; the summary reads
   "Anima 2.9b · own LoRAs". Hover/expand it.
8. Expand: Name (editable), Duplicate, Delete, the three file combos,
   Steps, CFG and "LoRA list" are visible. Rename it to "Anima"; the
   summary and the Active selector update at once.
9. Put 8 in Steps and 7,5 in CFG: summary shows "8 steps · CFG 7.5" and
   both survive a restart. Typing 0 steps or 101 CFG shows a message and
   restores the old value.
10. Clear a file combo (choose "(workflow default)"): the saved field is
    empty again.

--- 4. File lists (ComfyUI running, node pack 1.2.0) ---
11. Expand a row: after a moment the three combos list real files from
    `models/diffusion_models` (+ `unet`), `models/text_encoders` (+
    `clip`) and `models/vae`. Subfolder names keep the backslash form.
12. Drop a new `.safetensors` into `models/diffusion_models`, leave
    Settings and open it again: the expanded row reloads its lists and
    shows the new file, without restarting ComfyUI or PromptForge.
13. Pick a file, save, restart PromptForge: the combo still shows it even
    before ComfyUI answers.

--- 5. Offline and old pack ---
14. Stop ComfyUI, reopen Settings and expand a row: the note says
    ComfyUI is offline and the lists are unavailable; the saved value is
    still shown and the combo stays editable. Start ComfyUI, expand
    another row: the lists load without restarting PromptForge.
15. Use a node pack older than 1.2.0 (no /promptforge/models): the note
    asks to update the pack and the three combos are disabled. Nothing
    crashes and saved values are still visible.

--- 6. Duplicate / delete ---
16. Duplicate a configured model: "<name> copy" appears, expanded, with
    the same files / Steps / CFG / LoRA list; its bindings are its own
    (Library shows none until assigned).
17. With 8 models the Duplicate button warns about the limit.
18. Delete a model with bindings: the question names the number of
    entries. Delete a model that another model shares as its LoRA list:
    the question names the dependents and says they switch to
    "Same as Default"; after deleting, the dependent's selector reads
    "Same as Default".
19. Delete the active model: Active model falls back to Default and
    Builder's LoRA auto-fill follows at once.

--- 7. LoRA list selector ---
20. A model's selector offers Own / Same as Default / Same as <every
    other model with its own list>; it never offers the model itself and
    never offers a model that already shares another list.
21. Give model B "Same as A": B's summary says "A LoRAs"; A's own
    selector becomes disabled and its tooltip names B. Switch B back to
    Own: A's selector enables again and B sees its old bindings.
22. Switch a model with existing bindings from Own to Default: a
    confirmation states how many entries have bindings. Cancel keeps
    Own; accept keeps the bindings but they are ignored (switch back to
    Own later and they return).

--- 8. Regression ---
23. Library "Model:" selector still lists Default + own-list models and
    follows the active model's owner; additions / renames / deletes
    appear without restart.
24. An old `_settings.json` containing `lora_profile_default_name` still
    opens with Default called "Default" (the key is ignored).
25. The rest of Settings (connection, appearance, sounds, prompt
    assembly) is unchanged.
"""
print(__doc__)
