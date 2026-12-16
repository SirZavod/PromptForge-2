"""QThread workers for the Library export/import flow (Session 90).

Export and import used to run inline in the Library button slots, so the
GUI thread was blocked for the whole zip / copy / merge (10-15 s on a big
library) and Windows painted the window as "not responding" (the grey
ghost window the user reported). These workers move exactly the file I/O
off the GUI thread; the tab keeps ownership of the in-memory maps and of
every widget, and only reacts to the completion signals.

Signals are named apart from `QThread.finished` on purpose (the same
trap `workers/llm_worker.py` documents): `finished` stays reachable for
the tab's own cleanup, while `exported` / `imported` / `failed` carry the
result.

Expected failures are reported as `failed(str)`, never as a traceback:
the import merge is wrapped so an unexpected error cannot leave the
worker's thread ending with no signal (which would strand the progress
dialog).
"""
import os
import shutil
import uuid

from PyQt6.QtCore import QThread, pyqtSignal

from backend.file_manager import (
    LibraryExportImportError,
    export_library,
    extract_library_zip,
    merge_imported_library,
)


class LibraryExportWorker(QThread):
    """One `export_library()` call, off the main thread.

    `data_dir` is read-only here; `dest_path` is where the zip is
    written. Emits `exported(dest_path)` on success, `failed(message)`
    otherwise.
    """

    exported = pyqtSignal(str)
    failed = pyqtSignal(str)

    def __init__(self, data_dir, dest_path, parent=None):
        super().__init__(parent)
        self.data_dir = data_dir
        self.dest_path = dest_path

    def run(self):
        try:
            export_library(self.data_dir, self.dest_path)
        except LibraryExportImportError as exc:
            self.failed.emit(str(exc))
            return
        except Exception as exc:  # noqa: BLE001 - never a traceback in the UI
            self.failed.emit(str(exc))
            return
        self.exported.emit(self.dest_path)


class LibraryImportWorker(QThread):
    """`extract_library_zip()` + `merge_imported_library()`, off the main
    thread.

    The tab owns `folder_maps` / `active_map`; the merge mutates them in
    place and persists them (this worker is the only writer while the
    modal progress dialog is up, so there is no concurrent access). The
    tab re-reads / refreshes on the GUI thread when `imported` fires.

    Emits `imported((imported, skipped, report))` on success,
    `failed(message)` otherwise.
    """

    imported = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, data_dir, zip_path, categories, folder_maps,
                 folders_file, active_map, active_file, model_files,
                 parent=None):
        super().__init__(parent)
        self.data_dir = data_dir
        self.zip_path = zip_path
        self.categories = list(categories)
        self.folder_maps = folder_maps
        self.folders_file = folders_file
        self.active_map = active_map
        self.active_file = active_file
        self.model_files = model_files

    def run(self):
        tmp_dir = os.path.join(
            self.data_dir, f"_import_tmp_{uuid.uuid4().hex[:8]}")
        try:
            extract_library_zip(self.zip_path, tmp_dir)
        except LibraryExportImportError as exc:
            shutil.rmtree(tmp_dir, ignore_errors=True)
            self.failed.emit(str(exc))
            return
        except Exception as exc:  # noqa: BLE001
            shutil.rmtree(tmp_dir, ignore_errors=True)
            self.failed.emit(str(exc))
            return

        report = {}
        try:
            imported, skipped = merge_imported_library(
                self.data_dir, tmp_dir, self.categories, self.folder_maps,
                self.folders_file,
                active_map=self.active_map, active_file=self.active_file,
                report=report, model_files=self.model_files)
        except Exception as exc:  # noqa: BLE001 - report, never strand the UI
            self.failed.emit(str(exc))
            return
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

        self.imported.emit((imported, skipped, report))
