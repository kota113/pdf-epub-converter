from __future__ import annotations

from pathlib import Path


def page_dir(work_dir: Path) -> Path:
    return work_dir / "page_images"


def crop_dir(work_dir: Path) -> Path:
    return work_dir / "manual_crops"


def metadata_path(work_dir: Path) -> Path:
    return work_dir / "manual-illustrations.json"


def web_config_path(work_dir: Path) -> Path:
    return work_dir / "web-config.yaml"


def uploaded_pdf_path(work_dir: Path) -> Path:
    return work_dir / "uploaded.pdf"


def uploaded_index_path(work_dir: Path) -> Path:
    return work_dir / "index.md"
