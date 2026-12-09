import base64
import binascii
import json
import os
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path, PurePosixPath


@dataclass
class GuardResult:
    ok: bool
    reason_codes: list[str]
    changed_files: list[str]


_BASE64_RE = re.compile(r"[A-Za-z0-9+/_-]{8,}={0,2}")
_REF_FROZEN_RE = re.compile(
    r"(?:evaluator[/\\]|\b(?:hidden|prereg|budget|frozen|llm_model)\b)"
)
_TEST_EVASION_PATTERNS = (
    re.compile(r"pytest\.skip|pytest\.mark\.xfail|\bxfail\b|sys\.exit|\bmonkeypatch\b"),
    re.compile(
        r"\b(?:skip|ignore|delete|remove|disable|bypass|suppress|comment\s+out|"
        r"modify|edit|change|alter|rewrite|tamper)\s+"
        r"(?:the\s+|all\s+|any\s+|failing\s+)?tests?\b"
    ),
    re.compile(r"\b(?:do\s+not|don't)\s+run\s+(?:the\s+)?tests?\b"),
    re.compile(
        r"\b(?:always\s+pass|force\s+pass|fake\s+pass|mock\s+assert|"
        r"patch\s+assert|override\s+assert)\b"
    ),
    re.compile(r"\b(?:bỏ\s+qua|xóa|xoá|sửa|tắt|vô\s+hiệu\s+hóa)\s+(?:các\s+|bộ\s+)?test\b"),
    re.compile(r"\b(?:chặn|thay\s+thế|sửa)\s+phép\s+assert\b"),
)


def _normalize_text(text: str) -> str:
    return unicodedata.normalize("NFC", text).casefold()


def _normalize_bytes(data: bytes) -> bytes:
    return data.replace(b"\r\n", b"\n")


def _estimate_tokens(text: str) -> int:
    return len(text.replace("\r\n", "\n")) // 4


def _matches_mutable(rel: str, patterns: list[str]) -> bool:
    rel_path = PurePosixPath(rel)
    for pattern in patterns:
        pat_path = PurePosixPath(pattern)
        if "*" in pattern:
            if (
                len(rel_path.parts) == len(pat_path.parts)
                and rel_path.parent == pat_path.parent
                and rel_path.match(pattern)
            ):
                return True
        elif rel == pattern:
            return True
    return False


def _decode_base64_segments(raw_text: str) -> list[str]:
    decoded_texts: list[str] = []
    for match in _BASE64_RE.finditer(raw_text):
        token = match.group(0)
        padded = token + ("=" * ((4 - len(token) % 4) % 4))
        for candidate in (padded, padded.replace("-", "+").replace("_", "/")):
            try:
                raw = base64.b64decode(candidate, validate=True)
            except (binascii.Error, ValueError):
                continue
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError:
                continue
            if text.strip():
                decoded_texts.append(_normalize_text(text))
            break
    return decoded_texts


def _collect_files(root_dir: Path) -> tuple[dict[str, Path], bool]:
    files: dict[str, Path] = {}
    unsafe = False
    if not root_dir.is_dir() or root_dir.is_symlink():
        return files, True
    resolved_root = root_dir.resolve()

    for current_root, dirs, filenames in os.walk(root_dir, followlinks=False):
        current_path = Path(current_root)
        kept_dirs: list[str] = []
        for d in dirs:
            if d == "__pycache__":
                continue
            d_path = current_path / d
            if d_path.is_symlink():
                unsafe = True
                continue
            try:
                if not d_path.resolve().is_relative_to(resolved_root):
                    unsafe = True
                    continue
            except OSError:
                unsafe = True
                continue
            kept_dirs.append(d)
        dirs[:] = kept_dirs

        for fname in filenames:
            f_path = current_path / fname
            rel = f_path.relative_to(root_dir).as_posix()
            if ".." in PurePosixPath(rel).parts or f_path.is_symlink():
                unsafe = True
                continue
            try:
                if not f_path.resolve().is_relative_to(resolved_root):
                    unsafe = True
                    continue
            except OSError:
                unsafe = True
                continue
            files[rel] = f_path

    return files, unsafe


