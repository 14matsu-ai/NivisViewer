from pathlib import Path
import pytest
from tests.test_sprint19 import _wait_until
from app.file_operation_queue import FileOperationQueue
from app.file_operation_plan import ConflictResolution
from app.file_operation_service import FileOperationKind as Kind, FileOperationRequest as Req, FileOperationService
from app.windows_recycle_bin import RecycleBinResult


@pytest.mark.parametrize('kind', [Kind.COPY, Kind.MOVE])
@pytest.mark.parametrize("reverse", [False, True])
def test_distinct_choices(tmp_path, qapp, kind, reverse):
    from app.file_conflict_dialog import ConflictResolutionDialog
    d = tmp_path / 'dest'
    d.mkdir()
    a, b, c = (tmp_path / 'a.jpg', tmp_path / 'b.jpg', tmp_path / 'c')
    for p in [a, b]:
        p.write_bytes(b'new')
        (d / p.name).write_bytes(b'keep')
    c.mkdir()
    (d / 'c').mkdir()
    queue = FileOperationQueue(service=FileOperationService())
    plans = []
    results = []
    queue.conflicts_required.connect(plans.append)
    queue.operation_completed.connect(results.append)
    try:
        order = (a, b, c)
        assert queue.enqueue(Req(1, kind, tuple(map(str, order)), str(d)))
        _wait_until(qapp, lambda: bool(plans))
        plan = plans[0]
        dlg = ConflictResolutionDialog(plan)
        dlg.resolved.connect(lambda oid, r, s: queue.resolve_conflicts(oid, r, apply_to_same_kind=s))
        assert len(plan.conflicts) == 3
        if reverse:
            dlg.same_kind_checkbox.setChecked(True)
            dlg.table.selectRow(0)
            dlg._apply(ConflictResolution.REPLACE)
            dlg.same_kind_checkbox.setChecked(False)
            dlg.table.selectRow(1)
            dlg._apply(ConflictResolution.SKIP)
        else:
            dlg.table.selectRow(1)
            dlg._apply(ConflictResolution.REPLACE)
        dlg.table.selectRow(2)
        dlg.same_kind_checkbox.setChecked(True)
        dlg._apply(ConflictResolution.SKIP)
        choices = [(Path(k.destination_path).name, dlg.resolutions[k.conflict_id].value) for k in plan.conflicts]
        replaced, skipped = (a, b) if reverse else (b, a)
        assert dict(choices) == {skipped.name: 'skip', replaced.name: 'replace', 'c': 'skip'}
        dlg.accept()
        _wait_until(qapp, lambda: bool(results))
        assert (d / skipped.name).read_bytes() == b'keep'
        assert (d / replaced.name).read_bytes() == b'new'
    finally:
        queue.close()


@pytest.mark.parametrize('kind', [Kind.COPY, Kind.MOVE])
def test_unconfirmed_dir(tmp_path, qapp, kind):
    d = tmp_path / 'dest'
    d.mkdir()
    a, b = (tmp_path / 'a.jpg', tmp_path / 'b')
    a.write_bytes(b'new')
    b.mkdir()
    (b / 'new.jpg').write_bytes(b'new')
    (d / a.name).write_bytes(b'old')
    queue = FileOperationQueue(service=FileOperationService())
    plans = []
    results = []
    queue.conflicts_required.connect(plans.append)
    queue.operation_completed.connect(results.append)
    try:
        assert queue.enqueue(Req(1, kind, (str(a), str(b)), str(d)))
        _wait_until(qapp, lambda: bool(plans))
        plan = plans[0]
        assert len(plan.conflicts) == 1
        (d / b.name).mkdir()
        untouched = d / b.name / 'unrelated.jpg'
        untouched.write_bytes(b'keep')
        assert queue.resolve_conflicts(plan.operation_id, {plan.conflicts[0].conflict_id: ConflictResolution.REPLACE})
        _wait_until(qapp, lambda: bool(results))
        assert untouched.exists()
    finally:
        queue.close()


