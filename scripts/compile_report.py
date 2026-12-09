"""Stage 4 compiler: validates cross-stage JSONs, compiles 7-section dashboard template,
runs desensitization scans and packs _bundle.zip. Pure Python standard library.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from copy import deepcopy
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
import zipfile

sys.dont_write_bytecode = True

SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import ident, months, read, write

GAMEPLAY_MARKET_SCOPE = "玩法大盘为合成、三消、模拟经营三类之和。混变益智取产品模型与益智品类的交集，单列展示，不计入该合计。"

APPROVED_INLINE_JS = """document.documentElement.classList.add('js-enabled');
(function(){
  const byId = id => document.getElementById(id);
  const cards = document.querySelectorAll('.product-card[data-tags], .new-app-card[data-tags]');
  const buttons = document.querySelectorAll('.js-tag-filter');
  const results = byId('js-filter-results');
  const status = byId('js-filter-status');
  const hitsOnly = byId('js-filter-only');
  const panels = document.querySelectorAll('.tab-panel');
  const charts = document.querySelectorAll('#sec-subgenres .chart-box');

  function updateVisibility(){
    const hide = hitsOnly.checked;
    if(hide) byId('tab-radio-all').checked = true;
    for(const card of cards){
      card.classList.toggle('is-filter-hidden', hide && !card.classList.contains('is-filtered-hit'));
    }
    for(const panel of panels){
      panel.classList.toggle('is-filter-hidden', hide && !panel.querySelector('.is-filtered-hit'));
    }
    for(const chart of charts) chart.classList.toggle('is-filter-hidden', hide);
  }

  function applyTagFilter(tagId){
    const matches = new Map();
    for(const card of cards){
      const hit = Boolean(tagId) && card.dataset.tags.split(',').includes(tagId);
      card.classList.toggle('is-filtered-hit', hit);
      if(hit && (!matches.has(card.dataset.uid) || card.classList.contains('product-card'))){
        matches.set(card.dataset.uid, card);
      }
    }
    for(const button of buttons){
      const active = button.dataset.tagId === tagId;
      button.classList.toggle('is-active', active);
      button.setAttribute('aria-pressed', String(active));
    }
    const groups = new Map();
    for(const card of matches.values()){
      const {subgenre, appName, revLabel} = card.dataset;
      if(!groups.has(subgenre)){
        const group = document.createElement('div');
        group.className = 'filter-chip-group';
        const heading = document.createElement('strong');
        heading.textContent = document.querySelector('.tab-bar label[for="tab-radio-' + subgenre + '"]').textContent;
        group.appendChild(heading);
        groups.set(subgenre, group);
      }
      const chip = document.createElement('a');
      chip.className = 'filter-chip';
      chip.href = '#' + card.id;
      chip.textContent = appName + ' · ' + revLabel;
      groups.get(subgenre).appendChild(chip);
    }
    results.replaceChildren(...groups.values());
    status.textContent = tagId ? '已按标签筛选命中 ' + matches.size + ' 款产品' : '全部产品可见';
    hitsOnly.disabled = !tagId;
    updateVisibility();
  }

  for(const button of buttons){
    button.addEventListener('click', () => applyTagFilter(button.dataset.tagId));
  }
  byId('js-filter-clear').addEventListener('click', () => {
    hitsOnly.checked = false;
    applyTagFilter('');
  });
  hitsOnly.addEventListener('change', updateVisibility);

  const setCell = (row, open) => {
    if(!row) return;
    row.classList.toggle('is-open', open);
    const t = document.querySelector('.cell-drill[href="#' + row.id + '"]');
    if(t) t.setAttribute('aria-expanded', String(open));
  };
  for(const t of document.querySelectorAll('.cell-drill')){
    t.setAttribute('aria-expanded', 'false');
    t.addEventListener('click', e => { e.preventDefault(); const r = byId(t.hash.slice(1)); setCell(r, !r?.classList.contains('is-open')); });
  }
  for(const c of document.querySelectorAll('.cd-close')){
    c.addEventListener('click', e => {
      e.preventDefault();
      const row = c.closest('tr');
      setCell(row, false);
      if(row) document.querySelector('.cell-drill[href="#' + row.id + '"]')?.focus();
    });
  }
  function revealAnchor(hash){
    if(hash.startsWith('#src-')){
      const sources = byId('sources-fold');
      if(sources) sources.open = true;
    } else if(hash.startsWith('#prod-') || hash.startsWith('#new-')){
      const target = byId(hash.slice(1));
      if(hitsOnly.checked && target?.classList.contains('is-filter-hidden')){
        hitsOnly.checked = false;
        updateVisibility();
      }
      const panel = target?.closest('.tab-panel');
      if(panel) byId('tab-radio-' + panel.id.slice(6)).checked = true;
    } else if(hash.startsWith('#cd-')){
      setCell(byId(hash.slice(1)), true);
    }
  }
  document.addEventListener('click', event => {
    const link = event.target.closest('a[href^="#"]');
    if(link && !event.defaultPrevented && event.button === 0 && !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey){
      revealAnchor(link.hash);
    }
  });
  window.addEventListener('hashchange', () => revealAnchor(location.hash));
  revealAnchor(location.hash);
  var headers = document.querySelectorAll('table.sortable-table th[data-sort-col]');
  for(var h=0;h<headers.length;h++){
    headers[h].addEventListener('click', function(){
      var col = parseInt(this.getAttribute('data-sort-col'), 10);
      var asc = this.getAttribute('data-sort-dir') !== 'asc';
      this.setAttribute('data-sort-dir', asc ? 'asc' : 'desc');
      var tbody = this.closest('table').querySelector('tbody');
      if(!tbody){ return; }
      var rows = Array.prototype.slice.call(tbody.querySelectorAll('tr'));
      rows.sort(function(a, b){
        var ac = a.children[col], bc = b.children[col];
        var av = ac ? (ac.getAttribute('data-sort-val') || ac.textContent || '') : '';
        var bv = bc ? (bc.getAttribute('data-sort-val') || bc.textContent || '') : '';
        var an = parseFloat(av), bn = parseFloat(bv);
        if(!isNaN(an) && !isNaN(bn)){ return asc ? (an - bn) : (bn - an); }
        return asc ? av.localeCompare(bv) : bv.localeCompare(av);
      });
      for(var r=0;r<rows.length;r++){ tbody.appendChild(rows[r]); }
    });
  }
  var expBtn = document.getElementById('js-expand-all');
  if(expBtn){
    expBtn.addEventListener('click', function(){
      var all = document.querySelectorAll('main details');
      for(var d=0;d<all.length;d++){ all[d].open = true; }
    });
  }
  var colBtn = document.getElementById('js-collapse-all');
  if(colBtn){
    colBtn.addEventListener('click', function(){
      var all = document.querySelectorAll('main details');
      for(var d=0;d<all.length;d++){ all[d].open = false; }
    });
  }
})();"""


def load_configs():
    cfg_dir = SKILL_ROOT / "configs"
    return (
        read(cfg_dir / "workspace.json"),
        read(cfg_dir / "subgenres.json"),
        read(cfg_dir / "tag_blacklist.json"),
    )


def esc(value) -> str:
    """HTML escape AND shield literal '[[' / 'url(' in user content from html_delivery token checks."""
    text = escape(str(value if value is not None else ""), quote=True)
    text = text.replace("[[", "&#91;&#91;")
    text = re.sub(r"(?i)\burl\s*\(", "url&#40;", text)
    return text


def clean_item_name(text: str, max_len: int) -> str:
    """Shorten a display name while keeping Latin-script words intact."""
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
    for word in re.finditer(r"[A-Za-zÀ-ÖØ-öø-ÿ0-9]+(?:['’.-][A-Za-zÀ-ÖØ-öø-ÿ0-9]+)*", text):
        if word.start() < end < word.end():
            end = word.start()
            break
        if word.start() >= end:
            break
    return text[:end].rstrip() + "…"


def strip_internal_keys(obj, prefix: str = "_internal"):
    if isinstance(obj, dict):
        return {k: strip_internal_keys(v, prefix) for k, v in obj.items() if not str(k).startswith(prefix)}
    if isinstance(obj, list):
        return [strip_internal_keys(v, prefix) for v in obj]
    return obj


def scan_forbidden_patterns(text: str, patterns: list[str]) -> list[dict]:
    hits = []
    lower = text.lower()
    for pat in patterns:
        p_low = pat.lower()
        idx = lower.find(p_low)
        if idx != -1:
            snippet = text[max(0, idx - 24) : min(len(text), idx + len(pat) + 24)].replace("\n", " ")
            hits.append({"pattern": pat, "snippet": snippet})
    return hits


class AnchorChecker(HTMLParser):
    def __init__(self, html_text: str):
        super().__init__()
        self.ids, self.hrefs = set(), []
        self.dup_ids = []
        self.feed(html_text)
        self.close()

    def handle_starttag(self, tag, attrs):
        d = dict(attrs)
        if d.get("id"):
            if d["id"] in self.ids:
                self.dup_ids.append(d["id"])
            self.ids.add(d["id"])
        if tag == "a" and (d.get("href") or "").startswith("#"):
            self.hrefs.append(d["href"][1:])


def sanitize_source_record(src: dict, workspace_cfg: dict) -> dict:
    pol = workspace_cfg["sanitization_policy"]
    prov_map = pol["provider_display_map"]
    strip_fields = set(pol["strip_source_card_fields"])
    strip_params = set(pol["strip_param_keys"])

    clean = strip_internal_keys(deepcopy(src), pol.get("strip_json_keys_prefixed_with", "_internal"))
    for k in strip_fields:
        clean.pop(k, None)
    raw_provider = str(clean.get("provider") or "公开网页资料")
    clean["provider"] = prov_map.get(raw_provider, raw_provider)
    if isinstance(clean.get("params"), dict):
        clean["params"] = {k: v for k, v in clean["params"].items() if k not in strip_params}
    if "raw_file" in clean and isinstance(clean["raw_file"], str):
        rf = clean["raw_file"].replace("\\", "/")
        if "research/" in rf:
            rf = "research/" + rf.split("research/", 1)[1]
        elif rf.startswith("/") or re.match(r"^[A-Za-z]:/", rf):
            rf = Path(rf).name
        clean["raw_file"] = rf
    return clean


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


GAP_LEVELS = ("L1", "L2", "L3")
L2_PRESENTATION_CLAIMS = {"呈现占比", "代表作", "建议呈现"}
_GAP_NOTE_PLACEHOLDER_RE = re.compile(r"同上|如上|同前|见上|\b(?:same\s+as\s+above|ditto)\b", re.IGNORECASE)


def _valid_gap_supplement_text(value) -> tuple[bool, str | None]:
    if not isinstance(value, str) or not value.strip():
        return False, "须为非空字符串"
    cleaned = value.strip()
    if len(cleaned) < 4:
        return False, f"长度 {len(cleaned)} < 4"
    placeholder = _GAP_NOTE_PLACEHOLDER_RE.search(cleaned)
    if placeholder:
        return False, f"含占位词 {placeholder[0]!r}"
    return True, None


def _read_gap_entries(path):
    data = read(path)
    gaps = data.get("gaps") if isinstance(data, dict) else data
    if not isinstance(gaps, list):
        raise ValueError("缺项登记须包含缺项数组。")
    return gaps


def _validate_gap_entries(gaps):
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
        for opt_field in _GAP_FALLBACK_FIELDS:
            val = gap.get(opt_field)
            if val in (None, "", []):
                continue
            text = val if isinstance(val, str) else json.dumps(val, ensure_ascii=False)
            placeholder = _GAP_NOTE_PLACEHOLDER_RE.search(text)
            if placeholder:
                raise ValueError(f"{entry}的 {opt_field} 含占位词 {placeholder[0]!r}。")
        for sup_field in ("supplement_source", "supplement_result"):
            if gap.get(sup_field) is not None:
                ok, reason = _valid_gap_supplement_text(gap.get(sup_field))
                if not ok:
                    raise ValueError(f"{entry}的 {sup_field} 无效：{reason}。")
        if lvl == "L3" and any(k in gap for k in ("unified_app_id", "supplement_source", "supplement_result")):
            uid = gap.get("unified_app_id")
            if not isinstance(uid, str) or not uid.strip():
                raise ValueError(f"{entry}（L3 补证）须填写非空字符串 unified_app_id。")
            for sup_field in ("supplement_source", "supplement_result"):
                ok, reason = _valid_gap_supplement_text(gap.get(sup_field))
                if not ok:
                    raise ValueError(f"{entry}（L3 补证）的 {sup_field} 无效：{reason}。")


def _load_gap_register(data_dir):
    path = data_dir / "gap_register.json"
    if not path.is_file():
        return []
    gaps = _read_gap_entries(path)
    _validate_gap_entries(gaps)
    return gaps


def _open_gaps(gaps, level):
    _validate_gap_entries(gaps)
    for gap in gaps:
        status = gap["status"].strip().lower()
        if gap["impact_level"] != level or status in {"closed", "resolved", "已关闭", "已解决"}:
            continue
        if status == "superseded":
            reasons = (gap.get(key) for key in ("superseded_by", "resolution", "reason"))
            if any(value.strip() if isinstance(value, str) else value for value in reasons):
                continue
        yield gap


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


_HEX_UID_RE = re.compile(r"(?<![\w-])([0-9a-f]{24})(?![\w-])", re.IGNORECASE)
_GAP_FALLBACK_FIELDS = frozenset({
    "missing_evidence",
    "affected_tables",
    "affected_claim_types",
    "allowed_release_scope",
    "release_condition",
})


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
    status_norm = str(gap.get("status") or "").strip().lower()
    is_closed = status_norm in {"closed", "resolved", "已关闭", "已解决"}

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


def _opportunity_placeholder(preset_cfg, blocked_l2):
    condition_labels = {
        "all_subgenres_zero_missing_months": "四品类月序列零缺月",
        "blind_qc_passed": "盲态重测达标",
        "no_unresolved_low_confidence": "低置信项全部裁决",
        "every_card_has_evidence": "每张机会卡均有证据",
    }
    conditions = preset_cfg.get("opportunity_enable_conditions") or {}
    threshold = "、".join(label for key, label in condition_labels.items() if conditions.get(key, True))
    reason = "L2 缺项未关闭，机会卡与矩阵信号已停用。" if blocked_l2 else "机会卡待启用。"
    return (
        f'<div class="scope-box"><h3>{reason}</h3><dl>'
        '<dt>判据</dt><dd>合成池无命中，其他品类至少 2 款且近 6 个月净收入合计至少 2,000 万美元，'
        '或有至少 1 款已验证高增新品。另核对画风差异、玩法融合及新品验证结果。</dd>'
        '<dt>所需数据</dt><dd>四品类月序列、受控打标结果与逐卡证据。</dd>'
        f'<dt>启用阈值</dt><dd>{esc(threshold)}须同时满足。</dd>'
        '</dl></div>'
    )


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
            category = rf'(?:{re.escape(sg["display_name"])}|{re.escape(sg_id)})'
            adjacent = rf'{app}[ \t（(:：]*?(?:属于|属|为|是)?[ \t]*{category}|{category}[ \t：:《「（(]*{app}'
            if re.search(adjacent, text, re.IGNORECASE):
                print(f'警告：机会卡 {card["opp_id"]} 的「{name}」与「{sg["display_name"]}」相邻，请核对品类。',
                      file=sys.stderr)


VALID_NAMING_TRACKS = {"venue_loop", "object_operation"}
_FACT_PREFIX_BLOCK_RE = re.compile(r"^\s*【主盲核对实值：[^】]*】\s*")
FACT_PREFIX_AXES = (
    ("theme_match", "主题材", "primary_theme", "blind_theme"),
    ("presentation_match", "呈现", "primary_presentation", "blind_presentation"),
    ("fusion_match", "融合", "primary_fusion", "blind_fusion"),
    ("narrative_intensity_match", "叙事强度", "primary_narrative_intensity", "blind_narrative_intensity"),
    ("narrative_match", "叙事类型", "primary_narrative_motif", "blind_narrative_motif"),
    ("visual_unit_match", "判定单元", "primary_visual_unit", "blind_visual_unit"),
)


def _comp_value_label(val, vocab_map: dict) -> str:
    if val in (None, ""):
        return "无"
    key = str(val)
    if key in vocab_map:
        return str(vocab_map[key].get("label_zh") or key)
    return key


def _adjudication_fact_prefix(comp: dict | None, vocab_map: dict) -> str:
    if not isinstance(comp, dict):
        return ""
    parts = []
    for match_key, axis_label, primary_key, blind_key in FACT_PREFIX_AXES:
        if comp.get(match_key) is False:
            p_label = _comp_value_label(comp.get(primary_key), vocab_map)
            b_label = _comp_value_label(comp.get(blind_key), vocab_map)
            parts.append(f"{axis_label} 主判「{p_label}」／盲测「{b_label}」")
    if not parts:
        return ""
    return "【主盲核对实值：" + "；".join(parts) + "】"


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
        str(s["tag_id"]): s.get("naming_track")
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
        track = seed_tracks[tid] if raw in (None, "") and tid in seed_tracks else raw
        if raw not in (None, "") and tid in seed_tracks and raw != seed_tracks[tid]:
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


def _cross_genre_annotations(subgenres: dict) -> list[dict]:
    return [
        {**record, "apply_to_subgenres": frozenset(record.get("apply_to_subgenres", [sg_id]))}
        for sg_id, cfg in subgenres.items()
        for record in cfg.get("cross_genre_fusion_annotations", [])
    ]


def _fusion_tag_ids(tagged: dict):
    return (tag["tag_id"] for tag in _dedup_product_tags(tagged.get("tags"))
            if tag.get("slot") == "fusion_secondary")


def _matches_cross_genre_anchor(product: dict, annotation: dict) -> bool:
    uid = str(product.get("unified_app_id") or "")
    ios_ids = {str(ios_id) for ios_id in (product.get("ios_app_ids") or [])}
    return any(
        (uid and uid == anchor.get("unified_app_id"))
        or (anchor.get("ios_app_id") and str(anchor["ios_app_id"]) in ios_ids)
        for anchor in annotation.get("anchor_products", [])
    )


def _cross_genre_badge(tid: str, label: str) -> str:
    return f'<span class="badge badge-warn" data-cross-genre-fusion="{esc(tid)}">{esc(label)}</span>'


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
    reviewed = product.get("screenshots_reviewed") or []
    roster_files = roster_product.get("screenshot_files") or []
    for entry in (*reviewed, *roster_files, *pngs):
        name = Path(str(entry)).name
        if uid in name and (match := re.search(r"_(\d{2})(?:\.[A-Za-z0-9]+)?$", name)):
            indexes.add(match[1])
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


def _load_scene_rows(path: Path, matrix: dict, roster: dict, corpus: dict, pngs: tuple[Path, ...]) -> dict:
    if not path.exists():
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
                                   oid: str | None = None) -> None:
    groups = {key: card.get(key) for key in ("mechanism_evidence", "scene_tags")}
    if all(items is None for items in groups.values()):
        return
    field = f"机会卡 {oid or card.get('opp_id') or 'unknown'}"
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


def _scene_metric_attr(item: dict) -> str:
    return f' data-metric-ref="{esc(item["metric_ref"])}"' if "metric_ref" in item else ""


def _render_scene_fields(item: dict) -> str:
    level = _scene_level(item["evidence_level"])
    cls = ("observed", "hypothesis", "open")[SCENE_LEVELS.index(level)]
    fields = "".join(
        f'<div class="st-row"><span class="st-key">{esc(label)}</span>'
        f'<span data-scene-field="{esc(label)}">{esc(item[key].strip())}</span></div>'
        for key, label in SCENE_TEXT_FIELDS.items()
    )
    return (f'{fields}<div class="st-row"><span class="st-key">证据档次</span>'
            f'<span class="st-level-{cls}" data-scene-field="证据档次">{esc(level)}</span></div>')


def _render_scene_source(item: dict, roster: dict) -> str:
    if _scene_level(item["evidence_level"]) != "已观察事实":
        return ""
    name = roster[item["unified_app_id"]]["app_name"]
    return f'<small class="st-src">{esc(item["source"])} · {esc(name)}</small>'


def _render_scene_preview(tid: str, items: list[dict], roster: dict) -> str:
    opening = '<div data-scene-preview><details>'
    if not items:
        return (f'{opening}<summary>场景标签（待生成）</summary>'
                '<p class="muted">本行场景标签尚未生成。</p></details></div>')
    body = []
    for item in items:
        source_attrs = ""
        if _scene_level(item["evidence_level"]) == "已观察事实":
            source_attrs = "".join(f' data-{key.replace("_", "-")}="{esc(item[key])}"' for key in SCENE_SOURCE_ATTRS)
        body.append(f'<li data-scene-tag="{esc(tid)}"{source_attrs}{_scene_metric_attr(item)}>'
                    f'{_render_scene_fields(item)}{_render_scene_source(item, roster)}</li>')
    return (f'{opening}<summary>场景标签（{len(items)} 条）</summary>'
            f'<ul class="scene-tag-list">{"".join(body)}</ul></details></div>')


def _render_opportunity_sections(card: dict, roster: dict) -> str:
    if card.get("mechanism_evidence") is None:
        return ""
    parts = []
    for key, heading, list_cls, item_cls in (
        ("mechanism_evidence", "跨品类机制证据", "opp-mech-list", "opp-mech-item"),
        ("scene_tags", "衍生场景标签", "opp-scene-list", "opp-scene-tag-item"),
    ):
        body = []
        for item in card[key]:
            content = (_render_scene_fields(item) if key == "scene_tags" else
                       f'{esc(item["statement"].strip())}（{esc(_scene_level(item["evidence_level"]))}）')
            body.append(f'<li class="{item_cls}" data-opportunity-candidate '
                        f'data-source-tag-id="{esc(item["source_tag_id"])}"{_scene_metric_attr(item)}>'
                        f'{content}{_render_scene_source(item, roster)}</li>')
        parts.append(f'<div><h4>{heading}</h4><ul class="{list_cls}">{"".join(body)}</ul></div>')
    return f'<div class="opp-two-part">{"".join(parts)}</div>'


def validate_stage3_inputs(roster: dict, corpus: dict, matrix: dict, opps: dict, films: dict | None,
                           workspace_cfg: dict, *, preset: str, subgenres: dict,
                           blacklist_cfg: dict | None = None,
                           opportunities_enabled: bool | None = None,
                           market_res: dict | None = None,
                           subgenres_cfg: dict | None = None,
                           win_months: list[str] | None = None,
                           scene_pngs: tuple[Path, ...] = ()) -> list[str]:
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
    for p in corpus.get("products", []):
        for t in p.get("tags", []):
            if t.get("tag_id") not in vocab_map:
                errors.append(f"product {p.get('app_name')} uses unknown tag_id {t.get('tag_id')}")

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

    seen_opp_ids: set[str] = set()
    seen_order_carriers: dict[str, str] = {}
    cat_counts = {cid: 0 for cid in cat_map["categories"]}
    for card_idx, card in enumerate(opp_cards):
        if not isinstance(card, dict):
            errors.append(f"opportunity[{card_idx}]: card must be an object")
            continue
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
        if opportunities_enabled:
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
            if cat_id is not None:
                expected_track = cat_map["categories"][cat_id]["source_track"]
                for tid in theme_tids:
                    actual_track = theme_tracks.get(tid)
                    if actual_track != expected_track:
                        errors.append(
                            f"opportunity {oid}: theme_primary '{tid}' naming_track {actual_track!r} "
                            f"does not match category '{cat_id}' required source_track {expected_track!r}"
                        )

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

        if opportunities_enabled:
            nr_note = validation.get("note")
            if not isinstance(nr_note, str) or not nr_note.strip():
                errors.append(f"机会卡 {oid}：new_release_validation.note 须为非空字符串")
            if linked_new:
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
            elif raw_linked_new is None or isinstance(raw_linked_new, list):
                if validation.get("status") != "unvalidated_cross_category_inference":
                    errors.append(
                        f"机会卡 {oid}：linked_new_app_ids 为空时，new_release_validation.status 须为 "
                        f"'unvalidated_cross_category_inference'，got {validation.get('status')!r}"
                    )

            valid_report_benchmarks = [
                ref for ref in benchmarks
                if (p := roster_by_uid.get(str(ref["unified_app_id"]))) is not None
                and p.get("in_report") is True
            ]
            if valid_report_benchmarks and theme_tids:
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

            sgm = card.get("supply_gap_metrics")
            if not isinstance(sgm, dict):
                errors.append(f"机会卡 {oid}：supply_gap_metrics 须为对象")
            else:
                counts, matched_report = _opportunity_report_counts(
                    theme_tids, matrix_theme_rows, roster_by_uid, corpus_by_uid
                )
                actual_merge_cnt = counts.get("merge", 0) if counts else None
                actual_other_cnt = sum(cnt for sg, cnt in counts.items() if sg != "merge") if counts else None
                glued = _opportunity_benchmark_glue(benchmarks, roster_by_uid, corpus_by_uid)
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

                mrefs = sgm.get("metric_refs")
                if mrefs:
                    if not isinstance(mrefs, list):
                        errors.append(f"机会卡 {oid}：supply_gap_metrics.metric_refs 须为数组")
                    else:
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

            if cat_id == "direct_reference":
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
            elif cat_id == "cross_genre_derivative":
                try:
                    _validate_opportunity_sections(
                        card, {tid for tid in theme_tids if theme_tracks.get(tid) == "object_operation"},
                        sgm.get("metric_refs") if isinstance(sgm, dict) else None,
                        roster_by_uid, corpus_by_uid, scene_pngs,
                        oid=oid,
                    )
                except ValueError as exc:
                    errors.append(str(exc))
                raw_title = card.get("title")
                title_str = raw_title.strip() if isinstance(raw_title, str) else ""
                if len(re.sub(r"\s+", "", title_str)) < 4 or "×" in title_str:
                    errors.append(
                        f"机会卡 {oid}（cross_genre_derivative）标题 {title_str!r} 须去空白不少于 4 字且不含 '×'"
                    )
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
                dms = card.get("derived_merge_space")
                if not isinstance(dms, str) or not dms.strip():
                    errors.append(f"机会卡 {oid}（cross_genre_derivative）缺少非空字符串 derived_merge_space")

            oc = card.get("order_carrier")
            if not isinstance(oc, str) or not oc.strip():
                errors.append(f"机会卡 {oid} 缺少非空字符串 order_carrier")
            else:
                carrier = "".join(char for char in oc if not char.isspace() and not category(char).startswith("P"))
                if carrier in seen_order_carriers:
                    errors.append(f"机会卡 {seen_order_carriers[carrier]} 与 {oid} 的 order_carrier 撞车")
                else:
                    seen_order_carriers[carrier] = oid
            waist_uids = {
                str(product["unified_app_id"])
                for tid in theme_tids if tid in matrix_theme_rows
                for product in matrix_theme_rows[tid]["cells"].get("merge", {}).get("waist_products", [])
            }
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
            afq = card.get("audience_fit_questions")
            valid_afq = (
                (isinstance(afq, str) and bool(afq.strip()))
                or (isinstance(afq, list) and bool(afq) and all(isinstance(q, str) and bool(q.strip()) for q in afq))
            )
            if not valid_afq:
                errors.append(f"机会卡 {oid} 的 audience_fit_questions 须为非空字符串或全部非空字符串的非空列表")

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
        if films is not None:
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

    if opportunities_enabled:
        for cid, spec in cat_map["categories"].items():
            cnt = cat_counts.get(cid, 0)
            if not (spec["full_min"] <= cnt <= spec["full_max"]):
                errors.append(
                    f"opportunity category {cid}（{spec['label_zh']}）count {cnt} "
                    f"outside [{spec['full_min']}, {spec['full_max']}]"
                )

    # Matrix tag check
    for section_key in ("theme_rows", "presentation_rows"):
        for row in matrix.get(section_key, []) or []:
            if row.get("tag_id") and row["tag_id"] not in vocab_map:
                errors.append(f"supply_matrix {section_key}: unknown tag_id '{row['tag_id']}'")

    if films is None:
        return errors

    if opportunities_enabled:
        default_film_target = {"min": 6, "max": 8} if preset == "full" else {"min": 2, "max": 2}
        film_target = ((subgenres_cfg.get("presets") or {}).get(preset) or {}).get("film_refs_target") or default_film_target
        film_min = int(film_target.get("min", default_film_target["min"]))
        film_max = int(film_target.get("max", default_film_target["max"]))
        if not (film_min <= len(film_list) <= film_max):
            errors.append(f"film_refs count {len(film_list)} outside [{film_min}, {film_max}] for preset '{preset}'")

    film_sources = films.get("sources", {})
    opp_ids = {c.get("opp_id") for c in opp_cards if c.get("opp_id")}
    fpol = workspace_cfg["film_reference_policy"]
    min_p, max_p = int(fpol["paragraphs_per_film"]["min"]), int(fpol["paragraphs_per_film"]["max"])
    forbid_film = [x.lower() for x in fpol["forbidden_film_fields"]]
    # ASCII word boundaries also recognize dates embedded in Chinese text.
    exact_date = re.compile(r"\b(19|20)\d{2}[-/.年](0?[1-9]|1[0-2])[-/.月](0?[1-9]|[12]\d|3[01])日?\b", re.ASCII)

    for film in film_list:
        fid = film.get("film_id", "unknown_film")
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

    return errors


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
            ranked, offlist = [], []
            for pr in prods:
                _, rv = market_idx.total_tok("product", pr["entity_id"], "revenue")
                if rv is not None:
                    rev_sum += rv
                if axis == "theme_primary":
                    rank = int(pr["subgenre_rank"]) if pr.get("subgenre_rank") is not None else None
                    item = {"unified_app_id": pr["unified_app_id"], "app_name": pr["app_name"],
                            "revenue_6m_usd": rv}
                    if rank is not None and rank <= 10:
                        ranked.append(dict(item, subgenre_rank=rank))
                    elif rank is None or rank > 30:
                        offlist.append(dict(
                            item, roles=pr.get("roles") or [],
                            revenue_6m_usd=round(rv, 2) if rv is not None else 0.0,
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
                           presentation_enabled: bool = True) -> None:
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


def _render_tag_pill(tag_id: str, label_zh: str, axis: str, parent_label: str | None = None) -> str:
    if parent_label:
        label_zh = f"{parent_label} › {label_zh}"
    return f'<a class="tag-pill axis-{esc(axis)}" href="#tag-{esc(tag_id)}" data-tag-id="{esc(tag_id)}">{esc(label_zh)}</a>'


def _opportunity_title(card: dict, vocab_map: dict, parent_labels: dict,
                       blacklist_cfg: dict | None = None) -> str:
    title = str(card.get("title") or "").strip()
    cat_map = _opportunity_category_map(blacklist_cfg)
    cat_id, _ = _resolve_opportunity_category(card, cat_map)
    if cat_id == "cross_genre_derivative":
        return title
    if "›" not in title or "×" in title:
        theme_vs = [
            vocab_map[tid]
            for tid in (card.get("target_tag_ids") or [])
            if tid in vocab_map and vocab_map[tid].get("axis") == "theme_primary"
        ]
        if theme_vs:
            labels = []
            for tag in theme_vs:
                parent_label = parent_labels.get(tag.get("parent_domain"))
                labels.append(f"{parent_label} › {tag['label_zh']}" if parent_label else tag["label_zh"])
            title = " / ".join(labels)
    return title


def _render_opportunity_labels(card: dict, vocab_map: dict, parent_labels: dict,
                               blacklist_cfg: dict | None = None, *,
                               show_presentation: bool = True) -> tuple[str, str, str]:
    target_tags = [vocab_map[tid] for tid in card["target_tag_ids"]]
    title = _opportunity_candidate_text(_opportunity_title(card, vocab_map, parent_labels, blacklist_cfg))
    presentation = ""
    if show_presentation:
        raw_rec = card.get("recommended_presentation")
        presentation = raw_rec.strip() if isinstance(raw_rec, str) else ""
        term = vocab_map.get(presentation)
        if term is not None:
            presentation = term["label_zh"] if term.get("axis") == "presentation" else ""
        if not presentation:
            presentation = "、".join(tag["label_zh"] for tag in target_tags if tag["axis"] == "presentation")
    presentation = _opportunity_candidate_text(presentation)
    presentation_line = f'<p class="opp-pres-line"><strong>建议呈现</strong>：{esc(presentation)}</p>' if presentation else ""
    pills = "".join(
        _render_tag_pill(
            tag["tag_id"], tag["label_zh"], tag["axis"],
            parent_labels.get(tag.get("parent_domain")) if tag["axis"] == "theme_primary" else None,
        )
        for tag in target_tags
        if show_presentation or tag["axis"] != "presentation"
    )
    return f"<h3>{esc(title)}</h3>", presentation_line, pills


def _gameplay_evidence(tagged: dict) -> tuple[str, bool]:
    review = tagged.get("screenshot_review") or []
    if not review:
        return "暂无逐图记录。", False

    selected = set()
    located = set()
    for tag in tagged["tags"]:
        if tag["slot"] == "presentation":
            index = tag.get("screenshot_index")
            indices = index if isinstance(index, list) else [index]
            selected.update(indices)
            if tag.get("primary_visual_region"):
                located.update(indices)

    adopted = []
    covered = False
    skipped = 0
    for shot in review:
        index, kind = shot["screenshot_index"], shot["image_kind"]
        if kind == "promo_only":
            skipped += 1
        elif kind == "raw_gameplay" or (kind == "framed_gameplay" and index in located):
            covered = True
            if index in selected:
                label = "纯实机" if kind == "raw_gameplay" else "包装实机"
                adopted.append(f"第 {index} 张（{label}）")

    description = "采用" + "、".join(adopted) if adopted else "无采用的实机图"
    return f"{description}，已跳过 {skipped} 张宣传图。", covered


def cmd_build(args) -> int:
    workspace_cfg, subgenres_cfg, blacklist_cfg = load_configs()
    presentation_enabled = blacklist_cfg["presentation_policy"].get("enabled", False)
    out_dir = Path(args.out_dir).resolve()
    run_state = read(out_dir / "research/run_state.json")
    preset = args.preset or run_state["preset"]
    preset_cfg = subgenres_cfg["presets"][preset]
    script_mode = args.script_mode or preset_cfg["html_script_mode"]
    enable_film_refs = run_state.get("enable_film_refs", preset_cfg["enable_film_refs"])
    enabled_sgs = list(preset_cfg["enabled_subgenres"])
    win = run_state["window"]
    win_months = _window_months_from(run_state)

    data_dir = out_dir / "research/data"
    gaps = _load_gap_register(data_dir)
    open_l1 = _open_gap_ids(gaps, "L1")
    if open_l1:
        raise ValueError(f"unclosed L1 gaps: {', '.join(open_l1)}")
    open_l2 = list(_open_gaps(gaps, "L2"))
    core_gaps, presentation_gaps, unscoped_l2_ids = [], [], []
    for gap in open_l2:
        claims = gap.get("affected_claim_types")
        if isinstance(claims, str):
            claims = [claims]
        if not _is_nonempty_gap_value(claims):
            unscoped_l2_ids.append(gap["gap_id"])
            core_gaps.append(gap)
        elif isinstance(claims, list) and all(
            isinstance(claim, str) and claim.strip() in L2_PRESENTATION_CLAIMS for claim in claims
        ):
            presentation_gaps.append(gap)
        else:
            core_gaps.append(gap)
    show_presentation = presentation_enabled and not presentation_gaps
    market_res = read(data_dir / "market_result.json")
    roster = strip_internal_keys(read(out_dir / "research/data/product_roster.json"))
    corpus = strip_internal_keys(read(out_dir / "research/data/tagged_corpus.json"))
    scene_tags_path = data_dir / "scene_tags.json"
    opp_path = data_dir / "opportunities.json"
    opps = strip_internal_keys(read(opp_path)) if opp_path.is_file() else {}
    opps["cards"] = opps.get("cards") or []
    if unscoped_l2_ids and opps["cards"]:
        raise ValueError(f"unclosed L2 gaps block opportunity cards and matrix signals: {', '.join(unscoped_l2_ids)}")
    opportunities_enabled = (
        bool(preset_cfg.get("enable_opportunity_cards"))
        and not core_gaps
        and (not open_l2 or bool(opps["cards"]))
    )
    if not opportunities_enabled:
        opps["cards"] = []
    films = None
    if enable_film_refs and (opportunities_enabled or preset == "pilot"):
        films = strip_internal_keys(read(data_dir / "film_refs.json"))
        films["films"] = films.get("films") or []
        if not opportunities_enabled:
            films["films"] = [f for f in films["films"] if f.get("anchor_type") == "tag_fact"]
    matrix_path = out_dir / "research/data/supply_matrix.json"
    bundle_path = out_dir / "research/data/tagging_input_bundle.json"
    bundle = strip_internal_keys(read(bundle_path)) if bundle_path.is_file() else {"products": [], "sources": {}}

    midx = MarketIndex(market_res)
    expected = _build_default_matrix(roster, corpus, midx, subgenres_cfg, preset, blacklist_cfg)
    matrix_exists = matrix_path.exists()
    if matrix_exists:
        matrix = strip_internal_keys(read(matrix_path))
        _validate_matrix_cells(matrix, expected, preset=preset, presentation_enabled=presentation_enabled)
    matrix = expected
    matrix_signals = {
        row["tag_id"]: (row["signal_code"], row["signal_label"])
        for section in ("theme_rows", "presentation_rows")
        for row in expected[section]
    }

    scene_pngs = ()
    if scene_tags_path.exists() or any(c.get("scene_tags") for c in opps["cards"] if isinstance(c, dict)):
        scene_pngs = tuple(path for folder in ("screenshots", "media")
                           for path in (out_dir / "research" / folder).rglob("*.png"))
    v_errors = validate_stage3_inputs(roster, corpus, matrix, opps, films, workspace_cfg,
                                      preset=preset, subgenres=subgenres_cfg["subgenres"],
                                      blacklist_cfg=blacklist_cfg,
                                      opportunities_enabled=opportunities_enabled,
                                      market_res=market_res,
                                      subgenres_cfg=subgenres_cfg,
                                      win_months=win_months, scene_pngs=scene_pngs)
    if v_errors:
        raise ValueError("stage3 validation failed: " + "; ".join(v_errors))

    # Merge & sanitize sources for delivery-input.json
    merged_sources = {}
    film_sources = (films or {}).get("sources") or {}
    for src_dict in (bundle.get("sources") or {}, film_sources, market_res.get("sources") or {}):
        for sid, sitem in src_dict.items():
            clean_s = sanitize_source_record(sitem, workspace_cfg)
            if sid in merged_sources and merged_sources[sid] != clean_s:
                # Preserve Sensor Tower authoritative entry if identical ID
                if merged_sources[sid].get("provider") == "Sensor Tower":
                    continue
            merged_sources[sid] = clean_s

    for product in corpus["products"]:
        for evidence_field in ("tags", "narrative_evidence"):
            for entry in product.get(evidence_field) or []:
                sid = entry.get("evidence_source_id")
                if not isinstance(sid, str) or sid not in merged_sources:
                    raise ValueError(f"product {product['unified_app_id']} {evidence_field}: "
                                     f"unknown evidence_source_id {sid!r}")

    # Collect existing charts & product icons for delivery-input.json
    charts_manifest = {}
    charts_dir = out_dir / "research/charts"
    if charts_dir.is_dir():
        all_sg_ids = set(subgenres_cfg["subgenres"])
        enabled_sg_set = set(enabled_sgs)
        dual_entity_by_cid = {"macro_dual_axis": "macro_casual", **{f"{sg}_dual_axis": sg for sg in all_sg_ids}}
        rank_sg_by_cid = {f"subgenre_{sg}_rank": sg for sg in all_sg_ids}
        has_any_spec = any(charts_dir.glob("*_spec.json"))
        monthly_rows = _market_monthly_records(market_res)
        eff_chart_months = win_months or _window_months_from(run_state, market_res, roster)
        for meta_file in sorted(charts_dir.glob("*.json")):
            if meta_file.name.endswith("_spec.json"):
                continue
            cmeta = read(meta_file)
            cid = cmeta.get("id")
            svg_file = meta_file.with_suffix(".svg")
            if not (cid and svg_file.is_file() and cmeta.get("status") == "available"):
                continue
            chart_sg = dual_entity_by_cid.get(cid) if cid != "macro_dual_axis" else None
            if chart_sg is None:
                chart_sg = rank_sg_by_cid.get(cid)
            if chart_sg is not None and chart_sg not in enabled_sg_set:
                continue
            if has_any_spec and not (charts_dir / f"{cid}_spec.json").is_file():
                continue
            if monthly_rows and cid in dual_entity_by_cid:
                if _category_missing_months(monthly_rows, dual_entity_by_cid[cid], eff_chart_months):
                    continue
            charts_manifest[cid] = {
                "file": f"charts/{svg_file.name}",
                "metadata": f"charts/{meta_file.name}",
                "result": "market",
            }

    assets_manifest = {}
    for p in roster["products"]:
        if p.get("icon_file") and p.get("icon_mime"):
            abs_icon = out_dir / p["icon_file"]
            if abs_icon.is_file():
                aid = ident(f"icon_{p['entity_id'][:40]}")
                ev_id = p.get("icon_source_id")
                if not ev_id or ev_id not in merged_sources:
                    # Bind to first ST performance source if metadata source absent
                    ev_id = next((k for k, v in merged_sources.items() if v.get("provider") == "Sensor Tower"), None)
                if ev_id:
                    rel_from_research = p["icon_file"].split("research/", 1)[1] if p["icon_file"].startswith("research/") else p["icon_file"]
                    assets_manifest[aid] = {
                        "file": rel_from_research,
                        "mime": p["icon_mime"],
                        "product_id": p["entity_id"],
                        "role": "icon",
                        "caption": f"{p['app_name']} 商店图标",
                        "evidence_ids": [ev_id],
                    }
                    p["_icon_asset_id"] = aid

    # Lookups
    vocab_map = {v["tag_id"]: v for v in corpus["vocab"]}
    parent_labels = {domain["id"]: domain["label_zh"] for domain in blacklist_cfg["primary_domains"]}
    for old_id, new_id in (blacklist_cfg.get("legacy_domain_id_map") or {}).items():
        if old_id not in parent_labels and new_id in parent_labels:
            parent_labels[old_id] = parent_labels[new_id]
    tag_prod_map = {str(p["unified_app_id"]): p for p in corpus["products"]}
    bundle_prod_map = {str(p["unified_app_id"]): p for p in bundle.get("products", [])}
    # 读写两侧分开：all_prod_by_uid 是 120 款发现池，只用于例证查名与发现池命中计数；
    # prod_by_uid 是报告名单（in_report: true），产品卡、新品卡、矩阵供给格、筛选器、
    # 覆盖率与命中反链都只读这一份。
    all_prod_by_uid = {str(p["unified_app_id"]): p for p in roster["products"]}
    cross_genre_annotations = _cross_genre_annotations(subgenres_cfg["subgenres"])
    cross_genre_by_scope = {
        (sg_id, annotation["tag_id"]): annotation
        for annotation in cross_genre_annotations for sg_id in annotation["apply_to_subgenres"]
    }
    cross_genre_notes = defaultdict(list)
    cross_genre_card_badges = defaultdict(list)
    for uid, product in all_prod_by_uid.items():
        fusion_ids = set(_fusion_tag_ids(tag_prod_map.get(uid, {})))
        for annotation in cross_genre_annotations:
            tid = annotation["tag_id"]
            note = ""
            if (tid in fusion_ids and tid in vocab_map
                and product.get("primary_subgenre") in annotation["apply_to_subgenres"]):
                cross_genre_card_badges[uid].append(_cross_genre_badge(tid, annotation["card_badge"]))
                note = annotation["primary_subgenre_note"]
            elif tid not in fusion_ids and _matches_cross_genre_anchor(product, annotation):
                note = str(annotation.get("missing_tag_note") or "").strip()
                warning = f'跨品类融合告警：{product["app_name"]}（unified_app_id={uid}）缺少 fusion_secondary 标签 {tid}'
                print(" ".join(warning.splitlines()), file=sys.stderr)
            if note:
                cross_genre_notes[uid].append(f'<li><strong>跨品类口径注记</strong>：{esc(note)}</li>')
    scene_rows = _load_scene_rows(scene_tags_path, matrix, all_prod_by_uid, tag_prod_map, scene_pngs)
    prod_by_uid = {uid: p for uid, p in all_prod_by_uid.items() if p.get("in_report") is True}
    pool_hit_counts = defaultdict(int)
    seen_pool_hits: set[tuple[str, str]] = set()
    for tp in corpus["products"]:
        uid = str(tp["unified_app_id"])
        if uid not in all_prod_by_uid:
            continue
        for tag in _dedup_product_tags(tp.get("tags")):
            tid = tag["tag_id"]
            if (tid, uid) not in seen_pool_hits:
                seen_pool_hits.add((tid, uid))
                pool_hit_counts[tid] += 1
    screenshot_evidence = {uid: _gameplay_evidence(tag_prod_map[uid]) for uid in prod_by_uid}
    all_sgs = sorted(subgenres_cfg["subgenres"],
                     key=lambda s: int(subgenres_cfg["subgenres"][s].get("display_order", 99)))
    comparison_names = {
        sg_id: subgenres_cfg["subgenres"][sg_id]["display_name"]
        for sg_id in all_sgs
    }
    opp_cat_map = _opportunity_category_map(blacklist_cfg)
    main_card_roles = {"top10_revenue", "download_supplement", "whitelist_exception"}
    # 链接判据：目标卡片存在才出 <a href="#…">，否则按纯文本渲染产品名。
    # 产品卡只在主榜卡角色且所属品类已启用时渲染；新品卡只为 is_new_release 渲染；
    # 发现池第十一到三十名的非报告产品两者皆无，指向它们的链接会悬空。
    prod_card_eids = {p["entity_id"] for p in prod_by_uid.values()
                      if not main_card_roles.isdisjoint(p["roles"]) and p["primary_subgenre"] in enabled_sgs}
    new_card_eids = {p["entity_id"] for p in prod_by_uid.values() if p.get("is_new_release")}

    def _product_link(product: dict, *, prefer_new: bool = False, display: str | None = None,
                      short: bool = False, title: bool = False) -> str:
        """产品引用：目标卡片存在才出链接，否则渲染纯文本（避免指向不存在的锚点）。"""
        eid = product["entity_id"]
        raw = display if display is not None else product["app_name"]
        text = esc(clean_item_name(raw, 22)) if short else esc(raw)
        attrs = f' title="{esc(raw)}"' if title else ""
        if product.get("is_new_release") and eid in new_card_eids and (prefer_new or eid not in prod_card_eids):
            return f'<a href="#new-{esc(eid)}"{attrs}>{text}</a>'
        if eid in prod_card_eids:
            return f'<a href="#prod-{esc(eid)}"{attrs}>{text}</a>'
        return f'<span{attrs}>{text}</span>'

    ref_sgs = list(preset_cfg["market_overview_reference_subgenres"])
    release_window = run_state.get("new_release_window") or roster.get("new_release_window") or {}
    release_start, release_end = release_window.get("start"), release_window.get("end")
    release_window_html = ""
    if release_start and release_end:
        release_window_html = (
            '<span>新品首发资格窗（运行日滚动近 1 年，含起止日）'
            f' {esc(release_start)} 至 {esc(release_end)}</span>'
        )
    else:
        cutoff = release_start or run_state.get("new_release_cutoff_date") or roster.get("new_release_cutoff_date")
        if cutoff:
            release_window_html = f'<span>新品首发资格窗（登记的起始日） {esc(cutoff)}</span>'
    retrieved_at = next((v.get("retrieved_at", "") for v in merged_sources.values() if v.get("retrieved_at")), run_state.get("updated_at", "")[:10])
    title = run_state.get("report_title") or "休闲品类题材与呈现 Tag 市场研究看板"

    def _render_product_tag_pills(product: dict) -> str:
        pills = []
        for tag in _dedup_product_tags(product.get("tags")):
            tag_id, axis = tag["tag_id"], tag["slot"]
            entry = vocab_map[tag_id]
            parent_label = parent_labels.get(entry.get("parent_domain")) if axis == "theme_primary" else None
            pills.append(_render_tag_pill(tag_id, entry["label_zh"], axis, parent_label))
        for axis in ("narrative_intensity", "narrative_motif"):
            if product.get(axis):
                pills.append(f'<span class="tag-pill axis-{axis}">{esc(product[axis])}</span>')
        return "".join(pills)

    def _product_icon(product: dict) -> str:
        if product.get("_icon_asset_id"):
            return f'[[image {product["_icon_asset_id"]} {product["entity_id"]}]]'
        return '<div class="icon-placeholder">无图标</div>'

    def _product_card_attrs(product: dict, tagged: dict, revenue: float | None) -> str:
        tag_ids = ",".join(dict.fromkeys(tag["tag_id"] for tag in _dedup_product_tags(tagged.get("tags"))))
        rev_label = f"${revenue / 1_000_000:.1f}M" if revenue is not None else "—"
        return (
            f'data-uid="{esc(product["unified_app_id"])}" data-tags="{esc(tag_ids)}" '
            f'data-subgenre="{esc(product["primary_subgenre"])}" data-app-name="{esc(product["app_name"])}" '
            f'data-rev-label="{rev_label}"'
        )

    def _publisher_name(product: dict) -> str:
        publisher = (product.get("publisher_name") or "").strip()
        return "" if publisher == "未提供" else esc(publisher)

    def _launch_dates(product: dict) -> list[tuple[str, str]]:
        st_date = product.get("effective_launch_date")
        store_date = product.get("publisher_start")
        if st_date != store_date:
            return [("ST 生效首发日", st_date or "—"), ("商店发行日", store_date or "—")]
        return [("首发日", store_date or "—")]

    def _render_product_details(product: dict, tagged: dict) -> str:
        def evidence_line(item: dict) -> str:
            return f'{esc(item["evidence_quote"])} [[cite {item["evidence_source_id"]}]]'

        tags = "".join(
            f'<li><strong>{esc(vocab_map[tag["tag_id"]]["label_zh"])}</strong>'
            f'（{esc(tag["evidence_type"])}）：{evidence_line(tag)}</li>'
            for tag in _dedup_product_tags(tagged.get("tags"))
        )
        narrative = "".join(
            f'<li>{esc(item["evidence_type"])}：{evidence_line(item)}</li>'
            for item in (tagged.get("narrative_evidence") or [])
        )
        excluded = "".join(f'<li>{esc(x)}</li>' for x in (tagged.get("excluded_near_tags") or []))
        bundle_product = bundle_prod_map.get(str(product["unified_app_id"])) or {}
        ads = ((bundle_product.get("layer3_voices_and_ads") or {}).get("ad_slogans_marketing_only") or [])[:3]
        ad_html = "".join(
            f'<li><span class="badge badge-muted">买量素材·仅辅证</span> {esc(a["slogan"])}'
            + (f' [[cite {a["source_id"]}]]' if a.get("source_id") in merged_sources else "") + '</li>'
            for a in ads
        )
        geo = f'<li><strong>地区属性</strong>：{esc(product["geo_note"])}</li>' if product.get("cn_ios_only") else ""
        cross_genre_note = "".join(cross_genre_notes.get(str(product["unified_app_id"]), ()))
        dates = "".join(f'<li><strong>{label}</strong>：{esc(value)}</li>' for label, value in _launch_dates(product))
        shots, _ = screenshot_evidence[str(product["unified_app_id"])]
        return (
            '<details class="card-details"><summary>查看打标依据与产品信息</summary>'
            f'<ul>{tags}<li><strong>截图说明</strong>：{esc(shots)}</li>{geo}{cross_genre_note}{dates}</ul>'
            + (f'<div class="sub-block"><strong>叙事证据</strong><ul>{narrative}</ul></div>' if narrative else "")
            + (f'<div class="sub-block"><strong>次选排除理由</strong><ul>{excluded}</ul></div>' if excluded else "")
            + (f'<div class="sub-block"><strong>买量辅证</strong><ul>{ad_html}</ul></div>' if ad_html else "")
            + '</details>'
        )

    def _product_brief(product: dict) -> str:
        tags = product["tags"]
        one_liner = clean_item_name(tags[0]["evidence_quote"], 68) if tags else ""
        return f'<p class="card-brief">{esc(one_liner)}</p>' if one_liner else ""

    # Helper: best growth subgenre
    best_sg_id, best_sg_qoq = enabled_sgs[0], -1e9
    for sg_id in ref_sgs:
        _, qval = midx.derived_tok(f"{sg_id}_rev_qoq3m")
        if qval is not None and qval > best_sg_qoq:
            best_sg_id, best_sg_qoq = sg_id, qval

    # Sidebar
    film_nav = '<li><a href="#sec-films">5. 影视参考</a></li>' if films is not None else ""
    sg_nav_links = []
    for sg_id in all_sgs:
        sg_name = subgenres_cfg["subgenres"][sg_id]["display_name"]
        badge = "" if sg_id in enabled_sgs else ' <span class="nav-dim">待扩</span>'
        sg_nav_links.append(f'<li><a href="#panel-{esc(sg_id)}">{esc(sg_name)}{badge}</a></li>')

    sidebar_html = f"""<aside class="dash-sidebar" aria-label="看板导航">
  <div class="sidebar-brand">
    <div class="brand-kicker">CASUAL TAG DASHBOARD</div>
    <div class="brand-title">{esc(title)}</div>
    <div class="brand-meta">模式：{esc('合成试点 (pilot)' if preset == 'pilot' else '四品类全量 (full)')}</div>
  </div>
  <nav class="sidebar-nav">
    <ol>
      <li><a href="#sec-overview">0. 概览</a></li>
      <li><a href="#sec-market">1. 市场盘面</a></li>
      <li><a href="#sec-matrix">2. 标签分布矩阵与立项方向</a></li>
      <li><a href="#sec-subgenres">3. 品类明细</a>
        <ul class="sub-nav">{''.join(sg_nav_links)}</ul>
      </li>
      <li><a href="#sec-new-apps">4. 高增新品观察</a></li>
      {film_nav}
      <li><a href="#sec-appendix">附录</a></li>
    </ol>
  </nav>
