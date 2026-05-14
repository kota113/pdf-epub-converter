from __future__ import annotations

import argparse
import contextlib
import io
import json
from pathlib import Path
from typing import Any

import convert_pdf_to_epub_general as general


def command_args(
    pdf: Path,
    work_dir: Path,
    config_path: Path,
    output: Path,
    render_workers: int = 8,
    upload_workers: int = 6,
) -> argparse.Namespace:
    args = argparse.Namespace(
        pdf=pdf,
        config=config_path,
        output=output,
        work_dir=work_dir,
        title=None,
        author=None,
        index=None,
        printed_page_offset=None,
        pages_per_chapter=None,
        model=None,
        dpi=None,
        render_workers=render_workers,
        upload_workers=upload_workers,
        crop_workers=render_workers,
        batch_input_mode=None,
        poll_interval=300,
    )
    config = general.load_yaml(config_path)
    general.apply_config(args, config)
    args.config_snapshot = args.work_dir / "run-config.json"
    args.work_dir.mkdir(parents=True, exist_ok=True)
    args.config_snapshot.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    (args.work_dir / "prompt.txt").write_text(general.base.PROMPT, encoding="utf-8")
    return args


def run_step(step: str, args: argparse.Namespace, config: dict[str, Any]) -> str:
    output = io.StringIO()
    with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
        if step == "prepare":
            general.base.prepare(args)
        elif step == "submit":
            general.base.submit(args)
        elif step == "poll":
            general.base.poll(args)
        elif step == "build":
            general.build_epub(args, config)
        else:
            raise ValueError(f"Unknown step: {step}")
    return output.getvalue().strip()
