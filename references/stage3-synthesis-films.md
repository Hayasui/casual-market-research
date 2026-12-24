# Stage 3：供给差矩阵、立项机会卡与影视剧情借鉴规范

本阶段读取已冻结的 `research/data/market_result.json`、`product_roster.json` 与 `tagged_corpus.json`，生成 `supply_matrix.json` 与 `opportunities.json`。启用影视参考时另生成 `film_refs.json`。成稿文案使用读者能直接理解的研究口径与客观数据。`full` 模式下，`product_roster.json` 与 `tagged_corpus.json` 覆盖全量 120 款标签发现池。矩阵供给计数、6 个月 ST 净收入、代表产品与机会卡均仅按报告名单（`in_report: true`）核算，仅发现池腰部（`discovery_waist`，`in_report: false`）不计入供给格。

---

## 一、供给差热力矩阵（`research/data/supply_matrix.json`）

`configs/tag_blacklist.json` 的 `presentation_policy.enabled` 默认为 `false`。停用时，打标的呈现槽退出必填项和主槽计数。看板收起呈现矩阵行、主题材 × 呈现组合、机会卡的建议呈现和呈现胶囊，以及产品筛选栏里的呈现按钮。主题材矩阵、机会卡及其余统计照常发布。改为 `true` 后，按 Stage 2 补齐呈现词，再重跑打标核验与编译。启用时，产品顶层 `zero_gameplay: true`、顶层 `visual_unit: "promo_or_portrait_only"` 或呈现标签内同值，任一成立即从呈现格的款数、收入、代表作、下钻和组合统计中剔除该产品。该产品仍可计入主题材。

### 三层对应框架

一级题材 `parent_domain` 对应受控词表的 11 类题材域，用来给矩阵分组。二级题材 `theme_primary` 对应矩阵行，按 `naming_track` 分成两轨：

- `venue_loop`（业态空间轨）：有明确的经营建设或养成要素的游戏。
- `object_operation`（对象操作轨）：有明确的重复操作对象、无功能性经营建设循环的游戏。产品级 `outer_loop_tier` 取 `none`（无外围循环）或 `cosmetic_meta`（纯外观装修 Meta）时归此轨；`venue_loop` 承接 `functional_progression`（功能性进度门槛）与 `tycoon_sim`（真实经营模拟）。纯外观装修与收集养成不算经营建设，功能性进度门槛及以上算经营建设；`venue_skin`（具体包装、题材场所包装）独立成维，不参与档位判定。

对象操作轨另设转译层「场景标签」，以本行二级题材的 `tag_id` 关联 `scene_tags.json`。场景标签只供衍生参考，不参与打标或矩阵计数。走到产品层时，用非受控的 `venue_skin` 记录每款产品的「具体包装」，不用具体包装替代二级题材或场景标签。表 2.1b 表题为「有明确的重复操作对象、无功能性经营建设循环的游戏」；其一级题材在表 2.1a 没有对应分组时，加灰标「本期未收录同一级题材的经营建设词」。

矩阵供给徽章的判据统称「供给判断依据」，见 1.2。

### 1.1 两类互补视图
1. **视图 A · Tag × 品类供给热力矩阵**：主题材按业态空间轨、对象操作轨拆成两张静态表。呈现启用且有呈现行时，独立呈现表排在两张主题材表之后。
   - **`full` 候选品类列**：合成、三消、混变益智、模拟经营。各表分别折去全零品类列。标签链接至附录词表。
   - **主题材单格与方案 B 下钻**：胶囊显示「收入榜样本 N 款（含前十报告 M 款）」，金额行分列「报告 X 款 · US$ …」。净收入和前两款代表产品仍取完整报告名单，代表产品按近 6 个月 ST 净收入降序。行下明细分为主榜前十报告产品和「其他报告席位」，发现池第十一到三十名的非报告产品另列参照。两张主题材表行内均按行汇集 `venue_skin` 包装词，但仅表 2.1b（对象操作轨）在包装词组首加「具体包装：」前缀（`.row-scene-chips-prefix`）并对胶囊套用 `.is-venue-skin-chip` 中性弱化样式，表 2.1a 沿用原 `.row-scene-chip` 胶囊、无前缀。报告产品缺产品级收入时保留 `null` 并显示「收入未取到（见附录五缺项登记）」，不写 US$ 0.00；该格有缺收入产品时附「（有效收入 cov/cnt 款）」。
   - **仅在发现池命中的标签**：签字词表中仅在 120 款标签发现池命中、报告名单零命中的标签保留矩阵行。报告名单零命中时，热力级别为 `absent`。主题材格的报告名单命中与发现池参照均为零时显示 `—`；有参照时仍可由胶囊展开。行旁灰标为「仅十一到三十名发现」。
   - **历史兼容注记**：旧称「仅腰部发现」对应现版的「仅十一到三十名发现」。业态空间轨仍锁定「需求存疑（样本待观察）」，对象操作轨仍为「仅作衍生参考」。新版两张主题材表的观察标记与下钻不再使用「头部／腰部」称谓。
   - **四档热力着色**：
     - `0 款` → `heat_level: "absent"`（虚线浅灰）。主题材格的报告名单命中为 0 款、发现池第十一到三十名有命中时，仍显示「收入榜样本 N 款（含前十报告 0 款）」胶囊和 `US$ 0.00`。仅报告名单命中、发现池参照与净收入均为零的纯空格显示 `—`。
     - `1 款` → `heat_level: "singleton"`（浅琥珀）
     - `2–3 款` → `heat_level: "moderate"`（浅绿）
     - `≥4 款` → `heat_level: "crowded"`（深绿）
   - **`pilot` 单品类规则**：只核算合成（`merge`）。矩阵不设其余三品类列，其余品类的缺失说明留在品类明细区。`cells` 仅填写 `enabled_subgenres` 启用的品类格，按名册 `primary_subgenre` 归类。呈现启用时，试点的组合统计见视图 B。
