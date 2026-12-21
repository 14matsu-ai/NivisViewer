from __future__ import annotations

from dataclasses import dataclass
from threading import Event

import pytest

from app.archive_backend import (
    ArchiveBackend,
    ArchiveBackendError,
    ArchiveEntry,
    ArchiveErrorCode,
    ArchiveListing,
)
from app.archive_backend_registry import ArchiveBackendRegistry
from app.bundled_tools import BUNDLED_SEVEN_ZIP
from app.image_source import ImageSourceError, SevenZipImageSource
from app.seven_zip_backend import SevenZipBackend
from app.seven_zip_process import SevenZipProcessResult, SevenZipProcessRunner
from app.windows_file_association import FileAssociationResult
from app.winrar_backend import WinRARBackend
from app.winrar_process import WinRARProcessResult


class FakeConfig:
    def __init__(self, **values: str) -> None:
        self.values = values

    def get(self, key: str, default=""):
        return self.values.get(key, default)


class FakeResolver:
    def __init__(self, kinds: dict[str, str | None]) -> None:
        self.kinds = kinds

    def resolve_archive_extension(self, extension: str) -> FileAssociationResult:
        kind = self.kinds.get(extension)
        return FileAssociationResult(
            extension,
            rf"C:\Apps\{kind}.exe" if kind else None,
            kind,
            None if kind else "association_not_found",
        )

    def reset(self) -> None:
        pass


@dataclass(eq=False)
class FakeBackend:
    name: str
    failure: ArchiveErrorCode | None = None

    def __post_init__(self) -> None:
        self.list_calls = 0
        self.read_calls = 0

    def is_available(self) -> bool:
        return self.failure is not ArchiveErrorCode.BACKEND_NOT_FOUND

    def list_entries(self, archive_path: str, *, cancel_token=None) -> ArchiveListing:
        self.list_calls += 1
        if self.failure is not None:
            raise ArchiveBackendError(self.failure)
        return ArchiveListing(archive_path, (), self.name, None, False)

    def read_entry(self, archive_path: str, entry_path: str, **_kwargs) -> bytes:
        self.read_calls += 1
        if self.failure is not None:
            raise ArchiveBackendError(self.failure)
        return self.name.encode()

    def reset(self) -> None:
        pass

    def close(self) -> None:
        pass


def registry(
    winrar: ArchiveBackend,
    seven_zip: ArchiveBackend,
    *,
    kinds: dict[str, str | None],
    preference: str = "auto",
    bundled_seven_zip_path=None,
) -> ArchiveBackendRegistry:
    return ArchiveBackendRegistry(
        config_manager=FakeConfig(archive_backend_preference=preference),
        association_resolver=FakeResolver(kinds),  # type: ignore[arg-type]
        winrar_backend=winrar,
        seven_zip_backend=seven_zip,
        bundled_seven_zip_path=bundled_seven_zip_path,
    )


def test_auto_can_select_different_backend_per_extension() -> None:
    winrar = FakeBackend("winrar")
    seven_zip = FakeBackend("seven_zip")
    selected = registry(
        winrar,
        seven_zip,
        kinds={".rar": "winrar", ".7z": "seven_zip"},
    )

    assert selected.backend_for_path("book.rar").list_entries("book.rar").archive_type == "winrar"  # type: ignore[union-attr]
    assert selected.backend_for_path("book.7z").list_entries("book.7z").archive_type == "seven_zip"  # type: ignore[union-attr]


@pytest.mark.parametrize(
    ("preference", "expected"),
    [("winrar", "winrar"), ("seven_zip", "seven_zip")],
)
def test_explicit_backend_preference_wins(
    preference: str,
    expected: str,
) -> None:
    selected = registry(
        FakeBackend("winrar"),
        FakeBackend("seven_zip"),
        kinds={".rar": "seven_zip"},
        preference=preference,
    )

    listing = selected.backend_for_path("book.rar").list_entries("book.rar")  # type: ignore[union-attr]
    assert listing.archive_type == expected


@pytest.mark.parametrize(
    "retryable",
    [ArchiveErrorCode.BACKEND_NOT_FOUND, ArchiveErrorCode.UNSUPPORTED_ARCHIVE],
)
def test_auto_retries_one_alternative_only_for_retryable_errors(
    retryable: ArchiveErrorCode,
) -> None:
    winrar = FakeBackend("winrar", retryable)
    seven_zip = FakeBackend("seven_zip")
    selected = registry(
        winrar,
        seven_zip,
        kinds={".rar": "winrar"},
    )

    listing = selected.backend_for_path("book.rar").list_entries("book.rar")  # type: ignore[union-attr]
    assert listing.archive_type == "seven_zip"
    assert winrar.list_calls == seven_zip.list_calls == 1


