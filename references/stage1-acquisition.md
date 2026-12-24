# Stage 1：取数、预聚合、富化与核算规范

在 `full` 模式下，120 款标签发现池（四品类，每品类 30 款）用于全量打标富化与词表收敛，报告名单（`pilot` 为合成单品类约 13–15 款）用于大盘供给、产品卡、排行图与 CR10 核算。`full` 模式的 120 款发现池由报告名单与顺延补足的腰部席位两部分构成，报告名单本身取四品类主榜前 10、下载增补位、白名单特例与近一年新品。
在 `<报告目录>` 内产出零缺月、双源对齐的 `market_result.json`、`product_roster.json`、大盘与榜单 SVG 和 `tagging_input_bundle.json`，并落盘报告名单的图标及发现池的核心商店截图。

展示口径统一称「收入榜样本」与「其他报告席位」：主题材单格的胶囊「收入榜样本 N 款（含前十报告 M 款）」中，N 为该格主榜收入前十的报告产品与发现池第十一至第三十名非报告产品的合计，M 为 N 中已入报告名单的前十款数；金额行「报告 X 款」按该格完整报告名单计。无品类名次的报告产品（近一年新品、下载增补位、白名单特例）不入收入榜样本，列在行下明细的「其他报告席位」。展示名称不改变报告名单（`in_report: true`）的构成与取数口径。

开工前务必先读本文件，并按需对照 [sensortower-rules.md](sensortower-rules.md) 与 [yilan-rules.md](yilan-rules.md)。

---

## 一、Step 1.0：初始化与探针（1 分钟）

1. **确定 `<报告目录>` 与开机自检**：
   - 显式 `--out-dir` 优先；未指定目录时，按 `configs/workspace.json` 的 `default_report_subdir` 与 `report_root_resolution` 推导为 `<pwd>/reports/<报告目录名>/`（如 `<pwd>/reports/202611_merge_pilot/`）；脚本仍强制通过 `--out-dir` 传入绝对路径，严禁写入技能目录或 `readonly_paths_blacklist`。
   - 开工先跑 `doctor --out-dir <报告目录> --write-probe` 校验路径边界、可写性与技能包完整性，再跑 `init-run`（默认使用合成试点档 `pilot` 和系统当日，生成统计窗口并写入 `research/run_state.json`），两条命令均使用 `python -B`：
     ```text
     python -B <Skill目录>/scripts/data_pipeline.py doctor --out-dir <报告目录> --write-probe
     python -B <Skill目录>/scripts/data_pipeline.py init-run --out-dir <报告目录>
     ```
   - `doctor` 输出中的 `agent_level_checks_pending` 须由主会话按第 2 条补跑两条只读 MCP 探针；首次在本工作区运行或宿主换版本时，另补一次 `remote` 子代理读图核验。
   - 复跑历史日期时加 `--run-date YYYY-MM-DD`。全量研究加 `--preset full`。市场主窗口默认截至运行日的上一个完整自然月，共 6 个完整自然月，拆为前后各 3 个月。需要指定市场窗口末月时才加 `--window-end YYYY-MM`。
   - 新品窗按运行日滚动近 1 年，从上一年同日到运行日，双端都含当天。运行日为 2 月 29 日时，起点回退到上一年 `02-28`。`Release Date (WW)` 月枚举覆盖滚动窗触及的所有月份，入池仍按核实后的日期逐日判断。
