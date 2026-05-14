from __future__ import annotations

import argparse
import html
import json
import mimetypes
import os
import re
import shutil
import time
import uuid
import zipfile
from pathlib import Path
from typing import Any

import convert_pdf_to_epub_non_oriented as base
from epub_workbench.index_generator import generate_and_save_index


def parse_scalar(value: str) -> Any:
    value = value.strip()
    if value in {"", "null", "Null", "NULL", "~"}:
        return None
    if value in {"true", "True", "TRUE"}:
        return True
    if value in {"false", "False", "FALSE"}:
        return False
    if (value.startswith('"') and value.endswith('"')) or (
        value.startswith("'") and value.endswith("'")
    ):
        return value[1:-1]
    if value.startswith("[") and value.endswith("]"):
        inner = value[1:-1].strip()
        if not inner:
            return []
        return [parse_scalar(part.strip()) for part in inner.split(",")]
    if re.fullmatch(r"-?\d+", value):
        return int(value)
    return value


def load_yaml(path: Path) -> dict[str, Any]:
    try:
        import yaml  # type: ignore
    except ImportError:
        return load_simple_yaml(path)
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise SystemExit(f"YAML root must be a mapping: {path}")
    return data


def load_simple_yaml(path: Path) -> dict[str, Any]:
    """Small YAML subset parser for this config file.

    Supports nested mappings, dash lists, scalar values, and literal block
    strings with "|". If PyYAML is installed, load_yaml uses that instead.
    """
    lines = path.read_text(encoding="utf-8").splitlines()
    root: dict[str, Any] = {}
    stack: list[tuple[int, Any]] = [(-1, root)]
    index = 0
    while index < len(lines):
        raw = lines[index]
        index += 1
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        text = raw.strip()
        while stack and indent <= stack[-1][0]:
            stack.pop()
        parent = stack[-1][1]
        if text.startswith("- "):
            if not isinstance(parent, list):
                raise SystemExit(f"List item without list parent in {path}: {raw}")
            parent.append(parse_scalar(text[2:]))
            continue
        key, sep, value = text.partition(":")
        if not sep:
            raise SystemExit(f"Invalid YAML line in {path}: {raw}")
        key = key.strip()
        value = value.strip()
        if value == "|":
            block_indent = None
            parts: list[str] = []
            while index < len(lines):
                block_raw = lines[index]
                block_text = block_raw.strip()
                block_indent_candidate = len(block_raw) - len(block_raw.lstrip(" "))
                if block_text and block_indent_candidate <= indent:
                    break
                index += 1
                if block_indent is None and block_text:
                    block_indent = block_indent_candidate
                strip_at = block_indent if block_indent is not None else indent + 2
                parts.append(block_raw[strip_at:] if len(block_raw) >= strip_at else "")
            parent[key] = "\n".join(parts).rstrip("\n")
            continue
        if value:
            parent[key] = parse_scalar(value)
            continue
        next_is_list = False
        for lookahead in lines[index:]:
            if not lookahead.strip() or lookahead.lstrip().startswith("#"):
                continue
            next_is_list = lookahead.strip().startswith("- ")
            break
        container: dict[str, Any] | list[Any] = [] if next_is_list else {}
        parent[key] = container
        stack.append((indent, container))
    return root


def cfg_get(config: dict[str, Any], path: str, default: Any = None) -> Any:
    current: Any = config
    for part in path.split("."):
        if not isinstance(current, dict) or part not in current:
            return default
        current = current[part]
    return current


def metadata_from_config(config: dict[str, Any]) -> dict[str, Any]:
    metadata = dict(cfg_get(config, "metadata", {}) or {})
    if "author" in metadata and "creator" not in metadata:
        metadata["creator"] = metadata["author"]
    metadata.setdefault("title", "Untitled")
    metadata.setdefault("creator", "")
    metadata.setdefault("language", "ja")
    contributors = metadata.get("contributors", [])
    if contributors is None:
        contributors = []
    if isinstance(contributors, str):
        contributors = [contributors]
    metadata["contributors"] = contributors
    return metadata


def configured_prompt(config: dict[str, Any]) -> str:
    prompt = cfg_get(config, "ocr.prompt")
    return str(prompt).strip() if prompt else base.PROMPT


