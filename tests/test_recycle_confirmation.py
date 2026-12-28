from concurrent.futures import Future
from io import BytesIO
from pathlib import Path
from threading import Event, current_thread
from zipfile import ZipFile

from PIL import Image
from PySide6.QtWidgets import QMessageBox
import pytest
from shiboken6 import isValid

from app import recycle_selection, windows_recycle_bin
from app.application_controller import ApplicationController, FileOperationCloseChoice
from app.config_manager import ConfigManager
from app.file_operation_queue import FileOperationQueue, FileOperationQueueState
from app.file_operation_service import FileOperationKind, FileOperationRequest, FileOperationService
from tests.test_application_controller import finish_viewer_open
from tests.test_browser_file_operations import (
    MovingRecycleBin, close_window, finish_operation, make_window,
    select_paths,
)
from tests.test_browser_shell_operations import _confirmed, _create
from tests.test_zip_raster_viewer_integration import _wait_until


def _replace_file(path):
    path.rename(path.with_suffix('.original'))
    path.write_text('different file at the same path', encoding='utf-8')


def _finish_controller_shutdown(controller, qapp):
    # Shutdown can return False while a queued completion or retired Viewer
    # still needs Qt events. Let those owners drain before the test gives up
    # the event loop; PDFium is stopped in a later shutdown phase.
    _wait_until(qapp, controller.shutdown, timeout_ms=5000)
    # The offscreen tests shut down the controller without exiting the shared
    # QApplication. Close its windows so they cannot intercept later input.
    controller._exit_evaluation_suspended += 1
    try:
        for window in (*controller.viewer_windows, controller.get_browser_window()):
            if window is not None and isValid(window):
                assert window.close()
    finally:
        controller._exit_evaluation_suspended -= 1
    qapp.processEvents()


def _controller(tmp_path, qapp, service, folder, *, viewer=False):
    config = ConfigManager(tmp_path / 'config.json')
    config.load()
    config.apply({'last_browser_path': str(folder), 'viewer_delete_mode': 'single'}, save=True)
    controller = ApplicationController(qapp, config_manager=config, file_operation_service=service)
    try:
        browser = controller.start(restore=False)
        browser_folder = folder
        if viewer:
            browser_folder = tmp_path / 'empty-browser'
            browser_folder.mkdir()
        assert browser.set_current_folder(browser_folder)
        assert browser.wait_for_scan()
        if not viewer:
            return controller, browser
        window = controller.create_viewer_window()
        opened = window.book_session.open_book(folder)
        assert window._finish_opened_book(opened, modal_on_empty=False)
        _wait_until(qapp, lambda: window.presentation_state.displayed is not None)
        runtime = window.book_session.viewer_runtime
        if runtime is not None:
            _wait_until(qapp, lambda: not runtime.has_unfinished_tasks())
        return controller, window
    except BaseException:
        _finish_controller_shutdown(controller, qapp)
        raise