</aside>"""

    # Section 0: Executive Overview (1-screen summary)
    macro_rev_tok, _ = midx.total_tok("category", "macro_casual", "revenue", digits=2, divisor=1_000_000_000, suffix="B USD")
    macro_dl_tok, _ = midx.total_tok("category", "macro_casual", "downloads", digits=2, divisor=1_000_000_000, suffix="B 次")
    merge_rev_tok, _ = midx.total_tok("category", "merge", "revenue", digits=2, divisor=1_000_000, suffix="M USD")
    best_qoq_tok, _ = midx.derived_tok(f"{best_sg_id}_rev_qoq3m", digits=1, suffix="%")
    best_sg_name = subgenres_cfg["subgenres"][best_sg_id]["display_name"]
    overview_outcome = (
        "本次为合成试点，暂不提供立项机会卡" if preset == "pilot"
        else "立项机会卡已暂停发布" if open_l2 and not opportunities_enabled
        else f"整理出 {len(opps['cards'])} 条候选方向"
    )
    if films is not None:
        overview_outcome += f"，另收录 {len(films['films'])} 部影视参考"
    overview_sample = (
        f"覆盖 {len(prod_by_uid)} 款合成样本" if preset == "pilot" else
        f"以 {len(roster['products'])} 款标签发现池收敛词表、按 {len(prod_by_uid)} 款报告名单核算供给"
    )

    opp_summary_cards = []
    opportunity_summaries = {}
    opportunity_theme_rows = {row["tag_id"]: row for row in matrix["theme_rows"]}
    for c in opps["cards"]:
        theme_tids = [tid for tid in c["target_tag_ids"] if vocab_map[tid]["axis"] == "theme_primary"]
        counts, _ = _opportunity_report_counts(theme_tids, opportunity_theme_rows, all_prod_by_uid, tag_prod_map)
        merge_count = counts.get("merge", 0)
        other_count = sum(counts.values()) - merge_count
        summary = f"合成报告名单 {merge_count} 款，其他品类报告名单 {other_count} 款。"
        opportunity_summaries[c["opp_id"]] = summary
        title_html, presentation_line, pills = _render_opportunity_labels(
            c, vocab_map, parent_labels, blacklist_cfg, show_presentation=show_presentation
        )
        cat_id, cat_label = _resolve_opportunity_category(c, opp_cat_map)
        if cat_id is None:
            cat_id = str(c.get("opportunity_type") or "unknown").strip()
            cat_label = cat_id
        opp_summary_cards.append(
            f'<article class="opp-mini-card">'
            f'<div class="opp-mini-head"><span class="badge badge-opp badge-opp-{esc(cat_id)}">{esc(cat_label)}</span>'
            f'<a class="opp-jump" href="#opp-{esc(c["opp_id"])}">查看详情 →</a></div>'
            f'{title_html}{presentation_line}'
            f'<div class="pill-row">{pills}</div>'
            f'<p>{esc(summary)}</p>'
            f'</article>'
        )

    sec0_html = f"""<section id="sec-overview" class="dash-section overview-hero">
  <header class="meta-strip">
    <h1>{esc(title)}</h1>
    <div class="meta-tags">
      <span>品类范围：{esc('、'.join(subgenres_cfg['subgenres'][s]['display_name'] for s in enabled_sgs))}</span>
      <span>市场与增量统计窗（近 6 个完整自然月） {esc(win['start'])} 至 {esc(win['end'])}</span>
      {release_window_html}
      <span>采集日：{esc(retrieved_at)}</span>
      <span>口径：Sensor Tower 全球 IAP 净收入估算（含中国大陆 iOS）</span>
    </div>
  </header>
  <div class="kpi-grid">
    <div class="kpi-card"><div class="kpi-label">Casual 宏观 近 6 个月净收入</div><div class="kpi-val">{macro_rev_tok}</div></div>
    <div class="kpi-card"><div class="kpi-label">Casual 宏观 近 6 个月下载量</div><div class="kpi-val">{macro_dl_tok}</div></div>
    <div class="kpi-card"><div class="kpi-label">合成近 6 个月净收入</div><div class="kpi-val">{merge_rev_tok}</div></div>
    <div class="kpi-card"><div class="kpi-label">近 3 个月净收入环比领先赛道（{esc(best_sg_name)}）</div><div class="kpi-val">{best_qoq_tok}</div></div>
  </div>
  <div class="overview-takeaway">
    <p>本看板面向用研团队内部筛选题材，基于 Sensor Tower 全球双端合并估算与受控三轴 Tag 词表（共 {len(corpus['vocab'])} 词，盲态重测主题材一致率 {corpus['qc_summary']['theme_primary_agreement']*100:.1f}%），{overview_sample}。{overview_outcome}。</p>
  </div>
  <div class="opp-mini-grid">{''.join(opp_summary_cards)}</div>
