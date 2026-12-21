from __future__ import annotations

from pathlib import Path

import pytest

from app.windows_file_association import FileAssociationResult, WindowsFileAssociationResolver
from app.winrar_backend import WinRARBackend
from app.winrar_locator import WinRARInfo, WinRARLocator
from app.winrar_process import WinRARProcessResult, WinRARProcessRunner


class FakeAssociationResolver:
    def __init__(self, result: FileAssociationResult) -> None:
        self.result = result
        self.calls: list[str] = []

    def resolve_archive_extension(self, extension: str) -> FileAssociationResult:
        self.calls.append(extension)
        return self.result

    def reset(self) -> None:
        pass


def successful_probe(path: str) -> WinRARInfo:
    return WinRARInfo(path, True, "7.13 x64", None)


def make_install(root: Path) -> tuple[Path, Path]:
    root.mkdir(parents=True)
    gui = root / "WinRAR.exe"
    cli = root / "UnRAR.exe"
    gui.write_bytes(b"gui")
    cli.write_bytes(b"cli")
    return gui, cli


def test_explicit_winrar_path_maps_to_official_console_cli(tmp_path: Path) -> None:
    gui, cli = make_install(tmp_path / "manual")
    locator = WinRARLocator(
        association_resolver=FakeAssociationResolver(
            FileAssociationResult(".rar", None, None, "association_not_found")
        ),  # type: ignore[arg-type]
        environment={},
        which=lambda _name: None,
        probe=successful_probe,
    )

    info = locator.locate(gui)

    assert info.available
    assert info.executable_path == str(cli)
    assert info.installation_executable_path == str(gui)
    assert info.discovery_source == "explicit"


@pytest.mark.parametrize("suffix", [".rar", ".cbr"])
def test_failed_unrar_version_uses_sibling_rar_for_listing_and_reading(
    tmp_path, monkeypatch, suffix,
):
    gui, unrar = make_install(tmp_path / "日本語 アプリ")
    rar = gui.with_name("Rar.exe")
    rar.touch()
    archive = tmp_path / ("本" + suffix)
    archive.touch()
    resolver = FakeAssociationResolver(FileAssociationResult(suffix, str(gui), "winrar"))
    locator = WinRARLocator(association_resolver=resolver, environment={}, which=lambda _: None)
    calls = []

    def run(self, arguments, **kwargs):
        executable = Path(self.executable_path)
        calls.append((executable, arguments[0]))
        if executable == unrar:
            return WinRARProcessResult((), 1, b"", b"", 0)
        assert executable == rar
        output = {"-iver": b"7.13", "lb": b"01.jpg\r\n", "p": b"image"}[arguments[0]]
        return WinRARProcessResult((), 0, output, b"", 0)

    monkeypatch.setattr(WinRARProcessRunner, "run", run)
    backend = WinRARBackend(locator=locator, archive_extension=suffix)
    listing = backend.list_entries(str(archive))
    assert backend.read_entry(str(archive), listing.entries[0].path) == b"image"
    assert calls == [(unrar, "-iver"), (rar, "-iver"), (rar, "lb"), (rar, "p")]
    assert locator.locate(extension=suffix) == backend.info
    assert backend.info.discovery_source == "association"
    assert backend.info.installation_executable_path == str(gui)
    assert resolver.calls == [suffix]


@pytest.mark.parametrize("source", ["standard", "path", "explicit"])
@pytest.mark.parametrize("unrar_status", ["good", "missing", "failed"])
def test_console_preference_within_installation(tmp_path, source, unrar_status):
    gui, unrar = make_install(tmp_path / "WinRAR")
    rar = gui.with_name("Rar.exe")
    rar.touch()
    if unrar_status == "missing":
        unrar.unlink()
    calls = []

    def probe(path):
        calls.append(Path(path))
        if Path(path) == unrar and unrar_status == "failed":
            return WinRARInfo(path, False, None, "bad version")
        return successful_probe(path)

    locator = WinRARLocator(
        association_resolver=FakeAssociationResolver(FileAssociationResult(".rar", None, None)),
        environment={"ProgramFiles": str(tmp_path)} if source == "standard" else {},
        which=lambda _: str(gui) if source == "path" else None,
        probe=probe,
    )
    info = locator.locate(gui if source == "explicit" else None)
    expected = {"good": [unrar], "missing": [rar], "failed": [unrar, rar]}[unrar_status]
    assert calls == expected
    assert info.executable_path == str(expected[-1])
    assert info.discovery_source == source
    calls.clear()
    assert locator.locate(rar).executable_path == str(rar)
    assert calls == [rar]