2. **视图 B · 高频「主题材 × 呈现」二元组合对照表（呈现启用时）**：
   - `full` 用于观察同一题材在不同画风与渲染形态中的供给差，按报告名单（`in_report: true`）展示组合的命中款数与代表产品。`pilot` 展示合成样本中各命中组合的款数与代表产品。

### 1.2 右侧「合成供给状态」双轨 7 档量化判据

| 信号徽章 | `signal_code` | 判定条件（`full` 四品类，按判断优先级依次匹配） |
|---|---|---|
| **仅作衍生参考** | `derivative_ref` | 全部 `naming_track: "object_operation"` 对象操作轨主题材行优先锁定此中性徽章（不论合成或他类命中多少；即使报告名单零命中且仅腰部有样本仍保持「仅作衍生参考」，不标合成空白） |
| **供给充足** | `merge_proven` | 业态空间轨（`naming_track: "venue_loop"`）在合成报告名单命中恰好 1 款，且该款具备合成主榜前 10 资格（`roles` 含 `"top10_revenue"`）；无括号副标 |
| **供给充足（合成扎堆）** | `crowded` | 合成 ≥3 款（业态空间轨或呈现轴） |
| **供给充足（合成常规）** | `merge_regular` | 合成 2 款（业态空间轨或呈现轴） |
| **供给不足（合成空白）** | `spillover_gap` | 业态空间轨（或呈现轴）合成 0 款，其余三类合计 ≥2 款，且其余三类命中产品 6 个月 ST 净收入合计 ≥ $20M |
| **供给不足（合成偏少）** | `low_supply` | 合成 1 款且其余三类合计 ≥2 款。业态空间轨先判 `merge_proven`。呈现轴按款数判定 |
| **需求存疑（样本待观察）** | `niche_watch` | 其余未达上述门槛情形（如他类样本偏少或打标缺失）。仅在 120 款发现池命中、报告名单四品类全零的业态空间轨观察行也锁定此状态 |

`full` 在矩阵样本说明后紧接一段合成供给状态判据脚注，说明双轨判级口径、**七档细分状态**及其判定条件。呈现轴（`presentation`）仅按报告名单适用后五档 `crowded`、`merge_regular`、`spillover_gap`、`low_supply` 和 `niche_watch`，跳过对象操作轨的 `derivative_ref` 与主榜单品的 `merge_proven`。`pilot` 只在合成列填实测供给，省略「合成供给状态」列和判据脚注。

先核对打标覆盖与主题材 `naming_track`，再按表取一个状态。打标资料不足时用「需求存疑（样本待观察）」。仅在发现池命中的观察行按 1.1 的轨道规则判定。禁止把这类观察行标成合成空白或用作立项推荐。

对象操作轨行保留「仅作衍生参考」主徽章，不参与合成供给状态分级；为披露合成侧供给事实，`supply_matrix.json` 的对象轨行另给 `merge_supply_fact`（`report_count` 为合成报告名单命中款数、`top10_count` 为其中主榜前十款数、`revenue_6m_usd` 为合成命中产品 6 个月 ST 净收入合计）。`report_count > 0` 时，看板在「仅作衍生参考」徽章下附一行紧凑事实「合成报告 K 款 · US$ …」。该事实只作供给事实披露，不改徽章，也不把对象轨行计入合成供给状态或立项推荐。

### 1.3 矩阵读数与来源对应

| 对象 | 取数与显示 |
|---|---|
| 矩阵行 | 以受控词表的 `tag_id` 匹配，公开显示中文标签 |
| 主题材组 | 显示**一级题材**分组标题（取自 `primary_domains` 共 11 个一级题材，含「城镇与地标」`town_community`、「动物」`animals`、「悬疑探案」`mystery_crime` 与「工业与交通」`industry_transport` 等），命中与读数仍落在**二级题材**行 |
| 品类归属 | 按名册的 `primary_subgenre` 对到品类格，供给格取报告名单（`in_report: true`），排除 `discovery_waist` |
| 产品款数 | `count` 为完整报告名单中的命中款数，同一标签、同一品类内按 `unified_app_id` 计一次。主题材胶囊另用 `top30_count` 和 `report_count`，不以 `count` 代替 |
| 收入读数 | 从 `market_result.json` 绑定该格命中且在报告名单内（`in_report: true`）的产品的 6 个月 ST 净收入；缺产品级收入的报告产品保留 `null`，看板显示「收入未取到（见附录五缺项登记）」，有缺收入时附有效覆盖数「（有效收入 cov/cnt 款）」 |
| 代表产品 | 按该格命中且在报告名单内（`in_report: true`）产品的近 6 个月 ST 净收入降序取前 2 款，链接到同一款产品卡 |
| 零命中 | 主题材格的报告名单命中与发现池参照均为零时显示 `—`。仅在发现池命中的标签保留观察行 |
| 未覆盖 | 保留缺失说明，不能用 `—` 代替 |
| 合成供给状态 | 按 1.2 核对该行的 `naming_track`、打标覆盖与报告名单读数。观察行的状态见 1.1 的历史兼容注记 |

