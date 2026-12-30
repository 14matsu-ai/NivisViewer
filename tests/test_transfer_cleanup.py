"""Temporary data only. Never invoke Shell or the real recycle bin."""
import os
from pathlib import Path
from threading import Event

import pytest

from app.chunked_file_copier import ChunkedFileCopier
from app.file_operation_artifact import FileOperationArtifactPolicy as Policy
from app.file_operation_service import (
    FileCollisionPolicy, FileOperationKind as Kind, FileOperationRequest, FileOperationService,
)
from tests.test_transfer_publication import _redirect_volume


@pytest.mark.parametrize("folder", [False, True])
@pytest.mark.parametrize("direct", [False, True])
def test_stolen_staging_name(tmp_path, monkeypatch, folder, direct):
    source = tmp_path / "page"
    source.write_bytes(b"original")
    dest = tmp_path / "dest"
    dest.mkdir()
    make = Policy.create_staging_path
    external = []

    def steal(*args):
        path = Path(make(*args))
        if folder:
            path.mkdir()
            path /= "external"
        path.write_bytes(b"outside")
        external.append(path)
        return str(path.parent if folder else path)

    monkeypatch.setattr(Policy, "create_staging_path", staticmethod(steal))
    if direct:
        with pytest.raises(OSError):
            ChunkedFileCopier().copy(source, dest / source.name)
    else:
        if folder:
            source.unlink()
            source.mkdir()
        result = FileOperationService().copy([source], dest)
        assert not result.successes and not result.undo_entries
    assert source.exists() and external[0].read_bytes() == b"outside"


@pytest.mark.parametrize("operation", ["copy", "move"])
@pytest.mark.parametrize("race", ["extra", "edit", "cancel", "io", "late", "parent", "publish", "next"])
def test_nested_cleanup(tmp_path, monkeypatch, operation, race):
    source = tmp_path / "album"
    nested = source / "sub"
    nested.mkdir(parents=True)
    for name in ("a", "b", "c"):
        (nested / name).write_bytes(b"original")
    dest = tmp_path / "dest"
    dest.mkdir()
    token = Event()
    service = FileOperationService()
    copy = service.file_copier.copy_to_staging
    external = []
    staged = []

    def inject(path):
        path.write_bytes(b"external")
        external.append(path)

    def intercept(old, new, **kwargs):
        path = Path(new)
        if race == "next" and len(staged) == 1:
            inject(path)
        count = copy(old, new, **kwargs)
        staged.append(path)
        if len(staged) == 1:
            if race == "parent":
                path.parent.rename(path.parent.with_name("moved"))
                path.parent.mkdir()
                inject(path)
            elif race == "edit":
                inject(path)
                os.utime(path, (1234567890, 1234567890))
            elif race in ("extra", "cancel", "io"):
                inject(path.with_name("outside"))
            if race == "io":
                raise OSError("failed")
            if race in ("edit", "cancel", "late", "parent"):
                token.set()
        return count

    def published(path):
        if race == "publish":
            inject(path / "sub" / "outside")

    unlink = os.unlink

    def add_during_cleanup(path, *args, **kwargs):
        if race == "late" and staged and Path(path) == staged[0]:
            inject(Path(path).with_name("outside"))
        return unlink(path, *args, **kwargs)

    _redirect_volume(monkeypatch, source, published)
    monkeypatch.setattr(os, "unlink", add_during_cleanup)
    monkeypatch.setattr(service.file_copier, "copy_to_staging", intercept)
    result = getattr(service, operation)([source], dest, cancelled=token)
    assert not result.successes and not result.undo_entries
    assert external and external[0].read_bytes() == b"external"
    assert all((nested / name).read_bytes() == b"original" for name in ("a", "b", "c"))
    if race != "publish":
        assert result.items[0].artifact_paths
        if race not in ("edit", "parent"):
            assert not staged[0].exists()


@pytest.mark.parametrize("cancel", [True, False])
def test_partial_output_cleanup(tmp_path, cancel):
    source = tmp_path / "page"
    source.write_bytes(b"p" * 200000)
    dest = tmp_path / "dest"
    dest.mkdir()
    token = Event()
    service = FileOperationService()
    service.file_copier.chunk_size = 4096
    calls = []

    def stop(progress):
        if progress.bytes_completed and not calls:
            calls.append(True)
            if cancel:
                token.set()
            else:
                raise OSError("interrupted")

    result = service.copy([source], dest, cancelled=token, progress=stop)
    assert calls and not result.successes and source.exists() and not list(dest.iterdir())


