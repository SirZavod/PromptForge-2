"""Session 73 extra manual checklist -- text encoder type, Sampler and
Scheduler per model.

Automated before this file was written:

    QT_QPA_PLATFORM=offscreen python -m pytest \
        tests/test_model_presets_session73_extra.py \
        tests/test_model_presets_session73_extra_settings.py \
        tests/test_model_presets_session73_extra_builder.py -q
    (nodes repo: python -m unittest tests.test_session70_nodes)

Run with `python main.py` against a COPY of real data and a real ComfyUI
with the PromptForge nodes 1.2.1 (1.2.0 behaves the same: only the node
texts changed). Use a workflow with the Connector, the three PromptForge
loaders and exactly one KSampler.

--- 1. Lists from ComfyUI ---
1. Settings -> Models, expand a model: "Text encoder type", "Sampler" and
   "Scheduler" are enabled and "Assign..." offers the values ComfyUI has.
   Cross-check against ComfyUI itself: open /object_info/KSampler in a
   browser (input.required.sampler_name / scheduler) and
   /object_info/PromptForgeClipLoader (input.required.type): the
   dialogs list the same values. THIS IS THE ONE THING THE AUTOMATED
   TESTS CANNOT PROVE: they run on a faked response shape.
2. Stop ComfyUI, collapse and expand the row: all three fields are
   disabled, the stored values stay visible, one note says ComfyUI is
   not reachable. Start ComfyUI, expand again: the fields come back.
3. Pack older than 1.2.0 (or the pack folder removed): "Text encoder
   type" is disabled with the update note; Sampler and Scheduler still
   work (they are stock ComfyUI).

--- 2. Settings pickers ---
4. Assign a type, a sampler and a scheduler to a model; "Workflow
   default" clears each one on its own. Restart PromptForge: the values
   are still there.
5. Set a sampler in the Default preset: a model with no sampler of its
   own does NOT inherit it (every preset is separate).
6. Rename ComfyUI-side nothing, but hand-edit _lora_profiles.json with a
   sampler ComfyUI does not know: the field shows it in the warning
   colour with "not found in ComfyUI's list" and the run is not blocked.
7. Mouse wheel over any of the three fields does not change them.

--- 3. Builder ---
8. Sampling card: Steps, CFG, Sampler, Scheduler. Switching the active
   model fills Sampler / Scheduler from its preset and clears them when
   the preset has none (nothing inherited).
9. Pick another sampler by hand; add / rename / duplicate a model in
   Settings, disconnect and reconnect: the hand pick stays until the
   next model switch.
10. Wheel over the two dropdowns scrolls the rail, it does not change
    the value.

--- 4. Round trip in real ComfyUI ---
11. Model with type + sampler + scheduler + Steps + CFG + files: queue a
    generation and check ComfyUI's queue / history: the clip loader got
    the type, the KSampler got sampler_name and scheduler, steps / cfg
    came through the Connector.
12. Model with only a sampler set: the scheduler and the clip type in
    the graph keep the workflow's own values.
13. A Qwen-Image-style text encoder with type qwen_image: the run no
    longer fails on a wrong "stable_diffusion" type.
14. A .gguf text encoder with a type from the shared list: if ComfyUI-GGUF
    rejects that type at run time, that is ComfyUI's verdict (the type
    list is the stock CLIPLoader's); note which types fail.

--- 5. Graph edge cases ---
15. Two KSamplers (or one KSampler + one KSamplerAdvanced) in the
    workflow: generation still runs, sampler / scheduler are not
    applied, one status line names the classes.
16. Turn KSampler's sampler_name into an input fed by a Primitive node:
    the link survives, the run goes through, a status line says the
    sampler was not applied because the input is linked.
17. Workflow without any KSampler / without the clip loader: no error,
    no note.

--- 6. Nothing changes without presets ---
18. Fresh data folder, Default only, no values set: Generate behaves
    exactly as before. The two new dropdowns sit on "From workflow" and
    the graph is not touched.
"""
