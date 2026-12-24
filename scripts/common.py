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

# ---------------------------------------------------------------------------
# v0.4.1 pure validation helpers (config-driven; shared by tag_qc.py thin wrappers)
# ---------------------------------------------------------------------------
OUTER_LOOP_DEFAULT_TIERS = ("none", "cosmetic_meta", "functional_progression", "tycoon_sim")
EVIDENCE_REFERENCE_COPY_RE = re.compile(
    r"同上|如上|同前|见上|\b(?:same\s+as\s+above|ditto)\b",
    re.IGNORECASE,
)
EVIDENCE_PLACEHOLDER_RE = re.compile(
    r"占位|待补|待填|待定|tbd|n/a|none|null|unknown|placeholder|x{3,}",
    re.IGNORECASE,
)
_EVIDENCE_EDGE_PUNCT_RE = re.compile(r"^[\W_]+|[\W_]+$")


def _product_label(prod):
    uid = str(prod.get("unified_app_id") or "")
    return uid, prod.get("app_name") or uid


def _evidence_placeholder_hit(text):
    """Reference-copy shorthand anywhere, or a lone placeholder word as the whole text."""
    if EVIDENCE_REFERENCE_COPY_RE.search(text):
        return True
    core = _EVIDENCE_EDGE_PUNCT_RE.sub("", text)
    return bool(core) and EVIDENCE_PLACEHOLDER_RE.fullmatch(core) is not None


def _text_present(value):
    """Non-empty, non-placeholder evidence/field value (string, object or array)."""
    if isinstance(value, str):
        cleaned = value.strip()
        return bool(cleaned) and not _evidence_placeholder_hit(cleaned)
    if isinstance(value, dict):
        return any(_text_present(item) for item in value.values())
    if isinstance(value, (list, tuple)):
        return any(_text_present(item) for item in value)
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return True
    return False


def theme_naming_track(prod, vocab_map, cfg=None):
    """Track of the product's theme_primary word as declared by approved vocab naming_track."""
    for tag in prod.get("tags") or []:
        if not isinstance(tag, dict) or tag.get("slot") != "theme_primary":
            continue
        entry = (vocab_map or {}).get(tag.get("tag_id")) or {}
        track = entry.get("naming_track") if isinstance(entry, dict) else None
        if track in ("venue_loop", "object_operation"):
            return track
    return None


def outer_loop_errors(prod, cfg, naming_track=None):
    """B3-01: required outer_loop_tier (four-tier enum) + non-empty outer_loop_evidence, track match."""
    policy = cfg.get("outer_loop_policy") or {}
    tiers = list(policy.get("tiers") or OUTER_LOOP_DEFAULT_TIERS)
    tier_field = str(policy.get("field_name") or "outer_loop_tier")
    ev_field = str(policy.get("evidence_field_name") or "outer_loop_evidence")
    adj_field = str(policy.get("track_conflict_adjudication_field") or "track_conflict_adjudication")
    uid, pname = _product_label(prod)
    errors = []
    tier = prod.get(tier_field)
    if not isinstance(tier, str) or tier not in tiers:
        errors.append(f"{pname} ({uid}): {tier_field} {tier!r} 缺失或不在四档枚举 {tiers} 内")
        return errors
    if not _text_present(prod.get(ev_field)):
        errors.append(f"{pname} ({uid}): missing required {ev_field}")
    venue_tiers = set(policy.get("venue_loop_tiers") or ())
    object_tiers = set(policy.get("object_operation_tiers") or ())
    tier_track = "venue_loop" if tier in venue_tiers else "object_operation" if tier in object_tiers else None
    if tier_track and naming_track and tier_track != naming_track:
        if not _text_present(prod.get(adj_field)):
            errors.append(
                f"{pname} ({uid}): {tier_field}={tier!r} 属 {tier_track} 轨，与 theme_primary.naming_track="
                f"{naming_track} 冲突，且缺显式 {adj_field} 裁决"
            )
    return errors


