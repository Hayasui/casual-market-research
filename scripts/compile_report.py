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

import common
from common import GAP_LEVELS, GAP_OPTIONAL_TEXT_FIELDS as _GAP_FALLBACK_FIELDS, is_gap_closed
from common import ident, months, read, write

from tag_qc import FACT_PREFIX_AXES, _adjudication_fact_prefix
from report_stage3 import (
    GAP_COLUMNS,
    L2_PRESENTATION_CLAIMS,
    MISSING_METRIC,
    MarketIndex,
    SCENE_DESC_KINDS,
    SCENE_LEVELS,
    SCENE_METRIC_RE,
    SCENE_METRIC_REF_RE,
    SCENE_REVIEW_KINDS,
    SCENE_SOURCE_ATTRS,
    SCENE_SOURCE_PREFIX,
    SCENE_TEXT_FIELDS,
    VALID_NAMING_TRACKS,
    _HEX_UID_RE,
    _OPPORTUNITY_MARKET_METRIC,
    _OPPORTUNITY_MARKET_NUMBER,
    _OpportunityCardText,
    _build_default_matrix,
    _category_missing_months,
    _classify_matrix_signal,
    _dedup_product_tags,
    _film_tag_id,
    _gap_cell,
    _gap_value_with_names,
    _is_nonempty_gap_value,
    _load_gap_register,
    _load_scene_rows,
    _market_monthly_records,
    _matrix_product_tags,
    _merge_fit_conditions,
    _norm_opp_text,
    _open_gap_ids,
    _open_gaps,
    _opportunity_benchmark_glue,
    _opportunity_candidate_items,
    _opportunity_candidate_text,
    _opportunity_category_map,
    _opportunity_count_claims,
    _opportunity_report_counts,
    _product_rev_sort_key,
    _read_gap_entries,
    _replace_hex_uids,
    _resolve_gap_cell,
    _resolve_opportunity_category,
    _resolve_theme_tracks,
    _scan_visible_bare_uids,
    _scene_level,
    _scene_shot_indexes,
    _validate_film_refs,
    _validate_gap_entries,
    _validate_matrix_cells,
    _validate_matrix_tags,
    _validate_opportunity_cards,
    _validate_opportunity_sections,
    _validate_scene_item,
    _warn_opportunity_categories,
    _window_months_from,
    cmd_check_gaps,
    esc,
    metric_token,
    strip_internal_keys,
    validate_stage3_inputs,
)
from report_sections import (
    APPROVED_INLINE_JS,
    GAMEPLAY_MARKET_SCOPE,
    RenderContext,
    _cross_genre_annotations,
    _cross_genre_badge,
    _fusion_tag_ids,
    _gameplay_evidence,
    _matches_cross_genre_anchor,
    _render_opportunity_labels,
    render_template,
)


def load_configs():
    cfg_dir = SKILL_ROOT / "configs"
    return (
        read(cfg_dir / "workspace.json"),
        read(cfg_dir / "subgenres.json"),
        read(cfg_dir / "tag_blacklist.json"),
    )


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
        clean["raw_file"] = common.normalize_raw_file_rel(clean["raw_file"])
    return clean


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
    require_complete = preset == "full" and opportunities_enabled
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
                                      win_months=win_months, scene_pngs=scene_pngs,
                                      gaps=gaps, data_dir=data_dir, require_complete=require_complete)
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
    scene_rows = _load_scene_rows(scene_tags_path, matrix, all_prod_by_uid, tag_prod_map, scene_pngs,
                                  require_complete=require_complete)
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

    ctx = RenderContext(
        subgenres_cfg=subgenres_cfg,
        blacklist_cfg=blacklist_cfg,
        preset=preset,
        preset_cfg=preset_cfg,
        script_mode=script_mode,
        enabled_sgs=enabled_sgs,
        ref_sgs=ref_sgs,
        opps=opps,
        films=films,
        open_l2=open_l2,
        core_gaps=core_gaps,
        presentation_gaps=presentation_gaps,
        gaps=gaps,
        opportunities_enabled=opportunities_enabled,
        midx=midx,
        matrix=matrix,
        matrix_signals=matrix_signals,
        roster=roster,
        corpus=corpus,
        bundle_prod_map=bundle_prod_map,
        merged_sources=merged_sources,
        vocab_map=vocab_map,
        parent_labels=parent_labels,
        tag_prod_map=tag_prod_map,
        all_prod_by_uid=all_prod_by_uid,
        prod_by_uid=prod_by_uid,
        pool_hit_counts=pool_hit_counts,
        screenshot_evidence=screenshot_evidence,
        all_sgs=all_sgs,
        comparison_names=comparison_names,
        opp_cat_map=opp_cat_map,
        prod_card_eids=prod_card_eids,
        new_card_eids=new_card_eids,
        cross_genre_notes=cross_genre_notes,
        cross_genre_card_badges=cross_genre_card_badges,
        cross_genre_by_scope=cross_genre_by_scope,
        charts_manifest=charts_manifest,
        scene_rows=scene_rows,
        release_window_html=release_window_html,
        retrieved_at=retrieved_at,
        title=title,
        window=win,
        presentation_enabled=presentation_enabled,
        show_presentation=show_presentation,
    )
    template_html = render_template(ctx)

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
    uid_hits = _scan_visible_bare_uids(template_html)
    if uid_hits:
        raise ValueError(f"bare IDs in visible template text: {uid_hits[:5]}")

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
        html_text = hp.read_text(encoding="utf-8")
        hits = scan_forbidden_patterns(html_text, patterns)
        for uid_hit in _scan_visible_bare_uids(html_text):
            all_hits.append({"file": hp.name, "bare_uid": uid_hit})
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
