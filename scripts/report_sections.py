"""Stage 4 report section renderers extracted from compile_report.py.

Pure module-level rendering functions and the explicit readonly RenderContext.
One-way dependency: compile_report imports this module; this module never imports compile_report.
"""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
import re

import common
from tag_qc import FACT_PREFIX_AXES, _adjudication_fact_prefix
from report_stage3 import (
    GAP_COLUMNS,
    SCENE_LEVELS,
    SCENE_SOURCE_ATTRS,
    SCENE_TEXT_FIELDS,
    _OpportunityCardText,
    _dedup_product_tags,
    _film_tag_id,
    _gap_cell,
    _gap_value_with_names,
    _is_nonempty_gap_value,
    _matrix_product_tags,
    _merge_fit_conditions,
    _opportunity_benchmark_glue,
    _opportunity_candidate_items,
    _opportunity_candidate_text,
    _opportunity_category_map,
    _opportunity_report_counts,
    _product_rev_sort_key,
    _resolve_gap_cell,
    _resolve_opportunity_category,
    _scene_level,
    esc,
    metric_token,
)

GAMEPLAY_MARKET_SCOPE = "玩法大盘为合成、三消、模拟经营三类之和。混变益智取产品模型与益智品类的交集，单列展示，不计入该合计。"
COMPARISON_SCOPE_NOTE = "混变益智与合成、三消、模拟经营维度正交，不与其余三类相加求和。"