2. **MCP 权限探针**：配合 `doctor` 返回的 `agent_level_checks_pending`，新会话首步执行 2 次最小只读调用——ST `sensortower-list-help-sections({})` 与元数据通道 `data-yilan-mcp-get-current-time({})`，确认权限有效后再取数。
3. **`full` 模式专属前置反查（`pilot` 跳过）**：
   - **混变益智子类枚举反查（1 次调用）**：按 `configs/subgenres.json` 中 `hybrid_puzzle.full_preflight_subgenre_discovery` 调 1 次 `sensortower-get-app-market-size(breakdown="game_sub_genre", custom_fields=[Hybridcasual, Puzzle])`，落盘 `research/raw/st_preflight_hybrid_puzzle_subgenres.json`。记录实际命中的 `Game Sub-genre` 列表，确认传统益智排除项（`Word` / `Trivia` / `Jigsaw` / `Hidden Objects` / `Riddle` / `Environmental`）在当前 ST 枚举中的准确拼写。2026-11-25 实测：ST 返回的是复数 `Hidden Objects`，`Riddle` 与 `Environmental` 各对应脑筋急转弯与潜行环境解谜；单数 `Hidden Object` 与 `Action Puzzle` 不是 ST 枚举，已从配置与本行删除。〔待核〕若确认 ST `exclude: true` 生效可直接下推过滤，否则一律保留在 `data_pipeline.py` 后置排除。
   - **边缘锚点复查（≤6 次调用）**：对 `configs/subgenres.json` 登记的模拟经营次级待核锚点（`Pizza Ready!`、`Burger Please!`、`My Mini Mart`、`My Supermarket Simulator 3D®`、`Idle Restaurant Tycoon`）及混变下载池边缘款（`Pocket Sort: Coin Merge Puzzle`），必要时用 `sensortower-get-sub-app-details(app_id=<ios_id>, country="US")` 核查其美区 iOS `genre / sub_genre / product_model`，记录留档。

---

## 二、取数顺序总览（严格区分「批量」与「逐个」）

`full` 模式用 120 款标签发现池（四品类，每品类 30 款）做全量打标富化与词表收敛，用报告名单（`pilot` 为合成单品类约 13–15 款）分析大盘供给、制作产品卡与排行图并核算 CR10。
`product_roster.json` 以 `in_report: true` 标记报告名单，以 `in_report: false` 和 `role: "discovery_waist"` 标记仅发现池腰部。先批量拿大盘与榜单，按统一 ID 去重锁定主榜、下载增补和白名单席位，仅为这些报告名单产品及待核 ST 新品候选拉 6 个月月序列。定选新品并冻结报告名单后，`full` 才补满每品类 30 款发现池，再分片做单品富化。

| 步骤 | 动作与接口 | 批量 / 逐个 | `pilot` 调用数 | `full` 调用数 | 原始落盘文件 |
|---|---|---|---:|---:|---|
| 1.1 | ST `get-app-market-size`：宏观 `game_product_model`（收入+下载）+ 目标品类 `game_sub_genre`（收入+下载，`pilot` 只拉 `merge`） | **批量**（单次取全 6 个月） | 4 | 10 | `research/raw/st_market_*.json` |
| 1.2 | ST `get-top-apps`（`include_app_details=true`）。各品类拉 6 个月榜单，收入主榜与合成两个单子类收入核验榜按 `configs/subgenres.json` 的 `fetch_limit` 取 `limit=50`，下载榜取 `limit=20`。`full` 混变另用 `search-entities` 核查单一特例 `Match Factory!` | **批量**（每榜 1 次） | 4 | 11 | `research/raw/st_top_*.json` |
| 1.3 | ST `get-top-apps` 新品初筛（近 3 个完整月收入榜、下载榜各取前 20，叠加滚动新品窗的 `Release Date (WW)` 月枚举、`6014` 与 `custom_fields_include_unified_apps: false`）。第三方 `competitor_new_app_rankings` 只补发现线索，第三方榜和数值不进排序池 | **批量**（每品类 3 次） | 3 | 12 | `research/raw/st_new_*.json`、`yl_new_*.json` |
| 1.4 | 仅对报告名单（`in_report: true`）与待核 ST 新品候选按统一 ID 去重，批量拉 6 个完整月的 ST 收入、下载序列。仅发现池腰部（`discovery_waist`，`in_report: false`）跳过 6 个月月序列。纯第三方线索留审计。每品类只为近 3 个完整月 ST 新品收入榜前 12 款查全球日序列 | **批量**（单次 ≤100 款） | 2–3 | 2–4 | `research/raw/st_perf_*.json`、`research/raw/st_daily_perf_*.json` |
| 1.5 | 全量发现池富化：① ST `get-app-reviews-text`（每款 1 页 30 条）、② `app_info`、③ `app_detail_desc`（含最多 5 张核心商店截图）、④ 每品类批量 `competitor_category_rankings` + `material_appgrowing`。图标仅下载报告名单，腰部跳过 | ①②③ **逐个**，④ **批量** | **约 45 次逐个调用**（主会话直跑） | **覆盖 120 款，每品类拆 2 个 `remote` 子代理（共 8 个分片），每片最多 15 款、45 次逐个富化调用，单子代理硬上限 50 次** | `research/raw/st_rev_*.json`、`yl_app_*.json`、`yl_materials_*.json` |
| 1.6 | 本地跑 `data_pipeline.py build` → `research_tools.py market` → `data_pipeline.py add-lifetime-downloads` → `research_tools.py chart` | 本地纯标准库脚本 | 3–5 条命令 | 7–10 条命令 | `research/data/*`、`research/charts/*`、`research/media/*` |