</section>"""

    # Section 1: Market Overview
    comparison_scope_note = "混变益智与合成、三消、模拟经营维度正交，不与其余三类相加求和。"
    macro_chart_html = "[[chart macro_dual_axis]]" if "macro_dual_axis" in charts_manifest else '<p class="missing" data-status="missing">宏观双轴趋势图未生成。</p>'
    mkt_rows = []
    for sg_id in all_sgs:
        sg_name = esc(comparison_names[sg_id])
        if sg_id in ref_sgs:
            r6, r6v = midx.total_tok("category", sg_id, "revenue", digits=2, divisor=1_000_000, suffix="M USD")
            d6, d6v = midx.total_tok("category", sg_id, "downloads", digits=2, divisor=1_000_000, suffix="M")
            qoq, qv = midx.derived_tok(f"{sg_id}_rev_qoq3m", digits=1, suffix="%")
            cr10, crv = midx.derived_tok(f"{sg_id}_cr10_rev", digits=1, suffix="%")
            rpd, rpv = midx.derived_tok(f"{sg_id}_rpd6m", digits=2, suffix=" USD")
            mkt_rows.append(
                f'<tr><td><a href="#panel-{esc(sg_id)}">{sg_name}</a></td>'
                f'<td class="num" data-sort-val="{r6v if r6v is not None else -1}">{r6}</td>'
                f'<td class="num" data-sort-val="{d6v if d6v is not None else -1}">{d6}</td>'
                f'<td class="num" data-sort-val="{qv if qv is not None else -999}">{qoq}</td>'
                f'<td class="num" data-sort-val="{crv if crv is not None else -1}">{cr10}</td>'
                f'<td class="num" data-sort-val="{rpv if rpv is not None else -1}">{rpd}</td></tr>'
            )
        else:
            mkt_rows.append(
                f'<tr class="missing" data-status="missing"><td>{sg_name}</td>'
                f'<td colspan="5">待四品类全量扩充</td></tr>'
            )

    sec1_html = f"""<section id="sec-market" class="dash-section">
  <h2>1. 市场盘面</h2>
  <div class="chart-box">{macro_chart_html}</div>
  <div class="table-wrap">
    <table class="data-table sortable-table">
      <thead><tr>
        <th data-sort-col="0">研究品类</th><th data-sort-col="1">近 6 个月净收入</th><th data-sort-col="2">近 6 个月下载量</th>
        <th data-sort-col="3">近 3 月收入环比</th><th data-sort-col="4">市场 CR10</th><th data-sort-col="5">近似 RPD</th>
      </tr></thead>
      <tbody>{''.join(mkt_rows)}</tbody>
    </table>
  </div>
  <p class="muted">{comparison_scope_note}</p>
  <details class="info-fold">
    <summary>查看统计口径说明</summary>
    <ul>
      <li>{GAMEPLAY_MARKET_SCOPE}</li>
      <li><strong>近似 RPD 说明</strong>：{esc(subgenres_cfg['global_st_defaults']['approx_rpd_public_note'])}</li>
    </ul>
  </details>