外部 `supply_matrix.json` 在 `theme_rows` 与 `presentation_rows` 中按 `tag_id` 逐行对应重算矩阵，`cells` 的键须与 `enabled_subgenres` 一致。`full` 的每行必填非空字符串 `signal_code`，且须与编译器重算值一致。

| `supply_matrix.json` 字段 | 含义 |
|---|---|
| `theme_rows[].naming_track` | 主题材所属轨道：`venue_loop`（业态空间轨）或 `object_operation`（对象操作轨） |
| `cells[sg].top30_count` | 胶囊的 N：本格主榜前十报告产品与发现池第十一至第三十名非报告产品的合计 |
| `cells[sg].report_count` | 胶囊的 M：N 中已入报告名单的主榜前十命中款数 |
| `cells[sg].report_products` | 主榜前十命中的报告产品，按 `subgenre_rank` 升序 |
| `cells[sg].offlist_report_products` | 命中且在报告名单内、无榜位或排在第 30 名之后的产品 |
| `cells[sg].count` | 完整报告名单命中总款数，供热力着色、`_validate_matrix_cells` 与机会卡供给校验使用 |
| `cells[sg].revenue_6m_usd` | 完整报告名单命中产品的 6 个月 ST 净收入合计。合成供给状态也按完整报告名单核算 |
| `cells[sg].revenue_covered_count` | 有效覆盖数：该格报告名单命中产品中有产品级 6 个月收入读数的款数，用于看板附注「（有效收入 cov/cnt 款）」 |
| `cells[sg].revenue_missing_products` | 缺产品级收入的报告名单命中产品清单；缺收入产品保留 `revenue_6m_usd: null`，不写 0，不计入收入合计，且须在 `gap_register.json` 登记 |
| `theme_rows[].merge_supply_fact` | 仅对象操作轨行：合成报告名单命中款数 `report_count`、其中前十款数 `top10_count` 与合成 6 个月 ST 净收入合计 `revenue_6m_usd` |

跨品类融合产品仍按名册的 Sensor Tower 主类计入大盘、CR10 与矩阵格。Township 沿用模拟经营（`simulation`）归属，不改归三消（`match_3`）。各项统计照常核对该产品的入榜资格。

机会卡或跨品类分析若要引用 Township 的独立三消循环，只引用本轮语料实际记录的 `fusion_secondary` 标注 `independent_match3_loop`。这条标注说明融合玩法，不把模拟经营产品的三消副循环计入三消主榜。

新增的两项计数与两份产品清单只写在主题材的品类格。主题材表按一级题材分组，组内沿用报告名单命中总数降序。跨列重复的产品只计一次。
呈现启用时，视图 B 在 `full` 模式下取同一批报告名单（`in_report: true`）的打标样本。同一款产品有实机图且同时具有两个标签时计入该组合。

`full` 用 120 款标签发现池收敛词表，报告名单由四品类主榜前 10、下载增补位、白名单特例与近一年新品合并去重。矩阵说明中的报告名单款数取实际值，不把非报告产品计入净收入。混变益智与合成、三消、模拟经营维度正交，不与其余三类相加求和。市场盘面的品类横比表也显示这条提醒。

`pilot` 只覆盖合成品类。报告名单由合成主榜前十和入选的近一年新品合并去重，不设下载增补位或白名单特例。

#### `scene_tags.json` 契约（云端产出，本地不编造）

云端把场景标签写入 `research/data/scene_tags.json`。该文件独立于按确定规则重算的 `supply_matrix.json`。`rows` 是以 `tag_id` 为键的对象，键须与 `object_operation` 对象操作轨矩阵行完全一致，每行填写 2–3 条场景标签。

| 字段 | 填写规则 |
|---|---|
| `source_tag_id` | 填本行的 `tag_id` |
| `place`、`loop`、`conflict` | 分别填写场所、循环一句和冲突引子，均为非空字符串 |
| `evidence_level` | 填「已观察事实」「转译假设」或「待核问题」 |
| `unified_app_id`、`source`、`source_locator` | 已观察事实须填写三项。产品 ID 须在名册与打标语料中均可查到 |
| `metric_ref` | 有市场读数时必填，填写非空指标引用 ID。无市场读数时省略该键，不填 `null`。 |

`source_locator` 用冒号分成三段。第一段前缀须与 `source` 对应，第二段须与 `unified_app_id` 完全相同。第三段按下列规则回查。

- 商店描述句用 `desc:<unified_app_id>:<整句原文>`，评论摘录用 `review:<unified_app_id>:<整句原文>`。归一空白后，第三段须与该产品在 `tagged_corpus.json` 中对应来源的一条整句引文相等。
- 截图图序用 `shot:<unified_app_id>:<NN_NN>`。第三段由两组两位数字组成，首组须在该产品的截图图序清单中。

`full` 阶段 `scene_tags.json` 为必产件，缺失或 `rows` 为空时 `compile_report.py build` 与 `stage3_done` 收口均退 `2`；旧兼容仅限 `pilot` 与草稿，此时表 2.1b 每行保留「场景标签（待生成）」占位。表注「场景标签为 AI 发散成果，仅供参考」仅在当次存在真实场景标签数据时输出。