---

## 三、核心步骤执行细则

### 3.1 大盘与合成双子类合并（Step 1.1）
- **宏观参照**：拉取 `breakdown: "game_product_model"`, `date_granularity: "month"`, `os: "unified"`, `regions: []` 的近 6 个完整自然月 `revenue` 与 `downloads`，提取 `Casual`、`Hybridcasual`、`Hypercasual` 三条月度曲线。
- **品类大盘**：
  - `merge` 大盘按收入、下载各查询一次，使用 `breakdown: "game_sub_genre"`，同时传 `values: ["Match Merge 2", "Match Merge 3"]`。两个子类在两项指标的 6 个完整月中须逐月齐备。`data_pipeline.py build` 同月相加，单月缺任一子类就把该月合计记为缺失。`market_input.json` 的 `subgenre_breakdown_audit.merge` 保留子类月值与期间合计。
  - `match_3`（`Match Swap`）：按 `configs/subgenres.json` 的 `st_filter.custom_fields` 取 6 个月的 `revenue` 与 `downloads`。
  - `simulation`：传 3 条 `custom_fields`（`Game Genre = Simulation` AND `Game Sub-genre ∈ [Tycoon / Crafting, Time Management, Idler, Simulator]` AND `Game Product Model ∈ [Casual, Hybridcasual]`），按月拉 6 个月 `revenue` 与 `downloads`，由 `data_pipeline.py` 将 4 子类同月求和为 `simulation` 大盘。 模拟经营按 `configs/subgenres.json` 继续排除 ST `Breeding`（纯生物繁育养成）。词表新增动物一级题材后仍沿用这项排除规则，以维持模拟经营大盘、Top10 与 CR10 的口径连续性。
  - `hybrid_puzzle`：传 `Game Product Model = Hybridcasual` AND `Game Genre = Puzzle` 拉 6 个月 `revenue` 与 `downloads`（如已核实排除子类，扣除经典二合/三合/三消与传统益智子类对应的月度行）。

### 3.2 收入主榜、合成归属核验与双层选品（Step 1.2）
1. **收入主榜（全品类必做）**。每启用品类按 `configs/subgenres.json` 的 `fetch_limit: 50` 拉 `metric: "revenue", limit: 50, include_app_details: true`。合成的收入榜、下载榜均同时传两个子类。
   - **合成收入榜归属核验**。以相同窗口、全球口径和上限（`limit: 50`）另取两个单子类收入榜。用 `data_pipeline.py check-coverage --merged <合并收入榜.json> --singles <Merge2收入榜.json> <Merge3收入榜.json>` 按 `unified_app_id` 核验合并榜（Top 50）全部记录均在两个单子类榜的并集中。要求 `unattributable_rows == 0`。
   - **末位（第 50 名）容差为 0.5%**。合并榜末位收入须达到单子类并集中榜外最高收入的 99.5%。若无榜外记录，边界检查通过。将结果记入 `stage1_manifest.json` 的 `ranking_coverage_audit`。
   - 合并榜（Top 50）允许有合理的榜外记录，归属核验只要求合并榜的记录能在单子类榜并集中查到。