@pytest.mark.parametrize('action', [
    'resume', 'replace', 'missing', 'cancel', 'browser_close', 'app_shutdown',
    'decline_close', 'live_viewer', 'failed_flush',
])
def test_recycle_after_viewer_release(tmp_path, qapp, monkeypatch, action):
    shelf = tmp_path / 'books'
    shelf.mkdir()
    archive = shelf / '開いた本.zip'
    other = shelf / 'other.txt'
    other.write_text('other')
    payload = BytesIO()
    Image.new('RGB', (48, 72), 'navy').save(payload, 'PNG')
    with ZipFile(archive, 'w') as output:
        for page in range(4):
            output.writestr(f'{page}.png', payload.getvalue())

    adapter = MovingRecycleBin(tmp_path / 'fake-bin')
    controller, browser = _controller(tmp_path, qapp, FileOperationService(adapter), shelf)
    queue = controller.file_operation_queue
    questions = []
    submitted = []
    queue.operation_preparing.connect(submitted.append)

    def answer(*args):
        questions.append(args[1])
        if action == 'decline_close' and len(questions) == 2:
            return QMessageBox.StandardButton.No
        return QMessageBox.StandardButton.Yes

    monkeypatch.setattr(QMessageBox, 'question', answer)
    monkeypatch.setattr(QMessageBox, 'warning', lambda *_: QMessageBox.StandardButton.Ok)
    barrier = Future()
    try:
        viewer = controller.open_path(archive)
        finish_viewer_open(qapp, viewer)
        runtime = viewer.book_session.viewer_runtime
        _wait_until(qapp, lambda: runtime.cached_unit_count and not runtime.has_unfinished_tasks())
        select_paths(browser, [archive])
        original = _confirmed((archive,))
        lifecycle = viewer._shutdown_lifecycle
        hidden = action not in ('live_viewer', 'decline_close')
        if hidden:
            viewer.close()
            lifecycle.stop_timer()
        if action in ('replace', 'missing', 'failed_flush'):
            monkeypatch.setattr(controller.pdfium_service, 'flush_async', lambda: barrier)
        assert browser.move_selected_to_recycle_bin()
        _wait_until(qapp, lambda: not browser._recycle_selection.pending)
        assert len(questions) == (1 if hidden else 2)
        if action == 'decline_close':
            assert not viewer._close_pending and browser._pending_recycle is None
            assert not submitted and archive.exists()
            return
        assert browser._pending_recycle.request.planned_sources == original
        assert browser.thumbnail_provider._held_for_recycle(archive)
        assert not browser.thumbnail_provider._held_for_recycle(other)
        assert not submitted and archive.exists()
        if action == 'resume':
            select_paths(browser, [other])
            assert not browser.move_selected_to_recycle_bin()
            browser._resume_pending_recycle()
            assert not submitted
        elif action == 'cancel':
            browser.cancel_operation_button.click()
        elif action == 'browser_close':
            browser.close()
        elif action == 'app_shutdown':
            controller.shutdown()
        if action in ('cancel', 'browser_close', 'app_shutdown'):
            assert browser._pending_recycle is None
            assert not browser.thumbnail_provider._held_for_recycle(archive)
            browser._resume_pending_recycle()
            lifecycle.continue_close()
            _wait_until(qapp, lambda: not controller.viewers_using_paths((str(archive),)))
            assert not submitted and archive.exists()
            return
        if hidden:
            lifecycle.continue_close()
        if action in ('replace', 'missing', 'failed_flush'):
            # Wait until Windows has released the ZIP, but keep the last
            # document-close barrier pending while changing its name.
            _wait_until(qapp, lambda: browser._pending_recycle.flush is barrier)
            assert controller.book_preparation.session is None
            assert not submitted
            if action == 'replace':
                _replace_file(archive)
            elif action == 'missing':
                archive.rename(shelf / 'moved.zip')
            barrier.set_result(action != 'failed_flush')
        _wait_until(qapp, lambda: browser._pending_recycle is None)
        browser._resume_pending_recycle()
        assert not controller.viewers_using_paths((str(archive),))
        if action == 'failed_flush':
            assert not browser.thumbnail_provider._held_for_recycle(archive)
            assert not submitted and archive.exists()
            return
        assert queue.wait_for_done(3000)
        assert not browser.thumbnail_provider._held_for_recycle(archive)
        assert len(submitted) == 1 and submitted[0].planned_sources == original
        assert other.exists() and len(questions) == (1 if hidden else 2)
        if action in ('replace', 'missing'):
            assert not adapter.paths and len(queue.history[-1].failures) == 1
            if action == 'replace':
                assert archive.read_text() == 'different file at the same path'
        else:
            assert adapter.paths == [str(archive)] and not archive.exists()
    finally:
        _finish_controller_shutdown(controller, qapp)


