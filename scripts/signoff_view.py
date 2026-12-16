"""Stage 2 vocab signoff rendering: diff, tables, distribution matrix, samples and page writing.

Pure Python standard library. Receives the vocab validator and vocab helpers from
``tag_qc`` so this view module never imports ``tag_qc``.
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

from collections import Counter, defaultdict
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import common
from common import digest, read


def _signoff_diff(previous, entries, hits_by_id, extract_vocab_entries):
    old = {item["tag_id"]: item for item in extract_vocab_entries(previous)}
    removed = old.keys() - entries.keys()
    merged = defaultdict(list)
    for tid in sorted(removed):
        hits = {str(uid).strip() for uid in old[tid].get("hit_app_ids", [])}
        targets = [target for target, item in entries.items()
                   if hits and hits <= hits_by_id[target] and old[tid]["axis"] == item["axis"]]
        if len(targets) == 1:
            merged[targets[0]].append(tid)
    merged = {target: sources for target, sources in merged.items() if target in old or len(sources) > 1}
    absorbed = {tid for sources in merged.values() for tid in sources}
    rows = [("增", tid, entries[tid]["label_zh"]) for tid in sorted(entries.keys() - old.keys() - merged.keys())]
    rows.extend(("删", tid, old[tid]["label_zh"]) for tid in sorted(removed - absorbed))
    for tid in sorted(old.keys() & entries.keys()):
        before, after = old[tid], entries[tid]
        fields = sorted(field for field in before.keys() | after.keys()
                        if field != "hit_app_ids" and before.get(field) != after.get(field))
        old_hits = {str(uid).strip() for uid in before.get("hit_app_ids", [])}
        added, dropped = sorted(hits_by_id[tid] - old_hits), sorted(old_hits - hits_by_id[tid])
        if fields or added or dropped:
            rows.append(("改", tid, f"{before['label_zh']} → {after['label_zh']}。"
                         f"变更字段 {'、'.join(fields) or '—'}。新增命中 {', '.join(added) or '—'}，"
                         f"移除命中 {', '.join(dropped) or '—'}"))
    rows.extend(("并", target, f"{', '.join(merged[target])} → {target}（按同轴命中归并推定）")
                for target in sorted(merged))
    return rows


def _signoff_table(title, headers, rows, markdown=False):
    from report_view import E

    if markdown:
        def line(values):
            return "| " + " | ".join(E(value).replace("|", "&#124;").replace("\n", " / ") for value in values) + " |\n"
        return f"### {title}\n\n" + line(headers) + line(["---"] * len(headers)) + "".join(map(line, rows)) + "\n"

    def row(tag, values):
        return "<tr>" + "".join(f"<{tag}>{E(value).replace(chr(10), '<br>')}</{tag}>" for value in values) + "</tr>"
    return (f'<div class="table-wrap"><table class="data-table"><caption>{title}</caption>'
            f'<thead>{row("th", headers)}</thead><tbody>{"".join(row("td", values) for values in rows)}</tbody></table></div>')


def _signoff_matrix(entries, domains, roster, report_uids, hits_by_id, warnings, preset, cfg=None,
                    valid_pres_uids=None):
    from report_view import E

    cfg = cfg or {}
    legacy_domain_map = cfg.get("legacy_domain_id_map") or {}

    genre_labels = {"merge": "合成", "match_3": "三消", "hybrid_puzzle": "混变益智", "simulation": "模拟经营"}
    roster_genres = {uid: product.get("primary_subgenre") for uid, product in roster.items()}
    theme_pool = set(roster_genres)
    if valid_pres_uids is None:
        valid_pres_uids = theme_pool
    valid_pres_uids = {str(uid) for uid in valid_pres_uids}
    l2_uids = theme_pool - valid_pres_uids
    present_genres = set(roster_genres.values())
    genres = [genre for genre in genre_labels if preset == "full" or genre == "merge" or genre in present_genres]
    title = "一级题材 › 二级题材 × 品类分布矩阵"
    headers = ("二级题材（tag_id）", *(genre_labels[genre] for genre in genres), "合计（报告 / 发现池）", "状态提示")
    heat_classes = ("heat-absent", "heat-singleton", "heat-moderate", "heat-moderate", "heat-crowded")
    warned = {warning["tag_id"] for warning in warnings}
    theme_groups = defaultdict(list)
    presentation_ids = []
    for tid, item in entries.items():
        if item["axis"] == "theme_primary":
            domain_id = item.get("parent_domain")
            if isinstance(domain_id, str):
                domain_id = legacy_domain_map.get(domain_id, domain_id)
            theme_groups[domain_id].append(tid)
        elif item["axis"] == "presentation":
            presentation_ids.append(tid)
    frozen_pres_ids = [str(item.get("tag_id"))
                       for item in (cfg.get("presentation_policy") or {}).get("frozen_vocab") or []]
    ordered_pres_ids = [tid for tid in frozen_pres_ids
                        if tid in entries and entries[tid].get("axis") == "presentation"]
    ordered_pres_ids += [tid for tid in presentation_ids if tid not in ordered_pres_ids]

    domain_groups = [(domain_label, theme_groups.pop(domain_id, [])) for domain_id, domain_label in domains.items()]
    if theme_groups:
        domain_groups.append(("未归组主题材", [tid for theme_ids in theme_groups.values() for tid in theme_ids]))

    cross_title = "一级题材 › 二级题材 × 画风组合预标矩阵"
    cross_headers = ("二级题材（tag_id）", *(entries[ptid]["label_zh"] for ptid in ordered_pres_ids),
                     *(["零实机图（L2）"] if l2_uids else []), "合计（报告 / 发现池）")
    html_rows, md_rows, cross_html_rows, cross_md_rows = [], [], [], []
    for domain_label, theme_ids in domain_groups:
        if not theme_ids:
            continue
        html_rows.append(f'<tr class="group-divider"><td colspan="{len(headers)}">{E(domain_label)}</td></tr>')
        cross_html_rows.append(
            f'<tr class="group-divider"><td colspan="{len(cross_headers)}">{E(domain_label)}</td></tr>')
        for tid in sorted(theme_ids, key=lambda tid: (-len(hits_by_id.get(tid, set()) & report_uids),
                                                      -len(hits_by_id.get(tid, set()) & theme_pool), tid)):
            item = entries[tid]
            label = item["label_zh"]
            theme_label = f"{domain_label} › {label}"
            pool_hits = hits_by_id.get(tid, set()) & theme_pool
            report_hits = pool_hits & report_uids
            pool_counts = Counter(roster_genres.get(uid) for uid in pool_hits)
            report_counts = Counter(roster_genres.get(uid) for uid in report_hits)
            cells, md_cells = [], []
            for genre in genres:
                pool_count, report_count = pool_counts[genre], report_counts[genre]
                heat = heat_classes[min(report_count, 4)]
                count_text = f"{report_count} 款" if pool_count else "—"
                count_html = f"<strong>{count_text}</strong>" if report_count else count_text
                if pool_count > report_count:
                    pool_note = f"（池 {pool_count}）"
                    count_html += f" <small>{pool_note}</small>"
                    count_text += f" {pool_note}"
                cells.append(f'<td class="{heat}">{count_html}</td>')
                md_cells.append(count_text)
            statuses = []
            if pool_hits and not report_hits:
                statuses.append(("badge-muted", f"仅腰部发现（池 {len(pool_hits)} 款）"))
            if item.get("emerging"):
                statuses.append(("badge-muted", "近一年新品词"))
            if tid in warned:
                statuses.append(("badge-warn", "有告警"))
            total = f"{len(report_hits)} / {len(pool_hits)} 款"
            status_html = " ".join(f'<span class="badge {style}">{text}</span>' for style, text in statuses) or "常规"
            html_rows.append(f'<tr><th scope="row">{E(label)} <small>（{E(tid)}）</small></th>{"".join(cells)}'
                             f'<td>{total}</td><td>{status_html}</td></tr>')
            md_rows.append((f"{theme_label}（{tid}）", *md_cells, total, "、".join(text for _, text in statuses) or "常规"))
            if not bool((cfg.get("presentation_policy") or {}).get("enabled", False)):
                continue
            cross_cells, cross_md_cells = [], []
            for pres_tid in ordered_pres_ids:
                pair_pool = pool_hits & hits_by_id.get(pres_tid, set()) & valid_pres_uids
                pair_report = pair_pool & report_uids
                if not pair_pool:
                    cross_cells.append('<td class="heat-absent">—</td>')
                    cross_md_cells.append("—")
                    continue
                heat = heat_classes[min(len(pair_report), 4)]
                count_text = f"{len(pair_report)} 款"
                count_html = f"<strong>{count_text}</strong>" if pair_report else count_text
                if len(pair_pool) > len(pair_report):
                    pool_note = f"（池 {len(pair_pool)}）"
                    count_html += f" <small>{pool_note}</small>"
                    count_text += f" {pool_note}"
                cross_cells.append(f'<td class="{heat}">{count_html}</td>')
                cross_md_cells.append(count_text)
            if l2_uids:
                l2_pool = pool_hits & l2_uids
                l2_rep = l2_pool & report_uids
                if not l2_pool:
                    cross_cells.append('<td class="heat-absent">—</td>')
                    cross_md_cells.append("—")
                else:
                    count_text = f"{len(l2_rep)} 款"
                    count_html = f"<strong>{count_text}</strong>" if l2_rep else count_text
                    if len(l2_pool) > len(l2_rep):
                        pool_note = f"（池 {len(l2_pool)}）"
                        count_html += f" <small>{pool_note}</small>"
                        count_text += f" {pool_note}"
                    cross_cells.append(f'<td class="heat-missing">{count_html}</td>')
                    cross_md_cells.append(count_text)
            cross_html_rows.append(f'<tr><th scope="row">{E(label)} <small>（{E(tid)}）</small></th>'
                                   f'{"".join(cross_cells)}<td>{total}</td></tr>')
            cross_md_rows.append((f"{theme_label}（{tid}）", *cross_md_cells, total))

    head = "".join(f'<th scope="col">{E(header)}</th>' for header in headers)
    matrix = (f'<div class="table-wrap"><table class="data-table matrix-table"><caption>{title}</caption>'
              f'<thead><tr>{head}</tr></thead><tbody>{"".join(html_rows)}</tbody></table></div>')
    cross_head = "".join(f'<th scope="col">{E(header)}</th>' for header in cross_headers)
    cross = (f'<div class="table-wrap"><table class="data-table matrix-table"><caption>{cross_title}</caption>'
             f'<thead><tr>{cross_head}</tr></thead><tbody>{"".join(cross_html_rows)}</tbody></table></div>')
    presentation_enabled = bool((cfg.get("presentation_policy") or {}).get("enabled", False))
    title_axis = "题材与呈现" if presentation_enabled else "题材"
    html = ('<section class="dash-section signoff-matrix-section" id="signoff-matrix">'
            f'<h2>{title_axis}分布矩阵（中间节点审阅视图）</h2>' + matrix
            + '<p class="muted">按名单主品类（primary_subgenre）归列计数，与看板第 2 区矩阵同口径；'
              '中间节点展示词表告警与腰部观察状态，五档市场供给状态在签字后由 Stage 3 核算。</p>')
    markdown = _signoff_table(title, headers, md_rows, markdown=True)
    if presentation_enabled:
        html += '<details class="info-fold" open><summary>查看「主题材 × 呈现」预标交叉矩阵</summary>' + cross + '</details>'
        markdown += _signoff_table(cross_title, cross_headers, cross_md_rows, markdown=True)
    return html + '</section>', markdown


def _signoff_sample_ids(roster, units, l3_ids, changed_ids):
    ids = sorted(roster, key=lambda uid: (roster[uid].get("subgenre_rank") or float("inf"), uid))
    priorities = [ids[0]] if ids else []
    for candidates in ({uid for uid in ids if roster[uid].get("is_boundary_seat")},
                       {uid for uid in ids if units[uid] == "promo_or_portrait_only"} | l3_ids, changed_ids):
        candidate = next((uid for uid in ids if uid in candidates and uid not in priorities), None)
        if candidate is not None:
            priorities.append(candidate)
    return list(dict.fromkeys(priorities + ids))[:5]


def _write_signoff(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False)
    temp_path = Path(staged.name)
    try:
        with staged:
            staged.write(content)
        temp_path.replace(path)
    finally:
        temp_path.unlink(missing_ok=True)


def render_signoff(args, *, validate_vocab, extract_vocab_entries, extract_product_list,
                   seed_singleton_config) -> int:
    from report_view import E, STYLE

    draft = Path(args.vocab).resolve()
    output_dir = draft.parents[2] if len(draft.parents) > 2 else draft.parent
    output = Path(args.output).resolve() if args.output else output_dir / "tag_vocab_signoff.html"
    summary_path = Path(args.summary_md).resolve() if args.summary_md else draft.with_suffix(".md")
    gap_path = Path(args.gaps).resolve() if args.gaps else Path(args.roster).resolve().with_name("gap_register.json")
    inputs = {Path(path).resolve() for path in (draft, args.roster, args.pass1, args.prior_vocab, args.prev_vocab, gap_path) if path}
    if output == summary_path or {output, summary_path} & inputs:
        raise ValueError("signoff outputs must be distinct from each other and from the inputs")

    result, (vocab, roster, reviews, units, hits_by_id, hits_by_axis, cfg) = validate_vocab(args)
    if result["errors"]:
        try:
            output.unlink(missing_ok=True)
        finally:
            summary_path.unlink(missing_ok=True)
        print(json.dumps(result, ensure_ascii=False))
        return 2

    receipt = vocab["script_gate_receipt"]
    hashes = {"draft_vocab_sha256": digest(draft.read_bytes()), "roster_sha256": receipt["input_sha256"]["roster"],
              "pass1_sha256": receipt["input_sha256"]["pass1"]}
    roster_doc = json.loads(Path(args.roster).read_bytes().decode("utf-8-sig"))
    roster_stats = (roster_doc.get("stats") or {}) if isinstance(roster_doc, dict) else {}
    report_uids = {str(row["unified_app_id"]) for row in extract_product_list(roster_doc)
                   if row.get("in_report") is True}
    discovery_denom = roster_stats.get("total_products") or len(roster)
    report_denom = roster_stats.get("report_products") or len(report_uids)
    entries = {item["tag_id"]: item for item in extract_vocab_entries(vocab)}
    diff = _signoff_diff(read(args.prev_vocab), entries, hits_by_id, extract_vocab_entries) if args.prev_vocab else []
    diff_html = ('<section class="dash-section" id="changes"><h2>轮次 diff</h2>'
                 + (_signoff_table("词条变化", ("变化", "tag_id", "说明"), diff) if diff else "<p>词条无变化。</p>")
                 + "</section>") if args.prev_vocab else ""
    changed_ids = {uid for _, tid, _ in diff for uid in hits_by_id.get(tid, ())}
    axes = {"theme_primary": "主题材", "presentation": "呈现", "fusion_secondary": "融合"}
    domains = {domain["id"]: domain["label_zh"] for domain in cfg["primary_domains"]}
    legacy_domain_map = cfg.get("legacy_domain_id_map") or {}
    axis_tables, matches = [], defaultdict(dict)
    concentration = {"groups": [], "products": []}
    frozen_notes = []
    pres_policy = cfg["presentation_policy"]
    presentation_enabled = pres_policy.get("enabled", False)
    if not presentation_enabled:
        del axes["presentation"]
    axis_frozen = pres_policy.get("axis_frozen") is True
    warn_threshold = pres_policy["max_share_warning"]
    conc_policy = cfg["concentration_policy"]
    for axis, label in axes.items():
        rows, denominator = [], len(hits_by_axis[axis])
        for tid, item in sorted(entries.items()):
            if item["axis"] != axis:
                continue
            hits = hits_by_id[tid] & hits_by_axis[axis]
            if axis == "theme_primary":
                domain_id = item.get("parent_domain")
                if isinstance(domain_id, str):
                    domain_id = legacy_domain_map.get(domain_id, domain_id)
                primary = domains.get(domain_id, "")
            else:
                primary = ""
            share_ratio = len(hits) / denominator if denominator else 0.0
            share = f"{share_ratio:.1%}" if denominator else "—"
            in_report_hits = len(hits & report_uids)
            report_share = f"{in_report_hits / report_denom:.1%}" if report_denom else "—"
            examples = [json.dumps(item.get(field, []), ensure_ascii=False) for field in ("include_examples", "exclude_examples")]
            rows.append((tid, primary, item["label_zh"], item.get("definition", ""), len(hits), share,
                         in_report_hits, report_share, *examples, str(item.get("emerging") is True).lower()))
            for uid in hits:
                matches[uid][axis] = f"{primary} › {item['label_zh']}" if primary else item["label_zh"]
            for level, records in concentration.items():
                note = item.get("irreducibility_note") or {}
                records.extend((tid, json.dumps(row, ensure_ascii=False)) for row in note.get(level, []))
            eligible = len(hits) >= conc_policy["min_hits"] or denominator >= conc_policy["min_axis_denominator"]
            if axis == "presentation" and axis_frozen and share_ratio > warn_threshold and eligible:
                frozen_note = item.get("frozen_axis_note")
                if isinstance(frozen_note, str) and frozen_note.strip():
                    frozen_notes.append((tid, item["label_zh"], f"{len(hits)}/{denominator} ({share})", frozen_note.strip()))
        axis_tables.append((f"{label}（占比分母 {denominator} 款）",
                            ("tag_id", "一级", "短词", "定义", "命中数", "占比",
                             "报告名单命中", "报告名单占比", "纳入例", "排除例", "emerging"), rows))

    dispositions = {"exceeds recommended": "保留当前短词或缩短词名", "one hit without emerging=true": "核对实证后决定保留或归入近义标签",
                    "one hit with noise_isolation=true": "核对榜单异质样本隔离理由后决定是否保留",
                    "seed_singleton_retained": "核对基准词独立实物介质或专有空间实证及报告名单存量代表作后确认保留",
                    "official morphemes in label_zh": "核对词名是否需要改为具体对象", "small_denominator": "记录小分母，扩样后复核"}
    _, _, _, _, ss_warning_type = seed_singleton_config(cfg)
    dispositions.setdefault(ss_warning_type, dispositions["seed_singleton_retained"])
    warnings = result["warnings_structured"]
    matrix_html, matrix_md = _signoff_matrix(entries, domains, roster, report_uids, hits_by_id, warnings,
                                             args.preset, cfg, valid_pres_uids=hits_by_axis["presentation"])
    warning_table = ("告警", ("词条、告警原文与处置",), [
        (f"{w['tag_id']}｜{w['message']}\n处置  {dispositions.get(w['warning_type'], '复核两层集中度说明，裁定保留或拆分标签')}",)
        for w in warnings
    ])
    l3 = result["l3_by_subgenre"]
    l3_ids = {uid for info in l3.values() for uid in info["missing_half_app_ids"]}
    units_by_genre = defaultdict(Counter)
    for uid, unit in units.items():
        units_by_genre[roster[uid]["primary_subgenre"]][unit] += 1
    gaps = common.load_gap_register(gap_path, strict=False) if args.gaps or gap_path.is_file() else []
    enum = cfg["visual_unit_policy"]["controlled_enum"]
    unit_rows = [(genre, *(counts[unit] for unit in enum),
                  f"{l3[genre]['L3']}/{l3[genre]['roster_count']} "
                  + ", ".join(l3[genre]["missing_half_app_ids"]) if genre in l3 else "—",
                  ", ".join(sorted(uid for uid in roster if roster[uid]["primary_subgenre"] == genre
                                   and units[uid] == "promo_or_portrait_only")) or "—",
                  " / ".join(f"{g['unified_app_id']} {g.get('supplement_source', '')} {g.get('supplement_result', '')}"
                             for g in gaps if str(g.get("unified_app_id")) in roster
                             and roster[str(g["unified_app_id"])]["primary_subgenre"] == genre
                             and g.get("impact_level") in ("L2", "L3")) or "—")
                 for genre, counts in sorted(units_by_genre.items())]
    unit_table = ("判定单元与 L3", ("品类", *enum, "L3 缺半边 ID", "L2 零实机图 ID", "补图来源与结果"), unit_rows)
    samples = []
    for uid in _signoff_sample_ids(roster, units, l3_ids, changed_ids):
        review, tagged = reviews[uid], matches[uid]
        free_tags = review.get("free_tags", [])
        presentation_tags = [tag for tag in free_tags if tag.get("axis") == "presentation"]
        visual_fields = {
            field: review.get(field) or next((tag[field] for tag in presentation_tags if tag.get(field)), None)
            for field in ("screenshot_index", "primary_visual_region", "visual_unit_fallback_reason")
        }
        evidence = " / ".join(f"{tag.get('evidence_source_id') or tag.get('evidence_type') or 'Pass 1'} {tag['evidence_quote']}"
                              for tag in free_tags if tag.get("evidence_quote"))
        samples.append((f"{roster[uid].get('app_name') or uid} · {uid}",
                        "，".join(f"{label} {tagged.get(axis, '留空（缺合格实机图）' if axis == 'presentation' else '留空（未命中独立循环）')}"
                                  for axis, label in axes.items()),
                        f"叙事 {review.get('narrative_intensity') or '未记录'}／{review.get('narrative_motif') or '—'}。"
                        f"判定单元 {units[uid]}。截图 {visual_fields['screenshot_index'] or '—'}。"
                        f"观察区域 {visual_fields['primary_visual_region'] or '—'}。"
                        f"{visual_fields['visual_unit_fallback_reason'] or ''} {evidence or '已阅图源 ' + ', '.join(review['screenshots_reviewed'])}"))
    coverage = f"融合轴命中 {len(hits_by_axis['fusion_secondary'])}/{len(roster)} 款，缺独立玩法实证的产品可留空。"
    concentration_reason = (
        f"单个呈现标签占比最高 {result['presentation_max_share']:.1%}。拆分会改变覆盖口径。"
        if presentation_enabled else "按主题材与融合轴的命中分布核对集中标签。"
    )
    decisions = [
        ("词条边界", f"草稿收录 {result['vocab_count']} 词。相近词的纳入边界将决定预标归类。",
         "沿用当前定义与例子", "指定词条，修改边界后重验", "axes"),
        ("告警词处置", f"脚本报出 {len(warnings)} 条告警。保留告警词需要结合用词与命中实证。",
         "按附录逐条确认", "指定告警词，改名或归入近义标签", "warnings"),
        ("集中标签取舍", concentration_reason,
         "按现有两层说明确认标签粒度", "指定要拆分的标签和划分依据", "concentration"),
        ("融合覆盖范围", coverage + "新增融合标签需要可复核的独立玩法证据。",
         "沿用当前覆盖", "指定产品，补独立循环实证后复核", "fusion_zero_audit"),
    ]
    cards, decision_md, decision_data = [], [], []
    for number, (title, reason, default, alternative, anchor) in enumerate(decisions, 1):
        response = f"第 {number} 项选默认／备选，涉及的词条或依据是……"
        body = f"{reason} 默认 {default}。备选 {alternative}。可回复「{response}」。"
        cards.append(f'<article class="vocab-card signoff-decision-card"><h3>{number}. {title}</h3><p>{body} <a href="#{anchor}">查看依据</a></p></article>')
        decision_md.append(f"{number}. **{title}**。{body}\n")
        decision_data.append({"number": number, "title": title, "options": {"default": default, "alternative": alternative},
                              "anchor": anchor})
    count = result["fusion_candidates_retained"]
    audit = (f"本轮保留 {count} 词，未触发归零。" if count else
             json.dumps(vocab.get("fusion_zero_audit") or vocab["fusion_disposition"], ensure_ascii=False, indent=2))
    meta = "".join(f'<meta name="{name}" content="{value}">\n' for name, value in hashes.items())
    hash_lines = "\n".join(f"{name} {value}" for name, value in hashes.items())
    sample_cards = "".join(f'<article class="vocab-card" data-sample-card><h3>{E(title)}</h3><p>{E(tags)}</p><p>{E(source)}</p></article>'
                           for title, tags, source in samples)
    tables = "".join(f"<h3>{title}</h3>{_signoff_table(title, headers, rows)}" for title, headers, rows in axis_tables)
    frozen_table_html = (
        _signoff_table("冻结轴集中度说明", ("tag_id", "短词", "命中占比", "冻结轴不可再分说明"), frozen_notes)
        if frozen_notes else ""
    )
    if frozen_notes and not concentration["groups"] and not concentration["products"]:
        concentration_html = frozen_table_html
    else:
        groups = _signoff_table("集中度分组论证", ("tag_id", "判据与依据"), concentration["groups"])
        products = _signoff_table("集中度逐款明细", ("tag_id", "产品与依据"), concentration["products"])
        concentration_html = f"{frozen_table_html}{groups}{products}"
    concentration_md = ""
    if frozen_notes or concentration["groups"] or concentration["products"]:
        concentration_md_parts = []
        if frozen_notes:
            concentration_md_parts.append(
                _signoff_table("冻结轴集中度说明", ("tag_id", "短词", "命中占比", "冻结轴不可再分说明"), frozen_notes, markdown=True)
            )
        if concentration["groups"]:
            concentration_md_parts.append(
                _signoff_table("集中度分组论证", ("tag_id", "判据与依据"), concentration["groups"], markdown=True)
            )
        if concentration["products"]:
            concentration_md_parts.append(
                _signoff_table("集中度逐款明细", ("tag_id", "产品与依据"), concentration["products"], markdown=True)
            )
        concentration_md = "## 两层集中度\n\n" + "".join(concentration_md_parts)
    denoms = ('<section class="signoff-two-denoms">'
              f'<p class="signoff-denom"><strong>发现池分母 {discovery_denom} 款</strong>：本轮发现池全量，'
              '取自 product_roster.json 的 stats.total_products，三轴总览的占比与覆盖率按此分母计算。</p>'
              f'<p class="signoff-denom"><strong>报告名单分母 {report_denom} 款</strong>：'
              '取自 product_roster.json 的 stats.report_products，报告名单命中数与占比按此分母计算。</p>'
              '</section>')
    html = f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">{meta}<title>词表签字</title><style>{STYLE}</style></head>
<body><main class="dash-main signoff-shell" style="margin:20px auto;padding:0 12px">
<header class="dash-section signoff-topbar"><h1>词表签字</h1><p>本轮范围 {args.preset} · 名单 {len(roster)} 款 · {coverage}</p>
{'' if args.prev_vocab else '<p class="muted">首轮无前稿</p>'}
{denoms}
<p><a href="#script_gate_receipt">查看脚本绿灯回执</a></p><pre>{hash_lines}</pre>
<details id="script_gate_receipt"><summary>脚本绿灯回执</summary><pre>{E(json.dumps(receipt, ensure_ascii=False, indent=2))}</pre></details></header>
<section class="dash-section"><h2>决策卡</h2>{''.join(cards)}</section>{diff_html}
{matrix_html}
<section class="dash-section signoff-axis-table" id="axes"><h2>三轴总览</h2>{tables}</section>
<section class="dash-section"><h2>{len(samples)} 款样例</h2>{sample_cards}</section>
<details class="dash-section"><summary>附录</summary><h3 id="warnings">告警与处置</h3>{_signoff_table(*warning_table)}
<h3 id="concentration">两层集中度</h3>{concentration_html}<h3>判定单元与 L3</h3>{_signoff_table(*unit_table)}
<h3 id="fusion_zero_audit">融合归零审计</h3><pre>{E(audit)}</pre></details></main></body></html>"""
    markdown = (f"# 词表签字 · {args.preset}\n\n发现池分母 {discovery_denom} 款，报告名单分母 {report_denom} 款。\n\n"
                f"{coverage}\n\n" + "\n".join(f"- {line}" for line in hash_lines.splitlines())
                + "\n\n## 题材 × 品类分布矩阵\n\n" + matrix_md
                + "## 三轴总览\n\n" + "".join(_signoff_table(*table, markdown=True) for table in axis_tables)
                + "## 告警\n\n" + _signoff_table(*warning_table, markdown=True) + concentration_md + "## 判定单元与 L3\n\n"
                + _signoff_table(*unit_table, markdown=True) + f"## {len(samples)} 款样例\n\n"
                + "".join(f"### {E(title)}\n\n{E(tags)}\n\n{E(source)}\n\n" for title, tags, source in samples)
                + "## 拍板问题\n\n" + "".join(decision_md))
    html = re.sub(r"localstorage", lambda match: f"&#{ord(match[0][0])};{match[0][1:]}", html, flags=re.I)
    _write_signoff(summary_path, markdown)
    _write_signoff(output, html)
    print(json.dumps({"decision_count": len(decisions), "decisions": decision_data, "warning_count": len(warnings), **hashes,
                      "output": str(output), "summary_md": str(summary_path)}, ensure_ascii=False))
    return 0