2. **下载榜与下载增补位**。每启用品类拉 `metric: "downloads", limit: 20, include_app_details: true`，上限与 `source_rank_limit: 20` 一致。
   - 对 `configs/subgenres.json` 中 `download_supplement.enabled == true` 的品类（`full` 模式下的 **`simulation`** 与 **`hybrid_puzzle`**），从下载榜前 20 名中剔除已入围本品类收入 Top10、命中 `excluded_sub_genres` 或 `excluded_apps` 的项后，取前 **5 款**进入报告名单，标记 `role: "download_supplement"`、`in_report: true` 与 `include_in_auto_cr10: false`。
   - 对未开启下载增补的品类（`merge`、`match_3`），下载榜仅作辅助参照，不因下载榜额外扩编报告名单或发现池。
3. **单一标签缺口白名单特例（仅 `full` 模式 `hybrid_puzzle`）**：
   - 仅按 `configs/subgenres.json` 的 `hybrid_puzzle.whitelist_exceptions` 纳入 `Match Factory!`（已核实美区 iOS `6449094229`，ST 标为 `Puzzle / Match Pair / Casual`），用 `sensortower-search-entities` 取得 `unified_app_id` 后合入 `hybrid_puzzle` 报告名单。标记 `role: "whitelist_exception"`、`in_report: true` 与 `include_in_auto_cr10: false`。**绝不放开整个 `Match Pair + Casual` 过滤池**。
4. **跨列去重与边缘 `get-sub-app-details` 核查**：
   - 展示顺序由 `display_order` 决定（`merge > match_3 > hybrid_puzzle > simulation`）。同一 `unified_app_id` 跨品类命中时，用 `cross_category_priority` 归列（`merge > match_3 > simulation > hybrid_puzzle`），每款产品只计一次。
   - 对 `simulation` 命中 `Simulator` 子类但名称疑似非商业拟真（载具/物理/恶作剧）的产品，以及 `hybrid_puzzle` 榜中名称含 `Merge` / `Word` / `Trivia` / `Sneak` 的边缘产品，调用 `sensortower-get-sub-app-details(app_id=<ios_id>, country="US")` 查验 `game_intel_data`；确认不符口径者移出候选名单并记录到 `product_roster.json` 的 `excluded_audit` 供附录披露。
5. **120 款发现池与报告名单的两阶段分工**
   - **Phase 1（报告名单，`in_report: true`）**。按 `cross_category_priority` 跑完四品类，锁定各品类收入主榜前 10 名（`role: "top10_revenue"`，`include_in_auto_cr10: true`）、混变益智和模拟经营各 5 个下载增补席（`include_in_auto_cr10: false`）、混变益智白名单特例 `Match Factory!`（`include_in_auto_cr10: false`），以及按 3.3 定选的各品类近一年真新品 5 席。`pilot` 仅跑合成报告名单，跳过腰部扩充。
   - **Phase 2（仅发现池腰部，`role: "discovery_waist"`，`in_report: false`，`include_in_auto_cr10: false`）**。`full` 模式按 `cross_category_priority` 依次扫描各品类收入主榜（上限 50），从第 11 名起顺延，跳过已入任一品类报告名单、命中排除表或已归属更高优先级品类的产品，连同报告名单补满每品类 30 款，四品类合计 120 款，保留其他品类的报告保底席。
   - 仅发现池腰部（`discovery_waist`，`in_report: false`）只做打标富化，6 个月 ST 月序列与图标一律跳过，不进报告名单、`market_input.json`、CR10 与排行图。