</section>"""

    # Section 3: Subgenre Panels (Pure CSS Radio Tabs + optional JS toolbar for full)
    js_toolbar = ""
    if script_mode == "whitelisted_inline_js":
        filter_btns = "".join(
            f'<button type="button" class="js-tag-filter axis-{axis}" '
            f'data-tag-id="{esc(v["tag_id"])}" aria-pressed="false">{esc(v["label_zh"])}</button>'
            for axis in ("theme_primary", "presentation", "fusion_secondary")
            for v in corpus["vocab"]
            if v["axis"] == axis and (presentation_enabled or axis != "presentation")
        )
        js_toolbar = (
            '<div class="dashboard-filter-bar">'
            '<div class="filter-bar-top"><strong>按标签查找产品</strong>'
            '<span id="js-filter-status">全部产品可见</span>'
            '<div class="filter-actions">'
            '<label><input type="checkbox" id="js-filter-only" disabled>只看命中卡片</label>'
            '<button type="button" id="js-filter-clear">清除筛选</button>'
            '<button type="button" id="js-expand-all">全部展开详情</button>'
            '<button type="button" id="js-collapse-all">全部折叠详情</button>'
            '</div></div>'
            f'<div class="filter-btn-list">{filter_btns}</div>'
            '<div id="js-filter-results" class="filter-results" aria-live="polite"></div></div>'
        )

    radio_inputs = []
    tab_labels = []
    tab_panels = []
    default_tab = enabled_sgs[0]

    for sg_id in [*all_sgs, "all"]:
        checked = " checked" if sg_id == default_tab else ""
        radio_inputs.append(f'<input type="radio" class="tab-radio" name="subgenre-tab" id="tab-radio-{esc(sg_id)}"{checked}>')
        lbl = "全部展开" if sg_id == "all" else subgenres_cfg["subgenres"][sg_id]["display_name"]
        tab_labels.append(f'<label class="tab-label" for="tab-radio-{esc(sg_id)}">{esc(lbl)}</label>')

    for sg_id in all_sgs:
        sg_cfg = subgenres_cfg["subgenres"][sg_id]
        if sg_id not in enabled_sgs:
            tab_panels.append(
                f'<div id="panel-{esc(sg_id)}" class="tab-panel panel-{esc(sg_id)} missing" data-status="missing">'
                f'<h3>{esc(sg_cfg["display_name"])}（待四品类全量扩充）</h3>'
                f'<p class="muted">{esc(sg_cfg["public_definition"])}</p></div>'
            )
            continue

        sg_prods = [p for p in prod_by_uid.values() if p["primary_subgenre"] == sg_id]
        sg_prods.sort(key=lambda p: (0 if "top10_revenue" in p["roles"] else 1 if "whitelist_exception" in p["roles"] else 2,
                                     p.get("subgenre_rank") or p.get("download_rank") or 999))
        sg_r6, _ = midx.total_tok("category", sg_id, "revenue", digits=2, divisor=1_000_000, suffix="M USD")
        sg_qoq, _ = midx.derived_tok(f"{sg_id}_rev_qoq3m", digits=1, suffix="%")
        sg_cr10, _ = midx.derived_tok(f"{sg_id}_cr10_rev", digits=1, suffix="%")

        charts_in_panel = []
        if f"{sg_id}_dual_axis" in charts_manifest:
            charts_in_panel.append(f'<div class="chart-box">[[chart {sg_id}_dual_axis]]</div>')
        if f"subgenre_{sg_id}_rank" in charts_manifest:
            charts_in_panel.append(f'<div class="chart-box">[[chart subgenre_{sg_id}_rank]]</div>')

        cards_html = []
        table_rows = []
        for p in sg_prods:
            uid = str(p["unified_app_id"])
            eid = p["entity_id"]
            tp = tag_prod_map[uid]
            pr_rev, pr_rv = midx.total_tok("product", eid, "revenue", digits=2, divisor=1_000_000, suffix="M USD")
            pr_dl, pr_dv = midx.total_tok("product", eid, "downloads", digits=2, divisor=1_000_000, suffix="M")
            lifetime_dl, lifetime_dv = midx.lifetime_tok(eid)
            lifetime_caption = ""
            if lifetime_dv is not None:
                lifetime_caption = f'<span class="lifetime-start">自 {esc(midx.lifetime_start(eid))} 起</span>'
            pr_qoq, pr_qv = midx.derived_tok(f"{eid}_rev_qoq3m", digits=1, suffix="%")
            pr_rpd, pr_rpv = midx.derived_tok(f"{eid}_rpd6m", digits=2, suffix=" USD")

            rank_badge = (f"新品#{p.get('new_release_rank')}"
                          if p.get("is_new_release") and "top10_revenue" not in p["roles"] else
                          f"#{p['subgenre_rank']}" if p.get("subgenre_rank") else
                          "特例" if "whitelist_exception" in p["roles"] else
                          f"下载#{p.get('download_rank', '-')}")
            extra_badge = f'<span class="badge badge-warn">{esc(p["public_badge"])}</span>' if p.get("public_badge") else ""
            publisher = _publisher_name(p)
            publisher_html = f'<div class="card-pub">{publisher}</div>' if publisher else ""
            pills = _render_product_tag_pills(tp)

            fusion_badges = "".join(cross_genre_card_badges.get(uid, ()))
            cards_html.append(
                f'<article id="prod-{esc(eid)}" class="product-card" {_product_card_attrs(p, tp, pr_rv)}>'
                f'<div class="card-top">{_product_icon(p)}'
                f'<div class="card-id"><div class="card-badges"><span class="rank-badge">{esc(rank_badge)}</span>'
                f'{extra_badge}{fusion_badges}</div>'
                f'<h4 title="{esc(p["app_name"])}">{esc(p["app_name"])}</h4>'
                f'{publisher_html}</div></div>'
                f'<div class="mini-kpi-row">'
                f'<div><span>近 6 个月净收入</span><strong>{pr_rev}</strong></div>'
                f'<div><span>近 6 个月下载量</span><strong>{pr_dl}</strong></div>'
                f'<div><span>累计下载量</span><strong>{lifetime_dl}</strong>{lifetime_caption}</div>'
                f'<div><span>近 3 个月净收入环比</span><strong>{pr_qoq}</strong></div>'
                f'<div><span>近似 RPD</span><strong>{pr_rpd}</strong></div></div>'
                f'<div class="pill-row">{pills}</div>'
                f'{_product_brief(tp)}{_render_product_details(p, tp)}</article>'
            )
            table_rows.append(
                f'<tr><td>{esc(rank_badge)}</td><td>{_product_link(p)}</td>'
                f'<td>{publisher or "—"}</td>'
                f'<td class="num" data-sort-val="{pr_rv if pr_rv is not None else -1}">{pr_rev}</td>'
                f'<td class="num" data-sort-val="{pr_dv if pr_dv is not None else -1}">{pr_dl}</td>'
                f'<td class="num" data-sort-val="{lifetime_dv if lifetime_dv is not None else -1}">'
                f'{lifetime_dl}{lifetime_caption}</td>'
                f'<td class="num" data-sort-val="{pr_qv if pr_qv is not None else -999}">{pr_qoq}</td>'
                f'<td class="num" data-sort-val="{pr_rpv if pr_rpv is not None else -1}">{pr_rpd}</td>'
                f'<td>{pills}</td></tr>'
            )

        scope_note = str(sg_cfg.get("cross_genre_scope_note") or "").strip()
        scope_note_html = (
            f'<p class="scope-pill" data-cross-genre-note="{esc(sg_id)}">{esc(scope_note)}</p>' if scope_note else ""
        )
        tab_panels.append(
            f'<div id="panel-{esc(sg_id)}" class="tab-panel panel-{esc(sg_id)}">'
            f'<div class="subgenre-head"><div><h3>{esc(sg_cfg["display_name"])}</h3>'
            f'<p class="muted">{esc(sg_cfg["public_definition"])}</p>{scope_note_html}</div>'
            f'<div class="sg-kpis"><span>近 6 个月净收入：{sg_r6}</span><span>近 3 个月净收入环比：{sg_qoq}</span><span>市场 CR10：{sg_cr10}</span></div></div>'
            f'{"".join(charts_in_panel)}'
            f'<div class="product-grid">{"".join(cards_html)}</div>'
            f'<details class="info-fold"><summary>查看{esc(sg_cfg["display_name"])}完整数值对比表（{len(table_rows)} 款）</summary>'
            f'<div class="table-wrap"><table class="data-table sortable-table"><thead><tr>'
            f'<th data-sort-col="0">位次</th><th data-sort-col="1">产品</th><th data-sort-col="2">发行商</th>'
            f'<th data-sort-col="3">近 6 个月净收入</th><th data-sort-col="4">近 6 个月下载量</th><th data-sort-col="5">累计下载量</th>'
            f'<th data-sort-col="6">近 3 个月净收入环比</th><th data-sort-col="7">近似 RPD</th><th>标签</th>'
            f'</tr></thead><tbody>{"".join(table_rows)}</tbody></table></div></details></div>'
        )

    sec3_html = f"""<section id="sec-subgenres" class="dash-section">
  <h2>3. 品类明细</h2>
  {js_toolbar}
  <div class="css-tabs">
    {''.join(radio_inputs)}
    <div class="tab-bar">{''.join(tab_labels)}</div>
    <div class="tab-panels">{''.join(tab_panels)}</div>
  </div>