@pytest.mark.parametrize("suffix", [".rar", ".cbr"])
@pytest.mark.parametrize("first_failure, recovered, expected, attempts", [
    (ArchiveErrorCode.BACKEND_NOT_FOUND, True, "winrar", 2),
    (ArchiveErrorCode.BACKEND_NOT_FOUND, False, "seven_zip", 2),
    (ArchiveErrorCode.UNSUPPORTED_ARCHIVE, True, "seven_zip", 1),
])
def test_rar_reopen_keeps_each_listing_bound_to_its_reader(
    tmp_path, suffix, first_failure, recovered, expected, attempts,
):
    class Pages(FakeBackend):
        def list_entries(self, archive_path, *, cancel_token=None):
            super().list_entries(archive_path, cancel_token=cancel_token)
            entry = ArchiveEntry("01.png", None, None, False, False)
            return ArchiveListing(archive_path, (entry,), self.name, False, False)

    archive = tmp_path / ("同じ書庫" + suffix)
    archive.touch()
    winrar, seven = Pages("winrar", first_failure), Pages("seven_zip")
    backends = registry(winrar, seven, kinds={suffix: "winrar"})
    backend = backends.backend_for_path(archive)
    sources = []
    try:
        first = SevenZipImageSource(archive, backend=backend)
        sources.append(first)
        assert first.listing.archive_type == "seven_zip"
        assert backend.read_entry(str(archive), "01.png") == b"seven_zip"
        if recovered:
            winrar.failure = None
        second = SevenZipImageSource(archive, backend=backend)
        sources.append(second)
        fork = first.fork_for_thumbnail()
        sources.append(fork)
        assert second.listing.archive_type == expected
        assert second.read_animation_payload("01.png") == expected.encode()
        assert first.read_animation_payload("01.png") == b"seven_zip"
        assert fork.read_animation_payload("01.png") == b"seven_zip"
        assert winrar.list_calls == attempts
        assert seven.list_calls == (1 if expected == "winrar" else 2)
    finally:
        for source in sources:
            source.close()
        backends.close()


@pytest.mark.parametrize(
    "terminal",
    [ArchiveErrorCode.PASSWORD_REQUIRED, ArchiveErrorCode.CORRUPT_ARCHIVE],
)
def test_password_and_corruption_do_not_retry(
    terminal: ArchiveErrorCode,
) -> None:
    winrar = FakeBackend("winrar", terminal)
    seven_zip = FakeBackend("seven_zip")
    selected = registry(
        winrar,
        seven_zip,
        kinds={".rar": "winrar"},
    )

    with pytest.raises(ArchiveBackendError) as captured:
        selected.backend_for_path("book.rar").list_entries("book.rar")  # type: ignore[union-attr]

    assert captured.value.code is terminal
    assert seven_zip.list_calls == 0


def test_selection_is_cached_by_extension_and_reset_reselects() -> None:
    winrar = FakeBackend("winrar")
    seven_zip = FakeBackend("seven_zip")
    selected = registry(
        winrar,
        seven_zip,
        kinds={".rar": "winrar"},
    )

    first = selected.backend_for_path("a.rar")
    assert selected.backend_for_path("b.rar") is first
    selected.reset()
    assert selected.backend_for_path("c.rar") is not first


@pytest.fixture
def bundled_cli(tmp_path, monkeypatch):
    executable = tmp_path / "portable" / "_internal" / BUNDLED_SEVEN_ZIP
    executable.parent.mkdir(parents=True)
    executable.write_bytes(b"CLI fixture")
    calls = []

    def run(self, arguments, **kwargs):
        calls.append((self.executable_path, arguments, kwargs))
        if arguments[0] == "l":
            output = (
                "Path = book.7z\nType = 7z\nSolid = +\n----------\n"
                "Path = 画像/01.png\nSize = 11\nEncrypted = -\n"
            ).encode("utf-8")
        else:
            assert arguments[0] == "x"
            output = b"image-bytes"
        return SevenZipProcessResult(tuple(arguments), 0, output, b"", 0.0)

    monkeypatch.setattr(SevenZipProcessRunner, "run", run)
    return executable, calls


