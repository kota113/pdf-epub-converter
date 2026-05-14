# epubBook

本をスキャンしたPDF から EPUB を作成するためのWebアプリです。  
CLI と Web UI の両方があります。

## できること

- PDF をページ画像に変換
- **Gemini API（非バッチ）で PDF から目次（index.md）を自動生成**
- Gemini Batch API で OCR
- 目次から章・節を復元
- 手動で挿絵範囲を切り抜き
- EPUB を生成

## 構成

- `convert_pdf_to_epub_general.py`
  - 汎用 CLI
  - YAML 設定を読み、OCR と EPUB 生成を実行します
- `streamlit_epub_workbench.py`
  - 統合 Web UI の起動用スクリプト
- `streamlit_manual_illustration_selector.py`
  - 互換性のための起動ラッパー
- `epub_workbench/`
  - Web UI と補助ロジックを分割したモジュール群

## 必要なもの

- Python 3.14 以上
- `GEMINI_API_KEY` または `GOOGLE_API_KEY`
- `uv`

## インストール

```bash
uv sync
```

## Web UI

起動:

```bash
uv run streamlit run streamlit_epub_workbench.py -- --work-dir _gemini_epub_work
```

画面でできること:

1. PDF をアップロード
2. **「PDFから目次を自動生成」ボタンで Gemini API（非バッチ）が目次を自動生成・保存**（または手動で index.md をアップロード）
3. 書誌情報を入力
4. 縦書き / 横書きを指定
5. Gemini Batch の `prepare` / `submit` / `poll` を実行
6. 挿絵を矩形選択で切り抜く
7. EPUB を生成してダウンロード

## CLI

### 1. 設定ファイルを使って実行

`book-config.example.yaml` を参考に、YAML を用意します。

```bash
uv run python convert_pdf_to_epub_general.py run book.pdf --config book-config.example.yaml
```

### 2. 分割実行

```bash
uv run python convert_pdf_to_epub_general.py prepare book.pdf --config book-config.example.yaml
uv run python convert_pdf_to_epub_general.py submit book.pdf --config book-config.example.yaml
uv run python convert_pdf_to_epub_general.py poll book.pdf --config book-config.example.yaml
uv run python convert_pdf_to_epub_general.py build book.pdf --config book-config.example.yaml
```

### 3. PDF から目次を自動生成

```bash
uv run python convert_pdf_to_epub_general.py generate-index book.pdf --config book-config.example.yaml
```

オプション:

- `--index-model`: 目次生成に使う Gemini モデル（デフォルト: `gemini-3-flash-preview`）
- `--index-output`: 出力先ファイルパス（デフォルト: `--work-dir/index.md`）
- `--work-dir`: 作業ディレクトリ（デフォルト: `_gemini_epub_work`）

環境変数 `GEMINI_API_KEY` または `GOOGLE_API_KEY` が必要です。

## 設定ファイル

`book-config.example.yaml` は次の情報を入れるための例です。

- `metadata`
  - タイトル、著者、出版社、ISBN など
- `index`
  - `index.md` の場所
  - 印刷ページとスキャンページの差
- `ocr`
  - Gemini モデル
  - DPI
  - Batch 入力形式
- `epub`
  - 縦書き / 横書き
  - 文字方向
  - 表紙ページ
  - 出力先

`ocr.prompt` は省略可能です。

## 挿絵の手動抽出

Web UI の「挿絵抽出」タブで、PDF ページ画像上に矩形を引いて切り抜きます。

保存先は次のとおりです。

- `work-dir/manual_crops/`
- `work-dir/manual-illustrations.json`

この形式は EPUB 生成時に元の位置に近い位置に読み込まれます。

## 注意点

- 章分けは目次ベースです
- 目次から章が解決できない場合、エラーが発生します。
- `印刷ページとスキャンページの差` は、目次のページ番号を PDF のスキャンページに合わせる補正値です
- OCR 本文の抽出と、縦書き / 横書きの組版指定は別です

## 生成物

`work-dir` 配下に次のファイルが作成されます。

- `uploaded.pdf`
- `index.md`
- `web-config.yaml`
- `page_images/`
- `manual_crops/`
- `manual-illustrations.json`
- `batch-input.jsonl`
- `batch-state.json`
- `results/`

## ライセンス

このリポジトリ内のファイルに準拠します。
