"""Stage 2 Tag Quality Control: vocab gate, slot/evidence gate, blind sampling, consistency & finalization.

Pure Python standard library. Reads rules exclusively from configs/tag_blacklist.json.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from copy import deepcopy
from datetime import date, datetime, timezone
import json
from pathlib import Path
import random
import re
import sys
from tempfile import NamedTemporaryFile

sys.dont_write_bytecode = True

SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import common
from common import digest, read, write
from signoff_view import (
    _signoff_diff,
    _signoff_matrix,
    _signoff_sample_ids,
    _signoff_table,
    _write_signoff,
    render_signoff,
)


NARRATIVE_AXIS = "narrative_motif"
INTENSITY_AXIS = "narrative_intensity"
OFFICIAL_MORPHEMES = ("复建", "复耕", "选装", "物业", "镇区", "影都", "复苏", "矩阵", "体系")
COMPOUND_LABEL_RE = re.compile(r"[/／、()（）\[\]［］【】或]")
NOTE_PLACEHOLDER_RE = re.compile(r"同上|如上|同前|见上|\b(?:same\s+as\s+above|ditto)\b", re.IGNORECASE)
UID_PLACEHOLDER_RE = re.compile(
    r"同上|如上|同前|见上|占位|待补|待填|待定|"
    r"(?:^|[\W_])(?:same\s+as\s+above|ditto|tbd|n/a|none|null|unknown|placeholder|missing_id|x{3,})(?:$|[\W_])",
    re.IGNORECASE,
)
_FACT_PREFIX_BLOCK_RE = re.compile(r"^\s*【主盲核对实值：[^】]*】\s*")
FACT_PREFIX_AXES = (
    ("theme_match", "主题材", "primary_theme", "blind_theme"),
    ("presentation_match", "呈现", "primary_presentation", "blind_presentation"),
    ("fusion_match", "融合", "primary_fusion", "blind_fusion"),
    ("narrative_intensity_match", "叙事强度", "primary_narrative_intensity", "blind_narrative_intensity"),
    ("narrative_match", "叙事类型", "primary_narrative_motif", "blind_narrative_motif"),
    ("visual_unit_match", "判定单元", "primary_visual_unit", "blind_visual_unit"),
)
NEXT_ACTIONS = {
    "validate-vocab": "按 errors 修订 --vocab，或核对 --roster、--pass1 与 --gaps 指向的名单、逐图记录和补图记录，再运行 validate-vocab。",
    "validate-tags": "按 errors 核对标签、证据和呈现判定单元，补齐所需字段后重新运行 tag_qc.py validate-tags。",
    "evaluate": "按 errors 核对 --blind 的协议披露、模型记录与样本，或按报告阈值复核 --tags 与 --blind。改完重新运行本次 tag_qc.py evaluate 命令。",
    "finalize": "按 errors 补齐 --adjudications 的正式裁决与叙事证据，若盲测未通过或披露有误则先用 evaluate 重出 --qc。改完重新运行本次 tag_qc.py finalize 命令。",
}


def _main_tags(product):
    return [tag for tag in product.get("tags") or [] if tag.get("slot") != NARRATIVE_AXIS]


def _active_slots(cfg):
    slots = cfg["slots"]["axes"]
    if cfg["presentation_policy"].get("enabled", False):
        return slots
    return {axis: rule for axis, rule in slots.items() if axis != "presentation"}


def _active_tag_limits(cfg, active_slots):
    slots = cfg["slots"]
    limits = slots["pass2_final_tags_per_product"]
    inactive = [rule for axis, rule in slots["axes"].items() if axis not in active_slots]
    return tuple(int(limits[bound]) - sum(int(rule[bound]) for rule in inactive) for bound in ("min", "max"))


def _narrative_values(product):
    values = []
    if product.get(NARRATIVE_AXIS) not in (None, ""):
        values.append(product[NARRATIVE_AXIS])
    values.extend(
        tag.get("value") or tag.get("label_zh") or tag.get("tag_id")
        for tag in product.get("tags") or [] if tag.get("slot") == NARRATIVE_AXIS
    )
    return values


def _checked_narrative(product, allowed):
    values = _narrative_values(product)
    if len(values) > 1 or any(not isinstance(v, str) or v not in allowed for v in values):
        raise ValueError(f"{product.get('unified_app_id')}: invalid narrative_motif {values!r}; expected at most one controlled value")
    return next(iter(values), None)


def _checked_narrative_intensity(prod, cfg):
    uid = prod.get("unified_app_id")
    intensity = prod.get(INTENSITY_AXIS)
    allowed = cfg[INTENSITY_AXIS]["controlled_enum"]
    if intensity not in allowed:
        raise ValueError(f"{uid}: invalid narrative_intensity {intensity!r}; expected one of {allowed}")
    motif = _checked_narrative(prod, cfg[NARRATIVE_AXIS]["controlled_enum"])
    linkage = cfg[INTENSITY_AXIS]["motif_linkage"][intensity]
    if linkage == "must_be_null" and motif is not None:
        raise ValueError(f"{uid}: narrative_motif must be empty for {intensity}")
    if linkage == "must_be_non_null" and motif is None:
        raise ValueError(f"{uid}: narrative_motif is required for {intensity}")
    return intensity


def _narrative_evidence_errors(prod, intensity, sources, cfg):
    pname = prod.get("app_name") or prod["unified_app_id"]
    evidence = prod.get("narrative_evidence")
    if not isinstance(evidence, list) or any(not isinstance(item, dict) for item in evidence):
        return [f"{pname}: narrative_evidence must be an array of objects"]

    policy = cfg[INTENSITY_AXIS]["evidence_policy"]
    high_types = set(policy["high_reliability_types"])
    non_mkt_types = set(cfg["evidence_rules"]["non_marketing_evidence_types"])
    errors = []
    distinct = set()
    for idx, item in enumerate(evidence):
        label = f"{pname}/narrative_evidence[{idx}]"
        ev_type = item.get("evidence_type")
        ev_src = item.get("evidence_source_id")
        ev_quote = item.get("evidence_quote")
        marketing_only = item.get("marketing_only")
        if marketing_only is True or ev_type == "ad_creative":
            errors.append(f"{label}: marketing-only evidence forbidden for narrative_evidence")
        elif marketing_only is not False:
            errors.append(f"{label}: marketing_only must be false")
        elif not isinstance(ev_type, str) or ev_type not in non_mkt_types:
            errors.append(f"{label}: invalid evidence_type {ev_type!r}")
        elif not isinstance(ev_src, str) or not ev_src.strip() or (sources is not None and ev_src not in sources):
            errors.append(f"{label}: unknown evidence_source_id {ev_src!r} in bundle sources")
        elif not isinstance(ev_quote, str) or not ev_quote.strip():
            errors.append(f"{label}: missing evidence_quote")
        else:
            distinct.add((ev_type, ev_src))

    if intensity == "无剧情":
        if len(distinct) < policy["min_evidence_for_none"]:
            errors.append(f"{pname}: 无剧情 requires at least one non-marketing verification record")
    elif prod.get("confidence") != "low":
        high_count = sum(ev_type in high_types for ev_type, _ in distinct)
        if len(distinct) < policy["min_evidence_for_story"] or high_count < policy["min_high_reliability_for_story"]:
            errors.append(f"{pname}: {intensity} requires at least two distinct non-marketing records, including one high-reliability source")
    return errors


def _narrative_copy_errors(prod, tags):
    evidence = prod.get("narrative_evidence")
    if not isinstance(evidence, list):
        return []

    presentation_quotes = {
        "".join(quote.split()).casefold()
        for tag in tags
        if tag.get("slot") == "presentation"
        and isinstance(quote := tag.get("evidence_quote"), str)
        and quote.strip()
    }
    errors = []
    uid = prod["unified_app_id"]
    for index, item in enumerate(evidence):
        quote = item.get("evidence_quote") if isinstance(item, dict) else None
        if isinstance(quote, str) and "".join(quote.split()).casefold() in presentation_quotes:
            errors.append(
                f"{uid}: narrative_evidence[{index}].evidence_quote duplicates presentation evidence_quote"
            )
    return errors


def load_blacklist_cfg() -> dict:
    return read(SKILL_ROOT / "configs/tag_blacklist.json")


def normalize_term(value: str) -> str:
    return re.sub(r"[\s\-_.,!?:;/·•()（）【】\[\]\"'’]+", "", str(value or "").strip().lower())


def _normalize_boilerplate_quote(quote: str, candidate_names: list[str]) -> str:
    """Strip a real game-name prefix, then punctuation, leaving only letters and digits."""
    s = str(quote or "").strip()
    if len(s) >= 2 and (s[0], s[-1]) in {('"', '"'), ("'", "'"), ("“", "”"), ("‘", "’")}:
        s = s[1:-1].strip()
    for raw_name in candidate_names:
        name = str(raw_name or "").strip()
        if not name:
            continue
        pattern = re.compile(
            r"^(?:[《\"'“‘]\s*" + re.escape(name) + r"\s*[》\"'”’]|" + re.escape(name) + r")\s*[：:\-—｜|]\s*",
            re.IGNORECASE,
        )
        if pattern.match(s):
            s = pattern.sub("", s, count=1)
            break
    return re.sub(r"[\s\W_]+", "", s.casefold(), flags=re.UNICODE)


def build_banned_set(cfg: dict) -> set[str]:
    banned = set()
    terms = cfg.get("banned_generic_terms", {})
    for group_key, group_val in terms.items():
        if group_key == "matching_policy" or not isinstance(group_val, dict):
            continue
        for lang_list in group_val.values():
            if isinstance(lang_list, list):
                for item in lang_list:
                    banned.add(normalize_term(item))
    return banned


def _extract_vocab_entries(vocab_obj) -> list[dict]:
    if isinstance(vocab_obj, list):
        return vocab_obj
    if isinstance(vocab_obj, dict):
        for key in ("tags", "vocab", "entries"):
            if isinstance(vocab_obj.get(key), list):
                return vocab_obj[key]
    raise ValueError("vocab JSON must be a list or contain a 'tags'/'vocab' array")


def _extract_product_list(obj) -> list[dict]:
    if isinstance(obj, list):
        return obj
    if isinstance(obj, dict) and isinstance(obj.get("products"), list):
        return obj["products"]
    raise ValueError("JSON must be a list or contain a 'products' array")


def _nonempty(value):
    return bool(value.strip()) if isinstance(value, str) else bool(value)


def _seed_singleton_config(cfg: dict) -> tuple[bool, bool, set[str], dict[str, dict], str]:
    policy = cfg.get("seed_singleton_policy") or {}
    enabled = policy.get("allow_verified_seed_singleton_in_full") is True
    require_report = policy.get("require_in_report_hit") is True
    allowed_raw = {
        str(tid).strip()
        for tid in (policy.get("allowed_seed_tag_ids") or [])
        if tid is not None and str(tid).strip()
    }
    catalog = {
        str(item["tag_id"]): item
        for item in (cfg.get("seed_theme_catalog") or [])
        if isinstance(item, dict) and item.get("tag_id")
    }
    warning_type = str(policy.get("warning_type") or "seed_singleton_retained")
    return enabled, require_report, allowed_raw, catalog, warning_type


def _seed_singleton_failure_reason(
    entry: dict,
    only: str,
    roster: dict,
    cfg: dict,
    *,
    check_examples: bool,
) -> str | None:
    """Return None if outside seed_singleton_policy, '' if eligible and verified, or an error message."""
    tid = str(entry.get("tag_id") or "")
    ss_enabled, ss_require_report, allowed_raw, catalog, _ = _seed_singleton_config(cfg)
    if not ss_enabled or tid not in allowed_raw or tid not in catalog:
        return None

    spec = catalog[tid]
    legacy_domain_map = cfg.get("legacy_domain_id_map") or {}
    raw_domain = entry.get("parent_domain")
    resolved_domain = (
        legacy_domain_map.get(raw_domain, raw_domain) if isinstance(raw_domain, str) else raw_domain
    )
    if not isinstance(raw_domain, str) or resolved_domain != spec.get("parent_domain"):
        return (
            f"{tid}: 基准词存量单例 parent_domain={raw_domain!r} 与目录定义 "
            f"{spec.get('parent_domain')!r} 不一致，默认阻断"
        )
    zh = str(entry.get("label_zh") or "").strip()
    if zh != str(spec.get("label_zh") or "").strip():
        return (
            f"{tid}: 基准词存量单例 label_zh={zh!r} 与目录定义 {spec.get('label_zh')!r} 不一致，默认阻断"
        )
    if not str(entry.get("definition") or "").strip():
        return f"{tid}: 基准词存量单例缺少非空 definition，默认阻断"

    if check_examples:
        non_mkt_types = set((cfg.get("evidence_rules") or {}).get("non_marketing_evidence_types") or [])
        examples = entry.get("include_examples") if isinstance(entry.get("include_examples"), list) else []
        has_non_mkt = any(
            isinstance(ex, dict)
            and isinstance(ex.get("unified_app_id"), str)
            and ex.get("unified_app_id").strip() == only
            and ex.get("marketing_only") is not True
            and ex.get("evidence_type") in non_mkt_types
            and isinstance(ex.get("evidence_source_id"), str)
            and bool(ex.get("evidence_source_id").strip())
            and isinstance(ex.get("evidence_quote"), str)
            and bool(ex.get("evidence_quote").strip())
            and not NOTE_PLACEHOLDER_RE.search(ex.get("evidence_quote"))
            for ex in examples
        )
        if not has_non_mkt:
            return (
                f"{tid}: 基准词存量单例缺少针对唯一命中 {only} 的有效非买量 include_examples 原证，默认阻断"
            )

    if not roster:
        return (
            f"{tid}: 基准词存量单例缺少名册（--roster/--bundle），无法核实 {only} 的 "
            "in_report=true 存量身份，默认阻断"
        )
    app = roster.get(only)
    if not isinstance(app, dict):
        return f"{tid}: 基准词存量单例唯一命中 {only} 不在冻结名册中，无法核实存量身份，默认阻断"
    if ss_require_report and app.get("in_report") is not True:
        return (
            f"{tid}: 基准词存量单例唯一命中 {only} 的 in_report={app.get('in_report')!r}（非布尔真 true），"
            "仅允许报告名单存量产品触发保留，默认阻断"
        )
    roles = app.get("roles") if isinstance(app.get("roles"), list) else []
    if app.get("is_new_release") is True or "new_release" in roles:
        return f"{tid}: 基准词存量单例唯一命中 {only} 属新品，须改标 emerging=true 走新品分支，默认阻断"
    return ""


def _venue_skin_errors(prod: dict, cfg: dict) -> tuple[str | None, list[str]]:
    vs_policy = cfg.get("venue_skin_policy") or {}
    field_name = str(vs_policy.get("field_name") or "venue_skin")
    required = bool(vs_policy.get("required", False))
    min_chars = int(vs_policy.get("min_chars", 2))
    max_chars = int(vs_policy.get("max_chars", 8))
    forbidden_terms = [
        term.strip()
        for term in (vs_policy.get("forbidden_hyperbole_terms") or [])
        if isinstance(term, str) and term.strip()
    ]

    uid = str(prod.get("unified_app_id") or "")
    pname = prod.get("app_name") or uid
    raw_val = prod.get(field_name)
    if raw_val is None:
        if required:
            return None, [f"{pname} ({uid}): missing required {field_name}"]
        return None, []
    if not isinstance(raw_val, str):
        return None, [f"{pname} ({uid}): {field_name} must be a string"]

    cleaned = raw_val.strip()
    if not cleaned:
        return None, [f"{pname} ({uid}): {field_name} must not be empty or whitespace"]

    errors = []
    if len(cleaned) < min_chars or len(cleaned) > max_chars:
        errors.append(
            f"{pname} ({uid}): {field_name} {cleaned!r} length {len(cleaned)} outside [{min_chars}, {max_chars}]"
        )
    folded = cleaned.casefold()
    hits = [term for term in forbidden_terms if term.casefold() in folded]
    if hits:
        errors.append(
            f"{pname} ({uid}): {field_name} {cleaned!r} 命中买量浮夸禁词 {hits!r}；"
            "请改写为 2–8 字平实日常的中性场所或物件名词（如将「帝国历史博物馆」改写为「历史博物馆」）"
        )
    if errors:
        return None, errors
    return cleaned, []


def _presentation_vocab_errors(item, forbidden_terms, dimension_tokens, dimension_re):
    tid = str(item.get("tag_id") or "")
    errors = []
    for field in ("definition", "include_examples"):
        value = item.get(field)
        texts = value if isinstance(value, list) else [value]
        normalized = [normalize_term(text) for text in texts]
        for term, original in forbidden_terms.items():
            if any(term in text for text in normalized):
                errors.append(f"{tid}: cross-axis term '{original}' in presentation {field}")

    if item.get("render_tech_verified") is True and _nonempty(item.get("render_tech_evidence")):
        return errors
    fields = []
    if dimension_tokens.intersection(tid.casefold().split("_")):
        fields.append("tag_id")
    fields.extend(
        field for field in ("label_zh", "label_en")
        if dimension_re and dimension_re.search(str(item.get(field) or ""))
    )
    if fields:
        errors.append(
            f"{tid}: presentation dimension token in {', '.join(fields)} requires "
            "render_tech_verified=true and nonempty render_tech_evidence"
        )
    return errors


def _frozen_axis_errors(item, tid, frozen_specs, legacy_ids):
    """Presentation axis is a closed set: no new words, no renames, no pinyin fallback."""
    if tid in legacy_ids:
        return [f"{tid}: 呈现轴禁拼音回退与改名，v0.2.0 拼音 ID 应为封印词 {legacy_ids[tid]}"]
    spec = frozen_specs.get(tid)
    if spec is None:
        return [f"{tid}: 呈现轴为冻结闭集，tag_id 不在 frozen_vocab 的 {len(frozen_specs)} 条之内（禁增词）"]
    drifted = [field for field in ("label_zh", "label_en", "definition")
               if str(item.get(field) or "").strip() != str(spec.get(field) or "").strip()]
    if drifted:
        return [f"{tid}: 封印词被改名，{'、'.join(drifted)} 与 frozen_vocab 不一致"]
    return []


def _irreducibility_errors(tid, note, hits):
    if not isinstance(note, dict):
        return [f"{tid}: irreducibility_note requires groups and products arrays"]
    errors = []
    for level in ("groups", "products"):
        rows = note.get(level)
        label = f"{tid}: irreducibility_note.{level}"
        if not isinstance(rows, list) or not rows or any(not isinstance(row, dict) for row in rows):
            errors.append(f"{label} must be a nonempty array of objects")
            continue
        covered = set()
        for row in rows:
            placeholder = NOTE_PLACEHOLDER_RE.search(json.dumps(row, ensure_ascii=False))
            if placeholder:
                errors.append(f"{label} contains placeholder {placeholder[0]!r}")
            if level == "groups":
                members = row.get("hit_app_ids")
                if not isinstance(members, list) or not members:
                    errors.append(f"{label} requires hit_app_ids for each group")
                    continue
            else:
                members = [row.get("unified_app_id")]
            covered.update(str(uid) for uid in members)
        if covered != hits:
            errors.append(f"{label} must cover hit_app_ids: missing {sorted(hits - covered)}, extra {sorted(covered - hits)}")
    return errors


def _valid_screenshot_review(review, file_count, kinds):
    return isinstance(review, list) and len(review) == file_count and all(
        isinstance(shot, dict) and type(shot.get("screenshot_index")) is int
        and shot["screenshot_index"] == index and shot.get("image_kind") in kinds
        for index, shot in enumerate(review, 1)
    )


def _vocab_pass1_audit(args, roster, pass1, visual_policy, errors):
    reviews, units = {}, {}
    for row in _extract_product_list(pass1):
        uid = str(row["unified_app_id"])
        if uid in reviews or uid not in roster:
            errors.append(f"{uid}: duplicate Pass 1 record or product outside --roster")
        reviews[uid] = row
    totals, missing_halves, zero_gameplay = Counter(), defaultdict(set), set()
    kinds = visual_policy["image_kind_enum"]
    for uid, product in roster.items():
        genre = product["primary_subgenre"]
        totals[genre] += 1
        row = reviews.get(uid)
        if row is None:
            errors.append(f"{uid}: --pass1 is missing screenshots_reviewed and screenshot_review")
            continue
        files = product.get("screenshot_files", [])
        if row.get("screenshots_reviewed") != files or len(set(files)) != len(files):
            errors.append(f"{uid}: screenshots_reviewed must match all roster screenshot_files in order without duplicates")
        review = row.get("screenshot_review")
        if not _valid_screenshot_review(review, len(files), kinds):
            errors.append(f"{uid}: screenshot_review must list indices 1 through {len(files)} in order with a valid image_kind")
            continue
        if all(shot["image_kind"] in visual_policy["forbidden_presentation_image_kinds"] for shot in review):
            zero_gameplay.add(uid)
            units[uid] = "promo_or_portrait_only"
            continue
        unit = row.get("visual_unit") or next(
            (tag["visual_unit"] for tag in row.get("free_tags", [])
             if tag.get("axis") == "presentation" and tag.get("visual_unit")),
            None,
        )
        if unit not in visual_policy["controlled_enum"] or unit == "promo_or_portrait_only":
            errors.append(f"{uid}: --pass1 requires a gameplay visual_unit for reviewed gameplay")
        units[uid] = unit
        if genre in ("merge", "match_3") and unit in ("gameplay_board", "main_scene"):
            missing_halves[genre].add(uid)

    _check_l3_supplements(args, totals, missing_halves, errors)
    return reviews, units, zero_gameplay, {
        genre: {"roster_count": totals[genre], "L3": len(missing_halves[genre]),
                "missing_half_app_ids": sorted(missing_halves[genre])}
        for genre in ("merge", "match_3") if totals[genre]
    }


def _validate_gap_register(args, errors) -> tuple[Path | None, set[str]]:
    gap_path = (
        Path(args.gaps)
        if getattr(args, "gaps", None)
        else (Path(args.roster).with_name("gap_register.json") if getattr(args, "roster", None) else None)
    )
    if gap_path is None or (not getattr(args, "gaps", None) and not gap_path.is_file()):
        return gap_path, set()

    def add_err(msg: str) -> None:
        if msg not in errors:
            errors.append(msg)

    try:
        gaps = common.load_gap_register(gap_path, strict=False)
    except json.JSONDecodeError as exc:
        add_err(f"gap_register.json ({gap_path}): {exc}")
        return gap_path, set()
    except ValueError as exc:
        add_err(f"gap_register.json ({gap_path}): {exc}")
        data = common.read(gap_path)
        entries = data.get("gaps") if isinstance(data, dict) else data
        if not isinstance(entries, list):
            return gap_path, set()
        gaps = []
        for index, entry in enumerate(entries, start=1):
            try:
                common.validate_gap_entries([entry], strict=False)
            except ValueError as row_error:
                message = str(row_error).replace("缺项登记第 1 条", f"缺项登记第 {index} 条", 1)
                add_err(f"gap_register.json ({gap_path}): {message}")
            else:
                gaps.append(entry)
    return gap_path, common.l3_supplemented_uids(gaps)


def _check_l3_supplements(args, totals, missing_halves, errors):
    gap_path, supplemented = _validate_gap_register(args, errors)
    over_limit = {genre: ids for genre, ids in missing_halves.items() if len(ids) * 10 > totals[genre] * 3}
    for genre, ids in sorted(over_limit.items()):
        missing = sorted(ids - supplemented)
        if missing:
            errors.append(f"{genre}: L3 缺半边 {len(ids)}/{totals[genre]}，缺补图记录 ({gap_path}): {', '.join(missing)}")


def _valid_screenshot_index(value):
    indices = value if isinstance(value, list) else [value]
    return bool(indices) and all(type(index) is int and index > 0 for index in indices)


def _visual_confidence_error(tag, uid, confidence, cfg):
    unit = tag.get("visual_unit")
    if unit in cfg["visual_unit_policy"]["forbidden_high_conf_units"] and confidence != "low":
        return f"{uid}: presentation visual_unit {unit} requires confidence=low"
    return None


def _promo_presentation_error(tag, uid, confidence, review, visual_policy):
    screenshot_index = tag.get("screenshot_index")
    indices = screenshot_index if isinstance(screenshot_index, list) else [screenshot_index]
    if review:
        reviewed_indices = {shot["screenshot_index"] for shot in review if type(shot.get("screenshot_index")) is int}
        if not _valid_screenshot_index(screenshot_index) or any(index not in reviewed_indices for index in indices):
            return f"{uid}/{tag.get('tag_id')}: presentation screenshot_index {indices} outside screenshot_review"
    if tag.get("visual_unit") == "promo_or_portrait_only" and confidence == "low":
        return None

    forbidden_kinds = visual_policy["forbidden_presentation_image_kinds"]
    forbidden_indices = [
        shot["screenshot_index"]
        for shot in review
        if shot.get("image_kind") in forbidden_kinds
        and type(shot.get("screenshot_index")) is int
        and shot["screenshot_index"] in indices
    ]
    if forbidden_indices or tag.get("image_kind") in forbidden_kinds:
        indices = forbidden_indices or indices
        return f"{uid}/{tag.get('tag_id')}: presentation screenshot_index {indices} uses promo_only evidence"
    return None


def _protocol_disclosure_error(disclosure, record, protocol):
    if not isinstance(disclosure, str) or not disclosure.strip():
        return "protocol_disclosure must be nonempty text"
    if isinstance(record, dict) and record:
        return None
    allowed_disclosures = protocol.get("allowed_disclosures", [protocol["disclosure_label"]])
    if disclosure.strip() in allowed_disclosures:
        return None
    markers = [*protocol["unverified_model_name_patterns"], "未核实与主会话同模型", "跨模型"]
    hits = [marker for marker in markers if marker.casefold() in disclosure.casefold()]
    if hits:
        return f"protocol_disclosure contains unverified model or cross-model claims {hits!r}; requires nonempty harness_model_record"
    return None


def _label_policy_errors(entries, hits_by_id, preset, roster, roster_doc, cfg, *, warn=None, products_by_uid=None):
    errors = []
    ni_policy = cfg.get("noise_isolation_policy") or {}
    ni_field = ni_policy.get("field_name", "noise_isolation")
    ni_reason_field = ni_policy.get("require_reason_field", "noise_isolation_reason")
    ni_max = int(ni_policy.get("max_isolated_tags_in_full", 2))
    ni_marked = []
    _, _, ss_allowed_raw, _, ss_warning_type = _seed_singleton_config(cfg)
    non_mkt_types = set(cfg["evidence_rules"]["non_marketing_evidence_types"])
    for item in entries:
        tid = str(item.get("tag_id") or "")
        axis = str(item.get("axis") or "")
        hits = hits_by_id.get(tid, set())
        waist_single_hit = (
            len(hits) == 1
            and item.get("emerging") is not True
            and axis in ("theme_primary", "fusion_secondary")
            and roster.get(next(iter(hits)), {}).get("in_report") is False
        )
        suppressed_waist_noise = waist_single_hit and preset == "full" and axis == "theme_primary"
        if item.get(ni_field) is True:
            if tid in ss_allowed_raw:
                errors.append(
                    f"{tid}: {ni_field}=true 与 seed_singleton_policy（allowed_seed_tag_ids）"
                    "两条单例例外路径互斥，不得叠加"
                )
            if preset != "full" or axis != "theme_primary":
                errors.append(f"{tid}: {ni_field}=true is only allowed on theme_primary in full preset")
            if item.get("emerging") is True:
                errors.append(f"{tid}: {ni_field}=true cannot be combined with emerging=true")
            if len(hits) != 1:
                errors.append(f"{tid}: {ni_field}=true requires exactly one hit, got {len(hits)}")
            elif not roster:
                errors.append(f"{tid}: {ni_field}=true requires nonempty --roster")
            else:
                ni_uid = next(iter(hits))
                ni_app = roster.get(ni_uid)
                if not isinstance(ni_app, dict):
                    errors.append(f"{tid}: {ni_field}=true hit {ni_uid} is not in --roster")
                elif ni_app.get("in_report") is False:
                    if not suppressed_waist_noise:
                        errors.append(f"{tid}: {ni_field}=true is not allowed for discovery_waist product")
                elif ni_app.get("in_report") is not True:
                    errors.append(
                        f"{tid}: {ni_field}=true hit {ni_uid} requires boolean in_report=true, "
                        f"got {ni_app.get('in_report')!r}"
                    )
            reason_val = str(item.get(ni_reason_field) or "").strip()
            if not reason_val:
                errors.append(f"{tid}: {ni_field}=true requires nonempty {ni_reason_field}")
            if not suppressed_waist_noise:
                ni_marked.append(tid)
        if len(hits) == 1 and item.get("emerging") is not True:
            only = next(iter(hits))
            if axis in ("theme_primary", "fusion_secondary") and roster.get(only, {}).get("in_report") is False:
                errors.append(
                    f"{tid}: {axis} 单命中且唯一命中 {only} 属发现池腰部（in_report=False），"
                    "腰部单命中需 emerging=true 或补第二款实证，默认阻断"
                )
                continue
            if preset != "full" or axis != "theme_primary":
                if warn:
                    warn(tid, "one hit without emerging=true")
            elif item.get(ni_field) is True:
                if warn and tid not in ss_allowed_raw:
                    warn(tid, "one hit with noise_isolation=true", reason_val)
            else:
                ss_res = _seed_singleton_failure_reason(item, only, roster, cfg, check_examples=True)
                if ss_res == "":
                    if warn:
                        app_name = str(roster[only].get("app_name") or only)
                        warn(
                            tid,
                            ss_warning_type,
                            f"命中许可基准词存量报告单例 {app_name} ({only})，"
                            "凭独立实物介质或专有空间非买量实证受控保留",
                            hit_app_id=only,
                            app_name=app_name,
                        )
                    if products_by_uid is not None:
                        prod = products_by_uid.get(only) or {}
                        theme_tag = next(
                            (
                                t for t in (prod.get("tags") or [])
                                if isinstance(t, dict) and t.get("slot") == "theme_primary" and t.get("tag_id") == tid
                            ),
                            None,
                        )
                        if (
                            not isinstance(theme_tag, dict)
                            or theme_tag.get("marketing_only") is True
                            or theme_tag.get("evidence_type") not in non_mkt_types
                            or not isinstance(theme_tag.get("evidence_source_id"), str)
                            or not theme_tag.get("evidence_source_id").strip()
                            or not isinstance(theme_tag.get("evidence_quote"), str)
                            or not theme_tag.get("evidence_quote").strip()
                        ):
                            errors.append(
                                f"{tid}: 基准词存量单例终裁产品 {only} 的 theme_primary 标签缺少有效非买量实证，默认阻断"
                            )
                elif isinstance(ss_res, str):
                    errors.append(ss_res)
                else:
                    errors.append(
                        f"{tid}: full 模式下非新品单命中主题材默认阻断，须归并入基准词或上位具体词"
                        f"（榜单异质样本须标 {ni_field}=true 并填 {ni_reason_field}）"
                    )
        if item.get("emerging") is True:
            if roster_doc is None:
                errors.append(f"{tid}: emerging=true requires --roster")
            elif preset == "full" and len(hits) >= cfg["emerging_policy"]["revert_to_false_on_full_hits_min"]:
                errors.append(f"{tid}: emerging must be false in full after {len(hits)} hits")
            elif len(hits) != 1:
                errors.append(f"{tid}: emerging=true requires exactly one hit")
            else:
                uid = next(iter(hits))
                app = roster.get(uid, {})
                window = (roster_doc.get("new_release_window") or {}) if isinstance(roster_doc, dict) else {}
                try:
                    start, end, launch = (date.fromisoformat(value) for value in (
                        window.get("start"), window.get("end"), app.get("effective_launch_date")
                    ))
                except (TypeError, ValueError):
                    errors.append(f"{tid}: emerging hit {uid} requires an effective_launch_date and new_release_window dates")
                else:
                    if app.get("is_new_release") is not True or not start <= launch <= end:
                        errors.append(f"{tid}: emerging hit {uid} must be a verified new release within new_release_window")
    for tid in ni_marked[ni_max:]:
        errors.append(f"{tid}: {ni_field}=true count exceeds max_isolated_tags_in_full ({ni_max})")
    return errors


def _validate_vocab_entries(entries, args, cfg, *, fmt, axes, primary_domain_ids, legacy_domain_map,
                            axis_forbidden, morphemes, banned, id_re, roster, roster_doc, seed_catalog,
                            warn, axis_frozen, frozen_specs, legacy_ids, forbidden_terms,
                            dimension_tokens, dimension_re):
    errors = []
    seen_ids, seen_zh, seen_en = set(), set(), set()
    boilerplate_quotes = defaultdict(set)
    entry_map = {}
    hits_by_axis = defaultdict(set)
    hits_by_id = {}
    for idx, item in enumerate(entries):
        tid = str(item.get("tag_id") or "")
        zh = str(item.get("label_zh") or "").strip()
        en = str(item.get("label_en") or "").strip()
        axis = str(item.get("axis") or "")
        if not id_re.fullmatch(tid):
            errors.append(f"[{idx}] invalid tag_id '{tid}' (must match {fmt['tag_id_regex']})")
        if tid in seen_ids:
            errors.append(f"duplicate tag_id: {tid}")
        seen_ids.add(tid)
        entry_map[tid] = item

        if not zh:
            errors.append(f"{tid}: missing label_zh")
        else:
            if len(zh) < fmt["label_zh_min_chars"]:
                errors.append(f"{tid}: label_zh '{zh}' requires at least {fmt['label_zh_min_chars']} characters")
            if len(zh) > int(fmt["label_zh_hard_max_chars"]):
                errors.append(f"{tid}: label_zh '{zh}' exceeds hard max {fmt['label_zh_hard_max_chars']} chars")
            elif len(zh) > int(fmt["label_zh_recommended_max_chars"]):
                warn(tid, "exceeds recommended", f"label_zh '{zh}' exceeds recommended {fmt['label_zh_recommended_max_chars']} chars")
            zh_norm = normalize_term(zh)
            if zh_norm in seen_zh:
                errors.append(f"{tid}: duplicate normalized label_zh '{zh}'")
            seen_zh.add(zh_norm)

        if fmt.get("require_label_en", True) and not en:
            errors.append(f"{tid}: missing label_en")
        if en:
            en_norm = normalize_term(en)
            if en_norm in seen_en:
                errors.append(f"{tid}: duplicate normalized label_en '{en}'")
            seen_en.add(en_norm)
        if axis not in axes | {NARRATIVE_AXIS}:
            errors.append(f"{tid}: invalid axis '{axis}' (expected one of {sorted(axes | {NARRATIVE_AXIS})})")
        if axis == "theme_primary":
            parent_domain = item.get("parent_domain")
            if parent_domain in (None, ""):
                errors.append(f"{tid}: missing parent_domain")
            else:
                resolved_domain = (legacy_domain_map.get(parent_domain, parent_domain)
                                   if isinstance(parent_domain, str) else parent_domain)
                if not isinstance(parent_domain, str) or resolved_domain not in primary_domain_ids:
                    errors.append(f"{tid}: invalid parent_domain {parent_domain!r} for {args.preset}")
            raw_track = item.get("naming_track")
            if raw_track is not None and not isinstance(raw_track, str):
                errors.append(f"{tid}: naming_track must be a string, got {type(raw_track).__name__}")
            else:
                track = raw_track.strip() if isinstance(raw_track, str) else ""
                seed_spec = seed_catalog.get(tid)
                seed_track = seed_spec.get("naming_track") if isinstance(seed_spec, dict) else None
                if not track and seed_spec is not None:
                    track = str(seed_track or "").strip()
                elif track and seed_spec is not None and track != seed_track:
                    errors.append(
                        f"{tid}: naming_track {track!r} mismatches seed_theme_catalog {seed_track!r}"
                    )
                if track not in {"venue_loop", "object_operation"}:
                    errors.append(
                        f"{tid}: missing or invalid naming_track {raw_track!r} (expected 'venue_loop' or 'object_operation')"
                    )
        if axis == NARRATIVE_AXIS and zh not in cfg[NARRATIVE_AXIS]["controlled_enum"]:
            errors.append(f"{tid}: invalid narrative_motif '{zh}'")
        hit_ids = item.get("hit_app_ids", [])
        hits = set()
        if not isinstance(hit_ids, list):
            errors.append(f"{tid}: hit_app_ids must be an array")
        else:
            hits = {str(uid).strip() for uid in hit_ids if uid is not None and str(uid).strip()}
            hits_by_id[tid] = hits
            if axis in axes:
                if len(hits) != len(hit_ids):
                    errors.append(f"{tid}: {axis} hit_app_ids contains duplicate or empty IDs")
                for uid in sorted(hits & hits_by_axis[axis]):
                    errors.append(f"{tid}: {axis} hit_app_ids overlap for {uid}")
            if args.roster:
                for uid in sorted(hits - roster.keys()):
                    errors.append(f"{tid}: {axis} hit_app_ids contains {uid} outside --roster")
            hits_by_axis[axis].update(hits)
            if axis in axes and not hits:
                errors.append(f"{tid}: hit_app_ids must contain at least one app ID")
        if fmt.get("require_definition", True) and not str(item.get("definition") or "").strip():
            errors.append(f"{tid}: missing definition")
        if fmt.get("require_include_and_exclude_examples", True):
            inc = item.get("include_examples")
            exc = item.get("exclude_examples")
            if not inc or (isinstance(inc, list) and not any(str(x).strip() for x in inc)):
                errors.append(f"{tid}: missing include_examples")
            if not exc or (isinstance(exc, list) and not any(str(x).strip() for x in exc)):
                errors.append(f"{tid}: missing exclude_examples")
        for field in ("include_examples", "exclude_examples"):
            examples = item.get(field) or []
            if not isinstance(examples, list):
                errors.append(f"{tid}: {field} must be an array")
                continue
            for example in examples:
                if field == "include_examples" and not isinstance(example, dict):
                    errors.append(f"{tid}: include_examples items must be objects")
                    continue
                uid = example.get("unified_app_id") if isinstance(example, dict) else None
                in_hits = uid is not None and str(uid) in hits
                if in_hits != (field == "include_examples"):
                    errors.append(f"{tid}: {field} unified_app_id {uid!r} conflicts with hit_app_ids")
                if field == "include_examples":
                    source_id = str(example.get("evidence_source_id") or "").strip()
                    quote = str(example.get("evidence_quote") or "").strip()
                    if not source_id or not quote:
                        errors.append(f"{tid}: include_examples requires nonempty evidence_source_id and evidence_quote")
                    if quote:
                        if NOTE_PLACEHOLDER_RE.search(quote):
                            errors.append(f"{tid}: include_examples contains placeholder text")
                        if axis == "theme_primary":
                            normalized_quote = _normalize_boilerplate_quote(
                                quote,
                                [roster.get(str(uid), {}).get("app_name") or "",
                                 str(example.get("app_name") or "")],
                            )
                            if normalized_quote:
                                boilerplate_quotes[normalized_quote].add(tid)

        for field_name, val in (("tag_id", tid), ("label_zh", zh), ("label_en", en)):
            normalized = normalize_term(val)
            if normalized in banned:
                errors.append(f"{tid}: banned generic term hit in {field_name}='{val}'")
            if COMPOUND_LABEL_RE.search(val):
                errors.append(f"{tid}: compound label in {field_name}='{val}'")
            for term in axis_forbidden.get(axis, []):
                if normalize_term(term) in normalized:
                    errors.append(f"{tid}: axis_forbidden_terms hit '{term}' in {field_name}='{val}'")
        if axis == "presentation":
            errors.extend(_presentation_vocab_errors(item, forbidden_terms, dimension_tokens, dimension_re))
            if axis_frozen:
                errors.extend(_frozen_axis_errors(item, tid, frozen_specs, legacy_ids))
        matched = [term for term in morphemes if normalize_term(term) in normalize_term(zh)]
        if matched:
            warn(tid, "official morphemes in label_zh", f"official morphemes in label_zh: {'、'.join(matched)}")

    for quote, tids in boilerplate_quotes.items():
        if len(tids) >= 3:
            for tid in sorted(tids):
                errors.append(f"{tid}: theme_primary include_examples repeats boilerplate quote across >=3 tags")
    errors.extend(_label_policy_errors(entries, hits_by_id, args.preset, roster, roster_doc, cfg, warn=warn))
    return errors, entry_map, hits_by_axis, hits_by_id


def _validate_vocab_concentration(cfg, *, policy, presentation_enabled, axis_frozen, entry_map,
                                  hits_by_axis, hits_by_id, metadata, warn):
    errors = []
    concentration = cfg["concentration_policy"]
    presentation_max_share = 0.0 if presentation_enabled else None
    concentration_gate_status = "passed"
    concentration_statuses = (
        "passed", "passed_with_irreducibility_note", "passed_with_concentration_waiver",
        "failed_irreducibility_note", "failed_missing_concentration_waiver",
    )
    for tid, item in entry_map.items():
        axis = item.get("axis")
        if axis not in concentration["axes"] or (axis == "presentation" and not presentation_enabled):
            continue
        hit_ids = hits_by_id.get(tid, set())
        hits = len(hit_ids & hits_by_axis[axis])
        axis_total = len(hits_by_axis[axis])
        share = hits / axis_total if axis_total else 0.0
        if axis == "presentation":
            presentation_max_share = max(presentation_max_share, share)
        warning_threshold = policy["max_share_warning"]
        if share <= warning_threshold:
            continue
        share_label = f"{axis} 单个标签占比 {hits}/{axis_total} ({share:.1%})"
        eligible = hits >= concentration["min_hits"] or axis_total >= concentration["min_axis_denominator"]
        if not eligible:
            warn(tid, "small_denominator", f"{share_label}，小分母，未达集中度核验门槛")
            continue
        warn(tid, f"{axis} hit share", f"{share_label} 超过 {warning_threshold:.0%}")
        note = item.get("irreducibility_note")
        if axis == "presentation" and axis_frozen:
            note_errors = []
            raw_fn = item.get("frozen_axis_note")
            if raw_fn is not None and not isinstance(raw_fn, str):
                note_errors.append(f"{tid}: frozen_axis_note must be a nonempty string")
            else:
                frozen_note = raw_fn.strip() if isinstance(raw_fn, str) else ""
                placeholder = NOTE_PLACEHOLDER_RE.search(frozen_note) if frozen_note else None
                if not frozen_note:
                    note_errors.append(
                        f"{tid}: {share_label}，呈现轴已冻结，须写非空 frozen_axis_note 说明本条为何不可再分"
                    )
                elif placeholder:
                    note_errors.append(
                        f"{tid}: frozen_axis_note 含占位词 '{placeholder[0]}'，须写清本条不可再分的依据"
                    )
            if note is not None:
                note_errors.extend(_irreducibility_errors(tid, note, hit_ids))
        elif note is None:
            note_errors = [f"{tid}: {share_label}，缺少 irreducibility_note（两层不可再分表）"]
        else:
            note_errors = _irreducibility_errors(tid, note, hit_ids)
        errors.extend(note_errors)
        gate_status = "failed_irreducibility_note" if note_errors else "passed_with_irreducibility_note"
        if share > policy["max_share_hard_block_without_waiver"]:
            if any(_nonempty(record.get("concentration_waiver")) for record in (item, metadata)):
                if not note_errors:
                    gate_status = "passed_with_concentration_waiver"
            else:
                errors.append(f"{tid}: {share_label} 须有人工 concentration_waiver")
                gate_status = "failed_missing_concentration_waiver"
        concentration_gate_status = max(concentration_gate_status, gate_status, key=concentration_statuses.index)
    return errors, presentation_max_share, concentration_gate_status


def _validate_vocab_fusion_zero(entries, metadata, args, roster):
    errors = []
    fusion_count = sum(item.get("axis") == "fusion_secondary" for item in entries)
    fusion_audit = metadata.get("fusion_zero_audit")
    if not fusion_count:
        if fusion_audit is None:
            if args.preset == "full":
                errors.append(
                    "full preset with zero fusion_secondary tags requires nonempty fusion_zero_audit array"
                )
            elif not _nonempty(metadata.get("fusion_disposition")):
                errors.append("zero fusion_secondary tags require nonempty fusion_zero_audit or fusion_disposition")
        elif not isinstance(fusion_audit, list) or not fusion_audit:
            errors.append("fusion_zero_audit must be a nonempty array of objects")
        else:
            norm_reasons = defaultdict(list)
            seen_audit_uids = set()
            for idx, row in enumerate(fusion_audit):
                if not isinstance(row, dict):
                    errors.append(f"fusion_zero_audit[{idx}] must be an object")
                    continue
                raw_uid = row.get("unified_app_id")
                uid = raw_uid.strip() if isinstance(raw_uid, str) else ""
                uid_label = uid or "missing_id"
                if not isinstance(raw_uid, str) or not uid:
                    errors.append(
                        f"fusion_zero_audit[{idx}] ({uid_label}): missing nonempty string unified_app_id"
                    )
                else:
                    if uid in seen_audit_uids:
                        errors.append(
                            f"fusion_zero_audit[{idx}] ({uid}): duplicate unified_app_id"
                        )
                    seen_audit_uids.add(uid)
                    if args.roster:
                        if uid not in roster:
                            errors.append(f"fusion_zero_audit[{idx}] ({uid}): unified_app_id outside --roster")
                    else:
                        if (
                            len(uid) < 4
                            or any(ch.isspace() for ch in raw_uid)
                            or UID_PLACEHOLDER_RE.search(uid)
                        ):
                            errors.append(
                                f"fusion_zero_audit[{idx}] ({uid}): invalid unified_app_id format without --roster"
                            )

                raw_reason = row.get("reason")
                reason = raw_reason.strip() if isinstance(raw_reason, str) else ""
                if not isinstance(raw_reason, str) or not reason:
                    errors.append(f"fusion_zero_audit[{idx}] ({uid_label}): missing nonempty string reason")
                    continue
                if len(reason) < 6:
                    errors.append(
                        f"fusion_zero_audit[{idx}] ({uid_label}): reason length {len(reason)} < 6"
                    )
                placeholder = NOTE_PLACEHOLDER_RE.search(reason)
                if placeholder:
                    errors.append(
                        f"fusion_zero_audit[{idx}] ({uid_label}): reason contains placeholder {placeholder[0]!r}"
                    )
                candidate_names = [
                    (roster.get(uid, {}).get("app_name") or "") if uid else "",
                    str(row.get("app_name") or ""),
                    str(row.get("candidate") or ""),
                ]
                norm = _normalize_boilerplate_quote(reason, candidate_names)
                if not norm:
                    errors.append(f"fusion_zero_audit[{idx}] ({uid_label}): normalized reason is empty")
                else:
                    norm_reasons[norm].append((idx, uid_label))
            for items in norm_reasons.values():
                if len(items) >= 2:
                    refs = ", ".join(f"[{idx}] ({uid_label})" for idx, uid_label in items)
                    errors.append(f"fusion_zero_audit 存在重复模板理由：{refs}")
    return fusion_count, errors


def _write_vocab_gate_receipt(args, vocab_raw, vocab_path, roster_bytes, pass1_bytes):
    unsigned = {key: value for key, value in vocab_raw.items() if key != "script_gate_receipt"}
    canonical = json.dumps(unsigned, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    vocab_raw["script_gate_receipt"] = {
        "script_version": common.read_skill_version(SKILL_ROOT)[0] or "unknown",
        "command": args.command,
        "exit_code": 0,
        "checked_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "input_sha256": {
            "vocab": digest(canonical.encode("utf-8")),
            "roster": digest(roster_bytes),
            "pass1": digest(pass1_bytes),
        },
    }
    write(vocab_path, vocab_raw)


def _validate_vocab_frozen_prior(entry_map, args, mode_cfg, presentation_enabled):
    errors = []
    if not (args.prior_vocab and mode_cfg.get("freeze_existing_pilot_tag_ids_on_expand", False)):
        return errors
    prior_entries = _extract_vocab_entries(read(Path(args.prior_vocab).resolve()))
    for pitem in prior_entries:
        if pitem.get("axis") == "presentation" and not presentation_enabled:
            continue
        ptid = pitem.get("tag_id")
        if ptid not in entry_map:
            errors.append(f"frozen prior tag_id missing on expand: {ptid}")
        elif entry_map[ptid].get("axis") != pitem.get("axis"):
            errors.append(f"frozen prior tag_id axis changed: {ptid}")
    return errors


def _validate_vocab(args):
    cfg = load_blacklist_cfg()
    mode_cfg = cfg["mode_thresholds"][args.preset]
    fmt = cfg["tag_format"]
    axes = set(cfg["slots"]["axes"])
    primary_domain_ids = {
        domain["id"] for domain in cfg["primary_domains"]
        if args.preset == "full" or not domain.get("full_only")
    }
    legacy_domain_map = cfg.get("legacy_domain_id_map") or {}
    axis_forbidden = cfg.get("axis_forbidden_terms", {})
    morphemes = cfg.get("official_morphemes", OFFICIAL_MORPHEMES)
    banned = build_banned_set(cfg)
    id_re = re.compile(fmt["tag_id_regex"])

    vocab_path = Path(args.vocab).resolve()
    vocab_raw = read(vocab_path)
    entries = _extract_vocab_entries(vocab_raw)
    metadata = vocab_raw if isinstance(vocab_raw, dict) else {}
    errors, warnings = [], []
    warnings_structured = []

    def warn(tid, warning_type, message=None, **extra):
        msg = message or warning_type
        warnings.append(f"{tid}: {msg}")
        entry = {"tag_id": tid, "warning_type": warning_type, "message": msg}
        entry.update(extra)
        warnings_structured.append(entry)

    roster_bytes = Path(args.roster).read_bytes() if args.roster else None
    roster_doc = json.loads(roster_bytes.decode("utf-8-sig")) if args.roster else None
    roster = {str(row["unified_app_id"]): row for row in _extract_product_list(roster_doc)} if args.roster else {}
    if args.preset == "full" and not roster:
        errors.append("full preset requires nonempty --roster")
    if args.pass1 and not args.roster:
        errors.append("--pass1 requires --roster for screenshot coverage")
    zero_gameplay, l3_by_subgenre = set(), {}
    reviews, units = {}, {}
    if args.pass1 and args.roster:
        if not isinstance(vocab_raw, dict):
            errors.append("--vocab must be an object to write script_gate_receipt")
        pass1_bytes = Path(args.pass1).read_bytes()
        reviews, units, zero_gameplay, l3_by_subgenre = _vocab_pass1_audit(
            args, roster, json.loads(pass1_bytes.decode("utf-8-sig")), cfg["visual_unit_policy"], errors,
        )
    else:
        _validate_gap_register(args, errors)

    policy = cfg["presentation_policy"]
    presentation_enabled = policy.get("enabled", False)
    axis_frozen = policy.get("axis_frozen") is True
    frozen_keys = [str(item.get("tag_id")) for item in policy.get("frozen_vocab") or []]
    frozen_specs = {str(item.get("tag_id")): item for item in policy.get("frozen_vocab") or []}
    legacy_ids = {str(key): str(value) for key, value in (policy.get("legacy_id_map_v020") or {}).items()}
    dimension_tokens = {token.casefold() for token in policy["forbid_dimension_tokens_in_label_or_id"]}
    dimension_pattern = "|".join(re.escape(token) for token in sorted(dimension_tokens))
    # ASCII word boundaries let Chinese text directly precede a dimension token.
    dimension_re = re.compile(rf"\b(?:{dimension_pattern})\b", re.IGNORECASE | re.ASCII) if dimension_pattern else None
    cross_axis_terms = list(axis_forbidden.get("presentation", []))
    cross_axis_terms.extend(item.get("label_zh") for item in entries if item.get("axis") == "theme_primary")
    forbidden_terms = {normalize_term(term): term for term in cross_axis_terms if normalize_term(term)}

    main_count = sum(item.get("axis") in axes for item in entries)
    if not (mode_cfg["vocab_min"] <= main_count <= mode_cfg["vocab_max"]):
        errors.append(
            f"vocab size {main_count} outside {args.preset} range [{mode_cfg['vocab_min']}, {mode_cfg['vocab_max']}]"
        )

    _, _, _, seed_catalog, _ = _seed_singleton_config(cfg)
    entry_errors, entry_map, hits_by_axis, hits_by_id = _validate_vocab_entries(
        entries, args, cfg,
        fmt=fmt, axes=axes, primary_domain_ids=primary_domain_ids, legacy_domain_map=legacy_domain_map,
        axis_forbidden=axis_forbidden, morphemes=morphemes, banned=banned, id_re=id_re,
        roster=roster, roster_doc=roster_doc, seed_catalog=seed_catalog, warn=warn,
        axis_frozen=axis_frozen, frozen_specs=frozen_specs, legacy_ids=legacy_ids,
        forbidden_terms=forbidden_terms, dimension_tokens=dimension_tokens, dimension_re=dimension_re,
    )
    errors.extend(entry_errors)

    if args.roster:
        for axis, rule in _active_slots(cfg).items():
            if not rule["required"]:
                continue
            for uid in sorted(roster.keys() - hits_by_axis[axis]):
                errors.append(f"{axis} coverage missing roster product {uid}")
    if presentation_enabled and axis_frozen and frozen_keys and args.preset == "full":
        used = {item.get("tag_id") for item in entries if item.get("axis") == "presentation"}
        dropped = [tid for tid in frozen_keys if tid not in used]
        if dropped:
            errors.append(f"呈现轴冻结词表缺 {len(dropped)} 条：{'、'.join(dropped)}（full 需 {len(frozen_keys)} 条齐）")
    hits_by_axis["presentation"].difference_update(zero_gameplay)
    concentration_errors, presentation_max_share, concentration_gate_status = _validate_vocab_concentration(
        cfg, policy=policy, presentation_enabled=presentation_enabled, axis_frozen=axis_frozen,
        entry_map=entry_map, hits_by_axis=hits_by_axis, hits_by_id=hits_by_id, metadata=metadata, warn=warn,
    )
    errors.extend(concentration_errors)

    fusion_count, fusion_errors = _validate_vocab_fusion_zero(entries, metadata, args, roster)
    errors.extend(fusion_errors)
    errors.extend(common.vocab_exclusion_quality_errors(entries, cfg, roster=roster or None))
    errors.extend(common.vocab_fusion_same_genre_errors(entries, roster, cfg))

    # Freeze existing pilot tag_ids when expanding to full
    errors.extend(_validate_vocab_frozen_prior(entry_map, args, mode_cfg, presentation_enabled))

    if not errors and args.roster and args.pass1:
        _write_vocab_gate_receipt(args, vocab_raw, vocab_path, roster_bytes, pass1_bytes)

    result = {
        "status": "passed" if not errors else "failed",
        "preset": args.preset,
        "vocab_count": main_count,
        "presentation_max_share": presentation_max_share,
        "concentration_gate_status": concentration_gate_status,
        "fusion_candidates_retained": fusion_count,
        "hit_counts": {tid: len(hits) for tid, hits in hits_by_id.items()},
        "errors": errors,
        "warnings": warnings,
        "warnings_structured": warnings_structured,
        "l3_by_subgenre": l3_by_subgenre,
    }
    if errors:
        result["next_action"] = NEXT_ACTIONS["validate-vocab"]
    return result, (vocab_raw, roster, reviews, units, hits_by_id, hits_by_axis, cfg)


def cmd_validate_vocab(args) -> int:
    result, _ = _validate_vocab(args)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 2 if result["errors"] else 0


def cmd_render_signoff(args) -> int:
    return render_signoff(
        args,
        validate_vocab=_validate_vocab,
        extract_vocab_entries=_extract_vocab_entries,
        extract_product_list=_extract_product_list,
        seed_singleton_config=_seed_singleton_config,
    )


def _check_product_roster(products, roster_map, errors, unknown_uids):
    tagged_uids = set()
    for prod in products:
        uid = str(prod.get("unified_app_id") or "")
        pname = prod.get("app_name") or uid
        if not uid.strip():
            errors.append("product entry missing unified_app_id")
            continue
        if uid in tagged_uids:
            errors.append(f"duplicate tagged product: {uid} ({pname})")
        tagged_uids.add(uid)
        if roster_map is not None and uid not in roster_map:
            unknown_uids[uid] = f"{pname}: {uid} 不在冻结名册中"
    if roster_map is not None:
        missing_uids = sorted(set(roster_map.keys()) - tagged_uids)
        for muid in missing_uids:
            errors.append(f"roster product missing tags: {muid} ({roster_map[muid].get('app_name')})")
    return tagged_uids


def _product_tag_errors(prod, original_confidence, cfg, vocab_map, roster_map, explicit_roster, sources, banned, warnings=None):
    errors = []
    uid = str(prod["unified_app_id"])
    pname = prod.get("app_name") or uid
    raw_tags = prod.get("tags")
    if not isinstance(raw_tags, list) or any(not isinstance(tag, dict) for tag in raw_tags):
        return [f"{pname}: tags must be an array of objects"]
    slots_cfg = cfg["slots"]
    active_slots = _active_slots(cfg)
    presentation_enabled = "presentation" in active_slots
    ev_cfg = cfg["evidence_rules"]
    visual_policy = cfg["visual_unit_policy"]
    non_mkt_types = set(ev_cfg["non_marketing_evidence_types"])
    valid_ev_types = set(ev_cfg["valid_evidence_types"])
    min_tags, max_tags = _active_tag_limits(cfg, active_slots)

    roster_prod = roster_map.get(uid, {})
    has_roster = explicit_roster or uid in roster_map
    available_shots = roster_prod.get("screenshot_files")
    if available_shots is None:
        visual = roster_prod.get("layer2_visual_presentation") or {}
        available_shots = [shot["file"] for shot in visual.get("screenshots") or []]
    genre = roster_prod.get("primary_subgenre")
    preferred_unit = visual_policy["preferred_unit_by_subgenre"].get(genre or prod.get("subgenre_id"))
    shots_rev = prod.get("screenshots_reviewed")
    if (explicit_roster or (has_roster and "screenshots_reviewed" in prod)) and shots_rev != available_shots:
        errors.append(f"{pname}: screenshots_reviewed must match all roster screenshot_files in order")
    if not isinstance(shots_rev, list):
        shots_rev = []

    review = prod.get("screenshot_review")
    needs_review = has_roster or presentation_enabled or any(t.get("slot") == "presentation" for t in raw_tags)
    shot_count = len(available_shots) if has_roster else len(shots_rev)
    if needs_review and not _valid_screenshot_review(review, shot_count, visual_policy["image_kind_enum"]):
        errors.append(
            f"{uid}: screenshot_review must list indices 1 through {shot_count} "
            "in order with a valid image_kind"
        )
        review = []

    tags = _main_tags(prod)
    for tag in tags:
        tid = tag.get("tag_id") or tag.get("slot") or ""
        if tag.get("slot") == "presentation":
            unit = tag.get("visual_unit")
            if unit not in visual_policy["controlled_enum"]:
                errors.append(f"{pname}/{tid}: invalid visual_unit {unit!r}")
            else:
                if preferred_unit is not None and unit != preferred_unit:
                    fallback_reason = tag.get("visual_unit_fallback_reason")
                    if not isinstance(fallback_reason, str) or not fallback_reason.strip():
                        errors.append(f"{pname}/{tid}: missing visual_unit_fallback_reason")
            if not _valid_screenshot_index(tag.get("screenshot_index")):
                errors.append(f"{pname}/{tid}: screenshot_index must be a positive integer or an array of positive integers")
            visual_region = tag.get("primary_visual_region")
            if not isinstance(visual_region, str) or not visual_region.strip():
                errors.append(f"{pname}/{tid}: missing primary_visual_region")
            visual_error = _visual_confidence_error(tag, uid, original_confidence, cfg)
            if visual_error:
                errors.append(visual_error)
            promo_error = _promo_presentation_error(tag, uid, original_confidence, review, visual_policy)
            if promo_error:
                errors.append(promo_error)

        ev_src = tag.get("evidence_source_id")
        if not isinstance(ev_src, str) or not ev_src.strip():
            errors.append(f"{pname}/{tid}: missing evidence_source_id")
        elif sources is None:
            continue
        elif ev_src.strip() not in sources:
            errors.append(f"{pname}/{tid}: unknown evidence_source_id {ev_src!r} in bundle sources")
        elif tag.get("evidence_type") == "store_screenshot":
            source = sources[ev_src.strip()]
            shot = source.get("raw_file") if isinstance(source, dict) else None
            if not shot or shot not in shots_rev:
                errors.append(f"{pname}/{tid}: source {ev_src!r} screenshot {shot!r} not in screenshots_reviewed")

    tag_count = sum(presentation_enabled or t.get("slot") != "presentation" for t in tags)
    if not min_tags <= tag_count <= max_tags:
        errors.append(f"{pname}: tag count {tag_count} outside [{min_tags}, {max_tags}]")

    slot_counts = defaultdict(int)
    seen_tids = set()
    for t in tags:
        slot = str(t.get("slot") or "")
        tid = t.get("tag_id")
        if not isinstance(tid, str) or not tid:
            errors.append(f"{uid}: final tag missing string tag_id")
            continue
        zh = str(t.get("label_zh") or "")
        slot_counts[slot] += 1
        if slot not in slots_cfg["axes"]:
            errors.append(f"{pname}: unknown main slot '{slot}'")
        if tid in seen_tids:
            errors.append(f"{pname}: duplicate tag_id '{tid}'")
        seen_tids.add(tid)
        if tid not in vocab_map:
            errors.append(f"{pname}: unknown tag_id '{tid}' (not in approved vocab)")
        elif vocab_map[tid].get("axis") != slot:
            errors.append(f"{pname}: tag '{tid}' slot '{slot}' mismatches vocab axis '{vocab_map[tid].get('axis')}'")
        if normalize_term(tid) in banned or normalize_term(zh) in banned:
            errors.append(f"{pname}: banned generic term in tag '{tid}'/'{zh}'")
        ev_type = str(t.get("evidence_type") or "")
        mkt_only = bool(t.get("marketing_only", False))
        ev_quote = str(t.get("evidence_quote") or "").strip()
        if ev_type not in valid_ev_types:
            errors.append(f"{pname}/{tid}: invalid evidence_type '{ev_type}'")
        if ev_cfg.get("forbid_marketing_only_final_tag", True):
            if mkt_only or ev_type not in non_mkt_types:
                errors.append(f"{pname}/{tid}: marketing-only evidence forbidden for final tag")
        if not isinstance(t.get("evidence_quote"), str) or not ev_quote:
            errors.append(f"{pname}/{tid}: missing evidence_quote")
        elif warnings is not None and len(ev_quote.split()) > int(ev_cfg.get("max_evidence_quote_words", 40)):
            warnings.append(f"{pname}/{tid}: evidence_quote exceeds {ev_cfg['max_evidence_quote_words']} words")

    for axis_name, axis_rule in active_slots.items():
        cnt = slot_counts[axis_name]
        if cnt < int(axis_rule["min"]) or cnt > int(axis_rule["max"]):
            errors.append(f"{pname}: slot '{axis_name}' count {cnt} outside [{axis_rule['min']}, {axis_rule['max']}]")

    if ev_cfg.get("require_excluded_near_tags", True):
        excl = prod.get("excluded_near_tags")
        if not isinstance(excl, list) or not excl or not all(isinstance(x, str) and x.strip() for x in excl):
            errors.append(f"{pname}: missing excluded_near_tags")
    try:
        _check_final_exclusions(prod, tags)
    except ValueError as exc:
        errors.append(str(exc))
    if original_confidence not in ev_cfg["valid_confidence_levels"]:
        errors.append(f"{pname}: invalid confidence '{original_confidence}'")
    return errors


def cmd_validate_tags(args) -> int:
    cfg = load_blacklist_cfg()
    visual_policy = cfg["visual_unit_policy"]
    banned = build_banned_set(cfg)

    vocab_entries = _extract_vocab_entries(read(Path(args.vocab).resolve()))
    vocab_map = {e["tag_id"]: e for e in vocab_entries}
    tags_products = _extract_product_list(read(Path(args.tags).resolve()))
    roster_products = _extract_product_list(read(Path(args.roster).resolve()))
    roster_map = {str(p["unified_app_id"]): p for p in roster_products}
    bundle = read(Path(args.bundle).resolve())
    sources = bundle.get("sources") if isinstance(bundle, dict) else None
    if not isinstance(sources, dict):
        raise ValueError("tagging input bundle must contain a sources object")

    errors, warnings, warnings_structured, low_conf_ids = [], [], [], []
    pass1_by_uid = {}
    if args.pass1:
        pass1 = read(Path(args.pass1).resolve())
        _vocab_pass1_audit(args, roster_map, pass1, visual_policy, errors)
        pass1_by_uid = {
            str(row.get("unified_app_id")): row for row in _extract_product_list(pass1) if isinstance(row, dict)
        }
    unknown_uids = {}
    tagged_uids = _check_product_roster(tags_products, roster_map, errors, unknown_uids)
    errors.extend(unknown_uids.values())
    visual_units = Counter()
    totals = Counter(product.get("primary_subgenre") for product in roster_map.values())
    missing_halves = defaultdict(set)

    for prod in tags_products:
        uid = str(prod.get("unified_app_id") or "")
        if not uid.strip():
            continue
        errors.extend(_product_tag_errors(
            prod, prod.get("confidence"), cfg, vocab_map, roster_map, True, sources, banned, warnings,
        ))

        _, vs_errors = _venue_skin_errors(prod, cfg)
        errors.extend(vs_errors)

        # v0.4.1 强检：外围循环档位、包装定位证据与张力告警、同玩法融合重复（纯校验在 common.py）
        theme_track = common.theme_naming_track(prod, vocab_map, cfg)
        errors.extend(common.outer_loop_errors(prod, cfg, theme_track))
        tension = []
        errors.extend(common.venue_skin_evidence_errors(prod, cfg, sources, tension, naming_track=theme_track))
        warnings_structured.extend(tension)
        warnings.extend(item["message"] for item in tension)
        product_genre = roster_map.get(uid, {}).get("primary_subgenre") or prod.get("subgenre_id")
        errors.extend(common.fusion_same_genre_errors(prod, cfg, product_genre))

        raw_tags = prod.get("tags")
        if not isinstance(raw_tags, list) or any(not isinstance(tag, dict) for tag in raw_tags):
            continue
        try:
            intensity = _checked_narrative_intensity(prod, cfg)
        except ValueError as exc:
            errors.append(str(exc))
        else:
            errors.extend(_narrative_evidence_errors(prod, intensity, sources, cfg))
        errors.extend(_narrative_copy_errors(prod, raw_tags))

        genre = roster_map.get(uid, {}).get("primary_subgenre")
        for tag in raw_tags:
            unit = tag.get("visual_unit")
            if tag.get("slot") == "presentation" and unit in visual_policy["controlled_enum"]:
                visual_units[unit] += 1
                if genre in ("merge", "match_3") and unit in ("gameplay_board", "main_scene"):
                    missing_halves[genre].add(uid)
        if prod.get("confidence") == "low":
            low_conf_ids.append(uid)

    errors.extend(common.excluded_near_quality_errors(tags_products, vocab_map, cfg, roster_map))
    if pass1_by_uid:
        errors.extend(common.pass1_cross_track_errors(tags_products, pass1_by_uid, vocab_map, cfg, roster_map))
    _check_l3_supplements(args, totals, missing_halves, errors)

    result = {
        "status": "passed" if not errors else "failed",
        "preset": args.preset,
        "roster_count": len(roster_map),
        "tagged_count": len(tagged_uids),
        "low_confidence_ids": low_conf_ids,
        "visual_unit_distribution": dict(visual_units),
        "errors": errors,
        "warnings": warnings,
        "warnings_structured": warnings_structured,
    }
    if errors:
        result["next_action"] = NEXT_ACTIONS[args.command]
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if not errors else 2


def _strip_nested_keys(obj, strip_keys: set[str], *, strip_game_iq: bool = False) -> None:
    if isinstance(obj, dict):
        for k in list(obj.keys()):
            if k in strip_keys or (strip_game_iq and "game_iq" in k.lower()):
                obj.pop(k, None)
            else:
                _strip_nested_keys(obj[k], strip_keys, strip_game_iq=strip_game_iq)
    elif isinstance(obj, list):
        for item in obj:
            _strip_nested_keys(item, strip_keys, strip_game_iq=strip_game_iq)


def _strip_blind_fields(prod_bundle: dict, strip_keys: set[str]) -> dict:
    cleaned = deepcopy(prod_bundle)
    keys = set(strip_keys)
    _strip_nested_keys(cleaned, keys, strip_game_iq=False)
    layer1 = cleaned.get("layer1_store_facts")
    if isinstance(layer1, (dict, list)):
        _strip_nested_keys(layer1, keys, strip_game_iq=True)
    return cleaned


def _blind_input_bytes(args) -> dict[str, bytes]:
    tags = Path(args.tags).resolve()
    bundle = Path(args.bundle) if args.bundle else tags.with_name("tagging_input_bundle.json")
    roster = Path(args.roster) if args.roster else tags.with_name("product_roster.json")
    return {name: path.read_bytes() for name, path in (("bundle", bundle), ("tags", tags), ("roster", roster))}


def _archive_blind_round(path: Path, *, sample: bool = False) -> int:
    try:
        previous_bytes = path.read_bytes()
    except FileNotFoundError:
        return 1
    previous = json.loads(previous_bytes.decode("utf-8-sig"))
    if not sample and previous.get("passed") is False:
        return 1
    metadata = previous.get("blind_retest_input", {}) if sample else previous
    old_round = metadata.get("round", 1)
    if type(old_round) is not int or old_round < 1:
        raise ValueError(f"{path}: invalid round {old_round!r}")
    archive = path.with_name(f"{path.stem}_r{old_round}.json")
    try:
        with archive.open("xb") as saved:
            saved.write(previous_bytes)
    except FileExistsError:
        if archive.read_bytes() != previous_bytes:
            raise ValueError(f"{archive}: archived round {old_round} has different bytes")
    return old_round + 1


RISK_SIGNAL_ORDER = ("pass1_cross_track_candidate", "merge_object_track", "fusion_slot",
                     "same_genre_fusion_conflict", "pack_tension")


def _risk_sample_signals(cfg, tags_map, roster_list, tags_path):
    """v0.4.1 B3-11 风险盲测信号：按 uid 记录四类风险命中（只读复用 common.py 纯校验与配置 Z1 新键）。"""
    data = Path(tags_path).parent
    vocab, pass1 = {}, {}
    try:
        if (data / "tag_vocab.json").is_file():
            vocab = {str(e.get("tag_id")): e for e in _extract_vocab_entries(read(data / "tag_vocab.json")) if isinstance(e, dict)}
        if (data / "pass1_free_tags.json").is_file():
            pass1 = {str(r.get("unified_app_id")): r for r in _extract_product_list(read(data / "pass1_free_tags.json")) if isinstance(r, dict)}
    except (OSError, ValueError, KeyError, TypeError):
        vocab, pass1 = {}, {}
    outer = cfg.get("outer_loop_policy") or {}
    object_tiers = set(outer.get("object_operation_tiers") or ())
    theme_tracks = {tid: (str(e.get("label_zh") or "").strip(), e.get("naming_track")) for tid, e in vocab.items()
                    if e.get("axis") == "theme_primary" and e.get("naming_track") in ("venue_loop", "object_operation")}
    signals = {}
    for row in roster_list:
        uid = str(row.get("unified_app_id"))
        prod = tags_map.get(uid)
        if not isinstance(prod, dict):
            continue
        hits = []
        track = common.theme_naming_track(prod, vocab, cfg)
        p1 = pass1.get(uid)
        if isinstance(p1, dict) and track:
            for cand in p1.get("free_tags") or []:
                if not isinstance(cand, dict) or cand.get("axis") != "theme_primary":
                    continue
                clabel, cid = str(cand.get("label_zh") or "").strip(), str(cand.get("tag_id") or "").strip()
                if any(other != track and ((cid and cid == tid) or (clabel and clabel == label))
                       for tid, (label, other) in theme_tracks.items()):
                    hits.append("pass1_cross_track_candidate")
                    break
        tier = prod.get(str(outer.get("field_name") or "outer_loop_tier"))
        if row.get("primary_subgenre") == "merge" and (track == "object_operation" or tier in object_tiers):
            hits.append("merge_object_track")
        if any(isinstance(tag, dict) and "fusion" in str(tag.get("slot") or "") for tag in prod.get("tags") or []):
            hits.append("fusion_slot")
        if common.fusion_same_genre_errors(prod, cfg, row.get("primary_subgenre") or prod.get("subgenre_id")):
            hits.append("same_genre_fusion_conflict")
        tension = []
        common.venue_skin_evidence_errors(prod, cfg, None, tension, naming_track=track)
        if tension:
            hits.append("pack_tension")  # 对应 venue_skin_policy 张力告警（盲包内不落该配置字段名）
        if hits:
            signals[uid] = hits
    return signals


def cmd_sample(args) -> int:
    cfg = load_blacklist_cfg()
    mode_cfg = cfg["mode_thresholds"][args.preset]
    proto = cfg["blind_retest_protocol"]
    vs_field = str((cfg.get("venue_skin_policy") or {}).get("field_name") or "venue_skin")
    strip_keys = set(proto["strip_input_fields"]) | {INTENSITY_AXIS, NARRATIVE_AXIS, "narrative_evidence", vs_field}

    inputs = _blind_input_bytes(args)
    bundle, tags, roster_list = (
        _extract_product_list(json.loads(inputs[name].decode("utf-8-sig")))
        for name in ("bundle", "tags", "roster")
    )
    bundle_map = {str(p["unified_app_id"]): p for p in bundle}
    tags_map = {str(p["unified_app_id"]): p for p in tags}
    rng = random.Random(args.seed)

    by_sg = defaultdict(list)
    for p in roster_list:
        uid = str(p["unified_app_id"])
        if uid in bundle_map:
            by_sg[p.get("primary_subgenre", "unknown")].append(p)

    sampled_uids: list[str] = []

    def pick_stratified(candidates: list[dict], target_k: int):
        chosen = []
        chosen_set = set()

        def try_add(pool):
            for item in pool:
                if len(chosen) >= target_k:
                    break
                uid = str(item["unified_app_id"])
                if uid not in chosen_set:
                    chosen.append(uid)
                    chosen_set.add(uid)

        # 1. Top veteran (rank 1..3)
        veterans = sorted([c for c in candidates if c.get("subgenre_rank") is not None], key=lambda x: x["subgenre_rank"])
        try_add(veterans[:1])
        # 2. Low/medium confidence or multi-slot ambiguous
        ambiguous = [
            c for c in candidates
            if (tags_map.get(str(c["unified_app_id"]), {}).get("confidence") in {"low", "medium"})
            or len(_main_tags(tags_map.get(str(c["unified_app_id"]), {}))) == 3
        ]
        rng.shuffle(ambiguous)
        try_add(ambiguous[: max(1, target_k // 3)])
        # 3. New releases or download supplements
        emerging = [c for c in candidates if c.get("is_new_release") or "download_supplement" in (c.get("roles") or [])]
        rng.shuffle(emerging)
        try_add(emerging[: max(1, target_k - len(chosen))])
        # 4. Fill remaining deterministically
        rem = [c for c in candidates if str(c["unified_app_id"]) not in chosen_set]
        rng.shuffle(rem)
        try_add(rem)
        return chosen

    if args.preset == "full":
        for sg_id in sorted(by_sg):
            report = [p for p in by_sg[sg_id] if p.get("in_report") is True]
            offlist = [p for p in by_sg[sg_id] if p.get("in_report") is False]
            report_ids = pick_stratified(report, 3)
            if len(report_ids) != 3 or not offlist:
                raise ValueError(f"{sg_id}: full sample requires 3 in_report and 1 off-list candidate")
            sampled_uids.extend(report_ids)
            sampled_uids.append(str(rng.choice(offlist)["unified_app_id"]))
    else:
        target_total = int(mode_cfg["blind_sample_size"])
        all_cands = [p for p in roster_list if str(p["unified_app_id"]) in bundle_map]
        sampled_uids = pick_stratified(all_cands, target_total)

    # v0.4.1 Z3 做法 A：16 款基线不动，另按确定性优先级去重追加最多 4 款风险样本（总上限 20 款）
    base_ids, risk_extra, risk_reasons = list(sampled_uids), [], {}
    if args.preset == "full":
        risk_reasons = _risk_sample_signals(cfg, tags_map, [p for p in roster_list if str(p["unified_app_id"]) in bundle_map], Path(args.tags).resolve())
        picked = set(base_ids)
        for _ in range(4):
            for signal in RISK_SIGNAL_ORDER:
                if len(risk_extra) >= min(4, 20 - len(base_ids)):
                    break
                nxt = next((u for u in sorted(risk_reasons)
                            if u not in picked and signal in risk_reasons[u]), None)
                if nxt:
                    risk_extra.append(nxt)
                    picked.add(nxt)
        sampled_uids = base_ids + risk_extra

    blind_products = [_strip_blind_fields(bundle_map[uid], strip_keys) for uid in sampled_uids]
    out_path = Path(args.output).resolve()
    snapshot = {"round": _archive_blind_round(out_path, sample=True),
                **{f"{name}_sha256": digest(raw) for name, raw in inputs.items()}}
    output = {
        "schema_version": "1.0.0",
        "preset": args.preset,
        "protocol": "blind_falsification_first_remote_retest",
        "disclosure_label": proto["disclosure_label"],
        "falsification_instruction": proto["falsification_instruction"],
        "sample_size": len(blind_products),
        "base_sample_ids": base_ids,
        "risk_additional_ids": risk_extra,
        "risk_sample_reasons": {u: risk_reasons[u] for u in sampled_uids if u in risk_reasons},
        "blind_retest_input": snapshot,
        "products": blind_products,
    }
    write(out_path, output)
    print(json.dumps({"status": "sampled", "output": str(out_path), "sample_size": len(blind_products),
                      "sampled_ids": sampled_uids}, ensure_ascii=False))
    return 0


def cmd_evaluate(args) -> int:
    cfg = load_blacklist_cfg()
    axes = _active_slots(cfg)
    presentation_enabled = "presentation" in axes
    mode_cfg = cfg["mode_thresholds"][args.preset]
    proto = cfg["blind_retest_protocol"]

    blind_raw = read(Path(args.blind).resolve())
    blind_metadata = blind_raw if isinstance(blind_raw, dict) else {}
    snapshot = blind_metadata.get("blind_retest_input")
    if not isinstance(snapshot, dict):
        raise ValueError("抽样快照缺少 blind_retest_input 对象")
    for key in ("round", "bundle_sha256", "tags_sha256", "roster_sha256"):
        if key not in snapshot:
            raise ValueError(f"抽样快照 blind_retest_input 缺少 {key}")
    if type(snapshot["round"]) is not int or snapshot["round"] < 1:
        raise ValueError("抽样快照 blind_retest_input.round 必须为正整数")
    inputs = _blind_input_bytes(args)
    for name, raw in inputs.items():
        key = f"{name}_sha256"
        expected, actual = snapshot[key], digest(raw)
        if not isinstance(expected, str) or expected.lower() != actual:
            raise ValueError(f"抽样快照 {key} 哈希不符，期望 {expected!r}，实际 {actual}")
    tags_list = _extract_product_list(json.loads(inputs["tags"].decode("utf-8-sig")))
    blind_list = _extract_product_list(blind_raw)
    seen_blind_uids, duplicate_blind_uids = set(), []
    for bprod in blind_list:
        uid = str(bprod.get("unified_app_id") or "")
        if not uid:
            continue
        if uid in seen_blind_uids and uid not in duplicate_blind_uids:
            duplicate_blind_uids.append(uid)
        seen_blind_uids.add(uid)
    if duplicate_blind_uids:
        raise ValueError(f"duplicate unified_app_id in --blind: {', '.join(duplicate_blind_uids)}")
    disclosure = blind_metadata.get("protocol_disclosure", proto["disclosure_label"])
    model_record = blind_metadata.get("harness_model_record")
    primary_map = {str(p["unified_app_id"]): p for p in tags_list}

    required_n = int(mode_cfg["blind_sample_size"])
    errors = []
    disclosure_error = _protocol_disclosure_error(disclosure, model_record, proto)
    if disclosure_error:
        errors.append(disclosure_error)
    if len(blind_list) < required_n:
        errors.append(f"blind sample count {len(blind_list)} < required {required_n} for preset '{args.preset}'")

    comparisons = []
    disagreements = []
    match_counts = dict.fromkeys((*axes, INTENSITY_AXIS, NARRATIVE_AXIS), 0)
    overlaps = []
    colliding_pairs = {axis: defaultdict(int) for axis in match_counts}
    allowed_narratives = cfg[NARRATIVE_AXIS]["controlled_enum"]
    controlled_enum = cfg["visual_unit_policy"]["controlled_enum"]
    visual_units = {"primary": Counter(), "blind": Counter()}
    visual_matches = 0
    visual_samples = 0
    fusion_open = fusion_open_agree = 0

    for bprod in blind_list:
        uid = str(bprod.get("unified_app_id") or "")
        if uid not in primary_map:
            errors.append(f"blind product not found in primary tags_final: {uid}")
            continue
        if proto.get("require_falsification_first_prompt", True):
            fexcl = bprod.get("falsified_exclusions") or []
            if not isinstance(fexcl, list) or len(fexcl) < 2 or any(
                not isinstance(x, dict) or not str(x.get("counter_evidence") or "").strip()
                for x in fexcl
            ):
                errors.append(f"{uid}: blind output missing >=2 falsified_exclusions with counter_evidence")

        pprod = primary_map[uid]
        p_tags = [t for t in _main_tags(pprod) if t.get("slot") in axes and t.get("tag_id")]
        b_tags = [t for t in _main_tags(bprod) if t.get("slot") in axes and t.get("tag_id")]
        p_visual = next((tag for tag in _main_tags(pprod) if tag.get("slot") == "presentation"), {})
        b_visual = next((tag for tag in _main_tags(bprod) if tag.get("slot") == "presentation"), {})
        p_unit = p_visual.get("visual_unit")
        b_unit = b_visual.get("visual_unit")
        visual_match = None
        if presentation_enabled or (p_visual and b_visual):
            visual_samples += 1
            visual_match = p_unit == b_unit and p_unit in controlled_enum
            visual_matches += visual_match
            blind_review = bprod.get("screenshot_review")
            review = [shot for shot in blind_review if isinstance(shot, dict)] if isinstance(blind_review, list) else []
            promo_error = _promo_presentation_error(
                b_visual, uid, bprod.get("confidence"), review, cfg["visual_unit_policy"]
            )
            if promo_error:
                errors.append(f"blind: {promo_error}")
            for side, prod, visual in (("primary", pprod, p_visual), ("blind", bprod, b_visual)):
                unit = visual.get("visual_unit")
                if isinstance(unit, str) and unit:
                    visual_units[side][unit] += 1
                if unit not in controlled_enum:
                    errors.append(f"{side}: {uid}: invalid visual_unit {unit!r}")
                if not _valid_screenshot_index(visual.get("screenshot_index")):
                    errors.append(f"{side}: {uid}: screenshot_index must be a positive integer or an array of positive integers")
                visual_error = _visual_confidence_error(visual, uid, prod.get("confidence"), cfg)
                if visual_error:
                    errors.append(f"{side}: {visual_error}")
        p_slots = {t["slot"]: t["tag_id"] for t in p_tags}
        b_slots = {t["slot"]: t["tag_id"] for t in b_tags}
        p_set = {t["tag_id"] for t in p_tags}
        b_set = {t["tag_id"] for t in b_tags}
        p_slots[NARRATIVE_AXIS] = _checked_narrative(pprod, allowed_narratives)
        b_slots[NARRATIVE_AXIS] = _checked_narrative(bprod, allowed_narratives)
        p_slots[INTENSITY_AXIS] = _checked_narrative_intensity(pprod, cfg)
        b_slots[INTENSITY_AXIS] = _checked_narrative_intensity(bprod, cfg)

        axis_matches = {}
        for axis in match_counts:
            first, second = p_slots.get(axis), b_slots.get(axis)
            required = cfg["slots"]["axes"].get(axis, {}).get("required", False)
            axis_matches[axis] = first == second and (first is not None or not required)
            if axis_matches[axis]:
                match_counts[axis] += 1
            elif first and second:
                colliding_pairs[axis][" <-> ".join(sorted((first, second)))] += 1

        denom = len(p_set | b_set)
        overlap = (len(p_set & b_set) / denom) if denom > 0 else 0.0
        overlaps.append(overlap)

        comp = {
            "unified_app_id": uid,
            "app_name": pprod.get("app_name") or bprod.get("app_name") or uid,
            "blind_confidence": bprod.get("confidence"),
            "primary_theme": p_slots.get("theme_primary"),
            "blind_theme": b_slots.get("theme_primary"),
            "theme_match": axis_matches["theme_primary"],
            "primary_presentation": p_slots.get("presentation"),
            "blind_presentation": b_slots.get("presentation"),
            "presentation_match": axis_matches.get("presentation"),
            "primary_visual_unit": p_unit,
            "blind_visual_unit": b_unit,
            "visual_unit_match": visual_match,
            "primary_screenshot_index": p_visual.get("screenshot_index"),
            "blind_screenshot_index": b_visual.get("screenshot_index"),
            "primary_fusion": p_slots.get("fusion_secondary"),
            "blind_fusion": b_slots.get("fusion_secondary"),
            "fusion_match": axis_matches["fusion_secondary"],
            "primary_narrative_intensity": p_slots[INTENSITY_AXIS],
            "blind_narrative_intensity": b_slots[INTENSITY_AXIS],
            "narrative_intensity_match": axis_matches[INTENSITY_AXIS],
            "primary_narrative_motif": p_slots[NARRATIVE_AXIS],
            "blind_narrative_motif": b_slots[NARRATIVE_AXIS],
            "narrative_match": axis_matches[NARRATIVE_AXIS],
            "primary_tags": sorted(p_set),
            "blind_tags": sorted(b_set),
            "set_overlap": round(overlap, 4),
        }
        comparisons.append(comp)
        if visual_match is False or not all(axis_matches.values()) or overlap < 1.0:
            disagreements.append(comp)
        if p_slots.get("fusion_secondary") or b_slots.get("fusion_secondary"):
            fusion_open += 1
            fusion_open_agree += 1 if axis_matches["fusion_secondary"] else 0

    n_eval = len(comparisons)
    agreement = {axis: count / n_eval if n_eval else 0.0 for axis, count in match_counts.items()}
    theme_rate = agreement["theme_primary"]
    mean_overlap = (sum(overlaps) / n_eval) if n_eval else 0.0
    # v0.4.1 Z3：非空融合一致率（仅统计主盲至少一方非空的样本；非空数为 0 时置 null）
    fusion_open_rate = round(fusion_open_agree / fusion_open, 4) if fusion_open else None
    risk_map = _risk_sample_signals(
        cfg, primary_map, _extract_product_list(json.loads(inputs["roster"].decode("utf-8-sig"))), Path(args.tags),
    ) if args.preset == "full" else {}
    evaluated_ids = {c["unified_app_id"] for c in comparisons}
    risk_eval_ids = sorted(uid for uid in risk_map if uid in evaluated_ids)
    risk_summary = {
        "risk_signal_totals": {signal: sum(1 for hits in risk_map.values() if signal in hits) for signal in RISK_SIGNAL_ORDER},
        "risk_flagged_pool_count": len(risk_map),
        "evaluated_risk_sample_count": len(risk_eval_ids),
        "evaluated_risk_sample_ids": risk_eval_ids,
        "risk_sample_reasons": {uid: risk_map[uid] for uid in risk_eval_ids},
    }
    theme_min = float(mode_cfg["theme_primary_agreement_min"])
    presentation_min = float(mode_cfg["presentation_agreement_min"]) if presentation_enabled else None
    overlap_min = float(mode_cfg["tag_set_overlap_min"])
    passed_thresholds = (
        not errors and theme_rate >= theme_min
        and (presentation_min is None or agreement["presentation"] >= presentation_min)
        and mean_overlap >= overlap_min
    )

    low_conf = [
        {"unified_app_id": str(p["unified_app_id"]), "app_name": p.get("app_name"), "tags": p.get("tags")}
        for p in tags_list if p.get("confidence") == "low"
    ]

    report = {
        "schema_version": "1.0.0",
        "preset": args.preset,
        "protocol_disclosure": disclosure,
        "blind_retest_input": snapshot,
        "sample_evaluated": n_eval,
        "sample_required": required_n,
        "theme_primary_agreement": round(theme_rate, 4),
        "presentation_agreement": round(agreement["presentation"], 4) if presentation_enabled else None,
        "presentation_enabled": presentation_enabled,
        "visual_unit_agreement": round(visual_matches / visual_samples, 4) if visual_samples else (0.0 if presentation_enabled else None),
        "visual_unit_distribution": {side: dict(counts) for side, counts in visual_units.items()}
        if visual_samples or presentation_enabled else {},
        "fusion_agreement": round(agreement["fusion_secondary"], 4),
        "fusion_non_empty_count": fusion_open,
        "fusion_non_empty_agreement": fusion_open_rate,
        "risk_sample_summary": risk_summary,
        "narrative_intensity_agreement": round(agreement[INTENSITY_AXIS], 4),
        "narrative_motif_agreement": round(agreement[NARRATIVE_AXIS], 4),
        "narrative_agreement": round(agreement[NARRATIVE_AXIS], 4),
        "theme_primary_threshold": theme_min,
        "presentation_threshold": presentation_min,
        "mean_tag_set_overlap": round(mean_overlap, 4),
        "tag_set_overlap_threshold": overlap_min,
        "overlap_formula": mode_cfg["overlap_formula"],
        "passed": passed_thresholds,
        "errors": errors,
        "colliding_theme_pairs": dict(colliding_pairs["theme_primary"]),
        "colliding_pairs_by_axis": {axis: dict(pairs) for axis, pairs in colliding_pairs.items()},
        "disagreements": disagreements,
        "low_confidence_products": low_conf,
        "comparisons": comparisons,
    }
    if isinstance(model_record, dict) and model_record:
        report["harness_model_record"] = model_record
    if not passed_thresholds:
        report["next_action"] = NEXT_ACTIONS[args.command]
    out_path = Path(args.output).resolve()
    if passed_thresholds:
        report["round"] = _archive_blind_round(out_path)
    else:
        out_path = out_path.with_name(f"{out_path.stem}_failed.json")
    write(out_path, report)
    result = {
        "status": "passed" if passed_thresholds else "failed",
        "output": str(out_path),
        "theme_primary_agreement": report["theme_primary_agreement"],
        "presentation_agreement": report["presentation_agreement"],
        "visual_unit_agreement": report["visual_unit_agreement"],
        "visual_unit_distribution": report["visual_unit_distribution"],
        "fusion_agreement": report["fusion_agreement"],
        "narrative_intensity_agreement": report["narrative_intensity_agreement"],
        "narrative_motif_agreement": report["narrative_motif_agreement"],
        "narrative_agreement": report["narrative_agreement"],
        "colliding_pairs_by_axis": report["colliding_pairs_by_axis"],
        "mean_tag_set_overlap": report["mean_tag_set_overlap"],
        "disagreement_count": len(disagreements),
        "low_confidence_count": len(low_conf),
        "errors": errors,
    }
    if not passed_thresholds:
        result["failed_output"] = result["output"]
        result["next_action"] = report["next_action"]
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if passed_thresholds else 2


def _apply_narrative_adjudication(prod, decision, cfg):
    explicit_fields = set()
    for field in (INTENSITY_AXIS, NARRATIVE_AXIS, "narrative_evidence"):
        key = next((key for key in (field, f"final_{field}") if key in decision), None)
        if key is not None:
            prod[field] = decision[key]
            explicit_fields.add(field)
            if field == NARRATIVE_AXIS:
                prod["tags"] = _main_tags(prod)
    check_intensity = INTENSITY_AXIS not in explicit_fields
    check_motif = NARRATIVE_AXIS not in explicit_fields
    if not (check_intensity or check_motif):
        return

    uid = prod["unified_app_id"]
    allowed_motifs = cfg[NARRATIVE_AXIS]["controlled_enum"]
    current_motif = _checked_narrative(prod, allowed_motifs) if check_motif else None
    intensity_values = "|".join(re.escape(value) for value in cfg[INTENSITY_AXIS]["controlled_enum"])
    motif_values = "|".join(re.escape(value) for value in sorted(allowed_motifs, key=len, reverse=True))
    change_intensity = re.compile(
        r"(?<!不)(?<!未)(?<!无需)(?<!不足以)(?:改|调整|[降升][级格]|[降升]为|定为)"
        rf"[为成至到]?[\s：:「『“]*({intensity_values})"
    )
    change_motif = re.compile(r"母题\s*(?:(?:从|由)[^，。；\n]*?)?(?:改|调整)[为成至到]?|母题\s*清空")
    for field in ("note", "decision"):
        text = str(decision.get(field) or "").strip()
        if check_intensity:
            new_intensities = change_intensity.findall(text)
            if re.fullmatch(intensity_values, text):
                new_intensities.append(text)
            if any(value != prod.get(INTENSITY_AXIS) for value in new_intensities):
                raise ValueError(f"{uid}: {field} changes narrative_intensity without an explicit narrative_intensity field")
        if not check_motif:
            continue
        for change in change_motif.finditer(text):
            target = re.match(rf"[\s：:「『“]*({motif_values}|清空|留空|空|null|None)", text[change.end():])
            if change.group().endswith("清空"):
                new_motif = None
            elif target is None:
                raise ValueError(f"{uid}: {field} changes narrative_motif without an explicit narrative_motif field")
            else:
                new_motif = target[1] if target[1] in allowed_motifs else None
            if new_motif != current_motif:
                raise ValueError(f"{uid}: {field} changes narrative_motif without an explicit narrative_motif field")


def _check_final_exclusions(prod, tags):
    exclusions = prod.get("excluded_near_tags")
    if not isinstance(exclusions, list):
        return
    for tag in tags:
        tid = tag.get("tag_id")
        if not isinstance(tid, str) or not tid:
            continue
        pattern = re.compile(rf"\b{re.escape(tid)}\b", re.ASCII | re.IGNORECASE)
        for index, entry in enumerate(exclusions):
            if pattern.search(str(entry)):
                raise ValueError(
                    f"{prod['unified_app_id']}: excluded_near_tags[{index}] references final tag_id {tid!r}"
                )




def _comp_value_label(val, vocab_map: dict) -> str:
    if val in (None, ""):
        return "无"
    key = str(val)
    if key in vocab_map:
        return str(vocab_map[key].get("label_zh") or key)
    return key


def _adjudication_fact_prefix(comp: dict, vocab_map: dict, review_facts: list[str]) -> str:
    parts = []
    for match_key, axis_label, primary_key, blind_key in FACT_PREFIX_AXES:
        if comp.get(match_key) is False:
            p_label = _comp_value_label(comp.get(primary_key), vocab_map)
            b_label = _comp_value_label(comp.get(blind_key), vocab_map)
            parts.append(f"{axis_label} 主判「{p_label}」／盲测「{b_label}」")
    parts.extend(review_facts)
    if not parts:
        return ""
    return "【主盲核对实值：" + "；".join(parts) + "】"


def _apply_blind_verdict(prod: dict, original_tags: list, dec: dict, cfg: dict) -> None:
    uid, axis = prod["unified_app_id"], dec["resolves"]
    slot = {"theme_match": "theme_primary", "presentation_match": "presentation",
            "fusion_match": "fusion_secondary"}.get(axis)
    chosen = dec.get("final_tags")
    if chosen is not None and (not isinstance(chosen, list) or not chosen
                               or any(not isinstance(tag, dict) for tag in chosen)):
        raise ValueError(f"{uid}: adjudication final_tags must be a nonempty array of objects")
    if slot:
        if chosen is None and dec.get("decision") == "维持主判":
            chosen = original_tags
        if chosen is None:
            raise ValueError(f"{uid}: {axis} requires final_tags or explicit 维持主判")
        replacement = [tag for tag in chosen if tag.get("slot") == slot]
        if len(replacement) > 1 or (not replacement and slot != "fusion_secondary"):
            raise ValueError(f"{uid}: invalid {slot} in adjudication final_tags")
        tags = prod["tags"]
        index = next((i for i, tag in enumerate(tags) if tag.get("slot") == slot), len(tags))
        tags = [tag for tag in tags if tag.get("slot") != slot]
        tags[index:index] = replacement
        prod["tags"] = tags
        return

    if axis == "visual_unit_match":
        visual = next((tag for tag in chosen or [] if tag.get("slot") == "presentation"), {})
        visual_unit = dec.get("visual_unit", visual.get("visual_unit"))
        if visual_unit not in cfg["visual_unit_policy"]["controlled_enum"]:
            raise ValueError(f"{uid}: {axis} requires a valid visual_unit")
        for tag in prod["tags"]:
            if tag.get("slot") != "presentation" or tag.get("visual_unit") == visual_unit:
                continue
            tag["visual_unit"] = visual_unit
            tag["visual_unit_fallback_reason"] = dec.get(
                "visual_unit_fallback_reason", visual.get("visual_unit_fallback_reason") or dec.get("note")
            )
        return

    field = INTENSITY_AXIS if axis == "narrative_intensity_match" else NARRATIVE_AXIS
    key = next((key for key in (field, f"final_{field}") if key in dec), None)
    if key is not None:
        value = dec[key]
    else:
        tag = next((tag for tag in chosen or [] if tag.get("slot") == field), None)
        if tag is None:
            raise ValueError(f"{uid}: {axis} requires {field}")
        value = tag.get(field, tag.get("value") or tag.get("label_zh") or tag.get("tag_id"))
    patch = {field: value}
    for key in ("narrative_evidence", "final_narrative_evidence"):
        if key in dec:
            patch[key] = dec[key]
    _apply_narrative_adjudication(prod, patch, cfg)


_FINALIZE_REASON_ORDER = ("low_confidence_review", "metadata_skin_fix", "blind_disagreement")


def _load_adjudications(args):
    adj_rows = []
    adj_metadata = {}
    if not args.adjudications:
        return adj_rows, adj_metadata
    adj_path = Path(args.adjudications).resolve()
    if not adj_path.is_file():
        return adj_rows, adj_metadata
    adj_raw = read(adj_path)
    adj_metadata = adj_raw if isinstance(adj_raw, dict) else {}
    if adj_metadata.get("status") == "pending_human_adjudication":
        raise ValueError("adjudications status is pending_human_adjudication")
    adj_items = adj_metadata.get("decisions", adj_raw)
    if isinstance(adj_items, list):
        adj_rows = [(str(item.get("unified_app_id") or ""), item)
                    for item in adj_items if isinstance(item, dict)]
    elif isinstance(adj_items, dict):
        metadata_keys = {"adjudicated_by", "adjudicated_by_human", "adjudicator_role", "status", "pending"}
        adj_rows = [
            (str(k), v) for k, v in adj_items.items()
            if adj_items is not adj_raw or k not in metadata_keys
        ]
    return adj_rows, adj_metadata


def _validate_adjudications(adj_rows, adj_metadata, low_ids, confidence_by_uid, required_diffs):
    legacy = {}
    structured = defaultdict(list)
    resolved_diffs = set()
    reviewed_low = set()
    for uid, item in adj_rows:
        if not isinstance(item, dict) or ("reason_type" not in item and "resolves" not in item):
            if uid and isinstance(item, dict) and bool(item):
                legacy[uid] = item
            continue
        for key in ("reason_type", "resolves"):
            if key not in item:
                raise ValueError(f"{uid}: adjudication missing {key}")
        reason, axis = item["reason_type"], item["resolves"]
        if reason not in _FINALIZE_REASON_ORDER:
            raise ValueError(f"{uid}: invalid reason_type {reason!r}")
        if reason == "blind_disagreement":
            if not isinstance(axis, str) or (uid, axis) not in required_diffs:
                raise ValueError(f"{uid}: resolves={axis!r} 无匹配分歧")
            if (uid, axis) in resolved_diffs:
                raise ValueError(f"{uid}: duplicate blind disagreement verdict for {axis}")
            resolved_diffs.add((uid, axis))
        elif reason == "low_confidence_review":
            if uid not in low_ids:
                raise ValueError(f"{uid}: 非低置信产品不能用 low_confidence_review")
            if axis not in (None, "confidence"):
                raise ValueError(f"{uid}: low_confidence_review requires resolves='confidence' or null")
            if uid in reviewed_low:
                raise ValueError(f"{uid}: duplicate low_confidence_review")
            reviewed_low.add(uid)
        elif axis != "venue_skin":
            raise ValueError(f"{uid}: metadata_skin_fix requires resolves='venue_skin'")
        if uid not in confidence_by_uid:
            raise ValueError(f"{uid}: adjudication refers to an unknown product")
        structured[uid].append(item)

    legacy_covered = {uid for uid, item in legacy.items() if isinstance(item, dict) and item}
    if "pending" in adj_metadata and not (legacy_covered | structured.keys()) & confidence_by_uid.keys():
        raise ValueError("adjudications contains pending entries without valid decisions")
    unresolved_diffs = sorted(pair for pair in required_diffs - resolved_diffs if pair[0] not in legacy_covered)
    if unresolved_diffs:
        raise ValueError(f"unresolved blind disagreements require explicit adjudication: {unresolved_diffs}")
    if structured and (missing_low := low_ids - reviewed_low - legacy_covered):
        raise ValueError(f"low_confidence_review required for products: {sorted(missing_low)}")
    return legacy, structured


def _strip_fact_prefixes(text):
    while True:
        prefix_block, remainder = common.strip_fact_prefix(text)
        if not prefix_block:
            return text
        text = remainder


def _apply_finalize_decision(prod, original_tags, dec, *, uid, cfg, vocab_map, vs_field, adj_metadata,
                             original_skin, original_confidence, comp):
    if not isinstance(dec, dict):
        raise ValueError(f"{uid}: adjudication must be an object")
    if dec.get("status") == "pending_human_adjudication":
        raise ValueError(f"{uid}: adjudication status is pending_human_adjudication")
    reason = dec.get("reason_type")
    vs_key = next((key for key in (f"final_{vs_field}", vs_field) if key in dec), None)
    review_fact = None
    if reason == "blind_disagreement":
        _apply_blind_verdict(prod, original_tags, dec, cfg)
    elif reason == "metadata_skin_fix":
        if vs_key is None:
            raise ValueError(f"{uid}: metadata_skin_fix requires {vs_field}")
        prod[vs_field] = dec[vs_key]
        review_fact = f"具体包装 主判「{_comp_value_label(original_skin, {})}」／盲测「无」"
    else:
        dec_tags = dec.get("final_tags")
        if dec_tags is not None:
            if not isinstance(dec_tags, list) or not dec_tags or any(not isinstance(t, dict) for t in dec_tags):
                raise ValueError(f"{uid}: adjudication final_tags must be a nonempty array of objects")
            for t in dec_tags:
                if t.get("tag_id") not in vocab_map:
                    raise ValueError(f"adjudication uses unknown tag_id: {t.get('tag_id')}")
            prod["tags"] = dec_tags
        if vs_key is not None:
            prod[vs_field] = dec[vs_key]
        _apply_narrative_adjudication(prod, dec, cfg)
        if reason == "low_confidence_review":
            blind_confidence = _comp_value_label(comp.get("blind_confidence"), {})
            review_fact = f"置信度 主判「{original_confidence}」／盲测「{blind_confidence}」"
    if reason != "metadata_skin_fix":
        for field in ("excluded_near_tags", "final_excluded_near_tags"):
            if field in dec:
                exclusions = dec[field]
                if not isinstance(exclusions, list) or not exclusions:
                    raise ValueError(f"{uid}: adjudication {field} must be a nonempty array")
                prod["excluded_near_tags"] = exclusions
    dec_by = str(dec.get("adjudicated_by") or adj_metadata.get("adjudicated_by") or "human")
    is_human = dec.get("adjudicated_by_human")
    if not isinstance(is_human, bool):
        is_human = adj_metadata.get("adjudicated_by_human")
    if not isinstance(is_human, bool):
        role = dec.get("adjudicator_role") or adj_metadata.get("adjudicator_role")
        is_human = role == "human" if role else dec_by.strip().lower() == "human"
    default_note = "人工复核确认" if is_human else "复核确认"
    stripped_note = _strip_fact_prefixes(str(dec.get("note") or dec.get("decision") or default_note))
    if not stripped_note.strip():
        fallback_body = _strip_fact_prefixes(str(dec.get("decision") or default_note))
        stripped_note = fallback_body.strip() or default_note
    return stripped_note, review_fact, dec_by, is_human


def _finalize_product_decisions(prod, uid, decisions, original_confidence, ctx, applied_log):
    vs_field = ctx["vs_field"]
    original_tags = deepcopy(prod.get("tags"))
    original_skin = prod.get(vs_field)
    comp = ctx["comp_by_uid"].get(uid, {})
    if uid in ctx["structured"] and not comp:
        comp = ctx["disagreements"].get(uid, {})
    notes = []
    review_facts = []
    dec_by = is_human = None
    for dec in decisions:
        note, fact, dec_by, is_human = _apply_finalize_decision(
            prod, original_tags, dec,
            uid=uid, cfg=ctx["cfg"], vocab_map=ctx["vocab_map"], vs_field=vs_field,
            adj_metadata=ctx["adj_metadata"], original_skin=original_skin,
            original_confidence=original_confidence, comp=comp,
        )
        notes.append(note)
        if fact is not None:
            review_facts.append(fact)
    prod["adjudicated_by"] = dec_by
    prod["adjudicated_by_human"] = is_human
    prefix = _adjudication_fact_prefix(comp, ctx["vocab_map"], review_facts)
    final_note = prefix + "；".join(notes)
    prod["adjudication_note"] = final_note
    if original_confidence == "low":
        prod["confidence"] = "adjudicated"
    log_entry = {
        "unified_app_id": uid, "app_name": prod.get("app_name"), "note": final_note,
        "adjudicated_by": dec_by, "adjudicated_by_human": is_human,
    }
    if prefix:
        log_entry["fact_prefix"] = prefix
    applied_log.append(log_entry)


def _finalize_product_validation(prod, uid, original_confidence, ctx, hits_by_id, unresolved_low, vs_errors):
    cfg = ctx["cfg"]
    intensity = _checked_narrative_intensity(prod, cfg)
    evidence_errors = _narrative_evidence_errors(prod, intensity, ctx["sources"], cfg)
    if evidence_errors:
        raise ValueError("；".join(evidence_errors))
    vs_field = ctx["vs_field"]
    cleaned_vs, prod_vs_errors = _venue_skin_errors(prod, cfg)
    if prod_vs_errors:
        vs_errors.extend(prod_vs_errors)
    elif cleaned_vs is not None:
        prod[vs_field] = cleaned_vs
    if prod.get("confidence") == "low":
        unresolved_low.append(uid)
    prod[NARRATIVE_AXIS] = _checked_narrative(prod, cfg[NARRATIVE_AXIS]["controlled_enum"])
    tag_errors = _product_tag_errors(
        prod, original_confidence, cfg, ctx["vocab_map"], ctx["roster_map"],
        ctx["has_roster"] and uid not in ctx["unknown_uids"], ctx["sources"], ctx["banned"],
    )
    if tag_errors:
        raise ValueError("；".join(tag_errors))
    final_tags = prod["tags"] = _main_tags(prod)
    copy_errors = _narrative_copy_errors(prod, final_tags)
    if copy_errors:
        raise ValueError("；".join(copy_errors))
    for tag in final_tags:
        hits_by_id[tag.get("tag_id")].add(uid)


def cmd_finalize(args) -> int:
    cfg = load_blacklist_cfg()
    vocab_raw = read(Path(args.vocab).resolve())
    vocab_entries = _extract_vocab_entries(vocab_raw)
    vocab_map = {e["tag_id"]: e for e in vocab_entries}
    tags_raw = read(Path(args.tags).resolve())
    products = deepcopy(_extract_product_list(tags_raw))
    qc = read(Path(args.qc).resolve())
    preset = qc.get("preset", "pilot")
    max_unresolved_low = int(cfg["mode_thresholds"][preset].get("max_unresolved_low_confidence", 0))

    disclosure_error = _protocol_disclosure_error(
        qc["protocol_disclosure"], qc.get("harness_model_record"), cfg["blind_retest_protocol"],
    )
    if disclosure_error:
        raise ValueError(disclosure_error)
    if not qc.get("passed"):
        raise ValueError("cannot finalize tagged_corpus before blind QC passes its thresholds")

    roster_doc = read(Path(args.roster).resolve()) if args.roster else None
    roster_map = {str(p["unified_app_id"]): p for p in _extract_product_list(roster_doc)} if args.roster else {}
    sources = None
    if args.bundle:
        bundle = read(Path(args.bundle).resolve())
        sources = bundle.get("sources") if isinstance(bundle, dict) else None
        if not isinstance(sources, dict):
            raise ValueError("tagging input bundle must contain a sources object")
        if not args.roster:
            roster_map = {
                str(p["unified_app_id"]): p
                for p in (bundle.get("products") or [])
                if isinstance(p, dict) and p.get("unified_app_id")
            }

    adj_rows, adj_metadata = _load_adjudications(args)

    disagreements = {str(row["unified_app_id"]): row for row in qc.get("disagreements", [])}
    required_diffs = {
        (uid, key) for uid, row in disagreements.items()
        for key, *_ in FACT_PREFIX_AXES if row.get(key) is False
    }
    roster_errors = []
    unknown_uids = {}
    _check_product_roster(products, roster_map if args.roster else None, roster_errors, unknown_uids)
    if roster_errors:
        raise ValueError("；".join(roster_errors))
    confidence_by_uid = {str(prod["unified_app_id"]): prod.get("confidence") for prod in products}
    low_ids = {uid for uid, value in confidence_by_uid.items() if value == "low"}
    legacy, structured = _validate_adjudications(adj_rows, adj_metadata, low_ids, confidence_by_uid, required_diffs)

    applied_log = []
    unresolved_low = []
    hits_by_id = defaultdict(set)
    active_slots = _active_slots(cfg)
    banned = build_banned_set(cfg)
    comp_by_uid = {
        str(c.get("unified_app_id")): c
        for c in (qc.get("comparisons") or [])
        if isinstance(c, dict) and c.get("unified_app_id") is not None
    }
    vs_field = str((cfg.get("venue_skin_policy") or {}).get("field_name") or "venue_skin")
    vs_errors = []
    finalize_ctx = {
        "cfg": cfg, "vocab_map": vocab_map, "adj_metadata": adj_metadata, "vs_field": vs_field,
        "comp_by_uid": comp_by_uid, "disagreements": disagreements, "structured": structured,
        "sources": sources, "roster_map": roster_map, "has_roster": bool(args.roster),
        "unknown_uids": unknown_uids, "banned": banned, "tension_warnings": [],
    }
    for prod in products:
        uid = str(prod["unified_app_id"])
        original_confidence = prod.get("confidence")
        decisions = ([legacy[uid]] if uid in legacy else []) + sorted(
            structured.get(uid, []),
            key=lambda item: (_FINALIZE_REASON_ORDER.index(item["reason_type"]),
                              item["resolves"] == "visual_unit_match"),
        )
        if decisions:
            _finalize_product_decisions(prod, uid, decisions, original_confidence, finalize_ctx, applied_log)
        _finalize_product_validation(
            prod, uid, original_confidence, finalize_ctx, hits_by_id, unresolved_low, vs_errors,
        )

    if vs_errors:
        raise ValueError("；".join(vs_errors))
    if len(unresolved_low) > max_unresolved_low:
        raise ValueError(f"unresolved low_confidence products remain ({len(unresolved_low)}): {unresolved_low}")
    label_errors = _label_policy_errors(
        vocab_entries, hits_by_id, preset, roster_map, roster_doc, cfg,
        products_by_uid={str(p["unified_app_id"]): p for p in products},
    )
    if label_errors:
        raise ValueError("；".join(label_errors))
    if unknown_uids:
        raise ValueError("；".join(unknown_uids.values()))

    # v0.4.1 强检：每款外围循环档位与包装定位证据（B3-01／P-22），违规抛 ValueError 由 main 退 2
    rule_errors = []
    for prod in products:
        theme_track = common.theme_naming_track(prod, vocab_map, cfg)
        rule_errors.extend(common.outer_loop_errors(prod, cfg, theme_track))
        rule_errors.extend(common.venue_skin_evidence_errors(
            prod, cfg, sources, finalize_ctx["tension_warnings"], naming_track=theme_track,
        ))
    if rule_errors:
        raise ValueError("；".join(rule_errors))

    vocab_metadata = vocab_raw if isinstance(vocab_raw, dict) else {}
    vocab_approval = {
        "approved_by": vocab_metadata.get("approved_by", "human"),
        "approved_date": vocab_metadata.get("approved_date", ""),
        "signoff_note": vocab_metadata.get("signoff_note", ""),
    }
    if "script_gate_receipt" in vocab_metadata:
        vocab_approval["script_gate_receipt"] = vocab_metadata["script_gate_receipt"]

    corpus = {
        "schema_version": "1.0.0",
        "status": "verified",
        "preset": preset,
        "finalized_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "vocab_approval": vocab_approval,
        "vocab": vocab_entries,
        "products": products,
        "qc_summary": {
            "protocol_disclosure": qc["protocol_disclosure"],
            "sample_evaluated": qc["sample_evaluated"],
            "theme_primary_agreement": qc["theme_primary_agreement"],
            "presentation_agreement": qc.get("presentation_agreement") if "presentation" in active_slots else None,
            "presentation_enabled": "presentation" in active_slots,
            "visual_unit_agreement": qc.get("visual_unit_agreement"),
            "visual_unit_distribution": qc.get("visual_unit_distribution"),
            "fusion_agreement": qc.get("fusion_agreement"),
            "fusion_non_empty_count": qc.get("fusion_non_empty_count"),
            "fusion_non_empty_agreement": qc.get("fusion_non_empty_agreement"),
            "risk_sample_summary": qc.get("risk_sample_summary"),
            "narrative_intensity_agreement": qc.get("narrative_intensity_agreement"),
            "narrative_agreement": qc.get("narrative_agreement"),
            "colliding_pairs_by_axis": qc.get("colliding_pairs_by_axis", {}),
            "mean_tag_set_overlap": qc["mean_tag_set_overlap"],
            "passed": True,
            "disagreement_count": len(qc.get("disagreements", [])),
            "comparisons": qc.get("comparisons", []),
        },
        "adjudications": applied_log,
    }
    out_path = Path(args.output).resolve()
    write(out_path, corpus)
    print(json.dumps({"status": "finalized", "output": str(out_path), "products": len(products),
                      "vocab": len(vocab_entries), "adjudications_applied": len(applied_log),
                      "warnings_structured": finalize_ctx["tension_warnings"]}, ensure_ascii=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Stage 2 Tag QC for casual-tag-market-research")
    sub = parser.add_subparsers(dest="command", required=True)

    p_vv = sub.add_parser("validate-vocab", help="Validate controlled vocabulary size, format and blacklist")
    p_vv.add_argument("--vocab", required=True)
    p_vv.add_argument("--preset", choices=("pilot", "full"), required=True)
    p_vv.add_argument("--prior-vocab", default=None, help="Prior pilot vocab JSON to enforce frozen tag_ids")
    p_vv.add_argument("--roster", help="Frozen product roster JSON")
    p_vv.add_argument("--pass1", help="Pass 1 screenshot review JSON")
    p_vv.add_argument("--gaps", help="Supplement evidence register JSON (defaults to gap_register.json beside --roster)")
    p_vv.set_defaults(func=cmd_validate_vocab)

    p_rs = sub.add_parser("render-signoff", help="Validate vocabulary and render the signoff page and summary")
    p_rs.add_argument("--vocab", required=True)
    p_rs.add_argument("--roster", required=True)
    p_rs.add_argument("--pass1", required=True)
    p_rs.add_argument("--gaps", help="Supplement evidence register JSON (defaults to gap_register.json beside --roster)")
    p_rs.add_argument("--preset", choices=("pilot", "full"), required=True)
    p_rs.add_argument("--output")
    p_rs.add_argument("--prev-vocab")
    p_rs.add_argument("--summary-md")
    p_rs.add_argument("--prior-vocab")
    p_rs.set_defaults(func=cmd_render_signoff)

    p_vt = sub.add_parser("validate-tags", help="Validate Pass 2 tags against slots, vocab and non-marketing evidence rules")
    p_vt.add_argument("--vocab", required=True)
    p_vt.add_argument("--tags", required=True)
    p_vt.add_argument("--roster", required=True)
    p_vt.add_argument("--pass1", help="Pass 1 screenshot review JSON")
    p_vt.add_argument("--gaps", help="Supplement evidence register JSON (defaults to gap_register.json beside --roster)")
    p_vt.add_argument("--bundle", required=True)
    p_vt.add_argument("--preset", choices=("pilot", "full"), required=True)
    p_vt.set_defaults(func=cmd_validate_tags)

    p_sp = sub.add_parser("sample", help="Generate stratified blind retest input with Pass 1/2 and Game IQ stripped")
    p_sp.add_argument("--bundle", required=True)
    p_sp.add_argument("--tags", required=True)
    p_sp.add_argument("--roster", required=True)
    p_sp.add_argument("--preset", choices=("pilot", "full"), required=True)
    p_sp.add_argument("--output", required=True)
    p_sp.add_argument("--seed", type=int, default=20261124)
    p_sp.set_defaults(func=cmd_sample)

    p_ev = sub.add_parser("evaluate", help="Evaluate blind retest consistency against agreement and Jaccard thresholds")
    p_ev.add_argument("--tags", required=True)
    p_ev.add_argument("--bundle", help="Defaults to tagging_input_bundle.json beside --tags")
    p_ev.add_argument("--roster", help="Defaults to product_roster.json beside --tags")
    p_ev.add_argument("--blind", required=True)
    p_ev.add_argument("--preset", choices=("pilot", "full"), required=True)
    p_ev.add_argument("--output", required=True)
    p_ev.set_defaults(func=cmd_evaluate)

    p_fn = sub.add_parser("finalize", help="Apply explicit adjudications and freeze tagged_corpus.json")
    p_fn.add_argument("--vocab", required=True)
    p_fn.add_argument("--tags", required=True)
    p_fn.add_argument("--qc", required=True)
    p_fn.add_argument("--adjudications", default=None)
    p_fn.add_argument("--bundle", default=None, help="Tagging input bundle for adjudicated narrative evidence checks")
    p_fn.add_argument("--roster", help="Frozen roster for final emerging validation")
    p_fn.add_argument("--output", required=True)
    p_fn.set_defaults(func=cmd_finalize)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        return args.func(args)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        result = {"status": "failed", "reason": str(exc)}
        if args.command in NEXT_ACTIONS:
            result.update(errors=[str(exc)], next_action=NEXT_ACTIONS[args.command])
        print(json.dumps(result, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