### 3.3 新品初筛与真新品核验（Step 1.3）
1. **ST 前置初筛**。取 `run_state.json` 的 `Release Date (WW)` 月枚举（`YYYY/MM`），叠加 `unified_app_primary_categories: ["6014"]`、`custom_fields_include_unified_apps: false` 与本品类过滤条件。在近 3 个完整自然月内分别拉收入、下载 Top20，开启 `include_app_details: true`。
2. **第三方软启动线索**。按品类调用 `competitor_new_app_rankings(play=<external_play_ids>, start_date=<近3月起>, end_date=<近3月止>, min_downloads=50000)`。在 `new_release_union_audit.json` 按 `unified_app_id` 去重并记录 `discovery_channel`（ST 收入榜、ST 下载榜或第三方）。第三方榜与数值只作线索。仅经 ST 核实并满足排序条件的候选进入排序池，纯第三方线索留在审计。
3. **真新品二次核验与定选（每品类固定五席）**
   - 只为近 3 个完整月 ST 新品收入榜前 12 款查询全球日粒度收入与下载。审计标 `daily_status: "required"`，其他候选标 `"not_needed"`。将日粒度回执存为 `research/raw/st_daily_perf_*.json`，在 `research/data/stage1_manifest.json` 的 `st_daily_performance_metrics.revenue` 与 `st_daily_performance_metrics.downloads` 列出来源文件名。
   - 日序列起点严格早于 `cutoff_date`，建议取门槛日前推两个自然月的月初，终点为新品滚动窗末日。实际起点写入 `stage1_manifest.json` 的 `st_daily_query_start_date`，在 `new_release_union_audit.json` 顶层同步记录 `daily_query_start_date`。按 `unified_app_id` 和 `date` 对齐。收入字段为 `revenue`（也可为 `revenue_usd` 或 `revenueInUsdAbsolute`），下载字段为 `downloads`（也可为 `downloadsAbsolute`）。应查日序列缺失时在 `gap_register.json` 登记 `L1`，在词表签字前补齐。
   - 候选审计记录 `revenue_status`（有 ST 收入证据为 `ok`，否则为 `no_data`）、`fetch_status`（月收入序列已取为 `fetched`，待取为 `pending`，纯第三方无 ST 收入线索为 `not_needed`）及 `ranking_eligible`。为待核 ST 候选拉取 6 个完整月的收入与下载月序列，再定选。上市前空月补 `0.00`，上市当月及以后缺月记为缺失。上市后序列不全的候选不参与排序。
   - `effective_launch_date` 优先取 ST 全球收入或下载日序列中的最早正值日，其次取并集审计中的 ST 核实日期 `first_observed_date_st`。两处均无可用日期时，记 `excluded_launch_unverified`，并记录统一 ID 与原因。门槛日含当天，首发日等于 `cutoff_date` 时置 `is_cutoff_boundary_date: true`。早于门槛的产品移出新品池并记剔除审计，保留主榜资格。晚于滚动窗末日的候选也移出。首发晚于 6 个月完整月统计窗末日且仍在滚动窗内的，保留在新品审计，记录暂缺完整月序列，不参与增量五席排序。
   - 将 `effective_launch_date` 与商店 `publisher_start` 分字段保留。若一方日期缺失，或两者分居门槛两侧，在 `product_roster.json` 的 `launch_date_reconciliation_audit` 写明统一 ID、两种发行日、门槛日与原因。老游戏换皮重发、主机或 PC 老 IP 移植、老品买量翻红记入剔除审计。仅处于单区软启动且通过核验的新品标 `release_stage: "soft_launch"`。
   - 净收入差额为**最近 3 个完整月的 ST 净收入合计减去此前 3 个完整月的合计**。按净收入差额降序，同额按同期下载增量降序，再按统一 ID 升序。下载增量使用同一对三个月窗口。
   - `merge`、`match_3` 取收入排序前五席。`simulation` 与 `hybrid_puzzle` 先取收入增量前三席，再从未入选产品按下载增量降序取两席。下载增量相同时按净收入差额降序，再按统一 ID 升序。合格候选不足五席时登记池子缺口，按 Stage 4 的 `L1` 闸门处理。
   - 第 5 席与第 6 名的净收入差额相对差按 `(第 5 席净收入差额 − 第 6 名净收入差额) / 第 5 席净收入差额` 计算。低于 `15%` 时，第 5 席输出 `is_boundary_seat: true`，新品审计表披露第 6 名两段三个月净收入合计、净收入差额及同期下载增量的实数。第 6 名缺席或第 5 席净收入差额为零时，审计表注明相对差无法计算。正文不得用单一边界席推导题材趋势。

