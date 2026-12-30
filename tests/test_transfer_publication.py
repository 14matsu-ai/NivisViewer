"""Publication races on temporary files, with cross-volume moves simulated."""

import errno
import os
from pathlib import Path
from threading import Event

import pytest

from app.file_operation_plan import ConflictResolution as Choice
from app.file_operation_service import (
    FileCollisionPolicy, FileOperationKind as Kind, FileOperationRequest, FileOperationService,
)
from tests.test_review1330_transfer import _resolve_transfer


@pytest.mark.parametrize("kind", [Kind.COPY, Kind.MOVE])
@pytest.mark.parametrize("reverse", [False, True])
def test_three_rows_one_destination(tmp_path, qapp, kind, reverse):
    sources = [tmp_path / name / "page.jpg" for name in ("a", "b", "c")]
    for path in sources:
        path.parent.mkdir()
        path.write_bytes(path.parent.name.encode())
    dest = tmp_path / "dest"
    dest.mkdir()
    (dest / "page.jpg").write_bytes(b"original")
    choices = dict(zip(sources, (Choice.REPLACE, Choice.KEEP_BOTH, Choice.SKIP)))
    result = _resolve_transfer(qapp, FileOperationService(), kind,
                               sources[::-1] if reverse else sources, dest, choices.get)
    assert len(result.successes) == 2
    assert sorted(path.read_bytes() for path in dest.iterdir()) == [b"a", b"b"]
    assert (dest / "page.jpg").read_bytes() == b"a"
    assert sources[2].read_bytes() == b"c"


def _redirect_volume(monkeypatch, source, on_publish):
    def wrap(fn):
        def operation(old, new):
            if Path(old) == source:
                raise OSError(errno.EXDEV, "cross volume")
            result = fn(old, new)
            on_publish(Path(new))
            return result
        return operation

    for name in ("rename", "replace"):
        monkeypatch.setattr(os, name, wrap(getattr(os, name)))


@pytest.mark.parametrize("kind,when", [
    (Kind.COPY, "publish"), (Kind.MOVE, "publish"), (Kind.MOVE, "source_check"),
])
@pytest.mark.parametrize("choice", [Choice.REPLACE, Choice.KEEP_BOTH])
@pytest.mark.parametrize("merge", [False, True])
@pytest.mark.parametrize("change", ["swap", "missing"])
def test_changed_publication_keeps_source(tmp_path, qapp, monkeypatch, kind, when, choice, merge, change):
    source = tmp_path / "album" / "image.jpg"
    source.parent.mkdir()
    source.write_bytes(b"original")
    dest = tmp_path / "output"
    directory = dest / "album" if merge else dest
    directory.mkdir(parents=True)
    (directory / source.name).write_bytes(b"keep")
    other = tmp_path / "other"
    other.write_bytes(b"original")  # Same bytes, timestamp and size, different ID.
    published = []
    replace = os.replace

    def compete(path):
        assert path.read_bytes() == b"original"
        info = path.stat()
        if change == "swap":
            os.utime(other, ns=(info.st_atime_ns, info.st_mtime_ns))
            replace(other, path)
        else:
            path.unlink()

    def publish(path):
        published.append(path)
        if when == "publish":
            compete(path)

    _redirect_volume(monkeypatch, source, publish)
    capture = FileOperationService._capture_source_receipt

    def recheck(cls, path):
        receipt = capture(path)
        if published and when == "source_check":
            compete(published[0])
        return receipt

    monkeypatch.setattr(FileOperationService, "_capture_source_receipt", classmethod(recheck))
    result = _resolve_transfer(qapp, FileOperationService(), kind,
                               [source.parent if merge else source], dest,
                               lambda p: Choice.MERGE if p == source.parent else choice)
    assert len(published) == 1
    assert not result.successes and not result.undo_entries
    assert not result.items[0].destination_published
    leaf, = result.effective_items
    assert not leaf.success and not leaf.destination_published and not leaf.source_removed
    assert leaf.source_exists_after and leaf.error_message
    assert source.read_bytes() == b"original"
    if change == "swap":
        assert published[0].read_bytes() == b"original"
    else:
        assert not published[0].exists()
    if choice == Choice.KEEP_BOTH:
        assert (directory / source.name).read_bytes() == b"keep"


