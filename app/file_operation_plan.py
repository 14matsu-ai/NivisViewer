from __future__ import annotations

from .file_operation_identity import FileIdentity, ReplacementApproval

from .i18n import tr


import os
import shutil
import stat
import uuid
from dataclasses import dataclass, replace
from enum import Enum
from pathlib import Path
from threading import Event
from typing import Iterable

from .file_operation_service import FileOperationKind, FileOperationRequest
from .file_operation_artifact import FileOperationArtifactPolicy
from .file_operation_sources import SourcePreparationCancelled, prepare_source_paths
from .windows_filename import validate_windows_filename


class FileOperationState(str, Enum):
    PREPARING = "preparing"
    WAITING_FOR_CONFLICTS = "waiting_for_conflicts"
    READY = "ready"
    RUNNING = "running"
    CANCELLING = "cancelling"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class FileConflictKind(str, Enum):
    FILE_FILE = "file_file"
    DIRECTORY_DIRECTORY = "directory_directory"
    FILE_DIRECTORY = "file_directory"
    DIRECTORY_FILE = "directory_file"
    CASE_ONLY_NAME = "case_only_name"
    SAME_PATH = "same_path"
    DESTINATION_PARENT_MISSING = "destination_parent_missing"
    DESTINATION_READ_ONLY = "destination_read_only"
    INVALID_DESTINATION_NAME = "invalid_destination_name"
    INTERNAL_STAGING_ARTIFACT = "internal_staging_artifact"


class ConflictResolution(str, Enum):
    SKIP = "skip"
    KEEP_BOTH = "keep_both"
    REPLACE = "replace"
    MERGE = "merge"
    CANCEL = "cancel"


@dataclass(frozen=True)
class PlannedFileItem:
    source_path: str
    destination_path: str | None
    is_directory: bool
    size_bytes: int
    file_count: int
    directory_count: int
    reparse_point: bool = False
    source_mtime_ns: int | None = None
    same_volume: bool | None = None
    requires_copy: bool = True
    requires_source_removal: bool = False
    conflict_kind: FileConflictKind | None = None
    source_identity: FileIdentity | None = None

    @property
    def item_kind(self) -> str:
        if self.reparse_point:
            return "reparse_point"
        return "directory" if self.is_directory else "file"


@dataclass(frozen=True)
class FileConflict:
    conflict_id: str
    kind: FileConflictKind
    source_path: str | None
    destination_path: str | None
    default_resolution: ConflictResolution = ConflictResolution.SKIP
    allowed_resolutions: tuple[ConflictResolution, ...] = (
        ConflictResolution.SKIP,
        ConflictResolution.KEEP_BOTH,
        ConflictResolution.REPLACE,
        ConflictResolution.CANCEL,
    )
    message: str = ""
    source_kind: str | None = None
    destination_kind: str | None = None
    source_size: int | None = None
    destination_size: int | None = None
    source_mtime_ns: int | None = None
    destination_mtime_ns: int | None = None
    replacement: ReplacementApproval | None = None


@dataclass(frozen=True)
class FileOperationPlan:
    operation_id: str
    request_id: int
    operation: FileOperationKind
    source_paths: tuple[str, ...]
    destination_directory: str | None
    items: tuple[PlannedFileItem, ...] = ()
    destination_identity: FileIdentity | None = None
    conflicts: tuple[FileConflict, ...] = ()
    total_bytes: int = 0
    total_items: int = 0
    total_files: int = 0
    total_directories: int = 0
    available_bytes: int | None = None
    warnings: tuple[str, ...] = ()
    errors: tuple[str, ...] = ()
    state: FileOperationState = FileOperationState.READY

    @property
    def requires_conflict_resolution(self) -> bool:
        return bool(self.conflicts)

    @property
    def ready(self) -> bool:
        return not self.errors and not self.conflicts

    @property
    def operation_kind(self) -> str:
        return self.operation.value