### 3.4 批量 6 个月序列与四品类分轮富化上限（Step 1.4 – 1.5）
1. **批量拉序列（Step 1.4）**。仅对报告名单（`in_report: true`）中的 Top10、下载增补、白名单特例及待核 ST 新品候选，按 `unified_app_id` 全局去重，分批（每批 ≤100 个）调用 `sensortower-get-app-performance-metrics` 拉取 6 个完整自然月的收入与下载，再按 3.3 定选新品并冻结报告名单。仅发现池腰部（`discovery_waist`，`in_report: false`）跳过月序列，纯第三方线索只留审计。`frozen_roster_6m_revenue_usd` 仅计报告名单内产品的 6 个月净收入，用于报告名单内的 Tag 占比。合成 CR10 的分母为同期合成全大盘净收入。
   - 报告名单产品完成 6 个月月序列和发行日期核对后，按 `data_pipeline.py build` 输出的 `lifetime_download_batches` 逐批拉齐全部报告名单产品的累计下载月序列，原始回件存到各批 `raw_file`；在 `research_tools.py market` 核算后、出图前运行 `python -B <Skill目录>/scripts/data_pipeline.py add-lifetime-downloads --out-dir <报告目录>`。累计读数只落 `lifetime_totals`，不进 6 个月窗口和 `market_input.json`，不参与 CR10 与排行图。任一批次 `raw_file` 缺失均直接阻断（返回退出码 2），严禁只跑首批次而将剩余批次挂缺口跳过；单款产品在已拉回件内确无正值月份时由脚本自动跳过该单品并记录 `skipped_no_positive_month`。
   - **缺产品级市场收入须登记缺口**。报告名单产品在 `market_result.json` 中缺产品级近 6 个月收入总计（`revenue_6m_usd`）时保留 `null`，严禁补 `0` 或估填。该产品须在 `research/data/gap_register.json` 登记对应缺项（写明 `unified_app_id` 与缺收入原因）；报告产品缺收入却未登记时，`compile_report.py build` 直接退 `2`。登记前先核查该款在 ST 双端的名称与发行商映射：核对 `sub_apps` 的 iOS 与 Android 双端名称、`publisher_name`（缺者由第三方 `app_info` 回填并记来源）与统一 ID 是否指向同一款产品，排除因双端名称不一致或发行商映射错位造成的取数缺口；核查结论一并写入缺口登记。
2. **单品富化（Step 1.5）**。为 `full` 模式下全量 120 款发现池采集 ST 评论、商店元数据与最多 5 张核心商店截图，并按品类批量取买量辅证。`pilot` 的富化范围为合成报告名单。
   - **ST 评论**：调 `get-app-reviews-text` 查近 60–90 天美区 iOS 英文评论（`limit=30`）；无美区 iOS 时改查 Android `languages: ["en"]`。
   - **商店元数据与截图**：按 ST `sub_apps` 构造 `app_key` 调 `app_info`（必验 `APP_ID != null`，同时识别 `publisher_area` 是否纯中国大陆发行以置 `cn_ios_only` 标记）与 `app_detail_desc`（取英文完整描述与最多 5 张 `screenshot_urls`）。凡入围产品的 ST 回执缺 `publisher_name`，均用第三方元数据 `app_info` 回填 `publisher_name`。在审计中记录回填来源，ST 数值沿用原回执。
   - **买量辅证与图标索引（按品类批量）**。每品类调 1 次 `competitor_category_rankings(dim="m_app_id")` 对齐 `m_app_id`，再按分片批量调 1–2 次 `material_appgrowing`，为每款产品取高曝光前 3–5 条英文 slogan。`gameIcon` 仅供报告名单下载图标，腰部跳过。
3. **四品类调用量硬上限与子代理分片**：
   - **单会话／单子代理的逐个富化调用硬上限为 50 次**。ST 评论、`app_info` 和 `app_detail_desc` 计入逐个调用，按品类拉取买量辅证计为批量调用。
   - `pilot`（合成约 13–15 款，约 45 次）：在主会话 Round 1 内一次完成。
   - `full` 模式由主会话完成 Step 1.0–1.4 并补满发现池后，将每品类 30 款拆分给 2 个 `isolation: "remote"` 子代理（共 8 个分片，覆盖 120 款，严禁 `worktree`）。每个子代理不超过 15 款与 45 次逐个富化调用，守住单子代理 50 次硬上限。各子代理先跑只读 MCP 探针，原始响应直接写入共享的 `<报告目录>/research/raw/`。

