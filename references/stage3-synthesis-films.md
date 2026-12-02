# Stage 3：供给差矩阵、立项机会卡与影视剧情借鉴规范

本阶段读取已冻结的 `research/data/market_result.json`、`product_roster.json` 与 `tagged_corpus.json`，生成 `supply_matrix.json` 与 `opportunities.json`。启用影视参考时另生成 `film_refs.json`。成稿文案使用读者能直接理解的研究口径与客观数据。`full` 模式下，`product_roster.json` 与 `tagged_corpus.json` 覆盖全量 120 款标签发现池。矩阵供给计数、6 个月 ST 净收入、代表产品与机会卡均仅按报告名单（`in_report: true`）核算，仅发现池腰部（`discovery_waist`，`in_report: false`）不计入供给格。

---

## 一、供给差热力矩阵（`research/data/supply_matrix.json`）

### 1.1 两类互补视图
1. **视图 A · Tag × 品类供给热力矩阵**（拆为「主题材轴」与「呈现轴」两段，段内按跨品类命中总数降序）：
   - **全量模式（`full`）列结构**：`标签｜合成｜三消｜混变益智｜模拟经营｜合成供给状态`。标签链接至附录词表。
   - **`full` 单格内容**：仅从报告名单（`in_report: true`）取数 `命中产品数` + `该格产品 6 个月 ST 净收入合计`（白名单特例与下载增补位单注，不重复累加跨列产品）+ `1–2 个头部产品简称`（带产品卡锚点）。零命中的单元格显示 `—`。
   - **仅腰部发现的标签**：签字词表中仅在 120 款标签发现池命中、报告名单零命中的标签保留矩阵行。四个品类格统一标 `—`（`heat_level: "absent"`），不计发现池腰部的款数或收入。标签旁加灰标「仅腰部发现（发现池 N 款）」，右侧「合成供给状态」锁定「需求存疑（样本待观察）」（`niche_watch`），严禁标为「供给不足（合成空白）」。
   - **四档热力着色**：
     - `0 款` → `heat_level: "absent"`（虚线浅灰，显示 `—`）
     - `1 款` → `heat_level: "singleton"`（浅琥珀）
     - `2–3 款` → `heat_level: "moderate"`（浅绿）
     - `≥4 款` → `heat_level: "crowded"`（深绿）
   - **`pilot` 单品类降级规则**：仅 `merge` 有打标数据。其余三列标 `status: "missing"`，渲染为 `data-status="missing"`，文案为「待四品类全量扩充」。试点的组合统计见视图 B。
2. **视图 B · 高频「主题材 × 呈现」二元组合对照表**：
   - `full` 用于观察同一题材在不同画风与渲染形态中的供给差，二元组合频次与占比仅按报告名单（`in_report: true`）统计。`pilot` 只列合成样本中组合的命中产品数与占比。

### 1.2 右侧「合成供给状态」量化判据

| 信号徽章 | `signal_code` | 判定条件（`full` 四品类） |
|---|---|---|
| **供给不足（合成空白）** | `spillover_gap` | 合成 0 款，其余三类合计 ≥2 款，且其余三类命中产品 6 个月 ST 净收入合计 ≥ $20M |
| **供给不足（合成偏少）** | `low_supply` | 合成 1 款，且其余三类合计 ≥2 款 |
| **供给充足（合成常规）** | `merge_regular` | 合成 2 款 |
| **供给充足（合成扎堆）** | `crowded` | 合成 ≥3 款 |
| **需求存疑（样本待观察）** | `niche_watch` | 以上四档均未命中，含他类样本不足或打标未覆盖。严禁包装成蓝海推荐。仅在 120 款发现池命中、报告名单四品类全零的「仅腰部发现」观察行也锁定此状态 |

`full` 在矩阵样本说明后紧接一段合成供给状态判据脚注，说明三类主标、五个细分档及其判定条件。`pilot` 不输出「合成供给状态」列和判据脚注。矩阵只在合成列填实测供给，视图 B 的组合占比以已冻结合成打标产品总数为分母。

先核对打标覆盖，再按表取一个状态。打标未覆盖、无法判定时用「需求存疑（样本待观察）」。仅在 120 款发现池命中、报告名单四品类全零的「仅腰部发现」观察行锁定「需求存疑（样本待观察）」，不得标为「供给不足（合成空白）」或包装成蓝海推荐。

### 1.3 矩阵读数与来源对应