@dataclass(frozen=True)
class RenderContext:
    """Readonly inputs for rendering the dashboard template."""

    subgenres_cfg: dict
    blacklist_cfg: dict
    preset: str
    preset_cfg: dict
    script_mode: str
    enabled_sgs: list[str]
    ref_sgs: list[str]
    opps: dict
    films: dict | None
    open_l2: list[dict]
    core_gaps: list[dict]
    presentation_gaps: list[dict]
    gaps: list[dict]
    opportunities_enabled: bool
    midx: object
    matrix: dict
    matrix_signals: dict
    roster: dict
    corpus: dict
    bundle_prod_map: dict
    merged_sources: dict
    vocab_map: dict
    parent_labels: dict
    tag_prod_map: dict
    all_prod_by_uid: dict
    prod_by_uid: dict
    pool_hit_counts: dict
    screenshot_evidence: dict
    all_sgs: list[str]
    comparison_names: dict
    opp_cat_map: dict
    prod_card_eids: set
    new_card_eids: set
    cross_genre_notes: dict
    cross_genre_card_badges: dict
    cross_genre_by_scope: dict
    charts_manifest: dict
    scene_rows: dict
    release_window_html: str
    retrieved_at: str
    title: str
    window: dict
    presentation_enabled: bool = False
    show_presentation: bool = False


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
    for(const card of cards) card.classList.toggle('is-filter-hidden', hide && !card.classList.contains('is-filtered-hit'));
    for(const panel of panels) panel.classList.toggle('is-filter-hidden', hide && !panel.querySelector('.is-filtered-hit'));
    for(const chart of charts) chart.classList.toggle('is-filter-hidden', hide);
  }
  function applyTagFilter(tagId){
    const active = Boolean(tagId);
    const total = cards.length;
    const matches = new Map();
    for(const card of cards){
      const hit = active && card.dataset.tags.split(',').includes(tagId);
      card.classList.toggle('is-filtered-hit', hit);
      card.classList.toggle('is-filter-dimmed', active && !hit);
      if(hit && (!matches.has(card.dataset.uid) || card.classList.contains('product-card'))) matches.set(card.dataset.uid, card);
    }
    for(const button of buttons){
      const on = button.dataset.tagId === tagId;
      button.classList.toggle('is-active', on);
      button.setAttribute('aria-pressed', String(on));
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
    status.textContent = active ? '已按标签筛选命中 ' + matches.size + ' 款 / 共 ' + total + ' 张，可勾选只看命中卡片' : '全部产品可见';
    hitsOnly.disabled = !active;
    updateVisibility();
  }
  for(const button of buttons) button.addEventListener('click', () => applyTagFilter(button.dataset.tagId));
  byId('js-filter-clear').addEventListener('click', () => { hitsOnly.checked = false; applyTagFilter(''); });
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
    if(hash.startsWith('#src-')){ const sources = byId('sources-fold'); if(sources) sources.open = true; }
    else if(hash.startsWith('#prod-') || hash.startsWith('#new-')){
      const target = byId(hash.slice(1));
      if(hitsOnly.checked && target?.classList.contains('is-filter-hidden')){ hitsOnly.checked = false; updateVisibility(); }
      const panel = target?.closest('.tab-panel');
      if(panel) byId('tab-radio-' + panel.id.slice(6)).checked = true;
    } else if(hash.startsWith('#cd-')) setCell(byId(hash.slice(1)), true);
  }
  document.addEventListener('click', event => {
    const link = event.target.closest('a[href^="#"]');
    if(link && !event.defaultPrevented && event.button === 0 && !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey) revealAnchor(link.hash);
  });
  window.addEventListener('hashchange', () => revealAnchor(location.hash));
  revealAnchor(location.hash);
  function sortBy(header){
    const col = parseInt(header.getAttribute('data-sort-col'), 10);
    const asc = header.getAttribute('data-sort-dir') !== 'asc';
    header.setAttribute('data-sort-dir', asc ? 'asc' : 'desc');
    header.setAttribute('aria-sort', asc ? 'ascending' : 'descending');
    const tbody = header.closest('table').querySelector('tbody');
    if(!tbody) return;
    const rows = Array.prototype.slice.call(tbody.querySelectorAll('tr'));
    rows.sort((a, b) => {
      const ac = a.children[col], bc = b.children[col];
      const av = ac ? (ac.getAttribute('data-sort-val') || ac.textContent || '') : '';
      const bv = bc ? (bc.getAttribute('data-sort-val') || bc.textContent || '') : '';
      const an = parseFloat(av), bn = parseFloat(bv);
      if(!isNaN(an) && !isNaN(bn)) return asc ? an - bn : bn - an;
      return asc ? av.localeCompare(bv) : bv.localeCompare(av);
    });
    for(const row of rows) tbody.appendChild(row);
  }
  for(const header of document.querySelectorAll('table.sortable-table th[data-sort-col]')){
    header.addEventListener('click', () => sortBy(header));
    header.addEventListener('keydown', event => {
      if(event.key === 'Enter' || event.key === ' ' || event.key === 'Spacebar'){ event.preventDefault(); sortBy(header); }
    });
  }
  const expandBtn = byId('js-expand-all'), collapseBtn = byId('js-collapse-all');
  if(expandBtn) expandBtn.addEventListener('click', () => { for(const d of document.querySelectorAll('main details')) d.open = true; });
  if(collapseBtn) collapseBtn.addEventListener('click', () => { for(const d of document.querySelectorAll('main details')) d.open = false; });
  window.addEventListener('beforeprint', () => {
    for(const d of document.querySelectorAll('details:not([open])')){ d.dataset.printFolded = '1'; d.open = true; }
  });
  window.addEventListener('afterprint', () => {
    for(const d of document.querySelectorAll('details[data-print-folded]')){ d.open = false; delete d.dataset.printFolded; }
  });
})();"""


# ---------------------------------------------------------------------------
# Shared HTML fragments and pure helpers
# ---------------------------------------------------------------------------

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
                               show_presentation: bool = False) -> tuple[str, str, str]:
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


def _split_fact_prefix_segments(text: str) -> list[str]:
    segments, buf, depth = [], [], 0
    for char in text:
        if char == "【":
            depth += 1
        elif char == "】":
            depth = max(0, depth - 1)
        if char == "；" and depth == 0:
            segments.append("".join(buf).strip())
            buf = []
            continue
        buf.append(char)
    if buf:
        segments.append("".join(buf).strip())
    return [segment for segment in segments if segment]


def _fact_prefix_segments(prefix: str) -> list[str]:
    if not common.is_valid_fact_prefix(prefix):
        return []
    inner = prefix.strip()[len(common.FACT_PREFIX):-1]
    return _split_fact_prefix_segments(inner)


def _is_conflict_axis_segment(segment: str) -> bool:
    return any(segment.startswith(f"{label} 主判") for _, label, _, _ in FACT_PREFIX_AXES)


def _appendix_fact_prefix(comp: dict | None, raw_prefix, vocab_map: dict) -> str:
    prefix = raw_prefix.strip() if isinstance(raw_prefix, str) else ""
    valid = common.is_valid_fact_prefix(prefix)
    if comp is None:
        return prefix if valid else ""
    expected_segments = _fact_prefix_segments(_adjudication_fact_prefix(comp, vocab_map, []))
    if valid:
        old_segments = _fact_prefix_segments(prefix)
        if all(segment in old_segments for segment in expected_segments):
            return prefix
        review_segments = [segment for segment in old_segments if not _is_conflict_axis_segment(segment)]
        segments = expected_segments + [segment for segment in review_segments
                                        if segment not in expected_segments]
    else:
        segments = expected_segments
    if not segments:
        return ""
    return common.FACT_PREFIX + "；".join(segments) + "】"


# ---------------------------------------------------------------------------
# Product card helpers
# ---------------------------------------------------------------------------

def _product_link(ctx: RenderContext, product: dict, *, prefer_new: bool = False,
                  display: str | None = None, short: bool = False, title: bool = False) -> str:
    """产品引用：目标卡片存在才出链接，否则渲染纯文本（避免指向不存在的锚点）。"""
    eid = product["entity_id"]
    raw = display if display is not None else product["app_name"]
    text = esc(common.clean_item_name(raw, 22)) if short else esc(raw)
    attrs = f' title="{esc(raw)}"' if title else ""
    if product.get("is_new_release") and eid in ctx.new_card_eids and (prefer_new or eid not in ctx.prod_card_eids):
        return f'<a href="#new-{esc(eid)}"{attrs}>{text}</a>'
    if eid in ctx.prod_card_eids:
        return f'<a href="#prod-{esc(eid)}"{attrs}>{text}</a>'
    return f'<span{attrs}>{text}</span>'


def _render_product_tag_pills(ctx: RenderContext, product: dict) -> str:
    pills = []
    for tag in _dedup_product_tags(product.get("tags")):
        tag_id, axis = tag["tag_id"], tag["slot"]
        entry = ctx.vocab_map[tag_id]
        parent_label = ctx.parent_labels.get(entry.get("parent_domain")) if axis == "theme_primary" else None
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


def _evidence_line(item: dict) -> str:
    return f'{esc(item["evidence_quote"])} [[cite {item["evidence_source_id"]}]]'


def _render_product_details(ctx: RenderContext, product: dict, tagged: dict) -> str:
    tags = "".join(
        f'<li><strong>{esc(ctx.vocab_map[tag["tag_id"]]["label_zh"])}</strong>'
        f'（{esc(tag["evidence_type"])}）：{_evidence_line(tag)}</li>'
        for tag in _dedup_product_tags(tagged.get("tags"))
    )
    narrative = "".join(
        f'<li>{esc(item["evidence_type"])}：{_evidence_line(item)}</li>'
        for item in (tagged.get("narrative_evidence") or [])
    )
    excluded = "".join(f'<li>{esc(x)}</li>' for x in (tagged.get("excluded_near_tags") or []))
    bundle_product = ctx.bundle_prod_map.get(str(product["unified_app_id"])) or {}
    ads = ((bundle_product.get("layer3_voices_and_ads") or {}).get("ad_slogans_marketing_only") or [])[:3]
    ad_html = "".join(
        f'<li><span class="badge badge-muted">买量素材·仅辅证</span> {esc(a["slogan"])}'
        + (f' [[cite {a["source_id"]}]]' if a.get("source_id") in ctx.merged_sources else "") + '</li>'
        for a in ads
    )
    geo = f'<li><strong>地区属性</strong>：{esc(product["geo_note"])}</li>' if product.get("cn_ios_only") else ""
    cross_genre_note = "".join(ctx.cross_genre_notes.get(str(product["unified_app_id"]), ()))
    dates = "".join(f'<li><strong>{label}</strong>：{esc(value)}</li>' for label, value in _launch_dates(product))
    shots, _ = ctx.screenshot_evidence[str(product["unified_app_id"])]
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
    one_liner = common.clean_item_name(tags[0]["evidence_quote"], 68) if tags else ""
    return f'<p class="card-brief">{esc(one_liner)}</p>' if one_liner else ""


# ---------------------------------------------------------------------------
# Matrix helpers
# ---------------------------------------------------------------------------

def _matrix_parent_domain(ctx: RenderContext, tid: str) -> str | None:
    pd = ctx.vocab_map[tid].get("parent_domain")
    legacy_domain_map = ctx.blacklist_cfg.get("legacy_domain_id_map") or {}
    return legacy_domain_map.get(pd, pd) if isinstance(pd, str) else None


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


def _orth_axis_label(ctx: RenderContext, tp: dict, current_axis: str) -> str:
    other_axis = "presentation" if current_axis == "theme_primary" else "theme_primary"
    for t in tp.get("tags") or []:
        other_tid = t.get("tag_id")
        slot = t.get("slot") or (ctx.vocab_map.get(other_tid) or {}).get("axis")
        if slot == other_axis:
            entry = ctx.vocab_map.get(other_tid)
            return entry["label_zh"] if entry else str(other_tid or "—")
    return "—"


def _narrative_summary(tp: dict) -> str:
    intensity = str(tp.get("narrative_intensity") or "").strip()
    motif = str(tp.get("narrative_motif") or "").strip()
    if intensity and motif:
        return f"{intensity} · {motif}"
    return intensity or motif or "—"


def _render_cell_detail_item(ctx: RenderContext, product: dict, current_axis: str, *, is_waist: bool = False,
                             drill_group: str = "", revenue_missing: bool = False) -> str:
    vs_policy = ctx.blacklist_cfg.get("venue_skin_policy") or {}
    vs_field = str(vs_policy.get("field_name") or "venue_skin")
    vs_label = str(vs_policy.get("display_label_zh") or "具体包装")
    uid = str(product["unified_app_id"])
    tp = ctx.tag_prod_map.get(uid) or {}
    vs_val = str(tp.get(vs_field) or "").strip() or "—"
    orth_label = _orth_axis_label(ctx, tp, current_axis) if ctx.show_presentation else ""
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
        if revenue_missing:
            rev_html = '<span class="cd-rev cd-rev-missing">收入未取到（见附录五缺项登记）</span>'
        else:
            rev_tok = ctx.midx.total_tok(
                "product", product["entity_id"], "revenue",
                divisor=1_000_000 if not drill_group else 1, suffix="M USD" if not drill_group else "USD",
            )[0]
            rev_html = f'<span class="cd-rev">{rev_tok}</span>'
        head_parts = (
            f'<span class="rank-badge">{esc(rank_badge)}</span> '
            f'{_product_link(ctx, product, display=name)}{pub_html} '
            f'{rev_html}'
        )
    orth_tag = f'<span class="cd-orth-tag">{esc(orth_label)}</span>' if ctx.show_presentation else ""
    fusion_html = []
    if current_axis != "presentation":
        for tid in _fusion_tag_ids(tp):
            if tid not in ctx.vocab_map:
                continue
            annotation = ctx.cross_genre_by_scope.get((product.get("primary_subgenre"), tid))
            badge = annotation["detail_badge"] if annotation else ""
            label = ctx.vocab_map[tid]["label_zh"]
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


def _render_matrix_exemplar(ctx: RenderContext, exemplar: dict, *, prefer_new: bool = False) -> str:
    product = ctx.all_prod_by_uid.get(str(exemplar.get("unified_app_id")))
    name = product["app_name"] if product else exemplar.get("app_name", "")
    if product:
        return _product_link(ctx, product, prefer_new=prefer_new, display=name, short=True, title=True)
    return f'<span title="{esc(name)}">{esc(common.clean_item_name(name, 22))}</span>'


def _cell_revenue_sum(midx, cell_prods: list[dict]) -> Decimal:
    rev_sum = Decimal("0")
    for cp in cell_prods:
        _, cp_rv = midx.total_tok("product", cp["entity_id"], "revenue")
        if cp_rv is not None:
            rev_sum += Decimal(str(cp_rv))
    return rev_sum


def _render_matrix_rows(ctx: RenderContext, rows: list[dict], columns: list[str], matrix_cols: int,
                        *, scene_preview: bool = False, report_cell_prods: dict,
                        row_scene_words: dict) -> str:
    out = []
    enabled_sgs = ctx.enabled_sgs
    sig_map = ctx.blacklist_cfg["opportunity_policy"]["matrix_signals"]
    for r in rows:
        tid = r["tag_id"]
        tag_entry = ctx.vocab_map[tid]
        axis = tag_entry["axis"]
        tag_label_zh = r.get("label_zh") or tag_entry["label_zh"]
        if axis == "theme_primary":
            parent_lbl = ctx.parent_labels.get(_matrix_parent_domain(ctx, tid))
            full_tag_label = f"{parent_lbl} › {tag_label_zh}" if parent_lbl else tag_label_zh
        else:
            full_tag_label = tag_label_zh
        report_hits = sum(int(((r.get("cells") or {}).get(sg) or {}).get("count", 0)) for sg in enabled_sgs)
        pool_hits = ctx.pool_hit_counts.get(tid, 0)
        label_html = _render_tag_pill(tid, tag_label_zh, axis)
        if not report_hits and pool_hits:
            label_html += f' <span class="badge badge-muted">仅十一到三十名发现（发现池 {pool_hits} 款）</span>'
        scene_words = row_scene_words.get(tid)
        if axis == "theme_primary" and scene_words:
            chip_cls = "row-scene-chip is-venue-skin-chip" if scene_preview else "row-scene-chip"
            prefix = '<span class="row-scene-chips-prefix">具体包装：</span>' if scene_preview else ""
            chips = "".join(f'<span class="{chip_cls}">{esc(word)}</span>' for word in scene_words)
            label_html += f'<div class="row-scene-chips">{prefix}{chips}</div>'
        tds = [f'<td>{label_html}</td>']
        detail_rows = []
        for sg_id in columns:
            c = r["cells"][sg_id]
            cnt = c["count"]
            revenue = c["revenue_6m_usd"]
            rev_m = revenue / 1_000_000
            cell_prods = report_cell_prods.get((tid, sg_id), [])
            waist_prods = [ctx.all_prod_by_uid[str(ref["unified_app_id"])] for ref in c.get("waist_products", [])]
            w_cnt = len(waist_prods)
            if cnt > 0:
                if len(cell_prods) != cnt:
                    raise ValueError(f"matrix cell {tid}/{sg_id}: detail count {len(cell_prods)} != {cnt}")
                rev_sum = _cell_revenue_sum(ctx.midx, cell_prods)
                expected_rev = Decimal(str(c.get("revenue_6m_usd", 0)))
                if abs(rev_sum - expected_rev) > Decimal("0.01"):
                    raise ValueError(f"matrix cell {tid}/{sg_id}: detail revenue {rev_sum} != {expected_rev}")
            detail_id = esc(f"cd-{tid}--{sg_id}")
            td = f'<td class="heat-{esc(c["heat_level"])}" data-subgenre="{esc(sg_id)}">'
            waist_class = " is-waist-only" if cnt == 0 and w_cnt else ""
            drill_open = f'<a class="cell-drill{waist_class}" href="#{detail_id}" aria-controls="{detail_id}">'
            drill_end = ' <span class="drill-arrow" aria-hidden="true"></span></a>'
            ex_links = "、".join(_render_matrix_exemplar(ctx, ex) for ex in c["exemplars"])
            exemplar_html = f'<br><small class="cell-exemplars">{ex_links}</small>' if ex_links else ""
            if axis == "theme_primary":
                n, m = c["top30_count"], c["report_count"]
                if not (n or m or revenue or c["offlist_report_products"] or w_cnt):
                    tds.append(f'{td}<span class="heat-absent" data-market-empty>—</span></td>')
                    continue
                covered = c.get("revenue_covered_count")
                cov_note = (f'<small class="rev-cov-note">（有效收入 {covered}/{cnt} 款）</small>'
                            if isinstance(covered, int) and covered < cnt else "")
                tds.append(
                    f'{td}<div data-capsule>{drill_open}收入榜样本 {n} 款（含前十报告 {m} 款）{drill_end}</div>'
                    f'<div class="cell-rev-line"><span class="cell-report-count">报告 {cnt} 款 · </span>'
                    f'<span data-revenue data-metric data-metric-ref="matrix.{esc(tid)}.{esc(sg_id)}.revenue_6m_usd">'
                    f'US$ {revenue:,.2f}</span>{cov_note}</div>{exemplar_html}</td>'
                )
                ranked_items = "".join(
                    _render_cell_detail_item(ctx, ctx.prod_by_uid[str(p["unified_app_id"])], axis,
                                             drill_group="ranked",
                                             revenue_missing="revenue_6m_usd" in p and p["revenue_6m_usd"] is None)
                    for p in c["report_products"]
                )
                offlist_items = "".join(
                    _render_cell_detail_item(ctx, ctx.prod_by_uid[str(p["unified_app_id"])], axis,
                                             drill_group="offlist",
                                             revenue_missing="revenue_6m_usd" in p and p["revenue_6m_usd"] is None)
                    for p in c["offlist_report_products"]
                )
                report_list_html = (
                    f'<ol class="cd-list" data-drill-ranked>{ranked_items}</ol>'
                    '<div data-drill-offlist><p class="cd-sec-title">其他报告席位</p>'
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
                    + "".join(_render_cell_detail_item(ctx, cp, axis) for cp in cell_prods)
                    + "</ul>"
                    if cnt > 0 else ""
                )
                revenue_label = f"${rev_m:.1f}M"
                waist_title = f"发现池腰部参照 {w_cnt} 款"
            waist_block_html = (
                '<div class="cd-waist-block">'
                f'<p class="cd-waist-title">{waist_title}（单列参照，收入按报告名单核算）</p>'
                '<ul class="cd-list is-waist">'
                + "".join(_render_cell_detail_item(ctx, wp, axis, is_waist=True) for wp in waist_prods)
                + "</ul></div>"
                if w_cnt else ""
            )
            detail_rows.append(
                f'<tr id="{detail_id}" class="cell-detail">'
                f'<td colspan="{matrix_cols}" class="cell-detail-td"><div class="cd-inner">'
                f'<div class="cd-head"><div><strong class="cd-title">{esc(full_tag_label)} × {esc(ctx.comparison_names[sg_id])}</strong> '
                f'<span class="cd-meta">报告名单 {cnt} 款 · {revenue_label}</span></div>'
                f'<a class="cd-close" href="#mx-r-{esc(tid)}">收起</a></div>'
                f'{report_list_html}{waist_block_html}'
                f'</div></td></tr>'
            )
        if ctx.opportunities_enabled:
            signal_code, signal_label = ctx.matrix_signals[tid]
            if signal_code != "derivative_ref" and not report_hits and pool_hits:
                signal_code, signal_label = "niche_watch", sig_map["niche_watch"]
            main, opening, sub = signal_label.partition("（")
            signal_html = esc(main)
            if opening:
                signal_html = f'<span class="sig-main">{signal_html}</span><span class="sig-sub">{esc(opening + sub)}</span>'
            supply_fact = r.get("merge_supply_fact") or {}
            fact_html = ""
            if isinstance(supply_fact, dict) and int(supply_fact.get("report_count") or 0) > 0:
                fact_rev = supply_fact.get("revenue_6m_usd")
                fact_rev_text = f"US$ {float(fact_rev):,.2f}" if isinstance(fact_rev, (int, float)) else "US$ —"
                fact_html = (f'<div class="sig-fact">合成报告 {int(supply_fact["report_count"])} 款'
                             f' · {esc(fact_rev_text)}</div>')
            tds.append(f'<td><span class="signal-badge sig-{esc(signal_code)}">{signal_html}</span>{fact_html}</td>')
        if scene_preview:
            tds.append(f'<td>{_render_scene_preview(tid, ctx.scene_rows.get(tid, []), ctx.all_prod_by_uid)}</td>')
        out.append(f'<tr id="mx-r-{esc(tid)}" class="matrix-row" data-tag-id="{esc(tid)}">' + "".join(tds) + "</tr>")
        out.extend(detail_rows)
    return "".join(out)


def _compute_report_cell_prods(ctx: RenderContext) -> dict:
    report_cell_prods = defaultdict(list)
    seen_report_cell_uids: set[tuple[str, str, str]] = set()
    for tp in ctx.corpus["products"]:
        uid = str(tp["unified_app_id"])
        rp = ctx.prod_by_uid.get(uid)
        if not rp:
            continue
        sg = rp["primary_subgenre"]
        for t in _matrix_product_tags(tp, ctx.presentation_enabled):
            tid = t["tag_id"]
            if (tid, sg, uid) not in seen_report_cell_uids:
                seen_report_cell_uids.add((tid, sg, uid))
                report_cell_prods[(tid, sg)].append(rp)
    for key in report_cell_prods:
        report_cell_prods[key].sort(key=lambda pr: _product_rev_sort_key(pr, ctx.midx))
    return report_cell_prods


def _compute_row_scene_words(ctx: RenderContext) -> dict:
    vs_policy = ctx.blacklist_cfg.get("venue_skin_policy") or {}
    vs_field = str(vs_policy.get("field_name") or "venue_skin")
    row_scene_words: dict[str, dict[str, None]] = defaultdict(dict)
    discovery_only_uids = (uid for uid in ctx.all_prod_by_uid if uid not in ctx.prod_by_uid)
    for uid in (*ctx.prod_by_uid, *discovery_only_uids):
        product = ctx.tag_prod_map.get(uid) or {}
        skin = str(product.get(vs_field) or "").strip()
        if not skin or skin == "—":
            continue
        for tag in _matrix_product_tags(product, ctx.presentation_enabled):
            tid = tag["tag_id"]
            if (ctx.vocab_map.get(tid) or {}).get("axis") == "theme_primary":
                row_scene_words[tid].setdefault(skin, None)
    return row_scene_words


def _compute_venue_domains(ctx: RenderContext) -> set:
    return {
        _matrix_parent_domain(ctx, row["tag_id"])
        for row in ctx.matrix["theme_rows"] if row["naming_track"] == "venue_loop"
    }


def _render_matrix_table(ctx: RenderContext, table_id: str, axis_attr: str, caption: str, rows: list[dict],
                         *, track: str = "", note: str = "", report_cell_prods: dict,
                         row_scene_words: dict, venue_domains: set) -> str:
    columns = [
        sg for sg in ctx.enabled_sgs
        if any(c["count"] > 0 or c["revenue_6m_usd"] > 0 or c["waist_products"]
               or c.get("top30_count", 0) > 0 or c.get("report_count", 0) > 0
               or c.get("offlist_report_products") for c in (row["cells"][sg] for row in rows))
    ]
    scene_preview = track == "object_operation"
    matrix_cols = 1 + len(columns) + int(ctx.opportunities_enabled) + int(scene_preview)
    subgenre_th = "".join(f'<th data-subgenre="{esc(sg)}">{esc(ctx.comparison_names[sg])}</th>' for sg in columns)
    scene_th = "<th>场景标签</th>" if scene_preview else ""
    signal_th = '<th>合成供给状态</th>' if ctx.opportunities_enabled else ""
    domain_order = [d["id"] for d in ctx.blacklist_cfg["primary_domains"]]
    body = []
    if track:
        theme_groups = defaultdict(list)
        for row in rows:
            pd = _matrix_parent_domain(ctx, row["tag_id"])
            theme_groups[pd].append(row)
        for pd in (*domain_order, *(pd for pd in theme_groups if pd not in domain_order)):
            if pd not in theme_groups:
                continue
            if pd in ctx.parent_labels:
                badge = (
                    ' <span class="badge badge-muted domain-no-anchor">本期未收录同一级题材的经营建设词</span>'
                    if track == "object_operation" and pd not in venue_domains else ""
                )
                body.append(
                    f'<tr class="group-divider"><td colspan="{matrix_cols}">'
                    f'{esc(ctx.parent_labels[pd])}{badge}</td></tr>'
                )
            body.append(_render_matrix_rows(ctx, theme_groups[pd], columns, matrix_cols,
                                            scene_preview=scene_preview,
                                            report_cell_prods=report_cell_prods,
                                            row_scene_words=row_scene_words))
    else:
        body.append(_render_matrix_rows(ctx, rows, columns, matrix_cols,
                                        report_cell_prods=report_cell_prods,
                                        row_scene_words=row_scene_words))
    note_html = f'<p class="muted matrix-table-note">{esc(note)}</p>' if note else ""
    return (
        '<div class="table-wrap matrix-wrap">'
        f'<table id="{table_id}" class="data-table matrix-table" {axis_attr}>'
        f'<caption>{caption}</caption>'
        f'<thead><tr><th>标签</th>{subgenre_th}{signal_th}{scene_th}</tr></thead>'
        f'<tbody>{"".join(body)}</tbody></table></div>{note_html}'
    )


def _pause_notes(ctx: RenderContext, entries, paused_content):
    notes = []
    for gap in entries:
        reason = gap.get("missing_evidence")
        if not _is_nonempty_gap_value(reason):
            claims = gap.get("affected_claim_types")
            reason = claims if _is_nonempty_gap_value(claims) else "缺项未声明受影响的判断。"
        scope = gap.get("allowed_release_scope")
        details = " ".join(
            _gap_cell(_gap_value_with_names(value, ctx.all_prod_by_uid))
            for value in (reason, scope) if _is_nonempty_gap_value(value)
        )
        notes.append(f'<p class="muted">缺项 {esc(gap["gap_id"])} 暂停发布{paused_content}。{details}</p>')
    return "".join(notes)


# ---------------------------------------------------------------------------
# Section builders
# ---------------------------------------------------------------------------

def build_sidebar(ctx: RenderContext) -> str:
    film_nav = '<li><a href="#sec-films">5. 影视参考</a></li>' if ctx.films is not None else ""
    sg_nav_links = []
    for sg_id in ctx.all_sgs:
        sg_name = ctx.subgenres_cfg["subgenres"][sg_id]["display_name"]
        badge = "" if sg_id in ctx.enabled_sgs else ' <span class="nav-dim">待扩</span>'
        sg_nav_links.append(f'<li><a href="#panel-{esc(sg_id)}">{esc(sg_name)}{badge}</a></li>')

    sidebar_html = f"""<aside class="dash-sidebar" aria-label="看板导航">
  <div class="sidebar-brand">
    <div class="brand-kicker">CASUAL TAG DASHBOARD</div>
    <div class="brand-title">{esc(ctx.title)}</div>
    <div class="brand-meta">模式：{esc('合成试点 (pilot)' if ctx.preset == 'pilot' else '四品类全量 (full)')}</div>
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
    return sidebar_html