def epub_css(writing_mode: str, text_orientation: str, font_family: str) -> str:
    is_vertical = writing_mode.startswith("vertical")
    heading_margin = "0 0 0 1.4em" if is_vertical else "1.2em 0 0.7em 0"
    toc_margin = "0 0 0 1.2em" if is_vertical else "0 0 0 1.2em"
    return f"""html, body {{
  writing-mode: {writing_mode};
  -epub-writing-mode: {writing_mode};
  line-break: strict;
  -epub-line-break: strict;
  word-break: normal;
  -epub-word-break: normal;
  overflow-wrap: normal;
}}
body {{
  font-family: {font_family};
  line-height: 1.65;
  margin: 5%;
  text-orientation: {text_orientation};
  text-align: start;
  text-align-last: start;
  -webkit-text-align-last: start;
}}
h1, h2 {{
  break-before: page;
  font-size: 1.35em;
  margin: {heading_margin};
  text-align: start;
  text-align-last: start;
}}
h2 {{
  font-size: 1.15em;
}}
p {{
  margin: 0;
  text-indent: 1em;
  line-break: strict;
  -epub-line-break: strict;
  word-break: normal;
  -epub-word-break: normal;
  overflow-wrap: normal;
  text-align: start;
  text-align-last: start;
  -webkit-text-align-last: start;
}}
figure {{
  break-inside: avoid;
  margin: 0 1.5em;
  text-align: center;
}}
.book-toc ol {{
  margin: {toc_margin};
  padding: 0;
}}
.book-toc li {{
  margin: 0 0 0.25em 0;
}}
img {{
  max-height: 100%;
  max-width: 100%;
  height: auto;
  width: auto;
}}
"""


def opf_metadata(metadata: dict[str, Any], title: str, author: str) -> str:
    parts = [
        f"<dc:title>{html.escape(title)}</dc:title>",
        f"<dc:creator>{html.escape(author)}</dc:creator>",
    ]
    if metadata.get("isbn"):
        parts.insert(
            0,
            f'<dc:identifier id="isbn">urn:isbn:{html.escape(str(metadata["isbn"]))}</dc:identifier>',
        )
    for name in metadata.get("contributors", []):
        parts.append(f"<dc:contributor>{html.escape(str(name))}</dc:contributor>")
    for key, tag in (("publisher", "dc:publisher"), ("date", "dc:date"), ("language", "dc:language")):
        value = metadata.get(key)
        if value:
            parts.append(f"<{tag}>{html.escape(str(value))}</{tag}>")
    if metadata.get("source_title"):
        parts.append(
            f'<meta property="belongs-to-collection">{html.escape(str(metadata["source_title"]))}</meta>'
        )
    if metadata.get("edition"):
        parts.append(f'<meta name="edition" content="{html.escape(str(metadata["edition"]))}"/>')
    return "\n    ".join(parts)


def write_epub(
    work: Path,
    output: Path,
    title: str,
    author: str,
    metadata: dict[str, Any],
    cover_image: Path | None,
    chapters: list[tuple[str, list[dict[str, Any]], list[base.PageImage]]],
    index_entries: list[base.IndexEntry] | None,
    config: dict[str, Any],
) -> None:
    if work.exists():
        shutil.rmtree(work)
    meta_inf = work / "META-INF"
    oebps = work / "OEBPS"
    text_dir = oebps / "Text"
    image_dir = oebps / "Images"
    styles_dir = oebps / "Styles"
    meta_inf.mkdir(parents=True)
    text_dir.mkdir(parents=True)
    image_dir.mkdir(parents=True)
    styles_dir.mkdir(parents=True)

    writing_mode = str(cfg_get(config, "epub.writing_mode", "vertical-rl"))
    page_progression = str(cfg_get(config, "epub.page_progression_direction", "rtl"))
    text_orientation = str(cfg_get(config, "epub.text_orientation", "mixed"))
    font_family = str(cfg_get(config, "epub.font_family", "serif"))

    (work / "mimetype").write_text("application/epub+zip", encoding="utf-8")
    (meta_inf / "container.xml").write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles>
    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>
  </rootfiles>
</container>
""",
        encoding="utf-8",
    )
    (styles_dir / "style.css").write_text(
        epub_css(writing_mode, text_orientation, font_family), encoding="utf-8"
    )

    manifest_items = [
        '<item id="style" href="Styles/style.css" media-type="text/css"/>',
        '<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>',
    ]
    spine_items: list[str] = []
    copied_images: set[str] = set()
    index_entries = index_entries or []
    link_map = base.build_index_link_map(chapters, index_entries)
    generated_toc_html = base.index_entries_to_html(index_entries, link_map)

    if cover_image and cover_image.exists():
        cover_name = "cover.jpg"
        shutil.copy2(cover_image, image_dir / cover_name)
        manifest_items.append(
            '<item id="cover-image" href="Images/cover.jpg" media-type="image/jpeg" properties="cover-image"/>'
        )
        manifest_items.append(
            '<item id="cover" href="Text/cover.xhtml" media-type="application/xhtml+xml"/>'
        )
        spine_items.append('<itemref idref="cover"/>')
        cover_xhtml = f"""<?xml version="1.0" encoding="UTF-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="{html.escape(str(metadata.get("language", "ja")))}">