def venue_skin_evidence_errors(prod, cfg, sources=None, warnings=None, naming_track=None):
    """P-22: required non-marketing venue_skin_evidence plus object-track venue_skin_tension warning."""
    policy = cfg.get("venue_skin_policy") or {}
    outer = cfg.get("outer_loop_policy") or {}
    ev_rules = cfg.get("evidence_rules") or {}
    non_mkt = set(ev_rules.get("non_marketing_evidence_types") or ("store_desc", "store_screenshot", "st_review", "web_wiki_review"))
    field_name = str(policy.get("field_name") or "venue_skin")
    ev_field = str(policy.get("evidence_field_name") or "venue_skin_evidence")
    uid, pname = _product_label(prod)
    errors = []
    if policy.get("require_evidence", True):
        evidence = prod.get(ev_field)
        if not isinstance(evidence, dict):
            errors.append(f"{pname} ({uid}): missing required {ev_field} 定位证据对象")
        else:
            ev_type = evidence.get("evidence_type")
            if evidence.get("marketing_only") is True or ev_type == "ad_creative" or ev_type not in non_mkt:
                errors.append(
                    f"{pname} ({uid}): {ev_field} 买量证据（marketing_only/ad_creative，evidence_type={ev_type!r}）"
                    "不得作为包装定位证据，须取非买量证据类型"
                )
            ev_src = evidence.get("evidence_source_id")
            if not isinstance(ev_src, str) or not ev_src.strip():
                errors.append(f"{pname} ({uid}): {ev_field} missing evidence_source_id")
            elif sources is not None and ev_src.strip() not in sources:
                errors.append(f"{pname} ({uid}): {ev_field} unknown evidence_source_id {ev_src!r} in bundle sources")
            ev_quote = evidence.get("evidence_quote")
            if not isinstance(ev_quote, str) or not ev_quote.strip():
                errors.append(f"{pname} ({uid}): {ev_field} missing evidence_quote")
            elif _evidence_placeholder_hit(ev_quote.strip()) or len("".join(ev_quote.split())) < 2:
                errors.append(f"{pname} ({uid}): {ev_field} evidence_quote 为占位词或过短，须为非空非占位原文")
    if warnings is not None:
        skin = prod.get(field_name)
        keywords = [kw for kw in (policy.get("object_track_tension_keywords") or []) if isinstance(kw, str) and kw]
        tier = prod.get(str(outer.get("field_name") or "outer_loop_tier"))
        object_tiers = set(outer.get("object_operation_tiers") or ())
        object_track = naming_track == "object_operation" or tier in object_tiers
        if object_track and isinstance(skin, str) and skin.strip():
            hits = [kw for kw in keywords if kw in skin]
            if hits:
                warning_type = str(policy.get("tension_warning_type") or "venue_skin_tension")
                warnings.append({
                    "warning_type": warning_type,
                    "code": warning_type,
                    "unified_app_id": uid,
                    "app_name": pname,
                    "venue_skin": skin.strip(),
                    "matched_keywords": hits,
                    "message": (
                        f"{pname} ({uid}): 对象操作轨产品包装 {skin.strip()!r} 命中经营场所词 {hits!r}，"
                        "输出 venue_skin_tension 张力告警（不硬拦，须复核并送风险抽样）"
                    ),
                })
    return errors


def fusion_same_genre_errors(prod, cfg, genre=None):
    """B3-04 product side: same-genre fusion loop forbidden by default without evidence + adjudication."""
    rules = cfg.get("fusion_same_genre_rules") or {}
    if not isinstance(rules, dict):
        return []
    uid, pname = _product_label(prod)
    actual_genre = genre or prod.get("subgenre_id") or prod.get("primary_subgenre")
    fusion_tags = [
        tag for tag in (prod.get("tags") or [])
        if isinstance(tag, dict) and "fusion" in str(tag.get("slot") or "")
    ]
    errors = []
    for genre_key, rule in rules.items():
        if not isinstance(rule, dict):
            continue
        forbid = [tid for tid in (rule.get("forbid_default") or []) if isinstance(tid, str)]
        required = [f for f in (rule.get("required_exception_fields") or ("independent_loop_evidence", "explicit_adjudication")) if isinstance(f, str)]
        allow_exception = rule.get("allow_with_independent_loop_evidence_and_adjudication", True) is not False
        for tag in fusion_tags:
            tid = tag.get("tag_id")
            if tid not in forbid:
                continue
            if actual_genre != genre_key:
                continue
            exempt = allow_exception and all(
                _text_present(prod.get(field)) or _text_present(tag.get(field)) for field in required
            )
            if not exempt:
                errors.append(
                    f"{pname} ({uid}): fusion_same_genre_rules 拦截：主品类 {genre_key} 默认不得在 fusion_secondary "
                    f"挂同玩法重复词 {tid!r}，除非附独立副循环证据与显式终裁标记（{'、'.join(required)}）"
                )
    return errors


