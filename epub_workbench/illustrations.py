from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from PIL import Image

from .paths import crop_dir, metadata_path, page_dir


def page_images(work_dir: Path) -> list[Path]:
    return sorted(page_dir(work_dir).glob("page-*.jpg"))


def page_number(path: Path) -> int:
    suffix = path.stem.rsplit("-", 1)[-1]
    return int(suffix) if suffix.isdigit() else 0


def load_items(work_dir: Path) -> list[dict[str, Any]]:
    path = metadata_path(work_dir)
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []


def save_items(work_dir: Path, items: list[dict[str, Any]]) -> None:
    path = metadata_path(work_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(items, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def next_crop_name(items: list[dict[str, Any]], page: int, work_dir: Path) -> tuple[str, str]:
    index = 1 + sum(1 for item in items if int(item.get("page") or 0) == page)
    while True:
        item_id = f"p{page:04d}-manual-fig{index}"
        filename = f"{item_id}.jpg"
        if not (crop_dir(work_dir) / filename).exists():
            return item_id, filename
        index += 1


def crop_and_save(source: Path, bbox: list[int], work_dir: Path, items: list[dict[str, Any]]) -> None:
    page = page_number(source)
    item_id, filename = next_crop_name(items, page, work_dir)
    out_dir = crop_dir(work_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / filename
    with Image.open(source) as image:
        width, height = image.size
        x0, y0, x1, y1 = bbox
        x0 = max(0, min(width, x0))
        y0 = max(0, min(height, y0))
        x1 = max(0, min(width, x1))
        y1 = max(0, min(height, y1))
        if x1 - x0 < 12 or y1 - y0 < 12:
            raise ValueError("Selection is too small")
        image.crop((x0, y0, x1, y1)).save(out, "JPEG", quality=92)
    items.append({"id": item_id, "page": page, "bbox": [x0, y0, x1, y1], "file": filename, "path": str(out)})
    items.sort(key=lambda item: (int(item.get("page") or 0), str(item.get("file") or "")))
    save_items(work_dir, items)


def delete_item(work_dir: Path, item_id: str) -> None:
    kept = []
    removed: list[str] = []
    for item in load_items(work_dir):
        if item.get("id") == item_id:
            removed.append(Path(str(item.get("path") or item.get("file") or "")).name)
        else:
            kept.append(item)
    for name in removed:
        path = crop_dir(work_dir) / name
        if path.exists():
            path.unlink()
    save_items(work_dir, kept)


def rect_bbox(canvas_json: dict[str, Any] | None, original_size: tuple[int, int], shown_size: tuple[int, int]) -> list[int] | None:
    if not canvas_json:
        return None
    rects = [obj for obj in canvas_json.get("objects") or [] if obj.get("type") == "rect"]
    if not rects:
        return None
    rect = rects[-1]
    left = float(rect.get("left") or 0)
    top = float(rect.get("top") or 0)
    width = float(rect.get("width") or 0) * float(rect.get("scaleX") or 1)
    height = float(rect.get("height") or 0) * float(rect.get("scaleY") or 1)
    if width <= 0 or height <= 0:
        return None
    sx = original_size[0] / shown_size[0]
    sy = original_size[1] / shown_size[1]
    return [round(left * sx), round(top * sy), round((left + width) * sx), round((top + height) * sy)]