最小结构示例包含一行两条标签。提交时按实际矩阵补齐其余对象操作行。

```json
{
  "rows": {
    "<对象操作 tag_id>": [
      {
        "source_tag_id": "<对象操作 tag_id>",
        "place": "<场所>",
        "loop": "<循环一句>",
        "conflict": "<冲突引子>",
        "evidence_level": "已观察事实",
        "unified_app_id": "<unified_app_id>",
        "source": "商店描述句",
        "source_locator": "desc:<unified_app_id>:<整句原文>",
        "metric_ref": "<指标引用 ID>"
      },
      {
        "source_tag_id": "<对象操作 tag_id>",
        "place": "<场所>",
        "loop": "<循环一句>",
        "conflict": "<冲突引子>",
        "evidence_level": "转译假设"
      }
    ]
  }
}
```

---

## 二、立项机会卡（`research/data/opportunities.json`）

看板第 2 区分为「2.1 跨品类标签供给矩阵」和「2.2 立项方向候选」。2.1 展示矩阵、样本说明和判据脚注。呈现启用时，二元组合表收在折叠层。2.2 展示机会卡或占位说明。

开放的 `L2` 缺项按 `affected_claim_types` 划分。用数组逐项列受影响的判断。只涉及「呈现占比」「代表作」「建议呈现」的归呈现域，涉及其他判断的归核心域。`allowed_release_scope` 用一句话写清暂停与可发布的内容。例如「暂停呈现矩阵、主题材 × 呈现组合与建议呈现。主题材供给矩阵与机会卡可发布。」

- 只有呈现域缺项时，发布主题材供给矩阵与机会卡，收起呈现矩阵行、主题材 × 呈现组合及建议呈现。
- 有核心域缺项时，收起机会卡和矩阵供给状态，第 2.2 节保留停用说明。第 2 节按缺项编号列出暂停范围和原因。
- 开放缺项未填 `affected_claim_types` 时按核心域处理。机会卡非空时编译退出 `2` 并报缺项编号。机会卡为空时输出页面，并在第 2.2 节显示「L2 缺项未关闭，机会卡与矩阵信号已停用」。

- **`pilot` 占位**。占位屏只列三项，分别为判据、所需数据和启用阈值。判据沿用本章全量判据，所需数据包括四品类月序列、受控打标与每张机会卡的证据。完整机会卡启用阈值按 `configs/subgenres.json` 的 `opportunity_enable_conditions` 执行，四品类零缺月、盲检达标、低置信项全部裁决、每张卡都有证据四项须同时成立。该档允许 `opportunities.json` 的 `cards` 为空数组，例如 `{"preset": "pilot", "cards": []}`。
- **`full` 完整机会卡**。输出 **4–6 张**，确立两类并存且每类各 **2–3 张**（「可直接参考的题材组合」`direct_reference` 与「跨品类衍生题材组合」`cross_genre_derivative`），每张填齐下表全部必填字段，缺栏时编译校验报错。启用完整机会卡时，编译器要求 `tagged_corpus.json` 已通过盲检且无未裁决的 `confidence == "low"` 产品，并检查各 `enabled_subgenres` 启用品类的月度净收入和下载零缺月。样本榜单中的缺席只说明榜单现状。
  1. **`direct_reference`（「可直接参考的题材组合」）**：源标签 `theme_primary` 必须来自 `"venue_loop"` 业态空间轨，他类报告名单已有验证（`other_cnt >= 1`）且合成报告名单缺席或偏少（`merge_count <= 1` 且 `signal_code` 非 `crowded`/`merge_regular`/`merge_proven`），`title` 采用 `一级题材 › 二级题材`。
  2. **`cross_genre_derivative`（「跨品类衍生题材组合」）**：源标签 `theme_primary` 必须来自 `"object_operation"` 对象操作轨，从跨品类高流水或新品关卡操作提炼爽点，转译衍生出二合新空间整理或经营命题——`title` 必须写新衍生空间／经营命题（去空白 `>= 4` 字、不含 `"×"`，**严禁原样照搬操作标签名**），且必填非空 `derived_merge_space`。