@pytest.mark.parametrize("suffix", [".7z", ".CB7"])
def test_bundled_cli_lists_and_reads_when_external_tools_are_missing(
    tmp_path, bundled_cli, suffix,
):
    executable, calls = bundled_cli
    winrar = FakeBackend("winrar", ArchiveErrorCode.BACKEND_NOT_FOUND)
    seven_zip = FakeBackend("external_7zip", ArchiveErrorCode.BACKEND_NOT_FOUND)
    archive = tmp_path / ("日本語" + suffix)
    archive.write_bytes(b"archive fixture")
    selected = registry(
        winrar, seven_zip, kinds={}, bundled_seven_zip_path=executable,
    ).backend_for_path(archive)
    assert selected is not None
    token = object()
    listing = selected.list_entries(str(archive), cancel_token=token)
    assert listing.archive_type == "7z"
    entry = listing.entries[0].extraction_path
    assert selected.read_entry(
        str(archive), entry, cancel_token=token, maximum_bytes=123,
    ) == b"image-bytes"
    assert winrar.list_calls == seven_zip.list_calls == 1
    assert winrar.read_calls == seven_zip.read_calls == 0
    assert [call[0] for call in calls] == [str(executable)] * 2
    assert calls[0][1] == ["l", "-slt", "-sccUTF-8", "-p-", "-spd", "--", str(archive)]
    assert calls[1][1] == ["x", "-so", "-sccUTF-8", "-p-", "-spd", "--", str(archive), "画像/01.png"]
    assert all(call[2]["cancel_token"] is token for call in calls)
    assert calls[1][2]["maximum_stdout_bytes"] == 123


@pytest.mark.parametrize("preference", ["auto", "winrar", "seven_zip"])
def test_bundled_cli_leaves_working_external_backend_first(bundled_cli, preference):
    executable, calls = bundled_cli
    selected = registry(
        FakeBackend("winrar"), FakeBackend("external_7zip"),
        kinds={".7z": "seven_zip"}, preference=preference,
        bundled_seven_zip_path=executable,
    ).backend_for_path("book.7z")
    assert selected is not None
    expected = "winrar" if preference == "winrar" else "external_7zip"
    assert selected.list_entries("book.7z").archive_type == expected
    assert selected.read_entry("book.7z", "01.png") == expected.encode()
    assert calls == []


@pytest.mark.parametrize("preference", ["auto", "winrar"])
def test_winrar_unsupported_format_uses_bundled_cli_when_selected_external_tools_fail(
    tmp_path, bundled_cli, monkeypatch, preference,
):
    executable, calls = bundled_cli
    archive = tmp_path / "book.cb7"
    archive.touch()
    # Exercise the production WinRAR exit-code mapping, without running WinRAR.
    winrar = WinRARBackend(archive_extension=".cb7")
    winrar_calls = []

    def unsupported(arguments, **kwargs):
        winrar_calls.append(arguments)
        return WinRARProcessResult((), 13, b"", b"Unknown archive format", 0.0)

    monkeypatch.setattr(winrar, "_run", unsupported)
    seven_zip = FakeBackend("external_7zip", ArchiveErrorCode.BACKEND_NOT_FOUND)
    if preference == "winrar":
        seven_zip.failure = None
    selected = registry(
        winrar, seven_zip, kinds={".cb7": "winrar"}, preference=preference,
        bundled_seven_zip_path=executable,
    ).backend_for_path(archive)
    assert selected is not None
    assert selected.list_entries(str(archive)).archive_type == "7z"
    assert len(winrar_calls) == len(calls) == 1
    assert seven_zip.list_calls == (1 if preference == "auto" else 0)


def test_external_alternative_still_precedes_bundle(bundled_cli):
    executable, calls = bundled_cli
    winrar = FakeBackend("winrar", ArchiveErrorCode.UNSUPPORTED_ARCHIVE)
    seven_zip = FakeBackend("external_7zip")
    selected = registry(
        winrar, seven_zip, kinds={".7z": "winrar"}, bundled_seven_zip_path=executable,
    ).backend_for_path("book.7z")
    assert selected is not None
    assert selected.list_entries("book.7z").archive_type == "external_7zip"
    assert winrar.list_calls == seven_zip.list_calls == 1
    assert calls == []