</section>"""

    # Section 4: High-Growth New Releases
    new_prods = sorted(
        (p for p in prod_by_uid.values() if p.get("is_new_release")),
        key=lambda p: (all_sgs.index(p["primary_subgenre"]), p.get("new_release_rank") or 0),
    )
    new_cards = []
    for p in new_prods:
        uid, eid = str(p["unified_app_id"]), p["entity_id"]
        tp = tag_prod_map[uid]
        _, pr_rv = midx.total_tok("product", eid, "revenue")
        rev_d, _ = midx.delta_tok(eid, "revenue", digits=2, divisor=1_000_000, suffix="M USD")
        dl_d, _ = midx.delta_tok(eid, "downloads", digits=2, divisor=1_000_000, suffix="M")
        r3_rev, _ = midx.derived_tok(f"{eid}_rev_r3m", digits=2, divisor=1_000_000, suffix="M USD")
        lifetime_reading, lifetime_dv = midx.lifetime_tok(eid)
        if lifetime_dv is not None:
            lifetime_reading += f' · 自 {esc(midx.lifetime_start(eid))} 起'
        pills = _render_product_tag_pills(tp)
        stage_badge = "测试期新品" if p.get("release_stage") == "soft_launch" else "近一年新品"
        boundary_badge = '<span class="badge badge-opp">边界席</span>' if p.get("is_boundary_seat") else ""
        date_html = "".join(f'<span>{label}：{esc(value)}</span>' for label, value in _launch_dates(p))
        jump = (
            f'<a href="#prod-{esc(eid)}">查看主榜卡</a>'
            if eid in prod_card_eids else ""
        )
        publisher = _publisher_name(p)
        publisher_html = f'<div class="card-pub">{publisher}</div>' if publisher else ""
        new_cards.append(
            f'<article id="new-{esc(eid)}" class="new-app-card" {_product_card_attrs(p, tp, pr_rv)}>'
            f'<div class="card-top">{_product_icon(p)}<div class="card-id new-head">'
            f'<strong title="{esc(p["app_name"])}">{esc(p["app_name"])}</strong>'
            f'{publisher_html}'
            f'<div class="card-badges">'
            f'<span class="badge">{esc(subgenres_cfg["subgenres"][p["primary_subgenre"]]["display_name"])}</span>'
            f'<span class="badge badge-muted">{esc(stage_badge)}</span>{boundary_badge}'
            f'{"".join(cross_genre_card_badges.get(uid, ()))}{jump}</div></div></div>'
            f'<div class="new-metrics">{date_html}'
            f'<span>近 3 个月净收入：{r3_rev}</span><span>累计下载量：{lifetime_reading}</span>'
            f'<span>近3月收入增量：{rev_d}</span><span>近3月下载增量：{dl_d}</span></div>'
            f'<div class="pill-row">{pills}</div>'
            f'{_product_brief(tp)}{_render_product_details(p, tp)}</article>'
        )
    excl_rows = "".join(
        f'<tr><td>{esc(e.get("subgenre_id",""))}</td><td>{esc(e.get("app_name",""))}</td>'
        f'<td>{esc(e.get("stage",""))}</td><td>{esc(e.get("reason",""))}</td></tr>'
        for e in (roster.get("excluded_audit") or [])
    )
    fifth_by_subgenre = {p["primary_subgenre"]: p for p in new_prods if p.get("new_release_rank") == 5}
    new_audit = roster.get("new_release_audit") or {}
    sixth_readings = []
    for sg_id in enabled_sgs:
        fifth = fifth_by_subgenre.get(sg_id, {})
        delta = new_audit.get(sg_id, {}).get("sixth_seat_rev_delta_usd")
        if delta is None:
            delta = fifth.get("sixth_seat_rev_delta_usd")
        delta_text = f"{delta:,.2f} USD" if delta is not None else "—"
        boundary_text = {True: "是", False: "否"}.get(fifth.get("is_boundary_seat"), "—")
        label = subgenres_cfg["subgenres"][sg_id]["display_name"]
        sixth_readings.append(f"{esc(label)}净收入增量 {delta_text}（第 5 席为边界席：{boundary_text}）")
    sec4_html = f"""<section id="sec-new-apps" class="dash-section">
  <h2>4. 高增新品观察</h2>
  <p class="scope-pill">在 Sensor Tower 游戏大类中，按全球发行日期筛选运行日滚动近 1 年内的新品，含起止日。逐个复核最早发行日期，排除挂靠在老包下的应用。</p>
  <div class="new-app-list">{''.join(new_cards) or '<p class="missing" data-status="missing">当前窗口内暂无符合口径的高增真新品。</p>'}</div>
  <details class="info-fold"><summary>查看剔除与复核审计表（{len(roster.get('excluded_audit') or [])} 条）</summary>
    <p><strong>第 6 名实数</strong>：{'；'.join(sixth_readings)}</p>
    <div class="table-wrap"><table class="data-table"><thead><tr><th>品类</th><th>应用名</th><th>阶段</th><th>剔除或复核理由</th></tr></thead>
    <tbody>{excl_rows or '<tr><td colspan="4">无剔除项</td></tr>'}</tbody></table></div>
  </details>