| 序号 | JSON 字段 | 必填内容与写法要求 |
|---:|---|---|
| 1 | `opp_id`、`opportunity_type`、`title`、`target_tag_ids`、`derived_merge_space` | 唯一 ID（如 `opp_01`）；`opportunity_type` 填 `direct_reference`／`可直接参考的题材组合`（2–3 张）或 `cross_genre_derivative`／`跨品类衍生题材组合`（2–3 张）；`title` 按所属类别写「一级题材 › 二级题材」或新衍生空间／经营命题（禁照搬操作标签名）；`target_tag_ids` 为 1–3 个唯一非空字符串，均须为受控 `tag_id`。停用呈现轴时只填主题材和有实证的融合词。至少含 1 个对应轨道的 `theme_primary`，且每个 `theme_primary` 源锚点在报告名单至少命中 1 款；衍生类卡另必填非空 `derived_merge_space` |
| 2 | `benchmark_products`、`supply_gap_metrics` | `benchmark_products` 在 `full` 必填非空对象数组 `[{"unified_app_id": "...", "subgenre_id": "..."}]`（全为报告名单内且命中目标标签，至少 1 款非合成品类产品命中本卡 `theme_primary` 源锚点，其名册 `primary_subgenre != "merge"`）；`supply_gap_metrics` 列合成当前供给读数与已验证品类的代表产品及 6 个月 ST 净收入。所填的 `merge_count`、`other_count` 与 `other_revenue_6m_usd` 须与重算矩阵一致，收入容差为 0.01 美元。多个源锚点按其报告名单命中的去重并集计算。**所有 ST 数值以 `metric_ref` 指向 `market_result.json`** |
| 3 | `new_release_validation` | `linked_new_app_ids` 为数组，有引用时每项须为 Stage 1 核验的近 12 个月新品（写明验证还是推翻该方向，附产品锚点与近 3 月绝对增量）；数组为空时，**必须显式填 `status: "unvalidated_cross_category_inference"` 与文案「暂无近 12 月新品验证，属存量跨品类推断」** |
| 4 | `merge_fit_conditions`、`order_carrier` | `merge_fit_conditions` 为 2–3 条非空字符串组成的数组，从合成核心体验出发写成立条件（棋盘 48px 图块辨识度、6–8 阶合成链自然度、订单与局外装修/剧情推进咬合方式）；`order_carrier` 为两类卡共有的**必填**非空字符串，设想二合棋盘可承载的订单载体与产出链 |
| 5 | `merge_waist_counterexamples`、`merge_waist_counterexamples_note`、`counterexamples_and_costs` | `merge_waist_counterexamples` 为必填数组。目标题材行有名单外合成产品时，每条反例须填该行产品的 `unified_app_id` 与非空 `note`。目标行合成腰部为空时填 `[]`，同时在 `merge_waist_counterexamples_note` 解释原因。`counterexamples_and_costs`（**主要风险与成本**）说明合成头部缺席或偏少的原因，写明美术或剧情产能成本、棋盘视觉同质风险、长线付费深度瓶颈或已知反例代价 |
| 可选 | `analogy_counterexamples` | 跨题材对照数组，每条填写非空 `unified_app_id`、可借鉴点 `borrowable_point` 和差异 `difference` |
| 6 | `audience_fit_questions`、`min_validation_actions`、`research_angles`、`linked_film_ids` | `audience_fit_questions`（**必填**非空字符串或全部非空字符串的非空数组）列出欧美 35+ 女性受众契合疑问；`min_validation_actions` 为 1–3 条非空字符串组成的数组，写可落地的低成本前置验证动作；`research_angles`（`full` **必填** 3–5 条非空字符串）给出供用研预查证和向本地化专家提单的现实证据检索入口（`pilot` 可留空 `[]`）；`linked_film_ids` 启用影视时绑定 1–2 部 `film_id`，关闭时留空 |
| 可选 | `recommended_presentation` | 呈现启用时，在标题下另列「建议呈现」。可填呈现文案或受控呈现 `tag_id`。省略时取目标标签里的呈现词条。停用时留空 |

### 2.1 卡片文案与读数

用研团队用这份内部看板筛选待深挖的题材，并向本地化专家提单。`research_angles` 写待核的证据和检索入口。

「可直接参考的题材组合」（`direct_reference`）承接 `venue_loop` 业态空间轨中他类已有验证、合成报告名单缺席或偏少（且非 `merge_proven`）的可直接迁入题材；「跨品类衍生题材组合」（`cross_genre_derivative`）从 `object_operation` 对象操作轨的跨品类高流水或新品关卡操作提炼爽点，转译出二合新空间整理或经营命题。
机会卡的品类徽章使用正式中文名，与矩阵列头一致。混变益智品类的徽章写「混变益智」。

| 卡片小标题 | 读取字段 |
|---|---|
| 衍生二合空间命题（仅衍生类卡） | `derived_merge_space` |
| 合成适配要点 | `merge_fit_conditions` |
| 订单载体设想 | `order_carrier` |
| 合成腰部试水反例与主要风险 | `merge_waist_counterexamples` + `counterexamples_and_costs`（对应「主要风险与成本」） |
| 欧美 35+ 女性受众契合疑问 | `audience_fit_questions` |
| 立项前验证建议 | `min_validation_actions` |
| 近一年新品表现 | `new_release_validation` |
| 用研调研方向建议 | `research_angles`（`full` 必填 3–5 条并展示） |

编译器按目标题材行重算报告名单款数，核对 `supply_gap_metrics`，再生成摘要和标杆摘要。多个主题材源行按产品去重。标杆的品类和产品链接来自 `benchmark_products`。手写的 `summary_line` 和 `supply_gap_metrics.benchmark_summary` 可省略。若填了「某品类报告名单 N 款」一类断言，编译器会核对相应品类的重算值。省略品类时按目标行的报告名单总计核对。数值冲突时退出 `2`，报出卡号、字段、手写值和重算值。

编译器检查手写摘要、手写标杆摘要和机会卡连读后的正文。包装名紧接产品名时退出 `2`，报出卡号和字段。两段之间只有空白，或分别落在相邻节点里，也视为粘连。`venue_skin` 和 `app_name` 优先取自对应的 `benchmark_products` 条目。包装缺省时依次查 `tagged_corpus` 和名册，产品名缺省时依次查名册和 `tagged_corpus`。

`order_carrier` 去掉空白和标点后按全文判等。相同的两张卡会被拒收，编译退出 `2` 并报出两个卡号。两张卡可以共用同一组标杆，订单载体归一后仍不同便可通过撞车检查。