def test_both_consoles_fail_before_next_installation_without_duplicate_probes(tmp_path):
    gui, unrar = make_install(tmp_path / "WinRAR")
    rar = gui.with_name("Rar.exe")
    rar.touch()
    other_gui, other_cli = make_install(tmp_path / "other")
    calls = []

    def probe(path):
        calls.append(Path(path))
        if Path(path) == other_cli:
            return successful_probe(path)
        return WinRARInfo(path, False, None, "bad version")

    locator = WinRARLocator(
        association_resolver=FakeAssociationResolver(FileAssociationResult(".rar", str(gui), "winrar")),
        environment={"ProgramFiles": str(tmp_path)},
        which=lambda _: str(other_gui),
        probe=probe,
    )
    info = locator.locate()
    assert calls == [unrar, rar, other_cli]
    assert info.discovery_source == "path"
    assert info.executable_path == str(other_cli)


def test_association_precedes_standard_install(tmp_path: Path) -> None:
    associated_gui, associated_cli = make_install(tmp_path / "associated")
    standard_gui, _standard_cli = make_install(tmp_path / "Program Files" / "WinRAR")
    resolver = FakeAssociationResolver(
        FileAssociationResult(".rar", str(associated_gui), "winrar")
    )
    locator = WinRARLocator(
        association_resolver=resolver,  # type: ignore[arg-type]
        environment={"ProgramW6432": str(tmp_path / "Program Files")},
        which=lambda _name: None,
        probe=successful_probe,
    )

    info = locator.locate(extension=".rar")

    assert info.executable_path == str(associated_cli)
    assert info.installation_executable_path != str(standard_gui)
    assert info.discovery_source == "association"


def test_invalid_explicit_path_falls_back_to_automatic_detection(
    tmp_path: Path,
) -> None:
    gui, cli = make_install(tmp_path / "associated")
    locator = WinRARLocator(
        association_resolver=FakeAssociationResolver(
            FileAssociationResult(".rar", str(gui), "winrar")
        ),  # type: ignore[arg-type]
        environment={},
        which=lambda _name: None,
        probe=successful_probe,
    )

    info = locator.locate(tmp_path / "missing" / "WinRAR.exe")

    assert info.available
    assert info.executable_path == str(cli)


def test_program_files_x86_then_path_and_probe_failover(tmp_path: Path) -> None:
    _bad_gui, bad_cli = make_install(tmp_path / "x86" / "WinRAR")
    path_gui, path_cli = make_install(tmp_path / "path")
    locator = WinRARLocator(
        association_resolver=FakeAssociationResolver(
            FileAssociationResult(".rar", None, None, "association_not_found")
        ),  # type: ignore[arg-type]
        environment={"ProgramFiles(x86)": str(tmp_path / "x86")},
        which=lambda name: str(path_gui) if name == "WinRAR.exe" else None,
        probe=lambda path: WinRARInfo(
            path,
            path == str(path_cli),
            "7.13" if path == str(path_cli) else None,
            None if path == str(path_cli) else "bad",
        ),
    )

    info = locator.locate()

    assert info.executable_path == str(path_cli)
    assert bad_cli.exists()
    assert info.discovery_source == "path"


def test_results_are_cached_and_reset_redetects(tmp_path: Path) -> None:
    gui, _cli = make_install(tmp_path / "install")
    calls: list[str] = []
    locator = WinRARLocator(
        association_resolver=FakeAssociationResolver(
            FileAssociationResult(".rar", str(gui), "winrar")
        ),  # type: ignore[arg-type]
        environment={},
        which=lambda _name: None,
        probe=lambda path: calls.append(path) or successful_probe(path),
    )

    locator.locate()
    locator.locate()
    locator.locate(force=True)
    locator.reset()
    locator.locate()

    assert len(calls) == 3


def test_explicit_unrar_does_not_select_sibling_and_failed_refresh_is_not_cached(tmp_path):
    gui, unrar = make_install(tmp_path / "manual")
    gui.with_name("Rar.exe").touch()
    calls = []

    def probe(path):
        calls.append(Path(path))
        if len(calls) == 2:
            return WinRARInfo(path, False, None, "unavailable")
        return successful_probe(path)

    locator = WinRARLocator(
        association_resolver=FakeAssociationResolver(FileAssociationResult(".rar", None, None)),
        environment={}, which=lambda _: None, probe=probe,
    )
    assert locator.locate(unrar).available
    assert not locator.locate(unrar, force=True).available
    assert locator.locate(unrar).available
    assert calls == [unrar] * 3


def test_retry_after_associated_executable_was_temporarily_missing(tmp_path):
    unrar = tmp_path / "UnRAR.exe"
    resolver = WindowsFileAssociationResolver(
        query=lambda ext, verb: str(unrar), platform_name="win32",
    )
    locator = WinRARLocator(
        association_resolver=resolver, environment={}, which=lambda _: None, probe=successful_probe,
    )
    assert not locator.locate().available
    unrar.touch()
    assert locator.locate().executable_path == str(unrar)