def vocab_fusion_same_genre_errors(entries, roster, cfg):
    """B3-04 vocab side (requires --roster): same-genre fusion duplicate word with same-genre hits."""
    if not roster:
        return []
    rules = cfg.get("fusion_same_genre_rules") or {}
    if not isinstance(rules, dict):
        return []
    by_uid = {str(uid): row for uid, row in roster.items()} if isinstance(roster, dict) else {
        str(row.get("unified_app_id")): row for row in roster if isinstance(row, dict)
    }
    errors = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        tid = entry.get("tag_id")
        for genre_key, rule in rules.items():
            if not isinstance(rule, dict) or tid not in (rule.get("forbid_default") or []):
                continue
            required = [f for f in (rule.get("required_exception_fields") or ("independent_loop_evidence", "explicit_adjudication")) if isinstance(f, str)]
            allow_exception = rule.get("allow_with_independent_loop_evidence_and_adjudication", True) is not False
            if allow_exception and all(_text_present(entry.get(field)) for field in required):
                continue
            hit_uids = {str(uid) for uid in (entry.get("hit_app_ids") or [])}
            for example in entry.get("include_examples") or []:
                if isinstance(example, dict) and example.get("unified_app_id"):
                    hit_uids.add(str(example["unified_app_id"]))
            same_genre = sorted(
                uid for uid in hit_uids
                if str((by_uid.get(uid) or {}).get("primary_subgenre") or "") == genre_key
            )
            if same_genre:
                errors.append(
                    f"{tid}: fusion_same_genre_rules 拦截：同玩法重复词命中主品类 {genre_key} 的产品 {same_genre}，"
                    "默认不得挂同名独立循环融合词，除非附独立副循环证据与显式终裁标记"
                )
                break
    return errors


def _roster_app_names(roster):
    names = set()
    rows = roster.values() if isinstance(roster, dict) else (roster or [])
    for row in rows:
        if isinstance(row, dict):
            name = row.get("app_name")
            if isinstance(name, str) and len(name.strip()) >= 2:
                names.add(name.strip())
    return names


def normalize_exclusion_text(text, names=()):
    """去商品名、去空白标点、统一大小写后的反模板归一化文本。"""
    value = str(text or "")
    for name in sorted({str(n) for n in names if isinstance(n, str) and str(n).strip()}, key=len, reverse=True):
        if name in value:
            value = value.replace(name, "")
    return re.sub(r"[\s\W_]+", "", value.casefold(), flags=re.UNICODE)


def _exclusion_example_texts(example):
    if isinstance(example, dict):
        texts = [example.get(key) for key in ("evidence_quote", "reason")]
        texts = [text for text in texts if isinstance(text, str) and text.strip()]
        return texts or [json.dumps(example, ensure_ascii=False)]
    return [str(example or "")]


def vocab_exclusion_quality_errors(entries, cfg, roster=None):
    """B3-02 vocab side: exclude_examples cross-tag normalized template reuse and pool concentration."""
    policy = cfg.get("exclusion_quality_policy") or {}
    max_reuse = int(policy.get("max_cross_tag_reuse", 1))
    max_conc = float(policy.get("max_near_template_concentration", 0.5))
    min_len = int(policy.get("min_template_length", 24))
    names = _roster_app_names(roster) if roster else set()
    usage, tag_usage = {}, {}
    total_entries = 0
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            continue
        tid = str(entry.get("tag_id") or f"#{index}")
        examples = entry.get("exclude_examples")
        if not isinstance(examples, list):
            continue
        for pos, example in enumerate(examples):
            total_entries += 1
            templates = {
                normalize_exclusion_text(text, names)
                for text in _exclusion_example_texts(example)
            }
            for norm in templates - {""}:
                if len(norm) < min_len:
                    continue
                usage.setdefault(norm, set()).add((tid, pos))
                tag_usage.setdefault(norm, set()).add(tid)
    errors = []
    for norm, tags in sorted(tag_usage.items()):
        reuse = max(0, len(tags) - 1)
        if reuse > max_reuse:
            errors.append(
                f"exclude_examples 反模板拦截：归一化模板 {norm[:18]!r}… 被 {len(tags)} 个词条跨词复用"
                f"（复用 {reuse} 次 > 上限 {max_reuse}）：{sorted(tags)}"
            )
    if total_entries and usage:
        dominant = max(len(keys) for keys in usage.values())
        share = dominant / total_entries
        if share > max_conc:
            errors.append(
                f"exclude_examples 整池模板集中度 {share:.2f}（{dominant}/{total_entries}）超过上限 {max_conc}"
            )
    return errors


def _near_entry_text(item):
    if isinstance(item, str):
        return item
    if isinstance(item, dict):
        return json.dumps(item, ensure_ascii=False)
    return str(item or "")