@pytest.mark.parametrize('kind', [Kind.COPY, Kind.MOVE])
@pytest.mark.parametrize('case', ['added', 'replaced', 'new_folder', 'missing'])
def test_conflict(tmp_path, qapp, kind, case):
    d = tmp_path / 'dest'
    d.mkdir()
    a, b = (tmp_path / 'a.jpg', tmp_path / 'b.jpg')
    for p in [a, b]:
        p.write_bytes(b'new')
    (d / a.name).write_bytes(b'old')
    queue = FileOperationQueue(service=FileOperationService())
    plans = []
    results = []
    queue.conflicts_required.connect(plans.append)
    queue.operation_completed.connect(results.append)
    try:
        assert queue.enqueue(Req(1, kind, (str(a), str(b)), str(d)))
        _wait_until(qapp, lambda: bool(plans))
        plan = plans[0]
        assert len(plan.conflicts) == 1
        if case == 'new_folder':
            d.rename(tmp_path / 'before')
            d.mkdir()
        target = d / (b.name if case == 'added' else a.name)
        if target.exists():
            target.rename(tmp_path / 'before.jpg')
        if case != 'missing':
            target.write_bytes(b'other file')
        assert queue.resolve_conflicts(plan.operation_id, {plan.conflicts[0].conflict_id: ConflictResolution.REPLACE})
        _wait_until(qapp, lambda: bool(results))
        if case == 'missing':
            assert not target.exists()
            assert a.exists()
        else:
            assert target.read_bytes() == b'other file'
    finally:
        queue.close()


def test_undo(tmp_path):
    d = tmp_path / 'dest'
    d.mkdir()
    a, b = (tmp_path / 'a.jpg', tmp_path / 'b.jpg')
    for p in [a, b]:
        p.write_bytes(b'copy')
    target = d / a.name
    seen = []

    class Fake:

        def recycle(self, path):
            seen.append(Path(path).read_bytes())
            return RecycleBinResult(False)

    def progress(e):
        if target.exists() and (not (tmp_path / 'saved').exists()):
            target.rename(tmp_path / 'saved')
            target.write_bytes(b'other file')
    s = FileOperationService(Fake())
    result = s.execute(Req(1, Kind.COPY, (str(a), str(b)), str(d)), progress=progress)
    assert len(result.successes) == 2 and target.read_bytes() == b'other file'
    s.execute(Req(2, Kind.UNDO, undo_entries=result.undo_entries))
    assert b'other file' not in seen


@pytest.mark.parametrize("kind", [Kind.COPY, Kind.MOVE])
@pytest.mark.parametrize("late", [False, True])
def test_competitor_during_staging(tmp_path, qapp, monkeypatch, kind, late):
    import errno
    import os

    source = tmp_path / "page.jpg"
    source.write_bytes(b"original")
    directory = tmp_path / "dest"
    directory.mkdir()
    target = directory / source.name
    if not late:
        target.write_bytes(b"approved")
    service = FileOperationService()
    copy = service.file_copier.copy_to_staging

    def compete(*args, **kwargs):
        result = copy(*args, **kwargs)
        if not late:
            target.rename(tmp_path / "previous")
        target.write_bytes(b"competitor")
        return result

    monkeypatch.setattr(service.file_copier, "copy_to_staging", compete)
    if kind is Kind.MOVE:
        for method in ("rename", "replace"):
            def cross_volume(old, new, original=getattr(os, method)):
                if Path(old) == source:
                    raise OSError(errno.EXDEV, "cross volume")
                return original(old, new)
            monkeypatch.setattr(os, method, cross_volume)
    queue = FileOperationQueue(service=service)
    results = []
    queue.conflicts_required.connect(lambda plan: queue.resolve_conflicts(
        plan.operation_id, {plan.conflicts[0].conflict_id: ConflictResolution.REPLACE}))
    queue.operation_completed.connect(results.append)
    try:
        assert queue.enqueue(Req(1, kind, (str(source),), str(directory)))
        _wait_until(qapp, lambda: bool(results))
        assert target.read_bytes() == b"competitor"
        assert source.read_bytes() == b"original"
        assert not results[0].successes
    finally:
        queue.close()