候选段的收入、下载、增长等市场读数须通过 `supply_gap_metrics.metric_refs` 引用 `market_result.json` 中的记录。编译器从引用取数，含有手填市场读数的句子留在输入材料中。报告名单款数由矩阵直接重算，合成链的阶数、前置测试样本量等普通数量照常展示。

新品验证文案说明新品支持或推翻了哪个方向，并链接到对应新品卡。

跨品类衍生卡的两段式字段为 `mechanism_evidence`（机制实证）和 `scene_tags`（场景标签）。两项须成对提供，均为非空数组。`full` 阶段两段为必产件：跨品类衍生卡缺两段、只填其一或任一项为空数组时，`compile_report.py build` 与 `stage3_done`／`delivered` 收口均退 `2`。旧兼容仅限 `pilot` 与草稿（两段均缺省的旧卡）。

`mechanism_evidence` 每项填写非空 `statement`。`scene_tags` 每项填写 `place`（场所）、`loop`（循环一句）和 `conflict`（冲突引子）。两段与表 2.1b 共用 `source_tag_id`（矩阵源行）、`evidence_level`（已观察事实／转译假设／待核问题）、`unified_app_id`（证据产品）、`source`（商店描述句／评论摘录／截图图序）和 `source_locator`（沿用 `desc:`／`review:`／`shot:` 定位格式）。`source_tag_id` 须指向本卡目标标签中的对象操作词。已观察事实按第 1.3 节回查对应产品的整句原文或截图图序。

两段中的市场读数须填写 `metric_ref`，指向本卡 `supply_gap_metrics.metric_refs` 中条目的 `id`、`ref` 或从 0 开始编号的默认名 `mref_<idx>`。

### 2.2 产品引用与品类核对

机会卡引用的标杆与新品均须属于报告名单（`in_report: true`）并命中本卡目标标签。引用所填的 `subgenre_id` 须与名册 `primary_subgenre` 一致，按该品类核对矩阵所在行。`full` 的标杆中至少 1 款非合成品类产品须命中本卡 `theme_primary` 源锚点。仅在 120 款发现池命中、报告名单全零的「仅腰部发现」观察行不得直接开立项机会卡。

- `benchmark_products` 格式为 `[{"unified_app_id": "...", "subgenre_id": "..."}]`，按报告名单逐项核对产品 ID 和品类。未知 ID、非报告名单产品、品类错填或与矩阵该行不一致均报错。
- `merge_waist_counterexamples` 的每条 `unified_app_id` 都须属于目标题材行的 `cells.merge.waist_products`，并在冻结名册中归入 `primary_subgenre: "merge"`。只有产品名或引用其他题材行的产品时，编译会报出机会卡编号及反例下标。
- 跨题材产品填入 `analogy_counterexamples`。该产品的 `unified_app_id` 应在目标行腰部之外。用 `borrowable_point` 写可借鉴的做法，用 `difference` 写与本卡题材或玩法的差异。
- 新品用 `new_release_validation.linked_new_app_ids` 引用，按冻结名册核验 `primary_subgenre` 和 `is_new_release: true`。名册有可解析的新品窗口和首发日时，编译器也核对 `effective_launch_date` 是否在窗内（含起止日）。

### `full` 的 `opportunities.json` 结构示例

尖括号内均为待回填项。生产数据的 `merge_count` 和 `other_count` 按重算结果填整数，`other_revenue_6m_usd` 填美元数值。`metric_refs` 的 `json_pointer` 填实际 `totals` 数组下标，`match.entity_id` 取名册的 `entity_id`。生产环境须配齐 4–6 张（每类各 2–3 张），下例各示 1 张，影视挂接沿用 3.1 的全量要求。`recommended_presentation` 仅呈现启用时填写，默认留空。

