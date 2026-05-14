from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import convert_pdf_to_epub_general as general

from .paths import web_config_path


def quote_yaml(value: Any) -> str:
    if value is None:
        return '""'
    return json.dumps(str(value), ensure_ascii=False)


def yaml_from_settings(settings: dict[str, Any]) -> str:
    contributors = [
        name.strip() for name in str(settings.get("contributors") or "").splitlines() if name.strip()
    ]
    lines = [
        "metadata:",
        f"  title: {quote_yaml(settings.get('title'))}",
        f"  subtitle: {quote_yaml(settings.get('subtitle'))}",
        f"  edition: {quote_yaml(settings.get('edition'))}",
        f"  creator: {quote_yaml(settings.get('creator'))}",
        "  contributors:",
    ]
    lines.extend(f"    - {quote_yaml(name)}" for name in contributors) if contributors else lines.append('    - ""')
    lines.extend(
        [
            f"  publisher: {quote_yaml(settings.get('publisher'))}",
            f"  date: {quote_yaml(settings.get('date'))}",
            f"  isbn: {quote_yaml(settings.get('isbn'))}",
            f"  source_title: {quote_yaml(settings.get('source_title'))}",
            f"  language: {quote_yaml(settings.get('language') or 'ja')}",
            "",
            "index:",
            f"  path: {quote_yaml(settings.get('index_path') or 'index.md')}",
            f"  printed_page_offset: {int(settings.get('printed_page_offset') or 0)}",
            "",
            "ocr:",
            f"  model: {quote_yaml(settings.get('model') or general.base.MODEL)}",
            f"  dpi: {int(settings.get('dpi') or 220)}",
            f"  batch_input_mode: {quote_yaml(settings.get('batch_input_mode') or 'inline')}",
            "",
            "epub:",
            f"  writing_mode: {quote_yaml(settings.get('writing_mode') or 'vertical-rl')}",
            f"  page_progression_direction: {quote_yaml(settings.get('page_progression_direction') or 'rtl')}",
            f"  text_orientation: {quote_yaml(settings.get('text_orientation') or 'mixed')}",
            f"  font_family: {quote_yaml(settings.get('font_family') or 'serif')}",
            f"  pages_per_chapter: {int(settings.get('pages_per_chapter') or 12)}",
            f"  cover_page: {int(settings.get('cover_page') or 1)}",
            f"  build_dir: {quote_yaml(settings.get('build_dir') or '_epub_build')}",
            "",
        ]
    )
    return "\n".join(lines)


def default_settings(config: dict[str, Any] | None = None) -> dict[str, Any]:
    config = config or {}
    metadata = general.metadata_from_config(config) if config else general.metadata_from_config({})
    contributors = metadata.get("contributors") or []
    if isinstance(contributors, str):
        contributors = [contributors]
    return {
        "title": metadata.get("title", ""),
        "subtitle": metadata.get("subtitle", ""),
        "edition": metadata.get("edition", ""),
        "creator": metadata.get("creator", ""),
        "contributors": "\n".join(str(name) for name in contributors if name),
        "publisher": metadata.get("publisher", ""),
        "date": metadata.get("date", ""),
        "isbn": metadata.get("isbn", ""),
        "source_title": metadata.get("source_title", ""),
        "language": metadata.get("language", "ja"),
        "index_path": general.cfg_get(config, "index.path", "index.md"),
        "printed_page_offset": int(general.cfg_get(config, "index.printed_page_offset", 0) or 0),
        "model": general.cfg_get(config, "ocr.model", general.base.MODEL),
        "dpi": int(general.cfg_get(config, "ocr.dpi", 220) or 220),
        "batch_input_mode": general.cfg_get(config, "ocr.batch_input_mode", "inline"),
        "writing_mode": general.cfg_get(config, "epub.writing_mode", "vertical-rl"),
        "page_progression_direction": general.cfg_get(config, "epub.page_progression_direction", "rtl"),
        "text_orientation": general.cfg_get(config, "epub.text_orientation", "mixed"),
        "font_family": general.cfg_get(config, "epub.font_family", "serif"),
        "pages_per_chapter": int(general.cfg_get(config, "epub.pages_per_chapter", 12) or 12),
        "cover_page": int(general.cfg_get(config, "epub.cover_page", 1) or 1),
        "build_dir": general.cfg_get(config, "epub.build_dir", "_epub_build"),
    }


def load_web_config(work_dir: Path) -> dict[str, Any]:
    path = web_config_path(work_dir)
    if path.exists():
        return general.load_yaml(path)
    example = Path("book-config.example.yaml")
    if example.exists():
        return general.load_yaml(example)
    return {}
