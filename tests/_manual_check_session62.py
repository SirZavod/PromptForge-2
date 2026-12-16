"""Session 62 manual checklist (run on a COPY of real data).

Builder
 1. Add a character that has at least one variation. The Variant row shows
    its own eye button; the eyes of Who / Variant / Outfit form one column.
 2. Variant = default -> eye next to Variant shows the parent's text.
 3. Variant = a variation -> the same eye shows the VARIATION's text.
 4. Eye next to Who always shows the PARENT's text, whatever Variant is.
 5. Eye next to Outfit still shows the outfit text (canon + alias unchanged).
 6. Custom template form: unchanged (no eyes there, Variant row still works).

Library
 7. Select a variation: caption is "Label:", NO grey "Real name ..." line.
 8. Select a canon outfit: caption is "Name (optional):", NO grey line.
 9. Start a new canon outfit: caption "Name (optional):", NO grey line; Save
    still creates <Character>_Canon_N and the alias is still stored.
10. Uncheck / re-check canon: caption switches Name: <-> Name (optional):,
    alias hidden / restored as before.
11. F1 Guide: Library and Builder text mention the real names and the eyes.
