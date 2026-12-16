"""In-app multi-language Guide content (F1 / "❓ Guide" dialog).

Pure Python string/dict data with zero Tkinter or business logic —
ported verbatim from the original monolith (promptforgeint.py). Do not
"improve" the content while it lives here; this module is plain data.

Structured multi-language from the start so adding a translation later
is just filling in a dict entry — no changes to the modal/rendering
code itself (that lives in ui/dialogs/guide_dialog.py, Session 12).
Every non-English language is an EXPLICIT placeholder (its own marked
"translation pending" text, not a silent copy of the English section)
so there's never ambiguity about whether a translation actually exists
yet.

Session 92 (D83): `reflow_paragraphs()` below unwraps the hard line
breaks in a body at render time so the dialog can wrap paragraphs to its
real width; the data itself is unchanged.
"""
import re

GUIDE_LANGUAGES = {
    "en": "English",
    "ru": "Русский",
    "zh": "中文",
    "ja": "日本語",
}

_GUIDE_PENDING_NOTE = {
    "ru": "Перевод этого раздела пока не готов. Ниже — текст на английском.",
    "zh": "本节翻译尚未完成。以下为英文原文。",
    "ja": "このセクションの翻訳はまだ準備中です。以下は英語版です。",
}


def _guide_pending(lang, english_title, english_body):
    """Builds a placeholder section for a not-yet-translated language —
    shows the English content with an explicit note at the top saying
    so, rather than silently presenting English as if it were the
    translation."""
    note = _GUIDE_PENDING_NOTE.get(lang, "Translation pending — showing English below.")
    return english_title, f"[{note}]\n\n{english_body}"