@pytest.mark.parametrize("when", ["publish", "source_check"])
@pytest.mark.parametrize("replace_tree", [False, True])
def test_changed_child_preserves_whole_source_tree(tmp_path, monkeypatch, when, replace_tree):
    source = tmp_path / "album"
    dest = tmp_path / "output"
    dest.mkdir()
    child = Path("sub") / "a.jpg"
    (source / child).parent.mkdir(parents=True)
    (source / child).write_bytes(b"a")
    (source / "z.jpg").write_bytes(b"z")
    target = dest / source.name
    if replace_tree:
        target.mkdir()
        (target / "old").write_bytes(b"old")
    other = tmp_path / "other"
    other.write_bytes(b"other")
    original_replace = os.replace

    def compete():
        original_replace(other, target / child)

    def publish(path):
        if path == target and when == "publish":
            compete()

    _redirect_volume(monkeypatch, source, publish)
    capture = FileOperationService._capture_source_receipt

    def recheck(cls, path):
        receipt = capture(path)
        if when == "source_check" and (target / child).exists():
            compete()
        return receipt

    monkeypatch.setattr(FileOperationService, "_capture_source_receipt", classmethod(recheck))
    result = FileOperationService().move(
        [source], dest, collision_policy=FileCollisionPolicy.REPLACE if replace_tree else FileCollisionPolicy.SKIP)
    assert not result.successes and not result.undo_entries
    assert (target / child).read_bytes() == b"other"
    assert (source / child).read_bytes() == b"a"
    assert (source / "z.jpg").read_bytes() == b"z"
    if when == "publish" and replace_tree:
        backup, = result.items[0].artifact_paths
        assert (Path(backup) / "old").read_bytes() == b"old"


def test_cancel_without_receipt_never_deletes_unverified_destination(tmp_path, monkeypatch):
    source = tmp_path / "page.jpg"
    source.write_bytes(b"source")
    dest = tmp_path / "dest"
    dest.mkdir()
    cancelled = Event()
    service = FileOperationService()
    _redirect_volume(monkeypatch, source, lambda path: None)

    def unverified_copy(_source, target, token):
        Path(target).write_bytes(b"other")
        token.set()

    monkeypatch.setattr(service, "_copy_atomic", unverified_copy)
    result = service.move([source], dest, cancelled=cancelled)
    assert result.cancelled and not result.successes and not result.undo_entries
    assert source.read_bytes() == b"source"
    assert (dest / source.name).read_bytes() == b"other"


@pytest.mark.parametrize("kind", [Kind.COPY, Kind.MOVE])
def test_destination_identity_unavailable(tmp_path, monkeypatch, kind):
    from app import file_operation_service as operations

    source = tmp_path / "page.jpg"
    source.write_bytes(b"source")
    dest = tmp_path / "dest"
    dest.mkdir()
    target = dest / source.name
    _redirect_volume(monkeypatch, source, lambda path: None)
    stamp = operations.publication_stamp
    monkeypatch.setattr(operations, "publication_stamp",
                        lambda path: None if Path(path) == target else stamp(path))
    result = FileOperationService().execute(FileOperationRequest(1, kind, (str(source),), str(dest)))
    assert not result.successes and not result.undo_entries
    assert not result.items[0].destination_published
    assert source.read_bytes() == target.read_bytes() == b"source"


@pytest.mark.parametrize("directory", [False, True])
def test_verified_cross_volume_output_supports_undo(tmp_path, monkeypatch, directory):
    source = tmp_path / "item"
    if directory:
        source.mkdir()
    payload = source / "page.jpg" if directory else source
    payload.write_bytes(b"source")
    dest = tmp_path / "dest"
    dest.mkdir()
    _redirect_volume(monkeypatch, source, lambda path: None)
    service = FileOperationService()
    result = service.move([source], dest)
    assert len(result.successes) == len(result.undo_entries) == 1
    assert not source.exists()
    restored = service.execute(FileOperationRequest(2, Kind.UNDO, undo_entries=result.undo_entries))
    assert len(restored.successes) == 1
    assert payload.read_bytes() == b"source"
    assert not list(dest.iterdir())


