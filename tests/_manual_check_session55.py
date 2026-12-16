"""Session 80 manual checklist - the "LM Studio" tab.

This replaces the Session 79 checklist. The tab is the only place the
LLM feature is enabled and configured; the Builder still has no Enhance
button until Session 81. Nothing below needs ComfyUI.

Automated (headless, all green - see the session report for the sweep):

    python -m pytest tests/test_llm_tab_session80.py -q
    python -m pytest tests/test_prompt_wrappers_ui_session79.py \
                      tests/test_settings_wrapper_session55.py \
                      tests/test_prompt_wrapper_session55.py -q
    python -m pytest tests/test_llm_client_session76.py \
                      tests/test_llm_text_session76.py \
                      tests/test_llm_modes_session78.py \
                      tests/test_llm_settings_session78.py \
                      tests/test_llm_markers_session78.py \
                      tests/test_llm_enhance_session78.py \
                      tests/test_prompt_wrappers_session77.py \
                      tests/test_prompt_wrappers_ui_session79.py \
                      tests/test_llm_tab_session80.py -q
    python -m pytest tests/test_lora_models_ui_session66.py \
                      tests/test_model_presets_session71.py -q

Nothing below can be checked without the real app, a real LM Studio and
your eyes.

Run with `python main.py`.

--- 1. The entry and the off state ---
1. Look at the sidebar: a new "LM Studio" row between Gallery and LoRA,
   robot icon. Click it.
2. The page says "Enhance is off", the Connection card is editable,
   "Test connection" is greyed out, and the Model and Modes cards are
   greyed out with a note to enable Enhance.
3. Close PromptForge. Confirm `prompt_forge_data` still has no
   `_llm_settings.json` and no `llm_modes` folder.

--- 2. Enable and the connection ---
4. Start LM Studio, load a chat model, start its local server (Developer
   tab, port 1234 unless you changed it). In PromptForge tick
   "Enable Enhance".
5. `_llm_settings.json` appears with `"enabled": true`. The Model and
   Modes cards become editable.
6. Check the TTL note under the Test button: with a current LM Studio it
   says Generate in ComfyUI unloads first, otherwise the TTL frees it.
   Change the TTL to 60 s, close and reopen PromptForge: 60 s is still
   there.
7. Click "Test connection". Within a few seconds the label reads
   "Connected - N model(s) available". Stop the LM Studio server and
   click again: a plain sentence with a hint appears, no traceback.

--- 3. Model list and sampling ---
8. With the server running, click "Refresh": the combo lists your model
   ids. Pick one.
9. The sampling fields fill from the model family (Qwen: 0.7 / 0.8 / 20 /
   0 / 1.0 / 0.5; Gemma: 0.8 / 0.95 / 64 / 0 / 1.0 / blank). Edit
   Temperature to 0.4, click elsewhere: `_llm_settings.json` stores 0.4
   under `sampling_profiles`.
10. Stop the server, click "Refresh": the chosen model stays in the combo
    (marked "not listed") and the note says the stored model is kept.

--- 4. Modes ---
11. Expand "Danbooru Tags Strict": the header shows "Built-in", the
    system prompt is read-only, and only Duplicate / Export are offered
    (no Save, Delete, Load or Add marker).
12. Click "Duplicate" on it: a copy appears expanded with an editable
    name, prompt, max tokens, sampling overrides, cleaning checkboxes and
    an empty marker list. One JSON file appears in
    `prompt_forge_data/llm_modes/`.
13. Change the name and prompt, click "Save mode": the status says
    "Saved ...", the list keeps the copy expanded, and the JSON file on
    disk has the new values.
14. Add a marker: pick a scope, type a prefix and suffix, tick Verify.
    Save. Reopen the tab: the marker row is back with Verify ticked.
    "Add marker" stops at six.
15. Click "Load prompt from .txt..." on the copy, pick any plain text
    file: the system prompt field shows the file text and the status says
    to save the mode.
16. Delete the copy: a themed confirmation appears; after Yes the row
    disappears and its JSON file is gone.
17. Export a mode to a JSON file, then "Import..." that file: a new copy
    appears with " (imported)" in the name. Check
    `_llm_settings.json`: `active_mode` did not change. Import the same
    file again: the second copy gets a numbered name.

--- 5. Restart and cleanup ---
18. Restart PromptForge with Enhance on: the tab keeps the host, port,
    timeout, TTL, model, sampling values and the expanded mode.
19. Turn Enable off: the Model and Modes cards grey out again. The
    `_llm_settings.json` file remains (it holds your configuration), but
    no request is made and no `llm_modes` content changes while off.

--- 6. What is intentionally not here yet ---
20. No Enhance / Undo button in the Builder, no mode selector and no
    unload-on-Generate until Sessions 81 / 82. No Ollama or generic
    OpenAI backend, so the backend selector stays hidden (D63).
"""
print(__doc__)
