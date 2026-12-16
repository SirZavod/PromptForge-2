"""Session 75 manual checklist -- the Guide's "Models" section and the
Nodes README.

Automated before this file was written:

    python -m pytest tests/test_guide_content_session12.py \
        tests/test_guide_content_session54.py \
        tests/test_guide_content_session55.py \
        tests/test_guide_content_session59_60.py \
        tests/test_guide_content_session68.py \
        tests/test_guide_content_session75.py tests/test_backend_smoke.py -q
    (nodes repo) python -m pytest tests/test_session70_nodes.py -q

Only reading is needed here; ComfyUI is optional (the Sampling card is
mentioned in the text, not required to read it).

--- 1. Guide: content and layout (each of en / ru / zh / ja) ---
1. Press F1 (or click "❓ Guide") and open the "Models" section (it sits
   right after "LoRA Manager" in the left-hand list).
2. The title reads "Models" / "Модели" / "模型" / "モデル" -- not "LoRA
   models".
3. The text mentions: Default cannot be renamed, the "Models" card,
   file / type / Steps / CFG / Sampler / Scheduler fields, "Workflow
   default" and "Assign…", "Own" / "Same as Default" / "Same as <model>",
   the Sampling card, "From workflow", the "Missing model file" check,
   the "Missing LoRA for model" question, the History record ("Model:"),
   export / import by id, the 1.2.0 node-pack note, the GGUF caveat and
   the older-build warning.
4. Nothing still says "Default model is called:" (that setting is gone).
5. The section scrolls to the end without clipping; switching languages
   does not show the "translation pending" placeholder for Models.

--- 2. Cross-check against the app ---
6. Settings → Models: the labels in the Guide ("Active model:",
   "New model name", "+ Add model", "Diffusion model:", "Text encoder
   type:", "LoRA list:", "Workflow default", "Assign…") match what you
   see.
7. Library → LoRA card: the selector is labelled "Model:", and its
   options read "Own" / "Same as Default" / "Same as <name>".
8. Builder → Sampling: the card is titled "Sampling", Steps / CFG use
   "From workflow" as the placeholder and the Sampler / Scheduler
   dropdowns have "From workflow" as the first row.
9. History: a new ComfyUI generation shows "Model:" in the Generation
   card; the Guide's History paragraph describes exactly that.

--- 3. Nodes README ---
10. Open inwork/Nodes/README.md in a Markdown viewer (or on GitHub):
    the new "Sampling (Steps / CFG / Sampler / Scheduler)" subsection is
    present, the model-loader paragraph says `type` IS patched when the
    preset sets it, and "Release notes" lists 1.1.0 / 1.2.0 / 1.2.1.
11. The install tree shows `tests/test_session70_nodes.py`, and the
    version in the text ("1.2.1") matches pyproject.toml and
    `PACK_VERSION`.
12. Tables and the code blocks render without broken rows.

If any wording is wrong or a UI label differs, send the step number and
the exact text; the fix stays in inwork/ until the session is accepted.
"""