@pytest.mark.parametrize("kind", [Kind.COPY, Kind.MOVE])
@pytest.mark.parametrize("nested", [False, True])
@pytest.mark.parametrize("change", ["swap", "remove", "cancel_swap", "none"])
def test_staging_remembers_earlier_child(tmp_path, monkeypatch, kind, nested, change):
    source = tmp_path / "album"
    folder = source / "sub" / "pages" if nested else source
    folder.mkdir(parents=True)
    dest = tmp_path / "dest"
    dest.mkdir()
    for index in range(4):
        (folder / f"{index}.jpg").write_bytes(b"original")
    competitor = tmp_path / "other"
    competitor.write_bytes(b"outsider")
    service = FileOperationService()
    staged = []
    copy = service.file_copier.copy_to_staging
    swap = os.replace
    token = Event()

    def intercept(old, new, **kwargs):
        if len(staged) == 1:
            first = staged[0]
            if change == "remove":
                first.unlink()
            elif change in ("swap", "cancel_swap"):
                info = first.stat()
                os.utime(competitor, ns=(info.st_atime_ns, info.st_mtime_ns))
                swap(competitor, first)
                if change == "cancel_swap":
                    token.set()
        staged.append(Path(new))
        return copy(old, new, **kwargs)

    _redirect_volume(monkeypatch, source, lambda path: None)
    monkeypatch.setattr(service.file_copier, "copy_to_staging", intercept)
    result = service.execute(FileOperationRequest(1, kind, (str(source),), str(dest)), cancelled=token)
    target = dest / folder.relative_to(tmp_path) / staged[0].name
    if change == "none":
        assert result.successes and target.read_bytes() == b"original"
        assert source.exists() == (kind == Kind.COPY)
        return
    assert not result.successes and not result.undo_entries
    assert not result.items[0].destination_published
    assert all((folder / f"{i}.jpg").read_bytes() == b"original" for i in range(4))
    if change == "cancel_swap":
        assert result.cancelled
        assert staged[0].read_bytes() == b"outsider"
        assert result.items[0].artifact_paths
    elif change == "swap":
        assert target.read_bytes() == b"outsider"
    else:
        assert not target.exists()


@pytest.mark.parametrize("kind", [Kind.COPY, Kind.MOVE])
def test_swap_before_copier_returns_rejects_unowned_output(tmp_path, monkeypatch, kind):
    source = tmp_path / "album"
    source.mkdir()
    (source / "page.jpg").write_bytes(b"original")
    dest = tmp_path / "dest"
    dest.mkdir()
    competitor = tmp_path / "other"
    competitor.write_bytes(b"outsider")
    service = FileOperationService()
    copy = service.file_copier.copy_to_staging
    swap = os.replace
    staged = []

    def intercept(old, new, **kwargs):
        count = copy(old, new, **kwargs)
        swap(competitor, new)
        staged.append(Path(new))
        return count

    _redirect_volume(monkeypatch, source, lambda path: None)
    monkeypatch.setattr(service.file_copier, "copy_to_staging", intercept)
    result = service.execute(FileOperationRequest(1, kind, (str(source),), str(dest)))
    assert not result.successes and not result.undo_entries
    assert not (dest / source.name).exists()
    assert staged[0].read_bytes() == b"outsider"
    assert (source / "page.jpg").read_bytes() == b"original"


def test_name_checks_without_post_copy_attribute_walk(tmp_path, monkeypatch):
    source = tmp_path / "album"
    (source / "nested").mkdir(parents=True)
    for index in range(10):
        (source / "nested" / f"{index}.jpg").write_bytes(b"page")
    dest = tmp_path / "dest"
    dest.mkdir()
    scans = []
    names = []
    listdir = os.listdir
    scandir = os.scandir

    def count_names(path):
        if dest in Path(path).parents:
            names.append(Path(path))
        return listdir(path)

    monkeypatch.setattr(os, "listdir", count_names)

    def counted(path):
        if not isinstance(path, int) and dest in Path(path).parents:
            scans.append(path)
        return scandir(path)

    monkeypatch.setattr(os, "scandir", counted)
    result = FileOperationService().copy([source], dest)
    assert result.successes
    # Names only before and after publication. Undo checks emptiness.
    assert len(names) == 4
    assert names[1] == names[0] / "nested"
    assert names[2:] == [dest / source.name, dest / source.name / "nested"]
    assert list(map(Path, scans)) == [dest / source.name]


@pytest.mark.parametrize("kind", [Kind.COPY, Kind.MOVE])
def test_unavailable_output_handle_identity_blocks_publication(tmp_path, monkeypatch, kind):
    source = tmp_path / "album"
    source.mkdir()
    (source / "page.jpg").write_bytes(b"original")
    dest = tmp_path / "dest"
    dest.mkdir()
    _redirect_volume(monkeypatch, source, lambda path: None)

    def unavailable(fd):
        raise OSError(errno.EIO, "no handle identity")

    with monkeypatch.context() as patch:
        patch.setattr(os, "fstat", unavailable)
        result = FileOperationService().execute(FileOperationRequest(1, kind, (str(source),), str(dest)))
    assert not result.successes and not result.undo_entries
    assert not result.items[0].destination_published
    assert (source / "page.jpg").read_bytes() == b"original"
    assert not (dest / source.name).exists()