| 对象 | 取数与显示 |
|---|---|
| 矩阵行 | 以受控词表的 `tag_id` 匹配，公开显示中文标签 |
| 主题材组 | 显示**一级题材**分组标题（取自 `primary_domains` 共 11 个一级题材，含「动物」`animals`、「悬疑探案」`mystery_crime` 与「工业交通」`industry_transport` 等），命中与读数仍落在**二级题材**行 |
| 品类归属 | 按报告名单（`in_report: true`）的 `subgenre_id` 对到该行的品类格，排除 `discovery_waist` |
| 产品款数 | 只计报告名单（`in_report: true`）内的命中产品，同一标签、同一品类内按 `unified_app_id` 计一次 |
| 收入读数 | 从 `market_result.json` 绑定该格命中且在报告名单内（`in_report: true`）的产品的 6 个月 ST 净收入 |
| 代表产品 | 只取该格命中且在报告名单内（`in_report: true`）的产品，链接到同一款产品卡 |
| 零命中 | 该格显示 `—`，保留零款对应的热力底色。仅在 120 款发现池命中、报告名单全零的标签保留矩阵行，四格标 `—`，旁注「仅腰部发现（发现池 N 款）」 |
| 未覆盖 | 保留缺失说明，不能用 `—` 代替 |
| 合成供给状态 | 按 1.2 核对该行的打标覆盖与相关品类读数，显示中文状态。仅在 120 款发现池命中、报告名单全零的观察行保留四格 `—` 与旁注「仅腰部发现（发现池 N 款）」，状态锁定「需求存疑（样本待观察）」 |

视图 A 在 `full` 模式下按报告名单（`in_report: true`）的跨品类命中总数在各段内降序排列，跨列重复的产品只计一次。全零的「仅腰部发现」观察行排在段末，可按发现池命中数降序排列。
视图 B 的命中款数与占比在 `full` 模式下取同一批报告名单（`in_report: true`）的打标样本。组合命中依据为同一款产品同时具有两个标签。

`full` 在矩阵下方显示以下说明，其中 `[报告名单款数]` 取实际报告名单款数。

本矩阵以 120 款标签发现池收敛词表，本表的 [报告名单款数] 款样本覆盖四品类主榜前 10、下载增补位、白名单特例与近一年新品的并集，各品类格的产品款数与 6 个月 ST 净收入仅按报告名单核算，仅在发现池命中、报告名单零命中的词条保留观察行，四格标 —、旁注「仅腰部发现」且状态锁定「需求存疑（样本待观察）」；「供给不足（合成空白）」仅表示报告名单内无对应产品，不代表市场腰部无供给。混变益智与合成、三消、模拟经营维度正交，不与其余三类相加求和。

市场盘面的品类横比表下方也显示这句正交提醒。

`pilot` 在同一位置说明合成单品类的实际冻结样本数与覆盖范围。

---

## 二、立项机会卡（`research/data/opportunities.json`）

看板第 2 区分为「2.1 跨品类标签供给矩阵」和「2.2 立项方向候选」。2.1 展示矩阵、样本说明和判据脚注，二元组合表收在折叠层。2.2 展示机会卡或试点占位屏。

- **`pilot` 占位**。占位屏只列三项，分别为判据、所需数据和启用阈值。判据沿用本章全量判据，所需数据包括四品类月序列、受控打标与每张机会卡的证据。完整机会卡启用阈值按 `configs/subgenres.json` 的 `opportunity_enable_conditions` 执行，四品类零缺月、盲检达标、低置信项全部裁决、每张卡都有证据四项须同时成立。该档允许 `opportunities.json` 的 `cards` 为空数组，例如 `{"preset": "pilot", "cards": []}`。
- **`full` 完整机会卡**。输出 **3–5 张**，每张填齐下表的 **6 栏**，缺栏时编译校验报错。样本榜单中的缺席只说明榜单现状。

| 序号 | JSON 字段 | 必填内容与写法要求 |
|---:|---|---|
| 1 | `opp_id`、`title`、`target_tag_ids`、`opportunity_type` | 唯一 ID（如 `opp_01`）、按「一级题材 › 二级题材」填写的标题、2–3 个受控 `tag_id`、机会类型徽章（`合成空白` / `画风差异` / `玩法融合` / `已有新品验证`） |
| 2 | `supply_gap_metrics` | 合成当前供给读数与已验证品类的代表产品与 6 个月 ST 净收入；**所有 ST 数值以 `metric_ref` 对象指向 `market_result.json`**，编译时自动转为 `[[metric]]` 绑定 |
| 3 | `new_release_validation` | 关联 Stage 1 核验的近 12 个月新品（写明验证还是推翻该方向，附产品锚点与近 3 月绝对增量）；若无对应新品，**必须显式填 `status: "unvalidated_cross_category_inference"` 与文案「暂无近 12 月新品验证，属存量跨品类推断」** |
| 4 | `merge_fit_conditions` | 从合成核心体验出发写 2–3 条成立条件：棋盘 48px 图块辨识度、6–8 阶合成链自然度、订单与局外装修/剧情推进的咬合方式 |
| 5 | `counterexamples_and_costs` | **核心防偏栏**：必须正面回答「为何合成头部目前缺席或偏少」——点明美术/剧情产能成本、棋盘视觉同质风险、长线付费深度瓶颈或已知反例代价 |
| 6 | `min_validation_actions` & `linked_film_ids` | 不超过 3 条可落地的低成本立项前置验证动作（如买量题材图文 CTR 烟雾测试、核心合成链视觉辨识原型测试）。启用影视参考时并绑定 1–2 部 `film_id`，关闭时该数组留空 |
| 可选 | `recommended_presentation` | 在标题下另列「建议呈现」。可填呈现文案或受控呈现 `tag_id`。省略时取目标标签里的呈现词条 |
| 可选 | `research_angles` | 填写 3–5 条非空字符串，供用研预搜集资料和向本地化专家提单。每条给出现实证据的检索入口，判断留待查证。没有合适方向可留空 `[]` |