```json
{
  "preset": "full",
  "cards": [
    {
      "opp_id": "opp_01",
      "title": "器物工坊 › 古董修复",
      "opportunity_type": "可直接参考的题材组合",
      "target_tag_ids": ["antique_restoration"],
      "benchmark_products": [
        {"unified_app_id": "<标杆产品 ID>", "subgenre_id": "<矩阵该行对应品类 ID>"}
      ],
      "supply_gap_metrics": {
        "merge_count": "<合成列实际款数>",
        "other_count": "<他类实际款数>",
        "other_revenue_6m_usd": "<他类近 6 月 ST 净收入总额（美元）>",
        "metric_refs": [
          {
            "label": "标杆产品近6月ST净收入",
            "result": "market",
            "json_pointer": "/totals/<该记录在 totals 数组中的实际下标>",
            "match": {"entity_id": "app_<标杆产品 unified_app_id>", "metric": "revenue"},
            "digits": 2,
            "divisor": 1000000,
            "suffix": "M USD"
          }
        ]
      },
      "new_release_validation": {
        "status": "unvalidated_cross_category_inference",
        "linked_new_app_ids": [],
        "note": "近 12 个月高增新品中暂未出现同组合验证样本，当前属存量格局差异推断。"
      },
      "merge_fit_conditions": [
        "器物修复天然具备破损→清理→打磨→复原的多阶视觉递进，适配 6–8 阶合成链。",
        "单件器物背后附带独立小故事，可按单元剧节奏切分章节，降低长线主线编剧耦合度。"
      ],
      "order_carrier": "修复委托单与待修器物清单：顾客送修传家瓷器、老式怀表与油画框，交付修复成品解锁展厅陈列。",
      "merge_waist_counterexamples": [
        {
          "unified_app_id": "<目标行合成腰部试水产品 ID>",
          "app_name": "<合成腰部试水产品名>",
          "note": "早期以单一修缮委托试水但后期图鉴与订单反馈断层，留存承压。"
        }
      ],
      "counterexamples_and_costs": [
        "纯器物轮廓在棋盘缩略图下辨识度弱于食物与家具，需强色彩与高光区分品阶。",
        "温情治愈基调在冷启动买量 CTR 上通常弱于强冲突狗血剧情，前期获客成本需预留余量。"
      ],
      "audience_fit_questions": [
        "欧美 35+ 女性受众对冷门文物修复题材的初始点击意愿是否足以支撑低买量 CPI？",
        "缺少抓马家族冲突时，仅靠器物修复的单元叙事能否支撑 D30 长线留存？"
      ],
      "min_validation_actions": [
        "制作 3 组对比买量静态图（古董修复轻悬疑 vs 传统豪宅翻修），测欧美女性受众 CTR 差值。",
        "搭 2 条 7 阶器物合成链做 48px 手机实屏盲测，核验无文字提示下的品阶可辨识率。"
      ],
      "research_angles": [
        "查目标市场博物馆和地方档案中的古董修复记录，收集有图像资料的器物与工序。",
        "查当地工艺博物馆近期热门展览的介绍、影像和访客评论，记录游客提到的器物。",
        "查看修复纪录片的选题与 Steam 同题材单机的玩家评论，收集观众和玩家反复提到的修复步骤。"
      ],
      "linked_film_ids": ["film_01", "film_02"]
    },
    {
      "opp_id": "opp_02",
      "title": "复古百货仓的分拣收纳屋",
      "recommended_presentation": "rounded_bright_volume",
      "opportunity_type": "跨品类衍生题材组合",
      "derived_merge_space": "复古百货货仓与社区杂货店的分拣整理、货架补齐及街角店铺经营命题",
      "target_tag_ids": ["goods_sort_match"],
      "benchmark_products": [
        {"unified_app_id": "<混变标杆产品 ID>", "subgenre_id": "hybrid_puzzle"}
      ],
      "supply_gap_metrics": {
        "merge_count": "<合成列实际款数>",
        "other_count": "<他类实际款数>",
        "other_revenue_6m_usd": "<他类近 6 月 ST 净收入总额（美元）>",
        "metric_refs": []
      },
      "new_release_validation": {
        "status": "unvalidated_cross_category_inference",
        "linked_new_app_ids": [],
        "note": "暂无近 12 月二合衍生验证新品，属跨品类操作爽点转译假设。"
      },
      "merge_fit_conditions": [
        "将货架杂物归类的清柜爽感转译为二合棋盘的套装凑齐与整箱封装产出链。",
        "局外以杂货货仓逐格清理并补齐陈列柜为空间推进节拍，自然承接订单消耗。"
      ],
      "order_carrier": "街区顾客采购清单与货仓箱装补货单，合成套装货品完成整架上架。",
      "merge_waist_counterexamples": [],
      "merge_waist_counterexamples_note": "发现池内暂无命中该题材的名单外合成产品。",
      "analogy_counterexamples": [
        {
          "unified_app_id": "<目标行腰部之外的跨题材产品 ID>",
          "borrowable_point": "参考按箱交付、验收后开放下一排陈列柜的节奏。",
          "difference": "对照产品交付同类家具，这张卡要交付由多种货品组成的补货箱。"
        }
      ],
      "counterexamples_and_costs": [
        "立体杂物在 48px 二合平面格子上容易撞色撞形，美术辨识度打磨成本高。",
        "需验证长线合成留存与纯即时货架三消爽感的转化损耗。"
      ],
      "audience_fit_questions": [
        "欧美 35+ 女性受众更偏好快节奏货架消除还是慢节奏合成理货补货？",
        "高频日用品图标在连续游玩 30 分钟后是否出现视觉疲劳？"
      ],
      "min_validation_actions": [
        "用复古百货理货经营题材对比常规餐厅翻修做买量图 CTR 测试。",
        "制作 1 组 30 格货柜清理＋订单交付短原型验证操作爽感迁移度。"
      ],
      "research_angles": [
        "盘点北美社区超市与复古杂货店高辨识度商品门类及货架陈列视觉特征。",
        "分析头部货架归类产品玩家评论中高频提及的「解压整理」触发点与挫败点。",
        "检索海外家居收纳短视频热门场景，收集易被女性受众共鸣的整理主题。"
      ],
      "linked_film_ids": ["film_03"]
    }
  ]
}
```

---

## 三、影视剧情借鉴（`research/data/film_refs.json`）

### P5 影视开关

`enable_film_refs` 默认关闭，`pilot` 与 `full` 均适用。
关闭时跳过选片，不产出 `film_refs.json`，`stage3_done` 不强检该文件。
开启后按 3.1 的地域与数量规则选片，并按 3.2 和 3.3 核验来源与格式。
成稿中的影视锚点显示中文片名，链接指向相应影视卡。