GUIDE_CONTENT = {
    "en": {
        "quick_start": ("Quick start", """\
Welcome! This is the order things actually need to happen in, the first
time you open PromptForge with a library you didn't build yourself.

1. Go to the Library tab. Click through Styles, Characters, Outfits,
   Scenarios, and Tools at the top-left and look at a few entries —
   just to get a feel for what's actually in this library before doing
   anything else. If everything is empty, you haven't pointed
   PromptForge at a populated prompt_forge_data/ folder yet (or you're
   starting from scratch — see "Library & Subfolders" below for how
   entries work).

2. Go to the Builder tab. Pick a Style, add at least one Character (and
   an Outfit for them), optionally a Scenario. Click
   "⚡ Generate prompt and copy" — this works with zero setup, no
   ComfyUI required, and just builds text you can paste anywhere.

3. If you want PromptForge to generate the image for you directly
   (instead of pasting the prompt somewhere else), see "Connecting to
   ComfyUI" below — it's a separate, optional step with its own
   one-time setup.

4. (Optional, only if you downloaded LoRA files for this library) Once
   ComfyUI is connected, go back to the Library tab and click
   "🔍 Check LoRA dependencies" to confirm every LoRA the library
   expects is actually where ComfyUI can find it. This catches "did I
   actually download everything?" before you start generating dozens
   of characters, not after a confusing result on one of them.

5. If you're starting from an existing image instead of a blank prompt
   — editing it, or turning it into a short video — see "Image Edit &
   Img2Video (pipeline modes)" below. It's a mode you switch into from
   the sidebar, not something that needs setting up ahead of time
   (beyond one extra one-time ComfyUI node, covered in that section).

That's the whole loop. Everything else in this guide is detail on one
piece of it."""),

        "library": ("Library & Subfolders", """\
The Library tab holds everything reusable: Styles, Characters, Outfits,
Scenarios, and Tools. Each entry is just a name plus some text (its
"tags") — the Builder pastes that text into the final prompt wherever
you place that entry.

Subfolders are PURELY for browsing. Dragging an entry into a folder, or
organizing your library into "Anime & Cartoon" / "Casual Clothes" / etc.
has zero effect on search, on the Builder's dropdowns, or on which LoRA
is bound to what — an entry's NAME is still the one thing that
identifies it everywhere else in the app. Right-click anywhere in the
list for folder options (New folder, Move to..., rename, delete) — a
right-click on empty space still offers "New folder", just not "Move
to..." (nothing was selected to move).

Canonical Outfits is a special, automatically-managed folder: outfits
you've marked as a character's "canon" look get filed there
automatically, and you can't manually drag an ordinary outfit into it.

A canon outfit can also have an optional display alias: type a label
like "Office Suit" into the Name field on its card and click Save. The
alias is only a human-readable label — it never renames the file, never
changes the real "Character_Canon_N" key, and never appears in prompt
text. The Library list shows it after the real name
("Character — Canon 1 | Office Suit"), while the Builder outfit selector
shows the alias and keeps "Canon N" underneath, so templates, History
and generation still resolve the same file. Search matches both.
Unchecking "canon" hides the alias without deleting it; re-checking
brings it back. Duplicate creates a copy without the alias. On a new canon
outfit the real "Character_Canon_N" name is assigned automatically on Save;
the Library editor does not display it.

Character variations: a character can have variations — alternative
looks such as "human" and "fox-human" that you don't want as separate
characters. Select a saved character and click "Add variation…" in its
Variations card. A variation is a COPY of the character's saved text:
editing the parent later does NOT change variations that already exist.
In the Library list variations appear as child rows under their parent
(they can't be dragged on their own — moving the parent moves them).
A variation's Name field is its label (shown in Builder); the real file
name "<Parent>__V<n>" never changes. Canon outfits are shared with the
parent. A LoRA bound to a variation replaces the parent's; with none, the
parent's is used. Renaming a parent also renames its canon outfits and
variations (you're asked first); deleting a parent deletes them too, with
the counts in the confirmation. In Builder the Who list shows only parent
characters; when the chosen character has active variations a "Variant:"
row appears (default = the parent itself) in both Standard and Custom
templates. In Standard slots every 👁 button previews its own dropdown:
next to Who the character, next to Variant the chosen variation. In a Custom template [Name n] stays the parent's name,
[Description n] uses the chosen variation. An Inactive parent hides its
variations from Builder. Note: an older PromptForge build opened on the
same data shows variations as ordinary characters and may drop their
label/link when it saves them.

Each entry can optionally have: a reference image (drag a file onto the
editor, or click to browse), a source URL (to credit/relocate the
original model), and a bound LoRA (see "LoRA Manager" below for what
that actually does).

Every entry and every folder also carries an Active/Inactive state,
independent of everything above. Inactive entries and inactive folders
are skipped entirely by the Builder's dropdowns — not just shown greyed
out, actually not indexed — so you can turn off a chunk of
characters/styles/outfits you don't need right now without deleting
them. The Library tab's own browsing still shows inactive entries
(dimmed, sorted after their active siblings within the same folder);
only the Builder actually excludes them. Right-click an entry or folder
for "Mark Inactive"/"Mark Active" (works on a multi-selection too), or
use the "Inactive All"/"Active All" buttons at the bottom of the list —
both relabel to show a count and act on your selection when something's
selected, or the whole library when nothing is.

An entry can also carry a video attachment alongside its reference
image — useful for an Image Actions/Video Actions entry (see "Image
Edit & Img2Video" below) where the "reference" is itself a short clip
rather than a still. It plays back through the same embedded player
used everywhere else video shows up in the app."""),

        "tools_category": ("The Tools category", """\
Tools are library entries that usually have NO real prompt text — their
whole reason for existing is a bound LoRA (an anatomy fixer, a hand
detailer, a sharpness LoRA, anything Stable Diffusion effectively can't
do without). Unlike every other category, a Tool can be saved with
completely empty tags.

If a Tool DOES have a short tag (some workflows trigger a specific LoRA
behavior with something like "@fixedanatomy"), you can mark it "Force
this tool's tag to the very start of the prompt" in the Library editor —
that tag then always lands as the very first thing in the assembled
prompt, ahead of Style/Characters/Scenario, no matter how you've
reordered everything else via "Block order...". Tools without that flag
just sit wherever "Tools" falls in your block order, like any other
section.

Tools live in the slide-out panel on the right edge of the Builder
(click the "»" tab to open it) alongside Seed and Resolution — and,
like the rest of that panel, only appear once ComfyUI is connected."""),

        "lora_manager": ("LoRA Manager", """\
Every active Style, Character, Outfit, and Tool that has a LoRA bound to
it in the Library gets pulled into the LoRA Manager automatically,
tagged [A] (automatic). You can also add a LoRA by hand with
"+ Add LoRA", tagged [M] (manual) — useful for a one-off LoRA you don't
want to permanently bind to a library entry.

LoRA has its own page in the sidebar ("⚙️ LoRA") rather than living
inside the Builder — open it any time to see or adjust every active
slot without leaving that page to go work on Characters/Scenario. Your
slots and strengths persist between sessions.

Before every "🎨 Generate in ComfyUI", every active slot's LoRA name is
checked against ComfyUI's own live LoRA list — a missing file is caught
right there, before anything is submitted, instead of silently being
skipped mid-generation."""),

        "lora_models": ("Models", """\
A LoRA is trained for one base model, so the same character can need a
different LoRA on another. A "model" here is a named preset for one such
base model (for example "Anima 2.9b"): which diffusion model, text encoder
and VAE to load, the text encoder's type, optional Steps, CFG, Sampler and
Scheduler, and which LoRA list it uses. Every Library entry can hold one
LoRA per model, and the active model decides which of them the Builder
uses.

The Default model. The LoRAs you already bound to your entries ARE the
Default model. Nothing was converted and nothing changes until you set
something on a model. Default is always called "Default" and cannot be
renamed; like any other model it can hold its own files and sampling
values.

The Models card. Settings → "Models" (at the bottom of the page). Every
model — Default first — is one collapsed row; click it (the ▸ arrow
appears on hover) to expand. The summary line shows the name plus a short
state, for example "Anima · own LoRAs · 8 steps · CFG 1.5". At the top,
"Active model:" chooses the model the Builder works with.

Adding models. Type a name under "New model name" and press "+ Add model".
You can add at most 99 models besides Default (when the list is full the
button's tooltip reads "At most 99 models can be added."). Rename a model
in the "Name:" field of its row, "Duplicate" copies it as "<name> copy",
and "Delete" asks first and tells you how many entries will lose its
bindings. Rename, Duplicate and Delete are also on the row's right-click
menu, so a row never has to be expanded. A filter box under the selector
narrows the list by name; the active model always stays visible.

Files and sampling. Each row has "Diffusion model:", "Text encoder:",
"Text encoder type:", "VAE:", "Steps:", "CFG:", "Sampler:" and
"Scheduler:". The file fields and the three list fields are dropdowns with
"Workflow default" (the default: leave that part of the graph alone) and
"Assign…", which opens a searchable list of what ComfyUI actually has;
nothing can be typed by hand. Steps takes a whole number from 1 to 10000,
CFG a number from 0 to 100 (dot or comma); both may stay empty, which means
"from workflow". Sampler and Scheduler offer the values ComfyUI's own
sampler node reports.

The card works without ComfyUI. Adding, renaming, duplicating and deleting
models need no connection. The file, text-encoder-type, sampler and
scheduler dropdowns are built from ComfyUI's live lists; while ComfyUI is
disconnected they are disabled with a note, while Steps and CFG stay
editable. With an older node pack the text encoder type is disabled with a
note; Sampler and Scheduler are stock ComfyUI values and keep working.

LoRA list source. For every model except Default, "LoRA list:" offers
"Own", "Same as Default" or "Same as <model>". A shared model has no
bindings of its own and uses the source model's list, so a finetune only
needs "Same as <base>". Bindings made while the model had its own list are
kept, not deleted: while the list is shared they are dormant, and they
come back if it is switched to "Own" again. A model that other models
point at cannot be switched to another list until those are re-pointed;
its selector is disabled and the tooltip names the dependents.

Choosing the active model. Only in Settings ("Active model:"); the Builder
has no selector of its own. The change applies at once, no restart: the
automatic [A] LoRA slots in the Builder are re-filled for that model's
list, and the Sampling card takes its Steps / CFG / Sampler / Scheduler.
Slots you added by hand [M] are never touched. The choice is remembered.
The first generation after a switch is slower because ComfyUI reloads the
weights — that is normal, not a bug.

The Sampling card. Builder's rail goes Resolution → Sampling → Tools. Steps
and CFG are editable, Sampler and Scheduler are plain dropdowns whose
first entry "From workflow" leaves that widget alone. A model switch fills
the card from the preset, and an empty preset value clears the field —
nothing is inherited from the previous model. A manual edit survives until
the next switch. Everything shown there is frozen into the queue entry at
click time, so changing it later never affects an item already queued.
PromptForge patches exactly one sampler node, KSampler or
KSamplerAdvanced; if the workflow has two or more of either, that field is
left untouched and a status line says why.

Missing files. Before anything is submitted, the three file names are
checked against ComfyUI's live lists. A missing one opens "Missing model
file" with the list and asks you to pick another file in Settings →
Models; the run does not start. When the lists are not loaded (ComfyUI
offline, an error, an old pack) the check is skipped with a status line
instead of a false miss.

Strict behaviour. If an entry has no LoRA for the active model, it adds NO
LoRA. PromptForge never falls back to the Default one, because a LoRA made
for the wrong base model is worse than a visible gap. Variations follow the
same rule: their own LoRA for that model, otherwise the parent's LoRA for
that model.

The warning. When a model other than Default is active and you press
"🎨 Generate in ComfyUI", entries that have a LoRA under another list but
none under the active model's list are listed in a "Missing LoRA for
model" window, which asks whether to generate without them anyway. Yes
goes on, No cancels. It is a question, not an error. It never appears for
the Default model, or when nothing is missing, and entries that have no
LoRA at all (most Styles and Scenarios) are never listed. A LoRA file that
ComfyUI cannot find is still checked first and still stops the run.

History. Every run through ComfyUI records the model that produced it,
frozen at click time: the "Generation" card shows "Model:", the three
files, the text encoder type, Steps, CFG, Sampler and Scheduler next to
Resolution and Seed. Switching models afterwards does not change old
entries, and entries created before this feature show only Resolution /
Seed / Steps.

Deleting a model. PromptForge asks first and tells you on how many
entries its LoRA bindings will be removed. Those bindings are deleted, and
the active model falls back to Default if it was the deleted one. Models
that used its LoRA list switch to "Same as Default" (the dialog names
them). Nothing else in the entries changes, and an item already queued
still runs with the snapshot it was frozen with.

Check LoRA dependencies. The check covers the bindings of every list in
use (Default and each own-list model), not only the Default one; dormant
bindings are skipped. The report names the list owner next to each entry,
"Find candidates" / apply re-points exactly the binding that was missing,
and a tree row takes the colour of its worst binding (conflict, then
missing, then ok).

Several entries at once. In Library, right-click a multi-entry selection
and choose "Assign LoRA…" or "Clear LoRA…", then Default or a model. A
model that shares another list is applied through its owner, so models
using Default appear once under Default. Every selected entry gets the same
LoRA; an entry that already had one for that list keeps its strength,
others take the Strength value shown in the LoRA row. Folders are not
expanded: select the entries themselves.

Export and import. Models travel with a Library export and are matched by
their internal id, never by name. Models the zip brings that you did not
have are added and reported as "Added LoRA models"; if a name is already
taken, the new one gets a " (2)" suffix. Ids that already exist keep their
local fields. A shared model keeps its source when that source is in the
archive too, and falls back to "Same as Default" when it is not. Per-list
Active / Inactive files travel with the model they belong to.

The import also checks every preset value against the local ComfyUI lists.
A file, type, sampler or scheduler that this ComfyUI does not have is reset
to the Default model's value on that card and named in the report. When
ComfyUI is disconnected the values are kept and the report says they were
not checked. A binding whose model has no definition in the archive becomes
"Imported model <id>": the binding is kept, the row says "needs setup", and
renaming the model finishes the import.

The text encoder type and GGUF. Types come from ComfyUI's own CLIP loader.
A GGUF text encoder may accept a narrower set: a type that passes
validation can still fail while the graph executes. ComfyUI has the last
word there — pick a type your GGUF loader accepts.

Older versions. A PromptForge build from before Models does not know the
new fields and bindings and drops them the next time it saves an entry.
Keep using one version on a given library. The node pack must be 1.2.0 or
newer for the text encoder type, Steps and CFG ("Update the PromptForge
node pack to 1.2.0 or newer to use Steps / CFG."); Sampler and Scheduler
are patched into stock ComfyUI nodes and do not depend on the pack."""),

        "lm_studio": ("LLM servers", """\
Enhance sends the text in the Positive box to a local language model and
puts the rewritten prompt back in its place. Nothing goes to the
internet: the model runs on your own machine. Three backends are
supported: LM Studio, Ollama, and any server with an OpenAI-compatible
chat API. The feature is off by default, and with it off the app behaves
exactly as before and makes no LLM calls at all.

One-time setup. The backend can be chosen in the "LLM" page in the
sidebar. For LM Studio, install it and download one small instruct model
(a 4B model is a good balance; a 2B one is faster and simpler), then
start LM Studio's local server — the Developer or Server tab — and leave
it running, usually on port 1234. For Ollama, install it, run "ollama
serve" (usually port 11434) and pull a model, for example "ollama pull
gemma3:4b". For an OpenAI-compatible server, start it and type its host
and port; the port is blank until you enter one because there is no
universal default. In PromptForge, open the "LLM" page, tick
"Enable Enhance", keep the host and port unless you changed them, and
press "Test connection". Then pick the model in the Model card. The
Enhance row appears in the Builder under the Positive box.

Thinking models. A reasoning model can spend a long time "thinking"
before it writes anything and may return an empty or noisy answer. On
Ollama, the Model card has a "Disable thinking" checkbox for the chosen
model; tick it to send think: false with every request. LM Studio has no
such switch over its API, so turn thinking off once in the model's
template inside LM Studio (the model's prompt-template settings).
PromptForge also strips <think> blocks from whatever comes back.

The three built-in modes. "Danbooru Tags Strict" keeps your tags and
rewrites them as a clean comma-separated Danbooru-style list; use it
when the prompt is already a tag list. "Danbooru Tags Non-Strict" may
add descriptive tags and a little natural-language detail around the
existing ones. "Prose" writes a short English description instead of a
tag list; use it when the prompt is a sentence or a scene, or when your
workflow handles natural language well. The selector sits next to
Enhance, and the choice is remembered and shared with the LLM page.

Using Enhance. Press "Enhance" and wait: the status line shows "Loading
model:" and then "Generating:", and the button becomes Cancel while the
request runs. The answer replaces the Positive text. Check it, edit it
if needed, or press Undo to get the original back. Pressing Enhance
again on the result continues from that result; editing the text by hand
makes the edited text the new starting point. Generate prompt and copy
clears the Enhance state and becomes the new baseline.

Memory (VRAM). A loaded model stays in memory until it is unloaded or
its idle lifetime (TTL) runs out. When you press "Generate in ComfyUI",
PromptForge asks the server to unload it first, because the image model
needs the same memory: cancel, unload, then queue. LM Studio and Ollama
support this explicit unload; a generic OpenAI-compatible server does
not, has no TTL, and manages its own memory, so the page says so and the
step is skipped. The unload is waited for at most ten seconds and never
freezes the window; if it fails, the note names the reason and
generation continues anyway. An older LM Studio or Ollama without the
unload route keeps the model until the TTL expires. While a ComfyUI job
is queued or running, Enhance is greyed out with a tooltip; that is
deliberate.

Backends and models. The model list and the sampling profile are stored
per backend and per model, and a model is stored per server, so
switching the backend clears the chosen model id but keeps each
server's own profile. Sampling fields are sent in the shape each backend
expects: Ollama receives them inside "options" together with a context
size (num_ctx), and the maximum answer length becomes num_predict. Any
field a server rejects is dropped on a retry, as with LM Studio. Each
model profile also has Max tokens: it overrides the mode's limit,
and a blank value uses the mode's limit. Ollama caps this at 4096 — a
larger value is saved as 4096; LM Studio and OpenAI-compatible allow
much higher limits. If an empty answer used up the limit on thinking,
the error hint suggests raising Max tokens or disabling thinking.

Custom modes. The Modes card lists the three built-ins first, then your
own modes. "New mode" creates an empty one; "Duplicate" copies a built-in
or custom mode, which is the safe way to start from a working prompt;
built-in modes themselves cannot be edited. The editor has a name, the
system prompt, "Max tokens", optional sampling overrides, answer
cleaning switches and markers. "Export" and "Import" move one mode as a
JSON file; an imported mode is never activated automatically. Deleting
the active mode falls back to the first built-in with a note.

Markers and wrappers. A mode can put markers around parts of the request
(for example a prefix and suffix around the character tags) and mark one
pair as "Verify". Markers exist only in what is sent to the model: they
are removed from the answer and never reach Positive or ComfyUI. If the
text inside a Verify pair comes back changed, PromptForge asks whether to
keep the result or discard it. The Prompt assembly card in Settings does
something similar for the blocks themselves; see "Settings" below. A
marker is visible only to the language model; a wrapper changes the
grouping of the text you actually use.

Writing your own system prompt. A custom mode is only a system prompt
plus a few settings, and a few rules go a long way:
1. Give the model one job. Small models write scenes well but fail when
   they must also classify and filter tags; filter the tags yourself
   before sending.
2. Examples are copied. Use an example that differs from your real
   input, keep style and quality words out of it, and say that examples
   only show the format.
3. Forbid what you do not want, in concrete words (quality, resolution
   and watermark tags, for example), and say the ban applies even when
   the input has none.
4. Say exactly what the output is: one line, no explanations, no
   greetings, no markdown, no quotes, English only.
5. Put the user's tags in a fixed place, usually first, and tell the
   model to copy them exactly.
6. Always set a Max tokens limit. If a small model repeats itself, raise
   the presence penalty in the sampling overrides.
7. If the mode uses markers, define each marker's meaning in the prompt
   in plain words, and turn on Verify for the ones that must not change.
8. Test with 10 identical runs; the prompt is good when the output stays
   clean in at least 8 of them.
9. Model choice matters more than prompt tricks: a 4B model writes
   richer scenes than a 2B one with the same prompt.

Errors. A stopped server, a wrong backend, host or port, a wrong token, a
removed model, an empty answer and a timeout each show a themed message
with a hint and leave Enhance usable. Cancelling is not an error. If the
server returns the same model under a new name, pick it again in the
Model card. Ollama support is still experimental: behaviour varies by
Ollama version and model, and the per-mode 10-run test is still pending.

Older builds. A PromptForge build from before Enhance ignores
_llm_settings.json and the llm_modes folder, keeps working with your
library, and does not delete them. Use one version of PromptForge per
library if you switch back and forth."""),

        "comfyui": ("Connecting to ComfyUI", """\
Direct generation is entirely optional — "⚡ Generate prompt and copy"
always works with zero ComfyUI setup. Connecting unlocks
"🎨 Generate in ComfyUI" (submit and watch it generate without leaving
PromptForge), the Negative prompt section, the LoRA Manager, and the
generation queue.

Setup: install the companion PromptForge Connection custom node package
into ComfyUI/custom_nodes/, place a PromptForge Connector node somewhere
in your ComfyUI graph, set the host/port on the Settings page (sidebar),
then click "Run" in the sidebar footer to connect (it becomes
"Disconnect" once connected).

IMPORTANT — generation always targets the LAST ACTIVE workflow tab in
your browser. PromptForge has no concept of "which workflow you meant":
it asks the bridge for whatever ComfyUI graph was most recently active
in the browser, and submits there. If you have two workflows open and
clicked over to a different tab just to glance at it, your next
generation goes to THAT one, LoRAs included. This holds even if you
close the browser tab, close the browser entirely, or kill the browser
process afterward — ComfyUI keeps using whichever workflow was last
active. That also means you can free up the RAM a browser tab uses
once you've confirmed the right workflow is active, without affecting
generation at all.

Live preview frames depend entirely on ComfyUI's own Settings → Comfy →
Execution → Live preview method setting — if it's set to "none", no
frames arrive, and that's not something PromptForge controls."""),

        "pipeline_modes": ("Image Edit & Img2Video (pipeline modes)", """\
Builder isn't only for building an image from scratch. A small mode
switch under the ⚡ Builder icon in the sidebar cycles between three
pipeline modes — T2I (Text → Image, the default), I2I (Image → Image),
and I2V (Image → Video) — and that control works from anywhere in the
app, not just while Builder is the open tab; toggling it while Library
is open, for instance, immediately narrows Library's category bar to
match without needing to switch tabs first.

I2I and I2V both need one extra piece of one-time ComfyUI setup beyond
the Connector node from "Connecting to ComfyUI" above: a
**PromptForgeImageInput** node wired into your i2i/i2v graph, the same
way you already wire in the Connector or the Multi LoRA Loader. It's
what lets PromptForge push an input image into ComfyUI directly from
its own UI — you never need to Alt-Tab into the browser and use
ComfyUI's own LoadImage widget.

Switching into I2I or I2V replaces the usual Style/Characters/Scenario
column with an input-image drop zone at the top — drag a file onto it
or click to browse — followed by an Actions section. Actions are
Library entries from the new Image Actions / Video Actions categories
(plus any Custom templates you've built for i2i/i2v specifically) —
think of them as the i2i/i2v equivalent of Style/Scenario: purpose-built
prompt text for editing an existing image rather than describing a new
one from nothing. Tools still work the same way they do in T2I, in the
same slide-out panel.

Generations in I2V mode queue and run exactly like image generations do
(see "The generation queue" below) — they just take longer and produce
a video instead of a PNG. Results play back through a shared embedded
video player wherever they show up — Builder's result panel, History,
and the Gallery tab, which also generates an automatic poster-frame
thumbnail for each video so it doesn't sit looking broken next to image
thumbnails."""),

        "queue": ("The generation queue", """\
Clicking "🎨 Generate in ComfyUI" always succeeds immediately — it adds
your current prompt, seed, resolution, and LoRA snapshot to a queue
rather than refusing if something is already generating. Everything
about that click (including which LoRAs and strengths are active right
then) is frozen into that queue entry — changing a LoRA strength
afterward only affects FUTURE clicks, never one already queued.

Exactly one job runs with ComfyUI at a time; queued items wait their
turn and start automatically as each one finishes. "⏹ Stop" cancels
only the one currently running, then the next queued item starts
automatically — it never touches anything still waiting. "🗑 Clear
queue" removes everything still WAITING, but never the one already
generating (matching how ComfyUI's own built-in queue UI behaves) — use
Stop for that one specifically.

The small "📋 N queued" counter next to Generate is there so a rapid
flurry of clicks has visible confirmation that they actually landed,
instead of wondering if anything happened."""),

        "history_gallery": ("History & Gallery", """\
Every prompt you generate is saved to History automatically. An image is
attached only when the generation actually ran through ComfyUI
("Generate in ComfyUI"); prompts you merely built and copied are still
kept, but they appear under "All" and have no picture.

Two filters sit above the list: "Generated Images" (the default) lists
only entries with an image, "All" lists every saved prompt. A missing
file does not remove the entry — the preview says "Image file no longer
available" and only "Open folder" stays active. If ComfyUI's output
folder has never been seen by this installation, the preview says
"Connect to ComfyUI to view this image" instead; the folder is
remembered in settings once you have connected, so earlier sessions'
images normally show up straight after a restart.

Selecting an entry shows the image (or video) preview, the prompt text,
and — when that data exists — three detail cards below it: LoRA (name
and strength for each one used), Generation (the recorded model, resolution,
seed, steps)
and Negative prompt, plus "Open image" and "Open folder" buttons that
use the same "last known link" logic as the Gallery's own magnifier
icon. Every copyable value has a small clipboard button: the prompt,
each LoRA line, Resolution, Seed and the whole Negative prompt. Steps
deliberately has none (there is nothing to reuse it for). Clicking a
button puts exactly that value on the clipboard and flashes a check mark.

The Gallery tab shows every image AND video generated through ComfyUI
THIS session as a thumbnail — hover to reveal it in your file explorer,
click to open it full-size. Videos get an automatically-generated
poster-frame thumbnail so they don't sit looking like a broken image
next to real ones, and clicking one opens it in the same embedded
player used everywhere else video shows up in the app (see "Image Edit
& Img2Video" above), not your OS's default video app."""),

        "settings": ("Settings", """\
The Settings page (sidebar) is where ComfyUI's host and port live — that
used to sit inside the Builder tab and moved here instead. It is also
where theme (Dark, Light, or a fully custom palette), notification
sounds, the Models card and prompt assembly are configured; see "Sounds
& Custom Themes" below for what the Custom theme option and the Sounds
card actually do.

Prompt assembly. The card adds optional wrappers around the blocks of
the Standard template, off by default. Start with "Add wrapper", pick a
category (Style, Character, Outfit, Character + Outfit, Scenario or
Tools), type a prefix and/or suffix, and close the row with the small ✕
to remove it. Each category appears at most once. The two character
scopes also have an "Apply:" choice: "Always" wraps every character,
while "Multiple" (the default) wraps only when the template has two or
more characters; a single character is not wrapped by that row. A row
counts as active only when its prefix or suffix is non-empty.

Wrappers are applied to non-empty block text only, and the period stays
outside: a wrapped prompt reads like `First: (tags, outfit).` Character
wraps the character tags, Outfit wraps the outfit tags, and Character +
Outfit wraps the two joined, so the order runs from the inside out.
Style, Scenario and Tools wrap their own block; for Tools the forced-
first tag and the regular tool text are wrapped separately. The Custom
template path is not affected. Changing a wrapper never rewrites text
that is already in Positive; it applies the next time the prompt is
generated or the LLM view is rebuilt.

The same row editor is used for a mode's markers in the LLM page,
with an extra "Verify" checkbox; see "LLM servers" above. The difference
is where the text goes: a wrapper changes the grouping of the text you
actually use, while a marker is visible only to the language model and
is removed from its answer."""),

        "sounds_and_themes": ("Sounds & Custom Themes", """\
Both live on the same Settings page (sidebar) as the ComfyUI
connection, in their own cards.

**Theme.** Alongside the original Dark/Light toggle there's now a
third option, Custom — two color pickers (Base, Accent) plus a toggle
for whether Custom should lean toward the light or dark end of the
derived palette. Every role in the app (cards, borders, both button
states, the title bar) derives from those two colors and updates live
as you move the pickers, with automatic contrast-safe text color so
even an intentionally awkward combination (very light base + very
light accent) stays readable. You can also upload a background image
for the Custom theme, with a fit-mode choice and an optional opacity
slider — cards and panels keep their own solid backgrounds on top of
it, so there's no automatic legibility protection; that's a deliberate
choice, not a bug, if a busy image makes some corner harder to read at
low opacity.

**Sounds.** Three independently configurable notification sounds —
"gen_ready" (a generation finished and its preview image is ready to
look at), "image_saved" (fires alongside gen_ready today, kept as a
separate setting in case that ever changes), and "entry_added"
(something got saved to History or to the Library). Each one defaults
to None (silent) and can be set to Default (a short bundled chime) or
any number of your own uploaded sounds, WAV only — the file picker
won't even offer other formats, since reliable playback of compressed
audio can't be guaranteed across every machine. Add a sound via the
dropdown's "+ Add Sound…" row; delete one via the small "✕" that
appears next to its name inside the open dropdown, no need to select it
first. Each sound has its own volume slider, disabled whenever that
action is set to None. If a custom sound file ever goes missing from
disk (moved or deleted outside PromptForge), the affected action
quietly falls back to None the next time you launch the app, with a
one-time notice telling you which one changed — never a silent failure
at generation time."""),

        "performance": ("Performance (Windows)", """\
PromptForge keeps the library as thousands of small files - one .txt, an
image and an optional .meta.json per entry. The first time a file is read,
Windows Defender scans it, and that scan is what makes the very first
Library load after a restart, and a large export or import, take a few
seconds longer than every later one. The app itself already keeps the
window responsive while export/import runs; excluding the data folder
makes those files open faster on top of that.

To add the data folder to Windows Security exclusions:

1. Open Windows Security -> Virus & threat protection.
2. Under "Virus & threat protection settings", click "Manage settings".
3. Scroll to "Exclusions" and click "Add or remove exclusions".
4. Click "Add an exclusion", choose "Folder", and select the
   prompt_forge_data folder (the one next to PromptForge.exe, or the
   folder that holds your library).

This is a real security trade-off: files in an excluded folder are no
longer scanned. Exclude only a folder you created with PromptForge, and
only if you are comfortable with that. PromptForge never changes your
antivirus settings itself."""),

    },
    "ru": {
        "quick_start": ("Быстрый старт", """\
Добро пожаловать! Это порядок, в котором нужно делать всё при первом запуске
PromptForge с чужой библиотекой.

1. Откройте вкладку Library. Кликните по Styles, Characters, Outfits, Scenarios
   и Tools слева сверху и посмотрите несколько записей — просто чтобы понять,
   что вообще в этой библиотеке, перед тем как что-то делать. Если везде пусто,
   вы ещё не указали PromptForge на папку prompt_forge_data/ (или стартуете с нуля —
   см. "Library & Subfolders" ниже, как это работает).

2. Откройте вкладку Builder. Выберите Style, добавьте хотя бы одного Character
   (и Outfit для него), опционально Scenario. Кликните "⚡ Generate prompt and copy" —
   это работает без всяких настроек ComfyUI, просто генерирует текст, который
   можно вставить куда угодно.

3. Если хотите, чтобы PromptForge сгенерировал изображение прямо сейчас
   (вместо того чтобы просто скопировать промпт), см. "Connecting to ComfyUI"
   ниже — это отдельная опциональная настройка с собственной инструкцией.

4. (Опционально, только если вы скачали LoRA файлы) Как только ComfyUI
   подключится, вернитесь на вкладку Library и кликните
   "🔍 Check LoRA dependencies" — это проверит, что все нужные LoRA находятся там,
   где их может найти ComfyUI. Лучше узнать про недостающие файлы до того, как
   вы сгенерируете кучу результатов.

5. Если вы начинаете с уже готового изображения, а не с пустого промпта —
   редактируете его или превращаете в короткое видео — см. "Image Edit &
   Img2Video (pipeline modes)" ниже. Это режим, в который вы переключаетесь
   из сайдбара, а не то, что нужно настраивать заранее (кроме одной
   дополнительной разовой ноды в ComfyUI, описанной в этом разделе).

Вот весь цикл. Всё остальное в этом гайде — детали."""),

        "library": ("Библиотека и подпапки", """\
Вкладка Library хранит всё переиспользуемое: Styles, Characters, Outfits,
Scenarios и Tools. Каждая запись — это просто имя плюс текст ("теги"). Builder
вставляет этот текст в финальный промпт, куда бы вы ни поместили эту запись.

Подпапки — ТОЛЬКО для просмотра. Перемещение записи в папку или организация
библиотеки в "Anime & Cartoon" / "Casual Clothes" и т.д. совсем не влияет на
поиск, на выпадающие списки Builder или на привязку LoRA — имя записи всё равно
остаётся единственным идентификатором во всём приложении. Кликните правой кнопкой
в списке для опций папок (New folder, Move to, rename, delete) — клик на пустом месте
тоже предлагает "New folder", но не "Move to" (нечего перемещать).

Canonical Outfits — это специальная, автоматически управляемая папка: outfits,
которые вы отметили как "канонический" вид персонажа, автоматически там появляются,
и вы не можете вручную переместить туда обычный outfit.

У канонического outfit может быть необязательная подпись (alias): введите,
например, "Office Suit" в поле Name на его карточке и нажмите Save. Это только
удобная для человека подпись — она никогда не переименовывает файл, не меняет
настоящее имя "Character_Canon_N" и не попадает в текст промпта. В списке
Library она показывается после настоящего имени
("Character — Canon 1 | Office Suit"), а в селекторе outfit в Builder видна
подпись, тогда как внутри хранится "Canon N" — поэтому шаблоны, History и
генерация продолжают находить тот же файл. Поиск находит и то, и другое.
Снятие галочки "canon" скрывает подпись, не удаляя её; повторная установка
возвращает её. Duplicate создаёт копию без подписи. У нового canon-наряда
настоящее имя «Character_Canon_N» присваивается автоматически при Save;
редактор Library его не показывает.

Вариации персонажа: у персонажа могут быть вариации — альтернативные
облики вроде «human» и «fox-human», которые не хочется делать отдельными
персонажами. Выберите сохранённого персонажа и нажмите «Add variation…» в
карточке Variations. Вариация — это КОПИЯ сохранённого текста персонажа:
последующие правки родителя НЕ меняют уже созданные вариации.
В списке Library вариации показаны дочерними строками под родителем (их
нельзя перетаскивать отдельно — вместе с родителем переезжают и они).
Поле Name у вариации — её подпись (её видно в Builder); настоящее имя
файла «<Parent>__V<n>» не меняется. Canon-наряды общие с родителем.
LoRA, привязанная к вариации, заменяет LoRA родителя; если своей нет —
берётся родительская. Переименование родителя переименовывает и его
canon-наряды с вариациями (сначала спросим); удаление родителя удаляет их
тоже — в подтверждении указано количество. В Builder список Who содержит
только родителей; если у выбранного персонажа есть активные вариации,
появляется строка «Variant:» (default = сам родитель) — и в Standard, и
в Custom-шаблонах. В слотах Standard каждая кнопка 👁 показывает то, что
выбрано в её списке: у Who — персонажа, у Variant — выбранную вариацию. В Custom-шаблоне [Name n] остаётся именем родителя, а
[Description n] берётся из выбранной вариации. Неактивный родитель скрывает
свои вариации в Builder. Важно: старая сборка PromptForge на тех же данных
покажет вариации как обычных персонажей и при сохранении может потерять
их подпись и связь.

Каждая запись может содержать: референсное изображение (перетащите файл или
кликните Browse), URL источника (для кредита или переадресации оригинальной модели)
и привязанный LoRA (см. "LoRA Manager" ниже, что это делает).

Каждая запись и каждая папка также имеют состояние Active/Inactive, независимо
от всего вышеперечисленного. Неактивные записи и неактивные папки полностью
пропускаются выпадающими списками Builder — не просто показываются серым, а
реально не индексируются — так что вы можете отключить пачку
персонажей/стилей/outfits, которые сейчас не нужны, не удаляя их. Собственный
просмотр вкладки Library всё равно показывает неактивные записи (затемнённые,
отсортированные после активных в той же папке) — только Builder их реально
исключает. Кликните правой кнопкой на записи или папке для "Mark
Inactive"/"Mark Active" (работает и на множественном выделении), либо
используйте кнопки "Inactive All"/"Active All" внизу списка — обе меняют
подпись на количество и работают с вашим выделением, если оно есть, либо со
всей библиотекой, если ничего не выделено.

Запись также может нести видео-вложение рядом с референсным изображением —
полезно для записи из Image Actions/Video Actions (см. "Image Edit & Img2Video"
ниже), где "референс" сам по себе — короткий клип, а не кадр. Оно
воспроизводится через тот же встроенный плеер, что используется везде в
приложении, где показывается видео."""),

        "tools_category": ("Категория Tools", """\
Tools — это записи библиотеки, которые обычно НЕ имеют реального текста промпта —
их единственная причина существования — привязанный LoRA (фиксер анатомии, детализер
рук, LoRA резкости, или что-то, что Stable Diffusion не может сделать без него).
В отличие от всех остальных категорий, Tool можно сохранить совсем без тегов.

Если Tool ВСЕ ЖЕ имеет короткий тег (например, "@fixedanatomy"), вы можете отметить
"Force this tool's tag to the very start of the prompt" в редакторе Library — тогда
этот тег будет всегда в самом начале собранного промпта, перед Style/Characters/Scenario,
независимо от того, как вы переупорядочили всё остальное через "Block order...".
Tools без этого флага просто стоят там, где "Tools" находится в вашем блоке, как
любая другая секция.

Tools находится в выдвижной панели у правого края Builder (кликните
вкладку "»" чтобы открыть её) рядом с Seed и Resolution — и, как и
остальная часть этой панели, появляется только после подключения
ComfyUI."""),

        "lora_manager": ("Менеджер LoRA", """\
Каждый активный Style, Character, Outfit и Tool, у которого есть привязанный LoRA
в Library, автоматически попадает в LoRA Manager, помеченный [A] (automatic).
Вы также можете добавить LoRA вручную через "+ Add LoRA", помеченный [M] (manual) —
полезно для одноразового LoRA, который вы не хотите постоянно привязывать к записи.

LoRA имеет собственную страницу в сайдбаре ("⚙️ LoRA") вместо того чтобы
находиться внутри Builder — откройте её в любой момент, чтобы увидеть или
изменить каждый активный слот, не покидая эту страницу ради работы с
Characters/Scenario. Ваши слоты и силы сохраняются между сеансами.

Перед каждым "🎨 Generate in ComfyUI" имя каждого активного LoRA проверяется
против живого списка LoRA в ComfyUI — недостающий файл будет поймана прямо здесь,
перед отправкой, вместо того чтобы молча пропуститься во время генерации."""),

        "lora_models": ("Модели", """\
LoRA обучается под одну базовую модель, поэтому тому же персонажу на другой
модели может понадобиться другая LoRA. "Модель" здесь — именованный пресет для
одной такой базовой модели (например, "Anima 2.9b"): какие diffusion-модель,
текстовый энкодер и VAE загружать, тип текстового энкодера, необязательные
Steps, CFG, Sampler и Scheduler, а также какой список LoRA она использует.
Каждая запись Library может хранить по одной LoRA на модель, а активная модель
определяет, какие из них использует Builder.

Модель Default. LoRA, которые вы уже привязали к записям, и ЕСТЬ модель
Default. Ничего не конвертировалось и ничего не меняется, пока вы не настроите
модель. Default всегда называется "Default" и не переименовывается; как и
любая другая, она может иметь свои файлы и значения сэмплинга.

Карточка Models. Settings → "Models" (внизу страницы). Каждая модель — сначала
Default — это одна свёрнутая строка; щёлкните её (стрелка ▸ появляется при
наведении), чтобы раскрыть. В сводке — имя и краткое состояние, например
"Anima · own LoRAs · 8 steps · CFG 1.5". Сверху "Active model:" выбирает
модель, с которой работает Builder.

Добавление моделей. Введите имя в поле "New model name" и нажмите
"+ Add model". Кроме Default можно добавить до 99 моделей (когда список полон,
подсказка кнопки читается "At most 99 models can be added."). Переименование —
в поле "Name:" её строки, "Duplicate" создаёт копию "<имя> copy", а "Delete"
сначала спросит и сообщит, у скольких записей будут удалены привязки.
Переименование, Duplicate и Delete есть и в контекстном меню строки (правый
клик), так что раскрывать её не обязательно. Поле фильтра под селектором
сужает список по имени; активная модель остаётся видимой всегда.

Файлы и сэмплинг. В каждой строке есть "Diffusion model:", "Text encoder:",
"Text encoder type:", "VAE:", "Steps:", "CFG:", "Sampler:" и "Scheduler:".
Поля файлов и три списочных поля — выпадающие списки с "Workflow default" (по
умолчанию: не трогать эту часть графа) и "Assign…", который открывает список с
поиском по тому, что реально есть в ComfyUI; вручную вписать имя нельзя. Steps
принимает целое от 1 до 10000, CFG — число от 0 до 100 (точка или запятая);
оба можно оставить пустыми — это значит "из воркфлоу". Sampler и Scheduler
предлагают значения, которые сообщает сам сэмплер ComfyUI.

Карточка работает без ComfyUI. Добавление, переименование, дублирование и
удаление моделей не требуют подключения. Выпадающие списки файлов, типа
энкодера, сэмплера и планировщика строятся по живым данным ComfyUI; пока
ComfyUI не подключён, они отключены с пояснением, а Steps и CFG остаются
редактируемыми. Со старым паком нод поле типа энкодера отключено с пояснением;
Sampler и Scheduler — штатные значения ComfyUI, они работают и со старым паком.

Источник списка LoRA. У каждой модели, кроме Default, "LoRA list:" предлагает
"Own", "Same as Default" или "Same as <модель>". Общая модель не имеет своих
привязок и использует список модели-источника, поэтому файнтюну достаточно
выбрать "Same as <базовая>". Привязки, сделанные пока список был своим, не
удаляются: пока список общий, они спят, а при возврате на "Own" снова
действуют. Модель, на которую ссылаются другие, нельзя перевести на другой
список, пока их не перенаправят; её селектор отключён, а подсказка называет
зависимые модели.

Выбор активной модели. Только в Settings ("Active model:"); в Builder
собственного селектора нет. Изменение применяется сразу, без перезапуска:
автоматические [A] слоты LoRA перезаполняются под список этой модели, а
карточка Sampling получает её Steps / CFG / Sampler / Scheduler. Слоты,
добавленные вручную [M], никогда не затрагиваются. Выбор запоминается. Первая
генерация после переключения медленнее: ComfyUI перезагружает веса — это
нормально, а не ошибка.

Карточка Sampling. В рейле Builder: Resolution → Sampling → Tools. Steps и CFG
редактируются, Sampler и Scheduler — обычные списки; первая строка "From
workflow" оставляет соответствующий виджет нетронутым. При смене модели
карточка заполняется из пресета, а пустое значение пресета очищает поле —
ничего не наследуется от предыдущей модели. Ручная правка живёт до следующего
переключения. Всё показанное замораживается в записи очереди в момент клика,
поэтому поздняя правка не влияет на уже поставленное в очередь. PromptForge
патчит ровно один сэмплер — KSampler или KSamplerAdvanced; если в воркфлоу их
два и больше, поле не трогается, а строка статуса объясняет почему.

Проверка файлов. Перед отправкой три имени файлов сверяются с живыми списками
ComfyUI. Если файла нет, открывается "Missing model file" со списком и
просьбой выбрать другой файл в Settings → Models; запуск не начинается. Когда
списки не загружены (ComfyUI выключен, ошибка, старый пак), проверка
пропускается со строкой статуса, а не выдаёт ложную ошибку.

Строгое поведение. Если у записи нет LoRA для активной модели, она НЕ
добавляет LoRA. PromptForge никогда не подставляет LoRA от Default: LoRA от
чужой базовой модели хуже, чем заметный пропуск. Вариации подчиняются тому же
правилу: своя LoRA для этой модели, иначе LoRA родителя для этой модели.

Предупреждение. Когда активна не Default-модель и вы нажимаете
"🎨 Generate in ComfyUI", записи, у которых есть LoRA в другом списке, но нет в
списке активной модели, перечисляются в окне "Missing LoRA for model" с
вопросом, генерировать ли без них. Yes — продолжить, No — отмена. Это вопрос,
а не ошибка. Окно не появляется для Default и когда ничего не пропущено;
записи вообще без LoRA (большинство Styles и Scenarios) в список не попадают.
Файл LoRA, которого нет в ComfyUI, по-прежнему проверяется первым и
останавливает запуск.

История. Каждый прогон через ComfyUI записывает модель, которая его сделала,
замороженную в момент клика: в карточке "Generation" рядом с Resolution и Seed
показываются "Model:", три файла, тип энкодера, Steps, CFG, Sampler и
Scheduler. Переключение модели потом не меняет старые записи, а записи,
созданные до этой возможности, показывают только Resolution / Seed / Steps.

Удаление модели. PromptForge сначала спросит и сообщит, у скольких записей
будут удалены её привязки LoRA; эти привязки удаляются, а если удалена активная
модель, активной становится Default. Модели, использовавшие её список,
переходят на "Same as Default" (диалог их называет). Остальное в записях не
меняется, а уже поставленный в очередь элемент доигрывает по своему снимку.

Check LoRA dependencies. Проверка охватывает привязки всех используемых
списков (Default и каждой own-модели), а не только Default; спящие привязки
пропускаются. Отчёт указывает владельца списка рядом с каждой записью,
"Find candidates" / применение перенаправляет именно ту привязку, которой не
хватало, а строка дерева получает цвет худшей из своих привязок (конфликт,
затем отсутствует, затем ok).

Несколько записей сразу. В Library щёлкните правой кнопкой по выделению из
нескольких записей и выберите "Assign LoRA…" или "Clear LoRA…", затем Default
или модель. Модель, использующая чужой список, применяется через своего
владельца, поэтому модели на Default показаны один раз под Default. Все
выделенные записи получают одну и ту же LoRA; запись, у которой для этого
списка уже была LoRA, сохраняет свою силу, остальные берут значение Strength
из строки LoRA. Папки не разворачиваются: выделяйте сами записи.

Экспорт и импорт. Модели переезжают вместе с экспортом Library и
сопоставляются по внутреннему id, а не по имени. Модели из zip, которых у вас
не было, добавляются и показываются как "Added LoRA models"; если имя уже
занято, к новому добавляется суффикс " (2)". Уже существующие id сохраняют
свои локальные поля. Общая модель сохраняет источник, если он тоже есть в
архиве, иначе переходит на "Same as Default". Файлы Active / Inactive на
каждый список переезжают вместе со своей моделью.

Импорт также проверяет каждое значение пресета по локальным спискам ComfyUI.
Файл, тип, сэмплер или планировщик, которых в этом ComfyUI нет, сбрасываются
на значение модели Default для этого поля и называются в отчёте. Если ComfyUI
не подключён, значения сохраняются, а отчёт говорит, что они не проверены.
Привязка, для модели которой в архиве нет определения, становится
"Imported model <id>": привязка сохраняется, строка показывает "needs setup",
а переименование модели завершает импорт.

Тип энкодера и GGUF. Типы берутся из штатного CLIP-загрузчика ComfyUI.
GGUF-энкодер может принимать более узкий набор: тип, прошедший проверку,
всё равно способен упасть при исполнении графа. Последнее слово за ComfyUI —
выберите тип, который принимает ваш GGUF-загрузчик.

Старые версии. Сборка до появления Models не знает новых полей и привязок и
теряет их при следующем сохранении. Используйте для одной библиотеки одну
версию. Пак нод должен быть 1.2.0 или новее для типа энкодера, Steps и CFG
("Update the PromptForge node pack to 1.2.0 or newer to use Steps / CFG.");
Sampler и Scheduler патчатся в штатные ноды ComfyUI и от пака не зависят."""),

        "lm_studio": ("LLM servers", """\
Enhance отправляет текст из поля Positive локальной языковой модели и
возвращает переписанный промпт обратно в это поле. В интернет ничего не
уходит: модель работает на вашей машине. Поддерживаются три бэкенда:
LM Studio, Ollama и любой сервер с OpenAI-совместимым chat API. Функция
по умолчанию выключена; пока она выключена, приложение ведёт себя как
раньше и вообще не обращается к LLM.

Разовая настройка. Бэкенд выбирается на странице "LLM" в боковой панели.
Для LM Studio установите его и скачайте небольшую instruct-модель (4B —
хороший баланс, 2B быстрее и проще), затем запустите локальный сервер
LM Studio — вкладка Developer или Server — и оставьте его работать,
обычно на порту 1234. Для Ollama установите его, запустите "ollama
serve" (обычно порт 11434) и скачайте модель, например "ollama pull
gemma3:4b". Для OpenAI-совместимого сервера запустите его и укажите
host и порт; поле порта пустое, пока вы его не введёте, потому что
общего значения по умолчанию нет. В PromptForge откройте страницу
"LLM", поставьте галочку "Enable Enhance", оставьте host и порт, если
вы их не меняли, и нажмите "Test connection". Затем выберите модель в
карточке Model. Строка Enhance появится в Builder под полем Positive.

Модели с размышлением. Reasoning-модель может долго "думать" перед
ответом и вернуть пустой или зашумлённый результат. В Ollama в карточке
Model есть галочка "Disable thinking" для выбранной модели; отметьте
её, чтобы отправлять think: false с каждым запросом. В LM Studio такого
переключателя через API нет, поэтому отключите thinking один раз в
шаблоне модели внутри LM Studio (настройки prompt-template модели).
PromptForge также вырезает блоки <think> из ответа.

Три встроенных режима. "Danbooru Tags Strict" сохраняет ваши теги и
переписывает их в чистый список в стиле Danbooru через запятую; он
подходит, когда промпт уже является списком тегов. "Danbooru Tags
Non-Strict" может добавить описательные теги и немного естественного
языка вокруг существующих. "Prose" пишет короткое описание на
английском вместо списка тегов; он нужен, когда промпт — предложение
или сцена, либо когда ваш workflow хорошо понимает естественный язык.
Селектор стоит рядом с Enhance; выбор запоминается и общий со страницей
LLM.

Как пользоваться. Нажмите "Enhance" и подождите: строка состояния
показывает "Loading model:", затем "Generating:", а кнопка на время
запроса становится Cancel. Ответ заменяет текст в Positive. Проверьте
его, при необходимости отредактируйте или нажмите Undo, чтобы вернуть
исходный текст. Повторный Enhance на результате продолжает уже от
результата; ручная правка делает отредактированный текст новой
отправной точкой. Generate prompt and copy очищает состояние Enhance
и становится новой базовой точкой.

Память (VRAM). Загруженная модель остаётся в памяти, пока её не выгрузят
или пока не истечёт её время простоя (TTL). Когда вы нажимаете
"Generate in ComfyUI", PromptForge сначала просит сервер выгрузить
модель, потому что модели изображений нужна та же память: сначала
Cancel, затем выгрузка, затем очередь. LM Studio и Ollama поддерживают
явную выгрузку; обычный OpenAI-совместимый сервер — нет, у него нет
TTL, и он сам управляет памятью, поэтому страница так и пишет, а шаг
пропускается. Выгрузка ждётся не более десяти секунд и никогда не
замораживает окно; если она не удалась, заметка называет причину, а
генерация всё равно продолжается. Старая LM Studio или Ollama без
маршрута выгрузки держит модель до истечения TTL. Пока задача ComfyUI
стоит в очереди или выполняется, Enhance серый с подсказкой — это
сделано намеренно.

Бэкенды и модели. Список моделей и профиль sampling хранятся отдельно
для каждого бэкенда и каждой модели, а модель привязана к серверу,
поэтому смена бэкенда очищает выбранный id модели, но сохраняет профили
каждого сервера. Поля sampling отправляются в том виде, который ждёт
бэкенд: Ollama получает их внутри "options" вместе с размером контекста
(num_ctx), а максимальная длина ответа становится num_predict. Любое
поле, которое сервер отверг, отбрасывается при повторной попытке, как и
в LM Studio. В профиле каждой модели есть Max tokens: он заменяет
лимит режима, а пустое значение использует лимит режима. Для Ollama
лимит — 4096: большее значение сохраняется как 4096; LM Studio и
OpenAI-совместимый бэкенд допускают гораздо большие значения. Если
пустой ответ израсходовал лимит на размышления, подсказка ошибки
предложит увеличить Max tokens или выключить thinking.

Свои режимы. Карточка Modes показывает сначала три встроенных, затем
ваши режимы. "New mode" создаёт пустой; "Duplicate" копирует встроенный
или свой режим — безопасный способ начать с рабочего промпта; сами
встроенные режимы редактировать нельзя. В редакторе есть имя, system
prompt, "Max tokens", необязательные переопределения sampling,
переключатели очистки ответа и маркеры. "Export" и "Import" переносят
один режим файлом JSON; импортированный режим никогда не активируется
сам. Удаление активного режима возвращает к первому встроенному с
заметкой.

Маркеры и обёртки. Режим может ставить маркеры вокруг частей запроса
(например, префикс и суффикс вокруг тегов персонажа) и помечать одну
пару как "Verify". Маркеры существуют только в том, что отправляется
модели: из ответа они удаляются и никогда не попадают в Positive или
ComfyUI. Если текст внутри пары Verify вернулся изменённым, PromptForge
спрашивает, оставить результат или отменить его. Карточка Prompt
assembly в Settings делает похожее для самих блоков; см. "Settings"
ниже. Маркер видит только языковая модель; обёртка меняет группировку
текста, который реально используется.

Как написать свой system prompt. Свой режим — это system prompt плюс
несколько настроек, и нескольких правил обычно достаточно:
1. Дайте модели одну задачу. Маленькие модели хорошо пишут сцены, но
   плохо справляются, когда должны ещё классифицировать и фильтровать
   теги; отфильтруйте теги сами перед отправкой.
2. Примеры копируются. Берите пример, не похожий на ваш реальный ввод,
   не добавляйте в него слова стиля и качества и скажите, что примеры
   показывают только формат.
3. Запрещайте нежелательное конкретными словами (например, теги
   качества, разрешения и водяных знаков) и укажите, что запрет
   действует, даже если во входе их нет.
4. Скажите точно, каким должен быть вывод: одна строка, без пояснений,
   приветствий, markdown и кавычек, только по-английски.
5. Поставьте теги пользователя в фиксированное место (обычно в начало)
   и велите модели скопировать их точно.
6. Всегда задавайте Max tokens. Если маленькая модель повторяется,
   поднимите presence penalty в переопределениях sampling.
7. Если режим использует маркеры, опишите смысл каждого маркера в
   промпте простыми словами и включите Verify для тех, что не должны
   меняться.
8. Проверяйте 10 одинаковыми запусками; промпт хорош, когда вывод
   остаётся чистым хотя бы в 8 из них.
9. Выбор модели важнее трюков с промптом: 4B пишет более богатые сцены,
   чем 2B с тем же промптом.

Ошибки. Остановленный сервер, неверный бэкенд, host или порт, неверный
токен, удалённая модель, пустой ответ и таймаут показывают тематическое
сообщение с подсказкой и оставляют Enhance доступным. Отмена — не
ошибка. Если сервер показывает ту же модель под новым именем, выберите
её заново в карточке Model. Поддержка Ollama пока экспериментальная:
поведение зависит от версии Ollama и модели, а тест из 10 запусков для
каждого режима ещё не проведён.

Старые сборки. Сборка PromptForge до появления Enhance игнорирует
_llm_settings.json и папку llm_modes, продолжает работать с вашей
библиотекой и не удаляет их. Используйте одну версию PromptForge на
библиотеку, если переключаетесь туда и обратно."""),

        "comfyui": ("Подключение к ComfyUI", """\
Прямая генерация совсем опциональна — "⚡ Generate prompt and copy" всегда работает
без настройки ComfyUI. Подключение разблокирует "🎨 Generate in ComfyUI" (отправьте
и смотрите генерацию, не покидая PromptForge), секцию Negative prompt, LoRA Manager
и очередь генерации.

Настройка: установите пакет PromptForge Connection custom node в ComfyUI/custom_nodes/,
поместите PromptForge Connector node куда-то в ваш ComfyUI граф, укажите
host/port на странице Settings (сайдбар), затем нажмите "Run" в футере
сайдбара, чтобы подключиться (кнопка станет "Disconnect" после подключения).

ВАЖНО — генерация ВСЕГДА нацелена на ПОСЛЕДНЮЮ АКТИВНУЮ вкладку workflow в браузере.
PromptForge не знает "какой workflow вы имели в виду": она просит bridge текущий
ComfyUI граф и отправляет туда. Если у вас открыто два workflow и вы кликнули на
другую вкладку просто чтобы взглянуть, ваша следующая генерация пойдёт ТУДА, LoRA
включены. Это верно даже если вы закроете вкладку, закроете браузер целиком или
убьёте процесс браузера — ComfyUI продолжит использовать последний активный workflow.
Это значит, что вы можете освободить оперативку вкладки браузера, как только подтвердили
нужный workflow, генерация при этом не пострадает.

Фреймы live preview полностью зависят от настройки ComfyUI Settings → Comfy →
Execution → Live preview method — если там "none", фреймы не придут, это не то,
что PromptForge контролирует."""),

        "queue": ("Очередь генерации", """\
Клик "🎨 Generate in ComfyUI" ВСЕГДА успешен сразу — он добавляет ваш текущий
промпт, seed, разрешение и снимок LoRA в очередь, вместо отказа если что-то уже
генерируется. ВСЁ про этот клик (включая какие LoRA и силы активны прямо сейчас)
замораживается в записи очереди — изменение силы LoRA потом влияет только на
БУДУЩИЕ клики, никогда на уже поставленное в очередь.

Только один job работает с ComfyUI в раз; предметы очереди ждут своей очереди
и стартуют автоматически как каждый закончится. "⏹ Stop" отменяет только текущий,
затем следующий в очереди стартует автоматически — он ничего не трогает в ожидании.
"🗑 Clear queue" удаляет всё ещё ОЖИДАЮЩЕЕ, но никогда текущий (совпадает как ComfyUI
собственный UI очереди ведёт себя) — используйте Stop для того конкретно.

Маленький "📋 N queued" счётчик рядом с Generate — это чтобы быстрая серия кликов
имела видимое подтверждение что они приземлились, вместо гадания приземлилось ли что-то."""),

        "history_gallery": ("История и Галерея", """\
Каждый промпт, который вы генерируете, автоматически сохраняется в History.
Картинка прикрепляется только если генерация реально шла через ComfyUI
("Generate in ComfyUI"); промпты, которые вы просто собрали и скопировали,
тоже остаются — но видны под фильтром "All" и без изображения.

Над списком два фильтра: "Generated Images" (по умолчанию) показывает только
записи с картинкой, "All" — все сохранённые промпты. Пропавший файл не удаляет
запись: превью пишет "Image file no longer available", и активной остаётся
только кнопка "Open folder". Если эта установка ещё ни разу не видела папку
output ComfyUI, превью пишет "Connect to ComfyUI to view this image"; после
первого подключения папка запоминается в настройках, поэтому картинки прошлых
сессий обычно видны сразу после перезапуска.

Выбор записи показывает превью изображения (или видео), текст промпта и — если
эти данные есть — три карточки с деталями под ним: LoRA (имя и сила для каждой),
Generation (записанная модель, разрешение, seed, шаги) и Negative prompt, плюс
кнопки "Open image"
и "Open folder", использующие ту же логику "последняя известная ссылка", что и
лупа в Галерее. У каждого копируемого значения есть маленькая кнопка с
буфером обмена: промпт, каждая строка LoRA, Resolution, Seed и весь Negative
prompt. У Steps её намеренно нет (это значение негде повторно использовать).
Клик кладёт в буфер обмена ровно это значение и на мгновение показывает галочку.

Вкладка Gallery показывает каждое изображение И видео, сгенерированные через
ComfyUI В ЭТОМ сеансе, как thumbnail — наведитесь чтобы показать его в файловом
менеджере, кликните чтобы открыть полноразмерно. У видео автоматически
генерируется poster-frame thumbnail, чтобы оно не выглядело сломанной картинкой
рядом с настоящими, а клик открывает его в том же встроенном плеере, что
используется везде в приложении, где показывается видео (см. "Image Edit &
Img2Video" выше) — не в проигрывателе видео вашей ОС по умолчанию."""),

        "settings": ("Настройки", """\
Страница Settings (боковая панель) — это место, где живут host и порт
ComfyUI; раньше они были внутри вкладки Builder и переехали сюда. Здесь
же настраиваются тема (Dark, Light или полностью своя палитра),
звуковые уведомления, карточка Models и сборка промпта; о том, что
делают Custom theme и карточка Sounds, см. "Sounds & Custom Themes"
ниже.

Сборка промпта. Карточка добавляет необязательные обёртки вокруг блоков
шаблона Standard; по умолчанию их нет. Нажмите "Add wrapper", выберите
категорию (Style, Character, Outfit, Character + Outfit, Scenario или
Tools), введите префикс и/или суффикс и закройте строку маленьким ✕,
чтобы удалить её. Каждая категория встречается не более одного раза.
У двух категорий персонажа есть выбор "Apply:": "Always" оборачивает
каждого персонажа, а "Multiple" (по умолчанию) — только когда в шаблоне
два персонажа или больше; одиночный персонаж этой строкой не
оборачивается. Строка считается активной, только если префикс или
суффикс не пуст.

Обёртки применяются только к непустому тексту блоков, а точка остаётся
снаружи: обёрнутый промпт выглядит как `First: (tags, outfit).`
Character оборачивает теги персонажа, Outfit — теги одежды, а
Character + Outfit — их соединённый текст, поэтому порядок идёт изнутри
наружу. Style, Scenario и Tools оборачивают свой блок; у Tools тег,
принудительно вынесенный в начало, и обычный текст инструмента
оборачиваются отдельно. Путь Custom-шаблона это не затрагивает.
Изменение обёртки никогда не переписывает текст, уже находящийся в
Positive; оно применяется при следующей генерации промпта или
перестроении LLM-вида.

Тот же редактор строк используется для маркеров режима на странице
LLM, с дополнительным чекбоксом "Verify"; см. "LLM servers" выше.
Разница в том, куда идёт текст: обёртка меняет группировку текста,
который вы реально используете, а маркер видит только языковая модель,
и из её ответа маркер удаляется."""),

        "pipeline_modes": ("Image Edit & Img2Video (pipeline modes)", """\
Builder — это не только сборка изображения с нуля. Небольшой переключатель
режимов под иконкой ⚡ Builder в сайдбаре циклически переключает три режима
pipeline — T2I (Text → Image, по умолчанию), I2I (Image → Image) и I2V
(Image → Video) — и этот переключатель работает из любой вкладки приложения,
а не только пока открыт Builder; переключение режима, пока открыта Library,
например, сразу сужает панель категорий Library под новый режим, без
необходимости сначала переходить в Builder.

И I2I, и I2V требуют одной дополнительной разовой настройки в ComfyUI, помимо
Connector node из "Connecting to ComfyUI" выше: node **PromptForgeImageInput**,
подключенная в ваш i2i/i2v граф так же, как вы уже подключаете Connector или
Multi LoRA Loader. Именно она позволяет PromptForge отправлять входное
изображение в ComfyUI прямо из своего интерфейса — вам никогда не нужно
переключаться в браузер и использовать собственный виджет LoadImage ComfyUI.

Переключение в I2I или I2V заменяет привычную колонку Style/Characters/Scenario
на зону перетаскивания входного изображения сверху — перетащите файл или
кликните Browse — за которой следует секция Actions. Actions — это записи
библиотеки из новых категорий Image Actions / Video Actions (плюс любые
Custom-шаблоны, которые вы создали специально для i2i/i2v) — думайте о них как
об эквиваленте Style/Scenario для i2i/i2v: готовый текст промпта для
редактирования существующего изображения, а не описания нового с нуля. Tools
по-прежнему работают так же, как в T2I, в той же выдвижной панели.

Генерации в режиме I2V становятся в очередь и выполняются точно так же, как
генерации изображений (см. "Очередь генерации" ниже) — просто занимают больше
времени и производят видео вместо PNG. Результаты воспроизводятся через общий
встроенный видео-плеер везде, где они появляются — в панели результата
Builder, в History и на вкладке Gallery, которая также автоматически создаёт
poster-frame thumbnail для каждого видео, чтобы оно не выглядело сломанным
рядом с thumbnail-ами изображений."""),

        "sounds_and_themes": ("Sounds & Custom Themes", """\
Обе эти настройки живут на той же странице Settings (сайдбар), что и
подключение ComfyUI, каждая в своей карточке.

**Тема.** Помимо исходного переключателя Dark/Light теперь есть третий
вариант, Custom — два color picker'а (Base, Accent) плюс переключатель того,
должна ли Custom-тема тяготеть к светлому или тёмному концу производной
палитры. Каждая роль в приложении (карточки, границы, оба состояния кнопок,
title bar) выводится из этих двух цветов и обновляется вживую по мере
движения picker'ов, с автоматическим подбором контрастного цвета текста —
так что даже намеренно неудачная комбинация (очень светлый base + очень
светлый accent) остаётся читаемой. Вы также можете загрузить фоновое
изображение для Custom-темы, с выбором fit-mode и опциональным ползунком
прозрачности — карточки и панели сохраняют свои собственные сплошные фоны
поверх него, так что автоматической защиты читаемости нет; это осознанное
решение, а не баг, если яркое изображение делает какой-то угол хуже читаемым
при низкой непрозрачности.

**Звуки.** Три независимо настраиваемых звука уведомлений — "gen_ready"
(генерация завершена, превью-изображение готово к просмотру), "image_saved"
(срабатывает сегодня одновременно с gen_ready, но оставлен отдельной настройкой
на случай, если это когда-нибудь изменится) и "entry_added" (что-то сохранено
в History или в Library). Каждый по умолчанию None (тишина) и может быть
установлен на Default (короткий встроенный сигнал) или на любое количество
ваших собственных загруженных звуков, только WAV — файловый диалог даже не
предложит другие форматы, поскольку надёжное воспроизведение сжатого аудио
нельзя гарантировать на каждой машине. Добавьте звук через строку "+ Add
Sound…" в выпадающем списке; удалите через маленький "✕", который появляется
рядом с именем внутри открытого списка — выбирать его сначала не нужно.
У каждого звука свой ползунок громкости, отключённый, когда для этого действия
выбрано None. Если файл кастомного звука когда-либо пропадёт с диска
(перемещён или удалён вне PromptForge), соответствующее действие тихо
откатится на None при следующем запуске приложения, с одноразовым уведомлением
о том, что именно изменилось — никогда не тихий сбой в момент генерации."""),

        "performance": ("Производительность (Windows)", """\
PromptForge хранит библиотеку как тысячи маленьких файлов — .txt, картинка
и необязательный .meta.json на каждую запись. При первом чтении файла
Windows Defender проверяет его, и именно эта проверка делает первую загрузку
Library после перезапуска, а также большой экспорт или импорт, на несколько
секунд дольше, чем все последующие. Само приложение уже не замораживает окно
во время экспорта/импорта; исключение папки с данными дополнительно ускоряет
открытие файлов.

Как добавить папку с данными в исключения Windows Security:

1. Откройте Windows Security → Virus & threat protection.
2. В блоке "Virus & threat protection settings" нажмите "Manage settings".
3. Пролистайте до "Exclusions" и нажмите "Add or remove exclusions".
4. Нажмите "Add an exclusion", выберите "Folder" и укажите папку
   prompt_forge_data (рядом с PromptForge.exe или ту, где лежит ваша
   библиотека).

Это реальный компромисс по безопасности: файлы в исключённой папке больше не
проверяются. Исключайте только папку, созданную PromptForge, и только если
вас это устраивает. PromptForge никогда не меняет настройки антивируса сам."""),
    },
    "zh": {
        "quick_start": ("快速开始", """\
欢迎！这是第一次用你没有自己构建的库打开 PromptForge 时实际需要发生的顺序。

1. 转到 Library 标签页。点击左上角的 Styles、Characters、Outfits、Scenarios 和 Tools，
   并查看几个条目 — 只是为了在做任何其他事情之前感受一下这个库中实际包含的内容。
   如果一切都是空的，说明你还没有将 PromptForge 指向填充有内容的 prompt_forge_data/ 
   文件夹（或者你是从头开始的 — 见下面的"Library & Subfolders"了解条目如何工作）。

2. 转到 Builder 标签页。选择一个 Style，添加至少一个 Character（以及他们的 Outfit），
   可选地添加一个 Scenario。点击"⚡ Generate prompt and copy" — 这无需任何设置、
   不需要 ComfyUI，只是生成可以粘贴到任何地方的文本。

3. 如果你想让 PromptForge 直接为你生成图像（而不是粘贴提示词到别处），
   请参阅下面的"Connecting to ComfyUI" — 这是一个单独的、可选的步骤，有自己的一次性设置。

4. （可选，仅当你为这个库下载了 LoRA 文件时）一旦 ComfyUI 连接，
   返回 Library 标签页并点击"🔍 Check LoRA dependencies"以确认库期望的每个 LoRA 
   实际上都在 ComfyUI 能找到的地方。这可以在你开始生成数十个角色之前捕捉到
   "我真的下载了所有东西吗？"的问题，而不是之后在某个结果上看到混乱。

5. 如果你想从一张已有的图像开始，而不是空白的提示词 — 编辑它，或者把它
   变成一段短视频 — 见下面的"Image Edit & Img2Video (pipeline modes)"。
   这是一个从侧边栏切换进入的模式，不需要提前配置什么（除了该节里提到的
   一个一次性的 ComfyUI 节点）。

这就是整个循环。本指南中的其他一切都是其中某一部分的细节。"""),

        "library": ("库和子文件夹", """\
Library 标签页包含所有可重用的内容：Styles、Characters、Outfits、Scenarios 和 Tools。
每个条目只是一个名称加上一些文本（其"标签"）— Builder 将该文本粘贴到最终提示词中的任何位置。

子文件夹纯粹用于浏览。将条目拖到文件夹中，或将你的库组织成"Anime & Cartoon"/"Casual Clothes"等，
对搜索、Builder 的下拉菜单或 LoRA 的绑定没有任何影响 — 条目的名称仍然是在应用的其他地方
标识它的唯一东西。右键单击列表中的任何位置以获取文件夹选项（New folder、Move to...、
rename、delete）— 右键单击空白处仍然提供"New folder"，但不提供"Move to..."（没有选中任何东西来移动）。

Canonical Outfits 是一个特殊的、自动管理的文件夹：你标记为角色"canon"外观的服装会自动
被归档在那里，你无法手动将普通服装拖入其中。

Canon 服装还可以有一个可选的显示别名：在其卡片的 Name 字段中输入例如
"Office Suit"，然后点击 Save。别名只是给人看的标签 — 它永远不会重命名文件，
不会改变真正的 "Character_Canon_N" 键，也不会出现在提示词文本中。Library
列表会在真实名称后显示它（"Character — Canon 1 | Office Suit"），而
Builder 的服装选择器显示别名、内部仍保存 "Canon N" — 因此模板、History
和生成仍然能找到同一个文件。搜索会同时匹配两者。取消勾选 "canon" 只会隐藏
别名而不会删除它；重新勾选会恢复。Duplicate 创建的副本不带别名。新建 canon 服装的真实名称 "Character_Canon_N" 会在
Save 时自动分配；Library 编辑器不会显示它。

角色变体：一个角色可以有变体——例如 "human" 和 "fox-human" 这类不想拆成独立角色的
不同形态。选中已保存的角色，在其 Variations 卡片中点击 "Add variation…"。变体是该角色
已保存文本的副本：之后修改父角色不会改变已存在的变体。Library 列表中变体显示为父角色下的
子行（不能单独拖动，移动父角色时会一起移动）。变体的 Name 字段就是它的标签（在 Builder 中
显示）；真实文件名 "<Parent>__V<n>" 不会改变。Canon 服装与父角色共用。绑定到变体的 LoRA
会替换父角色的；没有绑定时使用父角色的。重命名父角色会同时重命名其 canon 服装和变体
（会先询问）；删除父角色也会一并删除它们，确认框会显示数量。在 Builder 中，Who 列表只显示
父角色；当所选角色有启用的变体时，会出现 "Variant:" 行（default = 父角色本身），Standard 和
Custom 模板都适用。在 Standard 槽位中，每个 👁 按钮预览各自下拉框所选内容：
Who 旁边预览角色，Variant 旁边预览所选变体。在 Custom 模板中 [Name n] 仍是父角色名称，[Description n] 使用所选变体。
被停用的父角色会让其变体在 Builder 中不可选。注意：旧版 PromptForge 打开同一份数据时会把
变体当作普通角色，保存时可能丢失其标签和关联。

每个条目可以选择包含：参考图像（将文件拖到编辑器上，或单击浏览）、源 URL
（用于指定或重定位原始模型）以及绑定的 LoRA（见下面的"LoRA Manager"了解它实际上做什么）。

每个条目和每个文件夹还带有 Active/Inactive 状态，独立于上面的一切。非活动条目和
非活动文件夹会被 Builder 的下拉菜单完全跳过 — 不只是显示为灰色，而是真的不被索引 —
所以你可以在不删除的情况下关闭一批暂时不需要的角色/风格/服装。Library 标签页自己的
浏览仍然显示非活动条目（变暗，排在同一文件夹内活动条目之后）— 只有 Builder 才会真正
排除它们。右键单击条目或文件夹选择"Mark Inactive"/"Mark Active"（对多选也有效），
或使用列表底部的"Inactive All"/"Active All"按钮 — 两者在有选中内容时会显示数量并只
作用于选中项，在没有选中内容时作用于整个库。

条目还可以在参考图像之外携带一个视频附件 — 对来自 Image Actions/Video Actions 的
条目（见下面的"Image Edit & Img2Video"）很有用，那里的"参考"本身就是一段短片而不是
静态图。它通过应用中显示视频的其他地方所用的同一个内嵌播放器播放。"""),

        "tools_category": ("Tools 类别", """\
Tools 是库条目，通常没有真正的提示词文本 — 它们存在的唯一原因是绑定的 LoRA
（解剖学修复器、手部细节器、锐度 LoRA，任何 Stable Diffusion 实际上无法做到的事情）。
与其他每个类别不同，Tool 可以以完全空的标签保存。

如果 Tool 确实有一个简短的标签（某些工作流用"@fixedanatomy"之类的东西触发特定的 LoRA 行为），
你可以在 Library 编辑器中标记它"Force this tool's tag to the very start of the prompt" —
该标签随后总是会在组装的提示词的最开始，在 Style/Characters/Scenario 之前，无论你如何通过
"Block order..."重新排序其他所有内容。没有该标志的 Tools 只是坐在你的块顺序中"Tools"落在的地方，
就像任何其他部分一样。

Tools 位于 Builder 右侧边缘的滑出面板中（点击"»"标签打开它），
与 Seed 和 Resolution 在一起 — 和该面板的其余部分一样，
只有在连接 ComfyUI 后才会出现。"""),

        "lora_manager": ("LoRA 管理器", """\
Library 中每个绑定了 LoRA 的活跃 Style、Character、Outfit 和 Tool 都自动进入 LoRA 管理器，
标记为 [A]（自动）。你也可以用"+ Add LoRA"手动添加 LoRA，标记为 [M]（手动）—
对于你不想永久绑定到库条目的一次性 LoRA 很有用。

LoRA 现在拥有自己独立的侧边栏页面（"⚙️ LoRA"），而不再位于 Builder 内部 —
随时打开它即可查看或调整每个活跃插槽，无需离开该页面去处理 Characters/Scenario。
你的插槽和强度在会话之间持续存在。

在每个"🎨 Generate in ComfyUI"之前，每个活跃插槽的 LoRA 名称都会针对 ComfyUI 自己的实时 LoRA 列表进行检查 —
缺失的文件在这里被捕捉，在提交之前，而不是在生成过程中被静默跳过。"""),

        "lora_models": ("模型", """\
LoRA 是针对某一个基础模型训练的，所以同一个角色换到另一个基础模型时可能需要另一个 LoRA。
这里的“模型”是指某个基础模型的命名预设（例如“Anima 2.9b”）：加载哪个 diffusion 模型、
文本编码器和 VAE，文本编码器的类型，可选的 Steps、CFG、Sampler 和 Scheduler，
以及它使用哪个 LoRA 列表。每个 Library 条目可以为每个模型各保存一个 LoRA，
而当前激活的模型决定 Builder 使用其中哪一个。

Default 模型。你之前绑定到条目上的 LoRA 就是 Default 模型。没有任何内容被转换，
在你为某个模型设置内容之前也不会有任何变化。Default 始终叫作“Default”，不能重命名；
和任何其他模型一样，它可以有自己的文件和采样值。

Models 卡片。Settings →“Models”（位于页面底部）。每个模型（Default 在最前）都是一行
折叠条目；点击它（悬停时出现 ▸ 箭头）即可展开。摘要行显示名称和简短状态，例如
“Anima · own LoRAs · 8 steps · CFG 1.5”。顶部的“Active model:”选择 Builder 使用的模型。

添加模型。在“New model name”中输入名称，然后点击“+ Add model”。
除 Default 外最多可添加 99 个模型（列表满时按钮的提示为
“At most 99 models can be added.”）。在所在行的“Name:”字段中重命名；
“Duplicate”会创建“<名称> copy”副本，“Delete”会先询问并说明有多少条目将失去它的绑定。
重命名、Duplicate 和 Delete 也在该行的右键菜单中，因此无需展开行。
选择器下方的过滤框按名称缩小列表；当前激活的模型始终可见。

文件和采样。每一行都有“Diffusion model:”、“Text encoder:”、“Text encoder type:”、
“VAE:”、“Steps:”、“CFG:”、“Sampler:”和“Scheduler:”。文件字段和三个列表字段都是
下拉框，包含“Workflow default”（默认：不触碰图中的这一部分）和“Assign…”，
后者打开一个可搜索的列表，只显示 ComfyUI 实际拥有的值；不能手动输入名称。
Steps 接受 1 到 10000 的整数，CFG 接受 0 到 100 的数字（点或逗号）；
两者都可以留空，表示“来自工作流”。Sampler 和 Scheduler 提供 ComfyUI 采样器节点
自己报告的值。

卡片无需 ComfyUI 也可使用。添加、重命名、复制和删除模型都不需要连接。
文件、文本编码器类型、Sampler 和 Scheduler 下拉框来自 ComfyUI 的实时列表；
未连接时它们会被禁用并附有说明，而 Steps 和 CFG 仍可编辑。使用旧节点包时，
文本编码器类型会被禁用并附有说明；Sampler 和 Scheduler 是 ComfyUI 自带的值，
在旧包下仍然可用。

LoRA 列表来源。除 Default 外，每个模型的“LoRA list:”提供“Own”、“Same as Default”
或“Same as <模型>”。共享模型没有自己的绑定，而是使用来源模型的列表，
因此微调模型只需选择“Same as <基础模型>”。在列表还是自己的时候所做的绑定不会被删除：
列表共享期间它们处于休眠状态，切回“Own”后会重新生效。
被其他模型引用的模型在那些模型重新指向之前不能切换到别的列表；
它的选择器被禁用，提示会列出依赖它的模型。

选择激活模型。只能在 Settings 中选择（“Active model:”），Builder 没有自己的选择器。
更改立即生效，无需重启：Builder 中自动的 [A] LoRA 插槽会按该模型的列表重新填充，
Sampling 卡片会取用它的 Steps / CFG / Sampler / Scheduler。你手动添加的 [M] 插槽
不会被改动。该选择会被记住。切换后的第一次生成会更慢，因为 ComfyUI 要重新加载权重 —
这是正常现象，不是错误。

Sampling 卡片。Builder 的侧栏顺序是 Resolution → Sampling → Tools。Steps 和 CFG 可编辑，
Sampler 和 Scheduler 是普通下拉框，第一项“From workflow”表示不触碰对应控件。
切换模型时卡片按预设填充，预设中的空值会清空字段 — 不会从上一个模型继承任何值。
手动修改会保留到下一次切换。卡片中显示的所有内容都会在点击时冻结进队列条目，
之后修改不会影响已经排队的项目。PromptForge 只修改一个采样器节点 —
KSampler 或 KSamplerAdvanced；如果工作流中有两个或更多，则该字段保持不动，
状态行会说明原因。

文件检查。提交之前，三个文件名会与 ComfyUI 的实时列表核对。缺失时会打开
“Missing model file”并列出文件，要求你在 Settings → Models 中选择另一个文件；
运行不会开始。列表未加载时（ComfyUI 离线、错误、旧包），检查会跳过并显示状态行，
而不是误报缺失。

严格行为。如果条目没有针对激活模型的 LoRA，它不会添加任何 LoRA。
PromptForge 绝不会回退到 Default 的 LoRA，因为用错基础模型的 LoRA
比一个明显的空缺更糟糕。变体遵循同样的规则：先用自己针对该模型的 LoRA，
否则用父角色针对该模型的 LoRA。

警告。当激活的不是 Default 模型并点击“🎨 Generate in ComfyUI”时，
那些在其他列表下有 LoRA、但在激活模型的列表下没有的条目，会列在
“Missing LoRA for model”窗口中，并询问是否仍要在没有它们的情况下生成。
Yes 继续，No 取消。这是一个询问而不是错误。使用 Default 模型或没有缺失时不会出现，
完全没有 LoRA 的条目（大多数 Style 和 Scenario）也不会被列出。
ComfyUI 找不到的 LoRA 文件仍会被优先检查，并且仍会中止运行。

历史。每次通过 ComfyUI 的运行都会记录产生它的模型，并在点击时冻结：
“Generation”卡片会在 Resolution 和 Seed 旁显示“Model:”、三个文件、编码器类型、
Steps、CFG、Sampler 和 Scheduler。之后切换模型不会改变旧条目，
而在此功能之前创建的条目只显示 Resolution / Seed / Steps。

删除模型。PromptForge 会先询问，并告知将从多少个条目中移除它的 LoRA 绑定；
这些绑定会被移除，如果被删除的是激活模型，激活模型会回到 Default。
使用其 LoRA 列表的模型会切换到“Same as Default”（对话框会列出它们）。
条目中的其他内容不变，已经排队的项目仍按冻结的快照运行。

Check LoRA dependencies。检查涵盖所有在用列表的绑定（Default 和每个 own 模型），
而不只是 Default；休眠绑定会被跳过。报告会在每个条目旁标明列表所有者，
“Find candidates” / 应用会重新指向恰好缺失的那个绑定，
树中的行采用其最差绑定的颜色（冲突，其次缺失，再次 ok）。

一次处理多个条目。在 Library 中右键点击多条目选择，选择“Assign LoRA…”或
“Clear LoRA…”，然后选 Default 或某个模型。共享其他列表的模型会通过其所有者应用，
所以使用 Default 的模型只会在 Default 下出现一次。每个选中条目都会得到同一个 LoRA；
已经拥有该列表 LoRA 的条目保留自己的强度，其他条目采用 LoRA 行中的 Strength 值。
文件夹不会自动展开：请直接选中条目。

导出和导入。模型会随 Library 导出一起迁移，并按内部 id 匹配，而不是按名称。
zip 带来而你没有的模型会被添加，并显示为“Added LoRA models”；
如果名称已被占用，新模型会加上“ (2)”后缀。已存在的 id 保留自己的本地字段。
如果来源也在归档中，共享模型会保留其来源，否则回退到“Same as Default”。
每个列表的 Active / Inactive 文件随所属模型一起迁移。

导入还会按本地 ComfyUI 列表检查每个预设值。此 ComfyUI 没有的文件、类型、
Sampler 或 Scheduler 会被重置为该卡片上 Default 模型的值，并在报告中列出。
未连接 ComfyUI 时，这些值会保留，报告会说明未检查。若某个绑定的模型在归档中
没有定义，它会变成“Imported model <id>”：绑定保留，该行显示“needs setup”，
重命名模型即可完成导入。

文本编码器类型与 GGUF。类型来自 ComfyUI 自带的 CLIP 加载器。GGUF 文本编码器
可能接受更窄的集合：通过校验的类型在执行图时仍可能失败。这由 ComfyUI 决定 —
请选择你的 GGUF 加载器接受的类型。

旧版本。早于 Models 的 PromptForge 版本不认识新字段和绑定，
会在下次保存条目时丢弃它们。同一个库请始终使用同一个版本。
文本编码器类型、Steps 和 CFG 需要 1.2.0 或更新的节点包
（“Update the PromptForge node pack to 1.2.0 or newer to use Steps / CFG.”）；
Sampler 和 Scheduler 会写入 ComfyUI 自带节点，不依赖节点包。"""),

        "lm_studio": ("LLM servers", """\
Enhance 会把 Positive 框中的文本发送给本地语言模型，并把重写后的提示词放回
原处。不会有任何内容发到互联网：模型运行在你自己的机器上。支持三种后端：
LM Studio、Ollama，以及任何带有 OpenAI 兼容 chat API 的服务器。该功能默认
关闭；关闭时应用的行为与之前完全一样，也完全不会调用 LLM。

一次性设置。后端在侧边栏的 "LLM" 页面中选择。对于 LM Studio，安装它并下载
一个小型 instruct 模型（4B 是很好的平衡，2B 更快也更简单），然后启动 LM Studio
的本地服务器 —— Developer 或 Server 标签页 —— 让它保持运行，通常在 1234
端口。对于 Ollama，安装后运行 "ollama serve"（通常端口 11434）并拉取一个
模型，例如 "ollama pull gemma3:4b"。对于 OpenAI 兼容服务器，启动它并填写
host 和端口；端口字段在你输入前为空，因为没有通用的默认值。在 PromptForge
中打开 "LLM" 页面，勾选 "Enable Enhance"，除非你改过，否则保留 host 和端口，
然后按 "Test connection"。接着在 Model 卡片中选择模型。Builder 的 Positive
框下方会出现 Enhance 一行。

带思考的模型。推理模型可能在写出任何内容之前"思考"很久，并返回空或杂乱的
答案。在 Ollama 中，Model 卡片为所选模型提供 "Disable thinking" 复选框；
勾选后每个请求都会发送 think: false。LM Studio 的 API 没有这样的开关，请在
LM Studio 内模型模板的 prompt-template 设置中一次性关闭 thinking。
PromptForge 也会从返回内容中移除 <think> 块。

三个内置模式。"Danbooru Tags Strict" 保留你的标签，并把它们改写为干净的、
逗号分隔的 Danbooru 风格列表；当提示词已经是一串标签时使用它。
"Danbooru Tags Non-Strict" 可能会在现有标签周围添加描述性标签和少量自然语言
细节。"Prose" 写出简短的英文描述而不是标签列表；当提示词是一句话或一个场景，
或者你的工作流能很好处理自然语言时使用它。选择器位于 Enhance 旁边，选择会
被记住，并与 LLM 页面共享。

使用 Enhance。按 "Enhance" 并等待：状态行先显示 "Loading model:"，然后显示
"Generating:"，请求运行期间按钮变为 Cancel。答案会替换 Positive 文本。检查
它，必要时编辑，或者按 Undo 取回原文。对结果再次按 Enhance 会从该结果继续；
手动编辑文本后，编辑后的文本会成为新的起点。Generate prompt and copy 会清除
Enhance 状态并成为新的基线。

内存（VRAM）。已加载的模型会一直留在内存中，直到被卸载或空闲时间（TTL）耗尽。
当你按 "Generate in ComfyUI" 时，PromptForge 会先请求服务器卸载模型，因为
图像模型需要同一块内存：取消、卸载，然后排队。LM Studio 和 Ollama 支持这种
显式卸载；普通 OpenAI 兼容服务器不支持，也没有 TTL，并且自己管理内存，所以
页面会说明这一点并跳过该步骤。这一步最多等待十秒，且绝不会冻结窗口；如果失败，
提示会说明原因，生成仍会继续。没有卸载路由的旧版 LM Studio 或 Ollama 会让
模型保留到 TTL 到期。当 ComfyUI 任务正在排队或运行时，Enhance 会变灰并显示
提示；这是有意的。

后端与模型。模型列表和 sampling 配置文件按后端和模型分别保存，而模型属于某个
服务器，所以切换后端会清除已选模型 id，但会保留每个服务器自己的配置文件。
sampling 字段按各后端期望的结构发送：Ollama 会把它们放在 "options" 中，连同
上下文大小（num_ctx），并把最大回答长度变成 num_predict。服务器拒绝的任何
字段都会在重试时丢弃，与 LM Studio 一样。每个模型的配置里还有
Max tokens：它会覆盖模式的限制，留空则使用模式的限制。Ollama 的上限是
4096——输入更大的值会保存为 4096；LM Studio 和 OpenAI 兼容后端允许高得多的
限制。如果空答案是因为限制被思考过程用完，错误提示会建议提高 Max tokens 或
关闭 thinking。

自定义模式。Modes 卡片先列出三个内置模式，然后是你的模式。"New mode" 创建
一个空模式；"Duplicate" 复制内置或自定义模式，这是从可用提示词开始的安全方式；
内置模式本身不能被编辑。编辑器包含名称、system prompt、"Max tokens"、可选的
sampling 覆盖、答案清理开关和标记。"Export" 和 "Import" 以 JSON 文件移动单个
模式；导入的模式绝不会自动激活。删除当前激活的模式会回退到第一个内置模式并
给出提示。

标记与包裹。模式可以在请求的某些部分周围放置标记（例如在角色标签周围放前缀
和后缀），并把其中一对标记为 "Verify"。标记只存在于发送给模型的内容中：它们
会从答案中移除，绝不会进入 Positive 或 ComfyUI。如果 Verify 对中的文本返回时
发生了变化，PromptForge 会询问保留结果还是丢弃。Settings 中的 Prompt assembly
卡片对块本身做类似的事；见下面的 "Settings"。标记只有语言模型能看到；包裹
改变的是你实际使用的文本的分组方式。

编写你自己的 system prompt。自定义模式只是一个 system prompt 加上几项设置，
几条规则就能带来很大差别：
1. 给模型一个任务。小模型擅长写场景，但在还必须分类和过滤标签时会失败；
   在发送前自己过滤标签。
2. 示例会被照抄。使用与真实输入不同的示例，不要在示例中放入风格或质量词，
   并说明示例只展示格式。
3. 用具体的词禁止你不想要的内容（例如质量、分辨率和水印标签），并说明即使
   输入中没有这些内容，禁令也适用。
4. 准确说明输出是什么：一行，没有解释、问候、markdown 和引号，只用英文。
5. 把用户的标签放在固定位置（通常是开头），并告诉模型逐字复制它们。
6. 始终设置 Max tokens 上限。如果小模型重复自己，在 sampling 覆盖中提高
   presence penalty。
7. 如果模式使用标记，用通俗的语言在提示词中定义每个标记的含义，并为不能
   改变的那些打开 Verify。
8. 用 10 次相同的运行来测试；当输出在至少 8 次中保持干净时，提示词就算好。
9. 模型选择比提示词技巧更重要：同样的提示词，4B 模型写出的场景比 2B 更丰富。

错误。服务器停止、后端错误、host 或端口错误、token 错误、模型被移除、空答案
和超时都会显示带提示的主题消息，并让 Enhance 保持可用。取消不是错误。如果
服务器以新名称返回同一个模型，请在 Model 卡片中重新选择它。Ollama 支持目前
仍是实验性的：行为会随 Ollama 版本和模型而变化，每个模式的 10 次运行测试
仍未完成。

旧版本。Enhance 之前的 PromptForge 版本会忽略 _llm_settings.json 和 llm_modes
文件夹，仍能使用你的库，也不会删除它们。如果你要来回切换，请为同一个库使用
同一个 PromptForge 版本。"""),

        "comfyui": ("连接到 ComfyUI", """\
直接生成完全是可选的 — "⚡ Generate prompt and copy"总是无需任何 ComfyUI 设置而工作。
连接解锁"🎨 Generate in ComfyUI"（提交并观看它生成，无需离开 PromptForge）、
Negative prompt 部分、LoRA 管理器和生成队列。

设置：将 PromptForge Connection 自定义节点包安装到 ComfyUI/custom_nodes/，
在 ComfyUI 图中的某处放置一个 PromptForge Connector 节点，在 Settings 页面
（侧边栏）中设置 host/port，然后点击侧边栏底部的"Run"按钮进行连接
（连接后按钮会变为"Disconnect"）。

重要 — 生成总是针对你浏览器中的最后活跃工作流标签页。PromptForge 没有"你指的是哪个工作流"的概念：
它向桥询问在浏览器中最近活跃的 ComfyUI 图，然后提交到那里。
如果你打开了两个工作流并点击到不同的标签页只是看一眼，你的下一个生成就会去那里，LoRA 包括在内。
即使你关闭浏览器标签页、完全关闭浏览器或在之后杀死浏览器进程，这也成立 —
ComfyUI 会继续使用最后活跃的工作流。这也意味着一旦你确认了正确的工作流处于活跃状态，
你可以释放浏览器标签页使用的 RAM，而不会影响生成。

实时预览帧完全取决于 ComfyUI 自己的 Settings → Comfy → Execution → Live preview method 设置 —
如果设置为"none"，就不会有帧到达，这不是 PromptForge 控制的东西。"""),

        "queue": ("生成队列", """\
点击"🎨 Generate in ComfyUI"总是立即成功 — 它将你当前的提示词、种子、分辨率和 LoRA 快照
添加到队列中，而不是在已有东西生成时拒绝。关于该点击的所有内容（包括哪些 LoRA 和强度在那时是活跃的）
都被冻结到该队列条目中 — 之后改变 LoRA 强度只影响未来的点击，永远不会影响已经排队的。

一次只有一个任务与 ComfyUI 一起运行；排队的项目等待轮到它们，并在每个完成时自动开始。
"⏹ Stop"只取消当前正在运行的，然后下一个排队项目自动开始 —
它永远不会触及仍在等待的任何东西。"🗑 Clear queue"删除仍然在等待中的所有内容，
但永远不是已经生成的那个（符合 ComfyUI 自己的内置队列 UI 的行为）—
为那个具体的使用 Stop。

"Generate"旁边的小"📋 N queued"计数器存在的目的是，快速的一连串点击有可见的确认他们实际上着陆了，
而不是想知道是否有什么发生。"""),

        "history_gallery": ("历史和画廊", """\
你生成的每个提示词都会自动保存到 History。只有实际通过 ComfyUI 运行的生成
（"Generate in ComfyUI"）才会附带图片；仅仅生成并复制提示词的条目也会保留，
但只在 "All" 下显示，且没有图片。

列表上方有两个筛选："Generated Images"（默认）只列出带图片的条目，
"All" 列出所有已保存的提示词。文件丢失不会删除条目 — 预览会显示
"Image file no longer available"，此时只有 "Open folder" 仍然可用。如果这个
安装还从未见过 ComfyUI 的输出文件夹，预览会显示
"Connect to ComfyUI to view this image"；连接成功一次后该文件夹会记在设置里，
所以重启后通常能直接看到之前会话的图片。

选中条目会显示图片（或视频）预览、提示词文本，以及（存在这些数据时的）下方
三张详情卡片：LoRA（每个使用项的 LoRA 名称和强度）、Generation（记录的模型、
分辨率、种子、步数）和 Negative prompt，还有 "Open image" 和 "Open folder" 按钮，
使用与 Gallery 放大镜相同的"最后已知链接"逻辑。每个可复制的值旁边都有一个小
剪贴板按钮：提示词、每行 LoRA、Resolution、Seed 和整个 Negative prompt。
Steps 有意不提供（没有可重复使用的场合）。点击按钮会把该值放入剪贴板，
并短暂显示一个对勾。

Gallery 标签页显示在此会话中通过 ComfyUI 生成的每个图像和视频作为缩略图 —
悬停以在文件浏览器中显示它，点击以全尺寸打开它。视频会自动生成 poster-frame
缩略图，这样它就不会看起来像是坏掉的图片一样夹在真正的图片之间；点击视频会用
应用中显示视频的其他地方所使用的同一个内嵌播放器打开它（见上面的"Image Edit &
Img2Video"），而不是你系统默认的视频播放器。"""),

        "settings": ("设置", """\
Settings 页面（侧边栏）是 ComfyUI 的 host 和 port 所在的位置 — 以前位于
Builder 标签页内部，现在搬到了这里。主题（Dark、Light 或完全自定义的调色板）、
通知音效、Models 卡片以及提示词组装也在这里配置 — 见下面的 "Sounds & Custom
Themes" 了解 Custom 主题选项和 Sounds 卡片具体做什么。

提示词组装。卡片为 Standard 模板的块添加可选的包裹，默认关闭。先按
"Add wrapper"，选择类别（Style、Character、Outfit、Character + Outfit、
Scenario 或 Tools），输入前缀和/或后缀，然后点小 ✕ 删除这一行。每个类别最多
出现一次。两个角色类别还有 "Apply:" 选项："Always" 包裹每个角色，而
"Multiple"（默认）只在模板中有两个或更多角色时才包裹；单个角色不会被这一行
包裹。只有当前缀或后缀非空时，这一行才算激活。

包裹只应用于非空的块文本，句号保留在外面：包裹后的提示词形如
`First: (tags, outfit).` Character 包裹角色标签，Outfit 包裹服装标签，
Character + Outfit 包裹两者连接后的文本，因此顺序是从内到外。Style、Scenario
和 Tools 包裹各自的块；对 Tools，强制放在开头的标签和普通工具文本分开包裹。
Custom 模板路径不受影响。更改包裹绝不会重写已经在 Positive 中的文本；它会在
下次生成提示词或重建 LLM 视图时应用。

LLM 页面中模式的标记也使用同一个行编辑器，只是多了一个 "Verify"
复选框；见上面的 "LLM servers"。区别在于文本去哪里：包裹改变你实际使用的文本
的分组方式，而标记只有语言模型能看到，并且会从它的答案中移除。"""),

        "pipeline_modes": ("Image Edit & Img2Video (pipeline modes)", """\
Builder 不只是用来从零开始搭建图像的。侧边栏 ⚡ Builder 图标下方的一个小模式
切换器在三种 pipeline 模式之间循环切换 — T2I（Text → Image，默认）、I2I
（Image → Image）和 I2V（Image → Video）— 这个控件在应用的任何标签页都能用，
不仅限于 Builder 打开时；比如在 Library 打开的情况下切换模式，会立即让 Library
的分类栏跟着变窄，而不需要先切回 Builder。

I2I 和 I2V 都需要在上面"Connecting to ComfyUI"提到的 Connector 节点之外，
再做一次一次性的 ComfyUI 设置：把 **PromptForgeImageInput** 节点接入你的
i2i/i2v 工作流图，方式和你接入 Connector 或 Multi LoRA Loader 完全一样。正是
这个节点让 PromptForge 能够直接从自己的界面把输入图像推送到 ComfyUI — 你永远
不需要切换到浏览器去用 ComfyUI 自己的 LoadImage 控件。

切换到 I2I 或 I2V 会把平时的 Style/Characters/Scenario 那一栏换成顶部的输入
图像拖放区 — 把文件拖上去，或点击浏览 — 后面跟着一个 Actions 区块。Actions
是来自新的 Image Actions / Video Actions 分类的库条目（加上你专门为 i2i/i2v
建的任何 Custom 模板）— 可以把它们看作 i2i/i2v 版本的 Style/Scenario：为编辑
已有图像准备的现成提示词，而不是从零描述一张新图。Tools 的用法和 T2I 中完全
一样，还是在同一个滑出面板里。

I2V 模式下的生成排队和运行方式与图像生成完全相同（见下面的"生成队列"）—
只是耗时更长，产出的是视频而不是 PNG。结果会通过一个共享的内嵌视频播放器
播放，出现在任何地方 — Builder 的结果面板、History，以及 Gallery 标签页，
后者还会为每个视频自动生成 poster-frame 缩略图，这样它就不会在图片缩略图旁边
显得像是坏掉了。"""),

        "sounds_and_themes": ("Sounds & Custom Themes", """\
这两项设置都位于和 ComfyUI 连接同一个 Settings 页面（侧边栏），各自有自己的
卡片。

**主题。** 除了原有的 Dark/Light 切换之外，现在多了第三个选项 Custom —
两个取色器（Base、Accent）加上一个切换开关，决定 Custom 主题应该偏向派生
调色板的浅色端还是深色端。应用中的每一个角色（卡片、边框、两种按钮状态、
title bar）都由这两个颜色派生而来，并随着你拖动取色器实时更新，还会自动选择
对比度安全的文字颜色，所以即便是刻意选一个别扭的组合（非常浅的 base + 非常浅
的 accent）也依然可读。你还可以为 Custom 主题上传一张背景图，带有 fit-mode
选择和可选的透明度滑块 — 卡片和面板会在它上面保留自己的纯色背景，所以没有
自动的可读性保护；如果一张花哨的图片在低透明度下让某个角落变得难读，这是
刻意的设计选择，不是 bug。

**音效。** 三个可独立配置的通知音效 — "gen_ready"（一次生成完成，预览图已经
可以查看了）、"image_saved"（目前和 gen_ready 同时触发，但作为单独的设置保留，
以备将来两者分开）和 "entry_added"（有东西被保存到了 History 或 Library）。
每一个默认都是 None（静音），可以设为 Default（一个简短的内置提示音）或任意
数量你自己上传的音效，仅限 WAV — 文件选择对话框甚至不会提供其他格式，因为
压缩音频在不同机器上能否可靠播放是无法保证的。通过下拉菜单里的"+ Add
Sound…"一行添加音效；通过打开的下拉列表中名称旁出现的小"✕"删除，不需要先
选中它。每个音效都有自己的音量滑块，当该动作设为 None 时禁用。如果某个自定义
音效文件在磁盘上丢失（在 PromptForge 之外被移动或删除），对应的动作会在下次
启动应用时悄悄回退到 None，并弹出一次性提示告诉你具体哪个变了 — 绝不会在生成
时悄无声息地失败。"""),

        "performance": ("性能 (Windows)", """\
PromptForge 把库保存为成千上万个小文件 — 每个条目一个 .txt、一张图片和一个可选的 .meta.json。Windows Defender 会在文件第一次被读取时扫描它，正是这次扫描让重启后的首次 Library 加载以及大型导出/导入比之后的操作慢上几秒。应用本身已经让窗口在导出/导入期间保持响应；把数据文件夹加入排除项可以进一步加快这些文件的打开速度。

将数据文件夹加入 Windows Security 排除项：

1. 打开 Windows Security → Virus & threat protection。
2. 在 "Virus & threat protection settings" 下点击 "Manage settings"。
3. 滚动到 "Exclusions"，点击 "Add or remove exclusions"。
4. 点击 "Add an exclusion"，选择 "Folder"，然后选择 prompt_forge_data
   文件夹（PromptForge.exe 旁边的那个，或者存放你库的那个）。

这是真实的安全权衡：被排除文件夹中的文件将不再被扫描。只排除你自己用 PromptForge 创建的文件夹，并且只在你认可这一点时才这样做。PromptForge 自身永远不会修改你的杀毒软件设置。"""),
    },
    "ja": {
        "quick_start": ("クイックスタート", """\
ようこそ！これは、自分で構築していないライブラリで初めて PromptForge を開くときに
実際に起こる必要がある順序です。

1. Library タブに移動します。左上の Styles、Characters、Outfits、Scenarios、
   Tools をクリックして、いくつかのエントリを見てください — 何か他にすることの前に、
   このライブラリに実際に何が含まれているかを感じるためだけです。
   すべてが空の場合、PromptForge をまだ populate された prompt_forge_data/ 
   フォルダに指していないか（またはゼロから開始しています — 
   エントリがどのように機能するかについては下の「Library & Subfolders」を参照）。

2. Builder タブに移動します。Style を選択し、少なくとも 1 つの Character（および彼らの Outfit）を追加し、
   オプションで Scenario を追加します。「⚡ Generate prompt and copy」をクリックします — 
   これはセットアップなしで、ComfyUI は不要で、単にどこにでも貼り付けられるテキストを生成します。

3. PromptForge に直接イメージを生成させたい場合（プロンプトを他の場所に貼り付ける代わりに）、
   下の「Connecting to ComfyUI」を参照してください — これは別の、オプションのステップで、
   独自の 1 回限りのセットアップがあります。

4. （オプション、このライブラリ用に LoRA ファイルをダウンロードした場合のみ）
   ComfyUI が接続されたら、Library タブに戻り、「🔍 Check LoRA dependencies」をクリックして、
   ライブラリが期待するすべての LoRA が ComfyUI が見つけられる場所に実際にあることを確認します。
   これは数十のキャラクターを生成し始めた後ではなく、その前に「本当にすべてをダウンロードしたか？」
   をキャッチします。

5. 空のプロンプトではなく、すでにある画像から始めたい場合 — 編集する、あるいは
   短い動画に変換する場合 — は下の「Image Edit & Img2Video (pipeline modes)」を
   参照してください。これはサイドバーから切り替えるモードで、事前に何かを設定して
   おく必要はありません（そのセクションで説明する、1 回限りの ComfyUI ノードを除いて）。

これが全体のループです。このガイドの他のすべては、その一部の細節です。"""),

        "library": ("ライブラリとサブフォルダ", """\
Library タブには、すべての再利用可能なもの、つまり Styles、Characters、Outfits、
Scenarios、Tools が含まれています。各エントリは単なる名前とテキスト（「タグ」）です — 
Builder はそのテキストを最終プロンプトにあなたがそのエントリを配置する場所に貼り付けます。

サブフォルダは閲覧専用です。エントリをフォルダにドラッグしたり、ライブラリを
「Anime & Cartoon」/「Casual Clothes」などに整理したりすることは、検索、Builder の
ドロップダウン、または LoRA がバインドされている内容に一切影響しません — エントリの
名前は、アプリ全体で他の場所で識別される唯一のものです。
リストのどこかを右クリックしてフォルダオプション（New folder、Move to...、
rename、delete）を取得します — 空白をクリックすると「New folder」が提供されますが、
「Move to...」は提供されません（移動するものが選択されていません）。

Canonical Outfits は特殊な、自動管理フォルダです。キャラクターの「canonical」ルックアスとしてマークした
衣装は自動的にそこに提出され、普通の衣装を手動でそこにドラッグすることはできません。

Canon 衣装には任意の表示エイリアスを付けられます — カードの Name 欄に
「Office Suit」のようなラベルを入力して Save するだけです。エイリアスは
人間向けのラベルにすぎません。ファイル名を変更せず、実際の
「Character_Canon_N」キーを変えず、プロンプト本文にも入りません。
Library の一覧では実際の名前の後に表示され（「Character — Canon 1 |
Office Suit」）、Builder の衣装セレクタではエイリアスを表示しつつ内部では
「Canon N」を保持するため、テンプレート、History、生成は同じファイルを
解決し続けます。検索は両方に一致します。「canon」のチェックを外すと
エイリアスは削除されず非表示になるだけです。再度チェックすると戻ります。
Duplicate で作られるコピーにはエイリアスは付きません。新しい canon 衣装の実名
「Character_Canon_N」は Save 時に自動で付与され、Library エディタには表示されません。

キャラクターのバリエーション：キャラクターには「human」「fox-human」のような別の姿を
バリエーションとして持たせられます（別キャラクターにしたくない場合に便利です）。保存済みの
キャラクターを選び、Variations カードの「Add variation…」を押します。バリエーションは保存済み
テキストのコピーです：後から親を編集しても、既存のバリエーションは変わりません。Library の
一覧ではバリエーションは親の下の子行として表示されます（単独ではドラッグできず、親を移動すると
一緒に動きます）。バリエーションの Name 欄はラベル（Builder に表示）で、実ファイル名
「<Parent>__V<n>」は変わりません。Canon 衣装は親と共有します。バリエーションに紐づけた LoRA は
親の LoRA を置き換え、未設定なら親のものを使います。親の名前を変えると canon 衣装とバリエーションも
一緒に改名され（事前に確認）、親を削除するとそれらも削除されます（確認に件数が出ます）。
Builder の Who には親キャラクターだけが並び、有効なバリエーションがあるときは「Variant:」行
（default = 親自身）が現れます（Standard と Custom の両方）。Standard のスロットでは、
各 👁 ボタンがそれぞれのドロップダウンの内容を表示します：Who の横はキャラクター、
Variant の横は選択中のバリエーションです。Custom テンプレートでは [Name n] は
親の名前のまま、[Description n] は選んだバリエーションを使います。非アクティブな親のバリエーションは
Builder で選べません。注意：古い PromptForge で同じデータを開くとバリエーションは通常の
キャラクターとして見え、保存時にラベルやリンクが失われることがあります。

各エントリはオプションで次のものを含めることができます：参照画像
（編集者にファイルをドラッグするか、参照をクリックします）、
ソース URL（元のモデルをクレジットまたはリダイレクトするため）、
およびバインドされた LoRA（それが実際に何をするかについては下の「LoRA Manager」参照）。

各エントリと各フォルダは、上記とは独立に Active/Inactive 状態も持っています。
非アクティブなエントリと非アクティブなフォルダは Builder のドロップダウンから
完全に除外されます — 単にグレー表示になるだけでなく、実際にインデックスされ
なくなります — そのため、今は必要ないキャラクター/スタイル/衣装のまとまりを
削除せずにオフにできます。Library タブ自体のブラウジングでは非アクティブな
エントリも表示されます（薄く表示され、同じフォルダ内のアクティブなエントリの
後に並びます）— それらを実際に除外するのは Builder だけです。エントリや
フォルダを右クリックして「Mark Inactive」/「Mark Active」を選択できます
（複数選択にも対応）。またはリスト下部の「Inactive All」/「Active All」
ボタンを使うこともできます — どちらも選択があればその件数を表示して選択に
対してのみ、選択がなければライブラリ全体に対して動作します。

エントリは参照画像とは別に、動画添付ファイルも持てます — Image
Actions/Video Actions（下の「Image Edit & Img2Video」参照）のエントリで、
「参照」自体が静止画ではなく短いクリップである場合に便利です。アプリ内で
動画が表示される他の場所と同じ、共有の埋め込みプレーヤーで再生されます。"""),

        "tools_category": ("Tools カテゴリー", """\
Tools は通常、実際のプロンプトテキストを持たないライブラリエントリです — それが存在する唯一の理由は
バインドされた LoRA（解剖学フィクサー、手詳細記述子、シャープネス LoRA、
Stable Diffusion が実際に行うことができないもの）です。他のすべてのカテゴリーとは異なり、
Tool は完全に空のタグで保存できます。

Tool が実際に短いタグを持つ場合（一部のワークフローは「@fixedanatomy」のような
特定の LoRA 動作をトリガーします）、Library エディターで
「Force this tool's tag to the very start of the prompt」をマークできます — 
そのタグはその後、「Block order...」で他のすべてを再度配列する方法に関係なく、
組み立てられたプロンプトの最初に、Style/Characters/Scenario の前に常に出現します。
そのフラグなしの Tools は、他のセクション同様に、ブロック順で「Tools」が落ちる場所に座ります。

Tools は Builder の右端にあるスライドアウトパネル内にあります
（「»」タブをクリックして開きます）。Seed や Resolution と同じ場所にあり、
このパネルの他の部分と同様、ComfyUI に接続した後にのみ表示されます。"""),

        "lora_manager": ("LoRA マネージャー", """\
Library で LoRA がバインドされたすべてのアクティブな Style、Character、Outfit、および Tool は
自動的に LoRA Manager に引き込まれ、[A]（自動）とタグされます。「+ Add LoRA」で
LoRA を手動で追加することもでき、[M]（手動）とタグされます — 
ライブラリエントリに永続的にバインドしたくない 1 回限りの LoRA に役立ちます。

LoRA は Builder の内部ではなく、サイドバーに独自のページ（「⚙️ LoRA」）を持っています —
Characters/Scenario の作業のためにそのページを離れることなく、いつでも開いて
各アクティブスロットを確認・調整できます。スロットと強度はセッション間で保持されます。

すべての「🎨 Generate in ComfyUI」の前に、すべてのアクティブスロットの LoRA 名は
ComfyUI 自体のライブ LoRA リストに対してチェックされます — 
生成中に静かにスキップされるのではなく、提出される前にここで欠落ファイルがキャッチされます。"""),

        "lora_models": ("モデル", """\
LoRA は 1 つのベースモデル向けに学習されているため、同じキャラクターでも
別のベースモデルでは別の LoRA が必要になることがあります。ここでの「モデル」とは、
そのようなベースモデル 1 つに対応する名前付きプリセット（例:「Anima 2.9b」）です。
どの diffusion モデル・テキストエンコーダー・VAE を読み込むか、テキストエンコーダーの
type、任意の Steps・CFG・Sampler・Scheduler、そして使う LoRA リストを持ちます。
Library の各エントリはモデルごとに 1 つずつ LoRA を持てて、アクティブなモデルによって
Builder がどれを使うかが決まります。

Default モデル。すでにエントリへバインドしてある LoRA が Default モデルそのものです。
何も変換されず、モデルに何かを設定するまで何も変わりません。Default は常に「Default」と
呼ばれ、名前は変更できません。他のモデルと同じく、独自のファイルとサンプリング値を持てます。

Models カード。Settings →「Models」（ページの一番下）。各モデル（先頭が Default）は
折りたたまれた 1 行で、クリックすると（ホバーで ▸ 矢印が出ます）展開します。
概要行には名前と短い状態が並びます（例:「Anima · own LoRAs · 8 steps · CFG 1.5」）。
上部の「Active model:」で Builder が使うモデルを選びます。

モデルの追加。「New model name」に名前を入力し、「+ Add model」を押します。
Default のほかに最大 99 つまで追加できます（いっぱいになるとボタンのツールチップが
「At most 99 models can be added.」になります）。名前の変更はその行の「Name:」で行い、
「Duplicate」は「<名前> copy」として複製し、「Delete」は先に確認して、
何件のエントリからバインディングが外れるかを伝えます。名前の変更・Duplicate・Delete は
行の右クリックメニューにもあるので、行を展開する必要はありません。セレクター下の
フィルタ欄で名前を絞り込めますが、アクティブなモデルは常に表示されたままです。

ファイルとサンプリング。各行には「Diffusion model:」「Text encoder:」
「Text encoder type:」「VAE:」「Steps:」「CFG:」「Sampler:」「Scheduler:」があります。
ファイル項目と 3 つのリスト項目はドロップダウンで、「Workflow default」
（既定: グラフのその部分に触れない）と「Assign…」を持ちます。Assign… は ComfyUI に
実際にある値の検索可能な一覧を開き、手入力はできません。Steps は 1〜10000 の整数、
CFG は 0〜100 の数値（ドットまたはカンマ）で、どちらも空のままにでき、
その場合は「ワークフローから」を意味します。Sampler と Scheduler は ComfyUI の
サンプラーノードが報告する値を並べます。

カードは ComfyUI なしでも使えます。モデルの追加・名前の変更・複製・削除に接続は
不要です。ファイル・テキストエンコーダーの type・Sampler・Scheduler のドロップダウンは
ComfyUI のリアルタイムの一覧から作られ、未接続のときは注記付きで無効になります。
Steps と CFG は編集できます。古いノードパックではテキストエンコーダーの type が
注記付きで無効になります。Sampler と Scheduler は ComfyUI 標準の値なので、
古いパックでも動作します。

LoRA リストのソース。Default 以外の各モデルでは「LoRA list:」が「Own」
「Same as Default」「Same as <モデル>」を提供します。共有モデルは独自のバインディングを
持たず、ソースモデルのリストを使うので、ファインチューンは「Same as <ベース>」だけで
足ります。リストが独自だったときのバインディングは削除されず、共有中は休眠し、
「Own」に戻すと再び有効になります。他のモデルから参照されているモデルは、
それらを付け替えるまで別のリストへ切り替えられません。セレクターは無効になり、
ツールチップが依存するモデル名を示します。

アクティブモデルの選択。Settings でのみ選べます（「Active model:」）。Builder には
専用のセレクターはありません。変更は再起動なしですぐに反映され、Builder の自動 [A]
LoRA スロットがそのモデルのリストで入れ直され、Sampling カードがその
Steps / CFG / Sampler / Scheduler を受け取ります。手動で追加した [M] スロットには
触れません。選択は記憶されます。切り替え後の最初の生成は、ComfyUI が重みを
読み直すため遅くなります — これは正常で、不具合ではありません。

Sampling カード。Builder のレールは Resolution → Sampling → Tools の順です。
Steps と CFG は編集でき、Sampler と Scheduler は通常のドロップダウンで、
先頭の「From workflow」はそのウィジェットに触れないことを意味します。モデルを
切り替えるとプリセットからカードが埋まり、プリセットが空の値ならフィールドは
クリアされます — 前のモデルから引き継ぐものはありません。手動の編集は次の
切り替えまで残ります。表示されている内容はクリック時にキュー項目へ凍結されるので、
後から変更しても既にキューにある項目には影響しません。PromptForge が変更する
サンプラーは KSampler か KSamplerAdvanced の 1 つだけです。どちらかが 2 つ以上
あるワークフローではその項目に触れず、理由をステータス行に表示します。

ファイルの確認。送信前に 3 つのファイル名が ComfyUI のリアルタイム一覧と照合されます。
見つからない場合は「Missing model file」が一覧とともに開き、Settings → Models で
別のファイルを選ぶよう求めます。実行は始まりません。一覧が未読み込みのとき
（ComfyUI オフライン、エラー、古いパック）は、誤った欠落を出さずにステータス行を
添えて確認を省略します。

厳密な動作。エントリにアクティブモデル用の LoRA がなければ、LoRA は追加されません。
PromptForge は Default の LoRA に代替することは決してありません。違うベースモデル用の
LoRA は、目に見える欠落よりも悪いからです。バリエーションも同じ規則で、そのモデル用の
自分の LoRA、なければ親のそのモデル用の LoRA を使います。

警告。Default 以外のモデルがアクティブな状態で「🎨 Generate in ComfyUI」を押すと、
別のリストには LoRA があるのにアクティブモデルのリストにはないエントリが
「Missing LoRA for model」ウィンドウに一覧表示され、それらなしで生成するかを
尋ねられます。Yes で続行、No で中止です。これはエラーではなく確認です。
Default モデルのとき、または欠落がないときは表示されず、LoRA をまったく持たない
エントリ（多くの Style や Scenario）は一覧に載りません。ComfyUI が見つけられない
LoRA ファイルは従来どおり最初にチェックされ、実行を止めます。

履歴。ComfyUI での各実行は、それを生成したモデンをクリック時に凍結して記録します。
「Generation」カードには Resolution と Seed の隣に「Model:」、3 つのファイル、
エンコーダーの type、Steps、CFG、Sampler、Scheduler が表示されます。後からモデルを
切り替えても古いエントリは変わりません。この機能より前に作られたエントリは
Resolution / Seed / Steps だけを表示します。

モデルの削除。PromptForge は先に確認し、そのモデルの LoRA バインディングが削除される
エントリの数を伝えます。それらのバインディングは削除され、削除したのがアクティブモデルなら
Default に戻ります。その LoRA リストを使っていたモデルは「Same as Default」に
切り替わります（ダイアログに名前が出ます）。エントリのその他の内容は変わらず、
すでにキューにある項目は凍結されたスナップショットで実行されます。

Check LoRA dependencies。チェックは Default だけでなく、使用中のすべてのリスト
（Default と各 own モデル）のバインディングが対象で、休眠中のバインディングは
スキップされます。レポートは各エントリの横にリストの所有者を表示し、
「Find candidates」/ 適用は欠落していたそのバインディングだけを付け替え、
ツリーの行は最も悪いバインディングの色（競合、次に欠落、次に ok）になります。

複数エントリをまとめて。Library で複数選択を右クリックし、「Assign LoRA…」または
「Clear LoRA…」を選んでから Default かモデルを選びます。別のリストを共有する
モデルはその所有者を通して適用されるため、Default を使うモデルは Default の下に
1 回だけ現れます。選択した全エントリに同じ LoRA が入り、そのリストの LoRA を
既に持つエントリは自分の強度を保ち、それ以外は LoRA 行の Strength 値を使います。
フォルダは展開されません。エントリ自体を選択してください。

エクスポートとインポート。モデルは Library のエクスポートと一緒に移動し、
名前ではなく内部 id で照合されます。zip が持ち込んだ未知のモデルは追加されて
「Added LoRA models」と表示されます。名前が重複する場合は新しい方に「 (2)」が付きます。
既に存在する id はローカルのフィールドを保ちます。共有モデルは、ソースもアーカイブに
含まれていればソースを保ち、含まれていなければ「Same as Default」に戻ります。
リストごとの Active / Inactive ファイルは、所属するモデルと一緒に移動します。

インポートは各プリセット値をローカルの ComfyUI 一覧とも照合します。この ComfyUI に
ないファイル・type・Sampler・Scheduler は、そのカードの Default モデルの値に戻され、
レポートに名前が出ます。ComfyUI が未接続なら値はそのまま残り、レポートに未確認と
表示されます。アーカイブに定義がないモデルのバインディングは
「Imported model <id>」になり、バインディングは保持され、行に「needs setup」が
出ます。モデルの名前を変更すればインポートは完了です。

テキストエンコーダーの type と GGUF。type は ComfyUI 標準の CLIP ローダーから取得します。
GGUF テキストエンコーダーはより狭い集合しか受け付けないことがあり、検証を通った type でも
グラフ実行時に失敗する可能性があります。最終判断は ComfyUI 側です — あなたの GGUF
ローダーが受け付ける type を選んでください。

古いバージョン。Models より前の PromptForge ビルドは新しいフィールドとバインディングを
認識せず、次にエントリを保存するときにそれらを失います。1 つのライブラリでは同じ
バージョンを使い続けてください。テキストエンコーダーの type、Steps、CFG には
ノードパック 1.2.0 以上が必要です（「Update the PromptForge node pack to 1.2.0 or
newer to use Steps / CFG.」）。Sampler と Scheduler は ComfyUI 標準ノードへ
書き込むため、パックに依存しません。"""),

        "lm_studio": ("LLM servers", """\
Enhance は Positive 欄のテキストをローカルの言語モデルに送り、書き換えられた
プロンプトを元の場所に戻します。インターネットには何も送信されません。モデルは
あなた自身のマシンで動きます。バックエンドは 3 種類です：LM Studio、Ollama、
そして OpenAI 互換の chat API を持つ任意のサーバーです。この機能は既定でオフで、
オフの間はアプリはこれまでとまったく同じように動作し、LLM を一切呼び出しません。

初回セットアップ。バックエンドはサイドバーの「LLM」ページで選びます。LM Studio
の場合はインストールし、小さな instruct モデルを 1 つダウンロードします（4B が
バランスの良い選択で、2B はより速く単純です）。次に LM Studio のローカルサーバー
— Developer または Server タブ — を起動し、通常はポート 1234 のまま動かし
続けます。Ollama の場合はインストールして「ollama serve」を実行し（通常は
ポート 11434）、「ollama pull gemma3:4b」などでモデルを取得します。OpenAI 互換
サーバーの場合は起動して host とポートを入力します。共通の既定値がないため、
ポート欄は入力するまで空です。PromptForge で「LLM」ページを開き、
「Enable Enhance」にチェックを入れ、変更していなければ host とポートのままにして
「Test connection」を押します。次に Model カードでモデルを選びます。Builder の
Positive 欄の下に Enhance の行が現れます。

思考するモデル。推論モデルは何かを書く前に長く「考える」ことがあり、空または
雑然とした答えを返すことがあります。Ollama では Model カードに選んだモデル用の
「Disable thinking」チェックボックスがあり、チェックするとすべてのリクエストで
think: false を送ります。LM Studio の API にはそのようなスイッチがないため、
LM Studio 内のモデルの prompt-template 設定で thinking を一度オフにしてください。
PromptForge は返ってきた内容から <think> ブロックも取り除きます。

3 つの組み込みモード。「Danbooru Tags Strict」はタグを保ち、きれいなカンマ区切りの
Danbooru 風リストに書き換えます。プロンプトがすでにタグの並びであるときに使います。
「Danbooru Tags Non-Strict」は既存のタグの周りに説明的なタグと少しの自然言語を
加えることがあります。「Prose」はタグの並びではなく短い英語の説明を書きます。
プロンプトが一文やシーンであるとき、またはワークフローが自然言語をうまく扱える
ときに使います。セレクターは Enhance の隣にあり、選択は記憶され、LLM ページと
共有されます。

Enhance の使い方。「Enhance」を押して待つと、ステータス行に「Loading model:」、
続いて「Generating:」が表示され、リクエスト中はボタンが Cancel になります。
答えは Positive のテキストを置き換えます。確認し、必要なら編集し、Undo で元の
テキストに戻せます。結果に対してもう一度 Enhance を押すとその結果から続きます。
手でテキストを編集すると、編集後のテキストが新しい出発点になります。
Generate prompt and copy は Enhance の状態を消し、新しい基準になります。

メモリ（VRAM）。読み込まれたモデルは、アンロードされるかアイドル時間（TTL）が
切れるまでメモリに残ります。「Generate in ComfyUI」を押すと、PromptForge は先に
サーバーへモデルのアンロードを依頼します。画像モデルが同じメモリを必要とするため
です。キャンセル、アンロード、それからキュー、の順です。LM Studio と Ollama は
この明示的なアンロードに対応します。一般的な OpenAI 互換サーバーは対応せず、
TTL もなく、メモリを自分で管理するため、ページにそう表示され、この手順は
スキップされます。アンロードは最大 10 秒待たれ、ウィンドウを固めることは
ありません。失敗した場合は理由が表示され、生成はそのまま続きます。アンロード
ルートのない古い LM Studio や Ollama では、TTL が切れるまでモデルが残ります。
ComfyUI のジョブがキューにある間や実行中は、Enhance はツールチップ付きで灰色に
なります。これは意図的です。

バックエンドとモデル。モデル一覧と sampling プロファイルはバックエンドごと、
モデルごとに別々に保存され、モデルはサーバーに属します。そのためバックエンドを
切り替えると選択中のモデル id は消えますが、各サーバー自身のプロファイルは残り
ます。sampling のフィールドは各バックエンドが期待する形で送られます。Ollama では
「options」の中にコンテキスト長（num_ctx）とともに入り、最大回答長は num_predict
になります。サーバーが拒否したフィールドは、LM Studio と同様に再試行時に
取り除かれます。各モデルのプロファイルには Max tokens もあり、モードの
上限を上書きします（空欄ならモードの上限を使用）。Ollama の上限は 4096 で、
それより大きい値は 4096 として保存されます。LM Studio と OpenAI 互換
バックエンドはさらに大きな値を許可します。空の回答が思考で上限を使い切った
場合、エラーのヒントが Max tokens を上げるか thinking を無効にするよう案内
します。

カスタムモード。Modes カードは 3 つの組み込みモードを先に、その後にあなたの
モードを並べます。「New mode」は空のモードを作ります。「Duplicate」は組み込み
またはカスタムモードを複製します。動くプロンプトから始める安全な方法です。
組み込みモード自体は編集できません。エディターには名前、system prompt、
「Max tokens」、任意の sampling 上書き、回答クリーニングのスイッチ、マーカーが
あります。「Export」と「Import」は 1 つのモードを JSON ファイルとして移動します。
インポートしたモードが自動で有効になることはありません。有効なモードを削除すると、
最初の組み込みモードに戻り、その旨が表示されます。

マーカーとラッパー。モードはリクエストの一部の周りにマーカーを置けます（たとえば
キャラクターのタグの周りにプレフィックスとサフィックス）。そして 1 組を「Verify」
にできます。マーカーはモデルに送る内容の中にだけ存在します。答えからは取り除かれ、
Positive や ComfyUI には決して入りません。Verify の組の中のテキストが変わって
返ってきた場合、PromptForge は結果を残すか破棄するかを尋ねます。Settings の
Prompt assembly カードはブロック自体に対して似たことをします。下の「Settings」を
参照してください。マーカーは言語モデルだけが見られ、ラッパーは実際に使うテキストの
まとめ方を変えます。

自分の system prompt を書く。カスタムモードは system prompt といくつかの設定だけ
ですが、いくつかのルールで大きく変わります：
1. モデルには 1 つの仕事だけを与える。小さなモデルはシーンを書くのは得意でも、
   タグの分類や絞り込みまで求められると失敗します。送る前に自分でタグを
   絞り込んでください。
2. 例はそのままコピーされる。実際の入力とは違う例を使い、スタイルや品質の言葉を
   例に入れず、例は形式だけを示すものだと明記する。
3. 望まないものを具体的な言葉で禁止する（品質、解像度、ウォーターマークのタグ
   など）。入力にそれらがなくても禁止は適用されると書く。
4. 出力が何かを正確に言う：1 行、説明・挨拶・markdown・引用符なし、英語のみ。
5. ユーザーのタグを固定の場所（通常は先頭）に置き、そのまま正確にコピーするよう
   モデルに伝える。
6. 必ず Max tokens を設定する。小さなモデルが同じことを繰り返す場合は、
   sampling の上書きで presence penalty を上げる。
7. モードがマーカーを使うなら、各マーカーの意味をプロンプト内で平易な言葉で
   定義し、変えてはいけないものには Verify をオンにする。
8. 同じ入力で 10 回試す。少なくとも 8 回で出力がきれいなら、そのプロンプトは
   良い。
9. モデルの選択はプロンプトの小技より重要。同じプロンプトでも 4B は 2B より
   豊かなシーンを書く。

エラー。サーバー停止、バックエンド・host・ポートの誤り、トークンの誤り、モデルの
削除、空の答え、タイムアウトは、ヒント付きのテーマ付きメッセージを表示し、
Enhance は使えるままです。キャンセルはエラーではありません。サーバーが同じ
モデルを新しい名前で返す場合は、Model カードでもう一度選んでください。Ollama
対応はまだ実験的です：動作は Ollama のバージョンとモデルによって変わり、
モードごとの 10 回テストはまだ実施していません。

古いビルド。Enhance より前の PromptForge ビルドは _llm_settings.json と
llm_modes フォルダーを無視し、ライブラリでそのまま動き続け、それらを削除しません。
行き来する場合は、1 つのライブラリにつき 1 つの PromptForge バージョンを使って
ください。"""),

        "comfyui": ("ComfyUI への接続", """\
直接生成は完全にオプションです — 「⚡ Generate prompt and copy」は常に ComfyUI セットアップなしで動作します。
接続すると、「🎨 Generate in ComfyUI」（送信して PromptForge を離さずに生成を見ます）、
Negative prompt セクション、LoRA Manager、および生成キューがアンロックされます。

セットアップ：PromptForge Connection カスタムノードパッケージを ComfyUI/custom_nodes/ にインストールし、
ComfyUI グラフの どこかに PromptForge Connector ノードを配置し、
Settings ページ（サイドバー）で host/port を設定してから、
サイドバー下部の「Run」ボタンをクリックして接続します
（接続すると「Disconnect」に変わります）。

重要 — 生成は常にブラウザーで最後にアクティブなワークフロータブをターゲットにします。
PromptForge には「どのワークフローを意味したか」の概念がありません。
ブリッジにブラウザーで最近アクティブだった ComfyUI グラフを質問し、そこに送信します。
2 つのワークフローが開かれており、一見するためだけに別のタブをクリックした場合、
次の生成はそこに行き、LoRA が含まれます。これは、ブラウザータブを閉じたり、
ブラウザーを完全に閉じたり、その後ブラウザープロセスを強制終了した場合でも適用されます — 
ComfyUI は最後にアクティブなワークフローを使い続けます。
これはまた、正しいワークフローがアクティブであることを確認したら、ブラウザータブが使用する RAM を
解放でき、生成に影響を与えないことを意味します。

ライブプレビューフレームは、ComfyUI 自体の Settings → Comfy → Execution → 
Live preview method 設定に完全に依存しています — 「none」に設定されている場合、
フレームは到着せず、これは PromptForge が制御していません。"""),

        "queue": ("生成キュー", """\
「🎨 Generate in ComfyUI」をクリックすると、常に直ちに成功します — 
現在のプロンプト、シード、解像度、および LoRA スナップショットをキューに追加します。
何か生成中の場合は拒否せず、キューに追加します。
そのクリックに関するすべてのもの（どの LoRA と強度がその時点でアクティブか含む）
がキューエントリに固定されます — その後に LoRA 強度を変更すると、
既にキューに入れられたもの、決して将来のクリックのみが影響を受けます。

一度に ComfyUI で正確に 1 つのジョブが実行されます。
キューに入れられたアイテムは順番を待ち、各アイテムが完了すると自動的に開始されます。
「⏹ Stop」は現在実行中のもののみをキャンセルし、
次のキューに入れられたアイテムは自動的に開始されます — 待機中のものには一切触れません。
「🗑 Clear queue」は待機中のすべてを削除しますが、既に生成中のものは削除しません
（ComfyUI 自体の組み込みキュー UI がどのように動作するかと一致します）— 
その 1 つについては Stop を使用します。

「Generate」の横にある小さな「📋 N queued」カウンター は、
クリックの急速な一連が実際に着地したという可視確認があるためです。
何かが起こったかどうかを疑問に思うのではなく。"""),

        "history_gallery": ("履歴とギャラリー", """\
生成するすべてのプロンプトは自動的に History に保存されます。画像が添付される
のは、実際に ComfyUI 経由で生成した場合（「Generate in ComfyUI」）だけです。
組み立ててコピーしただけのプロンプトも残りますが、「All」でのみ表示され、
画像はありません。

リストの上には 2 つのフィルターがあります。「Generated Images」（既定）は画像の
あるエントリだけを、「All」は保存されたすべてのプロンプトを表示します。ファイルが
失われてもエントリは削除されません — プレビューに
「Image file no longer available」と表示され、「Open folder」だけが有効なままです。
このインストールがまだ ComfyUI の出力フォルダを認識していない場合は、代わりに
「Connect to ComfyUI to view this image」と表示されます。一度接続するとフォルダが
設定に記憶されるため、通常は再起動後すぐに以前のセッションの画像が表示されます。

エントリを選ぶと、画像（または動画）のプレビュー、プロンプト本文、そしてデータが
ある場合は下に 3 つの詳細カード — LoRA（使用した各 LoRA の名前と強度）、
Generation（記録されたモデル、解像度、シード、ステップ数）、Negative prompt —
が表示されます。
さらに「Open image」「Open folder」ボタンがあり、Gallery の虫眼鏡と同じ
「最後の既知リンク」ロジックを使います。コピーできる値には小さなクリップボード
ボタンが付きます: プロンプト、各 LoRA 行、Resolution、Seed、Negative prompt 全体。
Steps には意図的にありません（再利用する場面がないため）。クリックするとその値が
クリップボードに入り、一瞬チェックマークが表示されます。

Gallery タブは、このセッションで ComfyUI を通じて生成されたすべての画像と動画を
サムネイルとして表示します — ホバーしてファイルエクスプローラーで表示し、
クリックしてフルサイズで開きます。動画には自動生成されたポスターフレームの
サムネイルが付くので、画像のサムネイルの隣で壊れているように見えることはありません。
クリックすると、アプリ内で動画が表示される他の場所と同じ埋め込みプレーヤーで
開きます（上の「Image Edit & Img2Video」参照）— OS 標準の動画プレーヤーでは
ありません。"""),

        "settings": ("設定", """\
Settings ページ（サイドバー）は、ComfyUI の host と port が置かれている場所です
— 以前は Builder タブの内部にありましたが、現在はここに移動しています。テーマ
（Dark、Light、または完全にカスタムなパレット）、通知音、Models カード、そして
プロンプトの組み立てもここで設定します — Custom テーマオプションと Sounds カードが
実際に何をするかについては、下の「Sounds & Custom Themes」を参照してください。

プロンプトの組み立て。このカードは Standard テンプレートのブロックの周りに任意の
ラッパーを追加します。既定ではオフです。「Add wrapper」で開始し、カテゴリー
（Style、Character、Outfit、Character + Outfit、Scenario、Tools）を選び、
プレフィックスやサフィックスを入力し、小さな ✕ で行を閉じて削除します。各
カテゴリーは最大 1 回だけ現れます。2 つのキャラクター系カテゴリーには「Apply:」の
選択肢もあります。「Always」はすべてのキャラクターを包み、「Multiple」（既定）は
テンプレートに 2 人以上のキャラクターがいるときだけ包みます。1 人だけの場合は
その行では包まれません。行はプレフィックスかサフィックスのどちらかが空でない
ときだけ有効です。

ラッパーは空でないブロックのテキストにだけ適用され、句点は外側に残ります。
包まれたプロンプトは `First: (tags, outfit).` のようになります。Character は
キャラクターのタグを、Outfit は衣装のタグを、Character + Outfit は 2 つをつないだ
テキストを包むので、順序は内側から外側へ進みます。Style、Scenario、Tools は
それぞれのブロックを包みます。Tools では先頭に固定されるタグと通常のツール
テキストが別々に包まれます。Custom テンプレートの経路は影響を受けません。
ラッパーを変更しても、すでに Positive にあるテキストは書き換えられません。
次にプロンプトを生成するとき、または LLM ビューを再構築するときに適用されます。

同じ行エディターが LLM ページのモードのマーカーにも使われ、「Verify」の
チェックボックスが追加されます。上の「LLM servers」を参照してください。違いは
テキストがどこへ行くかです。ラッパーは実際に使うテキストのまとめ方を変え、
マーカーは言語モデルだけが見られ、その答えからは取り除かれます。"""),

        "pipeline_modes": ("Image Edit & Img2Video (pipeline modes)", """\
Builder はゼロから画像を組み立てるためだけのものではありません。サイドバーの
⚡ Builder アイコンの下にある小さなモード切り替えは、3 つのパイプラインモード —
T2I（Text → Image、デフォルト）、I2I（Image → Image）、I2V（Image → Video）—
を順に切り替えます。この操作はアプリ内のどのタブからでも行えます。Builder が
開いているときだけではありません。たとえば Library を開いた状態でモードを
切り替えると、タブを切り替えなくても Library のカテゴリーバーがすぐに新しい
モードに合わせて絞り込まれます。

I2I と I2V はどちらも、上の「Connecting to ComfyUI」で説明した Connector
ノードに加えて、もう 1 つ 1 回限りの ComfyUI 設定が必要です：**
PromptForgeImageInput** ノードを、Connector や Multi LoRA Loader を配線する
のとまったく同じ方法で、あなたの i2i/i2v グラフに配線します。これにより、
PromptForge は自分自身の UI から入力画像を直接 ComfyUI に送り込めるように
なります — ブラウザに Alt-Tab で切り替えて ComfyUI 自体の LoadImage ウィジェット
を使う必要はもうありません。

I2I または I2V に切り替えると、通常の Style/Characters/Scenario の列が、
上部の入力画像用のドロップゾーンに置き換わります — ファイルをドラッグする
か、クリックして参照します — その下に Actions セクションが続きます。Actions
は、新しい Image Actions / Video Actions カテゴリー（に加えて、i2i/i2v 用に
あなたが作った Custom テンプレート）からのライブラリエントリです — 既存の
画像を編集するための、あらかじめ用意されたプロンプトテキストという意味で、
i2i/i2v 版の Style/Scenario だと考えてください。ゼロから新しい画像を説明する
ものではありません。Tools は T2I とまったく同じように、同じスライドアウト
パネルの中で機能します。

I2V モードでの生成は、画像生成とまったく同じ方法でキューに入り、実行されます
（下の「生成キュー」参照）— 時間がかかり、PNG の代わりに動画が生成される点が
違うだけです。結果は、共有の埋め込み動画プレーヤーで、それが表示される
あらゆる場所で再生されます — Builder の結果パネル、History、そして Gallery
タブ。Gallery タブはさらに、各動画について自動的にポスターフレームのサムネイル
を生成するので、画像のサムネイルの隣で壊れているように見えることはありません。"""),

        "sounds_and_themes": ("Sounds & Custom Themes", """\
どちらも、ComfyUI 接続と同じ Settings ページ（サイドバー）に、それぞれ専用の
カードとして存在します。

**テーマ。** もともとの Dark/Light 切り替えに加えて、今では 3 番目の選択肢
Custom があります — 2 つのカラーピッカー（Base、Accent）と、Custom が派生
パレットの明るい側と暗い側のどちらに寄るべきかを決めるトグルです。アプリ内の
あらゆる役割（カード、ボーダー、両方のボタン状態、title bar）はこの 2 つの
色から導出され、ピッカーを動かすたびにライブに更新されます。コントラストが
安全なテキスト色が自動的に選ばれるので、意図的に扱いにくい組み合わせ（非常に
明るい base + 非常に明るい accent）を選んでも読みやすさは保たれます。Custom
テーマ用に背景画像をアップロードすることもでき、フィットモードの選択と
オプションの不透明度スライダーが付いています — カードやパネルはその上でも
自分自身の単色背景を保持するので、自動的な可読性保護はありません。低い
不透明度で賑やかな画像がどこかの隅を読みにくくしてしまうとしても、それは
意図的な設計であり、バグではありません。

**サウンド。** 独立して設定できる 3 つの通知音 — 「gen_ready」（生成が完了し、
プレビュー画像が見られる状態になった）、「image_saved」（今のところ
gen_ready と同時に発火しますが、将来分かれる可能性に備えて別設定として
残されています）、「entry_added」（History または Library に何かが保存
された）。それぞれデフォルトは None（無音）で、Default（短い内蔵チャイム音）
または自分でアップロードした好きな数のサウンドに設定できます。WAV のみ対応 —
圧縮音声の再生が全てのマシンで確実に動くとは保証できないため、ファイル選択
ダイアログには他の形式は表示すらされません。ドロップダウンの「+ Add
Sound…」の行からサウンドを追加します。削除は、開いたドロップダウン内で
名前の横に表示される小さな「✕」から行います — 事前に選択しておく必要は
ありません。各サウンドには専用の音量スライダーがあり、そのアクションが
None に設定されているときは無効になります。カスタムサウンドのファイルが
ディスクから失われた場合（PromptForge の外で移動または削除された場合）、
該当のアクションは次回アプリ起動時に静かに None にフォールバックし、どれが
変更されたかを知らせる一度きりの通知が表示されます — 生成時に無言で
失敗することは決してありません。"""),

        "performance": ("パフォーマンス (Windows)", """\
PromptForge はライブラリを何千もの小さなファイルとして保存します — 1 エントリにつき .txt、画像、任意で .meta.json が 1 つずつです。ファイルが初めて読み込まれるとき、Windows Defender がそれをスキャンします。再起動後の最初の Library 読み込みや大きなエクスポート/インポートが、2 回目以降より数秒遅くなるのはこのスキャンのためです。アプリ自体はエクスポート/インポート中もウィンドウを応答可能なまま保ちますが、データフォルダを除外するとファイルのオープンもさらに速くなります。

データフォルダを Windows Security の除外項目に追加する方法:

1. Windows Security → Virus & threat protection を開きます。
2. "Virus & threat protection settings" の下にある "Manage settings" をクリックします。
3. "Exclusions" までスクロールし、"Add or remove exclusions" をクリックします。
4. "Add an exclusion" をクリックして "Folder" を選び、prompt_forge_data
   フォルダ（PromptForge.exe の隣、またはライブラリを置いているフォルダ）を選択します。

これは実際のセキュリティ上のトレードオフです。除外したフォルダ内のファイルはスキャンされなくなります。自分で PromptForge を使って作ったフォルダだけを、その内容を理解したうえで除外してください。PromptForge 自体がウイルス対策ソフトの設定を変更することは決してありません。"""),
    },
}