@pytest.mark.parametrize('case', ['cancel', 'folder', 'complete', 'reject', 'failure', 'queue_cancel'])
def test_recycle_blocks_reopen_until_release(tmp_path, qapp, monkeypatch, case):
    from app import book_session
    from app.single_instance import InstanceMessage

    shelf = tmp_path / 'books'
    shelf.mkdir()
    target = shelf / ('本' if case == 'folder' else '本.zip')
    archive = target
    if case == 'folder':
        archive = target / 'sub' / '本.zip'
        archive.parent.mkdir(parents=True)
    payload = BytesIO()
    Image.new('RGB', (48, 72), 'navy').save(payload, 'PNG')
    with ZipFile(archive, 'w') as book:
        book.writestr('1.png', payload.getvalue())
    other = shelf / '本.zip2.zip'
    other.write_bytes(archive.read_bytes())
    adapter = MovingRecycleBin(tmp_path / 'bin', fail=case == 'failure')
    controller, browser = _controller(tmp_path, qapp, FileOperationService(adapter), shelf)
    monkeypatch.setattr(QMessageBox, 'question', lambda *_: QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(QMessageBox, 'warning', lambda *_: QMessageBox.StandardButton.Ok)
    queue = controller.file_operation_queue
    ready = Event()
    lifecycle = None
    try:
        viewer = controller.open_path(archive)
        finish_viewer_open(qapp, viewer)
        if browser.current_path != shelf:
            assert browser.navigate_to(shelf)
            assert browser.wait_for_scan()
        select_paths(browser, [target])
        viewer.close()
        lifecycle = viewer._shutdown_lifecycle
        lifecycle.stop_timer()
        assert browser.move_selected_to_recycle_bin()
        _wait_until(qapp, lambda: browser._pending_recycle is not None)
        calls = []
        original = book_session._invoke_source_factory

        def record(factory, path, **kwargs):
            calls.append(path)
            return original(factory, path, **kwargs)

        monkeypatch.setattr(book_session, '_invoke_source_factory', record)
        index = browser.item_model.index(browser.item_model.row_for_path(target), 0)
        browser.open_item(index)
        assert 'ごみ箱への移動待ち' in browser.statusBar().currentMessage()
        browser.open_item(index, open_in_new_window=True)
        assert browser.current_path == shelf
        assert controller.open_path(archive, open_in_new_window=True) is None
        assert controller.open_path(str(archive).upper()) is None
        assert controller.handle_open_request(InstanceMessage(paths=(str(archive),), new_window=True))
        assert not controller.viewer_windows
        unrelated = controller.open_path(other, open_in_new_window=True)
        finish_viewer_open(qapp, unrelated)
        assert not unrelated.open_path(archive)
        assert controller._handle_viewer_open_request(str(archive), True, unrelated) is None
        assert not controller._open_path_in_viewer(unrelated, archive)
        assert unrelated.book_session.current_path == other
        assert archive not in calls and not adapter.paths

        if case in ('cancel', 'folder'):
            browser.cancel_operation_button.click()
            reopened = controller.open_path(archive, open_in_new_window=True)
            assert reopened is not None
            finish_viewer_open(qapp, reopened)
            assert reopened.book_session.current_path == archive
            lifecycle.continue_close()
            lifecycle = None
            reopened.close()
            _wait_until(qapp, lambda: not controller.viewers_using_paths((str(archive),)))
            browser._resume_pending_recycle()
            assert not adapter.paths and not queue.busy and archive.exists()
            return

        # Exercise reentry before enqueue, from operation_queued, and while
        # queued behind a different operation whose execution gate is closed.
        monkeypatch.setattr(queue, '_execution_ready', ready.is_set)
        blocker = tmp_path / 'unrelated.txt'
        blocker.write_text('file')
        assert queue.enqueue(FileOperationRequest(800, FileOperationKind.RENAME,
                             (str(blocker),), new_name='renamed.txt'))
        attempts = []
        execute = queue.execute

        def enqueue(request):
            attempts.append(controller.open_path(archive, open_in_new_window=True))
            return False if case == 'reject' else execute(request)

        monkeypatch.setattr(queue, 'execute', enqueue)
        queue.operation_queued.connect(lambda _: attempts.append(controller.open_path(archive)))
        lifecycle.continue_close()
        lifecycle = None
        _wait_until(qapp, lambda: browser._pending_recycle is None)
        if case == 'reject':
            assert attempts == [None]
        else:
            assert attempts == [None, None] and len(queue.queued_requests) == 1
            assert controller.open_path(archive) is None
            if case == 'queue_cancel':
                assert queue.cancel(queue.queued_requests[0].operation_id)
                assert not controller.file_operation_coordinator.recycle_paths.contains(archive)
        ready.set()
        assert queue.wait_for_done(5000)
        assert adapter.paths == ([] if case in ('reject', 'queue_cancel') else [str(archive)])
        if case == 'complete':
            assert not archive.exists()
            archive.write_bytes(other.read_bytes())
        reopened = controller.open_path(archive, open_in_new_window=True)
        assert reopened is not None
        finish_viewer_open(qapp, reopened)
        assert reopened.book_session.current_path == archive
    finally:
        ready.set()
        if lifecycle is not None:
            lifecycle.continue_close()
        _finish_controller_shutdown(controller, qapp)


@pytest.mark.parametrize('viewer', [False, True])
@pytest.mark.parametrize('stage', ['question', 'queue'])
def test_confirmed_identity_survives_dialog_and_delayed_queue(tmp_path, qapp, monkeypatch, viewer, stage):
    folder = tmp_path / 'books'
    folder.mkdir()
    source = folder / ('sample.png' if viewer else 'sample.txt')
    if viewer:
        Image.new('RGB', (24, 36), 'navy').save(source)
    else:
        source.write_text('original file', encoding='utf-8')
    target = tmp_path / 'fake-bin'
    adapter = MovingRecycleBin(target)
    controller, window = _controller(tmp_path, qapp, FileOperationService(adapter), folder, viewer=viewer)
    queue = controller.file_operation_queue
    ready = Event()
    monkeypatch.setattr(queue, '_execution_ready', ready.is_set)
    original = _confirmed((source,))
    captures = []
    capture = recycle_selection.capture_recycle_sources

    def record(paths, cancelled):
        sources = capture(paths, cancelled)
        captures.append(sources)
        return sources

    def confirm(*_args):
        assert captures == [original]
        if stage == 'question':
            _replace_file(source)
        return QMessageBox.StandardButton.Yes

    monkeypatch.setattr(recycle_selection, 'capture_recycle_sources', record)
    monkeypatch.setattr(QMessageBox, 'question', confirm)
    monkeypatch.setattr(QMessageBox, 'warning', lambda *_: QMessageBox.StandardButton.Ok)
    try:
        if viewer:
            assert window.delete_current_image_to_recycle_bin()
        else:
            select_paths(window, [source])
            assert window.move_selected_to_recycle_bin()
        _wait_until(qapp, lambda: queue.active_operation is not None and not window._recycle_selection.pending)
        assert queue.active_operation.planned_sources == original
        if stage == 'queue':
            _replace_file(source)
        ready.set()
        assert queue.wait_for_done(3000)
        outcome = queue.history[-1]
        assert len(outcome.failures) == 1 and not outcome.successes
        assert not adapter.paths and not list(target.iterdir())
        assert source.read_text(encoding='utf-8') == 'different file at the same path'
        assert not (tmp_path / 'recycle-jobs').exists()
    finally:
        _finish_controller_shutdown(controller, qapp)


def test_compatibility_executor_checks_same_identity_after_dialog(tmp_path, qapp, monkeypatch):
    source, = _create(tmp_path / 'books', 'example.txt')
    adapter = MovingRecycleBin(tmp_path / 'bin')
    window, coordinator = make_window(tmp_path, qapp, source.parent, recycle_bin=adapter)
    select_paths(window, [source])

    def confirm(*_args):
        _replace_file(source)
        return QMessageBox.StandardButton.Yes

    monkeypatch.setattr(QMessageBox, 'question', confirm)
    monkeypatch.setattr(QMessageBox, 'warning', lambda *_: QMessageBox.StandardButton.Ok)
    completed = []
    coordinator.operation_completed.connect(completed.append)
    try:
        assert window.move_selected_to_recycle_bin()
        finish_operation(window, coordinator, qapp)
        assert not adapter.paths and len(completed[-1].failures) == 1
        assert source.exists()
    finally:
        close_window(window, coordinator, qapp)


def test_missing_selection_is_counted_without_confirmation_or_recycle(tmp_path, qapp, monkeypatch):
    source, = _create(tmp_path / 'books', 'example.txt')
    adapter = MovingRecycleBin(tmp_path / 'bin')
    window, coordinator = make_window(tmp_path, qapp, source.parent, recycle_bin=adapter)
    select_paths(window, [source])
    source.unlink()
    monkeypatch.setattr(QMessageBox, 'question', lambda *_: pytest.fail('No identifiable item to confirm'))
    monkeypatch.setattr(QMessageBox, 'warning', lambda *_: QMessageBox.StandardButton.Ok)
    completed = []
    coordinator.operation_completed.connect(completed.append)
    try:
        assert window.move_selected_to_recycle_bin()
        finish_operation(window, coordinator, qapp)
        assert len(completed[-1].failures) == 1 and adapter.paths == []
    finally:
        close_window(window, coordinator, qapp)


@pytest.mark.parametrize('invalidate', ['close', 'selection', 'cancel'])
def test_capture_blocked_on_io_is_disowned_without_a_prompt(tmp_path, qapp, monkeypatch, invalidate):
    first, second = _create(tmp_path / 'books', '1.txt', '2.txt')
    adapter = MovingRecycleBin(tmp_path / 'bin')
    window, coordinator = make_window(tmp_path, qapp, first.parent, recycle_bin=adapter)
    select_paths(window, [first])
    entered, release, returned = Event(), Event(), Event()
    capture = recycle_selection.capture_recycle_sources
    questions = []

    def blocked(paths, cancelled):
        assert current_thread().daemon
        entered.set()
        assert release.wait(5)
        try:
            return capture(paths, cancelled)
        finally:
            returned.set()

    monkeypatch.setattr(recycle_selection, 'capture_recycle_sources', blocked)
    monkeypatch.setattr(QMessageBox, 'question', lambda *_: questions.append(True) or QMessageBox.StandardButton.Yes)
    try:
        assert window.move_selected_to_recycle_bin() and entered.wait(1)
        if invalidate == 'close':
            assert window.close()
        elif invalidate == 'selection':
            select_paths(window, [second])
        else:
            window.cancel_file_operation()
        assert not window._recycle_selection.pending and not returned.is_set()
        release.set()
        _wait_until(qapp, returned.is_set)
        qapp.processEvents()
        assert not questions and not adapter.paths
    finally:
        release.set()
        if isValid(window):
            close_window(window, coordinator, qapp)
        else:
            coordinator.close()
            coordinator.metadata_store.close()


def test_viewer_book_switch_discards_capture_that_has_not_returned(tmp_path, qapp, monkeypatch):
    folders = (tmp_path / 'one', tmp_path / 'two')
    for folder in folders:
        folder.mkdir()
        Image.new('RGB', (24, 36), 'navy').save(folder / 'sample.png')
    adapter = MovingRecycleBin(tmp_path / 'bin')
    controller, viewer = _controller(tmp_path, qapp, FileOperationService(adapter), folders[0], viewer=True)
    entered, release, finished = Event(), Event(), Event()
    capture = recycle_selection.capture_recycle_sources
    questions = []

    def blocked(paths, cancelled):
        entered.set()
        assert release.wait(5)
        rows = capture(paths, cancelled)
        finished.set()
        return rows

    monkeypatch.setattr(recycle_selection, 'capture_recycle_sources', blocked)
    monkeypatch.setattr(QMessageBox, 'question', lambda *_: questions.append(True) or QMessageBox.StandardButton.Yes)
    try:
        assert viewer.delete_current_image_to_recycle_bin() and entered.wait(1)
        assert viewer.open_path(folders[1])
        assert not viewer._recycle_selection.pending
        release.set()
        _wait_until(qapp, finished.is_set)
        assert viewer.book_session.wait_for_async(5000)
        assert not questions and not adapter.paths and not controller.file_operation_queue.busy
    finally:
        release.set()
        _finish_controller_shutdown(controller, qapp)


class _ControlledRecycleBin(MovingRecycleBin):
    def __init__(self, trash, blocked_source):
        super().__init__(trash)
        self.blocked_source = str(blocked_source)
        self.entered = Event()
        self.release = Event()
        self.thread = None

    def recycle(self, path):
        if path == self.blocked_source:
            self.thread = current_thread()
            self.entered.set()
            assert self.release.wait(5)
        return super().recycle(path)

    def finish(self):
        self.release.set()
        if self.thread is not None:
            self.thread.join(timeout=3)
            assert not self.thread.is_alive()


def _recycle_request(paths):
    return FileOperationRequest(1, FileOperationKind.RECYCLE, tuple(map(str, paths)),
                                planned_sources=_confirmed(paths))


def test_cancel_preserves_progress_and_stops_before_the_next_shell_call(tmp_path, qapp, monkeypatch):
    paths = _create(tmp_path / 'books', '1.txt', '2.txt', '3.txt')
    adapter = _ControlledRecycleBin(tmp_path / 'bin', paths[1])
    controller, browser = _controller(tmp_path, qapp, FileOperationService(adapter), paths[0].parent)
    queue = controller.file_operation_queue
    monkeypatch.setattr(QMessageBox, 'question', lambda *_: QMessageBox.StandardButton.Yes)
    try:
        select_paths(browser, paths)
        assert browser.move_selected_to_recycle_bin()
        _wait_until(qapp, adapter.entered.is_set)
        _wait_until(qapp, lambda: browser.item_model.row_for_path(paths[0]) == -1)
        assert browser.item_model.row_for_path(paths[1]) != -1
        paths[0].write_text('replacement after progress', encoding='utf-8')
        browser.cancel_file_operation()
        assert not queue.wait_for_done(50)
        conflicting_move = FileOperationRequest(
            2, FileOperationKind.MOVE, (str(paths[1]),), str(tmp_path),
        )
        assert not queue.enqueue(conflicting_move)
        adapter.release.set()
        assert queue.wait_for_done(3000)
        result = queue.history[-1]
        assert result.cancelled and len(result.successes) == 2
        assert not result.successes[0].source_removed
        assert paths[0].read_text(encoding='utf-8') == 'replacement after progress'
        assert adapter.paths == list(map(str, paths[:2]))
        assert paths[2].exists()
        assert not (tmp_path / 'recycle-jobs').exists()
    finally:
        adapter.finish()
        _finish_controller_shutdown(controller, qapp)


@pytest.mark.parametrize('last_window', ['browser', 'viewer'])
def test_last_window_close_waits_at_most_the_shutdown_grace(
    tmp_path, qapp, monkeypatch, last_window,
):
    folder = tmp_path / 'books'
    folder.mkdir()
    first, second = (folder / name for name in ('1.png', '2.png'))
    for path in (first, second):
        Image.new('RGB', (24, 36), 'navy').save(path)
    adapter = _ControlledRecycleBin(tmp_path / 'bin', first)
    viewer = last_window == 'viewer'
    controller, window = _controller(tmp_path, qapp, FileOperationService(adapter), folder, viewer=viewer)
    queue = controller.file_operation_queue
    begin_shutdown = queue.begin_shutdown
    monkeypatch.setattr(queue, 'begin_shutdown', lambda **kw: begin_shutdown(timeout_msecs=60, **kw))
    exit_requested = []
    monkeypatch.setattr(controller, '_commit_application_exit', lambda: exit_requested.append(True))
    choices = []

    def choose(owner, *, allow_finish):
        assert owner is window and not allow_finish
        choices.append(True)
        return (FileOperationCloseChoice.KEEP_OPEN if len(choices) == 1
                else FileOperationCloseChoice.CANCEL_AND_CLOSE)

    monkeypatch.setattr(controller, '_ask_file_operation_close_choice', choose)
    try:
        if viewer:
            assert controller.get_browser_window().close()
        assert queue.enqueue(_recycle_request((first, second)))
        _wait_until(qapp, adapter.entered.is_set)
        assert not window.close()
        assert not controller._quit_requested and queue.lifecycle is FileOperationQueueState.RUNNING
        assert not window.close()
        _wait_until(qapp, lambda: controller._shutdown_complete and exit_requested)
        assert choices == [True, True]
        assert queue.lifecycle is FileOperationQueueState.STOPPED
        assert adapter.thread.daemon and adapter.thread.is_alive()
        assert not queue.enqueue(FileOperationRequest(2, FileOperationKind.RENAME, (str(second),), new_name='other'))
        adapter.finish()
        qapp.processEvents()
        assert adapter.paths == [str(first)] and second.exists()
        assert not queue.history
        assert not (tmp_path / 'recycle-jobs').exists()
    finally:
        adapter.finish()
        _finish_controller_shutdown(controller, qapp)


def test_other_window_keeps_queue_running_and_old_records_untouched(tmp_path, qapp, monkeypatch):
    paths = _create(tmp_path / 'books', '1.txt', '2.txt')
    old_record, = _create(tmp_path / 'recycle-jobs' / 'old', 'request.json')
    adapter = _ControlledRecycleBin(tmp_path / 'bin', paths[0])
    controller, browser = _controller(tmp_path, qapp, FileOperationService(adapter), paths[0].parent)
    queue = controller.file_operation_queue
    monkeypatch.setattr(
        controller, '_ask_file_operation_close_choice',
        lambda *_args, **_kwargs: pytest.fail('An open Viewer can keep the recycle queue active'),
    )
    try:
        viewer = controller.create_viewer_window()
        assert queue.enqueue(_recycle_request(paths))
        _wait_until(qapp, adapter.entered.is_set)
        assert browser.close()
        assert controller.get_active_viewer() is viewer
        assert queue.lifecycle is FileOperationQueueState.RUNNING
        adapter.release.set()
        assert queue.wait_for_done(3000)
        assert len(queue.history[-1].successes) == 2
        assert old_record.read_text(encoding='utf-8') == 'request.json'
        assert list((tmp_path / 'recycle-jobs').glob('**/*')) == [old_record.parent, old_record]
    finally:
        adapter.finish()
        _finish_controller_shutdown(controller, qapp)


@pytest.mark.parametrize('failure', ['unsupported', 'shell_cancelled', 'replacement_after_call'])
def test_queue_uses_recycle_only_and_reports_actual_outcomes(tmp_path, qapp, monkeypatch, failure):
    paths = _create(tmp_path / 'books', '1 日本語.txt', '2.txt')
    trash = tmp_path / 'bin'
    trash.mkdir()
    calls = []
    session = []

    class WindowsAdapter(windows_recycle_bin.WindowsRecycleBin):
        available = True

        def recycle(self, _path):
            pytest.fail('Confirmed recycle must use the recycle-only adapter')

    class Shell:
        def __enter__(self):
            session.append('open')
            return self

        def __exit__(self, *_exc):
            session.append('close')

        def recycle(self, path, identity, *, cancelled):
            assert identity.still_at(path) and not cancelled.is_set()
            source = Path(path)
            calls.append(source)
            if source == paths[0]:
                if failure == 'unsupported':
                    raise OSError('recycle_not_supported')
                if failure == 'shell_cancelled':
                    raise InterruptedError('recycle_cancelled')
            source.rename(trash / source.name)
            if source == paths[0]:
                source.write_text('replacement', encoding='utf-8')

    monkeypatch.setattr(windows_recycle_bin, 'RecycleOnly', Shell)
    queue = FileOperationQueue(service=FileOperationService(WindowsAdapter()))
    try:
        progress = []
        queue.operation_progress.connect(progress.append)
        assert queue.enqueue(_recycle_request(paths))
        assert queue.wait_for_done()
        result = queue.history[-1]
        assert result.cancelled is (failure == 'shell_cancelled')
        assert session == ['open', 'close']
        assert paths[0].exists()
        if failure == 'shell_cancelled':
            assert calls == [paths[0]] and paths[1].exists()
            assert not any(update.removed_sources for update in progress)
        else:
            assert calls == list(paths) and not paths[1].exists()
            assert tuple(path for update in progress for path in update.removed_sources) == (str(paths[1]),)
        if failure == 'replacement_after_call':
            assert paths[0].read_text(encoding='utf-8') == 'replacement'
            assert result.items[0].success and not result.items[0].source_removed
        else:
            assert len(result.failures) == 1
        assert not (tmp_path / 'recycle-jobs').exists()
    finally:
        queue.close()
