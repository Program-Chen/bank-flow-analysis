#!/usr/bin/env python3
"""Create a trimmed, valid ZIP that can be copied to a Windows build machine."""

from __future__ import annotations

import hashlib
import json
import os
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "build/windows/output/银行流水智能分析系统-Windows11-x64-构建包-0.1.0.zip"
SOURCE_ROOTS = (
    ROOT / "apps/backend",
    ROOT / "apps/desktop",
    ROOT / "scripts",
    ROOT / "docs",
    ROOT / "build/windows/package-resources/seed_data",
)
SKIP_DIRS = {
    ".venv",
    ".pytest_cache",
    "__pycache__",
    "node_modules",
    "dist",
    "target",
    ".mypy_cache",
    ".ruff_cache",
}
SKIP_SUFFIXES = {".pyc", ".pyo", ".DS_Store"}


def included_files() -> list[Path]:
    files: list[Path] = []
    for source_root in SOURCE_ROOTS:
        if not source_root.exists():
            raise RuntimeError(f"构建源缺失：{source_root}")
        if source_root.is_file():
            files.append(source_root)
            continue
        for current, directories, filenames in os.walk(source_root):
            directories[:] = [name for name in directories if name not in SKIP_DIRS]
            for filename in filenames:
                path = Path(current) / filename
                if path.is_symlink():
                    raise RuntimeError("构建源包含符号链接，请先人工核对")
                if path.is_file() and path.suffix not in SKIP_SUFFIXES | {".cover", ".log"} and path.name not in SKIP_SUFFIXES and not path.name.startswith(".env"):
                    files.append(path)
    for optional in (ROOT / "README.md", ROOT / "LICENSE", ROOT / "SECURITY.md", ROOT / "CONTRIBUTING.md", ROOT / ".gitignore"):
        if optional.is_file():
            files.append(optional)
    return sorted(set(files))


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> None:
    seed_manifest = ROOT / "build/windows/package-resources/seed_data/seed-manifest.json"
    if not seed_manifest.is_file():
        raise RuntimeError("请先运行 prepare_windows_seed.py --force")
    manifest = json.loads(seed_manifest.read_text(encoding="utf-8"))
    if manifest.get("contains_user_data") is not False or manifest.get("seed_type") != "EMPTY_PUBLIC":
        raise RuntimeError("公开构建包拒绝包含用户项目，只允许空白初始化资源")
    from validate_public_seed import validate_public_seed
    validate_public_seed(seed_manifest.parent)
    from audit_public_release import inspect_content
    files = included_files()
    for path in files:
        relative = path.relative_to(ROOT)
        if relative.parts[0] != "build" and inspect_content(relative, path.read_bytes()):
            raise RuntimeError(f"发布检查未通过，请核对文件：{relative}")
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    temp_output = OUTPUT.with_suffix(".zip.part")
    temp_output.unlink(missing_ok=True)
    with zipfile.ZipFile(
        temp_output,
        "w",
        compression=zipfile.ZIP_DEFLATED,
        compresslevel=1,
        allowZip64=True,
    ) as archive:
        for index, path in enumerate(files, start=1):
            archive.write(path, Path("银行流水分析系统") / path.relative_to(ROOT))
            if index % 100 == 0:
                print(f"已写入 {index}/{len(files)} 个文件", flush=True)
    temp_output.replace(OUTPUT)
    digest = sha256(OUTPUT)
    hash_path = OUTPUT.with_name(f"{OUTPUT.name}.sha256.txt")
    hash_path.write_text(f"{digest}  {OUTPUT.name}\n", encoding="utf-8")
    print(json.dumps({
        "path": str(OUTPUT),
        "files": len(files),
        "bytes": OUTPUT.stat().st_size,
        "sha256": digest,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