def build_section_0(ctx: RenderContext) -> tuple[str, dict]:
    midx = ctx.midx
    best_sg_id, best_sg_qoq = ctx.enabled_sgs[0], -1e9
    for sg_id in ctx.ref_sgs:
        _, qval = midx.derived_tok(f"{sg_id}_rev_qoq3m")
        if qval is not None and qval > best_sg_qoq:
            best_sg_id, best_sg_qoq = sg_id, qval

    macro_rev_tok, _ = midx.total_tok("category", "macro_casual", "revenue", digits=2, divisor=1_000_000_000, suffix="B USD")
    macro_dl_tok, _ = midx.total_tok("category", "macro_casual", "downloads", digits=2, divisor=1_000_000_000, suffix="B 次")
    merge_rev_tok, _ = midx.total_tok("category", "merge", "revenue", digits=2, divisor=1_000_000, suffix="M USD")
    best_qoq_tok, _ = midx.derived_tok(f"{best_sg_id}_rev_qoq3m", digits=1, suffix="%")
    best_sg_name = ctx.subgenres_cfg["subgenres"][best_sg_id]["display_name"]
    overview_outcome = (
        "本次为合成试点，暂不提供立项机会卡" if ctx.preset == "pilot"
        else "立项机会卡已暂停发布" if ctx.open_l2 and not ctx.opportunities_enabled
        else f"整理出 {len(ctx.opps['cards'])} 条候选方向"
    )
    if ctx.films is not None:
        overview_outcome += f"，另收录 {len(ctx.films['films'])} 部影视参考"
    overview_sample = (
        f"覆盖 {len(ctx.prod_by_uid)} 款合成样本" if ctx.preset == "pilot" else
        f"以 {len(ctx.roster['products'])} 款标签发现池收敛词表、按 {len(ctx.prod_by_uid)} 款报告名单核算供给"
    )

    opp_summary_cards = []
    opportunity_summaries = {}
    opportunity_theme_rows = {row["tag_id"]: row for row in ctx.matrix["theme_rows"]}
    for c in ctx.opps["cards"]:
        theme_tids = [tid for tid in c["target_tag_ids"] if ctx.vocab_map[tid]["axis"] == "theme_primary"]
        counts, _ = _opportunity_report_counts(theme_tids, opportunity_theme_rows, ctx.all_prod_by_uid, ctx.tag_prod_map)
        merge_count = counts.get("merge", 0)
        other_count = sum(counts.values()) - merge_count
        summary = f"合成报告名单 {merge_count} 款，其他品类报告名单 {other_count} 款。"
        opportunity_summaries[c["opp_id"]] = summary
        title_html, presentation_line, pills = _render_opportunity_labels(
            c, ctx.vocab_map, ctx.parent_labels, ctx.blacklist_cfg, show_presentation=ctx.show_presentation
        )
        cat_id, cat_label = _resolve_opportunity_category(c, ctx.opp_cat_map)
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
    <h1>{esc(ctx.title)}</h1>
    <div class="meta-tags">
      <span>品类范围：{esc('、'.join(ctx.subgenres_cfg['subgenres'][s]['display_name'] for s in ctx.enabled_sgs))}</span>
      <span>市场与增量统计窗（近 6 个完整自然月） {esc(ctx.window['start'])} 至 {esc(ctx.window['end'])}</span>
      {ctx.release_window_html}
      <span>采集日：{esc(ctx.retrieved_at)}</span>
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
    <p>本看板面向用研团队内部筛选题材，基于 Sensor Tower 全球双端合并估算与受控三轴 Tag 词表（共 {len(ctx.corpus['vocab'])} 词，盲态重测主题材一致率 {ctx.corpus['qc_summary']['theme_primary_agreement']*100:.1f}%），{overview_sample}。{overview_outcome}。</p>
  </div>
  <div class="opp-mini-grid">{''.join(opp_summary_cards)}</div>
