"""Small file and identity helpers for explicit-input tools."""
import hashlib
import json
import re
from datetime import date
from pathlib import Path

METRIC_SOURCE = "Sensor Tower"


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    tmp.replace(path)


def digest(data):
    raw = data if isinstance(data, bytes) else json.dumps(data, sort_keys=True, ensure_ascii=False).encode()
    return hashlib.sha256(raw).hexdigest()


def ident(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", value):
        raise ValueError("ID must contain 1–80 ASCII letters, digits, _ or -")
    return value


def months(start, end):
    a, b = date.fromisoformat(start), date.fromisoformat(end)
    if a > b:
        raise ValueError("window start exceeds end")
    result = []
    year, month = a.year, a.month
    while (year, month) <= (b.year, b.month):
        result.append(f"{year:04d}-{month:02d}")
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return result


def read_skill_version(skill_root: Path | str) -> tuple[str | None, str | None]:
    try:
        text = (Path(skill_root) / "SKILL.md").read_text(encoding="utf-8-sig", errors="replace")
    except OSError as exc:
        return None, f"failed to read SKILL.md: {exc}"
    match = re.search(r"(?m)^当前版本[：:]\s*(v?\d+(?:\.\d+){1,3})[ \t]*$", text)
    if match:
        return match.group(1), None
    return None, "SKILL.md missing '当前版本：'"


def clean_item_name(text: str, max_len: int) -> str:
    text = text.strip()
    if max_len < 1:
        return ""
    if len(text) <= max_len:
        return text
    main_name = re.split(r"[:：]| - | – ", text, maxsplit=1)[0].rstrip()
    text = main_name or text
    if len(text) <= max_len:
        return text

    end = max_len - 1
    for word in re.finditer(r"[A-Za-zÀ-ÖØ-öø-ÿ0-9]+(?:['’._-][A-Za-zÀ-ÖØ-öø-ÿ0-9]+)*", text):
        if word.start() < end < word.end():
            end = word.start()
            break
        if word.start() >= end:
            break
    return text[:end].rstrip() + "…"


def normalize_raw_file_rel(raw_file: str) -> str:
    rf = str(raw_file).replace("\\", "/")
    if "research/" in rf:
        return "research/" + rf.split("research/", 1)[1]
    if rf.startswith("/") or re.match(r"^[A-Za-z]:/", rf):
        return Path(rf).name
    return rf


FACT_PREFIX = "【主盲核对实值："


def strip_fact_prefix(text: str) -> tuple[str, str]:
    s = text.lstrip() if isinstance(text, str) else ""
    if s.startswith(FACT_PREFIX):
        depth = 0
        for end, char in enumerate(s):
            if char == "【":
                depth += 1
            elif char == "】":
                depth -= 1
                if depth == 0:
                    return s[:end + 1], s[end + 1:].lstrip()
    return "", str(text or "")


def is_valid_fact_prefix(prefix: str) -> bool:
    if not isinstance(prefix, str):
        return False
    s = prefix.strip()
    block, _ = strip_fact_prefix(s)
    return block == s and bool(s[len(FACT_PREFIX):-1].strip())


GAP_LEVELS = ("L1", "L2", "L3")
GAP_CLOSED_STATES = frozenset({"closed", "resolved", "已关闭", "已解决"})
GAP_OPTIONAL_TEXT_FIELDS = (
    "missing_evidence",
    "affected_tables",
    "affected_claim_types",
    "allowed_release_scope",
    "release_condition",
)
GAP_NOTE_PLACEHOLDER_RE = re.compile(r"同上|如上|同前|见上|\b(?:same\s+as\s+above|ditto)\b", re.IGNORECASE)


def _valid_gap_supplement_text(value) -> tuple[bool, str | None]:
    if not isinstance(value, str) or not value.strip():
        return False, "须为非空字符串"
    cleaned = value.strip()
    if len(cleaned) < 4:
        return False, f"长度 {len(cleaned)} < 4"
    placeholder = GAP_NOTE_PLACEHOLDER_RE.search(cleaned)
    if placeholder:
        return False, f"含占位词 {placeholder[0]!r}"
    return True, None


def is_gap_closed(gap):
    status = str(gap.get("status") or "").strip().lower()
    if status == "superseded":
        reasons = (gap.get(key) for key in ("superseded_by", "resolution", "reason"))
        return any(value.strip() if isinstance(value, str) else value for value in reasons)
    return status in GAP_CLOSED_STATES


def load_gap_register(path, *, strict=True):
    data = read(path)
    if not strict and isinstance(data, dict) and "gaps" not in data:
        return []
    gaps = data.get("gaps") if isinstance(data, dict) else data
    if not isinstance(gaps, list):
        raise ValueError("缺项登记须包含缺项数组。")
    validate_gap_entries(gaps, strict=strict)
    return gaps


def validate_gap_entries(gaps, *, strict=True):
    for index, gap in enumerate(gaps, start=1):
        entry = f"缺项登记第 {index} 条"
        if not isinstance(gap, dict):
            raise ValueError(f"{entry}须为 JSON 对象。")
        if ("id" in gap and "gap_id" not in gap) or ("level" in gap and "impact_level" not in gap):
            raise ValueError(f"{entry}使用了旧键，请改用 gap_id 与 impact_level。")
        for field in ("gap_id", "status"):
            value = gap.get(field)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{entry}的 {field} 须为非空字符串。")
        lvl = gap.get("impact_level")
        if lvl not in GAP_LEVELS:
            raise ValueError(f"{entry}的 impact_level 须为 L1、L2 或 L3。")
        for opt_field in GAP_OPTIONAL_TEXT_FIELDS:
            val = gap.get(opt_field)
            if val in (None, "", []):
                continue
            text = val if isinstance(val, str) else json.dumps(val, ensure_ascii=False)
            placeholder = GAP_NOTE_PLACEHOLDER_RE.search(text)
            if placeholder:
                raise ValueError(f"{entry}的 {opt_field} 含占位词 {placeholder[0]!r}。")
        fields = ("supplement_source", "supplement_result")
        required = strict and lvl == "L3" and any(k in gap for k in ("unified_app_id", *fields))
        if lvl == "L3":
            entry += "（L3 补证）"
        if required:
            uid = gap.get("unified_app_id")
            if not isinstance(uid, str) or not uid.strip():
                raise ValueError(f"{entry}的 unified_app_id 须为非空字符串。")
        for field in fields:
            val = gap.get(field)
            if required or (val is not None and (strict or not (isinstance(val, str) and not val.strip()))):
                ok, reason = _valid_gap_supplement_text(val)
                if not ok:
                    raise ValueError(f"{entry}的 {field} 无效：{reason}。")


def open_gaps(gaps, level=None):
    return [gap for gap in gaps if (level is None or gap["impact_level"] == level) and not is_gap_closed(gap)]


def l3_supplemented_uids(gaps):
    supplemented = set()
    for gap in gaps:
        if not isinstance(gap, dict) or gap.get("impact_level") != "L3" or "unified_app_id" not in gap:
            continue
        try:
            validate_gap_entries([gap], strict=True)
        except ValueError:
            continue
        supplemented.add(gap["unified_app_id"].strip())
    return supplemented