### 3.1 选片地域与数量规则
- **`pilot`** 按命中产品数降序取前两个高频现状标签，每个标签配一部欧美剧影，共 **两部**。卡片挂接对应标签，带灰标「高频现状对照·非立项推荐」，可省略机会卡挂钩。
- **`full`** 按 `opportunities.json` 的机会卡分组，启用影视参考和完整机会卡时，编译器强检总计 **6–8 部**、每张卡挂接 **1–2 部**，每部影片的 `linked_opportunity_id` 须指向有效机会卡。优先选取欧美高知名度剧集与电影，机会卡明确指向亚洲文化、日系治愈或东亚生活题材时可纳入高口碑日韩作品。

### 3.2 来源深读要求（严禁只摘 IMDb 短梗概）
- **禁止**仅依据 IMDb 首页一两句简介或豆瓣一句话短评扩写剧情。
- 必须通过 `web-search` 或 `chromium-headless` 实际读取以下长剧情来源之一，并在每部作品下登记完整 `evidence_source_id` 与 URL（`provider` 统一写 `"公开维基与影评资料"`）：
  1. 英文 **Wikipedia `Plot` / `Premise` / `Synopsis`** 完整章节；
  2. **Fandom Wiki** 剧集/角色主线剧情页；
  3. 含完整中段转折与结局梳理的**长篇剧情影评或分集总览**。

### 3.3 硬格式红线（`compile_report.py` 静态拦截）
1. **完整剧情段落数**：`plot_paragraphs` 数组必须严格包含 **2–3 段完整叙事**（每段建议 120–260 字，禁止写成 3 句提纲或分点清单）：
   - **第 1 段**：故事背景设定、核心场景与主角初始困境/触发事件；
   - **第 2 段**：主线核心冲突、关键人物关系网与中段关键反转/升级；
   - **第 3 段**（或 2 段式后半段）：矛盾推进、高潮解决与结局/季末悬念（须给出真实结局或首季收束，不能停在「于是展开了一段奇妙旅程」）。
2. **可借用叙事钩子**：`narrative_hook` 限 **1 句话（≤40 字）**。`pilot` 写作品与高频标签的对照点，`full` 写可供立项借用的叙事结构点（如「单元委托串联主线秘密的双向解锁结构」）。
3. **片名、年份与禁填项**。每部必填 4 位整数 `release_year`（1900–2100）。渲染为《中文名》（年份），英文原名用 `<i>` 斜体。具体上映日期（月/日）、演员与主演名单、目标受众三类仍禁止，拦截项见 `configs/workspace.json` 的 `film_reference_policy.forbidden_film_fields`。

### `full` 的 `film_refs.json` 结构示例

```json
{
  "films": [
    {
      "film_id": "film_01",
      "title_zh": "大楼里只有谋杀",
      "title_orig": "Only Murders in the Building",
      "release_year": 2021,
      "region_group": "US",
      "linked_opportunity_id": "opp_01",
      "narrative_hook": "封闭复古公寓内的邻里探案与日常互助，天然适配分房间解锁的轻量悬疑章节。",
      "plot_paragraphs": [
        "故事发生在纽约上西区一座历史悠久的豪华公寓大楼内，三位年龄与性格迥异的住客因共同痴迷一档真实犯罪播客而偶然相识。大楼内一名年轻住户突然离奇身亡，警方迅速以自杀结案，但三人从现场遗留的零散物品与电梯监控盲区中察觉蹊跷，决定联手私下查明真相并同步录制自己的探案播客。",
        "随着调查逐层展开，三人拜访整栋大楼内形形色色的邻居，逐步拼凑出死者与大楼传奇珠宝劫案、过往住客恩怨之间的隐秘联系。他们在彼此试探与争执中建立起跨越代际的信任，同时不断发现看似友善的邻居各自隐藏着财务危机与陈年秘密，而真正的幕后黑手也在暗中监视着播客进展。",
        "在一次次误判嫌疑人并险遭灭口后，三人顺着一枚关键器物线索锁定了潜伏在身边的真凶，成功洗刷被诬陷住户的冤屈。首季案情告破之际，大楼天台却再度出现新的神秘事件与指向主角团的误会，为后续持续探索新楼层与新住客秘密留下了长线悬念。"
      ],
      "evidence_source_ids": ["web_plot_omitb_wiki"]
    }
  ],
  "sources": {
    "web_plot_omitb_wiki": {
      "provider": "公开维基与影评资料",
      "url": "https://en.wikipedia.org/wiki/Only_Murders_in_the_Building",
      "observation_scope": "Wikipedia 剧集主线与首季剧情梗概",
      "retrieved_at": "2026-11-24",
      "status": "ok",
      "text": "完整阅读 Wikipedia Premise 与 Season 1 剧情综述核实人物关系与结局走向。"
    }
  }
}
```

---

## 四、Stage 3 完成检查

阶段产物落盘后执行收口命令。命令校验 `supply_matrix.json` 与 `opportunities.json`，开启影视参考时再校验 `film_refs.json`；`full` 阶段同时强检 `research/data/scene_tags.json` 非空与跨品类衍生卡的两段式字段，缺项退 `2`。通过后写入 `research/run_state.json`、`research/handoff_resume.md` 与 `research/data/packet_manifest.json`，将状态更新为 `stage3_done`。未到中间节点时跳过 `handoff_questions.md`。

```text
python -B <Skill目录>/scripts/data_pipeline.py checkpoint --out-dir <报告目录> --stage stage3_done
```

无需人工停顿，同会话可直接进入 Stage 4 编译、校验与浏览器视觉目检；单人跨会话续跑先读 `research/handoff_resume.md`。