</section>"""
    return sec0_html, opportunity_summaries


def build_section_1(ctx: RenderContext) -> str:
    midx = ctx.midx
    comparison_scope_note = COMPARISON_SCOPE_NOTE
    macro_chart_html = "[[chart macro_dual_axis]]" if "macro_dual_axis" in ctx.charts_manifest else '<p class="missing" data-status="missing">宏观双轴趋势图未生成。</p>'
    mkt_rows = []
    for sg_id in ctx.all_sgs:
        sg_name = esc(ctx.comparison_names[sg_id])
        if sg_id in ctx.ref_sgs:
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
        <th data-sort-col="0" tabindex="0" role="button" aria-sort="none">研究品类</th><th data-sort-col="1" tabindex="0" role="button" aria-sort="none">近 6 个月净收入</th><th data-sort-col="2" tabindex="0" role="button" aria-sort="none">近 6 个月下载量</th>
        <th data-sort-col="3" tabindex="0" role="button" aria-sort="none">近 3 月收入环比</th><th data-sort-col="4" tabindex="0" role="button" aria-sort="none">市场 CR10</th><th data-sort-col="5" tabindex="0" role="button" aria-sort="none">近似 RPD</th>
      </tr></thead>
      <tbody>{''.join(mkt_rows)}</tbody>
    </table>
  </div>
  <p class="muted">{comparison_scope_note}</p>
  <details class="info-fold">
    <summary>查看统计口径说明</summary>
    <ul>
      <li>{GAMEPLAY_MARKET_SCOPE}</li>
      <li><strong>近似 RPD 说明</strong>：{esc(ctx.subgenres_cfg['global_st_defaults']['approx_rpd_public_note'])}</li>
    </ul>
  </details>
</section>"""
    return sec1_html


