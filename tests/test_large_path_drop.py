import json

import pytest
from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent

from app import drag_drop
from app.browser_model import BrowserItem, BrowserItemKind
from app.browser_window import BrowserWindow
from app.config_manager import ConfigManager
from app.metadata_store import MetadataStore
from tests.test_critical_file_operation_repair import _artifact_name


@pytest.mark.parametrize("count", [256, 257, 600, 1051])
@pytest.mark.parametrize("kind", ["urls", "internal", "mixed"])
def test_large_drop_preserves_order_and_valid_tail(tmp_path, count, kind, qapp):
    paths = tuple(str(tmp_path / f"画像{i}.png") for i in range(count))
    sent = drag_drop.build_path_mime_data(paths)
    assert len(sent.urls()) == count
    assert json.loads(bytes(sent.data(drag_drop.NIVIS_PATHS_MIME)))["paths"] == list(paths)
    mime = QMimeData()
    noise = [paths[0], "relative.png", str(tmp_path / _artifact_name())]
    if kind != "urls":
        entries = [*noise, None, paths[0] + chr(0), *paths[:count//2 if kind == "mixed" else count]]
        mime.setData(drag_drop.NIVIS_PATHS_MIME, json.dumps({"version": 1, "paths": entries}).encode())
    if kind != "internal":
        mime.setUrls([QUrl("https://example.invalid"), *map(QUrl.fromLocalFile, noise), *sent.urls()])
    assert drag_drop.paths_from_mime_data(mime) == paths
    assert drag_drop.viewer_drop_paths(mime) == paths


@pytest.mark.parametrize("receiver", ["list_view", "folder_tree", "favorite_view", "history_view"])
def test_drop_to_browser_routes_all_paths_once(tmp_path, qapp, monkeypatch, receiver):
    config = ConfigManager(tmp_path / "config.json")
    config.load()
    config.apply({"favorite_drop_confirm_move": False, "favorite_drop_default_operation": "move"})
    store = MetadataStore(tmp_path / "metadata.sqlite3")
    target = tmp_path / "target"
    target.mkdir()
    store.add_folder_bookmark(str(target))
    window = BrowserWindow(config_manager=config, metadata_store=store, restore_initial_location=False)
    calls = []
    try:
        window.sidebar_drop_disable_file_operations = False
        window.sidebar_drop_folders_to_favorites = receiver == "history_view"
        window.history_view.set_folder_drop_enabled(True)
        window.item_model.set_items([BrowserItem("target", target, BrowserItemKind.FOLDER, None)])
        view = getattr(window, receiver)
        index = (window.folder_bookmark_model if receiver == "favorite_view" else window.item_model).index(0)
        monkeypatch.setattr(view, "indexAt", lambda _pos: index)
        monkeypatch.setattr(window.file_system_model, "filePath", lambda _index: str(target))
        monkeypatch.setattr(window, "_start_file_operation",
                            lambda op, **kw: calls.append((op.value, kw["sources"])) or True)
        monkeypatch.setattr(window, "_probe_dropped_folders",
                            lambda paths, callback: calls.append(("probe", paths)))
        paths = tuple(str(tmp_path / f"項目{i}") for i in range(1051))
        mime = drag_drop.build_path_mime_data(paths)
        if receiver != "list_view":
            mime.removeFormat(drag_drop.NIVIS_PATHS_MIME)
        actions = Qt.DropAction.CopyAction | Qt.DropAction.MoveAction
        mods = Qt.KeyboardModifier.ControlModifier if receiver != "favorite_view" else Qt.KeyboardModifier.NoModifier
        args = actions, mime, Qt.MouseButton.LeftButton, mods
        conversions = []
        original = drag_drop.normalize_local_paths
        monkeypatch.setattr(drag_drop, "normalize_local_paths",
                            lambda values: conversions.append(True) or original(values))
        enter = QDragEnterEvent(QPoint(1, 1), *args)
        view.dragEnterEvent(enter)
        assert enter.isAccepted()
        for _ in range(12):
            view.dragMoveEvent(QDragMoveEvent(QPoint(1, 1), *args))
        assert len(conversions) == 1
        drop = QDropEvent(QPointF(1, 1), *args)
        if receiver == "list_view":
            monkeypatch.setattr(drop, "source", lambda: view)
        view.dropEvent(drop)
        assert drop.isAccepted()
        expected = {"favorite_view": "move", "history_view": "probe"}.get(receiver, "copy")
        assert calls == [(expected, paths)]
    finally:
        window.close()
        qapp.processEvents()
        store.close()


def test_drop_revalidates_payload_after_hover(tmp_path, qapp):
    from app.sidebar_history_view import SidebarHistoryView

    view = SidebarHistoryView()
    view.set_folder_drop_enabled(True)
    received = []
    view.paths_dropped.connect(lambda paths, *_: received.append(paths))
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(tmp_path / "before"))])
    args = (Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    view.dragEnterEvent(QDragEnterEvent(QPoint(), *args))
    mime.setUrls([QUrl.fromLocalFile(str(tmp_path / "after"))])
    view.dropEvent(QDropEvent(QPointF(), *args))
    assert received == [(str(tmp_path / "after"),)]
    view.close()
