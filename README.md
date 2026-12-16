# ⚡ PromptForge 2

A desktop app for building AI image- and video-generation prompts out
of reusable building blocks — **styles**, **characters**, **outfits**,
**scenarios**, and **tools** — instead of retyping the same tags every
time, and for driving those prompts straight into a running
**ComfyUI** instance with a generation queue, live preview, LoRA
management, and a results gallery.

This is a full PyQt6 rewrite of the original PromptForge (Tkinter),
with a reworked sidebar-based UI, native window chrome, custom themes,
sound notifications, and a new Image Edit / Img2Video pipeline mode on
top of everything the original text-to-image builder could do.

![PromptForge 2 — Builder tab](screenshots/01-builder.png)

## Features

### Builder
- **Standard builder** — pick a style, add any number of characters with their outfits, pick a scenario, and optionally add tools (anatomy fixers, detailers, or anything that's mostly a bound LoRA with little or no prompt text), then generate a ready-to-paste prompt with one click. Reorder the assembled blocks (style / characters / scenario / tools) however you like, and save your favorite orderings as reusable templates.
- **Custom templates** — write your own prompt skeleton with placeholders like `[Name 1]`, `[Description 1]`, `[Outfit 1]`, `[Style]`, `[Scenario]`, `[Tool]`, and fill them in from dropdowns each time you generate.
- **Tools** — a library category for entries that are mostly (or entirely) about a bound LoRA rather than prompt text — anatomy fixers, hand detailers, sharpness boosts, anything Stable Diffusion effectively needs a helper LoRA for. Unlike every other category, a Tool can be saved with completely empty tags. A Tool's tag can optionally be marked "force to the very start of the prompt", for tools that trigger specific behavior (e.g. `@fixedanatomy`) and need to land ahead of everything else regardless of how the rest of the prompt is ordered.
- **Image Edit (img2img) and Img2Video (img2vid) modes** — a third mode switch alongside the standard text-to-image builder. Load a starting image right inside PromptForge (drag-and-drop or a file picker — no need to Alt-Tab into the ComfyUI browser tab to use its own LoadImage widget) and PromptForge uploads and patches it into the active workflow automatically, the same way it already handles prompt text and LoRA selections. Each mode gets its own Library categories (**Image Actions** / **Video Actions**, plus mode-specific **Tools**) and its own Custom template variables, so i2i/i2v prompt building doesn't get mixed up with t2i entries. An embedded video player shows the finished clip for Img2Video generations without leaving the app.
- **Direct ComfyUI generation with a queue** — connect to a running ComfyUI instance (via the companion custom node) and send your assembled prompt straight to it with **🎨 Generate in ComfyUI**, no copy-pasting. Every click queues a generation (with its own frozen snapshot of LoRAs/strengths/seed) rather than refusing while something's already running — a separate **⏹ Stop** button cancels only the one currently in progress, and **🗑 Clear queue** drops everything still waiting (never the one already generating, matching ComfyUI's own queue UI). Watch live preview frames while it samples, and get the finished image or video back in the Builder tab and the Gallery. Prefer to just build the text? **⚡ Generate prompt and copy** still does that, with or without ComfyUI connected. See [Connecting to ComfyUI](#connecting-to-comfyui) below.
- **LoRA Manager** — attach LoRAs to a generation either manually or automatically (pulled from whichever library entries — characters, outfits, styles, tools — are bound to one), tagged `[M]`(manual lora)/`[A]`(automatic lora) so you always know which is which. Validated against ComfyUI's live LoRA list before every submit, so a missing file is caught up front instead of silently skipping. Collapsible, and your slots/strengths persist between sessions.
- **Sampling card** — Steps, CFG, Sampler and Scheduler sit in the Builder rail next to Resolution and are filled from the active model's preset. Empty Steps / CFG means "use the workflow's value"; Sampler and Scheduler have **From workflow** as their default row. Everything shown there is frozen into each queue item when you click Generate.
- **Enhance with a local LLM** — optional and off by default: send the Positive text to a model running on your own machine and get a rewritten prompt back, with **Undo**, three built-in modes (Danbooru tags strict / non-strict and Prose), custom modes, markers, answer cleaning and sampling overrides. Works with LM Studio, Ollama and any OpenAI-compatible server. Nothing goes to the internet, and while it is off no LLM file is created and no request is made. See [Enhance with a local LLM](#enhance-with-a-local-llm).

### Library
- **Library manager** — a built-in editor for your styles, scenarios, characters, outfits, and tools, with search, per-character "canon" outfits (optionally labelled with a human-friendly display alias such as "Office Suit" while the real `Character_Canon_N` name stays the key), an optional source URL per entry (for crediting/finding the original model or reference), and one bound LoRA per model (used by the LoRA Manager's auto slots, with an adjustable strength right on the entry). While connected to ComfyUI, entries with a bound LoRA are color-coded right in the list — green if it's found, yellow if a same-named file was found elsewhere (worth double-checking), red if nothing matching exists at all.
- **Active / Inactive entries** — mark any entry, or any whole folder, inactive without deleting it. Inactive entries and folders are skipped entirely by the Builder's dropdowns (not just greyed out), so a large library can be trimmed down for a session without losing anything — the Library tab itself still shows everything, dimmed, for browsing.
- **Library subfolders** — organize entries within each category into folders (and nested subfolders) purely for browsing: drag an entry onto a folder, or right-click → **Move to…** for one-off or multi-select moves. Folders sort alphabetically above entries at every level (numbers sort numerically — "Outfit 2" before "Outfit 10" — not character-by-character), expand/collapse individually or all at once, and have zero effect on the Builder, search, or LoRA bindings — an entry's name stays the single thing that identifies it everywhere else. Canon outfits are filed automatically into an always-present **Canonical Outfits** folder so they don't clutter the regular outfit list. See [Library subfolders](#library-subfolders) below.
- **Reference images (and video previews)** — attach a preview image, or a preview video for Video Action/Video Tool entries, to any library entry by dragging a file onto the editor or clicking to browse. Images are auto-converted, resized, and saved next to their entry. The preview size is adjustable with a slider and remembered between sessions.
- **LoRA dependency checking** — a one-click scan of your whole library against ComfyUI's current LoRA list, so you can confirm everything a downloaded library expects is actually in place before generating dozens of characters, not after a confusing result on one of them. If something's missing, it can search for a same-named file elsewhere and offer it as a candidate — applied one at a time with your confirmation, or all at once if every candidate is an unambiguous single match. A genuine name collision (two different LoRAs sharing a filename, e.g. for different base models) is always shown as a real choice, never auto-picked.
- **Library export / import** — back up or share your whole library as a single zip (everything except the disposable ComfyUI preview cache). Importing merges new entries in by name and never overwrites, modifies, or even touches anything that already exists in your library, including Active/Inactive state and folder placement.

### Models (base-model presets)
- **One LoRA list per base model** — a LoRA is trained for one base model, so the same character often needs a different one elsewhere. A *model* is a named preset for one base model (for example "Anima 2.9b"), and every Library entry can hold one LoRA per model. The active model is chosen in Settings and decides which list the Builder uses; an entry is never silently given a LoRA from the wrong base model.
- **Presets, not just names** — every model (Default included) can carry its own diffusion model, text encoder, VAE, text-encoder type, Steps, CFG, Sampler and Scheduler, picked from what ComfyUI actually has. Any field left on **Workflow default** leaves your graph untouched.
- **Shared lists** — a finetune can reuse another model's LoRA list (**Same as Default** / **Same as <model>**) instead of duplicating every binding, and Active / Inactive is kept per list.

### History & Gallery
- **History** — every generated prompt is saved automatically. Entries with an image (only generations run through ComfyUI get one) appear under **Generated Images**, every entry under **All**; the image/video preview, the prompt, the LoRA / Generation / Negative detail cards (the Generation card also records the model that produced the run, with its files, type and sampling values) and a copy button per field all sit in one pane. A missing file says so instead of silently disappearing, and ComfyUI's output folder is remembered between runs so an earlier session's image still opens after a restart.
- **Gallery** — every image or video generated through ComfyUI this session shows up as a thumbnail, with always-visible action buttons, hover-to-reveal-in-explorer, and click-to-open-full-size.

### Look & feel
- **Custom title bar and native window snapping** — a themed title bar that matches the rest of the app instead of the OS default, with real Windows Snap/Snap Layouts support (drag to an edge, or hover the maximize button) rather than losing that OS feature just for having a custom frame.
- **Light / Dark / Custom themes** — pick a base and an accent color and the rest of the palette (backgrounds, borders, text, hover states) is derived automatically, with an automatic contrast check so text never goes unreadable against an unlucky color choice. A custom theme can also carry a user-uploaded background image, with adjustable card opacity and background blur.
- **Sound notifications** — optional sounds for "generation ready", "image saved", and "entry added", each independently selectable (off / built-in / your own uploaded sound) and independently volume-controlled from the Settings page.
- **Prompt assembly wrappers** — Settings can wrap any block of the Standard template (Style / Character / Outfit / Character + Outfit / Scenario / Tools) in a prefix/suffix pair, at most one row per category. The two character scopes can apply **Always** or only when the template has two or more characters; single-character prompts and Custom templates are unaffected, and legacy saved wrappers keep producing byte-identical prompts.
- **In-app guide** — press **F1** or click **❓ Guide** anywhere in the app for a built-in walkthrough: first-run order of operations, how subfolders/Tools/LoRA Manager/models/the queue/Active-Inactive actually work, Enhance with a local LLM, and the ComfyUI "last active workflow tab" behavior below. English, Russian, Mandarin Chinese and Japanese are fully written.
- All data is stored locally in plain `.txt` / `.json` / `.jpg` files — easy to back up, sync, or edit by hand.

## Screenshots

| Builder | Library |
|---|---|
| ![Builder](screenshots/01-builder.png) | ![Library](screenshots/02-library.png) |

## Getting started

### Requirements

- Python 3.9+ (Windows or Linux; see [Data & storage](#data--storage) for where files live on each)
- [`PyQt6`](https://pypi.org/project/PyQt6/) — the UI toolkit
- [`Pillow`](https://pypi.org/project/pillow/) — image conversion, resizing, and previews for library reference images and the Gallery
- A running [ComfyUI](https://github.com/comfyanonymous/ComfyUI) instance with the **PromptForge Connection** custom node package installed (node pack **1.2.0 or newer** for model presets: text-encoder type, Steps and CFG) — only if you want direct ComfyUI generation. Everything else works fully without it.

### Run from source

```bash
pip install -r requirements.txt
python main.py
```

On first launch, a `prompt_forge_data/` folder is created right next to the program — see [Data & storage](#data--storage).

### Linux

Linux is a first-class supported platform: a `.desktop` file is included under `packaging/linux/`, and prebuilt Linux binaries are published on GitHub Releases alongside the Windows `.exe` (built inside an older pinned Ubuntu container for broad `glibc` compatibility, not directly on the latest runner image, so it runs on older-but-still-common distros too).

## Sample library

A small starter library ships in this repo — a handful of styles, characters, scenarios, and outfits, all plain text descriptions with **no LoRA bindings**, just so there's something to look at and generate from immediately instead of staring at an empty Library tab.

To use it: **Library tab → 📥 Import library** and pick the zip from this repo. Since it's a clean import into an empty library, everything in it will be added (see [Library export / import](#library-export--import) for what happens on a name clash, if you're merging it into a library you've already started building).

## Building a standalone .exe / Linux binary

The repo ships a `PromptForge.spec` (PyInstaller) and a GitHub Actions workflow (`.github/workflows/release.yml`) that builds both a Windows `.exe` and a Linux binary automatically whenever a version tag is pushed, and attaches both to the same GitHub Release. You don't need a Linux machine to produce the Linux build — GitHub's own runners do it.

To build locally instead:

```bash
pip install pyinstaller
pyinstaller PromptForge.spec
```

> **Always build with `pyinstaller PromptForge.spec`.** Running
> `pyinstaller main.py` makes PyInstaller generate a fresh spec with
> `datas=[]`, so the bundled sounds and other assets are silently left
> out of the build (this was the root cause of the "no sound in the exe"
> bug). If a build behaves differently from `python main.py`, check that
> it came from the committed spec.

The result lands in `dist/`, with `icon.ico` (Windows) / `icon.png` (Linux) picked up automatically.

## Connecting to ComfyUI

Direct generation requires the companion [**PromptForge Connection**](https://github.com/SirZavod/PromptForge-Nodes/tree/main)
custom node package installed in `ComfyUI/custom_nodes/` (separate
install — see that package's own repository).

1. Place a **PromptForge Connector** node in your ComfyUI graph (and, optionally, a **PromptForge Multi Lora Loader** node for i2i/i2v graphs), wired up per the node package's README.
2. To let model presets switch models, add the three **PromptForge Diffusion / Clip / VAE Loaders**, wire the Connector's `steps` / `cfg` outputs to your sampler, and let the app patch their widgets — see [Models](#models-base-model-presets). The text-encoder type, Steps and CFG need node pack **1.2.0 or newer**; Sampler and Scheduler are patched into stock ComfyUI nodes and work with any pack version.
3. In PromptForge's Builder tab, open the **ComfyUI** panel and tick **"ComfyUI connected?"**.
4. Build your prompt as usual, then either:
   - **⚡ Generate prompt and copy** — assembles the prompt and copies it to the clipboard, same as always, ComfyUI untouched.
   - **🎨 Generate in ComfyUI** — patches your prompt / negative prompt / seed / resolution, the LoRA Manager selections, the active model's files / type / Steps / CFG / Sampler / Scheduler, and the loaded input image for i2i/i2v (if any) into the live graph and submits it. The **"Latest ComfyUI image"** panel shows live preview frames while it samples, then the finished result — which also lands in the **Gallery** tab.

Live preview depends entirely on ComfyUI's own **Settings → Comfy →
Execution → Live preview method**. If it's set to `none`, no frames
arrive — that's ComfyUI's setting, not a PromptForge toggle.

> **Live preview stopped working after a ComfyUI update?** A few users
> have reported live preview silently breaking after updating to the
> latest ComfyUI, even with the setting above configured correctly. This
> isn't a PromptForge issue — it's been resolved for them by launching
> ComfyUI with an explicit preview method flag, e.g.
> `--preview-method latent2rgb` (or another supported method). Worth
> trying if preview frames stopped arriving right after an update.

### ⚠️ Generation always targets the *last active* workflow in the browser

PromptForge has no concept of "which workflow you meant" — it asks the
bridge for whatever graph was most recently active in the ComfyUI
browser tab, and submits to that. Concretely:

- If you have two workflows open — say **Anima** and **Klein**, each
  with a Connector node — and **Klein** was the last tab you clicked on
  (even just to glance at it, no editing required), your next
  **🎨 Generate in ComfyUI** goes to Klein. You can close that tab
  immediately afterward; the generation still runs.
- Click over to the Anima tab and back, and the next generation goes to
  Anima instead — LoRAs included.
- This holds even if you close the browser tab, close the browser
  entirely, or kill the browser process afterward — ComfyUI keeps using
  whichever workflow was last active. That also means you can free up
  the RAM a browser tab uses once you've confirmed the right workflow is
  active, without affecting generation at all.

**Rule of thumb:** whichever ComfyUI workflow tab was open last is where
the job is going.

### How model presets are patched into the graph

Everything is opt-in and tolerant — a preset can never make a run fail
just because the graph doesn't have a matching node:

- **Empty field = hands off.** A field left on **Workflow default** (or a
  blank Steps / CFG) never touches the workflow, field by field.
- **Exactly one node per target.** Diffusion model, text encoder and VAE
  are written into the single **PromptForge Diffusion / Clip / VAE Loader**
  node; the text-encoder `type` only into the **PromptForge Clip Loader**
  (a stock `CLIPLoader` is left alone). Sampler and Scheduler go into the
  single `KSampler` / `KSamplerAdvanced` node (both classes counted
  together). No such node → nothing happens; two or more → that field is
  skipped and a status line names the class.
- **Links are never overwritten.** If a widget has been turned into an
  input fed by another node (e.g. a Primitive driving `sampler_name`),
  PromptForge leaves it and says so in the status line.
- **Patching happens on the fetched copy of the graph**, so nothing is
  saved into your ComfyUI canvas and a preset can't leak into the next
  model.
- **GGUF** files are listed and loaded only if the third-party
  [ComfyUI-GGUF](https://github.com/city96/ComfyUI-GGUF) pack is installed;
  it isn't part of ComfyUI or PromptForge. A GGUF text encoder may accept
  fewer `type` values than the stock loader — ComfyUI has the last word.
- The first generation after switching models is slower, because ComfyUI
  has to load the new weights.

## Library subfolders

Each category in the Library tab can be organized into folders and
nested subfolders — purely as a browsing aid. Folders are never part
of an entry's identity: an entry's name is still the one thing the
Builder, search, history, and LoRA bindings care about. You can rename
a folder, move its contents around, or delete it entirely without
touching a single `.txt`/`.jpg`/`.meta.json` file on disk.

- **Creating a folder** — right-click anywhere in the list (an entry, a
  folder, or empty space) → **New folder…**. Right-click a folder →
  **New subfolder here** to nest one inside it.
- **Moving entries in** — either drag an entry (or a multi-selection made
  with Shift/Ctrl) onto a folder, or right-click → **Move to…** and pick
  a destination, including back to the category root.
- **Expand / collapse** — click a folder's disclosure arrow to open or
  close it, or use the **▾ Expand all** / **▸ Collapse all** buttons
  above the list to do it for the whole category at once.
- **Sorting** — folders always sort above entries, alphabetically, at
  every level of nesting. Sorting is "natural" — embedded numbers compare
  numerically, so "Outfit 2" comes before "Outfit 10".
- **Search** — typing in the search box filters by entry name/content
  only; a folder's own name is never part of the match. Folders
  containing a match auto-expand for the duration of the search.
- **Canon outfits** — automatically filed into a dedicated **Canonical
  Outfits** folder the moment an outfit is marked as a character's canon
  outfit. That folder is system-managed: it can't be renamed or deleted.
- **Canon display aliases** — a canon outfit's Name field is optional and
  acts as a human-friendly label (for example "Office Suit"). It never
  renames the file or changes the real `Character_Canon_N` key: the
  Library list shows `Character — Canon 1 | Office Suit`, the Builder
  outfit selector shows the alias while storing `Canon N`, and search
  matches both. Unchecking "canon" hides the alias without deleting it;
  Duplicate copies the entry without the alias. The editor shows no
  explanatory text about real names; they are documented in the in-app
  Guide.
- **Character variations** — a character can own alternative looks
  ("human", "fox-human") without becoming separate characters. Select a
  saved character and use **Add variation…** in its Variations card; the
  variation starts as a copy of the saved text (later edits to the parent
  do not change it). Variations are nested child rows under their parent
  in the list and travel with it when it is moved, renamed or deleted
  (renaming/deleting asks first and names what is affected). The Name
  field of a variation is its display label; the real file name
  `<Parent>__V<n>` never changes. Canon outfits are inherited from the
  parent; a LoRA bound to a variation replaces the parent's, otherwise the
  parent's applies. In the Builder, Who lists parent characters only and a
  **Variant:** row (default = the parent) appears for characters that have
  active variations, in Standard and Custom templates; in Standard slots
  the 👁 next to Who previews the character and the 👁 next to Variant
  previews the chosen variation. An older build
  opened on the same data shows variations as ordinary characters and may
  drop their label/link when saving.

## Active / Inactive entries

Every Library entry, and every folder, can be marked **Inactive**
without deleting it. Inactive entries — and everything inside an
inactive folder — are skipped entirely by the Builder's dropdowns, not
just shown greyed out. Useful for trimming a large library down to
what you actually want available this session without losing anything
permanently.

- Right-click an entry (single or multi-select) or a folder →
  **Mark Inactive** / **Mark Active**.
- Two bottom-bar buttons, relabeled to show a count whenever something's
  selected ("Set N Inactive" / "Set N Active"), otherwise apply to the
  whole current category.
- The Library tab itself still shows inactive entries (dimmed) for
  browsing — only the Builder's dropdowns actually exclude them.
- An entry is inactive if it's flagged itself, or if any parent folder
  is flagged — checked live, nothing is silently propagated onto the
  entry itself.
- With extra models, state is kept per LoRA list: for a model other than
  Default, an entry that carries a LoRA under another list but none
  under this one is inactive by default, and assigning a LoRA under this
  model wakes it once. See [Models](#models-base-model-presets).

## Tools

Tools are library entries (their own category, alongside styles,
scenarios, characters, and outfits — with a separate set for Image
Edit and Img2Video mode) for things that are mostly — or entirely —
about a **bound LoRA** rather than prompt text: anatomy fixers, hand
detailers, sharpness boosts, anything Stable Diffusion effectively
can't do without a helper LoRA. Unlike every other category, a Tool
can be saved with **completely empty tags** — its only job might be
feeding the LoRA Manager's auto slots.

If a Tool *does* have a short tag (some workflows trigger specific
behavior with something like `@fixedanatomy`), check **"Force this
tool's tag to the very start of the prompt"** in the Library editor.
That tag then always lands as the very first thing in the assembled
prompt — ahead of Style/Characters/Scenario — no matter how you've
reordered everything else via **Block order…**.

Tools work in both the Standard builder (its own collapsible "▸ Tools"
section, collapsed by default) and Custom templates, via the `[Tool]`
variable.

## Models (base-model presets)

A LoRA is trained for one base model, so the same character usually needs a
different LoRA when you move it to another base. PromptForge keeps **one LoRA
list per model**: a *model* is a named preset for one base model (for example
"Anima 2.9b") that holds everything needed to switch to it — diffusion model,
text encoder, VAE, the text encoder's `type`, and optionally Steps, CFG,
Sampler and Scheduler.

**Default** is implicit: the LoRAs you already bound to your entries *are* the
Default model. Nothing is converted, a library with no extra models behaves
exactly as before, and Default is always called "Default" — it cannot be
renamed.

### Settings → Models

The card sits at the bottom of the Settings page. Every model — Default first —
is a collapsed row with a one-line summary; click it to expand.

- **Active model:** chooses the model the Builder works with. It applies at
  once, without a restart, and is remembered between sessions.
- **+ Add model** adds a model (at most 8 besides Default); each row has
  **Name:**, **Duplicate** and **Delete**. Deleting asks first and says how
  many entries and other models are affected.
- **Diffusion model:**, **Text encoder:**, **VAE:**, **Text encoder type:**,
  **Sampler:** and **Scheduler:** are pickers with two rows — **Workflow
  default** (leave that part of the graph alone) and **Assign…** (a searchable
  list of what ComfyUI actually has). Nothing can be typed by hand, so a file
  ComfyUI doesn't know cannot be selected.
- **Steps:** (1–10000) and **CFG:** (0–100, dot or comma) can stay empty,
  meaning "from workflow".
- The card needs ComfyUI: its lists come from ComfyUI's live model folders and
  node definitions. Without a connection it shows **Connect to ComfyUI to
  manage models**.
- A **GGUF** text encoder may accept a narrower set of types than the stock
  loader. A type that passes validation can still fail while the graph runs —
  ComfyUI has the last word, so pick one your GGUF loader accepts.

### LoRA list source

For every model except Default, **LoRA list:** offers **Own**, **Same as
Default** or **Same as <model>**. A shared model has no bindings of its own and
uses the source model's list — exactly what a finetune needs. Bindings made
while the list was its own are kept, not deleted: they are dormant while the
list is shared and come back when you switch to **Own**. A model that other
models point at cannot change its list until they are re-pointed; its selector
is disabled and the tooltip names them.

Bindings are edited per entry in the Library: the LoRA card's **Model:**
selector decides which model **Assign**, **Clear** and the strength spinner act
on. It is independent of the active model (you can prepare another model
without switching to it), stays on your choice while you move between entries,
and only lists Default plus models that own their list.

### Strict behaviour

An entry with no LoRA under the active model's list contributes **no LoRA**:
PromptForge never substitutes one from another base model. Pressing **🎨
Generate in ComfyUI** in that situation lists the affected entries in a
**Missing LoRA for model** window and asks whether to generate without them
anyway — it is a question, not an error. Entries with no LoRA at all (most
styles and scenarios) never trigger it, and the missing-file check still runs
first and still stops the run.

### Sampling

Builder's rail runs Seed → Resolution → **Sampling** → Tools. Steps and CFG are
editable; Sampler and Scheduler are dropdowns whose first row, **From
workflow**, leaves that widget alone. Switching the active model fills the card
from its preset; an empty preset value clears the field instead of inheriting
the previous model's value, and a manual edit lasts until the next switch.

Sampler and Scheduler are written straight into the workflow's sampler node;
Steps and CFG travel through the PromptForge Connector, so its `steps` / `cfg`
outputs have to be wired to the sampler's own inputs. Exactly one sampler node
is patched — `KSampler` and `KSamplerAdvanced` counted together; with two or
more of either, those fields are left alone and a status line says why. A
widget that is fed by a link is never overwritten either.

### Files, queue and History

Before anything is submitted, the three file names are checked against
ComfyUI's live lists. A missing one opens **Missing model file** and the run
does not start; when the lists are not loaded (ComfyUI offline, an error, an
older node pack) the check is skipped with a status line instead of a false
miss.

The active model is frozen into each queue item at click time, together with
its files, `type`, Steps, CFG, Sampler and Scheduler — switching models
afterwards never changes an item already queued. History records the same
snapshot: the Generation card shows **Model:** and the values the run used,
while entries created before this feature keep their old Resolution / Seed /
Steps card.

### Active / Inactive per list

Default keeps its usual Active / Inactive map; each model that owns its own
list gets a separate one. For a non-Default model, an entry that carries a LoRA
under another list but none under this one is inactive by default, and
assigning a LoRA under this model wakes it once — after that, explicit choices
are never changed automatically.

### Export, import and older builds

Models travel with a Library export and are matched by their internal id, never
by name. Models the zip brings that you did not have are added and reported as
**Added LoRA models** (a name that is already taken gets a " (2)" suffix);
existing ids keep their local fields. A shared model keeps its source when
that source is in the archive too, and falls back to **Same as Default**
otherwise. Per-list Active / Inactive maps travel with their model.

A PromptForge build from before Models doesn't know the new fields and bindings
and will drop them the next time it saves an entry — keep one version per
library.

## Enhance with a local LLM

Enhance is optional and **off by default**. With it on, the Builder shows
an **Enhance** row under the Positive box: the text there is sent to a
local language model and the rewritten prompt replaces it. Nothing leaves
your machine. Three backends are supported: [LM Studio](https://lmstudio.ai/),
[Ollama](https://ollama.com/), and any server with an OpenAI-compatible
chat API. With the feature off, the app makes no LLM request and creates
no LLM file.

### Setup

1. Choose a backend in the **🤖 LLM** tab. Start the server and download
   one small instruct model. A 4B model is a good balance; 2B is faster
   and simpler.
   - **LM Studio** — start its local server (the **Developer** or
     **Server** tab), port 1234 by default.
   - **Ollama** — install it, run `ollama serve` (port 11434 by default)
     and pull a model, for example `ollama pull gemma3:4b`.
   - **OpenAI-compatible** — start the server and type its host and port.
     The port field is blank until you enter one because there is no
     universal default.
2. In PromptForge, open **🤖 LLM** in the sidebar, tick **Enable
   Enhance**, keep the host and port unless you changed them, and press
   **Test connection**.
3. Pick the model in the **Model** card. The Enhance row appears in the
   Builder.

A reasoning model can spend a long time "thinking" and return an empty or
noisy answer. On Ollama, tick **Disable thinking** in the Model card for
that model; PromptForge then sends `think: false` with every request. LM
Studio has no such switch over its API, so turn thinking off once in the
model's prompt-template settings inside LM Studio. PromptForge also strips
`<think>` blocks from any answer.

For **Ollama**, the recommended model is **Gemma 3 4B** (`ollama pull
gemma3:4b`). Reasoning models such as Qwen can spend the entire 4096-token
Ollama budget on thinking with these system prompts and return no final
answer, even with **Disable thinking** ticked; they need different system
prompts to be useful with Ollama. LM Studio does not have this 4096-token
cap and works with those models as well. The error hint suggests raising
**Max tokens** or disabling thinking when an empty answer hits the limit.

### Built-in modes

- **Danbooru Tags Strict** — keeps your tags and rewrites them as a clean,
  comma-separated Danbooru-style list. Use it when the prompt is already
  a tag list.
- **Danbooru Tags Non-Strict** — may add descriptive tags and a little
  natural-language detail around the existing ones.
- **Prose** — writes a short English description instead of a tag list.
  Use it for sentences and scenes, or when your workflow handles natural
  language well.

The mode selector sits next to Enhance. The choice is remembered and
shared with the LLM tab. Press **Enhance**, watch the status line
(**Loading model:**, **Generating:**), and press **Undo** to get the
original text back. Enhancing the result continues from that result;
editing by hand makes the edited text the new starting point. **Generate
prompt and copy** clears the Enhance state and becomes the new baseline.

### Custom modes, markers and cleaning

**New mode** starts empty; **Duplicate** copies a built-in or custom mode
(the safe way to start from a working prompt). Built-in modes cannot be
edited. The editor holds a name, the system prompt, **Max tokens**,
optional sampling overrides, answer-cleaning switches and markers.
**Export** / **Import** move one mode as JSON, and an imported mode is
never activated automatically. Deleting the active mode falls back to the
first built-in with a note.

Markers exist only in the request: they are stripped from the answer and
never reach Positive or ComfyUI. A **Verify** marker makes PromptForge
compare the text inside its pair with the original block — if it changed,
you choose **Keep** or **Discard**. Markers are not the same as the
Settings wrappers: a wrapper changes the grouping of the text you
actually use, while a marker is visible only to the language model.

A custom mode is a system prompt plus a few settings. The rules that
matter most: give the model one job, keep examples different from real
input, forbid unwanted tags in concrete words, state the exact output
shape (one line, no explanations, English), put the user's tags first and
ask for them to be copied exactly, always set Max tokens, and test with
10 identical runs (clean in at least 8).

### VRAM and ComfyUI

A loaded model stays in memory until it is unloaded or its idle lifetime
(**Model TTL**, 600 s by default) runs out. **Generate in ComfyUI**
cancels a running Enhance, asks the server to unload, then queues — the
unload is waited for at most 10 seconds, never freezes the window, and a
failure never blocks generation. LM Studio and Ollama support the explicit
unload; a generic OpenAI-compatible server cannot unload and has no TTL,
so it manages its own memory and the step is skipped. An older LM Studio
or Ollama without the unload route keeps the model until the TTL expires.
While a ComfyUI job is queued or running, Enhance is greyed out with a
tooltip.

Sampling profiles are stored per backend and per model, and a model id is
cleared when you switch backends because names are server-specific. Each
profile also has **Max tokens**: it overrides the mode's limit, and a blank
value uses the mode's limit. Ollama caps it at 4096 (a larger value is saved
as 4096); LM Studio and OpenAI-compatible allow much higher limits. Ollama
receives sampling inside `options` with a mandatory context size
(`num_ctx`, at least 4096), and `max_tokens` becomes `num_predict`.

### Older builds

A PromptForge build from before Enhance ignores `_llm_settings.json` and
the `llm_modes/` folder, keeps working with your library, and does not
delete them. Keep one PromptForge version per library if you switch back
and forth. A Library export deliberately leaves both out, because
`_llm_settings.json` can contain your server token.

## Generation queue

Clicking **🎨 Generate in ComfyUI** always succeeds immediately — it
adds your current prompt, seed, resolution, and LoRA snapshot to a
queue rather than refusing if something is already generating.
Everything about that click (including which LoRAs and strengths are
active right then) is frozen into that queue entry; changing a LoRA
strength afterward only affects *future* clicks, never one already
queued.

Exactly one job runs with ComfyUI at a time; queued items wait their
turn and start automatically as each one finishes. **⏹ Stop** cancels
only the one currently running, then the next queued item starts
automatically. **🗑 Clear queue** removes everything still *waiting*,
but never the one already generating — use Stop for that one
specifically. The small counter next to Generate ("📋 generating +
*N* queued") distinguishes "something's already running, *N* more
behind it" from "nothing running, *N* waiting to start".

## LoRA dependency checking & auto-link

**🔍 Check LoRA dependencies** (Library tab, requires a ComfyUI
connection) scans every entry in every category — including canon
outfits — for its bound LoRAs (Default plus every model that owns its own
list), and reports anything ComfyUI's current LoRA list doesn't actually
have, grouped by which entry(ies) use it and naming the list next to each
row.

If something's missing, **🔎 Find candidates** searches ComfyUI's LoRA
list for files with the same *filename* under a different folder. A
single match can be applied with one click — or all single-match
candidates at once — but a **name collision** (two or more files
sharing a filename, e.g. for two different base models) is always
shown as a real choice, never auto-picked. Applying a candidate
re-points exactly the binding that was missing and leaves the entry's
video, alias and variation data alone. Dormant bindings of a model that
shares another model's list are skipped.

While connected to ComfyUI, this same check also drives small color
indicators directly in the Library list: green for an exact match,
yellow for "a candidate exists but isn't a confirmed match" (including
collisions), red for "nothing found at all". The colors disappear the
moment you leave the Library tab or disconnect ComfyUI.

## Library export / import

**📦 Export library** zips your whole `prompt_forge_data/` folder
(everything except the disposable ComfyUI preview cache, the custom
Enhance modes in `llm_modes/` and `_llm_settings.json`) for backing
up or sharing. **📥 Import library** merges another exported zip into
your current library, category by category — strictly by name: if an
entry already exists, the incoming one is skipped and your existing
entry is left completely untouched. Active/Inactive state and folder
placement come along with the import. A report afterward lists exactly
what was imported and what was skipped.

LoRA models travel with the export too: the model list (names, preset
fields, LoRA-list sources) and each model's own Active/Inactive map are
merged in, matched by internal id rather than by name. Models the zip
brings that you did not have are added and reported as **Added LoRA
models** (a name that is already taken gets a " (2)" suffix), and their
per-entry bindings arrive with the entries.

## In-app guide

Press **F1**, or click **❓ Guide** in the top bar, anywhere in the app
for a built-in walkthrough — the actual order to do things in on first
launch, how subfolders/Tools/Active-Inactive/the LoRA Manager/models and
the Sampling card/the generation queue work, Enhance with a local LLM, and
the ComfyUI "last active workflow tab" behavior from above. English,
Russian, Mandarin Chinese and Japanese are fully written; other
languages are switchable from the same window and explicitly marked if a
section is still pending translation, rather than silently falling back
to English without saying so.

## What's new

- **Models without ComfyUI** — the Models card stays usable while ComfyUI
  is disconnected: add, rename, duplicate and delete models, and edit Steps
  and CFG. Only the pickers fed by ComfyUI (files, text-encoder type,
  Sampler, Scheduler) are disabled, with a note. Rename / Duplicate / Delete
  are on each row's right-click menu, a filter box finds a model in a long
  list (the active one stays visible), and the cap is 99. Deleting a model
  asks first and names the entries and models that lose it. See
  [Models](#models-base-model-presets).
- **Safer Library import and export** — model presets travel in the archive
  and every imported path is checked against the local ComfyUI lists: a
  file, type, sampler or scheduler this ComfyUI does not have is reset to
  the Default model's value and named in the report. With ComfyUI offline
  the values are kept and the report says they were not checked. A binding
  whose model has no definition in the archive becomes
  `Imported model <id>`, keeps its bindings and shows "needs setup" until
  renamed.
- **Assign LoRA to several entries** — right-click a multi-entry selection
  in Library and choose Assign LoRA… / Clear LoRA… for Default or any
  model; shared lists resolve to their owner, existing strengths are
  preserved and one summary reports the result.
- **Active inside an Inactive folder** — marking an entry Active now wins
  over an Inactive folder for Default and every model list, and
  re-inactivating the folder keeps that explicit Active state.
- **Fixes** — the model filter no longer hides the active model, including
  Default; an import no longer drops a binding whose model definition is
  missing.
- **Enhance with a local LLM** — optional local-LLM rewrite of the
  Positive text. Enable it in the **🤖 LLM** tab (backend, host, port,
  token, timeout, model TTL, **Test connection**, model list, sampling
  profile), pick one of the three built-in modes or your own, and press
  **Enhance** in the Builder. The answer is cleaned (`<think>` blocks,
  fences and wrapping quotes are always removed; the built-ins also turn
  `_` into a space, while new modes start with that switch off) and
  replaces the text, with **Undo** one click away. Off by default: no
  request is made and no LLM file is created while it is off. See
  [Enhance with a local LLM](#enhance-with-a-local-llm).
- **Ollama and OpenAI-compatible backends** — the LLM tab now offers a
  backend selector next to LM Studio. Ollama speaks its native API
  (`/api/tags`, `/api/chat`, `/api/ps`), unloads with `keep_alive: 0`,
  sends a mandatory `num_ctx` (at least 4096) and can disable thinking
  per model. A generic OpenAI-compatible server uses `/v1/models` and
  `/v1/chat/completions`, cannot unload, has no TTL and manages its own
  memory. Sampling profiles (including per-model **Max tokens**, capped at
  4096 for Ollama) and the thinking switch are stored per backend and
  model, and switching backends clears the model id without losing the
  other server's profiles. Ollama support is marked experimental.
- **Custom modes** — a name, system prompt, Max tokens, sampling
  overrides, answer cleaning and markers, with **Duplicate**, **Export**
  and **Import** (JSON). Built-ins cannot be edited; an imported mode is
  never activated automatically. A **Verify** marker whose block came back
  changed asks **Keep** or **Discard**.
- **VRAM-aware lifecycle** — **Generate in ComfyUI** cancels Enhance,
  unloads the model when the backend supports it (awaited for at most
  10 s, never blocking), then queues; the TTL goes on every request where
  the backend has one. Enhance is unavailable while a ComfyUI job is
  queued or running and comes back afterwards.
- **Prompt assembly wrappers** — per-category prefix/suffix rows in
  Settings (Style, Character, Outfit, Character + Outfit, Scenario,
  Tools), with **Always** / **Multiple** for the two character scopes.
  Old saved multi-character wrappers migrate automatically and keep
  producing byte-identical prompts.
- **Fixes** — a fresh LM Studio backend now lists the loaded instance and
  unloads by its id (the old model-key body was rejected by current
  servers); an unload failure shows a short hint instead of the server's
  JSON body; repeat clicks cannot start two unloads; a deleted active mode
  falls back once with a note instead of on every refresh.
- **Older builds** — a build from before Enhance ignores
  `_llm_settings.json` and `llm_modes/`, keeps working with the library,
  and does not delete them. Library export leaves both out on purpose
  (the settings file can contain the server token). Keep one version per
  library.
- **Guide** — the in-app guide gains a full **LLM servers** section
  covering LM Studio, Ollama and generic OpenAI-compatible servers, plus
  rewritten **Settings** / **Prompt assembly** text in English, Russian,
  Chinese and Japanese, including a "Writing your own system prompt"
  checklist.
- **Models** — one LoRA list per base model, with per-model presets for
  the diffusion model, text encoder, VAE, text-encoder type, Steps, CFG,
  Sampler and Scheduler. Pick the active model in Settings, and share
  another model's list for a finetune. Files, `type`, Sampler and
  Scheduler are chosen from ComfyUI's own lists through an **Assign…**
  dialog — nothing is typed by hand. See
  [Models](#models-base-model-presets) and
  [How model presets are patched](#how-model-presets-are-patched-into-the-graph).
- **Per-list Active / Inactive** — each LoRA list keeps its own state;
  entries bound only to other models start inactive and wake once when
  you assign a LoRA under the current model.
- **Fixes** — applying a LoRA candidate in the dependency check no longer
  drops the entry's video link; the Library editor no longer writes a
  stale LoRA path back after a candidate is applied; Library **Duplicate**
  now carries extra LoRA bindings; expanding a model row in Settings no
  longer crashes.
- **Sampling card** — Steps / CFG / Sampler / Scheduler in the Builder
  rail, filled from the active model and frozen into every queue item.
- **History** — each ComfyUI generation now records the model that
  produced it, with its files and sampling values.
- **Character variations** — alternative looks for one character
  (nested in the Library, a *Variant* row in Builder), see above.
- **Canon outfit aliases** and per-category **prompt assembly wrappers**.
- **History rework** — new layout, `Generated Images` / `All` filter,
  per-field copy buttons, remembered ComfyUI output folder.
- **Crash log** (`crash.log`) and sound diagnostics (`sound_debug.log`).
- **UI polish** — theme-aware tree arrows, a 👁 preview on the Variant
  row, no explanatory clutter in the Library editor.

## Data & storage

`prompt_forge_data/` always appears **right next to the program itself**
— the `.py` file when run from source, or the executable when run
compiled — regardless of which folder you happened to launch it from:

```
prompt_forge_data/
├── styles/
│   ├── cityStyle.txt
│   ├── cityStyle.jpg           # optional reference image, same name as the entry
│   └── cityStyle.meta.json     # optional: source URL / bound LoRAs per model / force-to-start flag for this entry
├── scenarios/
├── characters/
├── outfits/
├── tools/
├── image_actions/              # Image Edit (img2img) mode library entries
├── video_actions/               # Img2Video mode library entries
├── edit_tools/                  # Tools for Image Edit mode
├── video_tools/                 # Tools for Img2Video mode
├── sounds/
│   ├── gen_ready/                # your uploaded custom sounds, per action
│   ├── image_saved/
│   └── entry_added/
├── theme/                        # custom theme background image, if set
├── _templates.json               # saved block-order templates
├── _custom_templates.json        # custom text templates
├── _history.json                 # generated-prompt history (LoRA usage + image/video link, if ComfyUI was connected)
├── _settings.json                # theme, sounds, image-preview size, and other UI preferences
├── _folders.json                 # per-category library subfolder placement (UI only)
├── _active.json                  # per-category Active/Inactive state for entries and folders
├── _lora_profiles.json           # LoRA models: names, preset fields, list sources, Default preset
├── _active_<model id>.json       # Active/Inactive map for one model that owns its own LoRA list
├── llm_modes/                     # custom Enhance modes, one .json per mode (not exported)
├── _llm_settings.json             # Enhance connection, model TTL, per-model sampling (not exported; may hold the server token)
└── _comfy_previews/              # session-only cache of images/videos pulled from ComfyUI
                                   # wiped on every app restart, never holds your only copy
```

Each library entry's image/video and metadata (if any) sit right next
to its `.txt` file under the same base name, so renaming, duplicating,
or deleting an entry in the app keeps them in sync automatically.

The `prompt_forge_data/` folder (everything *except* `_comfy_previews/`,
which is just a disposable cache) is fully portable — copy it to
another machine, or back it up, to bring your whole library, history,
and reference images with you.

## License

This project is released into the public domain under [The Unlicense](https://unlicense.org/).

```
This is free and unencumbered software released into the public domain.

Anyone is free to copy, modify, publish, use, compile, sell, or distribute
this software, either in source code form or as a compiled binary, for any
purpose, commercial or non-commercial, and by any means.

In jurisdictions that recognize copyright laws, the author or authors of
this software dedicate any and all copyright interest in the software to
the public domain. We make this dedication for the benefit of the public
at large and to the detriment of our heirs and successors. We intend this
dedication to be an overt act of relinquishment in perpetuity of all
present and future rights to this software under copyright law.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN
ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN
CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

For more information, please refer to <https://unlicense.org/>
```