@pytest.mark.parametrize("suffix", [".7z", ".cb7"])
@pytest.mark.parametrize("has_external_seven_zip", [False, True])
def test_7z_signature_skips_rar_cli_and_uses_the_selected_7zip_to_read(
    tmp_path, monkeypatch, bundled_cli, suffix, has_external_seven_zip,
):
    bundled, calls = bundled_cli
    archive = tmp_path / ("book" + suffix)
    archive.write_bytes(bytes.fromhex("377abcaf271c0003"))
    winrar = WinRARBackend(archive_extension=suffix)
    monkeypatch.setattr(winrar, "_run", lambda *a, **kw: pytest.fail("RAR CLI was invoked for 7z"))
    if has_external_seven_zip:
        external_path = tmp_path / "7z.exe"
        external_path.touch()
        seven_zip = SevenZipBackend(executable_path=external_path)

        def run_external(arguments, **kwargs):
            return SevenZipProcessRunner(str(external_path)).run(arguments, **kwargs)

        monkeypatch.setattr(seven_zip, "_run", run_external)
    else:
        seven_zip = FakeBackend("external_7zip", ArchiveErrorCode.BACKEND_NOT_FOUND)
    backends = registry(winrar, seven_zip, kinds={suffix: "winrar"}, bundled_seven_zip_path=bundled)
    source = SevenZipImageSource(archive, backend=backends.backend_for_path(archive))
    try:
        image_id, = source.list_images()
        assert source.read_animation_payload(image_id) == b"image-bytes"
        expected = external_path if has_external_seven_zip else bundled
        assert [(path, args[0]) for path, args, _ in calls] == [(str(expected), "l"), (str(expected), "x")]
    finally:
        source.close()
        backends.close()


@pytest.mark.parametrize("suffix", [".7z", ".cb7"])
@pytest.mark.parametrize("relist", [False, True], ids=["first-list", "after-external-success"])
def test_explicit_external_7zip_empty_response_falls_back_for_listing_and_read(
    tmp_path, monkeypatch, bundled_cli, suffix, relist,
):
    bundled, calls = bundled_cli
    archive = tmp_path / ("book" + suffix)
    archive.write_bytes(bytes.fromhex("377abcaf271c0003"))
    winrar = FakeBackend("winrar")
    seven_zip = SevenZipBackend()
    external_commands = []
    output = b"Path = book.7z\nType = 7z\n----------\n" if relist else b"\xef\xbb\xbf\r\n"

    def run_external(arguments, **kwargs):
        external_commands.append(arguments[0])
        return SevenZipProcessResult(tuple(arguments), 0, output, b"", 0.0)

    monkeypatch.setattr(seven_zip, "_run", run_external)
    backends = registry(
        winrar, seven_zip, kinds={suffix: "winrar"}, preference="seven_zip", bundled_seven_zip_path=bundled,
    )
    backend = backends.backend_for_path(archive)
    if relist:
        assert backend.list_entries(str(archive)).archive_type == "7z"
        assert calls == []
        output = b"\xef\xbb\xbf\r\n"
    source = SevenZipImageSource(archive, backend=backend)
    try:
        image_id, = source.list_images()
        assert source.read_animation_payload(image_id) == b"image-bytes"
        assert external_commands == ["l"] * (2 if relist else 1)
        assert [(path, args[0]) for path, args, _ in calls] == [(str(bundled), "l"), (str(bundled), "x")]
        assert winrar.list_calls == winrar.read_calls == 0
    finally:
        source.close()
        backends.close()


@pytest.mark.parametrize("details", [b"", b"Path = notes.txt\nSize = 2\nEncrypted = -\n"])
def test_real_7zip_listing_without_images_does_not_fall_back(tmp_path, monkeypatch, bundled_cli, details):
    bundled, calls = bundled_cli
    archive = tmp_path / "book.7z"
    archive.write_bytes(bytes.fromhex("377abcaf271c0003"))
    seven_zip = SevenZipBackend()
    output = b"Path = book.7z\nType = 7z\nSolid = -\n----------\n" + details
    monkeypatch.setattr(seven_zip, "_run", lambda *a, **kw: SevenZipProcessResult((), 0, output, b"", 0.0))
    with pytest.raises(ImageSourceError) as error:
        backends = registry(FakeBackend("winrar"), seven_zip, kinds={}, preference="seven_zip",
                            bundled_seven_zip_path=bundled)
        SevenZipImageSource(archive, backend=backends.backend_for_path(archive))
    assert error.value.code == "no_images"
    assert calls == []