def _build_js_toolbar(ctx: RenderContext) -> str:
    if ctx.script_mode != "whitelisted_inline_js":
        return ""
    filter_btns = "".join(
        f'<button type="button" class="js-tag-filter axis-{axis}" '
        f'data-tag-id="{esc(v["tag_id"])}" aria-pressed="false">{esc(v["label_zh"])}</button>'
        for axis in ("theme_primary", "presentation", "fusion_secondary")
        for v in ctx.corpus["vocab"]
        if v["axis"] == axis and (ctx.presentation_enabled or axis != "presentation")
    )
    return (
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


def _render_subgenre_panel(ctx: RenderContext, sg_id: str) -> str:
    sg_cfg = ctx.subgenres_cfg["subgenres"][sg_id]
    midx = ctx.midx
    sg_prods = [p for p in ctx.prod_by_uid.values() if p["primary_subgenre"] == sg_id]
    sg_prods.sort(key=lambda p: (0 if "top10_revenue" in p["roles"] else 1 if "whitelist_exception" in p["roles"] else 2,
                                 p.get("subgenre_rank") or p.get("download_rank") or 999))
    sg_r6, _ = midx.total_tok("category", sg_id, "revenue", digits=2, divisor=1_000_000, suffix="M USD")
    sg_qoq, _ = midx.derived_tok(f"{sg_id}_rev_qoq3m", digits=1, suffix="%")
    sg_cr10, _ = midx.derived_tok(f"{sg_id}_cr10_rev", digits=1, suffix="%")

    charts_in_panel = []
    if f"{sg_id}_dual_axis" in ctx.charts_manifest:
        charts_in_panel.append(f'<div class="chart-box">[[chart {sg_id}_dual_axis]]</div>')
    if f"subgenre_{sg_id}_rank" in ctx.charts_manifest:
        charts_in_panel.append(f'<div class="chart-box">[[chart subgenre_{sg_id}_rank]]</div>')

    cards_html = []
    table_rows = []
    for p in sg_prods:
        uid = str(p["unified_app_id"])
        eid = p["entity_id"]
        tp = ctx.tag_prod_map[uid]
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
        pills = _render_product_tag_pills(ctx, tp)

        fusion_badges = "".join(ctx.cross_genre_card_badges.get(uid, ()))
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
            f'{_product_brief(tp)}{_render_product_details(ctx, p, tp)}</article>'
        )
        table_rows.append(
            f'<tr><td>{esc(rank_badge)}</td><td>{_product_link(ctx, p)}</td>'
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
    return (
        f'<div id="panel-{esc(sg_id)}" class="tab-panel panel-{esc(sg_id)}">'
        f'<div class="subgenre-head"><div><h3>{esc(sg_cfg["display_name"])}</h3>'
        f'<p class="muted">{esc(sg_cfg["public_definition"])}</p>{scope_note_html}</div>'
        f'<div class="sg-kpis"><span>近 6 个月净收入：{sg_r6}</span><span>近 3 个月净收入环比：{sg_qoq}</span><span>市场 CR10：{sg_cr10}</span></div></div>'
        f'{"".join(charts_in_panel)}'
        f'<div class="product-grid">{"".join(cards_html)}</div>'
        f'<details class="info-fold"><summary>查看{esc(sg_cfg["display_name"])}完整数值对比表（{len(table_rows)} 款）</summary>'
        f'<div class="table-wrap"><table class="data-table sortable-table sticky-first-col"><thead><tr>'
        f'<th data-sort-col="0" tabindex="0" role="button" aria-sort="none">位次</th><th data-sort-col="1" tabindex="0" role="button" aria-sort="none">产品</th><th data-sort-col="2" tabindex="0" role="button" aria-sort="none">发行商</th>'
        f'<th data-sort-col="3" tabindex="0" role="button" aria-sort="none">近 6 个月净收入</th><th data-sort-col="4" tabindex="0" role="button" aria-sort="none">近 6 个月下载量</th><th data-sort-col="5" tabindex="0" role="button" aria-sort="none">累计下载量</th>'
        f'<th data-sort-col="6" tabindex="0" role="button" aria-sort="none">近 3 个月净收入环比</th><th data-sort-col="7" tabindex="0" role="button" aria-sort="none">近似 RPD</th><th>标签</th>'
        f'</tr></thead><tbody>{"".join(table_rows)}</tbody></table></div></details></div>'
    )


def build_section_3(ctx: RenderContext) -> str:
    js_toolbar = _build_js_toolbar(ctx)
    radio_inputs = []
    tab_labels = []
    tab_panels = []
    default_tab = ctx.enabled_sgs[0]

    for sg_id in [*ctx.all_sgs, "all"]:
        checked = " checked" if sg_id == default_tab else ""
        radio_inputs.append(f'<input type="radio" class="tab-radio" name="subgenre-tab" id="tab-radio-{esc(sg_id)}"{checked}>')
        lbl = "全部展开" if sg_id == "all" else ctx.subgenres_cfg["subgenres"][sg_id]["display_name"]
        tab_labels.append(f'<label class="tab-label" for="tab-radio-{esc(sg_id)}">{esc(lbl)}</label>')

    for sg_id in ctx.all_sgs:
        sg_cfg = ctx.subgenres_cfg["subgenres"][sg_id]
        if sg_id not in ctx.enabled_sgs:
            tab_panels.append(
                f'<div id="panel-{esc(sg_id)}" class="tab-panel panel-{esc(sg_id)} missing" data-status="missing">'
                f'<h3>{esc(sg_cfg["display_name"])}（待四品类全量扩充）</h3>'
                f'<p class="muted">{esc(sg_cfg["public_definition"])}</p></div>'
            )
            continue
        tab_panels.append(_render_subgenre_panel(ctx, sg_id))

    sec3_html = f"""<section id="sec-subgenres" class="dash-section">
  <h2>3. 品类明细</h2>
  {js_toolbar}
  <div class="css-tabs">
    {''.join(radio_inputs)}
    <div class="tab-bar">{''.join(tab_labels)}</div>
    <div class="tab-panels">{''.join(tab_panels)}</div>
  </div>
</section>"""
    return sec3_html


_AUDIT_CATEGORY_LABELS = {
    "merge": "合成",
    "match_3": "三消",
    "simulation": "模拟经营",
    "hybrid_puzzle": "混变益智",
}
_AUDIT_STAGE_LABELS = {
    "top10_revenue": "主榜收入前十",
    "top_revenue": "主榜收入前十候选",
    "download_supplement": "下载增补位",
    "whitelist_exception": "白名单特例",
    "new_release": "近一年新品",
    "discovery_waist": "发现池腰部",
}
_AUDIT_REASON_LABELS = {
    "excluded_launch_unverified": "首发日无法核实（日序列与并集审计均无可用首发日）",
    "excluded_republish_or_port": "换皮重发或移植",
}


def _audit_category_label(ctx: RenderContext, value) -> str:
    code = str(value or "").strip()
    return _AUDIT_CATEGORY_LABELS.get(code) or ctx.comparison_names.get(code) or code


def _audit_stage_label(value) -> str:
    code = str(value or "").strip()
    return _AUDIT_STAGE_LABELS.get(code, code)


def _audit_reason_label(value) -> str:
    text = str(value or "").strip()
    return _AUDIT_REASON_LABELS.get(text, text)


def build_section_4(ctx: RenderContext) -> str:
    midx = ctx.midx
    new_prods = sorted(
        (p for p in ctx.prod_by_uid.values() if p.get("is_new_release")),
        key=lambda p: (ctx.all_sgs.index(p["primary_subgenre"]), p.get("new_release_rank") or 0),
    )
    new_cards = []
    for p in new_prods:
        uid, eid = str(p["unified_app_id"]), p["entity_id"]
        tp = ctx.tag_prod_map[uid]
        _, pr_rv = midx.total_tok("product", eid, "revenue")
        rev_d, _ = midx.delta_tok(eid, "revenue", digits=2, divisor=1_000_000, suffix="M USD")
        dl_d, _ = midx.delta_tok(eid, "downloads", digits=2, divisor=1_000_000, suffix="M")
        r3_rev, _ = midx.derived_tok(f"{eid}_rev_r3m", digits=2, divisor=1_000_000, suffix="M USD")
        lifetime_reading, lifetime_dv = midx.lifetime_tok(eid)
        if lifetime_dv is not None:
            lifetime_reading += f' · 自 {esc(midx.lifetime_start(eid))} 起'
        pills = _render_product_tag_pills(ctx, tp)
        stage_badge = "测试期新品" if p.get("release_stage") == "soft_launch" else "近一年新品"
        boundary_badge = '<span class="badge badge-opp">边界席</span>' if p.get("is_boundary_seat") else ""
        date_html = "".join(f'<span>{label}：{esc(value)}</span>' for label, value in _launch_dates(p))
        jump = (
            f'<a href="#prod-{esc(eid)}">查看主榜卡</a>'
            if eid in ctx.prod_card_eids else ""
        )
        publisher = _publisher_name(p)
        publisher_html = f'<div class="card-pub">{publisher}</div>' if publisher else ""
        new_cards.append(
            f'<article id="new-{esc(eid)}" class="new-app-card" {_product_card_attrs(p, tp, pr_rv)}>'
            f'<div class="card-top">{_product_icon(p)}<div class="card-id new-head">'
            f'<strong title="{esc(p["app_name"])}">{esc(p["app_name"])}</strong>'
            f'{publisher_html}'
            f'<div class="card-badges">'
            f'<span class="badge">{esc(ctx.subgenres_cfg["subgenres"][p["primary_subgenre"]]["display_name"])}</span>'
            f'<span class="badge badge-muted">{esc(stage_badge)}</span>{boundary_badge}'
            f'{"".join(ctx.cross_genre_card_badges.get(uid, ()))}{jump}</div></div></div>'
            f'<div class="new-metrics">{date_html}'
            f'<span>近 3 个月净收入：{r3_rev}</span><span>累计下载量：{lifetime_reading}</span>'
            f'<span>近3月收入增量：{rev_d}</span><span>近3月下载增量：{dl_d}</span></div>'
            f'<div class="pill-row">{pills}</div>'
            f'{_product_brief(tp)}{_render_product_details(ctx, p, tp)}</article>'
        )
    excl_rows = "".join(
        f'<tr><td>{esc(_audit_category_label(ctx, e.get("subgenre_id")))}</td><td>{esc(e.get("app_name",""))}</td>'
        f'<td>{esc(_audit_stage_label(e.get("stage")))}</td><td>{esc(_audit_reason_label(e.get("reason")))}</td></tr>'
        for e in (ctx.roster.get("excluded_audit") or [])
    )
    fifth_by_subgenre = {p["primary_subgenre"]: p for p in new_prods if p.get("new_release_rank") == 5}
    new_audit = ctx.roster.get("new_release_audit") or {}
    sixth_readings = []
    for sg_id in ctx.enabled_sgs:
        fifth = fifth_by_subgenre.get(sg_id, {})
        delta = new_audit.get(sg_id, {}).get("sixth_seat_rev_delta_usd")
        if delta is None:
            delta = fifth.get("sixth_seat_rev_delta_usd")
        delta_text = f"{delta:,.2f} USD" if delta is not None else "—"
        boundary_text = {True: "是", False: "否"}.get(fifth.get("is_boundary_seat"), "—")
        label = ctx.subgenres_cfg["subgenres"][sg_id]["display_name"]
        sixth_readings.append(f"{esc(label)}净收入增量 {delta_text}（第 5 席为边界席：{boundary_text}）")
    sec4_html = f"""<section id="sec-new-apps" class="dash-section">
  <h2>4. 高增新品观察</h2>
  <p class="scope-pill">在 Sensor Tower 游戏大类中，按全球发行日期筛选运行日滚动近 1 年内的新品，含起止日。逐个复核最早发行日期，排除挂靠在老包下的应用。</p>
  <div class="new-app-list">{''.join(new_cards) or '<p class="missing" data-status="missing">当前窗口内暂无符合口径的高增真新品。</p>'}</div>
  <details class="info-fold"><summary>查看剔除与复核审计表（{len(ctx.roster.get('excluded_audit') or [])} 条）</summary>
    <p><strong>第 6 名实数</strong>：{'；'.join(sixth_readings)}</p>
    <div class="table-wrap"><table class="data-table"><thead><tr><th>品类</th><th>应用名</th><th>阶段</th><th>剔除或复核理由</th></tr></thead>
    <tbody>{excl_rows or '<tr><td colspan="4">无剔除项</td></tr>'}</tbody></table></div>
  </details>
</section>"""
    return sec4_html


# ---------------------------------------------------------------------------
# Section 2: supply-gap matrix and opportunity cards
# ---------------------------------------------------------------------------

def _render_pair_block(ctx: RenderContext) -> str:
    pair_block = ""
    if ctx.show_presentation and ctx.matrix["pairs"]:
        pair_rows = []
        for pair in ctx.matrix["pairs"]:
            exemplars = "、".join(_render_matrix_exemplar(ctx, p) for p in (pair.get("products") or [])[:4])
            pair_rows.append(
                f'<tr><td>{_render_tag_pill(pair["theme_tag_id"], pair["theme_label"], "theme_primary")}</td>'
                f'<td>{_render_tag_pill(pair["presentation_tag_id"], pair["presentation_label"], "presentation")}</td>'
                f'<td class="num">{pair["count"]}</td><td>{exemplars}</td></tr>'
            )
        pair_block = f"""<details class="info-fold"><summary>查看「主题材 × 呈现」二元组合频次对照表（{len(pair_rows)} 组）</summary>
    <div class="table-wrap"><table class="data-table"><thead><tr><th>主题材</th><th>呈现形式</th><th>命中款数</th><th>代表产品</th></tr></thead>
    <tbody>{''.join(pair_rows)}</tbody></table></div>
  </details>"""
    return pair_block


def _render_opportunity_detail_card(ctx: RenderContext, c: dict, opportunity_summaries: dict,
                                    film_titles: dict) -> str:
    title_html, presentation_line, pills = _render_opportunity_labels(
        c, ctx.vocab_map, ctx.parent_labels, ctx.blacklist_cfg, show_presentation=ctx.show_presentation
    )
    cat_id, cat_label = _resolve_opportunity_category(c, ctx.opp_cat_map)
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
        ctx.all_prod_by_uid[str(ref["unified_app_id"])]["primary_subgenre"]
        for ref in [*benchmarks, *new_refs]
    )
    category_badges = "".join(f'<span class="badge">{esc(ctx.comparison_names[sg_id])}</span>' for sg_id in categories)
    benchmark_genres = "、".join(dict.fromkeys(ctx.comparison_names[ref["subgenre_id"]] for ref in benchmarks))
    benchmark_summary = f'{opportunity_summaries[c["opp_id"]]}标杆来自{benchmark_genres}。'
    benchmark_links = "、".join(_render_matrix_exemplar(ctx, ref) for ref in benchmarks)
    benchmark_row = f'<p><strong>标杆产品</strong>：{benchmark_links}</p>' if benchmark_links else ""
    new_links = "、".join(_render_matrix_exemplar(ctx, ref, prefer_new=True) for ref in new_refs)
    new_suffix = f" {new_links}" if new_links else ""
    derived_space_html = ""
    two_part_html = ""
    if cat_id == "cross_genre_derivative":
        derived_space = _opportunity_candidate_text(c.get("derived_merge_space"))
        if derived_space:
            derived_space_html = f'<p class="opp-space-line"><strong>衍生二合空间命题</strong>：{esc(derived_space)}</p>'
        two_part_html = _render_opportunity_sections(c, ctx.all_prod_by_uid)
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
        ce_prod = ctx.all_prod_by_uid.get(ce_uid) if ce_uid else None
        if ce_prod is not None:
            ce_name_html = _product_link(ctx, ce_prod)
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
    if ctx.films is not None:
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
    glued = _opportunity_benchmark_glue(benchmarks, ctx.all_prod_by_uid, ctx.tag_prod_map)
    if glued:
        body = _OpportunityCardText()
        body.feed(detail_card)
        body.close()
        if match := glued.search("".join(body.parts)) or glued.search(" ".join(body.parts)):
            raise ValueError(f'机会卡 {c["opp_id"]}：合并正文包装名与产品名粘连「{match[0]}」')
    return detail_card


