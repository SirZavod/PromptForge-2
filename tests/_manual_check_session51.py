"""Session 51 manual smoke-test checklist — bundled "Default" sounds in
a packaged build.

Same sandbox limitation as every UI/packaging session since Session 3:
no PyQt6 and no audio device here. `python -m py_compile` passes on
every touched file (`backend/sound_manager.py`, `main.py`,
`PromptForge.spec`) and the new pure-logic suite passes
(`python -m unittest tests.test_sound_diagnostics_session51 -v`, 6
tests), but nothing was actually built or played.

Root cause established this session (verified against the repo, not
guessed): `PromptForge.spec` DOES bundle `assets/sounds`
(`datas=[("assets/sounds", "assets/sounds")]`), while the
auto-generated spec produced by `pyinstaller main.py` has `datas=[]`.
A build made with the latter has no wavs inside the bundle, so every
"Default" sound resolves to nothing — silently, which is why this
looked like a code bug.

Run with:  python main.py        (from-source check)
Then:      pyinstaller PromptForge.spec   (packaged check)

--- From source: baseline still works ---
1. Settings -> Sounds: set "Generation ready" to Default, volume ~80.
   Generate a prompt in the Builder. The blip must play as before.
2. Confirm `prompt_forge_data/sound_debug.log` was NOT created — with
   everything present there must be zero diagnostic noise.

--- Packaged build: the actual fix ---
3. Build with `pyinstaller PromptForge.spec` (NOT `pyinstaller
   main.py`). If a previous wrong build left `build/` or `dist/`
   behind, delete both first (or add `--clean`).
4. Confirm the wavs are really inside the build:
   - onedir: `dist/PromptForge/_internal/assets/sounds/` contains
     gen_ready.wav, image_saved.wav, entry_added.wav;
   - onefile: open the exe with 7-Zip / `pyi-archive_viewer` and find
     `assets/sounds/*.wav`.
5. Run the packaged exe from a folder that has no
   `prompt_forge_data/` yet. Set "Entry added" to Default, add any
   library entry -> the blip must play. Repeat for all three actions.
6. `prompt_forge_data/sound_debug.log` must not exist after step 5.

--- Negative test: the diagnostic actually fires ---
7. Build the WRONG way on purpose into a scratch folder:
   `pyinstaller --onefile main.py` (or `--onedir`), run that exe, set
   an action to Default, trigger it. Expect silence — and
   `prompt_forge_data/sound_debug.log` must now contain ONE line
   naming the missing actions and pointing at `PromptForge.spec`.
   Triggering the same action repeatedly must not add more lines.
8. If the wavs ARE present (step 4 ok) but sounds are still silent:
   check `sound_debug.log` for a `QSoundEffect reported Error` line —
   that means the multimedia backend plugin is missing from the
   bundle, not the wavs. Reported line includes the Qt status value.

--- Regression ---
9. Custom sounds (`custom:N`) still play, still delete via the red x
   in the dropdown, and a deleted custom file still resets that action
   to "none" with the usual one-time startup notice.
10. No new dialogs/notices appeared anywhere: this session is
    log-file-only by design (Q4 was answered "log, don't nag").
11. Sound "none" and volume 0 still behave exactly as before.
"""
print(__doc__)