@pytest.mark.parametrize("suffix", [".7z", ".cb7", ".rar", ".cbr"])
def test_rar_in_supported_suffixes_keeps_rar_console(tmp_path, monkeypatch, bundled_cli, suffix):
    bundled, calls = bundled_cli
    archive = tmp_path / ("book" + suffix)
    archive.write_bytes(bytes.fromhex("526172211a0700"))
    winrar = WinRARBackend(archive_extension=suffix)

    def run_rar(arguments, **kwargs):
        output = b"01.png\n" if arguments[0] == "lb" else b"image-bytes"
        return WinRARProcessResult(tuple(arguments), 0, output, b"", 0.0)

    monkeypatch.setattr(winrar, "_run", run_rar)
    seven_zip = FakeBackend("external_7zip")
    backends = registry(winrar, seven_zip, kinds={suffix: "winrar"}, bundled_seven_zip_path=bundled)
    source = SevenZipImageSource(archive, backend=backends.backend_for_path(archive))
    try:
        assert source.listing.archive_type == "RAR"
        assert source.read_animation_payload("01.png") == b"image-bytes"
        assert seven_zip.list_calls == 0
        assert calls == []
    finally:
        source.close()
        backends.close()


def test_7z_format_probe_keeps_cancellation_terminal(tmp_path, monkeypatch, bundled_cli):
    bundled, calls = bundled_cli
    archive = tmp_path / "book.7z"
    archive.write_bytes(bytes.fromhex("377abcaf271c0003"))
    winrar = WinRARBackend()
    monkeypatch.setattr(winrar, "_run", lambda *a, **kw: pytest.fail("started a cancelled RAR listing"))
    seven_zip = FakeBackend("external_7zip")
    backends = registry(winrar, seven_zip, kinds={".7z": "winrar"}, bundled_seven_zip_path=bundled)
    token = Event()
    token.set()
    with pytest.raises(ArchiveBackendError) as error:
        backends.backend_for_path(archive).list_entries(str(archive), cancel_token=token)
    assert error.value.code is ArchiveErrorCode.PROCESS_CANCELLED
    assert seven_zip.list_calls == 0
    assert calls == []


@pytest.mark.parametrize("suffix", [".rar", ".cbr", ".zip", ".cbz"])
def test_bundled_cli_is_never_selected_for_other_formats(bundled_cli, suffix):
    executable, calls = bundled_cli
    archive = "book" + suffix
    selected = registry(
        FakeBackend("winrar", ArchiveErrorCode.BACKEND_NOT_FOUND),
        FakeBackend("external_7zip", ArchiveErrorCode.BACKEND_NOT_FOUND),
        kinds={}, bundled_seven_zip_path=executable,
    ).backend_for_path(archive)
    if suffix in {".rar", ".cbr"}:
        assert selected is not None
        with pytest.raises(ArchiveBackendError) as error:
            selected.list_entries(archive)
        assert error.value.code is ArchiveErrorCode.BACKEND_NOT_FOUND
    else:
        assert selected is None
    assert calls == []


@pytest.mark.parametrize("failure", [
    ArchiveErrorCode.ARCHIVE_NOT_FOUND, ArchiveErrorCode.CORRUPT_ARCHIVE,
    ArchiveErrorCode.PASSWORD_REQUIRED, ArchiveErrorCode.PROCESS_CANCELLED,
    ArchiveErrorCode.PROCESS_TIMEOUT, ArchiveErrorCode.INVALID_OUTPUT,
])
def test_bundled_cli_preserves_external_archive_errors(bundled_cli, failure):
    executable, calls = bundled_cli
    selected = registry(
        FakeBackend("winrar", ArchiveErrorCode.UNSUPPORTED_ARCHIVE),
        FakeBackend("external_7zip", failure), kinds={},
        bundled_seven_zip_path=executable,
    ).backend_for_path("book.7z")
    assert selected is not None
    with pytest.raises(ArchiveBackendError) as error:
        selected.list_entries("book.7z")
    assert error.value.code is failure
    assert calls == []


def test_missing_bundle_does_not_replace_external_failure(bundled_cli):
    executable, calls = bundled_cli
    executable.unlink()
    selected = registry(
        FakeBackend("winrar", ArchiveErrorCode.UNSUPPORTED_ARCHIVE),
        FakeBackend("external_7zip"), kinds={}, preference="winrar",
        bundled_seven_zip_path=executable,
    ).backend_for_path("book.7z")
    assert selected is not None
    with pytest.raises(ArchiveBackendError) as error:
        selected.list_entries("book.7z")
    assert error.value.code is ArchiveErrorCode.UNSUPPORTED_ARCHIVE
    assert calls == []