def excluded_near_quality_errors(products, vocab_map, cfg, roster=None):
    """B3-02 corpus side: every excluded_near_tags item names an excluded candidate; pool concentration."""
    policy = cfg.get("exclusion_quality_policy") or {}
    max_conc = float(policy.get("max_near_template_concentration", 0.5))
    min_len = int(policy.get("min_template_length", 24))
    names = set(_roster_app_names(roster)) if roster else set()
    candidates = []
    for tid, entry in (vocab_map or {}).items():
        if not isinstance(entry, dict):
            continue
        label = entry.get("label_zh") if isinstance(entry.get("label_zh"), str) else ""
        candidates.append((str(tid), label))
    for prod in products:
        if not isinstance(prod, dict):
            continue
        name = prod.get("app_name")
        if isinstance(name, str) and len(name.strip()) >= 2:
            names.add(name.strip())
    errors, usage = [], {}
    total_entries = 0
    for prod in products:
        if not isinstance(prod, dict):
            continue
        uid, pname = _product_label(prod)
        final_tids = {
            str(tag.get("tag_id")) for tag in (prod.get("tags") or [])
            if isinstance(tag, dict) and tag.get("tag_id")
        }
        exclusions = prod.get("excluded_near_tags")
        if not isinstance(exclusions, list):
            continue
        for index, item in enumerate(exclusions):
            total_entries += 1
            text = _near_entry_text(item)
            explicit_tid = item.get("tag_id") if isinstance(item, dict) else None
            named = False
            for tid, label in candidates:
                if tid in final_tids:
                    continue
                if (isinstance(explicit_tid, str) and explicit_tid == tid) or re.search(
                    rf"(?<![A-Za-z0-9_]){re.escape(tid)}(?![A-Za-z0-9_])", text, re.IGNORECASE
                ) or (len(label) >= 2 and label in text):
                    named = True
                    break
            if not named:
                errors.append(
                    f"{pname} ({uid}): excluded_near_tags[{index}] 未具名任何被排除候选标签（须写出被排除词的 tag_id 或中文名）"
                )
            norm = normalize_exclusion_text(text, names)
            if len(norm) >= min_len:
                usage.setdefault(norm, set()).add((uid, index))
    if total_entries and usage:
        dominant = max(len(keys) for keys in usage.values())
        share = dominant / total_entries
        if share > max_conc:
            errors.append(
                f"excluded_near_tags 整池模板复用集中度 {share:.2f}（{dominant}/{total_entries}）超过上限 {max_conc}"
            )
    return errors


def pass1_cross_track_errors(products, pass1_by_uid, vocab_map, cfg, roster=None):
    """B3-02: Pass 1 cross-track theme candidate must be answered in excluded_near_tags."""
    theme_entries = []
    for tid, entry in (vocab_map or {}).items():
        if not isinstance(entry, dict) or entry.get("axis") != "theme_primary":
            continue
        track = entry.get("naming_track")
        if track not in ("venue_loop", "object_operation"):
            continue
        theme_entries.append((str(tid), str(entry.get("label_zh") or ""), track))
    errors = []
    for prod in products:
        if not isinstance(prod, dict):
            continue
        uid, pname = _product_label(prod)
        row = (pass1_by_uid or {}).get(uid)
        if not isinstance(row, dict):
            continue
        final_track = theme_naming_track(prod, vocab_map, cfg)
        if not final_track:
            continue
        exclusions = prod.get("excluded_near_tags")
        response = " ".join(_near_entry_text(item) for item in exclusions) if isinstance(exclusions, list) else ""
        seen = set()
        for tag in row.get("free_tags") or []:
            if not isinstance(tag, dict) or tag.get("axis") != "theme_primary":
                continue
            cand_label = str(tag.get("label_zh") or "").strip()
            cand_id = str(tag.get("tag_id") or "").strip()
            if not cand_label and not cand_id:
                continue
            cross = []
            for tid, label, track in theme_entries:
                if track == final_track:
                    continue
                if (cand_id and cand_id == tid) or (cand_label and label and cand_label == label):
                    cross.append((tid, label))
            for tid, label in cross:
                if (tid, label) in seen:
                    continue
                seen.add((tid, label))
                if tid in response or (label and label in response) or (cand_label and cand_label in response):
                    continue
                errors.append(
                    f"{pname} ({uid}): pass1 跨轨候选词 {label or tid!r}（{tid}，属另一轨）未在 excluded_near_tags 次选排除中回应"
                )
    return errors
