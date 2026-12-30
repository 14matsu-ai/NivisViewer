"""Viewer filter values, named presets, and per-open application rules."""

from dataclasses import asdict, dataclass, replace
import math
import os
from pathlib import Path
from uuid import uuid4

from .i18n import tr


PRESETS = "viewer_image_filter_presets"
SLOTS = "viewer_image_filter_slots"
FOLDERS = "viewer_image_filter_folders"
SCOPE = "viewer_image_filter_scope"
LEGACY_PRESET = "legacy-image-adjustments"
FOLDER_FILTER_DISABLED = "disabled"

# Slider units are integers so saved values round-trip exactly through the UI.
FILTER_LIMITS = {
    "brightness": (10, 300, 100),
    "saturation": (0, 300, 100),
    "contrast": (10, 300, 100),
    "gamma": (10, 500, 100),
    "black": (0, 254, 0),
    "white": (1, 255, 255),
    "temperature": (-100, 100, 0),
}


@dataclass(frozen=True)
class ImageFilter:
    brightness: int = 100
    saturation: int = 100
    contrast: int = 100
    gamma: int = 100
    black: int = 0
    white: int = 255
    temperature: int = 0

    @classmethod
    def from_config(cls, raw):
        raw = raw if isinstance(raw, dict) else {}
        values = {}
        for key, (low, high, default) in FILTER_LIMITS.items():
            try:
                values[key] = min(high, max(low, int(raw.get(key, default))))
            except (ValueError, TypeError, OverflowError):
                values[key] = default
        values["white"] = max(values["black"] + 1, values["white"])
        return cls(**values)

    def with_value(self, key, value):
        if key == "black":
            value = min(value, self.white - 1)
        elif key == "white":
            value = max(value, self.black + 1)
        return replace(self, **{key: value})


ORIGINAL = ImageFilter()


@dataclass(frozen=True)
class FilterPreset:
    name: str
    values: ImageFilter


def filter_presets(config) -> dict[str, FilterPreset]:
    raw = config.get(PRESETS)
    if raw is None:
        legacy = {}
        for field in ("brightness", "contrast", "gamma"):
            try:
                factor = float(config.get(field, 1.0))
                if math.isfinite(factor):
                    legacy[field] = round(factor * 100)
            except (TypeError, ValueError, OverflowError):
                continue
        values = ImageFilter.from_config(legacy)
        if values != ORIGINAL:
            return {LEGACY_PRESET: FilterPreset(tr("従来の画像補正"), values)}
    if not isinstance(raw, dict):
        return {}
    return {
        key: FilterPreset(item["name"].strip(), ImageFilter.from_config(item.get("values")))
        for key, item in raw.items()
        if isinstance(key, str) and key and isinstance(item, dict)
        and isinstance(item.get("name"), str) and item["name"].strip()
    }


def save_filter_preset(config, name: str, values: ImageFilter, preset_id=None) -> str:
    presets = filter_presets(config)
    preset_id = preset_id if preset_id in presets else uuid4().hex
    presets[preset_id] = FilterPreset(name.strip(), values)
    config.apply({PRESETS: {key: asdict(item) for key, item in presets.items()}}, save=True)
    return preset_id


def filter_slots(config) -> dict[str, str]:
    raw = config.get(SLOTS)
    if not isinstance(raw, dict):
        return {}
    return {
        digit: preset for digit, preset in raw.items()
        if isinstance(digit, str) and len(digit) == 1 and digit in "123456789"
        and isinstance(preset, str)
    }


def assign_filter_slot(config, slot: int, preset_id: str | None) -> None:
    slots = filter_slots(config)
    if preset_id is None:
        slots.pop(str(slot), None)
    else:
        slots[str(slot)] = preset_id
    config.apply({SLOTS: slots}, save=True)


def filter_path_key(path: str | Path) -> str:
    return os.path.normcase(os.path.abspath(os.fspath(path)))


def folder_assignments(config) -> dict:
    raw = config.get(FOLDERS)
    return dict(raw) if isinstance(raw, dict) else {}


def folder_filter_rule(preset_id: str, *, recursive: bool) -> dict:
    if preset_id == FOLDER_FILTER_DISABLED:
        return {"disabled": True, "recursive": bool(recursive)}
    return {"preset": preset_id, "recursive": bool(recursive)}


def save_folder_filter_changes(config, changes: dict[str, dict | None]) -> None:
    if not changes:
        return
    rules = folder_assignments(config)
    for key, rule in changes.items():
        if rule is None:
            rules.pop(key, None)
        else:
            rules[key] = rule
    config.apply({FOLDERS: rules}, save=True)


def assign_folder_filter(config, path, preset_id, *, recursive=False) -> None:
    rule = None if preset_id is None else folder_filter_rule(preset_id, recursive=recursive)
    save_folder_filter_changes(config, {filter_path_key(path): rule})


def relocate_folder_filters(config, moves) -> None:
    rules = folder_assignments(config)
    updated = rules.copy()
    for source, destination in moves:
        old, new = filter_path_key(source), filter_path_key(destination)
        if old == new:
            continue
        for key, rule in rules.items():
            if key == old or key.startswith(old + os.sep):
                target = new + key[len(old):]
                if target not in updated:
                    updated[target] = rule
                    updated.pop(key, None)
    if updated != rules:
        config.apply({FOLDERS: updated}, save=True)


def remove_folder_filter_rules(config, paths) -> None:
    rules = folder_assignments(config)
    remaining = rules.keys() - {filter_path_key(path) for path in paths}
    if len(remaining) < len(rules):
        config.apply({FOLDERS: {key: rule for key, rule in rules.items() if key in remaining}}, save=True)


def folder_filter_for(config, folder: str | Path) -> str | None:
    location = Path(filter_path_key(folder))
    rules = folder_assignments(config)
    presets = filter_presets(config)
    for candidate in (location, *location.parents):
        rule = rules.get(str(candidate))
        if not isinstance(rule, dict):
            continue
        if candidate != location and rule.get("recursive") is not True:
            continue
        if rule.get("disabled") is True:
            return None
        preset_id = rule.get("preset")
        if isinstance(preset_id, str) and preset_id in presets:
            return preset_id
    return None


@dataclass
class _ApplicationFilter:
    selection: tuple[ImageFilter, str | None] | None = None


class ViewerFilterState:
    def __init__(self, config):
        self.config = config
        if not hasattr(config, "_application_image_filter"):
            config._application_image_filter = _ApplicationFilter()
        self.application = config._application_image_filter
        self.book_key: str | None = None
        self.values = ORIGINAL
        self.preset_id: str | None = None
        self.manual = False

    def open_book(self, path, *, folder) -> bool:
        key = filter_path_key(path)
        if key == self.book_key:
            return False
        self.book_key = key
        self.manual = self.application.selection is not None
        if self.application.selection is not None:
            self.values, self.preset_id = self.application.selection
        else:
            self.preset_id = folder_filter_for(self.config, folder)
            preset = filter_presets(self.config).get(self.preset_id)
            self.values = preset.values if preset is not None else ORIGINAL
        return True

    def apply(self, values, preset_id=None) -> None:
        self.values, self.preset_id = values, preset_id
        self.manual = True
        self.update_scope()

    def update_scope(self) -> None:
        if not self.manual:
            return
        self.application.selection = (
            (self.values, self.preset_id) if self.config.get(SCOPE) == "application" else None
        )

    def clear(self) -> None:
        self.values, self.preset_id = ORIGINAL, None
        self.manual = False
        self.application.selection = None
