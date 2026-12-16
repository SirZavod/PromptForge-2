"""Session 91 tests: Library load fixes from the S89 reconnaissance.

  * D76 — a name that cannot be a variation (`__V` not in it) costs no
    sidecar read; real variations still nest.
  * D77 — search is debounced: several quick keystrokes trigger one list
    rebuild, after the pause.
  * D78 — `load_library_meta` is memoised inside `library_meta_cache()`
    (one rebuild pass reads each sidecar at most once), callers get
    independent copies, and writes invalidate the cached entry.

Run headless:
    QT_QPA_PLATFORM=offscreen python -m pytest tests/test_library_load_fixes_session91.py -q
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import tempfile
import time

import pytest
from PyQt6.QtWidgets import QApplication

import backend.file_manager as fm
from backend.constants import CATEGORIES, THEMES
from ui.tabs.library_tab import LibraryTab


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication(sys.argv)


def _touch(data_dir, cat, name, content="tags"):
    with open(os.path.join(data_dir, cat, f"{name}.txt"), "w", encoding="utf-8") as f:
        f.write(content)


@pytest.fixture()
def data_dir():
    with tempfile.TemporaryDirectory() as d:
        fm.init_folders(d, CATEGORIES)
        yield d


@pytest.fixture()
def tab(qapp, data_dir):
    return LibraryTab(data_dir, THEMES["dark"], {},
                      os.path.join(data_dir, "_settings.json"))


# ------------------------------------------------------------------
# D76 — variation gate
# ------------------------------------------------------------------
def test_non_variation_name_never_reads_its_sidecar(data_dir):
    _touch(data_dir, "characters", "Alice")
    fm.save_library_meta(data_dir, "characters", "Alice", source_url="http://x")
    _touch(data_dir, "characters", "Bob")
    fm.save_library_meta(data_dir, "characters", "Bob", lora="L")

    reads = []
    real_raw = fm._load_library_meta_raw

    def spy(d, c, n):
        reads.append((c, n))
        return real_raw(d, c, n)

    fm._load_library_meta_raw = spy
    try:
        assert fm.variation_parent(data_dir, "Alice") is None
        assert fm.variation_parent(data_dir, "Bob") is None
        assert fm.get_character_parent_list(data_dir) == ["Alice", "Bob"]
    finally:
        fm._load_library_meta_raw = real_raw
    assert reads == [], "names without __V must not open a sidecar"


def test_manual_variation_of_without_sep_is_ignored(data_dir):
    """D76 accepted edge: a hand-edited sidecar linking a differently
    named entry to a parent no longer nests it; a __V name still does."""
    _touch(data_dir, "characters", "Alice")
    _touch(data_dir, "characters", "Weird")
    fm.save_library_meta(data_dir, "characters", "Weird", variation_of="Alice")
    _touch(data_dir, "characters", "Alice__V1")
    fm.save_library_meta(data_dir, "characters", "Alice__V1",
                         variation_of="Alice", variation_label="fox")

    assert fm.variation_parent(data_dir, "Weird") is None
    assert fm.variation_parent(data_dir, "Alice__V1") == "Alice"
    assert fm.get_character_parent_list(data_dir) == ["Alice", "Weird"]


def test_characters_refresh_opens_no_sidecar_when_no_variations(
        data_dir, tab, monkeypatch):
    for i in range(15):
        name = f"Char {i:02d}"
        _touch(data_dir, "characters", name)
        fm.save_library_meta(data_dir, "characters", name, source_url="http://x")

    reads = []
    real_raw = fm._load_library_meta_raw
    monkeypatch.setattr(
        fm, "_load_library_meta_raw",
        lambda d, c, n: (reads.append((c, n)), real_raw(d, c, n))[1])

    tab.switch_library_category("characters")
    reads.clear()
    tab.refresh_library_list()
    assert reads == []


def test_variations_nest_and_each_sidecar_is_read_once(
        data_dir, tab, monkeypatch):
    _touch(data_dir, "characters", "Alice")
    _touch(data_dir, "characters", "Bob")
    fm.create_character_variation(
        data_dir, "Alice", tab.folder_maps, tab.folders_file,
        tab.active_map, tab.active_file, label="fox")
    fm.create_character_variation(
        data_dir, "Alice", tab.folder_maps, tab.folders_file,
        tab.active_map, tab.active_file, label="wolf")

    reads = []
    real_raw = fm._load_library_meta_raw
    monkeypatch.setattr(
        fm, "_load_library_meta_raw",
        lambda d, c, n: (reads.append(n), real_raw(d, c, n))[1])

    tab.switch_library_category("characters")
    reads.clear()
    tab.refresh_library_list()

    parent_item = tab._find_entry_item("Alice")
    assert parent_item is not None
    assert parent_item.childCount() == 2
    # Only the two real variations have their sidecar opened, once each:
    # variation_parent and get_variation_label share the memoised read.
    assert sorted(reads) == ["Alice__V1", "Alice__V2"]


# ------------------------------------------------------------------
# D78 — per-pass metadata memoisation
# ------------------------------------------------------------------
def test_meta_cache_reads_once_and_returns_copies(data_dir):
    _touch(data_dir, "characters", "Alice")
    fm.save_library_meta(data_dir, "characters", "Alice",
                         source_url="http://x", lora="L", lora_strength=0.7,
                         variation_of="Someone", variation_label="fox")

    reads = []
    real_raw = fm._load_library_meta_raw
    fm._load_library_meta_raw = lambda d, c, n: (reads.append(n), real_raw(d, c, n))[1]
    try:
        with fm.library_meta_cache():
            a = fm.load_library_meta(data_dir, "characters", "Alice")
            b = fm.load_library_meta(data_dir, "characters", "Alice")
            assert a == b
            assert a["source_url"] == "http://x"
            assert a["loras"] == {}
            # Mutating a returned copy must not poison the cache.
            a["source_url"] = "http://changed"
            a["loras"]["x"] = {"lora": "y", "strength": 1.0}
            c = fm.load_library_meta(data_dir, "characters", "Alice")
            assert c["source_url"] == "http://x"
            assert c["loras"] == {}
        assert len(reads) == 1
    finally:
        fm._load_library_meta_raw = real_raw


def test_meta_cache_is_per_pass_and_invalidated_by_writes(data_dir):
    _touch(data_dir, "characters", "Alice")
    fm.save_library_meta(data_dir, "characters", "Alice", source_url="http://one")

    with fm.library_meta_cache():
        assert fm.load_library_meta(data_dir, "characters", "Alice")["source_url"] == "http://one"
        fm.update_library_meta(data_dir, "characters", "Alice",
                               source_url="http://two")
        assert fm.load_library_meta(data_dir, "characters", "Alice")["source_url"] == "http://two"

    # Outside the block the cache is gone: plain reads see the disk.
    fm.save_library_meta(data_dir, "characters", "Alice", source_url="http://three")
    assert fm.load_library_meta(data_dir, "characters", "Alice")["source_url"] == "http://three"


def test_meta_cache_nested_blocks_share_the_outer_pass(data_dir):
    _touch(data_dir, "characters", "Alice__V1")
    fm.save_library_meta(data_dir, "characters", "Alice__V1",
                         variation_of="Alice", variation_label="fox")
    _touch(data_dir, "characters", "Alice")

    reads = []
    real_raw = fm._load_library_meta_raw
    fm._load_library_meta_raw = lambda d, c, n: (reads.append(n), real_raw(d, c, n))[1]
    try:
        with fm.library_meta_cache():
            assert fm.variation_parent(data_dir, "Alice__V1") == "Alice"
            assert fm.get_variation_label(data_dir, "Alice__V1") == "fox"
        assert reads == ["Alice__V1"]
    finally:
        fm._load_library_meta_raw = real_raw


# ------------------------------------------------------------------
# D77 — search debounce
# ------------------------------------------------------------------
def test_typing_triggers_one_refresh_after_pause(data_dir, tab, monkeypatch):
    for name in ["apple pie", "apple tart", "banana split"]:
        _touch(data_dir, "styles", name, content=name)
    tab.switch_library_category("styles")

    builds = []
    real_rebuild = tab._rebuild_library_tree

    def spy():
        builds.append(tab.ent_search.text())
        real_rebuild()

    monkeypatch.setattr(tab, "_rebuild_library_tree", spy)

    tab.ent_search.setText("a")
    tab.ent_search.setText("ap")
    tab.ent_search.setText("app")
    assert builds == [], "keystrokes must not rebuild synchronously"
    assert tab._search_debounce.isActive()
    assert tab._search_debounce.interval() == 200

    tab.flush_pending_search()
    assert builds == ["app"]
    assert not tab._search_debounce.isActive()
    assert tab.lbl_lib_count.text() == "2 entries"


def test_debounce_timer_fires_on_its_own(data_dir, tab):
    _touch(data_dir, "styles", "apple pie", content="apple")
    _touch(data_dir, "styles", "banana split", content="banana")
    tab.switch_library_category("styles")

    tab.ent_search.setText("apple")
    deadline = time.time() + 3.0
    while tab._search_debounce.isActive() and time.time() < deadline:
        QApplication.processEvents()
        time.sleep(0.01)
    QApplication.processEvents()
    assert not tab._search_debounce.isActive()
    assert tab.lbl_lib_count.text() == "1 entry"


def test_flush_without_pending_search_does_nothing(tab, monkeypatch):
    built = []
    monkeypatch.setattr(tab, "_rebuild_library_tree", lambda: built.append(True))
    tab.flush_pending_search()
    assert built == []
