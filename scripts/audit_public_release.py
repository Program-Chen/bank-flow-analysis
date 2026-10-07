#!/usr/bin/env python3
"""Fail closed on common private artifacts before publishing source files."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TEXT_SUFFIXES = {".py", ".ts", ".vue", ".js", ".cjs", ".json", ".toml", ".md", ".txt", ".sql", ".rs", ".ps1", ".bat", ".sh", ".html", ".css", ".csv", ".yml", ".yaml"}
BLOCKED_DIRS = {"data", "build", ".venv", "node_modules", "target", "dist", "__pycache__", ".pytest_cache", ".codex", ".agents"}
BLOCKED_SUFFIXES = {".sqlite", ".db", ".duckdb", ".log", ".cover", ".pyc", ".zip", ".gz", ".tar", ".7z", ".exe", ".msi", ".pem", ".key", ".p12", ".pfx", ".xlsx", ".xls", ".pdf", ".docx"}
SECRET_PATTERNS = {
    "credential_token": re.compile(r"(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9_-]{20,}|AKIA[A-Z0-9]{16})"),
    "private_key": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    "credential_url": re.compile(r"https?://[^\s/'\"]+:[^\s/@'\"]+@"),
    "literal_secret": re.compile(r"(?i)(?:api[_-]?key|access[_-]?token|password|secret)\s*[=:]\s*['\"](?!example|test|dummy|changeme|placeholder|\*|<)[^'\"\s]{12,}['\"]"),
    "developer_home": re.compile(r"/" + r"Users/[^/\s]+/|[A-Za-z]:\\Users\\[^\\\s]+\\"),
}


def inspect_content(path: Path, content: bytes) -> list[dict]:
    findings = []
    relative = path.as_posix()
    if any(part in BLOCKED_DIRS for part in path.parts) or path.suffix.lower() in BLOCKED_SUFFIXES or path.name == ".DS_Store" or path.name.startswith(".env"):
        findings.append({"path": relative, "kind": "private_or_generated_artifact"})
    if path.suffix.lower() in TEXT_SUFFIXES or path.name in {"LICENSE", ".gitignore"}:
        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError:
            return findings + [{"path": relative, "kind": "non_utf8_source"}]
        for kind, pattern in SECRET_PATTERNS.items():
            for match in pattern.finditer(text):
                findings.append({"path": relative, "line": text.count("\n", 0, match.start()) + 1, "kind": kind})
    return findings


def staged_files() -> list[tuple[Path, bytes]]:
    listing = subprocess.check_output(["git", "ls-files", "--stage", "-z"], cwd=ROOT)
    files = []
    for record in listing.split(b"\0"):
        if not record:
            continue
        metadata, name = record.split(b"\t", 1)
        mode, object_id, stage = metadata.decode().split()
        if stage != "0" or mode == "120000":
            raise ValueError("发布索引存在冲突或符号链接，请先人工核对")
        content = subprocess.check_output(["git", "cat-file", "blob", object_id], cwd=ROOT)
        files.append((Path(name.decode()), content))
    return files


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--staged", action="store_true", help="检查将要提交的 Git 索引内容")
    parser.add_argument("paths", nargs="*", type=Path, help="检查明确指定的发布文件")
    args = parser.parse_args()
    if not args.staged and not args.paths:
        parser.error("请指定 --staged 或文件列表，避免混淆本机运行数据与公开文件")
    files = staged_files() if args.staged else [(path.relative_to(ROOT) if path.is_absolute() else path, path.read_bytes()) for path in args.paths]
    findings = [finding for path, content in files for finding in inspect_content(path, content)]
    print(json.dumps({"files_checked": len(files), "findings": findings,
                      "notice": "仅输出路径和问题类别，不输出密钥或文件内容。此检查不替代人工脱敏审查。"}, ensure_ascii=False, indent=2))
    raise SystemExit(1 if findings else 0)


if __name__ == "__main__":
    main()