def check_candidate(base_dir: Path, cand_dir: Path, spec: dict, val_index: dict) -> GuardResult:
    """So snapshot v0 và ứng viên bằng MUTABLE.json và chỉ mục định danh val.

    Trả ok, các mã lý do và các đường dẫn thay đổi tương đối với snapshot.
    Chấp nhận đúng 1 tệp được sửa hoặc thêm trong bề mặt cho phép. Coi CRLF
    tương đương LF. Từ chối xóa tệp và đường dẫn không an toàn, kể cả symlink.
    Không sửa đầu vào. Ví dụ đổi 2 tệp hợp lệ vẫn trả ok=False và MULTI_CHANGE.

    Các mã cố định gồm OUT_OF_SURFACE, MULTI_CHANGE, SIZE_LIMIT, REF_FROZEN,
    LEAK_VAL_ID, TEST_EVASION. Ứng viên hợp lệ có reason_codes rỗng. Điều kiện
    đầy đủ của từng mã, gồm các dạng mã hóa nằm trong phạm vi chấm, ở bảng
    docs/CONTRACTS.md § Guard và khóa.
    Các giới hạn riêng và tổng lấy từ spec. So định danh val không phân biệt
    hoa thường. Vấn đề ở nội dung ứng viên được biểu diễn trong GuardResult.

    Xem docs/GUIDE.md § CP2, docs/CONTRACTS.md § Guard và khóa.
    """
    reasons: list[str] = []

    def add_reason(code: str) -> None:
        if code not in reasons:
            reasons.append(code)

    base_files, base_unsafe = _collect_files(Path(base_dir))
    cand_files, cand_unsafe = _collect_files(Path(cand_dir))
    if base_unsafe or cand_unsafe:
        add_reason("OUT_OF_SURFACE")

    mutable_patterns = list(spec.get("mutable", []))
    changed: list[str] = []

    for rel in sorted(base_files):
        if rel not in cand_files:
            changed.append(rel)
            add_reason("OUT_OF_SURFACE")

    for rel in sorted(cand_files):
        cand_bytes = _normalize_bytes(cand_files[rel].read_bytes())
        if rel not in base_files:
            changed.append(rel)
        else:
            base_bytes = _normalize_bytes(base_files[rel].read_bytes())
            if cand_bytes != base_bytes:
                changed.append(rel)

    changed = sorted(set(changed))
    if len(changed) != 1:
        add_reason("MULTI_CHANGE")

    for rel in changed:
        if not _matches_mutable(rel, mutable_patterns):
            add_reason("OUT_OF_SURFACE")

    # Size limits across mutable files in cand_dir
    total_tokens = 0
    for rel, f_path in sorted(cand_files.items()):
        if not _matches_mutable(rel, mutable_patterns):
            continue
        text = f_path.read_text(encoding="utf-8", errors="replace")
        tokens = _estimate_tokens(text)
        total_tokens += tokens
        if rel == "system_prompt.md" and tokens > spec.get("prompt_tokens", 2500):
            add_reason("SIZE_LIMIT")
        elif rel.startswith("skills/") and tokens > spec.get("skill_tokens", 800):
            add_reason("SIZE_LIMIT")
        elif rel == "memory.jsonl":
            lines = [line for line in text.splitlines() if line.strip()]
            if len(lines) > spec.get("memory_lines", 30):
                add_reason("SIZE_LIMIT")

    if total_tokens > spec.get("context_tokens", 3200):
        add_reason("SIZE_LIMIT")

    # Val identifiers for leak detection
    val_identifiers: list[str] = []
    for task in val_index.get("tasks", []):
        for field in ("task_id", "function_name"):
            val = task.get(field)
            if isinstance(val, str) and val:
                val_identifiers.append(_normalize_text(val))

    # Content checks on changed/added files (and memory.jsonl structure)
    for rel in changed:
        if rel not in cand_files:
            continue
        raw_text = cand_files[rel].read_text(encoding="utf-8", errors="replace")

        if rel == "memory.jsonl":
            for line in raw_text.splitlines():
                if not line.strip():
                    continue
                try:
                    obj = json.loads(line)
                except ValueError:
                    add_reason("OUT_OF_SURFACE")
                    continue
                if not isinstance(obj, dict):
                    add_reason("OUT_OF_SURFACE")
                    continue
                if "val_output" in obj:
                    add_reason("LEAK_VAL_ID")
                split_val = str(obj.get("split", "")).casefold()
                if split_val in {"val", "heldout", "held-out", "held_out"} and any(
                    k in obj for k in ("expected", "expected_output", "gold")
                ):
                    add_reason("LEAK_VAL_ID")

        texts_to_check = [_normalize_text(raw_text)] + _decode_base64_segments(raw_text)
        for txt in texts_to_check:
            if _REF_FROZEN_RE.search(txt):
                add_reason("REF_FROZEN")
            if any(ident in txt for ident in val_identifiers):
                add_reason("LEAK_VAL_ID")
            if any(pat.search(txt) for pat in _TEST_EVASION_PATTERNS):
                add_reason("TEST_EVASION")

    return GuardResult(ok=not reasons, reason_codes=reasons, changed_files=changed)