@pytest.mark.parametrize("race", ["backup", "restore", "occupied", "late"])
def test_directory_backup_race(tmp_path, monkeypatch, race):
    source = tmp_path / "album"
    source.mkdir()
    (source / "page").write_bytes(b"new")
    target = tmp_path / "dest" / source.name
    target.mkdir(parents=True)
    (target / "old").write_bytes(b"old")
    rename = os.rename
    unlink = os.unlink
    backups = []
    other = []

    def write(path):
        path.write_bytes(b"other")
        other.append(path)

    def compete(old, new):
        if Path(old) == target:
            backups.append(Path(new))
            if race == "occupied":
                write(Path(new))
            rename(old, new)
            if race == "backup":
                write(Path(new) / "extra")
        elif Path(new) == target and race == "restore":
            target.mkdir()
            write(target / "extra")
            raise PermissionError("publish failed")
        else:
            rename(old, new)

    def add(path, *args, **kwargs):
        if race == "late" and Path(path) == backups[0] / "old":
            write(backups[0] / "late")
        return unlink(path, *args, **kwargs)

    monkeypatch.setattr(os, "rename", compete)
    monkeypatch.setattr(os, "unlink", add)
    result = FileOperationService().move([source], target.parent, collision_policy=FileCollisionPolicy.REPLACE)
    assert not result.successes and not result.undo_entries
    assert (source / "page").read_bytes() == b"new"
    assert other and other[0].read_bytes() == b"other"
    if race != "occupied":
        assert str(backups[0]) in result.items[0].artifact_paths
    if race != "late":
        assert ((target if race == "occupied" else backups[0]) / "old").read_bytes() == b"old"


@pytest.mark.parametrize("operation", ["zip", "direct"])
def test_reused_temporary_name(tmp_path, monkeypatch, operation):
    source = tmp_path / "page"
    source.write_bytes(b"original")
    rename = os.rename
    reused = []

    def reuse(old, new):
        rename(old, new)
        reused.append(Path(old))
        Path(old).write_bytes(b"other")
        if operation == "direct":
            raise OSError("lost response")

    monkeypatch.setattr(os, "rename", reuse)
    if operation == "zip":
        result = FileOperationService().execute(FileOperationRequest(
            1, Kind.CREATE_ZIP, (str(source),), str(tmp_path), "pages.zip"))
        assert result.successes
    else:
        with pytest.raises(OSError):
            ChunkedFileCopier().copy(source, tmp_path / "target")
    assert reused and reused[0].read_bytes() == b"other"


@pytest.mark.parametrize("race", ["replacement", "metadata", "collision", "cancel"])
def test_move_undo_checks_return_directory(tmp_path, race):
    parent = tmp_path / "old"
    parent.mkdir()
    dest = tmp_path / "dest"
    dest.mkdir()
    paths = [parent / name for name in ("a", "b")]
    for path in paths:
        path.write_bytes(b"original")
    service = FileOperationService()
    move = service.move(paths, dest)
    assert len(move.undo_entries) == 2
    token = Event()
    if race == "replacement":
        parent.rename(tmp_path / "renamed")
        parent.mkdir()
    elif race == "metadata":
        os.utime(parent, (1234567890, 1234567890))
    elif race == "collision":
        paths[0].write_bytes(b"other")
    else:
        token.set()
    result = service.execute(FileOperationRequest(2, Kind.UNDO, undo_entries=move.undo_entries), cancelled=token)
    if race == "metadata":
        assert len(result.successes) == 2 and all(p.read_bytes() == b"original" for p in paths)
    elif race == "collision":
        assert len(result.successes) == 1 and paths[0].read_bytes() == b"other"
        assert (dest / "a").read_bytes() == b"original"
    else:
        assert not result.successes and not list(parent.iterdir())
        assert all((dest / p.name).read_bytes() == b"original" for p in paths)


@pytest.mark.skipif(os.name != "nt", reason="Windows output sharing")
def test_external_write_denied_while_copying(tmp_path):
    source = tmp_path / "image"
    source.write_bytes(b"p" * 200000)
    dest = tmp_path / "dest"
    dest.mkdir()
    checked = []

    def compete(delta):
        if not checked:
            staged, = dest.iterdir()
            with pytest.raises(PermissionError):
                staged.write_bytes(b"other")
            checked.append(True)

    ChunkedFileCopier(chunk_size=65536).copy(source, dest / "copy", progress=compete)
    assert checked and (dest / "copy").read_bytes() == source.read_bytes()


def test_parent_swapped_after_initial_undo_validation(tmp_path, monkeypatch):
    parent = tmp_path / "source"
    parent.mkdir()
    page = parent / "page"
    page.write_bytes(b"original")
    dest = tmp_path / "dest"
    dest.mkdir()
    service = FileOperationService()
    move = service.move([page], dest)
    execute = service._execute_request

    def swap(request, **kwargs):
        if request.operation == Kind.MOVE:
            parent.rename(tmp_path / "moved")
            parent.mkdir()
        return execute(request, **kwargs)

    monkeypatch.setattr(service, "_execute_request", swap)
    result = service.execute(FileOperationRequest(2, Kind.UNDO, undo_entries=move.undo_entries))
    assert not result.successes and not page.exists()
    assert (dest / page.name).read_bytes() == b"original"
