from __future__ import annotations

import argparse
import os
import shutil
from pathlib import Path
from typing import Any

import convert_pdf_to_epub_general as general
from PIL import Image

from .config import default_settings, load_web_config, yaml_from_settings
from .illustrations import crop_and_save, delete_item, load_items, page_images, page_number, rect_bbox
from .index_generator import generate_and_save_index
from .paths import crop_dir, metadata_path, page_dir, uploaded_index_path, uploaded_pdf_path, web_config_path
from .pipeline import command_args, run_step
from .streamlit_compat import patch_drawable_canvas_streamlit_image_api


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Streamlit workbench for PDF to EPUB conversion.")
    parser.add_argument("--work-dir", type=Path, default=Path("_gemini_epub_work"))
    return parser.parse_args()


def render_setup_tab(st: Any, work_dir: Path) -> None:
    work_dir.mkdir(parents=True, exist_ok=True)
    settings = default_settings(load_web_config(work_dir))
    pdf_path = uploaded_pdf_path(work_dir)
    index_path = uploaded_index_path(work_dir)

    left, right = st.columns([1, 1], vertical_alignment="top")
    with left:
        st.subheader("PDF")
        uploaded = st.file_uploader("PDFアップロード", type=["pdf"], help="EPUB化する元PDFです。保存先は work-dir/uploaded.pdf です。")
        if uploaded is not None:
            pdf_path.write_bytes(uploaded.getvalue())
            st.success(f"保存しました: {pdf_path}")
        if pdf_path.exists():
            st.write(f"現在のPDF: `{pdf_path}`")

        st.subheader("目次 / index.md")
        st.caption("章・節タイトルと印刷ページ番号を書いたMarkdownです。章分け、目次リンク、section推定に使います。")

        index_gen_model = "gemini-3-flash-preview"

        if st.button("PDFから目次を自動生成", type="primary", disabled=not pdf_path.exists()):
            if not pdf_path.exists():
                st.error("先にPDFをアップロードしてください。")
            elif not os.environ.get("GEMINI_API_KEY") and not os.environ.get("GOOGLE_API_KEY"):
                st.error("Gemini API key が設定されていません。OCRタブで入力するか、環境変数 GEMINI_API_KEY を設定してください。")
            else:
                progress_placeholder = st.empty()
                try:
                    def _cb(msg: str) -> None:
                        progress_placeholder.info(msg)

                    generate_and_save_index(pdf_path, index_path, model=index_gen_model, progress_callback=_cb)
                    progress_placeholder.success(f"目次を生成・保存しました: {index_path}")
                    st.rerun()
                except Exception as exc:
                    progress_placeholder.error(f"目次生成に失敗しました: {exc}")

        index_upload = st.file_uploader(
            "または手動でアップロード",
            type=["md", "txt"],
            help="自動生成の代わりに手動でindex.mdをアップロードする場合はこちらを使います。",
        )
        if index_upload is not None:
            index_path.write_text(index_upload.getvalue().decode("utf-8"), encoding="utf-8")
            st.success(f"保存しました: {index_path}")
        if index_path.exists():
            st.write(f"現在の目次: `{index_path}`")
            with st.expander("目次の内容を確認", expanded=False):
                st.code(index_path.read_text(encoding="utf-8"), language="markdown")

    with right:
        st.subheader("書誌情報")
        with st.form("book-settings"):
            title = st.text_input("タイトル", value=str(settings["title"]), help="EPUBメタデータの dc:title と表示タイトルに入ります。")
            subtitle = st.text_input("サブタイトル", value=str(settings["subtitle"]), help="設定として保存します。現在のEPUB出力では主に管理用です。")
            edition = st.text_input("版", value=str(settings["edition"]), help="EPUBメタデータの edition meta に入ります。")
            creator = st.text_input("著者", value=str(settings["creator"]), help="EPUBメタデータの dc:creator に入ります。")
            contributors = st.text_area(
                "協力者/訳者など（1行1名）",
                value=str(settings["contributors"]),
                height=100,
                help="EPUBメタデータの dc:contributor に1行ずつ入ります。",
            )
            publisher = st.text_input("出版社", value=str(settings["publisher"]), help="EPUBメタデータの dc:publisher に入ります。")
            date = st.text_input("日付", value=str(settings["date"]), help="EPUBメタデータの dc:date に入ります。例: 2015-04")
            isbn = st.text_input("ISBN", value=str(settings["isbn"]), help="EPUBメタデータの identifier として urn:isbn:... 形式で入ります。")
            source_title = st.text_input("原著/シリーズ名", value=str(settings["source_title"]), help="belongs-to-collection meta に入ります。不要なら空で構いません。")
            language = st.text_input("言語", value=str(settings["language"]), help="EPUBの xml:lang と dc:language に使います。日本語なら ja。")

            st.subheader("OCR/組版")
            model = st.text_input("Gemini model", value=str(settings["model"]), help="Gemini Batch APIでOCRに使うモデル名です。")
            dpi = st.number_input(
                "DPI",
                min_value=100,
                max_value=400,
                value=int(settings["dpi"]),
                step=10,
                help="PDFページをOCR用JPEGに変換するときの解像度です。高いほど読み取りやすい一方、画像サイズと処理コストが増えます。",
            )
            batch_input_mode = st.selectbox(
                "Batch input mode",
                ["inline", "files"],
                index=0 if settings["batch_input_mode"] == "inline" else 1,
                help="inline は画像をJSONLに埋め込みます。files はGemini Files APIへアップロードして参照します。",
            )
            printed_page_offset = st.number_input(
                "印刷ページとスキャンページの差",
                value=int(settings["printed_page_offset"]),
                step=1,
                help="目次の印刷ページ番号からPDF上のスキャンページ番号を推定する補正値です。例: 印刷ページ41がPDFの69ページ目なら 28。章分けと目次リンクに影響します。",
            )
            writing_mode = st.selectbox(
                "縦書き/横書き",
                ["vertical-rl", "horizontal-tb"],
                index=0 if str(settings["writing_mode"]).startswith("vertical") else 1,
                help="EPUB本文CSSの writing-mode と spine のページ送り方向に影響します。OCRプロンプト自体はこの指定に依存しません。",
            )
            page_progression_direction = "rtl" if writing_mode.startswith("vertical") else "ltr"
            text_orientation = st.selectbox(
                "text-orientation",
                ["mixed", "upright"],
                index=0 if settings["text_orientation"] == "mixed" else 1,
                help="縦書き時の英数字・記号の向きに影響します。通常は mixed、全文字を正立させたい場合は upright。",
            )
            font_family = st.text_input("font-family", value=str(settings["font_family"]), help="EPUBのCSS font-family に入ります。例: serif, sans-serif")
            cover_page = st.number_input(
                "表紙ページ",
                min_value=0,
                max_value=9999,
                value=int(settings["cover_page"]),
                help="EPUB表紙画像として使うPDFページ番号です。0にすると表紙なしになります。",
            )
            if st.form_submit_button("設定を保存", type="primary"):
                new_settings = {
                    "title": title,
                    "subtitle": subtitle,
                    "edition": edition,
                    "creator": creator,
                    "contributors": contributors,
                    "publisher": publisher,
                    "date": date,
                    "isbn": isbn,
                    "source_title": source_title,
                    "language": language,
                    "index_path": str(index_path if index_path.exists() else Path("index.md")),
                    "printed_page_offset": printed_page_offset,
                    "model": model,
                    "dpi": dpi,
                    "batch_input_mode": batch_input_mode,
                    "writing_mode": writing_mode,
                    "page_progression_direction": page_progression_direction,
                    "text_orientation": text_orientation,
                    "font_family": font_family,
                    "cover_page": cover_page,
                    "build_dir": "_epub_build",
                }
                web_config_path(work_dir).write_text(yaml_from_settings(new_settings), encoding="utf-8")
                st.success(f"保存しました: {web_config_path(work_dir)}")