def build_section_2(ctx: RenderContext, opportunity_summaries: dict) -> str:
    venue_domains = _compute_venue_domains(ctx)
    report_cell_prods = _compute_report_cell_prods(ctx)
    row_scene_words = _compute_row_scene_words(ctx)
    pair_block = _render_pair_block(ctx)

    film_titles = {f["film_id"]: f["title_zh"] for f in ctx.films["films"]} if ctx.films is not None else {}
    opp_detail_cards = []
    for c in ctx.opps["cards"]:
        opp_detail_cards.append(_render_opportunity_detail_card(ctx, c, opportunity_summaries, film_titles))

    matrix_note = "（试点模式展示合成供给密度，其余三品类待全量扩充）" if ctx.preset == "pilot" else ""
    matrix_sample_intro = (
        f"本矩阵的 {len(ctx.prod_by_uid)} 款样本覆盖合成品类主榜前 10 与近一年新品的并集（试点模式不含下载增补位与白名单特例）。"
        if ctx.preset == "pilot" else
        f"本矩阵的 {len(ctx.prod_by_uid)} 款样本覆盖四品类主榜前 10、下载增补位、白名单特例与近一年新品的并集。"
    )
    matrix_sample = (
        matrix_sample_intro +
        "点击胶囊可在行下展开主榜前十报告产品与榜外报告产品的明细，查看具体包装和叙事信息。"
        "仅在发现池命中的词条保留观察行，旁注「仅十一到三十名发现」。"
    )
    if ctx.preset != "pilot":
        matrix_sample += COMPARISON_SCOPE_NOTE
    presentation_signal_note = (
        '呈现轴仅按报告名单适用后五档（供给充足〔合成扎堆／合成常规〕、供给不足〔合成空白／合成偏少〕、需求存疑〔样本待观察〕），不套用「仅作衍生参考」与单品「供给充足」。'
        if ctx.show_presentation else ""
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
    ) if ctx.opportunities_enabled else ""

    pool_total = len(ctx.all_prod_by_uid)
    covered_pool = seat_total = 0
    for pooled in ctx.all_prod_by_uid.values():
        rank = pooled.get("subgenre_rank")
        ranked_top10 = isinstance(rank, int) and not isinstance(rank, bool) and 1 <= rank <= 10
        if pooled.get("in_report") is not True or ranked_top10:
            covered_pool += 1
        else:
            seat_total += 1
    if ctx.preset == "pilot":
        pool_scope, seat_kind = "合成试点发现池", "无品类名次的报告产品"
        matrix_revenue_note = "近 6 个月 ST 净收入按完整报告名单核算，含「其他报告席位」的近一年新品（试点模式不含下载增补位、白名单特例与合成供给状态列）。"
    else:
        pool_scope, seat_kind = "四品类混合发现池", "无品类名次的报告产品（白名单特例、下载增补位与无榜位的近一年新品）"
        matrix_revenue_note = "近 6 个月 ST 净收入与合成供给状态按完整报告名单核算，含「其他报告席位」的近一年新品、下载增补位与白名单特例。"
    matrix_denominator_note = (
        "胶囊「收入榜样本 N 款（含前十报告 M 款）」中，N 合计该格主榜收入前十的报告产品与发现池第十一至第三十名的非报告产品，"
        f"是{pool_scope}口径的混合样本，并非按本格收入重排的实榜；本期{pool_scope} {pool_total} 款中，"
        f"收入榜样本覆盖 {covered_pool}/{pool_total} 款，另有 {seat_total} 款{seat_kind}不入收入榜样本，列在「其他报告席位」。"
        "M 为 N 内已入报告名单的前十款数；金额行的「报告 X 款」按该格完整报告名单计。" + matrix_revenue_note
    )
    matrix_tables = []
    for letter, track, title in (
        ("a", "venue_loop", "有明确的经营建设或养成要素的游戏"),
        ("b", "object_operation", "有明确的重复操作对象、无功能性经营建设循环的游戏"),
    ):
        caption = f'<span class="mx-cap-no">表 2.1{letter}</span><span class="mx-cap-title">{title}</span>'
        rows = [row for row in ctx.matrix["theme_rows"] if row["naming_track"] == track]
        note = matrix_denominator_note
        if track == "object_operation" and ctx.scene_rows:
            note += "场景标签为 AI 发散成果，仅供参考。"
        matrix_tables.append(_render_matrix_table(ctx, f"matrix-21{letter}", f'data-matrix-table="{track}"',
                                                  caption, rows, track=track, note=note,
                                                  report_cell_prods=report_cell_prods,
                                                  row_scene_words=row_scene_words, venue_domains=venue_domains))
    if ctx.show_presentation and ctx.matrix["presentation_rows"]:
        matrix_tables.append(_render_matrix_table(ctx, "matrix-presentation", 'data-axis="presentation"',
                                                  "呈现轴（Presentation）", ctx.matrix["presentation_rows"],
                                                  report_cell_prods=report_cell_prods,
                                                  row_scene_words=row_scene_words, venue_domains=venue_domains))

    opp_block = "".join(opp_detail_cards) if ctx.opportunities_enabled else _opportunity_placeholder(ctx.preset_cfg, bool(ctx.open_l2))
    opp_intro = (
        '<p class="muted">围绕合成立项筛选供给不足或已获跨品类验证的一级 › 二级题材，供用研团队锁定下一步具体调研方向。</p>'
        if ctx.opportunities_enabled else ""
    )
    presentation_pause = (
        _pause_notes(ctx, ctx.presentation_gaps, "呈现矩阵、主题材 × 呈现组合及建议呈现") if ctx.presentation_enabled else ""
    )
    opportunity_pause = _pause_notes(ctx, ctx.core_gaps, "机会卡与矩阵供给信号")
    matrix_axes = "按主题材与呈现两段" if ctx.show_presentation else "按主题材"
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
    return sec2_html


