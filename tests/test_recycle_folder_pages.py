from dataclasses import replace
from pathlib import Path
from threading import Event
from zipfile import ZipFile

import pytest
from PIL import Image
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox

from app import image_source
from app.file_operation_service import FileOperationService
from tests.test_application_controller import finish_viewer_open
from tests.test_browser_file_operations import SelectiveMovingRecycleBin, select_paths
from tests.test_recycle_confirmation import _controller, _finish_controller_shutdown, _wait_until
from tests.test_sprint18_navigation_followup import _wait_for_applied_display, _wheel


def _assert_pages(viewer, paths, qapp):
    expected = tuple(map(str, paths))
    _wait_until(qapp, lambda: tuple(viewer.model.image_ids) == expected)
    finish_viewer_open(qapp, viewer)
    _wait_for_applied_display(viewer, qapp)
    assert tuple(viewer.book_session.source.list_images()) == expected
    _wait_until(qapp, lambda: viewer.page_list_model.rowCount() == len(expected))
    assert tuple(viewer.page_list_model.image_id_for_page(i) for i in range(len(expected))) == expected
    assert tuple(viewer.book_session.page_list_runtime.image_ids) == expected
    assert all(im.image_id in expected for im in viewer.viewer._images)


@pytest.mark.parametrize('opening, outcome', [
    ('browser', 'cancel'), ('browser', 'partial'), ('browser', 'success'),
    ('image', 'cancel'), ('folder', 'failure'), ('recursive', 'cancel'),
    ('spread', 'success'), ('browser', 'in_flight'),
    ('image', 'queued'), ('image', 'running'), ('browser', 'replace'),
    ('browser', 'failed_switch'), ('browser', 'partial_switch'),
    ('image', 'successful_switch'), ('browser', 'newer_switch'),
    ('browser', 'failed_refresh'),
])
def test_sibling_pages_exclude_recycle_targets(tmp_path, qapp, monkeypatch, opening, outcome):
    folder = tmp_path / 'books'
    folder.mkdir()
    pages = [folder / f'{index}.png' for index in range(5)]
    targets = [pages[1], pages[3]]
    if opening == 'recursive':
        child = folder / '1'
        child.mkdir()
        pages[1] = child / 'a.png'
        targets = [child, pages[3]]
    for index, path in enumerate(pages):
        Image.new('RGB', (80, 120), (index * 40, 0, 0)).save(path)
    failures = {'partial': {'3.png'}, 'partial_switch': {'3.png'},
                'failure': {'1.png', '3.png'}}.get(outcome, set())
    adapter = SelectiveMovingRecycleBin(tmp_path / 'bin', failures)
    controller, browser = _controller(tmp_path, qapp, FileOperationService(adapter), folder)
    controller.config.apply({'view_mode': 'spread' if opening == 'spread' else 'single',
                             'show_page_list': True, 'single_first_page': False,
                             'recursive_folder': opening == 'recursive',
                             'book_open_position': 'first_page'})
    monkeypatch.setattr(QMessageBox, 'question', lambda *_: QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(QMessageBox, 'warning', lambda *_: QMessageBox.StandardButton.Ok)
    lifecycle = None
    entered, release = Event(), Event()
    try:
        first = controller.open_path(pages[3])
        finish_viewer_open(qapp, first)
        select_paths(browser, targets)
        first.close()
        lifecycle = first._shutdown_lifecycle
        lifecycle.stop_timer()
        assert browser.move_selected_to_recycle_bin()
        _wait_until(qapp, lambda: browser._pending_recycle is not None)
        assert set(browser._pending_recycle.affected_paths) == set(map(str, targets))
        if outcome == 'partial_switch':
            # A second reservation on the surviving image outlasts the first.
            request = browser._pending_recycle.request
            remaining = tuple(row for row in request.planned_sources if row[0] == str(pages[3]))
            assert browser._recycle_paths.hold(replace(
                request, request_id=900, source_paths=(str(pages[3]),), planned_sources=remaining,
            ))
        reads = []
        read = image_source._read_image_file_bytes

        def record(path, *args, **kwargs):
            reads.append(Path(path))
            return read(path, *args, **kwargs)

        monkeypatch.setattr(image_source, '_read_image_file_bytes', record)
        if outcome in ('queued', 'running', 'replace'):
            queue = controller.file_operation_queue
            if outcome != 'running':
                monkeypatch.setattr(queue, '_execution_ready', release.is_set)
            else:
                recycle = adapter.recycle

                def pause_recycle(path):
                    entered.set()
                    assert release.wait(10)
                    return recycle(path)

                monkeypatch.setattr(adapter, 'recycle', pause_recycle)
            lifecycle.continue_close()
            lifecycle = None
            _wait_until(qapp, lambda: queue._gated_entry is not None or entered.is_set())
            assert browser._pending_recycle is None
        if outcome == 'in_flight':
            prepare = image_source.FolderImageSource.prepare_recycle_listing

            def pause(source, *args):
                result = prepare(source, *args)
                entered.set()
                assert release.wait(5)
                return result

            monkeypatch.setattr(image_source.FolderImageSource, 'prepare_recycle_listing', pause)
        order = pages
        if opening == 'browser':
            order = pages[::-1]
            items = tuple(browser.item_model.item_at(browser.item_model.index(
                browser.item_model.row_for_path(path), 0)) for path in order)
            monkeypatch.setattr(browser, '_visible_order_snapshot_items', lambda: items)
            browser.open_item(browser.item_model.index(browser.item_model.row_for_path(order[0]), 0))
            viewer = controller.get_active_viewer()
        else:
            viewer = controller.open_path(folder if opening in ('folder', 'recursive') else pages[0])
        if outcome == 'in_flight':
            _wait_until(qapp, entered.is_set)
            published = []
            viewer.book_session.book_opened.connect(lambda _: published.append(tuple(viewer.model.image_ids)))
            browser.cancel_file_operation()
            release.set()
            _assert_pages(viewer, order, qapp)
            assert published == [tuple(map(str, order))]
            return
        _assert_pages(viewer, order[::2], qapp)
        if opening == 'spread':
            _wait_until(qapp, lambda: len(viewer.viewer._images) == 2)
        else:
            _wheel(viewer.viewer, angle_y=-120)
            _wait_for_applied_display(viewer, qapp)
            assert Path(viewer.viewer._images[0].image_id) == pages[2]
        focused = viewer.model.image_id_at(viewer.model.focused_index)
        QTest.qWait(100)
        assert reads and not set(reads).intersection([pages[1], pages[3]])
        owners = (first,) if lifecycle is not None else ()
        assert controller.viewers_using_paths(tuple(map(str, targets))) == owners
        generation = viewer.book_session.generation
        if outcome.endswith('_switch') or outcome == 'failed_refresh':
            destination = tmp_path / 'next.zip'
            with ZipFile(destination, 'w') as archive:
                archive.write(pages[0], 'next.png')
            session = viewer.book_session
            opened, errors = [], []
            session.book_opened.connect(lambda book: opened.append(book.requested_path))
            session.async_open_failed.connect(errors.append)
            if outcome == 'partial_switch':
                factory = session._source_factory

                def delayed(path, **kwargs):
                    if path.name == 'missing.zip':
                        assert release.wait(10)
                    return factory(path, **kwargs)

                monkeypatch.setattr(session, '_source_factory', delayed)
            if outcome == 'newer_switch':
                session.async_open_failed.connect(lambda _: viewer.open_path(destination))
            assert viewer.open_path(destination if outcome == 'successful_switch'
                                    else tmp_path / 'missing.zip')
            # The worker cannot deliver its result until the GUI yields.
            if outcome == 'partial_switch':
                lifecycle.continue_close()
                lifecycle = None
                _wait_until(qapp, lambda: browser._pending_recycle is None)
                assert controller.file_operation_queue.wait_for_done(4000)
                release.set()
            else:
                browser.cancel_file_operation()
                lifecycle.continue_close()
                lifecycle = None
                assert not adapter.paths
            if outcome == 'failed_refresh':
                def unavailable(*args, **kwargs):
                    raise image_source.ImageSourceError('folder unavailable')

                monkeypatch.setattr(session, '_source_factory', unavailable)
                _wait_until(qapp, lambda: len(errors) >= 2)
                QTest.qWait(50)
                assert len(errors) == 2 and not opened and not session._open_workers
                return
            if outcome in ('successful_switch', 'newer_switch'):
                _wait_until(qapp, lambda: session.current_path == destination)
                finish_viewer_open(qapp, viewer)
                _wait_for_applied_display(viewer, qapp)
                assert opened == [destination]
                assert len(errors) == int(outcome == 'newer_switch')
                assert session.current_path == destination
                return
            _wait_until(qapp, lambda: session.generation > generation)
            assert len(errors) == 1 and opened == [order[0]]
            assert viewer._status_override_message == errors[0].message
            if outcome == 'partial_switch':
                assert not pages[1].exists() and pages[3].exists()
                _assert_pages(viewer, order[::2], qapp)
                assert pages[3] not in reads
                browser._recycle_paths.release(900)
                _assert_pages(viewer, [p for p in order if p.exists()], qapp)
                assert viewer.model.image_id_at(viewer.model.focused_index) == focused
                return
        if outcome == 'cancel':
            browser.cancel_file_operation()
        if outcome == 'replace':
            pages[1].rename(tmp_path / 'original.png')
            Image.new('RGB', (110, 160), 'green').save(pages[1])
        if lifecycle is not None:
            lifecycle.continue_close()
            lifecycle = None
        release.set()
        _wait_until(qapp, lambda: browser._pending_recycle is None)
        assert controller.file_operation_queue.wait_for_done(4000)
        _wait_until(qapp, lambda: viewer.book_session.generation > generation)
        _assert_pages(viewer, [p for p in order if p.exists()], qapp)
        assert viewer.model.image_id_at(viewer.model.focused_index) == focused
        if opening == 'browser':
            assert viewer.browser_navigation_snapshot.image_paths == tuple(viewer.model.image_ids)
        if outcome in ('cancel', 'failed_switch'):
            assert not adapter.paths
            _wait_until(qapp, lambda: order[3] in reads)
            _wheel(viewer.viewer, angle_y=-120)
            _wait_for_applied_display(viewer, qapp)
            assert Path(viewer.viewer._images[0].image_id) == order[3]
        elif outcome == 'replace':
            assert adapter.paths == [str(pages[3])]
            assert len(queue.history[-1].failures) == 1
            with Image.open(pages[1]) as replacement:
                assert replacement.size == (110, 160)
        else:
            assert sorted(adapter.paths) == sorted(map(str, targets))
            assert {p.name for p in targets if p.exists()} == failures
    finally:
        release.set()
        if browser._pending_recycle is not None:
            browser.cancel_file_operation()
        if lifecycle is not None:
            lifecycle.continue_close()
        _finish_controller_shutdown(controller, qapp)