def render_ocr_tab(st: Any, work_dir: Path) -> None:
    pdf_path = uploaded_pdf_path(work_dir)
    config_path = web_config_path(work_dir)
    if not pdf_path.exists() or not config_path.exists():
        st.warning("先にPDFをアップロードし、設定を保存してください。")
        return
    render_workers = st.slider("render workers", 1, 16, 8, help="PDFページ画像化とinline JSONL作成の並列数です。")
    upload_workers = st.slider("upload workers", 1, 16, 6, help="batch_input_mode=files のとき、Gemini Files APIへアップロードする並列数です。")
    args = command_args(pdf_path, work_dir, config_path, Path("book.epub"), render_workers, upload_workers)
    config = general.load_yaml(config_path)
    cols = st.columns(3)
    for step, label, col in [
        ("prepare", "1. 画像化・Batch入力作成", cols[0]),
        ("submit", "2. Gemini Batch送信", cols[1]),
        ("poll", "3. 結果取得", cols[2]),
    ]:
        if col.button(label, type="primary" if step == "prepare" else "secondary"):
            try:
                st.code(run_step(step, args, config) or "done", language="text")
            except Exception as exc:
                st.error(str(exc))
    st.subheader("状態")
    for path in [work_dir / "batch-input.jsonl", work_dir / "batch-state.json", work_dir / "results" / "pages"]:
        st.write(f"{'OK' if path.exists() else '--'} `{path}`")