</section>"""

    # Section 2: Supply-Gap Matrix & Opportunity Detail Cards
    sig_map = blacklist_cfg["opportunity_policy"]["matrix_signals"]
    vs_policy = blacklist_cfg.get("venue_skin_policy") or {}
    vs_field = str(vs_policy.get("field_name") or "venue_skin")
    vs_label = str(vs_policy.get("display_label_zh") or "具体包装")
    legacy_domain_map = blacklist_cfg.get("legacy_domain_id_map") or {}

    def _matrix_parent_domain(tid: str) -> str | None:
        pd = vocab_map[tid].get("parent_domain")
        return legacy_domain_map.get(pd, pd) if isinstance(pd, str) else None

    venue_domains = {
        _matrix_parent_domain(row["tag_id"])
        for row in matrix["theme_rows"] if row["naming_track"] == "venue_loop"
    }
    report_cell_prods = defaultdict(list)
    seen_report_cell_uids: set[tuple[str, str, str]] = set()
    for tp in corpus["products"]:
        uid = str(tp["unified_app_id"])
        rp = prod_by_uid.get(uid)
        if not rp:
            continue
        sg = rp["primary_subgenre"]
        for t in _matrix_product_tags(tp, presentation_enabled):
            tid = t["tag_id"]
            if (tid, sg, uid) not in seen_report_cell_uids:
                seen_report_cell_uids.add((tid, sg, uid))
                report_cell_prods[(tid, sg)].append(rp)
    for key in report_cell_prods:
        report_cell_prods[key].sort(key=lambda pr: _product_rev_sort_key(pr, midx))

    # Partition roster order without changing the order within either group.
    row_scene_words: dict[str, dict[str, None]] = defaultdict(dict)
    discovery_only_uids = (uid for uid in all_prod_by_uid if uid not in prod_by_uid)
    for uid in (*prod_by_uid, *discovery_only_uids):
        product = tag_prod_map.get(uid) or {}
        skin = str(product.get(vs_field) or "").strip()
        if not skin or skin == "—":
            continue
        for tag in _matrix_product_tags(product, presentation_enabled):
            tid = tag["tag_id"]
            if (vocab_map.get(tid) or {}).get("axis") == "theme_primary":
                row_scene_words[tid].setdefault(skin, None)

    def _report_role_badge(product: dict, *, offlist: bool = False) -> str:
        roles = product.get("roles") or []
        if not offlist and "top10_revenue" in roles:
            return f"主榜 #{product['subgenre_rank']}" if product.get("subgenre_rank") is not None else "主榜"
        if product.get("is_new_release") or "new_release" in roles:
            if offlist:
                return "近一年新品"
            return f"新品 #{product['new_release_rank']}" if product.get("new_release_rank") is not None else "新品"
        if "whitelist_exception" in roles:
            return "白名单特例"
        if "download_supplement" in roles:
            return "下载增补"
        return f"#{product['subgenre_rank']}" if not offlist and product.get("subgenre_rank") is not None else "报告样本"

    def _orth_axis_label(tp: dict, current_axis: str) -> str:
        other_axis = "presentation" if current_axis == "theme_primary" else "theme_primary"
        for t in tp.get("tags") or []:
            other_tid = t.get("tag_id")
            slot = t.get("slot") or (vocab_map.get(other_tid) or {}).get("axis")
            if slot == other_axis:
                entry = vocab_map.get(other_tid)
                return entry["label_zh"] if entry else str(other_tid or "—")
        return "—"

    def _narrative_summary(tp: dict) -> str:
        intensity = str(tp.get("narrative_intensity") or "").strip()
        motif = str(tp.get("narrative_motif") or "").strip()
        if intensity and motif:
            return f"{intensity} · {motif}"
        return intensity or motif or "—"

    def _render_cell_detail_item(product: dict, current_axis: str, *, is_waist: bool = False,
                                 drill_group: str = "") -> str:
        uid = str(product["unified_app_id"])
        tp = tag_prod_map.get(uid) or {}
        vs_val = str(tp.get(vs_field) or "").strip() or "—"
        orth_label = _orth_axis_label(tp, current_axis) if show_presentation else ""
        narrative_text = _narrative_summary(tp)
        attrs = ""
        offlist = not is_waist and drill_group == "offlist"
        if is_waist:
            w_rank = product.get("subgenre_rank")
            rank_badge = f"#{w_rank}" if w_rank is not None else "—"
            if current_axis == "presentation":
                rank_badge = f"腰部 #{w_rank}" if w_rank is not None else "腰部"
            head_parts = (
                f'<span class="rank-badge">{esc(rank_badge)}</span> '
                f'<span class="cd-waist-name">{esc(product["app_name"])}</span>'
            )
        else:
            rank_badge = _report_role_badge(product, offlist=offlist)
            name = product["app_name"]
            pub = _publisher_name(product)
            if drill_group:
                attrs = f' data-product-id="{esc(uid)}"'
            if drill_group == "ranked":
                rank = int(product["subgenre_rank"])
                attrs += f' data-rank="{rank}"'
                rank_badge = f"#{rank}"
            if offlist:
                name, pub, vs_val, orth_label, narrative_text = [
                    re.sub(r"(?<!&)#(?=\d)", "", value)
                    for value in (name, pub, vs_val, orth_label, narrative_text)
                ]
            pub_html = f' <span class="cd-pub">{pub}</span>' if pub else ""
            rev_tok = midx.total_tok(
                "product", product["entity_id"], "revenue",
                divisor=1_000_000 if not drill_group else 1, suffix="M USD" if not drill_group else "USD",
            )[0]
            head_parts = (
                f'<span class="rank-badge">{esc(rank_badge)}</span> '
                f'{_product_link(product, display=name)}{pub_html} '
                f'<span class="cd-rev">{rev_tok}</span>'
            )
        orth_tag = f'<span class="cd-orth-tag">{esc(orth_label)}</span>' if show_presentation else ""
        fusion_html = []
        if current_axis != "presentation":
            for tid in _fusion_tag_ids(tp):
                if tid not in vocab_map:
                    continue
                annotation = cross_genre_by_scope.get((product.get("primary_subgenre"), tid))
                badge = annotation["detail_badge"] if annotation else ""
                label = vocab_map[tid]["label_zh"]
                if offlist:
                    badge, label = (re.sub(r"(?<!&)#(?=\d)", "", value) for value in (badge, label))
                if annotation:
                    fusion_html.append(_cross_genre_badge(tid, badge))
                fusion_html.append(_render_tag_pill(tid, label, "fusion_secondary"))
        return (
            f'<li{attrs}>'
            f'<div class="cd-item-main">{head_parts}</div>'
            f'<div class="cd-item-meta">'
            f'<span class="cd-venue-skin"><small>{esc(vs_label)}</small>{esc(vs_val)}</span>'
            f'{orth_tag}{"".join(fusion_html)}'
            f'<span class="cd-narrative">{esc(narrative_text)}</span>'
            f'</div>'
            f'</li>'
        )

    def _render_matrix_exemplar(exemplar: dict, *, prefer_new: bool = False) -> str:
        product = all_prod_by_uid.get(str(exemplar.get("unified_app_id")))
        name = product["app_name"] if product else exemplar.get("app_name", "")
        if product:
            return _product_link(product, prefer_new=prefer_new, display=name, short=True, title=True)
        return f'<span title="{esc(name)}">{esc(clean_item_name(name, 22))}</span>'

    def _render_matrix_rows(rows: list[dict], columns: list[str], matrix_cols: int,
                            *, scene_preview: bool = False) -> str:
        out = []
        for r in rows:
            tid = r["tag_id"]
            tag_entry = vocab_map[tid]
            axis = tag_entry["axis"]
            tag_label_zh = r.get("label_zh") or tag_entry["label_zh"]
            if axis == "theme_primary":
                parent_lbl = parent_labels.get(_matrix_parent_domain(tid))
                full_tag_label = f"{parent_lbl} › {tag_label_zh}" if parent_lbl else tag_label_zh
            else:
                full_tag_label = tag_label_zh
            report_hits = sum(int(((r.get("cells") or {}).get(sg) or {}).get("count", 0)) for sg in enabled_sgs)
            pool_hits = pool_hit_counts.get(tid, 0)
            label_html = _render_tag_pill(tid, tag_label_zh, axis)
            if not report_hits and pool_hits:
                label_html += f' <span class="badge badge-muted">仅十一到三十名发现（发现池 {pool_hits} 款）</span>'
            scene_words = row_scene_words.get(tid)
            if axis == "theme_primary" and scene_words:
                chips = "".join(f'<span class="row-scene-chip">{esc(word)}</span>' for word in scene_words)
                label_html += f'<div class="row-scene-chips">{chips}</div>'
            tds = [f'<td>{label_html}</td>']
            detail_rows = []
            for sg_id in columns:
                c = r["cells"][sg_id]
                cnt = c["count"]
                revenue = c["revenue_6m_usd"]
                rev_m = revenue / 1_000_000
                cell_prods = report_cell_prods.get((tid, sg_id), [])
                waist_prods = [all_prod_by_uid[str(ref["unified_app_id"])] for ref in c.get("waist_products", [])]
                w_cnt = len(waist_prods)
                if cnt > 0:
                    if len(cell_prods) != cnt:
                        raise ValueError(f"matrix cell {tid}/{sg_id}: detail count {len(cell_prods)} != {cnt}")
                    rev_sum = Decimal("0")
                    for cp in cell_prods:
                        _, cp_rv = midx.total_tok("product", cp["entity_id"], "revenue")
                        if cp_rv is not None:
                            rev_sum += Decimal(str(cp_rv))
                    expected_rev = Decimal(str(c.get("revenue_6m_usd", 0)))
                    if abs(rev_sum - expected_rev) > Decimal("0.01"):
                        raise ValueError(f"matrix cell {tid}/{sg_id}: detail revenue {rev_sum} != {expected_rev}")
                detail_id = esc(f"cd-{tid}--{sg_id}")
                td = f'<td class="heat-{esc(c["heat_level"])}" data-subgenre="{esc(sg_id)}">'
                waist_class = " is-waist-only" if cnt == 0 and w_cnt else ""
                drill_open = f'<a class="cell-drill{waist_class}" href="#{detail_id}" aria-controls="{detail_id}">'
                drill_end = ' <span class="drill-arrow" aria-hidden="true"></span></a>'
                ex_links = "、".join(_render_matrix_exemplar(ex) for ex in c["exemplars"])
                exemplar_html = f'<br><small class="cell-exemplars">{ex_links}</small>' if ex_links else ""
                if axis == "theme_primary":
                    n, m = c["top30_count"], c["report_count"]
                    if not (n or m or revenue or c["offlist_report_products"] or w_cnt):
                        tds.append(f'{td}<span class="heat-absent" data-market-empty>—</span></td>')
                        continue
                    tds.append(
                        f'{td}<div data-capsule>{drill_open}TOP30 {n} 款（其中报告 {m} 款）{drill_end}</div>'
                        f'<span data-revenue data-metric data-metric-ref="matrix.{esc(tid)}.{esc(sg_id)}.revenue_6m_usd">'
                        f'US$ {revenue:,.2f}</span>{exemplar_html}</td>'
                    )
                    ranked_items = "".join(
                        _render_cell_detail_item(prod_by_uid[str(p["unified_app_id"])], axis, drill_group="ranked")
                        for p in c["report_products"]
                    )
                    offlist_items = "".join(
                        _render_cell_detail_item(prod_by_uid[str(p["unified_app_id"])], axis, drill_group="offlist")
                        for p in c["offlist_report_products"]
                    )
                    report_list_html = (
                        f'<ol class="cd-list" data-drill-ranked>{ranked_items}</ol>'
                        '<div data-drill-offlist><p class="cd-sec-title">TOP30 之外值得关注</p>'
                        f'<ul class="cd-list">{offlist_items}</ul></div>'
                    )
                    revenue_label = f"US$ {revenue:,.2f}"
                    waist_title = f"发现池第十一到三十名参照 {w_cnt} 款"
                else:
                    if not (cnt or w_cnt):
                        tds.append(f'{td}—</td>')
                        continue
                    if waist_class:
                        tds.append(f'{td}<span class="waist-only-summary">— {drill_open}腰部 {w_cnt}{drill_end}</span></td>')
                    else:
                        tds.append(
                            f'{td}<span class="cell-summary">{drill_open}{cnt} 款{drill_end} · ${rev_m:.1f}M</span>'
                            f'{exemplar_html}</td>'
                        )
                    report_list_html = (
                        '<ul class="cd-list">'
                        + "".join(_render_cell_detail_item(cp, axis) for cp in cell_prods)
                        + "</ul>"
                        if cnt > 0 else ""
                    )
                    revenue_label = f"${rev_m:.1f}M"
                    waist_title = f"发现池腰部参照 {w_cnt} 款"
                waist_block_html = (
                    '<div class="cd-waist-block">'
                    f'<p class="cd-waist-title">{waist_title}（单列参照，收入按报告名单核算）</p>'
                    '<ul class="cd-list is-waist">'
                    + "".join(_render_cell_detail_item(wp, axis, is_waist=True) for wp in waist_prods)
                    + "</ul></div>"
                    if w_cnt else ""
                )
                detail_rows.append(
                    f'<tr id="{detail_id}" class="cell-detail">'
                    f'<td colspan="{matrix_cols}" class="cell-detail-td"><div class="cd-inner">'
                    f'<div class="cd-head"><div><strong class="cd-title">{esc(full_tag_label)} × {esc(comparison_names[sg_id])}</strong> '
                    f'<span class="cd-meta">报告名单 {cnt} 款 · {revenue_label}</span></div>'
                    f'<a class="cd-close" href="#mx-r-{esc(tid)}">收起</a></div>'
                    f'{report_list_html}{waist_block_html}'
                    f'</div></td></tr>'
                )
            if opportunities_enabled:
                signal_code, signal_label = matrix_signals[tid]
                if signal_code != "derivative_ref" and not report_hits and pool_hits:
                    signal_code, signal_label = "niche_watch", sig_map["niche_watch"]
                main, opening, sub = signal_label.partition("（")
                signal_html = esc(main)
                if opening:
                    signal_html = f'<span class="sig-main">{signal_html}</span><span class="sig-sub">{esc(opening + sub)}</span>'
                tds.append(f'<td><span class="signal-badge sig-{esc(signal_code)}">{signal_html}</span></td>')
            if scene_preview:
                tds.append(f'<td>{_render_scene_preview(tid, scene_rows.get(tid, []), all_prod_by_uid)}</td>')
            out.append(f'<tr id="mx-r-{esc(tid)}" class="matrix-row" data-tag-id="{esc(tid)}">' + "".join(tds) + "</tr>")
            out.extend(detail_rows)
        return "".join(out)

    pair_block = ""
    if show_presentation and matrix["pairs"]:
        pair_rows = []
        for pair in matrix["pairs"]:
            exemplars = "、".join(_render_matrix_exemplar(p) for p in (pair.get("products") or [])[:4])
            pair_rows.append(
                f'<tr><td>{_render_tag_pill(pair["theme_tag_id"], pair["theme_label"], "theme_primary")}</td>'
                f'<td>{_render_tag_pill(pair["presentation_tag_id"], pair["presentation_label"], "presentation")}</td>'
                f'<td class="num">{pair["count"]}</td><td>{exemplars}</td></tr>'
            )
        pair_block = f"""<details class="info-fold"><summary>查看「主题材 × 呈现」二元组合频次对照表（{len(pair_rows)} 组）</summary>
    <div class="table-wrap"><table class="data-table"><thead><tr><th>主题材</th><th>呈现形式</th><th>命中款数</th><th>代表产品</th></tr></thead>
    <tbody>{''.join(pair_rows)}</tbody></table></div>
  </details>"""

    film_titles = {f["film_id"]: f["title_zh"] for f in films["films"]} if films is not None else {}
    opp_detail_cards = []
    for c in opps["cards"]:
        title_html, presentation_line, pills = _render_opportunity_labels(
            c, vocab_map, parent_labels, blacklist_cfg, show_presentation=show_presentation
        )
        cat_id, cat_label = _resolve_opportunity_category(c, opp_cat_map)
        if cat_id is None:
            cat_id = str(c.get("opportunity_type") or "unknown").strip()
            cat_label = cat_id
        mref_html = []
        for mr in (c["supply_gap_metrics"].get("metric_refs") or []):
            tok = metric_token(mr["json_pointer"], mr.get("match", {}), digits=mr.get("digits", 2),
                               divisor=mr.get("divisor", 1), suffix=mr.get("suffix", ""))
            label = _opportunity_candidate_text(mr.get("label")) or "参考指标"
            mref_html.append(f'<li>{esc(label)}：{tok}</li>')
        nr = c["new_release_validation"]
        benchmarks = c["benchmark_products"]
        new_refs = [
            ref if isinstance(ref, dict) else {"unified_app_id": ref}
            for ref in nr.get("linked_new_app_ids") or []
        ]
        categories = dict.fromkeys(
            all_prod_by_uid[str(ref["unified_app_id"])]["primary_subgenre"]
            for ref in [*benchmarks, *new_refs]
        )
        category_badges = "".join(f'<span class="badge">{esc(comparison_names[sg_id])}</span>' for sg_id in categories)
        benchmark_genres = "、".join(dict.fromkeys(comparison_names[ref["subgenre_id"]] for ref in benchmarks))
        benchmark_summary = f'{opportunity_summaries[c["opp_id"]]}标杆来自{benchmark_genres}。'
        benchmark_links = "、".join(_render_matrix_exemplar(ref) for ref in benchmarks)
        benchmark_row = f'<p><strong>标杆产品</strong>：{benchmark_links}</p>' if benchmark_links else ""
        new_links = "、".join(_render_matrix_exemplar(ref, prefer_new=True) for ref in new_refs)
        new_suffix = f" {new_links}" if new_links else ""
        derived_space_html = ""
        two_part_html = ""
        if cat_id == "cross_genre_derivative":
            derived_space = _opportunity_candidate_text(c.get("derived_merge_space"))
            if derived_space:
                derived_space_html = f'<p class="opp-space-line"><strong>衍生二合空间命题</strong>：{esc(derived_space)}</p>'
            two_part_html = _render_opportunity_sections(c, all_prod_by_uid)
        fit_li = _opportunity_candidate_items(_merge_fit_conditions(c))
        order_carrier = _opportunity_candidate_text(c.get("order_carrier"))
        order_carrier_block = (
            f'<div><strong>订单载体设想</strong><p>{esc(order_carrier)}</p></div>'
            if order_carrier else ""
        )
        waist_ce_items = []
        for ce in (c.get("merge_waist_counterexamples") or []):
            if not isinstance(ce, dict):
                continue
            ce_uid = str(ce.get("unified_app_id") or "").strip()
            ce_prod = all_prod_by_uid.get(ce_uid) if ce_uid else None
            if ce_prod is not None:
                ce_name_html = _product_link(ce_prod)
            else:
                ce_name_html = esc(str(ce.get("app_name") or ce_uid or "未登记产品").strip())
            ce_note = _opportunity_candidate_text(ce.get("note"))
            waist_ce_items.append(f'<li>{ce_name_html}：{esc(ce_note)}</li>' if ce_note else f'<li>{ce_name_html}</li>')
        waist_ce_li = "".join(waist_ce_items)
        cost_li = _opportunity_candidate_items(c["counterexamples_and_costs"])
        aud_raw = c.get("audience_fit_questions")
        if isinstance(aud_raw, list):
            aud_items = [str(x).strip() for x in aud_raw if isinstance(x, str) and x.strip()]
        elif isinstance(aud_raw, str) and aud_raw.strip():
            aud_items = [aud_raw.strip()]
        else:
            aud_items = []
        aud_li = _opportunity_candidate_items(aud_items)
        aud_block = f'<div><strong>欧美 35+ 女性受众契合疑问</strong><ul>{aud_li}</ul></div>' if aud_li else ""
        act_li = _opportunity_candidate_items(c["min_validation_actions"])
        angles_li = _opportunity_candidate_items(c.get("research_angles") or [])
        angles_block = f'<div><strong>用研调研方向建议</strong><ul>{angles_li}</ul></div>' if angles_li else ""
        film_row = ""
        if films is not None:
            film_links = " ".join(
                f'<a class="film-jump" href="#film-{esc(fid)}">影视借鉴：《{esc(film_titles[fid])}》</a>'
                for fid in c["linked_film_ids"]
            )
            film_row = f'<div class="film-link-row">{film_links}</div>'
        detail_card = (
            f'<article id="opp-{esc(c["opp_id"])}" class="opp-detail-card">'
            f'<div class="opp-detail-head"><span class="badge badge-opp badge-opp-{esc(cat_id)}">{esc(cat_label)}</span>'
            f'{category_badges}{title_html}</div>'
            f'{presentation_line}'
            f'<div class="pill-row">{pills}</div>'
            f'{derived_space_html}{two_part_html}'
            f'<p>{esc(benchmark_summary)}</p>'
            f'{benchmark_row}'
            + (f'<ul class="metric-ref-list">{"".join(mref_html)}</ul>' if mref_html else "")
            + f'<p class="nr-val"><strong>近一年新品表现</strong>：{esc(_opportunity_candidate_text(nr.get("note")))}{new_suffix}</p>'
            f'<details class="card-details"><summary>适配要点、主要风险与前置验证</summary>'
            f'<div class="opp-cols"><div><strong>合成适配要点</strong><ul>{fit_li}</ul></div>'
            f'{order_carrier_block}'
            f'<div><strong>合成腰部试水反例与主要风险</strong><ul>{waist_ce_li}{cost_li}</ul></div>'
            f'{aud_block}'
            f'<div><strong>立项前验证建议</strong><ol>{act_li}</ol></div>{angles_block}</div>'
            f'{film_row}</details></article>'
        )
        glued = _opportunity_benchmark_glue(benchmarks, all_prod_by_uid, tag_prod_map)
        if glued:
            body = _OpportunityCardText()
            body.feed(detail_card)
            body.close()
            if match := glued.search("".join(body.parts)) or glued.search(" ".join(body.parts)):
                raise ValueError(f'机会卡 {c["opp_id"]}：合并正文包装名与产品名粘连「{match[0]}」')
        opp_detail_cards.append(detail_card)

    matrix_note = "（试点模式展示合成供给密度，其余三品类待全量扩充）" if preset == "pilot" else ""
    matrix_sample_intro = (
        f"本矩阵的 {len(prod_by_uid)} 款样本覆盖合成品类主榜前 10 与近一年新品的并集（试点模式不含下载增补位与白名单特例）。"
        if preset == "pilot" else
        f"本矩阵的 {len(prod_by_uid)} 款样本覆盖四品类主榜前 10、下载增补位、白名单特例与近一年新品的并集。"
    )
    matrix_sample = (
        matrix_sample_intro +
        "点击胶囊可在行下展开主榜前十报告产品与榜外报告产品的明细，查看具体包装和叙事信息。"
        "仅在发现池命中的词条保留观察行，旁注「仅十一到三十名发现」。"
    )
    if preset != "pilot":
        matrix_sample += comparison_scope_note
    signal_th = '<th>合成供给状态</th>' if opportunities_enabled else ""
    presentation_signal_note = (
        '呈现轴仅按报告名单适用后五档（供给充足〔合成扎堆／合成常规〕、供给不足〔合成空白／合成偏少〕、需求存疑〔样本待观察〕），不套用「仅作衍生参考」与单品「供给充足」。'
        if show_presentation else ""
    )
    matrix_signal_note = (
        '<p class="muted matrix-signal-note">合成供给状态判据（仅按报告名单核算，主题材按业态空间轨与对象操作轨分别判级）：'
        '<strong>仅作衍生参考</strong>指对象操作轨主题材（不论合成或他类命中多少），作为跨品类机制与体验参照不直接判作空白；'
        '<strong>供给不足（合成空白）</strong>指业态空间轨合成 0 款，其余三类合计至少 2 款且近 6 个月 ST 净收入合计至少 2,000 万美元；'
        '<strong>供给不足（合成偏少）</strong>指业态空间轨合成 1 款（非主榜前 10 单品）且其余三类合计至少 2 款；'
        '<strong>供给充足</strong>指业态空间轨合成仅命中 1 款且该单品已入合成主榜前 10（合成主榜前 10 单品验证）；'
        '<strong>供给充足（合成常规／合成扎堆）</strong>分别指合成命中 2 款、3 款及以上；'
        '<strong>需求存疑（样本待观察）</strong>指业态空间轨未达上述验证门槛（含仅十一到三十名发现观察行），'
        '他类尚未跑通，不直接作蓝海推荐。'
        f'{presentation_signal_note}</p>'
    ) if opportunities_enabled else ""
    domain_order = [d["id"] for d in blacklist_cfg["primary_domains"]]

    def _render_matrix_table(table_id: str, axis_attr: str, caption: str, rows: list[dict],
                             *, track: str = "", note: str = "") -> str:
        columns = [
            sg for sg in enabled_sgs
            if any(c["count"] > 0 or c["revenue_6m_usd"] > 0 or c["waist_products"]
                   or c.get("top30_count", 0) > 0 or c.get("report_count", 0) > 0
                   or c.get("offlist_report_products") for c in (row["cells"][sg] for row in rows))
        ]
        scene_preview = track == "object_operation"
        matrix_cols = 1 + len(columns) + int(opportunities_enabled) + int(scene_preview)
        subgenre_th = "".join(f'<th data-subgenre="{esc(sg)}">{esc(comparison_names[sg])}</th>' for sg in columns)
        scene_th = "<th>场景标签</th>" if scene_preview else ""
        body = []
        if track:
            theme_groups = defaultdict(list)
            for row in rows:
                pd = _matrix_parent_domain(row["tag_id"])
                theme_groups[pd].append(row)
            for pd in (*domain_order, *(pd for pd in theme_groups if pd not in domain_order)):
                if pd not in theme_groups:
                    continue
                if pd in parent_labels:
                    badge = (
                        ' <span class="badge badge-muted domain-no-anchor">本期无场所锚点</span>'
                        if track == "object_operation" and pd not in venue_domains else ""
                    )
                    body.append(
                        f'<tr class="group-divider"><td colspan="{matrix_cols}">'
                        f'{esc(parent_labels[pd])}{badge}</td></tr>'
                    )
                body.append(_render_matrix_rows(theme_groups[pd], columns, matrix_cols, scene_preview=scene_preview))
        else:
            body.append(_render_matrix_rows(rows, columns, matrix_cols))
        note_html = f'<p class="muted matrix-table-note">{esc(note)}</p>' if note else ""
        return (
            '<div class="table-wrap matrix-wrap">'
            f'<table id="{table_id}" class="data-table matrix-table" {axis_attr}>'
            f'<caption>{caption}</caption>'
            f'<thead><tr><th>标签</th>{subgenre_th}{signal_th}{scene_th}</tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table>{note_html}</div>'
        )

    matrix_denominator_note = (
        "胶囊「TOP30 N 款（其中报告 M 款）」中，N 合计主榜前十报告产品与发现池第十一至第三十名的非报告产品。"
        "M 为 N 内已入报告名单的前十款数。"
        + ("近 6 个月 ST 净收入按完整报告名单核算，含 TOP30 之外的近一年新品（试点模式不含下载增补位、白名单特例与合成供给状态列）。"
           if preset == "pilot" else
           "近 6 个月 ST 净收入与合成供给状态按完整报告名单核算，含 TOP30 之外的新品、下载增补位与白名单特例。")
    )
    matrix_tables = []
    for letter, track, title in (
        ("a", "venue_loop", "有明确的经营建设或养成要素的游戏"),
        ("b", "object_operation", "有明确的重复操作对象但无明确外围场景的游戏"),
    ):
        caption = f'<span class="mx-cap-no">表 2.1{letter}</span><span class="mx-cap-title">{title}</span>'
        rows = [row for row in matrix["theme_rows"] if row["naming_track"] == track]
        note = matrix_denominator_note
        if track == "object_operation":
            note += "场景标签为 AI 发散成果，仅供参考。"
        matrix_tables.append(_render_matrix_table(f"matrix-21{letter}", f'data-matrix-table="{track}"',
                                                  caption, rows, track=track, note=note))
    if show_presentation and matrix["presentation_rows"]:
        matrix_tables.append(_render_matrix_table("matrix-presentation", 'data-axis="presentation"',
                                                  "呈现轴（Presentation）", matrix["presentation_rows"]))

    opp_block = "".join(opp_detail_cards) if opportunities_enabled else _opportunity_placeholder(preset_cfg, bool(open_l2))
    opp_intro = (
        '<p class="muted">围绕合成立项筛选供给不足或已获跨品类验证的一级 › 二级题材，供用研团队锁定下一步具体调研方向。</p>'
        if opportunities_enabled else ""
    )

    def pause_notes(entries, paused_content):
        notes = []
        for gap in entries:
            reason = gap.get("missing_evidence")
            if not _is_nonempty_gap_value(reason):
                claims = gap.get("affected_claim_types")
                reason = claims if _is_nonempty_gap_value(claims) else "缺项未声明受影响的判断。"
            scope = gap.get("allowed_release_scope")
            details = " ".join(
                _gap_cell(_gap_value_with_names(value, all_prod_by_uid))
                for value in (reason, scope) if _is_nonempty_gap_value(value)
            )
            notes.append(f'<p class="muted">缺项 {esc(gap["gap_id"])} 暂停发布{paused_content}。{details}</p>')
        return "".join(notes)

    presentation_pause = (
        pause_notes(presentation_gaps, "呈现矩阵、主题材 × 呈现组合及建议呈现") if presentation_enabled else ""
    )
    opportunity_pause = pause_notes(core_gaps, "机会卡与矩阵供给信号")
    matrix_axes = "按主题材与呈现两段" if show_presentation else "按主题材"
    sec2_html = f"""<section id="sec-matrix" class="dash-section">
  <h2>2. 标签分布矩阵与立项方向</h2>
  <h3 class="subsec-title">2.1 跨品类标签供给矩阵</h3>
  <p class="muted">{matrix_axes}展示各品类覆盖度与 6 个月 ST 净收入合计{esc(matrix_note)}。</p>
  {presentation_pause}
  {''.join(matrix_tables)}
  <p class="muted">{matrix_sample}</p>
  {matrix_signal_note}
  {pair_block}
  <h3 class="subsec-title">2.2 立项方向候选</h3>
  {opp_intro}
  {opportunity_pause}
  <div class="opp-detail-grid">{opp_block}</div>
