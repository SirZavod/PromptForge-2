"""Session 60 manual checklist — Builder Variant combo (v1).

Automated before this file was written:

    QT_QPA_PLATFORM=offscreen python -m unittest tests.test_builder_variations_session60 -v
    -> 26 tests, OK

Prerequisite: Session 59 checklist done, so you have a character with a
canon outfit and 1–2 variations ("fox-human" at least). Back up
prompt_forge_data/ first.

--- 1. Who + Variant row (Standard) ---
1. Builder -> Standard -> "＋ Add character". Open the Who list: it
   contains parent characters only (no "…__V1" entries).
2. Pick a character WITHOUT variations: no "Variant:" row.
3. Pick the character WITH variations: a "Variant:" row appears between
   Who and Outfit, showing "default". Its list is "default" + labels;
   hover a label: tooltip "Parent — label".
4. Pick another Who, then back: Variant resets to "default".

--- 2. Generation ---
5. Variant = default -> "Generate prompt and copy": text is exactly the
   parent's text (same as before this session).
6. Variant = fox-human -> generate: the variation's text is used, not
   the parent's. Neither "__V1" nor the label appears in the prompt.
7. Choose the parent's canon outfit (alias shown if set): the outfit text
   comes from the PARENT's canon outfit while the character text comes
   from the variation. The 👁 button next to Who previews the VARIATION.
8. Two characters, Settings -> multi-character wrapper "( )": the pair
   encloses variation text + outfit: "First: (fox text, outfit)."

--- 3. LoRA ---
9. While connected to ComfyUI: bind LoRA A to the parent only. Variant =
   fox-human -> "Generate prompt and copy": LoRA Manager auto slot shows
   LoRA A (inherited). Bind LoRA B to the variation: now only B appears.
   Sibling variations' LoRAs never appear.

--- 4. Custom template ---
10. Custom -> a template with [Name 1], [Description 1], [Outfit 1]:
    the character card has the same Variant row. [Name 1] is the PARENT's
    name, [Description 1] the chosen variation's text, [Outfit 1] the
    parent's canon outfit.

--- 5. Live refresh / safety ---
11. With a variation selected in Builder, go to Library and rename its
    label: back in Builder (no restart) the combo shows the new label and
    still points to the same variation.
12. Delete the selected variation in Library: Builder falls back to
    "default" (row hides if none left); generating still works.
13. Mark the variation Inactive: it disappears from the Variant list.
    Mark the PARENT Inactive: the parent leaves the Who list (its
    variations are unreachable). Re-activate both.
14. Add a variation in Library while a Builder slot has the parent
    selected: the Variant row appears without restarting, still on
    "default".
15. Remove the character slot / change template category: no errors.

Known limit: the Variant combo is a plain second dropdown (v1). A
flyout inside the Who dropdown is deliberately NOT built — only after
you've tried v1.
"""