class FileOperationPlanner:
    """Build a filesystem operation plan without importing Qt.

    All filesystem probing is intentionally performed by ``prepare`` so callers
    can run it wholly on a worker thread.
    """

    def prepare(
        self,
        request: FileOperationRequest,
        *,
        cancelled: Event | None = None,
    ) -> FileOperationPlan:
        if request.operation is FileOperationKind.RECYCLE and request.planned_sources is not None:
            # These identities were captured before confirmation. A later
            # scan of the same path cannot authorize a different object.
            return FileOperationPlan(
                operation_id=request.operation_id or str(request.request_id), request_id=request.request_id,
                operation=request.operation, source_paths=request.source_paths, destination_directory=None,
                total_items=len(request.planned_sources),
                state=FileOperationState.CANCELLED if cancelled is not None and cancelled.is_set() else FileOperationState.READY,
            )
        if request.operation is FileOperationKind.UNDO:
            stopped = bool(cancelled is not None and cancelled.is_set())
            return FileOperationPlan(
                operation_id=request.operation_id or str(request.request_id),
                request_id=request.request_id, operation=request.operation,
                source_paths=request.source_paths, destination_directory=None,
                total_items=len(request.undo_entries),
                state=FileOperationState.CANCELLED if stopped else FileOperationState.READY,
            )
        cancel = cancelled or Event()
        operation_id = request.operation_id or str(request.request_id or uuid.uuid4())
        destination_root = (
            self._absolute(request.destination_directory)
            if request.destination_directory
            else None
        )
        try:
            sources = self._prepare_sources(request.source_paths, cancelled=cancel)
        except SourcePreparationCancelled:
            return self._cancelled_plan(
                request, operation_id, request.source_paths, destination_root,
            )
        warnings: list[str] = []
        errors: list[str] = []
        conflicts: list[FileConflict] = []
        items: list[PlannedFileItem] = []

        if cancel.is_set():
            return self._cancelled_plan(request, operation_id, sources, destination_root)

        destination_info = None
        if request.operation in {FileOperationKind.COPY, FileOperationKind.MOVE}:
            destination_info = self._validate_destination(
                destination_root,
                conflicts,
            )

        for source in sources:
            if cancel.is_set():
                return self._cancelled_plan(
                    request, operation_id, sources, destination_root
                )
            if FileOperationArtifactPolicy.is_internal_operation_artifact(source):
                errors.append(
                    tr('INTERNAL_STAGING_ARTIFACT: NivisViewerの未完了一時ファイルは通常のファイル操作対象にできません: {p0}', p0=source)
                )
                continue
            try:
                item = self._inspect_source(
                    source,
                    destination_root,
                    cancel,
                    warnings,
                    destination_device=destination_info.st_dev if destination_info is not None else None,
                    measure=request.operation in {
                        FileOperationKind.COPY,
                        FileOperationKind.MOVE,
                    },
                )
            except FileNotFoundError:
                warnings.append(tr('対象が見つかりません: {p0}', p0=source))
                continue
            except PermissionError:
                warnings.append(tr('アクセスできません: {p0}', p0=source))
                continue
            except OSError as exc:
                warnings.append(tr('確認できません: {p0}: {p1}', p0=source, p1=exc))
                continue
            item = replace(
                item,
                requires_copy=(
                    request.operation is FileOperationKind.COPY
                    or (
                        request.operation is FileOperationKind.MOVE
                        and item.same_volume is not True
                    )
                ),
                requires_source_removal=(
                    request.operation is FileOperationKind.MOVE
                    and item.same_volume is not True
                ),
            )
            if request.operation is FileOperationKind.RENAME:
                conflict_count = len(conflicts)
                item = self._plan_rename(request, item, conflicts)
                if len(conflicts) > conflict_count:
                    item = replace(item, conflict_kind=conflicts[-1].kind)
            elif request.operation in {
                FileOperationKind.COPY,
                FileOperationKind.MOVE,
            }:
                conflict_count = len(conflicts)
                self._classify_transfer_conflict(
                    item,
                    source,
                    conflicts,
                    request.operation,
                )
                if len(conflicts) > conflict_count:
                    item = replace(item, conflict_kind=conflicts[-1].kind)
                if (
                    item.is_directory
                    and item.destination_path
                    and os.path.isdir(item.destination_path)
                ):
                    self._classify_directory_children(
                        item.source_path,
                        item.destination_path,
                        conflicts,
                        cancel,
                        warnings,
                    )
            items.append(item)

        total_bytes = sum(item.size_bytes for item in items)
        total_files = sum(item.file_count for item in items)
        total_directories = sum(item.directory_count for item in items)
        available_bytes: int | None = None
        if (
            destination_root
            and request.operation in {FileOperationKind.COPY, FileOperationKind.MOVE}
            and not any(
                conflict.kind
                in {
                    FileConflictKind.DESTINATION_PARENT_MISSING,
                    FileConflictKind.DESTINATION_READ_ONLY,
                }
                for conflict in conflicts
            )
        ):
            try:
                available_bytes = int(shutil.disk_usage(destination_root).free)
                if request.operation is FileOperationKind.COPY and total_bytes > available_bytes:
                    errors.append(
                        tr('コピー先の空き容量が不足しています（必要 {p0} bytes / 空き {p1} bytes）', p0=total_bytes, p1=available_bytes)
                    )
            except OSError as exc:
                warnings.append(tr('コピー先の空き容量を確認できません: {p0}', p0=exc))

        if cancel.is_set():
            state = FileOperationState.CANCELLED
        elif errors:
            state = FileOperationState.FAILED
        elif conflicts:
            state = FileOperationState.WAITING_FOR_CONFLICTS
        else:
            state = FileOperationState.READY
        return FileOperationPlan(
            operation_id=operation_id,
            request_id=request.request_id,
            operation=request.operation,
            source_paths=sources,
            destination_directory=destination_root,
            items=tuple(items),
            destination_identity=FileIdentity.from_stat(destination_info) if destination_info is not None else None,
            conflicts=tuple(conflicts),
            total_bytes=total_bytes,
            total_items=total_files + total_directories,
            total_files=total_files,
            total_directories=total_directories,
            available_bytes=available_bytes,
            warnings=tuple(warnings),
            errors=tuple(errors),
            state=state,
        )

    def _inspect_source(
        self,
        source: str,
        destination_root: str | None,
        cancelled: Event,
        warnings: list[str],
        *,
        measure: bool = True,
        destination_device: int | None = None,
    ) -> PlannedFileItem:
        source_stat = os.lstat(source)
        is_directory = stat.S_ISDIR(source_stat.st_mode)
        reparse = self._is_reparse(source_stat)
        if measure:
            if not is_directory and not reparse:
                size, files, directories = int(source_stat.st_size), 1, 0
            else:
                size, files, directories = self._measure(
                    source, is_directory, reparse, cancelled, warnings
                )
        else:
            size = 0
            files = 0 if is_directory else 1
            directories = 1 if is_directory else 0
        destination = (
            os.path.join(destination_root, os.path.basename(source))
            if destination_root
            else None
        )
        same_volume: bool | None = None
        if destination_device is not None:
            same_volume = source_stat.st_dev == destination_device
        return PlannedFileItem(
            source,
            destination,
            is_directory,
            size,
            files,
            directories,
            reparse,
            int(getattr(source_stat, "st_mtime_ns", 0)) or None,
            same_volume,
            requires_copy=not (
                same_volume is True
                and destination_root is not None
            ),
            requires_source_removal=False,
            source_identity=FileIdentity.from_stat(source_stat),
        )

    def _plan_rename(
        self,
        request: FileOperationRequest,
        item: PlannedFileItem,
        conflicts: list[FileConflict],
    ) -> PlannedFileItem:
        validation = validate_windows_filename(request.new_name or "")
        destination = os.path.join(
            os.path.dirname(item.source_path),
            validation.normalized_name or (request.new_name or ""),
        )
        planned = replace(item, destination_path=destination)
        if not validation.valid:
            self._add_conflict(
                conflicts,
                FileConflictKind.INVALID_DESTINATION_NAME,
                item.source_path,
                destination,
                validation.error_message or tr('名前が無効です'),
                (ConflictResolution.SKIP, ConflictResolution.CANCEL),
            )
            return planned
        same_key = self._path_key(item.source_path) == self._path_key(destination)
        if same_key:
            kind = (
                FileConflictKind.SAME_PATH
                if os.path.basename(item.source_path) == validation.normalized_name
                else FileConflictKind.CASE_ONLY_NAME
            )
            self._add_conflict(
                conflicts,
                kind,
                item.source_path,
                destination,
                (
                    tr('名前が変更されていません')
                    if kind is FileConflictKind.SAME_PATH
                    else tr('大文字／小文字だけが異なる名前です')
                ),
                (
                    ConflictResolution.SKIP,
                    ConflictResolution.REPLACE,
                    ConflictResolution.CANCEL,
                ),
            )
        elif os.path.lexists(destination):
            destination_is_directory = os.path.isdir(destination)
            if item.is_directory and destination_is_directory:
                kind = FileConflictKind.DIRECTORY_DIRECTORY
            elif item.is_directory:
                kind = FileConflictKind.DIRECTORY_FILE
            elif destination_is_directory:
                kind = FileConflictKind.FILE_DIRECTORY
            else:
                kind = FileConflictKind.FILE_FILE
            self._add_conflict(
                conflicts,
                kind,
                item.source_path,
                destination,
                tr('同名項目が存在します'),
                (
                    ConflictResolution.SKIP,
                    ConflictResolution.CANCEL,
                ),
            )
        return planned

    def _measure(
        self,
        path: str,
        is_directory: bool,
        reparse: bool,
        cancelled: Event,
        warnings: list[str],
    ) -> tuple[int, int, int]:
        if cancelled.is_set():
            return 0, 0, 0
        if reparse:
            warnings.append(tr('再解析ポイントは再帰しません: {p0}', p0=path))
            return 0, 0 if is_directory else 1, 1 if is_directory else 0
        if not is_directory:
            return int(os.lstat(path).st_size), 1, 0
        total_bytes = 0
        files = 0
        directories = 1
        with os.scandir(path) as entries:
            for entry in entries:
                if cancelled.is_set():
                    break
                try:
                    entry_stat = entry.stat(follow_symlinks=False)
                    entry_reparse = self._is_reparse(entry_stat)
                    entry_is_dir = entry.is_dir(follow_symlinks=False)
                    size, child_files, child_directories = self._measure(
                        entry.path,
                        entry_is_dir,
                        entry_reparse,
                        cancelled,
                        warnings,
                    )
                    total_bytes += size
                    files += child_files
                    directories += child_directories
                except (FileNotFoundError, PermissionError, OSError) as exc:
                    warnings.append(tr('項目を確認できません: {p0}: {p1}', p0=entry.path, p1=exc))
        return total_bytes, files, directories

    def _validate_destination(
        self,
        destination: str | None,
        conflicts: list[FileConflict],
    ) -> os.stat_result | None:
        try:
            info = os.stat(destination) if destination else None
        except OSError:
            info = None
        if info is None or not stat.S_ISDIR(info.st_mode):
            self._add_conflict(
                conflicts,
                FileConflictKind.DESTINATION_PARENT_MISSING,
                None,
                destination,
                tr('移動先フォルダが存在しません'),
                (ConflictResolution.CANCEL,),
            )
            return None
        if not os.access(destination, os.W_OK):
            self._add_conflict(
                conflicts,
                FileConflictKind.DESTINATION_READ_ONLY,
                None,
                destination,
                tr('移動先へ書き込めません'),
                (ConflictResolution.CANCEL,),
            )
        return info

    def _classify_transfer_conflict(
        self,
        item: PlannedFileItem,
        source: str,
        conflicts: list[FileConflict],
        operation: FileOperationKind,
    ) -> None:
        destination = item.destination_path
        if destination is None:
            return
        validation = validate_windows_filename(os.path.basename(destination))
        if not validation.valid:
            self._add_conflict(
                conflicts,
                FileConflictKind.INVALID_DESTINATION_NAME,
                source,
                destination,
                validation.error_message or tr('移動先の名前が無効です'),
                (ConflictResolution.SKIP, ConflictResolution.CANCEL),
            )
            return
        if self._path_key(source) == self._path_key(destination):
            kind = (
                FileConflictKind.CASE_ONLY_NAME
                if os.path.basename(source) != os.path.basename(destination)
                else FileConflictKind.SAME_PATH
            )
            self._add_conflict(
                conflicts,
                kind,
                source,
                destination,
                tr('コピー元と移動先が同じです'),
                (
                    (
                        ConflictResolution.SKIP,
                        ConflictResolution.KEEP_BOTH,
                        ConflictResolution.CANCEL,
                    )
                    if operation is FileOperationKind.COPY
                    else (
                        ConflictResolution.SKIP,
                        ConflictResolution.CANCEL,
                    )
                ),
            )
            return
        if item.is_directory and self._is_descendant(destination, source):
            self._add_conflict(
                conflicts,
                FileConflictKind.SAME_PATH,
                source,
                destination,
                tr('フォルダ自身の子階層へコピー／移動できません'),
                (ConflictResolution.SKIP, ConflictResolution.CANCEL),
            )
            return
        if not os.path.lexists(destination):
            return
        destination_is_directory = os.path.isdir(destination)
        if item.is_directory and destination_is_directory:
            kind = FileConflictKind.DIRECTORY_DIRECTORY
            allowed = (
                ConflictResolution.SKIP,
                ConflictResolution.KEEP_BOTH,
                ConflictResolution.MERGE,
                ConflictResolution.CANCEL,
            )
        elif item.is_directory:
            kind = FileConflictKind.DIRECTORY_FILE
            allowed = (
                ConflictResolution.SKIP,
                ConflictResolution.KEEP_BOTH,
                ConflictResolution.CANCEL,
            )
        elif destination_is_directory:
            kind = FileConflictKind.FILE_DIRECTORY
            allowed = (
                ConflictResolution.SKIP,
                ConflictResolution.KEEP_BOTH,
                ConflictResolution.CANCEL,
            )
        else:
            kind = FileConflictKind.FILE_FILE
            allowed = (
                ConflictResolution.SKIP,
                ConflictResolution.KEEP_BOTH,
                ConflictResolution.REPLACE,
                ConflictResolution.CANCEL,
            )
        self._add_conflict(
            conflicts,
            kind,
            source,
            destination,
            tr('同名項目が移動先に存在します'),
            allowed,
        )

    def _classify_directory_children(
        self,
        source: str,
        destination: str,
        conflicts: list[FileConflict],
        cancelled: Event,
        warnings: list[str],
    ) -> None:
        if cancelled.is_set():
            return
        try:
            with os.scandir(destination) as destination_entries:
                destinations = {
                    entry.name.casefold(): (entry.name, entry.path)
                    for entry in destination_entries
                }
            with os.scandir(source) as source_entries:
                for entry in source_entries:
                    if cancelled.is_set():
                        return
                    try:
                        entry_stat = entry.stat(follow_symlinks=False)
                        if self._is_reparse(entry_stat):
                            warnings.append(
                                tr('再解析ポイントは再帰しません: {p0}', p0=entry.path)
                            )
                            continue
                        destination_entry = destinations.get(entry.name.casefold())
                        if destination_entry is None:
                            continue
                        destination_name, destination_path = destination_entry
                        source_is_directory = entry.is_dir(follow_symlinks=False)
                        destination_reparse = self._has_reparse_component(
                            destination_path
                        )
                        destination_is_directory = (
                            not destination_reparse
                            and os.path.isdir(destination_path)
                        )
                        if destination_reparse:
                            warnings.append(
                                tr('統合先の再解析ポイントは再帰しません: {p0}', p0=destination_path)
                            )
                        if entry.name != destination_name:
                            kind = FileConflictKind.CASE_ONLY_NAME
                            allowed = (
                                ConflictResolution.SKIP,
                                ConflictResolution.KEEP_BOTH,
                                (
                                    ConflictResolution.MERGE
                                    if source_is_directory
                                    and destination_is_directory
                                    else ConflictResolution.REPLACE
                                ),
                                ConflictResolution.CANCEL,
                            )
                        elif source_is_directory and destination_is_directory:
                            kind = FileConflictKind.DIRECTORY_DIRECTORY
                            allowed = (
                                ConflictResolution.SKIP,
                                ConflictResolution.KEEP_BOTH,
                                ConflictResolution.MERGE,
                                ConflictResolution.CANCEL,
                            )
                        elif source_is_directory:
                            kind = FileConflictKind.DIRECTORY_FILE
                            allowed = (
                                ConflictResolution.SKIP,
                                ConflictResolution.KEEP_BOTH,
                                ConflictResolution.CANCEL,
                            )
                        elif destination_is_directory:
                            kind = FileConflictKind.FILE_DIRECTORY
                            allowed = (
                                ConflictResolution.SKIP,
                                ConflictResolution.KEEP_BOTH,
                                ConflictResolution.CANCEL,
                            )
                        else:
                            kind = FileConflictKind.FILE_FILE
                            allowed = (
                                ConflictResolution.SKIP,
                                ConflictResolution.KEEP_BOTH,
                                ConflictResolution.REPLACE,
                                ConflictResolution.CANCEL,
                            )
                        self._add_conflict(
                            conflicts,
                            kind,
                            entry.path,
                            destination_path,
                            tr('統合先に同名の子項目があります'),
                            allowed,
                        )
                        if source_is_directory and destination_is_directory:
                            self._classify_directory_children(
                                entry.path,
                                destination_path,
                                conflicts,
                                cancelled,
                                warnings,
                            )
                    except (FileNotFoundError, PermissionError, OSError) as exc:
                        warnings.append(
                            tr('子項目の衝突を確認できません: {p0}: {p1}', p0=entry.path, p1=exc)
                        )
        except (FileNotFoundError, PermissionError, OSError) as exc:
            warnings.append(
                tr('フォルダ統合の衝突を確認できません: {p0}: {p1}', p0=source, p1=exc)
            )

    @staticmethod
    def _add_conflict(
        conflicts: list[FileConflict],
        kind: FileConflictKind,
        source: str | None,
        destination: str | None,
        message: str,
        allowed: tuple[ConflictResolution, ...],
    ) -> None:
        approval = None
        if (destination and ConflictResolution.REPLACE in allowed
                and source and FileOperationPlanner._path_key(source) != FileOperationPlanner._path_key(destination)):
            try:
                parent = FileIdentity.from_stat(os.lstat(os.path.dirname(destination)))
                target = FileIdentity.from_stat(os.lstat(destination))
                origin = FileIdentity.from_stat(os.lstat(source))
                approval = ReplacementApproval(origin, target, parent)
            except OSError:
                pass
            if approval is None or not approval.matches(source, destination):
                allowed = tuple(choice for choice in allowed if choice is not ConflictResolution.REPLACE)
                approval = None
        source_info = (("file", approval.source.size, approval.source.modified_ns)
                       if approval else FileOperationPlanner._path_info(source))
        destination_info = (("file", approval.target.size, approval.target.modified_ns)
                            if approval else FileOperationPlanner._path_info(destination))
        conflicts.append(
            FileConflict(
                uuid.uuid4().hex,
                kind,
                source,
                destination,
                ConflictResolution.SKIP,
                allowed,
                message,
                source_info[0],
                destination_info[0],
                source_info[1],
                destination_info[1],
                source_info[2],
                destination_info[2],
                approval,
            )
        )

    @staticmethod
    def _path_info(path: str | None) -> tuple[str | None, int | None, int | None]:
        if not path:
            return None, None, None
        try:
            path_stat = os.lstat(path)
        except OSError:
            return None, None, None
        kind = "directory" if stat.S_ISDIR(path_stat.st_mode) else "file"
        return (
            kind,
            None if kind == "directory" else int(path_stat.st_size),
            int(getattr(path_stat, "st_mtime_ns", 0)) or None,
        )

    def _prepare_sources(
        self, paths: Iterable[str], *, cancelled: Event | None = None,
    ) -> tuple[str, ...]:
        return prepare_source_paths(
            paths, normalize=self._absolute, phase="planner", cancelled=cancelled,
        )

    @staticmethod
    def _absolute(path: str | Path | None) -> str:
        if path is None:
            return ""
        return os.path.abspath(os.path.normpath(os.path.expanduser(os.fspath(path))))

    @classmethod
    def _path_key(cls, path: str | Path) -> str:
        return os.path.normcase(cls._absolute(path)).casefold()

    @classmethod
    def _is_descendant(cls, candidate: str, root: str) -> bool:
        candidate_key = cls._path_key(candidate)
        root_key = cls._path_key(root)

        def is_below(candidate_value: str, root_value: str) -> bool:
            try:
                common = os.path.commonpath((candidate_value, root_value))
            except ValueError:
                return False
            return common == root_value and candidate_value != root_value

        if is_below(candidate_key, root_key):
            return True
        try:
            resolved_candidate = cls._path_key(os.path.realpath(candidate))
            resolved_root = cls._path_key(os.path.realpath(root))
        except (OSError, RuntimeError, ValueError):
            # A recursive destination with an unresolved reparse chain is not
            # safe to publish; keep the user's displayed paths unchanged.
            return True
        return is_below(resolved_candidate, resolved_root)

    @classmethod
    def _has_reparse_component(cls, path: str) -> bool:
        candidate = os.path.abspath(path)
        while candidate:
            try:
                if cls._is_reparse(os.lstat(candidate)):
                    return True
            except FileNotFoundError:
                pass
            except OSError:
                return True
            parent = os.path.dirname(candidate)
            if parent == candidate:
                break
            candidate = parent
        return False

    @staticmethod
    def _is_reparse(path_stat: os.stat_result) -> bool:
        attributes = int(getattr(path_stat, "st_file_attributes", 0))
        reparse_flag = int(getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))
        return stat.S_ISLNK(path_stat.st_mode) or bool(attributes & reparse_flag)

    @staticmethod
    def _cancelled_plan(
        request: FileOperationRequest,
        operation_id: str,
        sources: tuple[str, ...],
        destination: str | None,
    ) -> FileOperationPlan:
        return FileOperationPlan(
            operation_id,
            request.request_id,
            request.operation,
            sources,
            destination,
            state=FileOperationState.CANCELLED,
        )