### 2.1 卡片文案与读数

用研团队用这份内部看板筛选待深挖的题材，并向本地化专家提单。`summary_line` 与 `research_angles` 直白写清已有的跨品类证据、待补的证据缺口和检索入口，证据查齐后再定案。

「合成空白」用于达到 1.2 节 `spillover_gap` 判据的方向。「画风差异」用于呈现差异。「玩法融合」用于带独立玩法循环的组合。「已有新品验证」用于有近一年新品支持的方向。
机会卡的品类徽章使用正式中文名，与矩阵列头一致。混变益智品类的徽章写「混变益智」。

| 卡片小标题 | 读取字段 |
|---|---|
| 合成适配要点 | `merge_fit_conditions` |
| 主要风险与成本 | `counterexamples_and_costs` |
| 立项前验证建议 | `min_validation_actions` |
| 近一年新品表现 | `new_release_validation` |
| 用研调研方向建议 | `research_angles`（有内容时展示） |

`summary_line` 用一句话写本卡的方向结论，例如「合成样本有 1 款采用该组合，其余品类已验证较高流水」。
新品验证文案说明新品支持或推翻了哪个方向，并链接到对应新品卡。

### 2.2 产品引用与品类核对

机会卡引用的标杆产品与新品，其 `subgenre_id` 必须与矩阵所在行的对应品类一致。不一致即报错。`full` 的 `benchmark_products` 与新品引用均须属于报告名单（`in_report: true`）且命中本卡目标标签。仅在 120 款发现池命中、报告名单全零的「仅腰部发现」观察行不得直接开立项机会卡。

- `benchmark_products` 为可选结构化字段，格式为 `[{"unified_app_id": "...", "subgenre_id": "..."}]`。
- 带该字段的卡按报告名单逐项核对产品 ID 和品类。未知 ID、品类错填或与矩阵该行不一致均报错。
- 新品沿用 `new_release_validation.linked_new_app_ids`，按同一名单查回 `subgenre_id` 后核对。
- 缺少 `benchmark_products` 的旧卡按自由文本读取，发现产品或品类冲突时提示人工复核。

### `full` 的 `opportunities.json` 结构示例

尖括号内均为待回填项。生产数据的 `merge_count` 由对应矩阵行回填为整数，`metric_refs` 使用冻结数据中的实际引用。

```json
{
  "preset": "full",
  "cards": [
    {
      "opp_id": "opp_01",
      "title": "器物工坊 › 古董修复",
      "recommended_presentation": "pastel_soft_light",
      "opportunity_type": "画风差异",
      "target_tag_ids": ["antique_restoration", "pastel_soft_light"],
      "summary_line": "合成样本有 1 款采用该组合，其余品类已验证较高流水",
      "benchmark_products": [
        {"unified_app_id": "<标杆产品 ID>", "subgenre_id": "<矩阵该行对应品类 ID>"}
      ],
      "supply_gap_metrics": {
        "merge_count": "<合成列实际款数>",
        "benchmark_summary": "对照四品类样本中同时采用该题材与画风的产品",
        "metric_refs": [
          {
            "label": "标杆产品近6月ST净收入",
            "result": "market",
            "json_pointer": "/totals/0",
            "match": {"entity_id": "<标杆产品 ID>", "metric": "revenue"},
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
      "counterexamples_and_costs": [
        "纯器物轮廓在棋盘缩略图下辨识度弱于食物与家具，需强色彩与高光区分品阶。",
        "温情治愈基调在冷启动买量 CTR 上通常弱于强冲突狗血剧情，前期获客成本需预留余量。"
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
- **`full`** 按 `opportunities.json` 的机会卡分组，每张卡配 **1–2 部**，总计 **6–8 部**。优先选取欧美高知名度剧集与电影，机会卡明确指向亚洲文化、日系治愈或东亚生活题材时可纳入高口碑日韩作品。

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

阶段产物落盘后执行收口命令。命令校验 `supply_matrix.json` 与 `opportunities.json`，开启影视参考时再校验 `film_refs.json`。通过后写入 `research/run_state.json`、`research/handoff_resume.md` 与 `research/data/packet_manifest.json`，将状态更新为 `stage3_done`。未到中间节点时跳过 `handoff_questions.md`。

```text
python -B <Skill目录>/scripts/data_pipeline.py checkpoint --out-dir <报告目录> --stage stage3_done
```

无需人工停顿，同会话可直接进入 Stage 4 编译、校验与浏览器视觉目检；单人跨会话续跑先读 `research/handoff_resume.md`。