<head>
<title>{html.escape(title)}</title>
<style>body {{ margin: 0; text-align: center; writing-mode: horizontal-tb; }} img {{ max-width: 100%; height: auto; }}</style>
</head>
<body><figure><img src="../Images/cover.jpg" alt="Cover"/></figure></body>
</html>
"""
        (text_dir / "cover.xhtml").write_text(cover_xhtml, encoding="utf-8")

    for idx, (heading, pages, images) in enumerate(chapters, 1):
        chapter_name = f"chapter-{idx:04d}.xhtml"
        chapter_id = f"chap{idx}"
        spine_items.append(f'<itemref idref="{chapter_id}"/>')
        manifest_items.append(
            f'<item id="{chapter_id}" href="Text/{chapter_name}" media-type="application/xhtml+xml"/>'
        )
        parts = [
            '<?xml version="1.0" encoding="UTF-8"?>',
            f'<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="{html.escape(str(metadata.get("language", "ja")))}">',
            "<head>",
            f"<title>{html.escape(heading)}</title>",
            '<link rel="stylesheet" type="text/css" href="../Styles/style.css"/>',
            "</head><body>",
        ]
        if not base.is_generated_chapter_heading(heading):
            parts.append(f'<h1 id="{base.anchor_id("chapter", idx)}">{html.escape(heading)}</h1>')
        skipped_leading_heading = False
        section_index = 0
        for block_type, item in base.chapter_content_items(
            pages, images, heading, bool(generated_toc_html)
        ):
            if block_type == "toc":
                if generated_toc_html:
                    parts.append(generated_toc_html)
                continue
            if block_type == "image":
                image = item
                if not isinstance(image, base.PageImage):
                    continue
                if image.dst_name not in copied_images:
                    shutil.copy2(image.src, image_dir / image.dst_name)
                    copied_images.add(image.dst_name)
                    media_type = mimetypes.guess_type(image.dst_name)[0] or "image/jpeg"
                    manifest_items.append(
                        f'<item id="img{len(copied_images)}" href="Images/{image.dst_name}" media-type="{media_type}"/>'
                    )
                parts.append(
                    f'<figure><img src="../Images/{html.escape(image.dst_name)}" alt="Illustration"/>'
                )
                parts.append("</figure>")
                continue
            paragraph = str(item)
            if block_type == "heading":
                if not skipped_leading_heading and paragraph == heading:
                    skipped_leading_heading = True
                    continue
                section_index += 1
                parts.append(
                    f'<h2 id="{base.anchor_id("section", section_index)}">{html.escape(paragraph)}</h2>'
                )
            elif paragraph:
                parts.append(f"<p>{html.escape(paragraph)}</p>")
        parts.append("</body></html>")
        (text_dir / chapter_name).write_text("\n".join(parts), encoding="utf-8")

    nav_items = base.nav_entries_to_html(index_entries, link_map)
    if not nav_items:
        nav_items = "<ol>" + "".join(
            f'<li><a href="Text/chapter-{idx:04d}.xhtml">{html.escape(heading)}</a></li>'
            for idx, (heading, _pages, _images) in enumerate(chapters, 1)
        ) + "</ol>"
    nav = f"""<?xml version="1.0" encoding="UTF-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="{html.escape(str(metadata.get("language", "ja")))}">
<head><title>Table of Contents</title></head>
<body><nav epub:type="toc" id="toc"><h1>Table of Contents</h1>{nav_items}</nav></body>
</html>
"""
    (oebps / "nav.xhtml").write_text(nav, encoding="utf-8")

    uid = str(uuid.uuid4())
    cover_meta = '    <meta name="cover" content="cover-image"/>\n' if cover_image and cover_image.exists() else ""
    opf = f"""<?xml version="1.0" encoding="UTF-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="bookid">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:identifier id="bookid">urn:uuid:{uid}</dc:identifier>
    {opf_metadata(metadata, title, author)}
{cover_meta.rstrip()}
    <meta property="dcterms:modified">{time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}</meta>
  </metadata>
  <manifest>{''.join(manifest_items)}</manifest>
  <spine page-progression-direction="{html.escape(page_progression)}">{''.join(spine_items)}</spine>
