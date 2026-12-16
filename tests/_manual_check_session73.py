"""Session 73 manual checklist -- Builder Sampling card, graph patching,
queue freeze.

Automated before this file was written:

    QT_QPA_PLATFORM=offscreen python -m pytest tests/test_model_presets_session73.py -q
    -> 41 passed
    (plus S65 / S66 / S67 / S69 / S70 / S71 / S72 / backend smoke / comfy
    worker modules unchanged and green)

Run with `python main.py` against a COPY of real data and a real ComfyUI
with the PromptForge nodes 1.2.0 (workflow: Connector + the three
PromptForge loaders + KSampler with the Connector's steps / cfg outputs
linked; `Nodes/workflows/ModelsPromptForge.json` is a ready example).

--- 1. Sampling card ---
1. Builder, ComfyUI connected: a card "Sampling" sits between Resolution
   and Tools with two rows, Steps and CFG, both empty with the
   placeholder "From workflow".
2. Settings -> Models: give model A Steps 8 / CFG 1.5 and model B nothing.
   Make A active, open Builder: fields read 8 and 1.5.
3. Make B active: both fields are empty (nothing inherited from A).
4. Type Steps 42 and CFG "3,5" by hand; add / rename / duplicate a model
   in Settings: the typed values stay. Switch the active model: they are
   replaced by the new preset.
5. Disconnect and reconnect ComfyUI: a hand-typed value survives.
6. Steps "many", "0" or "-3", CFG "high" or "-1": pressing Generate
   shows a warning and nothing is queued. CFG "1,5" works.

--- 2. Hints ---
7. Workflow whose Connector has Steps / CFG outputs NOT linked: a dim
   line under the fields says the output is not linked and the field has
   no effect. Link them in the canvas, reconnect: the line is gone.
8. Older node pack (before 1.2.0): the line asks to update the pack.

--- 3. Round trip in real ComfyUI ---
9. Model with a safetensors diffusion model, text encoder and VAE: queue
   a generation, check in ComfyUI's queue / history that the loaders got
   the model's files and the KSampler ran with the preset's Steps / CFG.
10. Same with a GGUF diffusion model (needs ComfyUI-GGUF).
11. Turbo preset (Steps 4, CFG 1), generate; then a preset with empty
    Steps / CFG: the fields clear and the run uses the workflow's own
    widget values.
12. Switch the active model while a generation is queued: the queued item
    still runs with the model it was clicked with (no file or Steps
    change); the next click uses the new one.
13. Workflow with TWO PromptForge Diffusion loaders: generation still
    runs; the loader is not patched and a one-line status note names
    the class. Workflow with none: nothing happens, no note.

--- 4. Missing files ---
14. Assign a file to a model, rename that file on disk, press Generate:
    a "Missing model file" error names the file and nothing is queued.
    While ComfyUI's lists have not loaded yet the run goes ahead with a
    status line saying the model file check was skipped.
15. "Missing LoRA for model" still appears for a model whose list has
    entries without a LoRA, on the list owner.

--- 5. Nothing changes without presets ---
16. Fresh data folder (no models), workflow without PromptForge loaders:
    Generate behaves exactly as before; the Sampling card is the only
    visible difference and does nothing while its fields are empty.
17. t2i, i2i and i2v all behave the same: only nodes present in the
    graph are patched.
"""