def build_section_5(ctx: RenderContext) -> str:
    sec5_html = ""
    if ctx.films is not None:
        opp_title_map = {c["opp_id"]: _opportunity_title(c, ctx.vocab_map, ctx.parent_labels, ctx.blacklist_cfg)
                         for c in ctx.opps["cards"]}
        film_cards = []
        for f in ctx.films["films"]:
            if ctx.preset == "pilot" and f.get("anchor_type") == "tag_fact":
                tag_id = _film_tag_id(f)
                anchor_html = (
                    '<span class="badge badge-muted">高频现状对照·非立项推荐</span>'
                    f'<a class="badge" href="#tag-{esc(tag_id)}">现状标签：{esc(ctx.vocab_map[tag_id]["label_zh"])}</a>'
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
        film_scope = "按高频现状标签选片" if ctx.preset == "pilot" else "按机会卡挂钩选片"
        sec5_html = f"""<section id="sec-films" class="dash-section">
  <h2>5. 影视参考</h2>
  <p class="muted">{film_scope}（欧美高知名度剧影优先），每部提供 2–3 段完整剧情介绍与来源。</p>
  <div class="film-grid">{''.join(film_cards)}</div>
</section>"""
    return sec5_html


# ---------------------------------------------------------------------------
# Appendix
# ---------------------------------------------------------------------------

def _format_vocab_examples(ctx: RenderContext, examples) -> str:
    if not isinstance(examples, list):
        return str(examples)
    formatted = []
    for example in examples:
        if isinstance(example, str):
            formatted.append(example)
            continue
        uid = example.get("unified_app_id")
        product = ctx.all_prod_by_uid.get(str(uid))
        name = product["app_name"] if product is not None else (example.get("app_name") or "未登记产品")
        quote = example.get("evidence_quote")
        details = " ".join(part for part in (example.get("reason"), f'原文「{quote}」' if quote else "") if part)
        if name and details:
            formatted.append(f"{name}：{details}")
        else:
            formatted.append(str(name or details))
    return "；".join(formatted)


def _qc_label(vocab_map: dict, value) -> str:
    return esc(vocab_map.get(value, {}).get("label_zh", value) if value is not None else "—")


_LEGACY_AXIS_PAREN_RE = re.compile(r"[（(]\s*呈现轴\s*[）)]")


def _strip_legacy_axis_paren(html_text: str) -> str:
    """附录五：清掉旧版呈现轴括注，保留单元格其余文案。"""
    return _LEGACY_AXIS_PAREN_RE.sub("", html_text)


def build_appendix(ctx: RenderContext) -> str:
    tag_to_prods = defaultdict(list)
    seen_tag_prod_uids: set[tuple[str, str]] = set()
    for tp in ctx.corpus["products"]:
        uid = str(tp["unified_app_id"])
        rp = ctx.prod_by_uid.get(uid)
        if not rp:
            continue
        for t in _dedup_product_tags(tp.get("tags")):
            tid = t["tag_id"]
            if (tid, uid) not in seen_tag_prod_uids:
                seen_tag_prod_uids.add((tid, uid))
                tag_to_prods[tid].append(rp)

    vocab_cards = []
    for v in ctx.corpus["vocab"]:
        tid = v["tag_id"]
        inc = _format_vocab_examples(ctx, v["include_examples"])
        exc = _format_vocab_examples(ctx, v["exclude_examples"])
        backlinks = "、".join(_product_link(ctx, p) for p in tag_to_prods.get(tid, []))
        if not backlinks:
            pool_hits = ctx.pool_hit_counts.get(tid, 0)
            backlinks = (f"报告池暂无命中（发现池命中 {pool_hits} 款）" if pool_hits else "暂无命中")
        vocab_cards.append(
            f'<article id="tag-{esc(tid)}" class="vocab-card">'
            f'<div class="vocab-head"><span class="tag-pill axis-{esc(v["axis"])}">{esc(v["label_zh"])}</span>'
            f'<code>{esc(tid)}</code><small>{esc(v["label_en"])}</small></div>'
            f'<p>{esc(v["definition"])}</p>'
            f'<div class="vocab-rules"><span><strong>纳入例</strong>：{esc(inc)}</span> · <span><strong>排除例</strong>：{esc(exc)}</span></div>'
            f'<div class="vocab-links"><strong>命中产品</strong>：{backlinks}</div></article>'
        )

    qc_sum = ctx.corpus["qc_summary"]
    qc_thresholds = ctx.blacklist_cfg["mode_thresholds"][ctx.preset]
    qc_metrics = (
        ("主题材一致率", "theme_primary_agreement", "theme_primary_agreement_min"),
        ("呈现一致率", "presentation_agreement", "presentation_agreement_min"),
        ("融合一致率", "fusion_agreement", None),
        ("叙事强度一致率", "narrative_intensity_agreement", None),
        ("Jaccard 重叠率", "mean_tag_set_overlap", "tag_set_overlap_min"),
    )
    qc_readings = []
    for label, key, threshold_key in qc_metrics:
        if key == "presentation_agreement" and not ctx.presentation_enabled:
            qc_readings.append(f'{label}：<strong>未启用</strong>')
            continue
        value = qc_sum.get(key)
        reading = f"{value:.1%}" if value is not None else "—"
        threshold = f"（门槛 ≥{qc_thresholds[threshold_key]:.0%}）" if threshold_key else ""
        qc_readings.append(f'{label}：<strong>{reading}</strong>{threshold}')
        if key == "fusion_agreement":
            non_empty_n = qc_sum.get("fusion_non_empty_count")
            if non_empty_n is not None:
                non_empty_rate = qc_sum.get("fusion_non_empty_agreement")
                non_empty_text = f"{non_empty_rate:.1%}" if isinstance(non_empty_rate, (int, float)) else "—"
                qc_readings.append(
                    f'非空融合一致率：<strong>{non_empty_text}</strong>（非空融合样本 {non_empty_n} 款）'
                )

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
    if not ctx.presentation_enabled:
        qc_axes = tuple(axis for axis in qc_axes if axis[0] != "presentation")

    qc_rows = []
    for comparison in qc_sum.get("comparisons") or []:
        axis_cells = []
        matches = []
        for key, _ in qc_axes:
            primary = _qc_label(ctx.vocab_map, comparison.get(f"primary_{key}"))
            blind = _qc_label(ctx.vocab_map, comparison.get(f"blind_{key}"))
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
        if pairs and (ctx.presentation_enabled or axis != "presentation"):
            pair_info = "、".join(
                f'{" ↔ ".join(_qc_label(ctx.vocab_map, value) for value in pair.split(" <-> "))}（{esc(count)} 次）'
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
    for a in (ctx.corpus.get("adjudications") or []):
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
            or (ctx.all_prod_by_uid.get(uid_str, {}).get("app_name") if uid_str else "")
            or (comp.get("app_name") if isinstance(comp, dict) else "")
            or "未登记产品"
        )
        note_text = str(a.get("note") or "").strip()
        while True:
            block, remainder = common.strip_fact_prefix(note_text)
            if not block:
                break
            note_text = remainder
        note_text = note_text.strip()
        prefix = _appendix_fact_prefix(comp, a.get("fact_prefix"), ctx.vocab_map)
        if prefix:
            note_text = f"{prefix}{note_text}"
        adj_items.append(f'<li><strong>{esc(app_display)}</strong>：{esc(note_text)}</li>')
    adj_rows = "".join(adj_items)
    gap_table = '<p class="muted">无登记缺口</p>'
    if ctx.gaps:
        gap_headers = "".join(f"<th>{label}</th>" for _, label in GAP_COLUMNS)
        gap_rows = "".join(
            "<tr>" + "".join(
                f'<td class="gap-status">{_strip_legacy_axis_paren(_resolve_gap_cell(gap, field, ctx.all_prod_by_uid, ctx.comparison_names))}</td>'
                if field == "status" else
                f"<td>{_strip_legacy_axis_paren(_resolve_gap_cell(gap, field, ctx.all_prod_by_uid, ctx.comparison_names))}</td>"
                for field, _ in GAP_COLUMNS
            ) + "</tr>"
            for gap in ctx.gaps
        )
        gap_table = (f'<div class="table-wrap"><table class="data-table"><thead><tr>{gap_headers}</tr></thead>'
                     f'<tbody>{gap_rows}</tbody></table></div>')

    covered_products = sum(covered for _, covered in ctx.screenshot_evidence.values())
    pool_size = len(ctx.prod_by_uid)
    coverage_pct = f"{covered_products / pool_size:.1%}".replace(".0%", "%") if pool_size else "—"
    sources_summary = "请先展开数据来源，再查看引用" if ctx.script_mode == "zero_js" else "查看详情"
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
    return appendix_html


def render_template(ctx: RenderContext) -> str:
    sidebar_html = build_sidebar(ctx)
    sec0_html, opportunity_summaries = build_section_0(ctx)
    sec1_html = build_section_1(ctx)
    sec3_html = build_section_3(ctx)
    sec4_html = build_section_4(ctx)
    sec2_html = build_section_2(ctx, opportunity_summaries)
    sec5_html = build_section_5(ctx)
    appendix_html = build_appendix(ctx)
    inline_script_tag = (
        f'\n<script data-approved-inline="dashboard-ui">\n{APPROVED_INLINE_JS}\n</script>'
        if ctx.script_mode == "whitelisted_inline_js" else ""
    )
    template_html = f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{esc(ctx.title)}</title>
  <style>[[style]]</style>
</head>
<body class="mode-{esc(ctx.preset)}">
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
    return template_html

