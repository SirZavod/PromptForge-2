"""Session 59 manual checklist — Library UI for character variations.

Automated before this file was written:

    QT_QPA_PLATFORM=offscreen python -m unittest tests.test_library_variations_session59 -v
    -> 48 tests, OK
    python -m unittest tests.test_guide_content_session59_60 -v   -> OK

Run with `python main.py` against a COPY of your data (back up
prompt_forge_data/ first). The rule throughout: a variation is an
ordinary character file `<Parent>__V<n>` whose sidecar links it to the
parent; its Name field is only a LABEL.

--- 1. Add a variation ---
1. Library -> Characters -> select a saved character that has a canon
   outfit (e.g. kojosHimuro). A compact card with "No variations yet."
   and an "Add variation…" button appears under the Name/Tags card
   (hover the card: tooltip explains copy-not-delta).
2. Click "Add variation…". The confirmation says it copies the SAVED
   text and that later edits to the parent will not update it. Yes.
3. The list expands the parent, the new row "Variation 1" is selected.
   Name field now reads "Label:" with a hint "Real name:
   kojosHimuro__V1 …"; status reads "Editing variation of kojosHimuro:
   kojosHimuro__V1". The tags box holds the parent's text.
4. Type "fox-human" as the label, edit the tags (e.g. add fox ears),
   Save. The row text becomes "fox-human"; the file on disk is still
   kojosHimuro__V1.txt.
5. Add a second variation and give it the same label "fox-human": both
   rows show "fox-human (V1)" / "fox-human (V2)".

--- 2. Tree behavior ---
6. Parent rows are collapsed by default; expand/collapse survives
   switching category and back (not an app restart).
7. Drag the variation row: nothing happens (no drag). Drag the PARENT
   onto a folder: the parent and its variations move together.
8. Right-click a variation: only Mark Inactive / Mark Active, "Go to
   parent", "Delete variation" (no "Move to…"). Mark one Inactive: it
   dims and sorts below its siblings.
9. Search a word that only occurs in a variation's label or text: the
   parent stays visible (auto-expanded) with just the matching child;
   the count includes the child. Search the parent's name: all its
   variations are shown. Clearing search restores your expand state.
10. Select a parent -> the card lists its variations; double-click a
    list row selects that variation; "Go to parent" on a variation
    card goes back.

--- 3. Rename / delete / duplicate ---
11. Rename the PARENT in the Name field and Save. Dialog names how many
    canon outfit(s) and variation(s) will move. Yes -> in Outfits the
    canon outfits are now "<new>_Canon_N" (alias kept), variations are
    "<new>__V<n>" with the label intact, folder placement and image of
    the parent preserved. No -> nothing changes.
12. Duplicate a variation: the copy is a variation of the same parent
    with label "<label> copy". Duplicate a parent: only the parent is
    copied (no children).
13. Delete a variation: only it disappears; the parent and the other
    variations stay. Delete the parent: confirmation lists the canon
    outfit and variation counts; all of them are removed.
14. Outfits -> tick "canon outfit": the character picker lists parent
    characters only (no "…__V1").

--- 4. Data safety ---
15. Restart the app: variations are still nested under the parent with
    their labels. prompt_forge_data/characters has *.meta.json with
    variation_of / variation_label; nothing else was renamed.
16. Export the library and import it into a copy: variations arrive
    nested. Delete the parent file by hand, restart: the orphan shows
    up as an ordinary top-level character (it never disappears).
17. Other categories (Styles, Scenarios, Tools, Outfits) look and behave
    exactly as before; the variations card is hidden there and for a
    brand-new unsaved character.

Known limitation (documented in Guide/README): an OLDER PromptForge
build opened on the same data shows variations as plain characters and
may drop their label/link when it saves them.
"""
