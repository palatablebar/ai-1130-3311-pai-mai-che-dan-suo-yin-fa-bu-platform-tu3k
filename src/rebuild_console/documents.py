from pathlib import Path
from typing import TextIO
import json
import os


SCENARIOS = dict(regular="rebuild_console.json", exception="rebuild_console_exception.json")
DEFAULT_DIR = Path(__file__).resolve().parents[2] / "sample_data"
MAX_DOCUMENT_CHARS = 1_000_000


class DocumentError(ValueError):
    """业务文件格式错误。"""


def unique_pairs(pairs):
    values = dict(pairs)
    if len(values) != len(pairs):
        raise DocumentError("重复字段")
    return values


def reject_constant(marker):
    raise DocumentError(f"无效数值 {marker}")


def read_stream(stream: TextIO) -> dict:
    raw = stream.read(MAX_DOCUMENT_CHARS + 1)
    if len(raw) > MAX_DOCUMENT_CHARS:
        raise DocumentError("单据超过允许大小")
    try:
        values = json.loads(raw, object_pairs_hook=unique_pairs, parse_constant=reject_constant)
    except (json.JSONDecodeError, RecursionError) as error:
        raise DocumentError("无法读取 JSON 单据") from error
    if not isinstance(values, dict):
        raise DocumentError("单据根节点应为对象")
    return values


def read_file(path: Path) -> dict:
    try:
        with path.open(encoding="utf-8-sig") as stream:
            return read_stream(stream)
    except (OSError, UnicodeError) as error:
        raise DocumentError(f"无法读取 {path.name}") from error


def read_scenario(name: str) -> dict:
    if name not in SCENARIOS:
        raise DocumentError(f"找不到业务单据 {name}")
    return read_file(Path(os.getenv("CASE_DATA_DIR", DEFAULT_DIR)) / SCENARIOS[name])
