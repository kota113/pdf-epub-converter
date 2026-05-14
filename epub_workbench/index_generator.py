"""PDFからGemini API（非バッチ）を使って目次index.mdを生成するモジュール。"""
from __future__ import annotations

import os
import time
from pathlib import Path

from google import genai
from google.genai import types


INDEX_GENERATION_PROMPT = """\
あなたはスキャンされた書籍のPDFから、目次を抽出する専門家です。

このPDFの目次ページを見つけ、以下のMarkdown形式で目次を出力してください。

出力形式:
- 章タイトル（印刷ページ番号）
  - 節タイトル（印刷ページ番号）
    - 小節タイトル（印刷ページ番号）

ルール:
- 「目次」「Contents」などの見出し自体は含めないでください。
- 章・節・小節の階層をインデント（スペース2つ）で表現してください。
- ページ番号は印刷ページ番号（本文中のページ番号）を使ってください。PDFの物理ページ番号ではありません。
- ページ番号が数字でない場合（ローマ数字など）はそのまま記載してください（例: （i）、（vii））。
- ページ番号は全角括弧（）で囲んでください。
- タイトルと括弧の間にスペースは入れないでください。
- 目次に記載がない項目は追加しないでください。
- 目次が複数ページにわたる場合はすべて抽出してください。
- Markdownのコードブロック（```）は使わず、プレーンテキストで出力してください。
- 出力は目次のMarkdownのみとし、説明文は一切加えないでください。
"""


def _require_api_key() -> None:
    if not os.environ.get("GEMINI_API_KEY") and not os.environ.get("GOOGLE_API_KEY"):
        raise RuntimeError("GEMINI_API_KEY または GOOGLE_API_KEY を環境変数に設定してください。")


def _client() -> genai.Client:
    _require_api_key()
    return genai.Client(api_key=os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"))


def generate_index_from_pdf(
    pdf_path: Path,
    model: str = "gemini-3-flash-preview",
    *,
    progress_callback: object = None,
) -> str:
    """PDFをGemini APIにアップロードして目次Markdownを生成して返す。

    Args:
        pdf_path: アップロードするPDFファイルのパス。
        model: 使用するGeminiモデル名。
        progress_callback: 進捗をユーザーに伝えるための任意のコールバック関数（文字列を引数に取る）。

    Returns:
        生成された目次Markdown文字列。
    """
    def _progress(msg: str) -> None:
        if callable(progress_callback):
            progress_callback(msg)

    _require_api_key()
    c = _client()

    _progress(f"PDFをGemini Files APIにアップロード中: {pdf_path.name} ...")
    uploaded = c.files.upload(
        file=pdf_path,
        config={"mime_type": "application/pdf", "display_name": pdf_path.name},
    )
    _progress(f"アップロード完了: {uploaded.name}")

    # ファイルがACTIVEになるまで待機
    _progress("ファイルの処理を待機中...")
    for _ in range(30):
        file_info = c.files.get(name=uploaded.name)
        state = str(getattr(file_info, "state", "")).upper()
        if "ACTIVE" in state:
            break
        if "FAILED" in state:
            raise RuntimeError(f"Gemini Files APIでのファイル処理に失敗しました: {file_info}")
        time.sleep(2)
    else:
        raise RuntimeError("Gemini Files APIでのファイル処理がタイムアウトしました。")

    _progress(f"Gemini ({model}) で目次を抽出中...")
    response = c.models.generate_content(
        model=model,
        contents=[
            types.Part.from_uri(file_uri=uploaded.uri, mime_type="application/pdf"),
            INDEX_GENERATION_PROMPT,
        ],
    )

    result = response.text.strip() if response.text else ""

    # アップロードしたファイルを削除
    try:
        c.files.delete(name=uploaded.name)
    except Exception:
        pass

    _progress("目次の生成が完了しました。")
    return result


def generate_and_save_index(
    pdf_path: Path,
    index_path: Path,
    model: str = "gemini-3-flash-preview",
    *,
    progress_callback: object = None,
) -> Path:
    """PDFから目次を生成してindex_pathに保存する。

    Args:
        pdf_path: アップロードするPDFファイルのパス。
        index_path: 保存先のindex.mdファイルパス。
        model: 使用するGeminiモデル名。
        progress_callback: 進捗をユーザーに伝えるための任意のコールバック関数（文字列を引数に取る）。

    Returns:
        保存したファイルのパス。
    """
    content = generate_index_from_pdf(pdf_path, model, progress_callback=progress_callback)
    index_path.parent.mkdir(parents=True, exist_ok=True)
    index_path.write_text(content, encoding="utf-8")
    return index_path
