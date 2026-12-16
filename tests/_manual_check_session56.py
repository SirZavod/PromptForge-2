"""Session 56 manual checklist — display-only aliases for canon outfits.

Automated before this file was written:

    QT_QPA_PLATFORM=offscreen python -m unittest tests.test_outfit_alias_session56 -v
    -> 31 tests, OK

Run with `python main.py`.

The rule to keep in mind throughout: the alias is a LABEL. The real
"Character_Canon_N" name remains the key for files, search, grouping,
templates, History, LoRA resolution and prompt text.

--- 1. Card: alias is optional, not a rename ---
1. Library -> Outfits -> select an existing canon outfit (e.g.
   kojosHimuro_Canon_1). The card shows "Name (optional):" with the
   stored alias (empty on a fresh canon outfit) and a dim hint naming
   the real file, e.g. "Real name: kojosHimuro — Canon 1".
2. Type "Office Suit" and click Save. Status reads
   "✓ Saved as kojosHimuro_Canon_1.txt | Office Suit". In the outfits
   folder the file is still kojosHimuro_Canon_1.txt — no "Office
   Suit.txt" appears.
3. Close/reopen the entry (or restart PromptForge): the Name field shows
   "Office Suit" again.

--- 2. Library list and search ---
4. In Canonical Outfits the row reads
   "kojosHimuro — Canon 1 | Office Suit"; Canon 2 without an alias still
   reads "kojosHimuro — Canon 2". Order is still by character/number,
   not by alias.
5. Search "office" -> only Canon 1 is shown. Search "kojosHimuro" ->
   every canon outfit for that character is shown. Search by a tag from
   Canon 1's content -> it is shown. Search "canon 2" -> Canon 2 is
   shown.

--- 3. Builder outfit selector ---
6. Builder -> Standard -> pick kojosHimuro and add an outfit slot. The
   outfit dropdown shows "Office Suit" instead of "Canon 1"; the
   tooltip/row is still tied to the real Canon 1 (preview 👁 opens the
   Canon 1 text).
7. Autocomplete in that dropdown matches "Office", "Canon 1" and
   "kojosHimuro". Picking any of those stores Canon 1.
8. Generate the prompt: the outfit text is the content of
   kojosHimuro_Canon_1.txt; the words "Office Suit" do not appear in the
   prompt unless they are literally part of the outfit's tags.
9. Save a template / add the generation to History, then rename the
   alias to "Business Suit". Restore/re-generate the old template: it
   still resolves Canon 1 and simply shows the new label.

--- 4. Uncheck / re-check canon ---
10. Select Canon 1 (alias "Office Suit") and uncheck "Is this a
    character's canon outfit?". The Name field switches back to
    "Name:", shows "kojosHimuro_Canon_1", and the alias hint disappears.
    The file is not renamed by this alone.
11. Re-check the box: "Name (optional):" and "Office Suit" come back
    without a disk round-trip.
12. Leave the box unchecked, change nothing, and Save: the entry keeps
    its real name; the alias stays hidden in the sidecar and returns if
    you re-check canon later.

--- 5. Duplicate and legacy data ---
13. Select Canon 1 and click Duplicate. The new Canon N starts with no
    alias (its Name field is empty), even though the original had one.
    Give the copy a different alias if desired.
14. Open an older outfit whose sidecar has no display_alias key: it
    behaves exactly as before (real name only, no suffix, no hint
    text about an alias).

--- 6. Prompt text is untouched ---
15. Compare a prompt generated before and after adding an alias with
    the same selections: identical text, byte for byte. The alias never
    enters the prompt.

--- 7. Guide (all four languages) ---
16. F1 / ❓ Guide -> Library / Библиотека / 库 / ライブラリ. Each
    language explains the optional alias, that it never renames the
    file, that Library shows it after the real name, that Builder
    stores Canon N underneath, that unchecking hides rather than
    deletes it, and that Duplicate does not copy it.

--- 8. Regression (quick pass) ---
17. Shared (non-canon) outfits keep the ordinary "Name:" field and
    still rename normally. Active/Inactive, folders, video/image
    attachments, source URL and LoRA binding all behave as before.
"""
print(__doc__)
