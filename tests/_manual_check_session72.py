"""Session 72 manual checklist — per-list Active / Inactive.

Automated before this file was written:

    QT_QPA_PLATFORM=offscreen python -m pytest tests/test_model_presets_session72.py -v
    -> 70 tests, passed (mutation-checked)
    plus S45 / S45.1 / S46.2c / S58-S60 / S65-S67 / S69 / S71 modules: unchanged.

Do this on a COPY of your data folder (the new `_active_<id>.json` files are
only created once you toggle or assign under a model with its own list).
Run with `python main.py`; ComfyUI must be connected for Assign / Clear.

Setup: Default has a few characters with Default LoRAs. Settings -> Models:
add "Anima" (LoRA list: Own), "Finetune" (LoRA list: Same as Anima) and
"Plain" (LoRA list: Same as Default).

--- 1. Library selector ---
1. Library -> a character -> LoRA row: `Model:` lists Default and Anima
   only. Finetune and Plain are NOT there.
2. Settings -> Active model = Finetune: the Library selector jumps to
   Anima. Active model = Plain or Default: it jumps to Default.
3. Pick Anima in the Library selector by hand, switch entries and
   categories: it stays on Anima (sticky). Restart PromptForge with
   Finetune active: the Library opens on Anima.

--- 2. Default context is unchanged ---
4. With Default selected, nothing is dimmed except what you marked
   Inactive before. Mark one entry Inactive and Active again: only
   `_active.json` changes; no `_active_<id>.json` appears.

--- 3. Auto rule in a model with its own list ---
5. Select Anima. Characters that carry a LoRA only under Default (or
   another own-list model) are dimmed and sunk to the bottom, like
   manually inactive ones. Characters with no LoRA anywhere, styles,
   scenarios and tools are NOT dimmed.
6. Select a dimmed character, Assign a LoRA under Anima: it turns
   active at once and moves up. Settings is not needed.
7. Right-click it -> Mark Inactive: dimmed. Assign a different LoRA:
   it STAYS inactive (explicit choice wins).
8. A dimmed character -> right-click -> Mark Active: active; Clear its
   Anima LoRA: it stays active.
9. Make a new character while Anima is selected, Assign a LoRA before the
   first Save, then Save: it is active (shows `_active_<id>.json`
   entry "active").
10. Duplicate a character that has an Anima LoRA: the copy is active.
11. A variation of a character with a Default LoRA only is dimmed under
    Anima together with its parent; give the parent an Anima LoRA and
    both wake (the variation inherits).
12. Inactive All / Active All with nothing selected, under Anima:
    everything dims / un-dims; Default's state is untouched.

--- 4. Folders, rename, delete ---
13. Under Anima, mark a folder Inactive. Switch to Default: not dimmed.
    Rename the folder, then delete it: the Anima state follows / goes.
14. Rename and delete an entry that has an Anima state; switch the
    selector away and back: no stale dimming, no ghost entry.

--- 5. Builder ---
15. Settings -> Active model = Anima. Builder -> Who / Style / Scenario /
    Tool / Outfit / Variant lists now omit what is dimmed under Anima;
    switching back to Default brings them back. Values you already
    picked stay in the combos.
16. Active model = Finetune: Builder lists equal Anima's. Active model =
    Plain: they equal Default's.
17. In the Library (Anima selected) wake an entry by assigning a LoRA:
    with Anima active in Settings, the entry appears in Builder at once,
    without restarting.

--- 6. Import / export ---
18. Export the library, import it into a clean data folder: Anima's
    explicit states come along with the model.
19. A Library without any models looks exactly like before S72.
"""