</package>
"""
    (oebps / "content.opf").write_text(opf, encoding="utf-8")

    if output.exists():
        output.unlink()
    with zipfile.ZipFile(output, "w") as epub:
        epub.write(work / "mimetype", "mimetype", compress_type=zipfile.ZIP_STORED)
        for path in sorted(p for p in work.rglob("*") if p.is_file() and p.name != "mimetype"):
            epub.write(path, path.relative_to(work), compress_type=zipfile.ZIP_DEFLATED)


def apply_config(args: argparse.Namespace, config: dict[str, Any]) -> None:
    base.PROMPT = configured_prompt(config)
    metadata = metadata_from_config(config)
    base.BOOK_INFO = metadata
    args.model = args.model or str(cfg_get(config, "ocr.model", base.MODEL))
    args.index = args.index or Path(str(cfg_get(config, "index.path", "index.md")))
    args.printed_page_offset = (
        args.printed_page_offset
        if args.printed_page_offset is not None
        else int(cfg_get(config, "index.printed_page_offset", 0) or 0)
    )
    args.dpi = args.dpi if args.dpi is not None else int(cfg_get(config, "ocr.dpi", 220) or 220)
    args.batch_input_mode = args.batch_input_mode or str(
        cfg_get(config, "ocr.batch_input_mode", "inline")
    )


def build_epub(args: argparse.Namespace, config: dict[str, Any]) -> None:
    metadata = metadata_from_config(config)
    title = args.title or str(metadata.get("title") or "Untitled")
    author = args.author or str(metadata.get("creator") or "")
    work_root = args.work_dir
    image_dir = work_root / "page_images"
    if not image_dir.exists():
        base.render_pages(args.pdf, image_dir, args.dpi, args.render_workers)
    cover_page = cfg_get(config, "epub.cover_page", 1)
    cover_image = image_dir / f"page-{int(cover_page):04d}.jpg" if cover_page else None
    pages = base.load_page_results(work_root / "results" / "pages")
    page_images = base.load_manual_illustrations(work_root, len(pages))

    all_index_entries = base.parse_index(args.index)
    index_entries = base.resolve_index_scan_pages(
        all_index_entries,
        pages,
        args.printed_page_offset,
    )
    chapters = base.chapters_from_index(index_entries, pages, page_images)
    if not chapters:
        raise SystemExit(
            "Could not resolve chapters from the index. "
            "Provide a valid index.path and index.printed_page_offset before building."
        )
    write_epub(
        Path(str(cfg_get(config, "epub.build_dir", "_epub_build"))),
        args.output,
        title,
        author,
        metadata,
        cover_image,
        chapters,
        all_index_entries,
        config,
    )
    text_chars = sum(len(base.page_blocks_to_text(page)) for page in pages)
    image_count = sum(len(page_imgs) for page_imgs in page_images)
    print(f"pages: {len(pages)}")
    print(f"text characters: {text_chars}")
    print(f"manual illustrations: {image_count}")
    print(f"chapters: {len(chapters)}")
    if index_entries:
        print(f"index chapters: {len(index_entries)} from {args.index}")
    print(f"output: {args.output}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="General scanned PDF to EPUB converter using Gemini Batch API."
    )
    parser.add_argument("command", choices=("prepare", "submit", "poll", "build", "run", "generate-index"))
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("-o", "--output", type=Path, default=Path("book.epub"))
    parser.add_argument("--work-dir", type=Path, default=Path("_gemini_epub_work"))
    parser.add_argument("--title", default=None)
    parser.add_argument("--author", default=None)
    parser.add_argument("--index", type=Path, default=None)
    parser.add_argument("--printed-page-offset", type=int, default=None)
    parser.add_argument("--model", default=None)
    parser.add_argument("--dpi", type=int, default=None)
    parser.add_argument("--render-workers", type=int, default=min(8, os.cpu_count() or 4))
    parser.add_argument("--upload-workers", type=int, default=6)
    parser.add_argument("--crop-workers", type=int, default=min(8, os.cpu_count() or 4))
    parser.add_argument("--batch-input-mode", choices=("inline", "files"), default=None)
    parser.add_argument("--poll-interval", type=int, default=300)
    parser.add_argument("--index-model", default="gemini-3-flash-preview",
                        help="generate-index コマンドで使う Gemini モデル名。")
    parser.add_argument("--index-output", type=Path, default=None,
                        help="generate-index の出力先。省略時は --work-dir/index.md。")
    args = parser.parse_args()

    config = load_yaml(args.config)
    apply_config(args, config)
    args.config_snapshot = args.work_dir / "run-config.json"
    args.work_dir.mkdir(parents=True, exist_ok=True)
    args.config_snapshot.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    (args.work_dir / "prompt.txt").write_text(base.PROMPT, encoding="utf-8")

    if args.command == "prepare":
        base.prepare(args)
    elif args.command == "submit":
        base.submit(args)
    elif args.command == "poll":
        base.poll(args)
    elif args.command == "build":
        build_epub(args, config)
    elif args.command == "run":
        base.prepare(args)
        base.submit(args)
        while True:
            if base.download_batch_results(args.work_dir / "batch-state.json", args.work_dir / "results"):
                break
            time.sleep(args.poll_interval)
        build_epub(args, config)
    elif args.command == "generate-index":
        index_output = args.index_output or (args.work_dir / "index.md")
        def _print_progress(msg: str) -> None:
            print(msg)
        generate_and_save_index(args.pdf, index_output, model=args.index_model, progress_callback=_print_progress)
        print(f"index.md を保存しました: {index_output}")


if __name__ == "__main__":
    main()
