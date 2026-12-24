"""Stage 3 validation, gap register and matrix helpers extracted from compile_report.py.

One-way dependency: compile_report imports this module; this module never imports compile_report.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation
from html import escape
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys
from unicodedata import category
from urllib.parse import urlsplit

sys.dont_write_bytecode = True

SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import common
from common import GAP_LEVELS, GAP_OPTIONAL_TEXT_FIELDS as _GAP_FALLBACK_FIELDS, is_gap_closed, months, read


def strip_internal_keys(obj, prefix: str = "_internal"):
    if isinstance(obj, dict):
        return {k: strip_internal_keys(v, prefix) for k, v in obj.items() if not str(k).startswith(prefix)}
    if isinstance(obj, list):
        return [strip_internal_keys(v, prefix) for v in obj]
    return obj


def esc(value) -> str:
    """HTML escape AND shield literal '[[' / 'url(' in user content from html_delivery token checks."""
    text = escape(str(value if value is not None else ""), quote=True)
    text = text.replace("[[", "&#91;&#91;")
    text = re.sub(r"(?i)\burl\s*\(", "url&#40;", text)
    return text


def metric_token(pointer: str, match: dict, *, digits: int = 2, divisor: int | float = 1, suffix: str = "") -> str:
    payload = {"result": "market", "json_pointer": pointer, "match": match, "digits": digits}
    if divisor != 1:
        payload["divisor"] = divisor
    if suffix:
        payload["suffix"] = suffix
    return "[[metric " + json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "]]"


MISSING_METRIC = '<span class="missing" data-status="missing">—</span>'


class MarketIndex:
    """Fast deterministic lookup into market_result.json for [[metric]] token emission."""

    def __init__(self, market_result: dict):
        self.totals = {}
        self.derived = {}
        self.contrib_delta = {}
        self.lifetime = {}
        self.raw = market_result
        for idx, row in enumerate(market_result.get("totals", [])):
            self.totals[(row.get("entity_type"), row.get("entity_id"), row.get("metric"))] = (idx, row)
        for idx, row in enumerate(market_result.get("lifetime_totals", [])):
            if (row.get("metric") == "downloads_lifetime" and row.get("country") == "global"
                    and row.get("platform") == "unified"):
                self.lifetime[(row.get("entity_type"), row.get("entity_id"), row.get("metric"))] = (idx, row)
        for idx, row in enumerate(market_result.get("derived", [])):
            rid = row.get("id")
            if rid:
                self.derived[rid] = (idx, row)
            if row.get("operation") == "contribution_delta":
                self.contrib_delta[(row.get("entity_id"), row.get("metric"))] = (idx, row)

    def total_tok(self, etype: str, eid: str, metric: str, *, digits: int = 2, divisor=1, suffix: str = "") -> tuple[str, float | None]:
        hit = self.totals.get((etype, eid, metric))
        if not hit or hit[1].get("value") is None:
            return MISSING_METRIC, None
        idx, row = hit
        tok = metric_token(f"/totals/{idx}", {"entity_id": eid, "metric": metric}, digits=digits, divisor=divisor, suffix=suffix)
        return tok, float(row["value"])

    def derived_tok(self, calc_id: str, *, digits: int = 2, divisor=1, suffix: str = "") -> tuple[str, float | None]:
        hit = self.derived.get(calc_id)
        if not hit or hit[1].get("value") is None:
            return MISSING_METRIC, None
        idx, row = hit
        tok = metric_token(f"/derived/{idx}", {"id": calc_id}, digits=digits, divisor=divisor, suffix=suffix)
        return tok, float(row["value"])

    def delta_tok(self, eid: str, metric: str, *, digits: int = 2, divisor=1, suffix: str = "") -> tuple[str, float | None]:
        hit = self.contrib_delta.get((eid, metric))
        if not hit or hit[1].get("value") is None:
            return MISSING_METRIC, None
        idx, row = hit
        tok = metric_token(f"/derived/{idx}", {"id": row["id"]}, digits=digits, divisor=divisor, suffix=suffix)
        return tok, float(row["value"])

    def lifetime_tok(self, eid: str) -> tuple[str, float | None]:
        hit = self.lifetime.get(("product", eid, "downloads_lifetime"))
        if not hit:
            return MISSING_METRIC, None
        idx, row = hit
        if (row.get("value") is None or not row.get("window_start_month")
                or row.get("status") not in {"available", "partial"}):
            return MISSING_METRIC, None
        tok = metric_token(
            f"/lifetime_totals/{idx}",
            {"entity_id": eid, "metric": "downloads_lifetime", "window_start_month": row.get("window_start_month")},
            digits=2, divisor=1_000_000, suffix="M",
        )
        return tok, float(row["value"])

    def lifetime_start(self, eid: str) -> str | None:
        hit = self.lifetime.get(("product", eid, "downloads_lifetime"))
        return hit[1].get("window_start_month") if hit else None


GAP_COLUMNS = (
    ("gap_id", "缺项编号"),
    ("impact_level", "影响等级"),
    ("missing_evidence", "缺失证据"),
    ("affected_tables", "受影响表格"),
    ("affected_claim_types", "受影响判断"),
    ("allowed_release_scope", "可发布范围"),
    ("release_condition", "放行条件"),
    ("status", "状态"),
)


L2_PRESENTATION_CLAIMS = {"呈现占比", "代表作", "建议呈现"}


def _read_gap_entries(path):
    return common.load_gap_register(path, strict=True)


def _validate_gap_entries(gaps):
    common.validate_gap_entries(gaps, strict=True)


def _load_gap_register(data_dir):
    path = data_dir / "gap_register.json"
    return _read_gap_entries(path) if path.is_file() else []


def _open_gaps(gaps, level):
    _validate_gap_entries(gaps)
    return common.open_gaps(gaps, level)


def _open_gap_ids(gaps, level):
    return [gap["gap_id"] for gap in _open_gaps(gaps, level)]


def cmd_check_gaps(args) -> int:
    path = Path(args.gaps) if args.gaps else Path(args.out_dir) / "research/data/gap_register.json"
    result = {"status": "passed", "gap_count": 0, "open_l1": [], "open_l2": [], "open_l3": [],
              "errors": []}
    try:
        gaps = _read_gap_entries(path)
        result["gap_count"] = len(gaps)
        for level in GAP_LEVELS:
            result[f"open_{level.lower()}"] = _open_gap_ids(gaps, level)
    except (OSError, ValueError) as exc:
        result["errors"].append(str(exc))
        result.update(status="failed", reason=str(exc), next_action="请按报错修正缺项登记文件后重新检查。")
    else:
        if result["open_l1"]:
            reason = "仍有一级缺项未关闭。"
            result["errors"].append(reason)
            result.update(status="failed", reason=reason, next_action="请补齐一级缺项的证据或写明替代依据后重新检查。")
    print(json.dumps(result, ensure_ascii=False))
    return 2 if result["status"] == "failed" else 0


def _gap_cell(value):
    if isinstance(value, list):
        return "、".join(esc(item) for item in value) or "—"
    if isinstance(value, dict):
        return esc(json.dumps(value, ensure_ascii=False))
    return esc(value) if value not in (None, "") else "—"


_HEX_UID_RE = re.compile(r"(?<![\w-])(?=[0-9a-f]*\d)([0-9a-f]{24})(?![\w-])", re.IGNORECASE | re.ASCII)


def _scan_visible_bare_uids(html_text: str) -> list[str]:
    hits = []
    void_tags = set("area base br col embed hr img input link meta param source track wbr".split())
    visible_attrs = {"title", "alt", "aria-label"}

    class VisibleTextParser(HTMLParser):
        def __init__(self):
            super().__init__()
            self.stack: list[str] = []
            self.skip_depth: int | None = None

        def _scan_text(self, data: str) -> None:
            for match in _HEX_UID_RE.finditer(data):
                context = data[max(0, match.start() - 24):match.end() + 24]
                hits.append(f"{match.group(1)} ({context.strip()})")

        def _scan_attrs(self, attrs) -> None:
            for name, value in attrs:
                if name and name.lower() in visible_attrs and isinstance(value, str):
                    self._scan_text(value)

        def handle_starttag(self, tag, attrs):
            if tag in void_tags:
                if self.skip_depth is None:
                    self._scan_attrs(attrs)
                return
            self.stack.append(tag)
            if self.skip_depth is not None:
                return
            if tag in ("script", "style") or ("id", "sources-fold") in attrs:
                self.skip_depth = len(self.stack)
                return
            self._scan_attrs(attrs)

        def handle_endtag(self, tag):
            if tag in void_tags or not self.stack or self.stack[-1] != tag:
                return
            self.stack.pop()
            if self.skip_depth is not None and len(self.stack) < self.skip_depth:
                self.skip_depth = None

        def handle_data(self, data):
            if self.skip_depth is not None:
                return
            self._scan_text(data)

    parser = VisibleTextParser()
    parser.feed(html_text)
    parser.close()
    if parser.skip_depth is not None:
        raise ValueError("结构异常：sources-fold 跳过区（details/script/style）在 EOF 前未闭合")
    return hits


def _replace_hex_uids(text: str, all_prod_by_uid: dict) -> str:
    def _sub(match: re.Match) -> str:
        uid = match.group(1)
        prod = all_prod_by_uid.get(uid) or all_prod_by_uid.get(uid.lower())
        if isinstance(prod, dict) and prod.get("app_name"):
            return str(prod["app_name"])
        return uid

    return _HEX_UID_RE.sub(_sub, text)


def _gap_value_with_names(value, all_prod_by_uid: dict):
    if isinstance(value, str):
        return _replace_hex_uids(value, all_prod_by_uid)
    if isinstance(value, list):
        return [_gap_value_with_names(item, all_prod_by_uid) for item in value]
    if isinstance(value, dict):
        return {k: _gap_value_with_names(v, all_prod_by_uid) for k, v in value.items()}
    return value


def _is_nonempty_gap_value(value) -> bool:
    if value in (None, "", []):
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, list):
        return any(_is_nonempty_gap_value(item) for item in value)
    if isinstance(value, dict):
        return bool(value)
    return True


def _resolve_gap_cell(gap: dict, field: str, all_prod_by_uid: dict, comparison_names: dict) -> str:
    raw = gap.get(field)
    if _is_nonempty_gap_value(raw):
        return _gap_cell(_gap_value_with_names(raw, all_prod_by_uid))
    if field not in _GAP_FALLBACK_FIELDS:
        return "—"

    uid = str(gap.get("unified_app_id") or "").strip()
    sup_src = _replace_hex_uids(str(gap.get("supplement_source") or "").strip(), all_prod_by_uid)
    sup_res = _replace_hex_uids(str(gap.get("supplement_result") or "").strip(), all_prod_by_uid)
    if not (uid or sup_src or sup_res):
        return "—"

    prod = (all_prod_by_uid.get(uid) or all_prod_by_uid.get(uid.lower())) if uid else None
    if isinstance(prod, dict) and prod.get("app_name"):
        app_label = str(prod["app_name"]).strip()
    elif isinstance(gap.get("app_name"), str) and gap["app_name"].strip():
        app_label = gap["app_name"].strip()
    elif uid and not _HEX_UID_RE.fullmatch(uid):
        app_label = uid
    else:
        app_label = "未登记产品" if uid else "相关产品"

    sg_id = str(
        gap.get("subgenre_id") or (prod.get("primary_subgenre") if isinstance(prod, dict) else "") or ""
    ).strip()
    sg_label = str(comparison_names.get(sg_id) or sg_id).strip()
    lvl = str(gap.get("impact_level") or "").strip()
    is_closed = is_gap_closed(gap)

    if field == "missing_evidence":
        prefix = f"{sg_label} · " if sg_label else ""
        if lvl == "L3" and sup_src:
            text = f"{prefix}{app_label}：缺棋盘与主场景双边同框实机图（已核来源：{sup_src}）"
        elif sup_src:
            text = f"{prefix}{app_label}：{lvl} 证据缺口（已登记核查来源：{sup_src}）"
        else:
            text = f"{prefix}{app_label}：{lvl} 证据缺口"
    elif field == "affected_tables":
        text = "全表" if lvl == "L1" else "第 2.1 节跨品类供给矩阵（呈现轴）、第 3 节产品卡与附录三实机图覆盖率"
    elif field == "affected_claim_types":
        if sup_res:
            text = sup_res
        elif lvl == "L3":
            text = "单边实机画面判定呈现风格（置信度上限 medium）"
        elif lvl == "L2":
            text = "零实机图样本不计入呈现轴占比"
        else:
            text = "关键口径与样本证据缺失，暂缓相关结论"
    elif field == "allowed_release_scope":
        if lvl == "L3":
            text = (
                "允许随正式看板发布，已在附录三披露判定单元分布"
                if (is_closed or (sup_src and sup_res))
                else "按附录三披露范围随包发布（待补齐单边核查说明）"
            )
        elif lvl == "L2":
            text = "缺项已关闭，解除对机会卡与矩阵信号的阻断" if is_closed else "阻断关联机会卡与矩阵供给信号"
        elif lvl == "L1":
            text = "缺项已关闭，允许纳入交付" if is_closed else "结项前阻断交付"
        else:
            text = "按缺项等级受控发布"
    else:  # release_condition
        if lvl == "L3":
            if is_closed and sup_src and sup_res:
                text = f"已完成二次补图核查（{sup_src}）并按单边实机定级"
            elif is_closed:
                text = "缺项已关闭，按单边实机口径归档"
            elif sup_src and sup_res:
                text = f"已登记补查来源（{sup_src}）与单边实机定级结论，按附录三披露范围随包发布"
            else:
                text = "待补齐补查来源与单边实机定级结论后按附录三披露发布"
        else:
            text = "缺项已关闭并完成核查" if is_closed else "补齐非买量实机证据并重跑门禁"
    return esc(text)


def _film_tag_id(film):
    return film.get("anchor_id") or film.get("linked_tag_id") or film.get("anchor_tag_id") or film.get("tag_id")


def _merge_fit_conditions(card: dict):
    return card.get("merge_fit_conditions") or card.get("merge2_fit_conditions")


def _warn_opportunity_categories(card: dict, roster_by_uid: dict, subgenres: dict) -> None:
    validation = card.get("new_release_validation")
    if not isinstance(validation, dict):
        validation = {}
    sgm = card.get("supply_gap_metrics")
    if not isinstance(sgm, dict):
        sgm = {}

    def _as_seq(val) -> list:
        if isinstance(val, list):
            return val
        return [val] if val is not None else []

    text = "\n".join(str(value) for value in (
        card.get("title") or "",
        card.get("summary_line") or "",
        sgm.get("benchmark_summary") or "",
        validation.get("note") or "",
        *_as_seq(_merge_fit_conditions(card)),
        *_as_seq(card.get("counterexamples_and_costs")),
        *_as_seq(card.get("min_validation_actions")),
        *_as_seq(card.get("research_angles")),
    ))
    folded_text = text.casefold()
    for product in roster_by_uid.values():
        name = product["app_name"]
        if name.casefold() not in folded_text:
            continue
        app = re.escape(name)
        for sg_id, sg in subgenres.items():
            if sg_id == product["primary_subgenre"]:
                continue
            category_name = rf'(?:{re.escape(sg["display_name"])}|{re.escape(sg_id)})'
            adjacent = rf'{app}[ \t（(:：]*?(?:属于|属|为|是)?[ \t]*{category_name}|{category_name}[ \t：:《「（(]*{app}'
            if re.search(adjacent, text, re.IGNORECASE):
                print(f'警告：机会卡 {card["opp_id"]} 的「{name}」与「{sg["display_name"]}」相邻，请核对品类。',
                      file=sys.stderr)


VALID_NAMING_TRACKS = {"venue_loop", "object_operation"}


def _opportunity_category_map(blacklist_cfg: dict | None = None) -> dict:
    if blacklist_cfg is None:
        blacklist_cfg = read(SKILL_ROOT / "configs/tag_blacklist.json")
    policy = blacklist_cfg.get("opportunity_policy") or {}
    count_cfg = policy.get("full_card_count") or {}
    full_min = int(count_cfg.get("min", 4))
    full_max = int(count_cfg.get("max", 6))
    categories: dict[str, dict] = {}
    aliases: dict[str, str] = {}
    for item in policy.get("card_categories") or []:
        if not isinstance(item, dict) or not item.get("id") or not item.get("label_zh"):
            continue
        cid = str(item["id"]).strip()
        label = str(item["label_zh"]).strip()
        categories[cid] = {
            "id": cid,
            "label_zh": label,
            "source_track": str(item.get("source_track") or "").strip(),
            "full_min": int(item.get("full_min", 2)),
            "full_max": int(item.get("full_max", 3)),
        }
        aliases[cid] = cid
        aliases[label] = cid
    return {
        "full_min": full_min,
        "full_max": full_max,
        "categories": categories,
        "aliases": aliases,
    }


def _resolve_opportunity_category(card_or_type, cat_map: dict) -> tuple[str | None, str]:
    raw = card_or_type.get("opportunity_type") if isinstance(card_or_type, dict) else card_or_type
    if not isinstance(raw, str):
        return None, ""
    cid = cat_map["aliases"].get(raw.strip())
    if cid is None:
        return None, ""
    return cid, cat_map["categories"][cid]["label_zh"]


def _norm_opp_text(text: str) -> str:
    return re.sub(r"[\s\W_]+", "", str(text or "").casefold(), flags=re.UNICODE)


def _resolve_theme_tracks(vocab: list[dict], blacklist_cfg: dict) -> tuple[dict[str, str], list[str]]:
    seed_tracks = {
        str(s["tag_id"]): (s.get("naming_track").strip() if isinstance(s.get("naming_track"), str)
                           else s.get("naming_track"))
        for s in (blacklist_cfg.get("seed_theme_catalog") or [])
        if isinstance(s, dict) and s.get("tag_id")
    }
    tracks: dict[str, str] = {}
    errors: list[str] = []
    for v in vocab:
        if v.get("axis") != "theme_primary":
            continue
        tid = v["tag_id"]
        raw = v.get("naming_track")
        if raw is not None and not isinstance(raw, str):
            errors.append(f"vocab theme_primary '{tid}': naming_track must be a string, got {type(raw).__name__}")
            continue
        if isinstance(raw, str):
            raw = raw.strip()
            if not raw:
                raw = None
        track = seed_tracks[tid] if raw is None and tid in seed_tracks else raw
        if raw is not None and tid in seed_tracks and raw != seed_tracks[tid]:
            errors.append(
                f"vocab theme_primary '{tid}': naming_track {raw!r} mismatches seed_theme_catalog {seed_tracks[tid]!r}"
            )
        if track not in VALID_NAMING_TRACKS:
            errors.append(f"vocab theme_primary '{tid}': missing or invalid naming_track {raw!r}")
        else:
            tracks[tid] = track
    return tracks, errors


def _product_rev_sort_key(product: dict, market_idx: MarketIndex) -> tuple[int, float, int, str]:
    _, rv = market_idx.total_tok("product", product["entity_id"], "revenue")
    return (
        0 if rv is not None else 1,
        -(float(rv) if rv is not None else 0.0),
        int(product["subgenre_rank"]) if product.get("subgenre_rank") is not None else 9999,
        str(product["unified_app_id"]),
    )


def _dedup_product_tags(tags) -> list[dict]:
    seen: set[tuple[str | None, str | None]] = set()
    out: list[dict] = []
    for tag in tags or []:
        if not isinstance(tag, dict):
            continue
        key = (tag.get("slot"), tag.get("tag_id"))
        if key in seen:
            continue
        seen.add(key)
        out.append(tag)
    return out


def _matrix_product_tags(product: dict, presentation_enabled: bool) -> list[dict]:
    raw_tags = product.get("tags") or []
    tags = _dedup_product_tags(raw_tags)
    if (not presentation_enabled or product.get("zero_gameplay") is True
        or product.get("visual_unit") == "promo_or_portrait_only"
        or any(tag.get("slot") == "presentation" and tag.get("visual_unit") == "promo_or_portrait_only"
               for tag in raw_tags if isinstance(tag, dict))):
        return [tag for tag in tags if tag.get("slot") != "presentation"]
    return tags


def _market_monthly_records(market_res: dict | None) -> list[dict]:
    if not isinstance(market_res, dict):
        return []
    recs = market_res.get("records")
    if isinstance(recs, list):
        return recs
    for key in ("cells", "input_records"):
        rows = market_res.get(key)
        if isinstance(rows, list) and rows:
            return rows
    return []


def _window_months_from(run_state: dict | None = None, market_res: dict | None = None,
                        roster: dict | None = None) -> list[str]:
    for obj in (run_state, market_res, roster):
        if not isinstance(obj, dict):
            continue
        ms = obj.get("months")
        if isinstance(ms, list) and ms and all(isinstance(m, str) and m.strip() for m in ms):
            return [m.strip() for m in ms]
        win = obj.get("window")
        if isinstance(win, dict) and isinstance(win.get("start"), str) and isinstance(win.get("end"), str):
            s, e = win["start"].strip(), win["end"].strip()
            if re.fullmatch(r"\d{4}-\d{2}", s):
                s += "-01"
            if re.fullmatch(r"\d{4}-\d{2}", e):
                e += "-01"
            try:
                return months(s, e)
            except ValueError:
                pass
    return []


def _category_missing_months(monthly_rows: list[dict], entity_id: str, win_months: list[str]) -> dict[str, list[str]]:
    win_set = set(win_months)
    missing: dict[str, list[str]] = {}
    for metric in ("revenue", "downloads"):
        rows = [
            r for r in monthly_rows
            if isinstance(r, dict)
            and r.get("entity_type") == "category"
            and r.get("entity_id") == entity_id
            and r.get("metric") == metric
            and (not win_set or r.get("month") in win_set)
        ]
        bad: list[str] = []
        seen_ok: set[str] = set()
        for r in rows:
            m = r.get("month")
            if r.get("value") is None or r.get("status") == "conflict":
                if m:
                    bad.append(str(m))
            elif m:
                seen_ok.add(str(m))
        if win_set:
            bad.extend(sorted(win_set - seen_ok))
        elif not rows:
            bad.append("all")
        if bad:
            missing[metric] = sorted(set(bad))
    return missing


def _opportunity_report_counts(theme_tids: list[str], matrix_rows: dict,
                               roster_by_uid: dict, corpus_by_uid: dict) -> tuple[dict, list[dict]]:
    if len(theme_tids) == 1:
        cells = matrix_rows.get(theme_tids[0], {}).get("cells") or {}
        return {sg: int((cell or {}).get("count") or 0) for sg, cell in cells.items()}, []

    theme_set = set(theme_tids)
    matched_report = [
        product for uid, product in roster_by_uid.items()
        if product.get("in_report") is True
        and any(tag.get("tag_id") in theme_set for tag in corpus_by_uid.get(uid, {}).get("tags") or [])
    ]
    counts = defaultdict(int)
    for product in matched_report:
        counts[product["primary_subgenre"]] += 1
    return dict(counts), matched_report


def _opportunity_count_claims(text: str, subgenres: dict, counts: dict):
    groups = {sg["display_name"]: (sg_id,) for sg_id, sg in subgenres.items()}
    non_merge = tuple(sg_id for sg_id in subgenres if sg_id != "merge")
    groups.update(dict.fromkeys(("其他品类", "其余三类", "其余三品类", "非合成品类", "非合成"), non_merge))
    genre = "|".join(map(re.escape, sorted(groups, key=len, reverse=True)))
    claim = (
        rf"((?:{genre})(?:\s*[、与和及＋+]\s*(?:{genre}))*)?\s*(?:的\s*)?报告名单\s*[：:]?\s*"
        r"(?:合计\s*|共\s*)?(?:仅有\s*|有\s*|仅\s*)?(\d[\d,，]*|[零〇一二两三四五六七八九十百千]+)\s*款"
    )
    digits = {char: value for value, char in enumerate("零一二三四五六七八九")}
    digits.update(〇=0, 两=2)
    units = {"十": 10, "百": 100, "千": 1000}
    for match in re.finditer(claim, text):
        genres, number = match.groups()
        if number[0].isdecimal():
            actual = int(number.replace(",", "").replace("，", ""))
        elif all(char in digits for char in number):
            actual = int("".join(str(digits[char]) for char in number))
        else:
            actual, pending = 0, None
            for char in number:
                if char in units:
                    actual += (1 if pending is None else pending) * units[char]
                    pending = None
                else:
                    pending = digits[char]
            actual += pending or 0
        selected = {sg for name in re.findall(genre, genres) for sg in groups[name]} if genres else counts
        yield genres or "", actual, sum(counts.get(sg, 0) for sg in selected)


def _opportunity_benchmark_glue(benchmarks: list[dict], roster_by_uid: dict,
                                corpus_by_uid: dict) -> re.Pattern | None:
    patterns = []
    for ref in benchmarks:
        uid = str(ref["unified_app_id"])
        product, tagged = roster_by_uid.get(uid, {}), corpus_by_uid.get(uid, {})
        name = ref.get("app_name") or product.get("app_name") or tagged.get("app_name")
        skin = ref.get("venue_skin") or tagged.get("venue_skin") or product.get("venue_skin")
        if isinstance(name, str) and name.strip() and isinstance(skin, str) and skin.strip():
            skin_pattern, name_pattern = (r"\s+".join(map(re.escape, value.split())) for value in (skin, name))
            patterns.append(rf"{skin_pattern}\s*{name_pattern}")
    return re.compile("|".join(patterns)) if patterns else None


class _OpportunityCardText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


_OPPORTUNITY_MARKET_METRIC = (
    r"(?:收入|营收|流水|下载量?|市占率?|市场份额|ARPU|DAU|MAU|留存率|环比|同比|绝对增量)"
)
_OPPORTUNITY_MARKET_NUMBER = re.compile(
    rf"{_OPPORTUNITY_MARKET_METRIC}[^\d。！？；;]{{0,8}}\d"
    rf"|\d[\d.,，]*\s*(?:[kmb千万亿]\s*)?(?:次\s*)?(?:{_OPPORTUNITY_MARKET_METRIC}|美元|USD)"
    r"|(?:US\$|USD|\$)\s*\d"
    rf"|{_OPPORTUNITY_MARKET_METRIC}[^。！？；;]{{0,8}}[零〇一二两三四五六七八九十百]+[千万亿]",
    re.IGNORECASE,
)


def _opportunity_candidate_text(value) -> str:
    clauses = re.split(r"(?<=[。！？；;!?\n])|(?<=\.)(?=\s)", str(value or ""))
    return "".join(clause for clause in clauses if not _OPPORTUNITY_MARKET_NUMBER.search(clause)).strip()


def _opportunity_candidate_items(items: list[str]) -> str:
    return "".join(f'<li>{esc(text)}</li>' for item in items if (text := _opportunity_candidate_text(item)))


SCENE_LEVELS = ("已观察事实", "转译假设", "待核问题")
SCENE_SOURCE_PREFIX = {"商店描述句": "desc", "评论摘录": "review", "截图图序": "shot"}
SCENE_DESC_KINDS = ("store_desc", "app_description", "description")
SCENE_REVIEW_KINDS = ("st_review", "review", "user_review")
SCENE_METRIC_RE = re.compile(r"(?:收入|流水|下载量?|市占率?|ARPU|DAU|MAU|留存率)[^0-9]{0,8}\d")
SCENE_METRIC_REF_RE = re.compile(r"^[A-Za-z0-9_.:-]+$")
SCENE_SOURCE_ATTRS = ("source", "unified_app_id", "source_locator")
SCENE_TEXT_FIELDS = {"place": "场所", "loop": "循环一句", "conflict": "冲突引子"}


def _scene_level(text: str) -> str:
    return text.strip().rstrip("。．.；;，,、!！?？:： ")


def _scene_shot_indexes(uid: str, product: dict, roster_product: dict, pngs: tuple[Path, ...]) -> set[str]:
    indexes = set()
    for item in product.get("screenshot_review") or []:
        if isinstance(item, dict) and item.get("screenshot_index") is not None:
            try:
                indexes.add(f"{int(item['screenshot_index']):02d}")
            except (TypeError, ValueError):
                continue
    owned = [*(product.get("screenshots_reviewed") or []), *(roster_product.get("screenshot_files") or [])]
    for entry in owned:
        path = Path(str(entry))
        name = path.name
        if any(part.lower() == "icons" for part in path.parts) or name.lower().startswith("icon_"):
            continue
        match = re.search(r"_(\d{2,3})(?:\.[A-Za-z0-9]+)?$", name)
        if match:
            indexes.add(match[1].zfill(2))
    shared_re = (
        rf"(?:app_)?{re.escape(uid)}"
        r"(?:_(?:ipad|ios|android|iphone|supp|supplement|gameplay|scene|cn|us|en))?"
        r"_(\d{2,3})(?:\.[A-Za-z0-9]+)?"
    )
    for entry in pngs:
        path = Path(str(entry))
        name = path.name
        if any(part.lower() == "icons" for part in path.parts) or name.lower().startswith("icon_"):
            continue
        match = re.fullmatch(shared_re, name, re.I)
        if match:
            indexes.add(match[1].zfill(2))
    return indexes


def _validate_scene_item(item, source_tids: set[str], fields: tuple[str, ...], field: str,
                         roster: dict, corpus: dict, pngs: tuple[Path, ...],
                         metric_refs: set[str] | None = None) -> None:
    if not isinstance(item, dict):
        raise ValueError(f"{field} 须为对象")
    for key in ("source_tag_id", *fields, "evidence_level"):
        value = item.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{field}.{key} 须为非空字符串")
    if item["source_tag_id"] not in source_tids:
        raise ValueError(f"{field}.source_tag_id 须指向本行或本卡的对象操作词")
    level = _scene_level(item["evidence_level"])
    if level not in SCENE_LEVELS:
        raise ValueError(f"{field}.evidence_level 须为{'／'.join(SCENE_LEVELS)}")
    if level == "已观察事实":
        source, uid, locator = (item.get(key) for key in SCENE_SOURCE_ATTRS)
        if not isinstance(uid, str) or not uid.strip() or uid not in roster or uid not in corpus:
            raise ValueError(f"{field}.unified_app_id 须同时存在于名册和语料")
        if not isinstance(source, str) or source not in SCENE_SOURCE_PREFIX:
            raise ValueError(f"{field}.source 须为{'／'.join(SCENE_SOURCE_PREFIX)}")
        prefix = SCENE_SOURCE_PREFIX[source]
        parts = locator.split(":", 2) if isinstance(locator, str) else []
        if len(parts) != 3 or parts[:2] != [prefix, uid] or not parts[2].strip():
            raise ValueError(f"{field}.source_locator 须使用 {prefix}:{uid}:<定位内容>")
        rest = parts[2]
        if prefix == "shot":
            if not re.fullmatch(r"\d{2}_\d{2}", rest) or rest[:2] not in _scene_shot_indexes(
                uid, corpus[uid], roster[uid], pngs
            ):
                raise ValueError(f"{field}.source_locator 须指向该产品的截图图序")
        else:
            kinds = SCENE_DESC_KINDS if prefix == "desc" else SCENE_REVIEW_KINDS
            quote = " ".join(rest.split())
            if not any(
                isinstance(entry, dict) and entry.get("evidence_type") in kinds
                and quote == " ".join(str(entry.get("evidence_quote") or "").split())
                for bucket in ("tags", "narrative_evidence") for entry in corpus[uid].get(bucket) or []
            ):
                raise ValueError(f"{field}.source_locator 须与该产品对应证据的整句引文相等")

    mref = item.get("metric_ref")
    if "metric_ref" in item and (not isinstance(mref, str) or not SCENE_METRIC_REF_RE.fullmatch(mref)):
        raise ValueError(f"{field}.metric_ref 格式无效")
    body = " ".join(" ".join(item[key] for key in fields).split())
    if mref is None and SCENE_METRIC_RE.search(body):
        raise ValueError(f"{field} 出现市场读数，须填写 metric_ref")
    if mref is not None and metric_refs is not None and mref not in metric_refs:
        raise ValueError(f"{field}.metric_ref 未指向本卡指标：{mref!r}")


def _load_scene_rows(path: Path, matrix: dict, roster: dict, corpus: dict, pngs: tuple[Path, ...], *,
                     require_complete: bool = False) -> dict:
    if not path.exists():
        if require_complete:
            raise ValueError("full 阶段缺 research/data/scene_tags.json（退 2）")
        return {}
    doc = strip_internal_keys(read(path))
    rows = doc.get("rows") if isinstance(doc, dict) else None
    if not isinstance(rows, dict):
        raise ValueError("scene_tags.json 须包含对象 rows")
    expected = {row["tag_id"] for row in matrix["theme_rows"] if row["naming_track"] == "object_operation"}
    if rows.keys() != expected:
        raise ValueError(f"scene_tags.json rows 须覆盖全部对象操作行，"
                         f"缺少 {sorted(expected - rows.keys())}，多出 {sorted(rows.keys() - expected)}")
    for tid, items in rows.items():
        if not isinstance(items, list) or not 2 <= len(items) <= 3:
            raise ValueError(f"scene_tags.json rows.{tid} 须有 2–3 条标签")
        for idx, item in enumerate(items):
            _validate_scene_item(item, {tid}, tuple(SCENE_TEXT_FIELDS),
                                 f"scene_tags.json rows.{tid}[{idx}]", roster, corpus, pngs)
    return rows


def _validate_opportunity_sections(card: dict, source_tids: set[str], refs,
                                   roster: dict, corpus: dict, pngs: tuple[Path, ...],
                                   oid: str | None = None, *, require_complete: bool = False) -> None:
    field = f"机会卡 {oid or card.get('opp_id') or 'unknown'}"
    groups = {key: card.get(key) for key in ("mechanism_evidence", "scene_tags")}
    if all(items is None for items in groups.values()):
        if require_complete:
            raise ValueError(f"{field} 缺 mechanism_evidence 与 scene_tags 两段（full 阶段跨品类衍生卡必产，退 2）")
        return
    if not all(isinstance(items, list) and items for items in groups.values()):
        raise ValueError(f"{field} 的 mechanism_evidence 与 scene_tags 须同时为非空数组")
    if refs is not None and (not isinstance(refs, list) or not all(isinstance(ref, dict) for ref in refs)):
        raise ValueError(f"{field} 的 metric_refs 须为对象数组")
    metric_refs = set()
    for idx, ref in enumerate(refs or []):
        metric_refs.add(f"mref_{idx}")
        for key in ("id", "ref"):
            if key in ref:
                value = ref[key]
                if not isinstance(value, str) or not SCENE_METRIC_REF_RE.fullmatch(value):
                    raise ValueError(f"{field}.metric_refs[{idx}].{key} 格式无效")
                metric_refs.add(value)
    for key, items in groups.items():
        fields = ("statement",) if key == "mechanism_evidence" else tuple(SCENE_TEXT_FIELDS)
        for idx, item in enumerate(items):
            _validate_scene_item(item, source_tids, fields, f"{field}.{key}[{idx}]",
                                 roster, corpus, pngs, metric_refs)


def validate_full_derivative_sections(cards: list, blacklist_cfg: dict, *, require_complete: bool = False) -> None:
    """full 阶段跨品类衍生卡必产 mechanism_evidence 与 scene_tags 两段；pilot 保持旧兼容。"""
    cat_map = _opportunity_category_map(blacklist_cfg)
    for card in cards:
        if not isinstance(card, dict):
            continue
        cat_id, _ = _resolve_opportunity_category(card, cat_map)
        if cat_id != "cross_genre_derivative":
            continue
        oid = card.get("opp_id") or "unknown"
        groups = {key: card.get(key) for key in ("mechanism_evidence", "scene_tags")}
        if all(items is None for items in groups.values()):
            if require_complete:
                raise ValueError(f"机会卡 {oid} 缺 mechanism_evidence 与 scene_tags 两段（full 阶段跨品类衍生卡必产，退 2）")
            continue
        if not all(isinstance(items, list) and items for items in groups.values()):
            raise ValueError(f"机会卡 {oid} 的 mechanism_evidence 与 scene_tags 须同时为非空数组")


def _classify_matrix_signal(axis: str, track: str | None, merge_count: int, merge_prods: list[dict],
                            other_cnt: int, other_rev: float, preset: str) -> str:
    if axis == "theme_primary":
        if track == "object_operation":
            return "derivative_ref"
        if merge_count == 1 and "top10_revenue" in (merge_prods[0].get("roles") or []):
            return "merge_proven"
    if merge_count >= 3:
        return "crowded"
    if merge_count == 2:
        return "merge_regular"
    if merge_count == 0 and other_cnt >= 2 and other_rev >= 20_000_000:
        return "spillover_gap"
    if merge_count == 1 and (other_cnt >= 2 or preset == "pilot"):
        return "low_supply"
    return "niche_watch"


def _build_default_matrix(roster: dict, corpus: dict, market_idx: MarketIndex,
                          subgenres_cfg: dict, preset: str,
                          blacklist_cfg: dict | None = None) -> dict:
    """Recompute supply from the report roster categories and product revenue."""
    if blacklist_cfg is None:
        blacklist_cfg = read(SKILL_ROOT / "configs/tag_blacklist.json")
    theme_tracks, track_errors = _resolve_theme_tracks(corpus["vocab"], blacklist_cfg)
    if track_errors:
        raise ValueError("; ".join(track_errors))
    sig_map = blacklist_cfg["opportunity_policy"]["matrix_signals"]
    vocab_map = {v["tag_id"]: v for v in corpus["vocab"]}
    prod_map = {str(p["unified_app_id"]): p for p in roster["products"]}
    enabled_sgs = subgenres_cfg["presets"][preset]["enabled_subgenres"]
    presentation_enabled = blacklist_cfg["presentation_policy"].get("enabled", False)

    rows_by_axis = {"theme_primary": [], "presentation": []}
    pair_counts = defaultdict(list)

    tag_hits = defaultdict(lambda: defaultdict(list))
    waist_hits = defaultdict(dict)
    seen_tag_sg_uids: set[tuple[str, str, str]] = set()
    seen_pair_uids: set[tuple[str, str, str]] = set()
    for tp in corpus["products"]:
        uid = str(tp["unified_app_id"])
        rp = prod_map.get(uid)
        if not rp:
            continue
        sg = rp["primary_subgenre"]
        tags = _matrix_product_tags(tp, presentation_enabled)
        if rp.get("in_report") is False:
            for tag in tags:
                waist_hits[tag["tag_id"], sg][uid] = rp
        if rp.get("in_report") is not True:
            continue
        t_primary, t_pres = None, None
        for t in tags:
            tid = t["tag_id"]
            if t.get("slot") == "theme_primary" and t_primary is None:
                t_primary = tid
            elif t.get("slot") == "presentation" and t_pres is None:
                t_pres = tid
            if (tid, sg, uid) not in seen_tag_sg_uids:
                seen_tag_sg_uids.add((tid, sg, uid))
                tag_hits[tid][sg].append(rp)
        if t_primary and t_pres and (t_primary, t_pres, uid) not in seen_pair_uids:
            seen_pair_uids.add((t_primary, t_pres, uid))
            pair_counts[(t_primary, t_pres)].append(rp)

    for v in corpus["vocab"]:
        axis = v["axis"]
        if axis not in rows_by_axis or (axis == "presentation" and not presentation_enabled):
            continue
        tid = v["tag_id"]
        cells = {}
        prods_by_sg = {}
        total_cnt = 0
        other_rev = 0.0
        for sg in enabled_sgs:
            prods = sorted(tag_hits[tid].get(sg, []), key=lambda pr: _product_rev_sort_key(pr, market_idx))
            prods_by_sg[sg] = prods
            rev_sum = 0.0
            covered = 0
            missing_products = []
            ranked, offlist = [], []
            for pr in prods:
                _, rv = market_idx.total_tok("product", pr["entity_id"], "revenue")
                if rv is not None:
                    rev_sum += rv
                    covered += 1
                else:
                    # 缺产品级收入保留 None，不写 0.0；报告产品须在 gap_register.json 登记对应缺项。
                    missing_products.append({"unified_app_id": pr["unified_app_id"], "app_name": pr["app_name"]})
                if axis == "theme_primary":
                    rank = int(pr["subgenre_rank"]) if pr.get("subgenre_rank") is not None else None
                    item = {"unified_app_id": pr["unified_app_id"], "app_name": pr["app_name"],
                            "revenue_6m_usd": rv}
                    if rv is None:
                        item["revenue_missing_reason"] = "missing_market_metric"
                    if rank is not None and rank <= 10:
                        ranked.append(dict(item, subgenre_rank=rank))
                    elif rank is None or rank > 30:
                        offlist.append(dict(
                            item, roles=pr.get("roles") or [],
                            revenue_6m_usd=round(rv, 2) if rv is not None else None,
                        ))
            cnt = len(prods)
            total_cnt += cnt
            if sg != "merge":
                other_rev += rev_sum
            heat = "absent" if cnt == 0 else "singleton" if cnt == 1 else "moderate" if cnt <= 3 else "crowded"
            waist = sorted(
                waist_hits[tid, sg].values(),
                key=lambda p: (int(p["subgenre_rank"]) if p.get("subgenre_rank") is not None else 9999,
                               str(p["unified_app_id"])),
            )
            cells[sg] = {
                "count": cnt,
                "revenue_6m_usd": round(rev_sum, 2),
                "revenue_covered_count": covered,
                "revenue_missing_products": missing_products,
                "exemplars": [{"unified_app_id": p["unified_app_id"], "app_name": p["app_name"]} for p in prods[:2]],
                "waist_products": [{"unified_app_id": p["unified_app_id"], "app_name": p["app_name"]} for p in waist],
                "heat_level": heat,
            }
            if axis == "theme_primary":
                cells[sg].update(
                    report_products=sorted(ranked, key=lambda p: p["subgenre_rank"]),
                    offlist_report_products=offlist,
                    report_count=len(ranked),
                    top30_count=len(ranked) + len(waist),
                )
        merge_prods = prods_by_sg.get("merge", [])
        merge_count = (cells.get("merge") or {}).get("count", 0)
        other_cnt = total_cnt - merge_count
        sig = _classify_matrix_signal(
            axis, theme_tracks.get(tid), merge_count, merge_prods, other_cnt, other_rev, preset
        )
        sig_lbl = sig_map[sig]
        rows_by_axis[axis].append({
            "tag_id": tid, "label_zh": v["label_zh"], "total_count": total_cnt,
            "cells": cells, "signal_code": sig, "signal_label": sig_lbl,
        })
        if axis == "theme_primary":
            rows_by_axis[axis][-1]["naming_track"] = theme_tracks[tid]
            if theme_tracks[tid] == "object_operation":
                merge_cell = cells.get("merge") or {}
                rows_by_axis[axis][-1]["merge_supply_fact"] = {
                    "report_count": int(merge_cell.get("count", 0)),
                    "top10_count": int(merge_cell.get("report_count", 0)),
                    "revenue_6m_usd": merge_cell.get("revenue_6m_usd", 0.0),
                }

    for ax in rows_by_axis:
        rows_by_axis[ax].sort(key=lambda r: (-r["total_count"], r["tag_id"]))

    pairs = []
    for (tp_id, pr_id), plist in sorted(pair_counts.items(), key=lambda kv: -len(kv[1])):
        pairs.append({
            "theme_tag_id": tp_id,
            "theme_label": vocab_map[tp_id]["label_zh"],
            "presentation_tag_id": pr_id,
            "presentation_label": vocab_map[pr_id]["label_zh"],
            "count": len(plist),
            "products": [{"unified_app_id": p["unified_app_id"], "app_name": p["app_name"]} for p in plist],
        })
    return {
        "mode": "single_subgenre_theme_x_presentation" if preset == "pilot" else "cross_subgenre_supply_gap_plus_pairs",
        "theme_rows": rows_by_axis["theme_primary"],
        "presentation_rows": rows_by_axis["presentation"],
        "pairs": pairs,
    }


def _validate_matrix_cells(matrix: dict, expected: dict, *, preset: str = "full",
                           presentation_enabled: bool = False) -> None:
    tolerance = Decimal("0.01")
    sections = ("theme_rows", "presentation_rows") if presentation_enabled else ("theme_rows",)
    for section in sections:
        actual_rows = matrix.get(section) or []
        by_tag = {row.get("tag_id"): row for row in actual_rows}
        if len(by_tag) != len(actual_rows) or by_tag.keys() != {row["tag_id"] for row in expected[section]}:
            raise ValueError(f"supply_matrix {section}: tag rows missing, extra or duplicated")
        for row in expected[section]:
            tag_id = row["tag_id"]
            if preset == "full":
                ext_sig = by_tag[tag_id].get("signal_code")
                if not isinstance(ext_sig, str) or not ext_sig.strip():
                    raise ValueError(
                        f"supply_matrix {section}/{tag_id}: signal_code must be a nonempty string, got {ext_sig!r}"
                    )
                if ext_sig != row["signal_code"]:
                    raise ValueError(
                        f"supply_matrix {section}/{tag_id}: signal_code {ext_sig!r} != {row['signal_code']!r}"
                    )
            cells = by_tag[tag_id].get("cells") or {}
            if cells.keys() != row["cells"].keys():
                raise ValueError(f"supply_matrix {section}/{tag_id}: subgenre cells missing or extra")
            for sg_id, expected_cell in row["cells"].items():
                cell = cells[sg_id]
                label = f"supply_matrix {section}/{tag_id}/{sg_id}"
                count = cell.get("count")
                if type(count) is not int or count != expected_cell["count"]:
                    raise ValueError(f"{label}: count {count!r} != {expected_cell['count']}")
                revenue = cell.get("revenue_6m_usd")
                try:
                    actual_revenue = Decimal(str(revenue))
                    expected_revenue = Decimal(str(expected_cell["revenue_6m_usd"]))
                    matches = actual_revenue.is_finite() and abs(actual_revenue - expected_revenue) <= tolerance
                except InvalidOperation:
                    matches = False
                if not matches:
                    raise ValueError(f"{label}: revenue_6m_usd {revenue!r} differs from {expected_cell['revenue_6m_usd']}")


_REVENUE_GAP_HINTS = ("revenue", "收入", "流水", "营收")


def _gap_registers_missing_revenue(gap: dict, uid: str, entity_id) -> bool:
    blob = json.dumps(gap, ensure_ascii=False)
    lowered = blob.lower()
    if not any(hint in lowered for hint in _REVENUE_GAP_HINTS):
        return False
    return bool(uid and uid in blob) or (isinstance(entity_id, str) and bool(entity_id) and entity_id in blob)


def _validate_report_revenue_gaps(roster: dict, market_res: dict | None, gaps: list | None,
                                  data_dir: Path | None) -> list[str]:
    if market_res is None:
        return []
    if gaps is None:
        gaps = _load_gap_register(data_dir) if data_dir is not None else []
    midx = MarketIndex(market_res)
    errors = []
    for product in roster.get("products", []):
        if not isinstance(product, dict) or product.get("in_report") is not True:
            continue
        uid = str(product.get("unified_app_id") or "")
        entity_id = product.get("entity_id")
        _, rv = midx.total_tok("product", entity_id, "revenue")
        if rv is not None:
            continue
        if any(isinstance(gap, dict) and _gap_registers_missing_revenue(gap, uid, entity_id) for gap in gaps):
            continue
        errors.append(
            f"报告产品 {uid} 缺产品级近 6 月收入总计（revenue）且未在 gap_register.json 登记对应缺项"
        )
    return errors


def _validate_scene_tags_presence(matrix: dict, data_dir: Path) -> list[str]:
    """full 阶段存在对象操作行时须有 scene_tags.json；此处只查存在性，格式仍由 _load_scene_rows 校验。"""
    has_object_operation = any(
        isinstance(row, dict) and row.get("naming_track") == "object_operation"
        for row in (matrix.get("theme_rows") or [])
    )
    if has_object_operation and not (data_dir / "scene_tags.json").exists():
        return ["full 阶段缺 research/data/scene_tags.json（退 2）"]
    return []


def validate_stage3_inputs(roster: dict, corpus: dict, matrix: dict, opps: dict, films: dict | None,
                           workspace_cfg: dict, *, preset: str, subgenres: dict,
                           blacklist_cfg: dict | None = None,
                           opportunities_enabled: bool | None = None,
                           market_res: dict | None = None,
                           subgenres_cfg: dict | None = None,
                           win_months: list[str] | None = None,
                           scene_pngs: tuple[Path, ...] = (),
                           gaps: list | None = None,
                           data_dir: Path | None = None,
                           require_complete: bool = False) -> list[str]:
    errors = []
    if blacklist_cfg is None:
        blacklist_cfg = read(SKILL_ROOT / "configs/tag_blacklist.json")
    if subgenres_cfg is None:
        subgenres_cfg = read(SKILL_ROOT / "configs/subgenres.json")
    if opportunities_enabled is None:
        opportunities_enabled = preset == "full"
    if corpus.get("status") != "verified" or not (corpus.get("qc_summary") or {}).get("passed"):
        errors.append("tagged_corpus.json is not verified/passed")
    if opportunities_enabled:
        errors.extend(_validate_opportunity_readiness(
            corpus, market_res, roster, subgenres_cfg, subgenres, preset, win_months
        ))
    if preset == "full":
        errors.extend(_validate_report_revenue_gaps(roster, market_res, gaps, data_dir))
    if require_complete and data_dir is not None:
        errors.extend(_validate_scene_tags_presence(matrix, data_dir))

    roster_by_uid = {str(p["unified_app_id"]): p for p in roster.get("products", [])}
    corpus_by_uid = {str(p["unified_app_id"]): p for p in corpus.get("products", [])}
    missing_corpus_uids = roster_by_uid.keys() - corpus_by_uid.keys()
    if missing_corpus_uids:
        errors.append(f"products missing from tagged_corpus: {sorted(missing_corpus_uids)}")

    vocab_list = corpus.get("vocab", [])
    theme_tracks, track_errors = _resolve_theme_tracks(vocab_list, blacklist_cfg)
    errors.extend(track_errors)
    vocab_map = {v["tag_id"]: v for v in vocab_list}
    axes_by_label = defaultdict(set)
    for v in vocab_map.values():
        axes_by_label[v["label_zh"]].add(v["axis"])
    errors.extend(_validate_corpus_tag_refs(corpus, vocab_map))

    cat_map = _opportunity_category_map(blacklist_cfg)
    parent_labels = {
        domain["id"]: domain["label_zh"]
        for domain in (blacklist_cfg.get("primary_domains") or [])
        if isinstance(domain, dict) and domain.get("id") and domain.get("label_zh")
    }
    legacy_domain_map = blacklist_cfg.get("legacy_domain_id_map") or {}
    matrix_theme_rows = {
        row.get("tag_id"): row
        for row in (matrix.get("theme_rows") or [])
        if isinstance(row, dict) and row.get("tag_id")
    }

    raw_cards = opps.get("cards", [])
    if raw_cards is None:
        opp_cards = []
    elif not isinstance(raw_cards, list):
        errors.append("opportunities.cards must be an array")
        opp_cards = []
    else:
        opp_cards = raw_cards

    if opportunities_enabled:
        full_min, full_max = cat_map["full_min"], cat_map["full_max"]
        if not (full_min <= len(opp_cards) <= full_max):
            errors.append(f"opportunities cards count {len(opp_cards)} outside [{full_min}, {full_max}]")

    film_list = films.get("films", []) if films is not None else []
    film_ids = {f.get("film_id") for f in film_list if f.get("film_id")}

    req_opp_fields = ("opp_id", "title", "opportunity_type", "target_tag_ids", "supply_gap_metrics",
                      "new_release_validation", "counterexamples_and_costs",
                      "min_validation_actions")
    if films is not None:
        req_opp_fields += ("linked_film_ids",)

    errors.extend(_validate_opportunity_cards(
        opp_cards, opportunities_enabled=opportunities_enabled, req_opp_fields=req_opp_fields,
        vocab_map=vocab_map, axes_by_label=axes_by_label, theme_tracks=theme_tracks, cat_map=cat_map,
        matrix_theme_rows=matrix_theme_rows, roster=roster, roster_by_uid=roster_by_uid,
        corpus_by_uid=corpus_by_uid, subgenres=subgenres, films=films, film_ids=film_ids,
        market_res=market_res, legacy_domain_map=legacy_domain_map, parent_labels=parent_labels,
        scene_pngs=scene_pngs, require_complete=require_complete,
    ))
    errors.extend(_validate_matrix_tags(matrix, vocab_map))
    if films is None:
        return errors
    errors.extend(_validate_film_refs(
        films, film_list, opportunities_enabled=opportunities_enabled, preset=preset,
        subgenres_cfg=subgenres_cfg, workspace_cfg=workspace_cfg, vocab_map=vocab_map,
        opp_ids={c.get("opp_id") for c in opp_cards if c.get("opp_id")},
    ))
    return errors


def _validate_opportunity_readiness(corpus: dict, market_res: dict | None, roster: dict,
                                    subgenres_cfg: dict, subgenres: dict, preset: str,
                                    win_months: list[str] | None) -> list[str]:
    errors = []
    low_conf = [
        str(p.get("unified_app_id") or p.get("app_name") or f"index_{idx}")
        for idx, p in enumerate(corpus.get("products") or [])
        if isinstance(p, dict) and p.get("confidence") == "low"
    ]
    if low_conf:
        errors.append(f"unresolved confidence='low' products block opportunity cards: {low_conf}")
    monthly_rows = _market_monthly_records(market_res)
    if monthly_rows:
        eff_months = list(win_months) if win_months else _window_months_from(None, market_res, roster)
        preset_enabled = (
            ((subgenres_cfg.get("presets") or {}).get(preset) or {}).get("enabled_subgenres")
            or list(subgenres)
        )
        for sg_id in preset_enabled:
            missing_map = _category_missing_months(monthly_rows, sg_id, eff_months)
            if missing_map:
                errors.append(
                    f"subgenre '{sg_id}' has missing monthly data {missing_map}; cannot enable opportunity cards"
                )
    return errors


def _validate_corpus_tag_refs(corpus: dict, vocab_map: dict) -> list[str]:
    errors = []
    for p in corpus.get("products", []):
        for t in p.get("tags", []):
            if t.get("tag_id") not in vocab_map:
                errors.append(f"product {p.get('app_name')} uses unknown tag_id {t.get('tag_id')}")
    return errors


def _validate_matrix_tags(matrix: dict, vocab_map: dict) -> list[str]:
    errors = []
    for section_key in ("theme_rows", "presentation_rows"):
        for row in matrix.get(section_key, []) or []:
            if row.get("tag_id") and row["tag_id"] not in vocab_map:
                errors.append(f"supply_matrix {section_key}: unknown tag_id '{row['tag_id']}'")
    return errors


def _validate_film_refs(films: dict, film_list: list, *, opportunities_enabled: bool, preset: str,
                        subgenres_cfg: dict, workspace_cfg: dict, vocab_map: dict, opp_ids: set) -> list[str]:
    errors: list[str] = []
    if opportunities_enabled or preset == "pilot":
        default_film_target = {"min": 6, "max": 8} if preset == "full" else {"min": 2, "max": 2}
        film_target = ((subgenres_cfg.get("presets") or {}).get(preset) or {}).get("film_refs_target") or default_film_target
        film_min = int(film_target.get("min", default_film_target["min"]))
        film_max = int(film_target.get("max", default_film_target["max"]))
        if not (film_min <= len(film_list) <= film_max):
            errors.append(f"film_refs count {len(film_list)} outside [{film_min}, {film_max}] for preset '{preset}'")

    film_sources = films.get("sources", {})
    fpol = workspace_cfg["film_reference_policy"]
    min_p, max_p = int(fpol["paragraphs_per_film"]["min"]), int(fpol["paragraphs_per_film"]["max"])
    forbid_film = [x.lower() for x in fpol["forbidden_film_fields"]]
    # ASCII word boundaries also recognize dates embedded in Chinese text.
    exact_date = re.compile(r"\b(19|20)\d{2}[-/.年](0?[1-9]|1[0-2])[-/.月](0?[1-9]|[12]\d|3[01])日?\b", re.ASCII)

    for film in film_list:
        fid = film.get("film_id", "unknown_film")
        _validate_film_basics(film, fid, preset, vocab_map, opp_ids, min_p, max_p, errors)
        _validate_film_forbidden(film, fid, forbid_film, exact_date, errors)
        _validate_film_sources(film, fid, film_sources, fpol, errors)
    return errors


def _validate_film_basics(film: dict, fid, preset: str, vocab_map: dict, opp_ids: set,
                          min_p: int, max_p: int, errors: list[str]) -> None:
    year = film.get("release_year")
    if type(year) is not int or not 1900 <= year <= 2100:
        errors.append(f"film {fid}: release_year must be an integer from 1900 to 2100")
    if preset == "pilot" and film.get("anchor_type") == "tag_fact":
        tag_id = _film_tag_id(film)
        if tag_id not in vocab_map:
            errors.append(f"film {fid}: anchor tag_id '{tag_id}' missing from tagged_corpus")
    elif film.get("linked_opportunity_id") not in opp_ids:
        errors.append(f"film {fid}: linked_opportunity_id '{film.get('linked_opportunity_id')}' missing from opportunities.json")
    paras = film.get("plot_paragraphs")
    if not isinstance(paras, list) or not (min_p <= len(paras) <= max_p):
        errors.append(f"film {fid}: plot_paragraphs must have {min_p}-{max_p} full paragraphs")
    elif any(len(str(p).strip()) < 40 for p in paras):
        errors.append(f"film {fid}: plot paragraph too short (<40 chars); write complete plot narrative")


def _validate_film_forbidden(film: dict, fid, forbid_film: list[str], exact_date: re.Pattern,
                             errors: list[str]) -> None:
    # Forbidden film fields check (keys & content labels)
    for k, value in film.items():
        if str(k).lower() in forbid_film:
            errors.append(f"film {fid}: forbidden key '{k}'")
        if k not in ("plot_paragraphs", "evidence_source_ids") and exact_date.search(
            json.dumps({k: value}, ensure_ascii=False)
        ):
            errors.append(f"film {fid}: exact date detected in '{k}'; use a release year only")
    combined_text = json.dumps(film, ensure_ascii=False).lower()
    for bad in ("演员", "主演", "上映时间", "上映日期", "首播日期", "目标受众", "受众人群"):
        if bad in combined_text:
            errors.append(f"film {fid}: forbidden film field label '{bad}' detected")


def _validate_film_sources(film: dict, fid, film_sources: dict, fpol: dict, errors: list[str]) -> None:
    # Anti-IMDb-only source check
    ev_ids = film.get("evidence_source_ids") or []
    if not ev_ids:
        errors.append(f"film {fid}: missing evidence_source_ids")
    elif fpol.get("forbid_short_imdb_synopsis_only", True):
        hosts = []
        for sid in ev_ids:
            url = (film_sources.get(sid) or {}).get("url", "")
            hosts.append(urlsplit(url).netloc.lower())
        if hosts and all("imdb.com" in h for h in hosts if h):
            errors.append(f"film {fid}: cannot rely solely on IMDb synopsis; provide Wikipedia/Fandom/long review")


def _validate_opportunity_cards(opp_cards: list, *, opportunities_enabled: bool, req_opp_fields: tuple[str, ...],
                                vocab_map: dict, axes_by_label: dict, theme_tracks: dict[str, str],
                                cat_map: dict, matrix_theme_rows: dict, roster: dict,
                                roster_by_uid: dict, corpus_by_uid: dict, subgenres: dict,
                                films: dict | None, film_ids: set, market_res: dict | None,
                                legacy_domain_map: dict, parent_labels: dict,
                                scene_pngs: tuple[Path, ...], require_complete: bool = False) -> list[str]:
    errors: list[str] = []
    seen_opp_ids: set[str] = set()
    seen_order_carriers: dict[str, str] = {}
    cat_counts = {cid: 0 for cid in cat_map["categories"]}
    for card_idx, card in enumerate(opp_cards):
        if not isinstance(card, dict):
            errors.append(f"opportunity[{card_idx}]: card must be an object")
            continue
        oid, cat_id, target_tag_ids, theme_tids = _validate_opportunity_card_core(
            card_idx, card, opportunities_enabled, seen_opp_ids, cat_map, cat_counts,
            req_opp_fields, vocab_map, errors,
        )
        _validate_opportunity_card_fields(
            card, oid, cat_id, theme_tids, opportunities_enabled, theme_tracks, cat_map,
            matrix_theme_rows, errors,
        )
        benchmarks, validation, linked_new, raw_linked_new = _validate_opportunity_source_refs(
            card, oid, target_tag_ids, opportunities_enabled, roster_by_uid, corpus_by_uid, errors,
        )
        if opportunities_enabled:
            _validate_opportunity_enabled(
                card, oid, cat_id, theme_tids, benchmarks, validation, linked_new, raw_linked_new,
                vocab_map, parent_labels, legacy_domain_map, subgenres, matrix_theme_rows,
                roster, roster_by_uid, corpus_by_uid, market_res, scene_pngs,
                theme_tracks, seen_order_carriers, errors, require_complete=require_complete,
            )
        _validate_opportunity_angles(
            card, oid, vocab_map, axes_by_label, opportunities_enabled, roster_by_uid, subgenres, errors,
        )
        if films is not None:
            _validate_opportunity_films(card, oid, opportunities_enabled, film_ids, errors)
    if opportunities_enabled:
        for cid, spec in cat_map["categories"].items():
            cnt = cat_counts.get(cid, 0)
            if not (spec["full_min"] <= cnt <= spec["full_max"]):
                errors.append(
                    f"opportunity category {cid}（{spec['label_zh']}）count {cnt} "
                    f"outside [{spec['full_min']}, {spec['full_max']}]"
                )
    return errors


def _validate_opportunity_card_core(card_idx: int, card: dict, opportunities_enabled: bool,
                                    seen_opp_ids: set, cat_map: dict, cat_counts: dict,
                                    req_opp_fields: tuple[str, ...], vocab_map: dict,
                                    errors: list[str]) -> tuple[str, str | None, list, list]:
    raw_oid = card.get("opp_id")
    oid_valid = isinstance(raw_oid, str) and bool(raw_oid.strip())
    oid = raw_oid.strip() if oid_valid else f"index_{card_idx}"
    if opportunities_enabled:
        if not oid_valid:
            errors.append(f"opportunity[{card_idx}]: opp_id must be a nonempty string")
        elif oid in seen_opp_ids:
            errors.append(f"opportunity {oid}: duplicate opp_id")
        if oid_valid:
            seen_opp_ids.add(oid)
    for f in req_opp_fields:
        if not card.get(f):
            errors.append(f"opportunity {oid}: missing required field '{f}'")
    if not _merge_fit_conditions(card):
        errors.append(f"opportunity {oid}: missing required field 'merge_fit_conditions'")

    cat_id, _ = _resolve_opportunity_category(card, cat_map)
    if opportunities_enabled:
        if cat_id is None:
            errors.append(
                f"opportunity {oid}: invalid opportunity_type {card.get('opportunity_type')!r}; "
                f"expected one of {sorted(cat_map['aliases'])}"
            )
        else:
            cat_counts[cat_id] += 1

    raw_targets = card.get("target_tag_ids")
    if raw_targets and not isinstance(raw_targets, list):
        errors.append(f"opportunity {oid}: target_tag_ids must be an array")
        target_tag_ids = []
    else:
        target_tag_ids = raw_targets if isinstance(raw_targets, list) else []
    if opportunities_enabled and isinstance(raw_targets, list):
        if (
            not (1 <= len(raw_targets) <= 3)
            or any(not isinstance(tid, str) or not tid.strip() for tid in raw_targets)
            or len(set(raw_targets)) != len(raw_targets)
        ):
            errors.append(
                f"opportunity {oid}: target_tag_ids must be a list of 1-3 unique nonempty strings"
            )
    for tid in target_tag_ids:
        if not isinstance(tid, str) or tid not in vocab_map:
            errors.append(f"opportunity {oid}: unknown tag_id '{tid}'")
    theme_tids = [
        tid for tid in target_tag_ids
        if isinstance(tid, str) and tid in vocab_map and vocab_map[tid].get("axis") == "theme_primary"
    ]
    return oid, cat_id, target_tag_ids, theme_tids


def _validate_opportunity_card_fields(card: dict, oid: str, cat_id: str | None, theme_tids: list,
                                      opportunities_enabled: bool, theme_tracks: dict,
                                      cat_map: dict, matrix_theme_rows: dict, errors: list[str]) -> None:
    if not opportunities_enabled:
        return
    if "merge_fit_conditions" in card:
        raw_mfc = card.get("merge_fit_conditions")
        mfc_name = "merge_fit_conditions"
    elif "merge2_fit_conditions" in card:
        raw_mfc = card.get("merge2_fit_conditions")
        mfc_name = "merge2_fit_conditions"
    else:
        raw_mfc = None
        mfc_name = "merge_fit_conditions"
    if (
        not isinstance(raw_mfc, list)
        or not (2 <= len(raw_mfc) <= 3)
        or any(not isinstance(item, str) or not item.strip() for item in raw_mfc)
    ):
        errors.append(f"opportunity {oid}: {mfc_name} must be a list of 2-3 nonempty strings")
    raw_cec = card.get("counterexamples_and_costs")
    if (
        not isinstance(raw_cec, list)
        or len(raw_cec) < 1
        or any(not isinstance(item, str) or not item.strip() for item in raw_cec)
    ):
        errors.append(f"opportunity {oid}: counterexamples_and_costs must be a nonempty list of nonempty strings")
    raw_mva = card.get("min_validation_actions")
    if (
        not isinstance(raw_mva, list)
        or not (1 <= len(raw_mva) <= 3)
        or any(not isinstance(item, str) or not item.strip() for item in raw_mva)
    ):
        errors.append(f"opportunity {oid}: min_validation_actions must be a list of 1-3 nonempty strings")
    if not theme_tids:
        errors.append(f"opportunity {oid}: target_tag_ids must contain at least one theme_primary tag")
    for tid in theme_tids:
        mrow = matrix_theme_rows.get(tid)
        if mrow is None:
            row_total = 0
        elif mrow.get("total_count") is not None:
            row_total = int(mrow["total_count"])
        else:
            row_total = sum(int((c or {}).get("count", 0)) for c in (mrow.get("cells") or {}).values())
        if row_total < 1:
            errors.append(
                f"机会卡 {oid}：源锚点 '{tid}' 在跨品类报告名单中总命中数 total_count={row_total} < 1"
            )
    if cat_id is None:
        return
    expected_track = cat_map["categories"][cat_id]["source_track"]
    for tid in theme_tids:
        actual_track = theme_tracks.get(tid)
        if actual_track != expected_track:
            errors.append(
                f"opportunity {oid}: theme_primary '{tid}' naming_track {actual_track!r} "
                f"does not match category '{cat_id}' required source_track {expected_track!r}"
            )


def _validate_opportunity_source_refs(card: dict, oid: str, target_tag_ids: list,
                                      opportunities_enabled: bool, roster_by_uid: dict,
                                      corpus_by_uid: dict, errors: list[str]) -> tuple[list, dict, list, object]:
    raw_validation = card.get("new_release_validation")
    if opportunities_enabled and not isinstance(raw_validation, dict):
        errors.append(f"机会卡 {oid}：new_release_validation 须为对象")
    validation = raw_validation if isinstance(raw_validation, dict) else {}
    raw_benchmarks = card.get("benchmark_products")
    if opportunities_enabled and (not isinstance(raw_benchmarks, list) or not raw_benchmarks):
        errors.append(f"机会卡 {oid}：benchmark_products 须为非空数组（至少 1 项）")
    benchmarks = []
    for index, ref in enumerate(raw_benchmarks if isinstance(raw_benchmarks, list) else []):
        if (
            not isinstance(ref, dict)
            or not {"unified_app_id", "subgenre_id"} <= ref.keys()
            or not isinstance(ref.get("unified_app_id"), str)
            or not ref["unified_app_id"].strip()
            or not isinstance(ref.get("subgenre_id"), str)
            or not ref["subgenre_id"].strip()
        ):
            errors.append(f"机会卡 {oid} 品类核对失败：benchmark_products[{index}] 必须是含非空 unified_app_id 和 subgenre_id 的对象")
            continue
        benchmarks.append(ref)
    raw_linked_new = validation.get("linked_new_app_ids")
    if raw_linked_new is not None and not isinstance(raw_linked_new, list):
        errors.append(f"机会卡 {oid}：new_release_validation.linked_new_app_ids 须为数组")
        linked_new = []
    else:
        linked_new = raw_linked_new or []
    for ref in [*benchmarks, *linked_new]:
        uid = ref.get("unified_app_id") if isinstance(ref, dict) else ref
        product = roster_by_uid.get(str(uid))
        if product is None:
            errors.append(f"机会卡 {oid} 品类核对失败：产品 {uid!r} 不在冻结名单中")
            continue
        if opportunities_enabled and product.get("in_report") is not True:
            errors.append(f"机会卡 {oid} 品类核对失败：产品 {uid!r} 不在报告名单（in_report is True）内")
        expected = product["primary_subgenre"]
        subgenre = ref.get("subgenre_id") if isinstance(ref, dict) else validation.get("subgenre_id", expected)
        if subgenre != expected:
            errors.append(f"机会卡 {oid} 品类不符：产品 {uid} 填写 {subgenre}，名单为 {expected}")
        tagged_product = corpus_by_uid.get(str(uid), {})
        if not any(tag.get("tag_id") in target_tag_ids for tag in tagged_product.get("tags", [])):
            errors.append(f"机会卡 {oid} 品类核对失败：产品 {uid} 未命中本卡任何目标标签")
    return benchmarks, validation, linked_new, raw_linked_new


def _validate_opportunity_enabled(card: dict, oid: str, cat_id: str | None, theme_tids: list,
                                  benchmarks: list, validation: dict, linked_new: list, raw_linked_new,
                                  vocab_map: dict, parent_labels: dict, legacy_domain_map: dict,
                                  subgenres: dict, matrix_theme_rows: dict, roster: dict,
                                  roster_by_uid: dict, corpus_by_uid: dict, market_res: dict | None,
                                  scene_pngs: tuple[Path, ...], theme_tracks: dict,
                                  seen_order_carriers: dict, errors: list[str],
                                  require_complete: bool = False) -> None:
    _validate_new_release_fields(oid, validation, linked_new, raw_linked_new, roster, roster_by_uid, errors)
    _validate_benchmark_theme_anchors(oid, benchmarks, theme_tids, roster_by_uid, corpus_by_uid, errors)
    sgm = card.get("supply_gap_metrics")
    if not isinstance(sgm, dict):
        errors.append(f"机会卡 {oid}：supply_gap_metrics 须为对象")
    else:
        _validate_supply_gap_metrics(
            card, oid, sgm, theme_tids, benchmarks, matrix_theme_rows, roster_by_uid,
            corpus_by_uid, subgenres, market_res, errors,
        )
    if cat_id == "direct_reference":
        _validate_direct_reference_card(oid, theme_tids, matrix_theme_rows, errors)
    elif cat_id == "cross_genre_derivative":
        _validate_cross_genre_card(
            card, oid, theme_tids, theme_tracks, sgm, vocab_map, parent_labels,
            legacy_domain_map, roster_by_uid, corpus_by_uid, scene_pngs, errors,
            require_complete=require_complete,
        )
    _validate_order_carrier(card, oid, seen_order_carriers, errors)
    _validate_waist_and_analogies(card, oid, theme_tids, matrix_theme_rows, roster_by_uid, errors)


def _validate_new_release_fields(oid: str, validation: dict, linked_new: list, raw_linked_new,
                                 roster: dict, roster_by_uid: dict, errors: list[str]) -> None:
    nr_note = validation.get("note")
    if not isinstance(nr_note, str) or not nr_note.strip():
        errors.append(f"机会卡 {oid}：new_release_validation.note 须为非空字符串")
    if linked_new:
        _validate_linked_new_window(oid, linked_new, roster, roster_by_uid, errors)
    elif raw_linked_new is None or isinstance(raw_linked_new, list):
        if validation.get("status") != "unvalidated_cross_category_inference":
            errors.append(
                f"机会卡 {oid}：linked_new_app_ids 为空时，new_release_validation.status 须为 "
                f"'unvalidated_cross_category_inference'，got {validation.get('status')!r}"
            )


def _validate_linked_new_window(oid: str, linked_new: list, roster: dict, roster_by_uid: dict,
                                errors: list[str]) -> None:
    nr_win = roster.get("new_release_window")
    win_start = win_end = None
    if (
        isinstance(nr_win, dict)
        and isinstance(nr_win.get("start"), str)
        and isinstance(nr_win.get("end"), str)
    ):
        try:
            win_start = date.fromisoformat(nr_win["start"].strip()[:10])
            win_end = date.fromisoformat(nr_win["end"].strip()[:10])
        except ValueError:
            win_start = win_end = None
    for ref in linked_new:
        uid = ref.get("unified_app_id") if isinstance(ref, dict) else ref
        product = roster_by_uid.get(str(uid))
        if product is None:
            continue
        if product.get("is_new_release") is not True:
            errors.append(
                f"机会卡 {oid}：linked_new_app_ids 产品 {uid!r} 必须为已核验近一年新品（is_new_release=true）"
            )
        launch_raw = product.get("effective_launch_date")
        if (
            win_start is not None
            and win_end is not None
            and isinstance(launch_raw, str)
            and launch_raw.strip()
        ):
            try:
                launch_date = date.fromisoformat(launch_raw.strip()[:10])
            except ValueError:
                errors.append(
                    f"机会卡 {oid}：新品 {uid!r} effective_launch_date {launch_raw!r} 日期格式无效"
                )
            else:
                if not (win_start <= launch_date <= win_end):
                    errors.append(
                        f"机会卡 {oid}：新品 {uid!r} effective_launch_date {launch_raw} 超出新品窗口 [{win_start}, {win_end}]"
                    )


def _validate_benchmark_theme_anchors(oid: str, benchmarks: list, theme_tids: list,
                                      roster_by_uid: dict, corpus_by_uid: dict, errors: list[str]) -> None:
    valid_report_benchmarks = [
        ref for ref in benchmarks
        if (p := roster_by_uid.get(str(ref["unified_app_id"]))) is not None
        and p.get("in_report") is True
    ]
    if not (valid_report_benchmarks and theme_tids):
        return
    if not any(
        tag.get("tag_id") in theme_tids
        for ref in valid_report_benchmarks
        for tag in (corpus_by_uid.get(str(ref["unified_app_id"]), {}).get("tags") or [])
    ):
        errors.append(
            f"机会卡 {oid}：benchmark_products 须至少有 1 款命中本卡 theme_primary 源锚点 {theme_tids}"
        )
    elif not any(
        roster_by_uid[str(ref["unified_app_id"])].get("primary_subgenre") != "merge"
        and any(
            tag.get("tag_id") in theme_tids
            for tag in (corpus_by_uid.get(str(ref["unified_app_id"]), {}).get("tags") or [])
        )
        for ref in valid_report_benchmarks
    ):
        errors.append(
            f"机会卡 {oid}：benchmark_products 须至少有 1 款非合成品类（primary_subgenre != 'merge'）"
            f"报告名单产品命中本卡 theme_primary 源锚点 {theme_tids}"
        )


def _validate_supply_gap_metrics(card: dict, oid: str, sgm: dict, theme_tids: list, benchmarks: list,
                                 matrix_theme_rows: dict, roster_by_uid: dict, corpus_by_uid: dict,
                                 subgenres: dict, market_res: dict | None, errors: list[str]) -> None:
    counts, matched_report = _opportunity_report_counts(
        theme_tids, matrix_theme_rows, roster_by_uid, corpus_by_uid
    )
    actual_merge_cnt = counts.get("merge", 0) if counts else None
    actual_other_cnt = sum(cnt for sg, cnt in counts.items() if sg != "merge") if counts else None
    glued = _opportunity_benchmark_glue(benchmarks, roster_by_uid, corpus_by_uid)
    _validate_supply_gap_claims(card, oid, sgm, counts, glued, subgenres, errors)
    actual_other_rev = _supply_gap_other_revenue(theme_tids, matrix_theme_rows, matched_report, market_res)
    _validate_supply_gap_counts(oid, sgm, actual_merge_cnt, actual_other_cnt, actual_other_rev, errors)
    _validate_supply_gap_metric_refs(oid, sgm, market_res, errors)


def _validate_supply_gap_claims(card: dict, oid: str, sgm: dict, counts: dict | None, glued,
                                subgenres: dict, errors: list[str]) -> None:
    for field, value in (("summary_line", card.get("summary_line")),
                         ("supply_gap_metrics.benchmark_summary", sgm.get("benchmark_summary"))):
        if not isinstance(value, str):
            continue
        for genres, actual, expected in _opportunity_count_claims(value, subgenres, counts):
            if actual != expected:
                errors.append(
                    f"机会卡 {oid}：{field} 的{genres}报告名单手写值 {actual} 款与重算值 {expected} 款不符"
                )
        if glued and (match := glued.search(value)):
            errors.append(f"机会卡 {oid}：{field} 包装名与产品名粘连「{match[0]}」")


def _supply_gap_other_revenue(theme_tids: list, matrix_theme_rows: dict, matched_report: list,
                              market_res: dict | None) -> Decimal | None:
    actual_other_rev: Decimal | None = None
    if len(theme_tids) == 1:
        mrow = matrix_theme_rows.get(theme_tids[0])
        if mrow is not None:
            mcells = mrow.get("cells") or {}
            actual_other_rev = sum(
                (Decimal(str(0 if (cell or {}).get("revenue_6m_usd") is None else (cell or {}).get("revenue_6m_usd")))
                 for sg, cell in mcells.items() if sg != "merge"),
                Decimal("0"),
            )
    elif len(theme_tids) > 1 and market_res is not None:
        sgm_midx = MarketIndex(market_res)
        rev_total = Decimal("0")
        for rp in matched_report:
            if rp.get("primary_subgenre") != "merge":
                _, rv = sgm_midx.total_tok("product", rp["entity_id"], "revenue")
                if rv is not None:
                    rev_total += Decimal(str(rv))
        actual_other_rev = rev_total
    return actual_other_rev


def _validate_supply_gap_counts(oid: str, sgm: dict, actual_merge_cnt, actual_other_cnt,
                                actual_other_rev: Decimal | None, errors: list[str]) -> None:
    if "merge_count" in sgm and actual_merge_cnt is not None:
        mc_val = sgm["merge_count"]
        if type(mc_val) is not int or mc_val != actual_merge_cnt:
            errors.append(
                f"机会卡 {oid}：supply_gap_metrics.merge_count={mc_val!r} 与重算值 {actual_merge_cnt} 不符"
            )
    if "other_count" in sgm and actual_other_cnt is not None:
        oc_val = sgm["other_count"]
        if type(oc_val) is not int or oc_val != actual_other_cnt:
            errors.append(
                f"机会卡 {oid}：supply_gap_metrics.other_count={oc_val!r} 与重算值 {actual_other_cnt} 不符"
            )
    if "other_revenue_6m_usd" in sgm and actual_other_rev is not None:
        or_val = sgm["other_revenue_6m_usd"]
        rev_ok = False
        if not isinstance(or_val, bool) and isinstance(or_val, (int, float, Decimal)):
            try:
                dec_val = Decimal(str(or_val))
                rev_ok = dec_val.is_finite() and abs(dec_val - actual_other_rev) <= Decimal("0.01")
            except InvalidOperation:
                rev_ok = False
        if not rev_ok:
            errors.append(
                f"机会卡 {oid}：supply_gap_metrics.other_revenue_6m_usd={or_val!r} "
                f"与重算值 {actual_other_rev} 偏差超过 0.01"
            )


def _validate_supply_gap_metric_refs(oid: str, sgm: dict, market_res: dict | None, errors: list[str]) -> None:
    mrefs = sgm.get("metric_refs")
    if not mrefs:
        return
    if not isinstance(mrefs, list):
        errors.append(f"机会卡 {oid}：supply_gap_metrics.metric_refs 须为数组")
        return
    for mr_idx, mr in enumerate(mrefs):
        if not isinstance(mr, dict):
            errors.append(f"机会卡 {oid}：metric_refs[{mr_idx}] 须为对象")
            continue
        jp = mr.get("json_pointer")
        if not isinstance(jp, str) or not jp.startswith("/") or not jp.strip("/"):
            errors.append(
                f"机会卡 {oid}：metric_refs[{mr_idx}].json_pointer 须为 '/' 开头的非空字符串"
            )
            continue
        match = mr.get("match")
        if match is not None and not isinstance(match, dict):
            errors.append(f"机会卡 {oid}：metric_refs[{mr_idx}].match 须为对象")
            continue
        if market_res is not None and isinstance(match, dict) and "entity_id" in match:
            pool_key = jp.lstrip("/").split("/", 1)[0]
            pool = market_res.get(pool_key)
            if not isinstance(pool, list) or not any(
                isinstance(rec, dict) and all(rec.get(k) == v for k, v in match.items())
                for rec in pool
            ):
                errors.append(
                    f"机会卡 {oid}：metric_refs[{mr_idx}] 在 market_result.{pool_key} "
                    f"中找不到匹配 match={match!r} 的记录"
                )


def _validate_direct_reference_card(oid: str, theme_tids: list, matrix_theme_rows: dict,
                                    errors: list[str]) -> None:
    for tid in theme_tids:
        mrow = matrix_theme_rows.get(tid)
        if mrow is None:
            errors.append(f"机会卡 {oid}（direct_reference）：源锚点 '{tid}' 未出现在 supply_matrix.theme_rows 中")
            continue
        cells = mrow.get("cells") or {}
        merge_cnt = int((cells.get("merge") or {}).get("count", 0))
        other_cnt = sum(int((cell or {}).get("count", 0)) for sg, cell in cells.items() if sg != "merge")
        sig_code = mrow.get("signal_code")
        if other_cnt < 1 or merge_cnt > 1 or sig_code in {"crowded", "merge_regular", "merge_proven"}:
            errors.append(
                f"机会卡 {oid}（direct_reference）供给校验失败：源锚点 '{tid}' "
                f"merge_count={merge_cnt}, other_cnt={other_cnt}, signal_code={sig_code!r}"
            )


def _validate_cross_genre_card(card: dict, oid: str, theme_tids: list, theme_tracks: dict, sgm,
                               vocab_map: dict, parent_labels: dict, legacy_domain_map: dict,
                               roster_by_uid: dict, corpus_by_uid: dict, scene_pngs: tuple[Path, ...],
                               errors: list[str], require_complete: bool = False) -> None:
    try:
        _validate_opportunity_sections(
            card, {tid for tid in theme_tids if theme_tracks.get(tid) == "object_operation"},
            sgm.get("metric_refs") if isinstance(sgm, dict) else None,
            roster_by_uid, corpus_by_uid, scene_pngs,
            oid=oid, require_complete=require_complete,
        )
    except ValueError as exc:
        errors.append(str(exc))
    raw_title = card.get("title")
    title_str = raw_title.strip() if isinstance(raw_title, str) else ""
    if len(re.sub(r"\s+", "", title_str)) < 4 or "×" in title_str:
        errors.append(
            f"机会卡 {oid}（cross_genre_derivative）标题 {title_str!r} 须去空白不少于 4 字且不含 '×'"
        )
    _validate_cross_genre_title(oid, title_str, theme_tids, vocab_map, parent_labels, legacy_domain_map, errors)
    dms = card.get("derived_merge_space")
    if not isinstance(dms, str) or not dms.strip():
        errors.append(f"机会卡 {oid}（cross_genre_derivative）缺少非空字符串 derived_merge_space")


def _validate_cross_genre_title(oid: str, title_str: str, theme_tids: list, vocab_map: dict,
                                parent_labels: dict, legacy_domain_map: dict, errors: list[str]) -> None:
    norm_title = _norm_opp_text(title_str)
    for tid in theme_tids:
        t_entry = vocab_map[tid]
        lbl = str(t_entry.get("label_zh") or "").strip()
        pd_raw = t_entry.get("parent_domain")
        pd_norm = legacy_domain_map.get(pd_raw, pd_raw) if isinstance(pd_raw, str) else pd_raw
        pl_candidates = {parent_labels.get(pd_raw), parent_labels.get(pd_norm)} - {None, ""}
        copied = {_norm_opp_text(lbl)} | {_norm_opp_text(f"{pl} › {lbl}") for pl in pl_candidates}
        if norm_title and norm_title in copied:
            errors.append(
                f"机会卡 {oid}（cross_genre_derivative）标题 {title_str!r} 禁止原样照搬操作标签名 '{lbl}'"
            )


def _validate_order_carrier(card: dict, oid: str, seen_order_carriers: dict, errors: list[str]) -> None:
    oc = card.get("order_carrier")
    if not isinstance(oc, str) or not oc.strip():
        errors.append(f"机会卡 {oid} 缺少非空字符串 order_carrier")
        return
    carrier = "".join(char for char in oc if not char.isspace() and not category(char).startswith("P"))
    if carrier in seen_order_carriers:
        errors.append(f"机会卡 {seen_order_carriers[carrier]} 与 {oid} 的 order_carrier 撞车")
    else:
        seen_order_carriers[carrier] = oid


def _validate_waist_and_analogies(card: dict, oid: str, theme_tids: list, matrix_theme_rows: dict,
                                  roster_by_uid: dict, errors: list[str]) -> None:
    waist_uids = {
        str(product["unified_app_id"])
        for tid in theme_tids if tid in matrix_theme_rows
        for product in matrix_theme_rows[tid]["cells"].get("merge", {}).get("waist_products", [])
    }
    _validate_waist_counterexamples(card, oid, waist_uids, roster_by_uid, errors)
    _validate_analogy_counterexamples(card, oid, waist_uids, errors)
    _validate_audience_fit(card, oid, errors)


def _validate_waist_counterexamples(card: dict, oid: str, waist_uids: set[str], roster_by_uid: dict,
                                    errors: list[str]) -> None:
    waist_field = f"机会卡 {oid} 的 merge_waist_counterexamples"
    ce_list = card.get("merge_waist_counterexamples")
    if not isinstance(ce_list, list):
        errors.append(f"{waist_field} 须为数组")
    elif not ce_list:
        empty_note = card.get("merge_waist_counterexamples_note")
        if waist_uids:
            errors.append(f"{waist_field} 须至少引用一个目标行的名单外合成产品")
        elif not isinstance(empty_note, str) or not empty_note.strip():
            errors.append(f"{waist_field} 为空时须填写非空 merge_waist_counterexamples_note")
    else:
        for ce_idx, ce in enumerate(ce_list):
            ref_field = f"{waist_field}[{ce_idx}]"
            if not isinstance(ce, dict):
                errors.append(f"{ref_field} 须为对象")
                continue
            ce_note = ce.get("note")
            if not isinstance(ce_note, str) or not ce_note.strip():
                errors.append(f"{ref_field}.note 须为非空字符串")
            raw_ce_uid = ce.get("unified_app_id")
            if not isinstance(raw_ce_uid, str) or not raw_ce_uid.strip():
                errors.append(f"{ref_field}.unified_app_id 须为非空字符串")
                continue
            ce_uid = raw_ce_uid.strip()
            ce_prod = roster_by_uid.get(ce_uid)
            if ce_prod is None:
                errors.append(f"{ref_field} 产品 {ce_uid!r} 不在名册中")
            elif ce_prod.get("primary_subgenre") != "merge":
                errors.append(f"{ref_field} 产品 {ce_uid!r} 的 primary_subgenre 须为 'merge'")
            elif ce_uid not in waist_uids:
                errors.append(f"{ref_field} 产品 {ce_uid!r} 不在目标行 merge.waist_products")


def _validate_analogy_counterexamples(card: dict, oid: str, waist_uids: set[str], errors: list[str]) -> None:
    analogy_field = f"机会卡 {oid} 的 analogy_counterexamples"
    analogies = card.get("analogy_counterexamples", [])
    if not isinstance(analogies, list):
        errors.append(f"{analogy_field} 须为数组")
    else:
        for idx, ref in enumerate(analogies):
            ref_field = f"{analogy_field}[{idx}]"
            if not isinstance(ref, dict) or not all(
                isinstance(ref.get(key), str) and ref[key].strip()
                for key in ("unified_app_id", "borrowable_point", "difference")
            ):
                errors.append(f"{ref_field} 须填写非空 unified_app_id、borrowable_point 和 difference")
            elif ref["unified_app_id"].strip() in waist_uids:
                errors.append(f"{ref_field}.unified_app_id 不得出现在目标行 merge.waist_products")


def _validate_audience_fit(card: dict, oid: str, errors: list[str]) -> None:
    afq = card.get("audience_fit_questions")
    valid_afq = (
        (isinstance(afq, str) and bool(afq.strip()))
        or (isinstance(afq, list) and bool(afq) and all(isinstance(q, str) and bool(q.strip()) for q in afq))
    )
    if not valid_afq:
        errors.append(f"机会卡 {oid} 的 audience_fit_questions 须为非空字符串或全部非空字符串的非空列表")


def _validate_opportunity_angles(card: dict, oid: str, vocab_map: dict, axes_by_label: dict,
                                 opportunities_enabled: bool, roster_by_uid: dict, subgenres: dict,
                                 errors: list[str]) -> None:
    recommended = card.get("recommended_presentation")
    invalid_recommendation = recommended is not None and not isinstance(recommended, str)
    if isinstance(recommended, str) and (rec_val := recommended.strip()):
        if rec_val in vocab_map:
            invalid_recommendation = vocab_map[rec_val]["axis"] != "presentation"
        else:
            invalid_recommendation = (
                (rec_val in axes_by_label and "presentation" not in axes_by_label[rec_val])
                or re.fullmatch(r"[a-z][a-z0-9_]*", rec_val) is not None
            )
    if invalid_recommendation:
        errors.append(f"机会卡 {oid} 的 recommended_presentation 必须为呈现轴词条或字符串说明")
    angles = card.get("research_angles")
    invalid_angles = (
        not isinstance(angles, list)
        or not 3 <= len(angles) <= 5
        or any(not isinstance(angle, str) or not angle.strip() for angle in angles)
    )
    if (opportunities_enabled and invalid_angles) or (
        not opportunities_enabled and angles not in (None, []) and invalid_angles
    ):
        errors.append(
            f"机会卡 {oid} 的 research_angles 须填写 3–5 条非空字符串"
            if opportunities_enabled
            else f"机会卡 {oid} 的 research_angles 须留空或填写 3–5 条非空字符串"
        )
    else:
        _warn_opportunity_categories(card, roster_by_uid, subgenres)


def _validate_opportunity_films(card: dict, oid: str, opportunities_enabled: bool, film_ids: set,
                                errors: list[str]) -> None:
    raw_lfids = card.get("linked_film_ids")
    if opportunities_enabled:
        if (
            not isinstance(raw_lfids, list)
            or not (1 <= len(raw_lfids) <= 2)
            or any(not isinstance(fid, str) or not fid.strip() for fid in raw_lfids)
            or len(set(raw_lfids)) != len(raw_lfids)
        ):
            errors.append(
                f"opportunity {oid}: linked_film_ids must be a list of 1-2 unique nonempty strings"
            )
    if isinstance(raw_lfids, list):
        for fid in raw_lfids:
            if fid not in film_ids:
                errors.append(f"opportunity {oid}: linked_film_id '{fid}' not found in film_refs.json")
    elif not opportunities_enabled and raw_lfids is not None:
        errors.append(f"opportunity {oid}: linked_film_ids must be an array")