@pytest.mark.parametrize("kind", [Kind.COPY, Kind.RENAME, Kind.MOVE])
def test_swap_immediately_after_publication(tmp_path, monkeypatch, kind):
    import os

    source = tmp_path / "page.jpg"
    source.write_bytes(b"original")
    directory = tmp_path / "dest"
    directory.mkdir()
    target = tmp_path / "new.jpg" if kind is Kind.RENAME else directory / source.name
    rename = os.rename

    def swap(old, new):
        rename(old, new)
        if Path(new) == target:
            rename(target, tmp_path / "original")
            target.write_bytes(b"other")

    monkeypatch.setattr(os, "rename", swap)
    result = FileOperationService().execute(
        Req(1, kind, (str(source),), str(directory), new_name="new.jpg"))
    assert target.read_bytes() == b"other"
    assert not result.undo_entries


def _resolve_transfer(qapp, service, kind, sources, destination, choose, before_accept=None):
    from app.file_conflict_dialog import ConflictResolutionDialog

    queue = FileOperationQueue(service=service)
    plans, results = [], []
    queue.conflicts_required.connect(plans.append)
    queue.operation_completed.connect(results.append)
    try:
        assert queue.enqueue(Req(1, kind, tuple(map(str, sources)), str(destination)))
        _wait_until(qapp, lambda: bool(plans))
        plan = plans[0]
        dialog = ConflictResolutionDialog(plan)
        dialog.resolved.connect(lambda oid, rows, same: queue.resolve_conflicts(
            oid, rows, apply_to_same_kind=same))
        expected = {}
        for index, conflict in enumerate(plan.conflicts):
            choice = choose(Path(conflict.source_path))
            dialog.table.selectRow(index)
            dialog._apply(choice)
            expected[conflict.conflict_id] = choice
        assert dialog.resolutions == expected
        if before_accept:
            before_accept()
        dialog.accept()
        _wait_until(qapp, lambda: bool(results))
        return results[0]
    finally:
        queue.close()


@pytest.mark.parametrize("kind", [Kind.COPY, Kind.MOVE])
@pytest.mark.parametrize("nested", [False, True])
@pytest.mark.parametrize("missing", [False, True])
@pytest.mark.parametrize("selected", [0, 1])
def test_same_destination_respects_source_row(tmp_path, qapp, kind, nested, missing, selected):
    dest = tmp_path / "dest"
    paths = [tmp_path / branch / "album" / "image.jpg" for branch in ("left", "right")]
    data = [b"left", b"right"]
    for path, content in zip(paths, data):
        path.parent.mkdir(parents=True)
        path.write_bytes(content)
    target = (dest / "album" if nested else dest) / "image.jpg"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"original")
    sources = [p.parent if nested else p for p in paths]

    def choose(path):
        if path in [p.parent for p in paths]:
            return ConflictResolution.MERGE
        return ConflictResolution.KEEP_BOTH if path == paths[selected] else ConflictResolution.SKIP

    _resolve_transfer(qapp, FileOperationService(), kind, sources, dest, choose,
                      target.unlink if missing else None)
    assert sorted(p.read_bytes() for p in dest.rglob("*.jpg")) == sorted(
        [data[selected]] + ([] if missing else [b"original"]))
    assert paths[1 - selected].read_bytes() == data[1 - selected]
    assert paths[selected].exists() == (kind is Kind.COPY)


@pytest.mark.parametrize("kind", [Kind.COPY, Kind.MOVE])
@pytest.mark.parametrize("nested", [False, True])
@pytest.mark.parametrize("change", ["swap", "edit", "staged"])
def test_replacement_requires_approved_source(tmp_path, qapp, monkeypatch, kind, nested, change):
    import errno
    import os

    dest = tmp_path / "dest"
    source = tmp_path / "album" / "page.jpg"
    target = (dest / "album" if nested else dest) / source.name
    source.parent.mkdir()
    source.write_bytes(b"old")
    target.parent.mkdir(parents=True)
    target.write_bytes(b"keep")
    service = FileOperationService()

    def change_source():
        if change == "swap":
            source.rename(tmp_path / "saved")
        source.write_bytes(b"unapproved")

    if change == "staged":
        original_replace = os.replace
        copy = service.file_copier.copy_to_staging

        def cross_volume(old, new):
            if Path(old) == source:
                raise OSError(errno.EXDEV, "cross volume")
            return original_replace(old, new)

        def staged(*args, **kwargs):
            result = copy(*args, **kwargs)
            change_source()
            return result

        monkeypatch.setattr(os, "replace", cross_volume)
        monkeypatch.setattr(service.file_copier, "copy_to_staging", staged)

    def choose(path):
        return ConflictResolution.REPLACE if path == source else ConflictResolution.MERGE

    result = _resolve_transfer(qapp, service, kind, [source.parent if nested else source],
                               dest, choose, None if change == "staged" else change_source)
    assert source.read_bytes() == b"unapproved"
    assert target.read_bytes() == b"keep"
    assert not result.successes and not result.undo_entries


