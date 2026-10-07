#!/usr/bin/env python3
"""Download PaddleOCR Chinese models into a directory bundled by the Windows installer."""

from __future__ import annotations

import argparse
import json
import os
import shutil
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def directory_size(path: Path) -> tuple[int, int]:
    files = [item for item in path.rglob("*") if item.is_file()]
    return len(files), sum(item.stat().st_size for item in files)


def main() -> None:
    args = parse_args()
    output = args.output.resolve()
    if output.exists():
        shutil.rmtree(output)
    output.mkdir(parents=True)

    os.environ["PADDLE_PDX_CACHE_HOME"] = str(output)
    os.environ["PADDLE_HOME"] = str(output)
    from paddleocr import PaddleOCR

    PaddleOCR(
        lang="ch",
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,
    )

    file_count, total_bytes = directory_size(output)
    if file_count == 0 or total_bytes < 1_000_000:
        raise RuntimeError(
            "PaddleOCR 没有把模型写入指定的离线缓存目录；请检查构建电脑网络和 PaddleOCR 版本"
        )
    manifest = {
        "engine": "PaddleOCR",
        "language": "ch",
        "file_count": file_count,
        "total_bytes": total_bytes,
        "offline": True,
    }
    (output / "bank-flow-ocr-manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(manifest, ensure_ascii=False))


if __name__ == "__main__":
    main()