</section>"""

    # Section 5: Film Narrative References
    sec5_html = ""
    if films is not None:
        opp_title_map = {c["opp_id"]: _opportunity_title(c, vocab_map, parent_labels, blacklist_cfg) for c in opps["cards"]}
        film_cards = []
        for f in films["films"]:
            if preset == "pilot" and f.get("anchor_type") == "tag_fact":
                tag_id = _film_tag_id(f)
                anchor_html = (
                    '<span class="badge badge-muted">高频现状对照·非立项推荐</span>'
                    f'<a class="badge" href="#tag-{esc(tag_id)}">现状标签：{esc(vocab_map[tag_id]["label_zh"])}</a>'
                )
                hook_label = "现状对照点"
            else:
                oid = f["linked_opportunity_id"]
                anchor_html = f'<a class="badge badge-opp" href="#opp-{esc(oid)}">挂钩：{esc(opp_title_map[oid])}</a>'
                hook_label = "可借用叙事结构"
            cites = " ".join(f'[[cite {sid}]]' for sid in f["evidence_source_ids"])
            p1 = f["plot_paragraphs"][0]
            all_paras = "".join(f'<p>{esc(para)}</p>' for para in f["plot_paragraphs"])
            film_cards.append(
                f'<article id="film-{esc(f["film_id"])}" class="film-card">'
                f'<div class="film-head"><h3>《{esc(f["title_zh"])}》（{f["release_year"]}） '
                f'<small><i>{esc(f.get("title_orig", ""))}</i></small></h3>{anchor_html}</div>'
                f'<p class="film-hook"><strong>{hook_label}</strong>：{esc(f["narrative_hook"])}</p>'
                f'<p class="film-preview">{esc(p1[:110])}…</p>'
                f'<details class="card-details"><summary>展开完整剧情介绍（共 {len(f["plot_paragraphs"])} 段）</summary>'
                f'{all_paras}<div class="film-cite">剧情来源：{cites}</div></details></article>'
            )
        film_scope = "按高频现状标签选片" if preset == "pilot" else "按机会卡挂钩选片"
        sec5_html = f"""<section id="sec-films" class="dash-section">
  <h2>5. 影视参考</h2>
  <p class="muted">{film_scope}（欧美高知名度剧影优先），每部提供 2–3 段完整剧情介绍与来源。</p>
  <div class="film-grid">{''.join(film_cards)}</div>