for _lang in GUIDE_LANGUAGES:
    if _lang in ("en", "ru", "zh", "ja"):
        continue
    GUIDE_CONTENT[_lang] = {
        key: _guide_pending(_lang, title, body)
        for key, (title, body) in GUIDE_CONTENT["en"].items()
    }

# Section order for the guide's left-hand navigation list — GUIDE_CONTENT
# is keyed by language, but every language shares this same section order
# (a dict literal's insertion order isn't something to rely on after the
# placeholder-generation loop above runs, hence a separate explicit list).
GUIDE_SECTION_ORDER = [
    "quick_start", "library", "tools_category", "comfyui", "pipeline_modes",
    "lora_manager", "lora_models", "lm_studio", "queue", "history_gallery",
    "settings", "performance", "sounds_and_themes",
]


# ----------------------------------------------------------------------
# Session 92 (D83): paragraph reflow for the Guide dialog
# ----------------------------------------------------------------------
_GUIDE_NUMBERED_ITEM_RE = re.compile(r"^\d+[.)]\s")


def _is_cjk_char(ch: str) -> bool:
    """True for CJK ideographs, kana and full-width punctuation — the
    scripts that do not put a space between adjacent characters. Used by
    `reflow_paragraphs` to decide whether a wrapped line break becomes
    nothing (``"你好\\n世界" -> "你好世界"``) or a single space."""
    code = ord(ch)
    return (
        0x3000 <= code <= 0x30FF      # CJK punctuation, hiragana, katakana
        or 0x3400 <= code <= 0x4DBF   # CJK extension A
        or 0x4E00 <= code <= 0x9FFF   # CJK unified ideographs
        or 0xF900 <= code <= 0xFAFF   # compatibility ideographs
        or 0xFF00 <= code <= 0xFFEF   # full-width forms
    )


