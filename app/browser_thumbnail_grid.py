"""Logical-pixel placement for the Browser's fixed-size thumbnail cells."""
from dataclasses import dataclass


THUMBNAIL_ARRANGEMENT_LABELS = {
    "uniform": "均一",
    "justify": "両端揃え",
    "left": "左揃え",
    "center": "中央揃え",
}
DEFAULT_THUMBNAIL_ARRANGEMENT = "justify"


def normalize_thumbnail_arrangement(value: object) -> str:
    return value if isinstance(value, str) and value in THUMBNAIL_ARRANGEMENT_LABELS else DEFAULT_THUMBNAIL_ARRANGEMENT


@dataclass(frozen=True)
class ThumbnailGrid:
    columns: int
    width: int
    height: int
    top: int

    def visible_rows(
        self, count: int, item_height: int, scroll: int, top: int, height: int,
    ) -> tuple[int, int] | None:
        if count <= 0 or height <= 0:
            return None
        first_y = scroll + top - self.top
        first_line = max(0, (first_y - item_height) // self.height + 1)
        last_line = (first_y + height - 1) // self.height
        first = first_line * self.columns
        if first_line > last_line or first >= count:
            return None
        return first, min(count, (last_line + 1) * self.columns) - 1


def arrange_thumbnail_grid(
    available_width: int, minimum_width: int, minimum_height: int, arrangement: str,
) -> ThumbnailGrid:
    # Qt's inclusive right edge lies one pixel inside the layout width.
    columns = max(1, (available_width - 1) // minimum_width)
    width = minimum_width
    if arrangement in ("uniform", "justify"):
        width = max(minimum_width, (available_width - 1) // columns)
    extra_y = width - minimum_width if arrangement == "uniform" else 0
    return ThumbnailGrid(columns, width, minimum_height + extra_y, extra_y // 2)
