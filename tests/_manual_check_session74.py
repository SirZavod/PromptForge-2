"""Session 74 manual checklist -- History model record, whole-library
export / import, dependency regression and the cross-tab sweep.

Automated before this file was written:

    QT_QPA_PLATFORM=offscreen python -m pytest \
        tests/test_model_presets_session74.py -q

plus the S69-S73-extra model modules, history, library export/import,
variations and comfy worker/client modules.

Run with `python main.py` against a COPY of real data and, where noted, a
real ComfyUI with the PromptForge nodes. Never run this against the only
copy of a real library.

--- 1. History records the model (D30) ---
1. Make a model with all fields set: diffusion file, text encoder,
   text-encoder type, VAE, Steps, CFG, Sampler, Scheduler. Activate it,
   queue one generation through ComfyUI, let it finish.
2. Select that entry in History: the "Generation" card shows
   "Model: <name>", the three files, the text-encoder type, Steps, CFG,
   Sampler and Scheduler. The card body scrolls when the rows do not fit;
   nothing is clipped. The copy icons copy the file names / CFG / sampler
   / scheduler.
3. Generate with Default (no preset fields): the entry says
   "Model: Default" and shows no file rows.
4. Open an entry created before this update (or hand-remove its "model"
   key in a copy of _history.json): it renders exactly as before
   (Resolution / Seed / Steps only).
5. Switch the active model, then look at the older entry again: it still
   shows the model that produced it.
6. Queue a generation, and while it is queued / running switch the active
   model in Settings: the finished entry and the queued item still belong
   to the model that was active at click time.

--- 2. Export / import of the whole library (D20 / D30) ---
7. On a copy of real data add one Own-list model and one model that
   shares it ("Same as <model>"). Bind at least one entry under each.
   Mark one entry Inactive in the own list, and keep one binding dormant
   (switch a model away from Own after it had bindings).
8. Export the library (Library -> export). Import it into a CLEAN data
   folder (or a second empty copy).
9. In the imported folder: both models exist with all preset fields
   (including text-encoder type, Sampler, Scheduler), the shared model
   still points at its source model, the own list's Active/Inactive state
   is preserved, and the dormant bindings are still there (ignored while
   the list is shared, back when it is switched to Own).
10. Import the same archive into a folder that already has a model with
    the same id but different fields: the local model keeps its own
    fields and name (existing ids are never overwritten).
11. Hand-edit the archive's _lora_profiles.json so one model's
    lora_source points at an id that is not in the archive; import:
    that model falls back to "Same as Default" instead of breaking.
12. A library with no models at all exports / imports exactly as before.

--- 3. Dependency report and dialog ---
13. With one Own-list model, one Shared model and dormant bindings:
    open the Library's LoRA dependency report. Rows name the list owner;
    the Shared model's list is not scanned separately; dormant bindings
    are ignored.
14. Apply a candidate from the dialog: it changes the in-use list(s)
    only, wakes a previously auto entry once, and leaves an explicit
    Inactive entry Inactive.

--- 4. Cross-tab sweep ---
15. Rename the active model while Builder is open: Builder's lists and
    Sampling values stay on the same model (id unchanged, no reset).
16. Delete the active model: Builder, Library's Model selector and the
    Sampling card fall back to Default without a crash; a queued item
    still runs with the deleted model's frozen snapshot.
17. Add models until the limit: the 9th Add is disabled with the
    "At most 8 models" note, and Duplicate refuses at 8.
18. Stop ComfyUI: Settings model fields show stored values but Assign is
    disabled; the Builder rail is hidden; no missing-file dialog appears.
    Start ComfyUI again and expand a row: the lists come back.

--- 5. Offline / old pack sanity (already partly covered in S73 extra) ---
19. Old node pack (< 1.2.0): the Sampling card's update note appears;
    Sampler / Scheduler still work (stock ComfyUI); History still records
    the model.
20. A workflow with no PromptForge loader nodes: generation behaves as
    before; History still shows the model name and preset values.

If any step differs, send the step number and what you saw; the fix stays
in inwork/ until the session is accepted.
"""