def render_illustration_tab(st: Any, work_dir: Path, st_canvas: Any) -> None:
    pages = page_images(work_dir)
    st.subheader("挿絵範囲選択")
    st.caption(f"work-dir: {work_dir}")
    if not pages:
        st.error(f"ページ画像が見つかりません: {page_dir(work_dir)}")
        return

    if "page_index" not in st.session_state:
        st.session_state.page_index = 0
    st.session_state.page_index = min(max(0, int(st.session_state.page_index)), len(pages) - 1)

    with st.expander("保存先", expanded=False):
        st.write(f"保存先: `{crop_dir(work_dir)}`")
        st.write(f"メタデータ: `{metadata_path(work_dir)}`")

    controls = st.columns([1, 1, 1])
    selected_page = controls[0].number_input(
        "ページ",
        min_value=1,
        max_value=len(pages),
        value=int(st.session_state.page_index) + 1,
        step=1,
        help="表示して範囲選択するPDFスキャンページ番号です。",
    )
    st.session_state.page_index = int(selected_page) - 1
    max_width = controls[1].slider(
        "表示幅",
        min_value=500,
        max_value=1300,
        value=900,
        step=50,
        help="画面上のページ画像の表示幅です。保存される切り抜き座標は元画像サイズに変換されます。",
    )
    auto_next = controls[2].checkbox("保存後に次ページへ進む", value=True, help="範囲保存後に自動で次のページへ移動します。")

    source = pages[int(st.session_state.page_index)]
    page = page_number(source)
    items = load_items(work_dir)
    page_items = [item for item in items if int(item.get("page") or 0) == page]

    with Image.open(source) as original:
        original_size = original.size
        shown_width = min(max_width, original_size[0])
        shown_height = round(original_size[1] * shown_width / original_size[0])
        shown = original.resize((shown_width, shown_height))

    left, right = st.columns([3, 1], vertical_alignment="top")
    with left:
        st.subheader(f"page {page:04d}")
        canvas = st_canvas(
            fill_color="rgba(15, 118, 110, 0.12)",
            stroke_width=2,
            stroke_color="#0f766e",
            background_image=shown,
            height=shown_height,
            width=shown_width,
            drawing_mode="rect",
            display_toolbar=True,
            key=f"canvas-{page}-{shown_width}",
        )
    bbox = rect_bbox(canvas.json_data, original_size, (shown_width, shown_height))

    with right:
        st.subheader("選択範囲")
        if bbox:
            st.code(f"[{bbox[0]}, {bbox[1]}, {bbox[2]}, {bbox[3]}]", language="text")
            if st.button("この範囲を保存", type="primary"):
                try:
                    crop_and_save(source, bbox, work_dir, items)
                    st.success("保存しました")
                    if auto_next and int(st.session_state.page_index) < len(pages) - 1:
                        st.session_state.page_index += 1
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))
        else:
            st.info("画像上で矩形をドラッグしてください。")

        st.subheader("保存済み")
        if not page_items:
            st.write("このページにはまだありません。")
        for item in page_items:
            name = str(item.get("file") or "")
            st.write(name)
            img = crop_dir(work_dir) / Path(name).name
            if img.exists():
                st.image(str(img), width="stretch")
            if st.button("削除", key=f"delete-{item.get('id')}"):
                delete_item(work_dir, str(item.get("id") or ""))
                st.rerun()


def render_epub_tab(st: Any, work_dir: Path) -> None:
    pdf_path = uploaded_pdf_path(work_dir)
    config_path = web_config_path(work_dir)
    if not pdf_path.exists() or not config_path.exists():
        st.warning("先にPDFをアップロードし、設定を保存してください。")
        return
    output = Path(st.text_input("出力EPUB", value="book.epub", help="生成するEPUBファイルのパスです。"))
    args = command_args(pdf_path, work_dir, config_path, output)
    config = general.load_yaml(config_path)
    if st.button("EPUBを生成", type="primary"):
        try:
            st.code(run_step("build", args, config) or "done", language="text")
        except Exception as exc:
            st.error(str(exc))
    if output.exists():
        st.success(f"生成済み: {output}")
        st.download_button("EPUBをダウンロード", data=output.read_bytes(), file_name=output.name, mime="application/epub+zip")


def main() -> None:
    import streamlit as st
    from streamlit_drawable_canvas import st_canvas

    patch_drawable_canvas_streamlit_image_api()
    args = parse_args()
    st.set_page_config(page_title="PDF to EPUB", layout="wide")
    st.title("PDF to EPUB")
    work_dir = Path(st.sidebar.text_input("work-dir", value=str(args.work_dir), help="作業ファイル、ページ画像、Batch結果、手動切り抜き、Web設定を置くディレクトリです。"))
    api_key = st.sidebar.text_input(
        "Gemini API key",
        type="password",
        help="Gemini APIに接続するために使います。環境変数 GEMINI_API_KEY として一時設定します。",
    )
    if api_key:
        os.environ["GEMINI_API_KEY"] = api_key
    if st.sidebar.button("book-config.example.yaml をコピー"):
        source = Path("book-config.example.yaml")
        if source.exists():
            work_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, web_config_path(work_dir))
            st.sidebar.success("コピーしました")

    tab_setup, tab_ocr, tab_illustrations, tab_epub = st.tabs(["PDF/設定", "OCR Batch", "挿絵抽出", "EPUB生成"])
    with tab_setup:
        render_setup_tab(st, work_dir)
    with tab_ocr:
        render_ocr_tab(st, work_dir)
    with tab_illustrations:
        render_illustration_tab(st, work_dir, st_canvas)
    with tab_epub:
        render_epub_tab(st, work_dir)