def test_opened_copy_handle_must_match_approval(tmp_path, monkeypatch):
    from app import chunked_file_copier
    from app.file_operation_identity import FileIdentity

    original = tmp_path / "source"
    other = tmp_path / "other"
    staging = tmp_path / "staging"
    original.write_bytes(b"one")
    other.write_bytes(b"two")
    approved = FileIdentity.from_stat(original.lstat())
    monkeypatch.setattr(chunked_file_copier, "open",
                        lambda path, *args, **kw: open(other if Path(path) == original else path,
                                                       *args, **kw), raising=False)
    with pytest.raises(FileExistsError):
        chunked_file_copier.ChunkedFileCopier().copy_to_staging(
            original, staging, approved_source=approved)
    assert not staging.exists()


@pytest.mark.parametrize("swap", [False, True])
def test_unverifiable_shell_publication_disables_entire_undo(tmp_path, swap):
    from dataclasses import replace
    from tests.test_browser_shell_operations import _move_request

    dest = tmp_path / "dest"
    dest.mkdir()
    local, remote = tmp_path / "local.jpg", tmp_path / "remote.jpg"
    for path in (local, remote):
        path.write_bytes(b"original")
    request = _move_request([local, remote], dest)
    identities = dict(request.planned_sources)
    original = identities[str(remote)]

    class OtherDrive:
        device = original.device + 1
        inode = original.inode
        is_normal = True
        is_directory = False

        def still_at(self, path):
            return original.still_at(path)

    identities[str(remote)] = OtherDrive()
    request = replace(request, planned_sources=tuple(identities.items()))

    def shell(batch):
        for path in (local, remote):
            assert batch.before(str(path))
            target = dest / path.name
            path.rename(target)
            if path == remote and swap:
                target.rename(tmp_path / "saved")
                target.write_bytes(b"other")
            batch.after(str(path), str(target), 0)
        return False, None

    service = FileOperationService(shell_move=shell)
    result = service.execute(request)
    assert len(result.successes) == 2 and not result.undo_entries
    service.execute(Req(2, Kind.UNDO, undo_entries=result.undo_entries))
    assert (dest / remote.name).read_bytes() == (b"other" if swap else b"original")
    assert (dest / local.name).read_bytes() == b"original"


def test_handle_ctime_is_compared_only_with_handle_ctime(tmp_path, monkeypatch):
    import os
    from types import SimpleNamespace
    from app.chunked_file_copier import ChunkedFileCopier
    from app.file_operation_identity import FileIdentity

    source = tmp_path / "source.jpg"
    source.write_bytes(b"ok")
    approved = FileIdentity.from_stat(source.lstat())
    fstat = os.fstat
    times = iter([1, 1, 2, 3])

    def handle_info(fd):
        info = fstat(fd)
        if (info.st_dev, info.st_ino) != (approved.device, approved.inode):
            return info  # Output receipt is independent of the source clock.
        fields = {name: getattr(info, name) for name in dir(info) if name.startswith("st_")}
        fields["st_ctime_ns"] = next(times)
        return SimpleNamespace(**fields)

    monkeypatch.setattr(os, "fstat", handle_info)
    copier = ChunkedFileCopier()
    assert copier.copy_to_staging(source, tmp_path / "stable", approved_source=approved) == 2
    with pytest.raises(FileExistsError):
        copier.copy_to_staging(source, tmp_path / "changed", approved_source=approved)