</section>"""

    # Section 6: Controlled Vocabulary, Blind QC & Statistical Scope Appendix
    tag_to_prods = defaultdict(list)
    seen_tag_prod_uids: set[tuple[str, str]] = set()
    for tp in corpus["products"]:
        uid = str(tp["unified_app_id"])
        rp = prod_by_uid.get(uid)
        if not rp:
            continue
        for t in _dedup_product_tags(tp.get("tags")):
            tid = t["tag_id"]
            if (tid, uid) not in seen_tag_prod_uids:
                seen_tag_prod_uids.add((tid, uid))
                tag_to_prods[tid].append(rp)

    def _format_vocab_examples(examples) -> str:
        if not isinstance(examples, list):
            return str(examples)
        formatted = []
        for example in examples:
            if isinstance(example, str):
                formatted.append(example)
                continue
            uid = example.get("unified_app_id")
            product = all_prod_by_uid.get(str(uid))
            name = product["app_name"] if product is not None else (example.get("app_name") or "未登记产品")
            quote = example.get("evidence_quote")
            details = " ".join(part for part in (example.get("reason"), f'原文「{quote}」' if quote else "") if part)
            if name and details:
                formatted.append(f"{name}：{details}")
            else:
                formatted.append(str(name or details))
        return "；".join(formatted)

    vocab_cards = []
    for v in corpus["vocab"]:
        tid = v["tag_id"]
        inc = _format_vocab_examples(v["include_examples"])
        exc = _format_vocab_examples(v["exclude_examples"])
        backlinks = "、".join(_product_link(p) for p in tag_to_prods.get(tid, []))
        if not backlinks:
            pool_hits = pool_hit_counts.get(tid, 0)
            backlinks = (f"报告池暂无命中（发现池命中 {pool_hits} 款）" if pool_hits else "暂无命中")
        vocab_cards.append(
            f'<article id="tag-{esc(tid)}" class="vocab-card">'
            f'<div class="vocab-head"><span class="tag-pill axis-{esc(v["axis"])}">{esc(v["label_zh"])}</span>'
            f'<code>{esc(tid)}</code><small>{esc(v["label_en"])}</small></div>'
            f'<p>{esc(v["definition"])}</p>'
            f'<div class="vocab-rules"><span><strong>纳入例</strong>：{esc(inc)}</span> · <span><strong>排除例</strong>：{esc(exc)}</span></div>'
            f'<div class="vocab-links"><strong>命中产品</strong>：{backlinks}</div></article>'
        )

    qc_sum = corpus["qc_summary"]
    qc_thresholds = blacklist_cfg["mode_thresholds"][preset]
    qc_metrics = (
        ("主题材一致率", "theme_primary_agreement", "theme_primary_agreement_min"),
        ("呈现一致率", "presentation_agreement", "presentation_agreement_min"),
        ("融合一致率", "fusion_agreement", None),
        ("叙事强度一致率", "narrative_intensity_agreement", None),
        ("Jaccard 重叠率", "mean_tag_set_overlap", "tag_set_overlap_min"),
    )
    qc_readings = []
    for label, key, threshold_key in qc_metrics:
        if key == "presentation_agreement" and not presentation_enabled:
            qc_readings.append(f'{label}：<strong>未启用</strong>')
            continue
        value = qc_sum.get(key)
        reading = f"{value:.1%}" if value is not None else "—"
        threshold = f"（门槛 ≥{qc_thresholds[threshold_key]:.0%}）" if threshold_key else ""
        qc_readings.append(f'{label}：<strong>{reading}</strong>{threshold}')

    unit_agreement = qc_sum.get("visual_unit_agreement")
    if unit_agreement is not None:
        qc_readings.append(f'判定单元一致率 <strong>{unit_agreement:.1%}</strong>')
    unit_distribution = qc_sum.get("visual_unit_distribution") or {}
    unit_labels = {
        "board_and_scene_pair": "棋盘与主场景",
        "gameplay_board": "实机棋盘",
        "main_scene": "实机主场景",
        "promo_or_portrait_only": "仅有宣传图或立绘",
    }
    unit_readings = []
    for side, label in (("primary", "主判"), ("blind", "盲测")):
        counts = unit_distribution.get(side)
        if counts is not None:
            total = sum(counts.values())
            readings = "、".join(
                f"{unit_label} {counts[unit]} 个（{counts[unit] / total:.1%}）"
                for unit, unit_label in unit_labels.items() if total and unit in counts
            )
            unit_readings.append(f'<li>{label} · {readings or "无样本"}</li>')
    unit_distribution_html = (
        f'<div class="sub-block"><strong>判定单元分布</strong><ul>{"".join(unit_readings)}</ul></div>'
        if unit_readings else ""
    )

    qc_axes = (("theme", "主题材"), ("presentation", "呈现"), ("fusion", "融合"),
               ("narrative_intensity", "叙事强度"))
    if not presentation_enabled:
        qc_axes = tuple(axis for axis in qc_axes if axis[0] != "presentation")

    def _qc_label(value) -> str:
        return esc(vocab_map.get(value, {}).get("label_zh", value) if value is not None else "—")

    qc_rows = []
    for comparison in qc_sum.get("comparisons") or []:
        axis_cells = []
        matches = []
        for key, _ in qc_axes:
            primary = _qc_label(comparison.get(f"primary_{key}"))
            blind = _qc_label(comparison.get(f"blind_{key}"))
            axis_cells.append(f'<td>{primary} / {blind}</td>')
            matches.append(comparison.get(f"{key}_match"))
        if "narrative_match" in comparison:
            matches.append(comparison["narrative_match"])
        verdict = "分歧" if False in matches else "缺项" if None in matches else "一致"
        overlap = comparison.get("set_overlap")
        qc_rows.append(
            f'<tr><td>{esc(comparison["app_name"])}</td>{"".join(axis_cells)}'
            f'<td>{verdict}</td><td class="num">{f"{overlap:.1%}" if overlap is not None else "—"}</td></tr>'
        )
    qc_headers = "".join(f'<th>{label}(主/盲)</th>' for _, label in qc_axes)

    qc_collision_labels = {"theme_primary": "主题材", "presentation": "呈现", "fusion_secondary": "融合",
                           "narrative_intensity": "叙事强度", "narrative_motif": "叙事类型"}
    collision_items = []
    for axis, pairs in (qc_sum.get("colliding_pairs_by_axis") or {}).items():
        if pairs and (presentation_enabled or axis != "presentation"):
            pair_info = "、".join(
                f'{" ↔ ".join(_qc_label(value) for value in pair.split(" <-> "))}（{esc(count)} 次）'
                for pair, count in pairs.items()
            )
            collision_items.append(f'<li><strong>{esc(qc_collision_labels.get(axis, axis))}</strong>：{pair_info}</li>')
    collision_html = (
        f'<div class="sub-block"><strong>各轴易混词对</strong><ul>{"".join(collision_items)}</ul></div>'
        if collision_items else '<p class="muted">无易混词对记录。</p>'
    )
    comp_by_uid = {}
    comp_by_name_list: dict[str, list[dict]] = defaultdict(list)
    for c in (qc_sum.get("comparisons") or []):
        if not isinstance(c, dict):
            continue
        cuid = c.get("unified_app_id")
        if cuid is not None and str(cuid).strip():
            comp_by_uid[str(cuid).strip()] = c
        cname = c.get("app_name")
        if isinstance(cname, str) and cname.strip():
            comp_by_name_list[cname.strip()].append(c)
    comp_by_name = {
        name: items[0]
        for name, items in comp_by_name_list.items()
        if len(items) == 1
    }
    adj_items = []
    for a in (corpus.get("adjudications") or []):
        if not isinstance(a, dict):
            continue
        uid_val = a.get("unified_app_id")
        uid_str = str(uid_val).strip() if uid_val is not None and str(uid_val).strip() else ""
        aname = str(a.get("app_name") or "").strip()
        if uid_str:
            comp = comp_by_uid.get(uid_str)
        elif aname:
            comp = comp_by_name.get(aname)
        else:
            comp = None
        app_display = (
            aname
            or (all_prod_by_uid.get(uid_str, {}).get("app_name") if uid_str else "")
            or (comp.get("app_name") if isinstance(comp, dict) else "")
            or "未登记产品"
        )
        note_text = str(a.get("note") or "")
        while True:
            stripped = _FACT_PREFIX_BLOCK_RE.sub("", note_text, count=1)
            if stripped == note_text:
                break
            note_text = stripped
        note_text = note_text.lstrip()
        prefix = _adjudication_fact_prefix(comp, vocab_map)
        if prefix:
            note_text = f"{prefix}{note_text}"
        adj_items.append(f'<li><strong>{esc(app_display)}</strong>：{esc(note_text)}</li>')
    adj_rows = "".join(adj_items)
    gap_table = '<p class="muted">无登记缺口</p>'
    if gaps:
        gap_headers = "".join(f"<th>{label}</th>" for _, label in GAP_COLUMNS)
        gap_rows = "".join(
            "<tr>" + "".join(
                f"<td>{_resolve_gap_cell(gap, field, all_prod_by_uid, comparison_names)}</td>"
                for field, _ in GAP_COLUMNS
            ) + "</tr>"
            for gap in gaps
        )
        gap_table = (f'<div class="table-wrap"><table class="data-table"><thead><tr>{gap_headers}</tr></thead>'
                     f'<tbody>{gap_rows}</tbody></table></div>')

    covered_products = sum(covered for _, covered in screenshot_evidence.values())
    pool_size = len(prod_by_uid)
    coverage_pct = f"{covered_products / pool_size:.1%}".replace(".0%", "%") if pool_size else "—"
    sources_summary = "请先展开数据来源，再查看引用" if script_mode == "zero_js" else "查看详情"
    appendix_html = f"""<section id="sec-appendix" class="dash-section">
  <h2>附录</h2>
  <h3>附录一、标签词表</h3>
  <div class="vocab-grid">{''.join(vocab_cards)}</div>
  <h3>附录二、打标复核与职责声明</h3>
  <p class="scope-pill">{esc(qc_sum['protocol_disclosure'])}</p>
  <p>script_gate_receipt 由脚本写入、记录验真命令与退出码，signoff_note 由签字人写入、记录业务裁决与依据。</p>
  {unit_distribution_html}
  <p>抽检样本：{qc_sum['sample_evaluated']} 款 · {' · '.join(qc_readings)}。</p>
  <details class="info-fold"><summary>展开抽检逐款明细与裁决记录</summary>
    <div class="table-wrap"><table class="data-table"><thead><tr><th>产品</th>{qc_headers}<th>全轴判定</th><th>Jaccard 重叠率</th></tr></thead>
    <tbody>{''.join(qc_rows)}</tbody></table></div>
    {collision_html}
    {f'<ul>{adj_rows}</ul>' if adj_rows else '<p class="muted">本次无额外分歧裁决记录。</p>'}
  </details>
  <h3>附录三、统计口径与实机图覆盖率</h3>
  <div class="scope-box">
    <p>实机图覆盖率 {covered_products}/{pool_size}（{coverage_pct}）。</p>
    <ul>
      <li><strong>两个统计窗口</strong>。市场规模与增量使用近 6 个完整自然月，增量按窗内后 3 个月减前 3 个月计算。新品首发资格按运行日滚动近 1 年核验，起止日期均计入。若在 2 月 29 日运行，起点取上一年 2 月 28 日。首发晚于市场统计窗末日的合格新品因缺完整月数据，暂不参与增量排名。</li>
      <li><strong>画风判定单元</strong>。按第 1 至第 5 张的顺序扫描所有已取得的商店截图。合成和三消优先找棋盘与主场景，以棋盘和核心交互物件为主，主场景用于核验。混变益智优先看实机棋盘，模拟经营优先看实机主场景。缺少配对画面时注明原因，单边截图最高为中置信度。补证后仍无实机图的样本只记低置信度，不计入画风占比。</li>
      <li><strong>画风占比与一致率</strong>。报告画风占比前先列判定单元分布，跨产品只在相同判定单元内比较。盲测按同一规则独立选图，一致率衡量同一词表下的标注稳定性。判定单元有分歧时交终裁。</li>
      <li><strong>收入与下载来源</strong>：全部市场大盘、榜单、近似 RPD 与环比均由 Sensor Tower 双端合并估算算出，为扣除平台分成后的应用内购净收入估算，不含广告变现（IAA）及站外网页充值；若与未扣渠道分成的毛流水口径横向对照，通常存在约三成渠道分成差异。</li>
      <li><strong>地理与商店覆盖</strong>：采用 Sensor Tower 全球口径（App Store + Google Play，包含中国大陆 iOS，不含中国大陆第三方安卓商店与小游戏）。纯中国大陆 iOS 发行产品已在产品卡展开层单独注记。</li>
      <li><strong>隔离与去重原则</strong>：{GAMEPLAY_MARKET_SCOPE}下载增补位与单列特例不计入对应品类的市场 CR10 分母。</li>
    </ul>
  </div>
  <h3>附录四、数据来源</h3>
  <details id="sources-fold" class="info-fold">
    <summary>{sources_summary}</summary>
    <section id="sources" class="sources-grid">[[sources]]</section>
  </details>
  <h3>附录五、缺项登记</h3>
  {gap_table}
</section>"""

    inline_script_tag = (
        f'\n<script data-approved-inline="dashboard-ui">\n{APPROVED_INLINE_JS}\n</script>'
        if script_mode == "whitelisted_inline_js" else ""
    )

    template_html = f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{esc(title)}</title>
  <style>[[style]]</style>
</head>
<body class="mode-{esc(preset)}">
  <div class="dash-layout">
    {sidebar_html}
    <main class="dash-main">
      {sec0_html}
      {sec1_html}
      {sec2_html}
      {sec3_html}
      {sec4_html}
      {sec5_html}
      {appendix_html}
    </main>
  </div>{inline_script_tag}
</body>
</html>
"""

    # Pre-render anchor closure & forbidden pattern audit
    checker = AnchorChecker(template_html)
    if checker.dup_ids:
        raise ValueError(f"duplicate HTML ids generated: {sorted(set(checker.dup_ids))}")
    missing_anchors = [a for a in set(checker.hrefs) if a not in checker.ids and not a.startswith("src-")]
    if missing_anchors:
        raise ValueError(f"unresolved internal anchors in compiled template: {sorted(missing_anchors)}")

    forbid_hits = scan_forbidden_patterns(template_html, workspace_cfg["sanitization_policy"]["forbidden_public_patterns"])
    if forbid_hits:
        raise ValueError(f"desensitization check failed on template: {forbid_hits[:5]}")

    tpl_path = out_dir / "research/report.template.html"
    tpl_path.write_text(template_html, encoding="utf-8")

    delivery_input = {
        "template": "report.template.html",
        "script_mode": script_mode,
        "results": {"market": "data/market_result.json"},
        "sources": merged_sources,
        "assets": assets_manifest,
        "charts": charts_manifest,
    }
    di_path = out_dir / "research/delivery-input.json"
    if not matrix_exists:
        matrix_json = json.dumps(matrix, ensure_ascii=False, indent=2, allow_nan=False)
        with matrix_path.open("x", encoding="utf-8") as matrix_file:
            matrix_file.write(matrix_json)
    write(di_path, delivery_input)

    print(json.dumps({
        "status": "compiled",
        "preset": preset,
        "script_mode": script_mode,
        "template": str(tpl_path),
        "delivery_input": str(di_path),
        "charts": len(charts_manifest),
        "icons": len(assets_manifest),
        "sources": len(merged_sources),
        "desensitization_hits": 0,
    }, ensure_ascii=False))
    return 0


def cmd_pack_bundle(args) -> int:
    workspace_cfg, _, _ = load_configs()
    out_dir = Path(args.out_dir).resolve()
    deliv_meta = read(out_dir / "research/delivery.json")
    deliverables = [Path(p) for p in deliv_meta.get("deliverables", [])]
    ext_html = next((p for p in deliverables if p.name.endswith(".html") and not p.name.endswith(".base64.html")), None)
    b64_html = next((p for p in deliverables if p.name.endswith(".base64.html")), None)
    if not ext_html or not b64_html or not ext_html.is_file() or not b64_html.is_file():
        raise ValueError("rendered HTML pair not found in research/delivery.json")

    patterns = workspace_cfg["sanitization_policy"]["forbidden_public_patterns"]
    all_hits = []
    for hp in (ext_html, b64_html):
        hits = scan_forbidden_patterns(hp.read_text(encoding="utf-8"), patterns)
        for h in hits:
            all_hits.append({"file": hp.name, **h})
    if all_hits:
        raise ValueError("post-render desensitization scan failed: " + json.dumps(all_hits[:5], ensure_ascii=False))

    max_mb = float(workspace_cfg["delivery_policy"].get("standalone_max_mb", 3.0))
    b64_mb = b64_html.stat().st_size / (1024 * 1024)
    if b64_mb > max_mb:
        raise ValueError(f"standalone HTML {b64_mb:.2f} MB exceeds limit {max_mb:.2f} MB")

    zip_name = ext_html.stem + workspace_cfg["delivery_policy"]["html_pair_naming"]["bundle_zip_suffix"]
    zip_path = out_dir / zip_name
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(ext_html, arcname=ext_html.name)
        img_dir = out_dir / "image"
        if img_dir.is_dir():
            for item in sorted(img_dir.rglob("*")):
                if item.is_file():
                    zf.write(item, arcname=item.relative_to(out_dir).as_posix())

    print(json.dumps({
        "status": "packed",
        "external_html": str(ext_html),
        "standalone_html": str(b64_html),
        "standalone_mb": round(b64_mb, 3),
        "bundle_zip": str(zip_path),
        "desensitization_hits": 0,
        "shortlink_notice": workspace_cfg["delivery_policy"]["shortlink_delivery_notice"],
    }, ensure_ascii=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Stage 4 dashboard compiler and bundle packager")
    sub = parser.add_subparsers(dest="command", required=True)

    p_b = sub.add_parser("build", help="Compile Stage 1-3 JSONs into research/report.template.html and delivery-input.json")
    p_b.add_argument("--out-dir", required=True)
    p_b.add_argument("--preset", choices=("pilot", "full"), default=None)
    p_b.add_argument("--script-mode", choices=("zero_js", "whitelisted_inline_js"), default=None)
    p_b.set_defaults(func=cmd_build)

    p_g = sub.add_parser("check-gaps", help="Validate the gap register and list open gaps")
    gap_input = p_g.add_mutually_exclusive_group(required=True)
    gap_input.add_argument("--gaps")
    gap_input.add_argument("--out-dir")
    p_g.set_defaults(func=cmd_check_gaps)

    p_p = sub.add_parser("pack-bundle", help="Run final HTML desensitization scan, size check and build _bundle.zip")
    p_p.add_argument("--out-dir", required=True)
    p_p.set_defaults(func=cmd_pack_bundle)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        return args.func(args)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        result = {"status": "failed", "reason": str(exc)}
        if args.command == "build":
            result["next_action"] = "请按失败原因核对报告目录和输入产物，修正后重新编译。"
        print(json.dumps(result, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