---

## 四、Step 1.6：管道构建、核算与出图命令

1. 主会话核对 `<报告目录>/research/raw/` 齐全（有 `truncated: true` 的第三方响应先跑 `data_pipeline.py fetch-oss`），生成原始文件索引 `<报告目录>/research/data/stage1_manifest.json`。
2. 先运行 `build` 生成 `product_roster.json` 与 `run_state.json`（含 `lifetime_download_batches`），按 `lifetime_download_batches` 逐批拉齐全部累计下载原始回件落盘后，再依次运行 `market`、`add-lifetime-downloads` 与 `chart`（全部退出码须为 `0`）：
   ```text
   python -B <Skill目录>/scripts/data_pipeline.py build \
     --out-dir <报告目录> \
     --manifest <报告目录>/research/data/stage1_manifest.json

   python -B <Skill目录>/scripts/research_tools.py market \
     --input <报告目录>/research/data/market_input.json \
     --output <报告目录>/research/data/market_result.json

   python -B <Skill目录>/scripts/data_pipeline.py add-lifetime-downloads \
     --out-dir <报告目录>

   python -B <Skill目录>/scripts/research_tools.py chart \
     --input <报告目录>/research/charts/macro_dual_axis_spec.json \
     --output <报告目录>/research/charts/macro_dual_axis.svg \
     --metadata <报告目录>/research/charts/macro_dual_axis.json
   ```
   （对全部已生成的品类双轴趋势图 `*_dual_axis_spec.json`〔`full` 全月齐备时覆盖 `merge`、`match_3`、`hybrid_puzzle`、`simulation` 四品类，`pilot` 为 `merge`〕与排行图 `*_rank_spec.json` 依次运行 `research_tools.py chart`，生成对应 `.svg` 与 `.json` 元数据。）
3. `data_pipeline.py build` 自动完成：
   - 仅对报告名单（`in_report: true`）下载每款 1 张图标至 `research/media/icons/`（供内嵌 HTML），仅发现池腰部（`in_report: false`）跳过图标下载。全量 120 款发现池每款下载最多 5 张核心商店截图至 `research/media/screenshots/`，供 Stage 2 读图，截图不内嵌 HTML。
   - 生成 `product_roster.json`、`market_input.json`（含 `merge` 月度序列与 `subgenre_breakdown_audit`、前后 3 月 `sum`、`percent_change`、`contribution`、`ratio` 近似 RPD、`concentration` CR10）和 `tagging_input_bundle.json`。`market_input.json`、CR10 与排行图只计报告名单的产品，`tagging_input_bundle.json` 覆盖全量 120 款发现池。
   - 更新 `research/run_state.json` 为 `stage1_done`。

---

## 五、Stage 1 出口与阶段衔接

- **阶段收口落盘**。确认 `market_result.json` 0 缺月、0 冲突、`tagging_input_bundle.json` 与图片全部落盘后，执行阶段收口命令（校验 Stage 1 产物并同步落盘 `research/run_state.json`、`research/handoff_resume.md`、`research/data/packet_manifest.json` 三件套，状态更新为 `stage1_done`）。收口会核验报告名单产品的累计下载批次完整度与 `market_result.json` 中的 `lifetime_totals`，缺批未跑时硬拦阻断收尾：
  ```text
  python -B <Skill目录>/scripts/data_pipeline.py checkpoint --out-dir <报告目录> --stage stage1_done
  ```
- **单人单工作区推进与跨会话续跑**：取消为防上下文长度而强行换会话的手写接力仪式。同会话不断连时可直接进入 Stage 2（读取 [stage2-tagging.md](stage2-tagging.md)），停在唯一中间节点（Pass 1.5 受控词表签字）；需要分段或跨会话续跑时，新会话先读 `<报告目录>/research/handoff_resume.md` 并按指引加载 `references/stage2-tagging.md`。**未到中间节点时严禁生成 `handoff_questions.md`**。