def _is_cjk_punctuation(ch: str) -> bool:
    """True for CJK/full-width punctuation (、。：；！？「」（）… and the
    full-width ASCII punctuation block). Such a character never takes an
    inserted space next to it, whichever script follows it — e.g.
    ``"、\\nrename" -> "、rename"``, ``"URL\\n（..." -> "URL（..."``."""
    code = ord(ch)
    return (
        0x3000 <= code <= 0x303F
        or 0x30FB == code
        or 0xFF01 <= code <= 0xFF0F
        or 0xFF1A <= code <= 0xFF20
        or 0xFF3B <= code <= 0xFF40
        or 0xFF5B <= code <= 0xFF65
    )


def _join_guide_fragments(fragments: list) -> str:
    if not fragments:
        return ""
    joined = fragments[0]
    for fragment in fragments[1:]:
        last = joined[-1]
        first = fragment[0]
        if ((_is_cjk_char(last) and _is_cjk_char(first))
                or _is_cjk_punctuation(last)
                or _is_cjk_punctuation(first)):
            joined += fragment
        else:
            joined += " " + fragment
    return joined


def reflow_paragraphs(text: str) -> str:
    """Unwrap hard-wrapped Guide paragraphs so the dialog's QPlainTextEdit
    can word-wrap them to its actual width (Session 92, D83).

    The source strings in this module are hard-wrapped at a fixed column
    width; on the real dialog font that made non-English bodies break
    mid-sentence into ragged short lines (the English text happened to
    match the width, but the same rule is applied to every language).

    Rules:
    - a blank line stays a paragraph separator;
    - a line starting with a numbered list marker (``1. ``, ``2) `` ...)
      starts a new list item, including the next line after another item;
    - every other non-empty line is a continuation and is joined back
      into the current paragraph: with no separator when both touching
      characters are CJK, otherwise with one space;
    - blank lines, item count and all non-whitespace characters are
      preserved, and the function is idempotent.
    """
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out = []
    fragments = []

    def flush():
        if fragments:
            out.append(_join_guide_fragments(fragments))
            fragments.clear()

    for line in lines:
        stripped = line.strip()
        if not stripped:
            flush()
            out.append("")
        elif _GUIDE_NUMBERED_ITEM_RE.match(stripped):
            flush()
            fragments.append(stripped)
        else:
            fragments.append(stripped)
    flush()
    return "\n".join(out)

