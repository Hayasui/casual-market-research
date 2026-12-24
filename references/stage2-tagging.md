# Stage 2：三层打标、受控词表签字与独立上下文盲检规范

`full` 模式覆盖全量 120 款标签发现池，四品类每品类 30 款；其中 120 款发现池由报告名单与顺延补足的腰部席位（`discovery_waist`）两部分构成，报告名单本身取四品类主榜前 10、下载增补位、白名单特例与近一年新品。使用 Stage 1 的 `tagging_input_bundle.json` 与本地商店截图，经 Pass 1 候选打标、Pass 1.5 词表收敛与人工批复、Pass 2 闭集定标、`remote` 子代理盲态反向证伪重测和 `tag_qc.py` 启用的门槛核验及低置信终裁，冻结为可 100% 追溯的 `research/data/tagged_corpus.json`。

所有门槛数值以 [configs/tag_blacklist.json](../configs/tag_blacklist.json) 为唯一权威来源。

`presentation_policy.enabled` 默认为 `false`。停用时每款定 1 个主题材，按证据可加 1 个融合词。呈现词退出必填槽位、主槽计数、Jaccard 和集中度核查。`qc_report.json` 的 `presentation_agreement` 为 `null`，并用 `presentation_enabled: false` 标记未启用。旧包里的呈现词仍可读入。签字页收起呈现词表与交叉表。看板收起呈现矩阵行、主题材 × 呈现组合、机会卡的建议呈现和呈现胶囊，以及产品筛选栏里的呈现按钮。改为 `true` 后，按 Stage 2 补齐呈现词，再重跑打标核验与编译。启用时，产品顶层 `zero_gameplay: true`、顶层 `visual_unit: "promo_or_portrait_only"` 或呈现标签内同值，任一成立即从呈现格的款数、收入、代表作、下钻和组合统计中剔除该产品。

---

## 一、三层打标材料与读图深度

每款入围产品在 `tagging_input_bundle.json` 中结构化提供三层材料：

| 层级 | 材料内容 | 在打标中的权重与证据规则 |
|---|---|---|
| **第一层：商店官方事实** | 游戏名、副标题、完整英文商店描述、发行商、ST 生效首发日、商店发行日、地区属性（`cn_ios_only`）、ST Game IQ 参考字段 | 英文商店描述为**主题材主依据**，用于判定业态循环与核心对象，商店截图与玩家评论用于核验。无需仅凭单张截图推断业态循环。ST Game IQ 标 `[reference_only]` 仅作对照，盲态重测时物理剥离 |
| **第二层：视觉呈现（必看实图）** | `research/media/screenshots/<id>_01..05.<ext>`（已落盘最多 5 张商店截图）与买量封面 URL | 每款用 `Read` 按 1–5 顺序全扫每张已落盘截图，逐张核验 `image_kind`，先剔除封面、剧情拼贴、人物立绘与功能弹窗，再按品类首选顺位锁定判定单元。呈现启用时按配置冻结的 9 条受控词定标，商店截图用于核验 `presentation`，买量封面仅作辅证。 |
| **第三层：玩家原声与买量辅证** | ST 近 60–90 天过滤后评论（20–30 条，剔除 <10 词水评与纯崩溃反馈，兼顾高低星，保留评论 `id` 与日期）+ 境外高曝光前 3–5 条买量 `slogan` | 玩家评论为**真实剧情/玩法体感强依据**；买量 `slogan` 一律标 **`marketing_only: true`（仅辅证，绝不能单独支撑任何终稿 Tag）** |

### 1.1 三层题材框架与对外称谓

| 层级 | 字段 | 记录和展示规则 |
|---|---|---|
| 第一层：一级题材 | `parent_domain` | 取自 `primary_domains` 的 11 类内容题材域，用于分组，与四个玩法品类分开。 |
| 第二层：二级题材 | `theme_primary` | 业态空间轨 `venue_loop` 的对外全称是「有明确的经营建设或养成要素的游戏」。对象操作轨 `object_operation` 的对外全称是「有明确的重复操作对象、无功能性经营建设循环的游戏」。两轨按产品级 P6 四档外围循环判据分流，采用第三节各自的命名结构。 |
| 第三层：具体包装 | `venue_skin` | 产品级必填非受控字段，用 2–8 字平实场所词或物件词。允许同类场所复用。盲测输入剥离此字段，一致率不计具体包装。 |

一级题材和二级题材合计占一个主题材槽。仅对象操作轨另配「场景标签」，由 Stage 3 产出 `scene_tags.json`，用于表 2.1b 与跨品类衍生机会卡。Stage 2 词表与产品槽位均只记录定标字段，不收场景标签。表 2.1b 注明「场景标签为 AI 发散成果，仅供参考」。

**呈现判定单元**。全扫后按下表锁定最早出现的合格截图。同一张截图若同时包含两种区域，仍须分别标出棋盘和主场景的位置。

| `visual_unit` | 判定对象与顺位 |
|---|---|
| `board_and_scene_pair` | 合成与三消首选。棋盘和主场景都要有实机证据，可取同图内的两处区域或分取两张图。 |
| `gameplay_board` | 混变益智首选。取核心玩法棋盘或实际操作区。合成与三消缺主场景时降为此单元。 |
| `main_scene` | 模拟经营首选。取主要经营场景。合成与三消缺棋盘时降为此单元。 |
| `promo_or_portrait_only` | 补证后仍无实机核心图，只见宣传图、立绘、过场插画或卖点拼贴，或图源缺失。 |

- 合成与三消全扫仍缺一半（只剩单边截图）时，在 `research/data/gap_register.json` 记 `L3`。「单边截图最高 `medium`」仅在呈现轴启用时约束呈现画风判定；呈现轴停用期间（`presentation_policy.enabled: false`），若单边实机图加商店描述已足以验证主题材与外围循环，允许标 `high`，脚本不加硬拦。同一品类缺半边的产品超过 30% 时，先联网补图并登记补图记录。未登记时，`validate-vocab` 与 `validate-tags` 均硬拦。
- 全扫后没有实机核心图，先查另一端公开商店页或实机评测补证。仍为零实机图时记 `L2`，填 `visual_unit: "promo_or_portrait_only"` 和 `confidence: "low"`。正式跨产品呈现占比的分母排除这类产品。报占比前先列判定单元分布，跨产品比较限同一判定单元。
- 呈现启用时，在 `tags_final.json` 与 `blind_retest_output.json` 的呈现标签对象，以及词表预标 `hit_evidence` 中，填写 `screenshot_index`（与来源对应的正整数或正整数数组）、`visual_unit`、`primary_visual_region`。偏离首选时，另填 `visual_unit_fallback_reason`，写明全扫情况、缺少的画面与实际采用的单元。`screenshots_reviewed` 列出已阅截图。完全无图时把缺图记入缺口，截图序号和来源按实际材料登记。

### P6 逐图分类与呈现主证

Pass 1、Pass 2 与盲测的逐图记录须覆盖 `roster.screenshot_files` 中该款的全部落盘截图，按清单从 1 起依次记录正整数 `screenshot_index` 与 `image_kind`，禁止跳号或重复。
图源、图类与采用的判定单元分开记录。一张图含棋盘和主场景时，只记一个图类，分别记录两处观察区域。

| `image_kind` | 判别依据 | 呈现主证 |
|---|---|---|
| `raw_gameplay` | 直接截取的实际游戏画面，核心操作区或主场景可辨 | 使用截图中的实机区域 |
| `framed_gameplay` | 带宣传边框、标题或卖点框，但能辨认框内实机画面 | 只使用可定位的实机区域 |
| `promo_only` | 封面、立绘、过场插画、卖点拼贴等，缺少可辨认的实机区域 | 禁止作为呈现主证 |

- `image_kind` 取值使用 `visual_unit_policy.image_kind_enum`。买量或商店是取图渠道，不能据此代填图类。
- 选双区域判定单元时，两处主证都须来自合格实机区域。仅有棋盘或主场景时，按顺位降级并登记缺少的一半。
- 先记录宣传图的图类，再从呈现主证候选中剔除。补证后仍无合格实机图时执行 `L2`，相关截图仍留在逐图记录里。
- 两个校验命令读取冻结名单 `--roster` 与 Pass 1 记录 `--pass1`，按名单逐款核对全扫记录。只列已选主证的序号，不能充当全扫记录。
- `validate-vocab` 与 `validate-tags` 均可用 `--gaps` 指定 `gap_register.json`，缺省时自动探测 `--roster` 的同目录。登记文件存在时，两条命令均校验字段。缺半边比例按同品类冻结名单核算，同一产品只计一次。全扫后比例超过 30% 的品类，每款缺半边产品都须有有效 `L3` 补图记录，少一款即阻断。
- 每条登记的 `gap_id` 与 `status` 须为非空字符串，`impact_level` 须为 `L1`、`L2` 或 `L3`。无论缺半边比例多少，只要填了 `supplement_source` 或 `supplement_result`，就逐项校验去首尾空白后至少 4 字且不含占位词的字符串。要计入 `L3` 补图覆盖，须填写非空字符串 `unified_app_id` 及上述两项实值，记录实际补查来源和结果。其余说明列留空时由 Stage 4 按登记实值回退展示，可选描述列禁用「同上／如上／同前／见上」等占位词。补到实机图后重做受影响产品的判定单元并同步证据索引。

**逐图记录与判定单元核对**

| 核对对象 | 记录方式 |
|---|---|
| 已落盘截图 | `screenshots_reviewed` 按实际阅读顺序列出相对路径 |
| 每张截图的图类 | 产品对象的 `screenshot_review` 逐张记录 `screenshot_index` 和 `image_kind`。序号用实际正整数，补图后与当前截图清单对齐 |
| 同图两处实机区域 | 逐图记录只列一次，呈现证据分别定位到棋盘和主场景 |
| 两张图组成判定单元 | 两张都进入逐图记录，呈现证据的序号与观察区域逐一对应 |
| 只有宣传图或找不到图 | 分别记录实际读过的图或缺失情况，按 `L2` 登记补查与降级 |

逐图核对从冻结名单开始。取该款所有已落盘截图，依次核对序号、路径与图类，再检查主证是否能回到同一款的合格实机区域。
已落盘但不参与定标的图也要留在全扫记录。补图前后的证据若有更换，缺口审计须能追溯到本轮采用的截图。

**条件联网补证**。查公开商店页、Fandom 或实机评测并记录来源 URL，限下列情形。
1. 英文商店描述缺失或不足 80 词。
2. 买量 `slogan` 出现强狗血、复仇或求生剧情，商店描述和评论均未提及剧情。
3. 全扫已落盘截图后仍无法判断画风或玩法融合，或触发上述缺图补证。

### `remote` 子代理读图核验与证据链条款

- **首次与换版探针**。首次在本工作区运行或宿主换版本时，用 `isolation: "remote"` 子代理通过 `Read` 核验 1 张当前工作区内的本地实图（要求复述图中可核对细节以确认读图通道可用），无需每次盲测前重复抽检。
- **日常盲测证据链**。日常盲测在同一独立上下文中全扫已落盘截图并按品类首选顺位锁定判定单元；呈现轴默认停用，启用时再通过逐款必填 `screenshot_index`、`visual_unit`、`primary_visual_region` 与对应四项可见特征（人物与物体比例、可见材质与光影、色彩饱和度、空间立体感）的 `evidence_quote` 守住读图证据链。
- **通道失效硬停**。若 `remote` 子代理读图通道失效或无法读取工作区实图，直接硬停并在 `research/data/gap_register.json` 登记 `L1` 缺口，不做手工双会话拼接。

---

## 二、Pass 1：候选打标（每款 5–8 个）

- **分批节奏**。`full` 模式的 120 款发现池按四品类分派 `isolation: "remote"` 子代理并行处理，每批 5–6 款同品类产品。每款按 1 到 5 顺序全扫已落盘截图，先剔除封面、剧情拼贴、人物立绘与功能弹窗，再按品类首选顺位锁定判定单元。
- **呈现候选（启用时）**。按人物与物体比例、可见材质与光影、色彩饱和度、空间立体感四项描述实图，再归入 `configs/tag_blacklist.json` 的 `presentation_policy.frozen_vocab` 冻结的 9 条受控呈现词，禁止自造呈现词或从画面反推渲染技术。未实证核实技术时，呈现词名和 ID 禁用 2D/3D。呈现定义禁含题材对象词。
- **融合候选**。除合成棋盘与常规赚币开区域、交单自动装修、三选一换皮外，须有玩家能独立作出的可玩决策或独立副玩法循环。缺此类实证时留空。
  - Township 等跨品类副循环产品维持 Sensor Tower 主类。模拟经营产品仍归 `simulation`，不转归 `match_3`。商店描述、截图或评论证实有独立可玩的三消关卡推进副循环时，在 `fusion_secondary` 优先采用规范英文 ID `independent_match3_loop`。缺实证则如实留空。
- **禁泛词前置意识**：禁止输出品类/平台/空洞形容词（完整黑名单见 `configs/tag_blacklist.json`），必须写玩家与编辑能直接想象画面的具象词。
- **落盘文件**：合并写入 `research/data/pass1_free_tags.json`。

### 提示词模板 A：Pass 1 候选打标（可直接复制给本批会话或 `remote` 子代理）

```text
你是资深休闲游戏内容编辑。下面为你提供 <N> 款游戏的材料包（位于 <报告目录>/research/data/tagging_input_bundle.json 中的指定产品列表）以及它们各自的本地商店截图路径。

执行步骤：
1. 对每款产品，阅读英文商店描述和过滤后玩家评论，用 Read 按 1 到 5 顺序全扫已落盘截图，先剔除封面、剧情拼贴、人物立绘与功能弹窗，再按品类首选顺位锁定判定单元。逐张按第一节填 image_kind，记录截图序号与观察区域，降级时记录原因。promo_only 不得作为呈现主证。
2. 用玩家与编辑的具象语言，为每款产品提出 5–8 个候选 Tag，按已启用主轴标注 `axis`（呈现轴默认停用，启用时再填 `presentation`），另记叙事强度和按强度联动的母题：
   - theme_primary（主题材：以英文商店描述定业态，截图与评论作核验。二级题材按双轨结构命名：产品级外围循环属功能性进度门槛或真实经营模拟（有功能性经营建设循环）时用业态空间轨「具体空间或商业对象 + 经营/建设/管理/翻修/营造/养成」，如「餐饮门店经营」「酒店度假村经营」「城镇地标建设」「宅邸庄园翻修」。无外围循环或只有纯外观装修 Meta（无功能性经营建设循环）的混变益智、纯棋盘消除、交通疏导与波次讨伐用对象操作轨「核心对象类别 + 的 + 核心消解或操作方式」，如「彩色方块的滑移消解」「糖果甜点的棋盘消除」「车场载具的疏导整备」。严禁从定义摘字缩写，禁用裸玩法词。）
   - presentation（启用时填写呈现形式：按人物与物体比例、可见材质与光影、色彩饱和度、空间立体感四项可见特征，从配置冻结的 9 条中选用词名并绑定商店截图。禁止反推渲染技术。未经实证核实，标签名和 ID 禁用 2D/3D。定义禁含题材对象词。）
   - fusion_secondary（除合成棋盘与常规赚币开区域、交单自动装修、三选一换皮外，须有独立可玩决策或副玩法循环。缺实证时留空。Township 等含跨品类副循环的产品保留 Sensor Tower 主类。商店描述、截图或评论证实独立可玩的三消关卡推进副循环时，优先使用规范英文 ID independent_match3_loop。主品类为三消的产品默认不得挂 independent_match3_loop，主品类为合成的产品默认不得挂 independent_merge_loop（同品类主副玩法重复禁令见第三节融合命名）。严禁在本槽使用剧情、抉择、故事、悬疑等叙事词。）
   - narrative_intensity（必填，按第四节判为重剧情、轻剧情或无剧情）
   - narrative_motif（叙事类型：可选，按配置中的受控枚举从家族八卦、豪门遗产、复仇翻身、失踪悬案、灾后求生中选一个，不占主槽，无剧情留空）
3. 严禁使用品类、平台或空泛形容词（如二合、三消、混变、模拟经营、休闲、益智、有趣、解压、现代题材、剧情向）。
4. 每个候选词必须附带：
   - evidence_type：store_desc | store_screenshot | st_review | web_wiki_review | ad_creative
   - evidence_source_id：对应材料包中的 source_id（截图写本地截图 source_id）
   - evidence_quote：≤40 词的原文摘录或截图画面客观描述
    - marketing_only：仅来自 ad_creative 时为 true，其余为 false
    - 呈现启用时，presentation 另填 screenshot_index、visual_unit、primary_visual_region、visual_unit_fallback_reason（命中首选时可为 null）。
5. 命名 2–14 字、硬顶 16 字。严格按如下 JSON 数组结构写入 <输出文件路径>，不输出多余解释：
[
  {
    "unified_app_id": "...",
    "app_name": "...",
    "subgenre_id": "...",
    "screenshots_reviewed": ["<已阅相对路径1>", "<已阅相对路径2>", "<已阅相对路径3>"],
    "screenshot_review": [
      {"screenshot_index": 1, "image_kind": "raw_gameplay"},
      {"screenshot_index": 2, "image_kind": "framed_gameplay"},
      {"screenshot_index": 3, "image_kind": "promo_only"}
    ],
    "narrative_intensity": "轻剧情",
    "narrative_motif": null,
    "free_tags": [
      {
        "axis": "theme_primary",
        "label_zh": "餐饮门店经营",
        "label_en": "Restaurant Operations",
        "evidence_type": "store_desc",
        "evidence_source_id": "...",
        "evidence_quote": "≤40 words quote or factual visual observation",
        "marketing_only": false
      },
      {
        "axis": "presentation",
        "label_zh": "圆润亮彩立体",
        "label_en": "Rounded Bright Volume",
        "evidence_type": "store_screenshot",
        "evidence_source_id": "...",
        "evidence_quote": "≤40 words quote or factual visual observation",
        "marketing_only": false,
        "screenshot_index": [1, 2],
        "visual_unit": "board_and_scene_pair",
        "primary_visual_region": "第 1 张下半部棋盘，第 2 张中央主场景",
        "visual_unit_fallback_reason": null
      }
    ]
  }
]
```

注：`presentation` 对象及其 `screenshot_index`、`visual_unit`、`primary_visual_region`、`visual_unit_fallback_reason` 字段仅启用时填写，默认省略。

---

## 三、Pass 1.5：词表收敛与人工签字（全流程唯一中间节点）

### 两段闸门

脚本闸门先验真阻断。冻结名单、Pass 1 记录和词表草稿齐备后，先用 `validate-vocab` 核验，再用 `render-signoff` 生成签字页与摘要。
两个命令均退出 0，且告警原文完整、词表草稿、冻结名单与 Pass 1 记录的哈希齐备时，才可送签。
脚本错误在送签前修正。三份输入中任一改动，均须用更新后的输入重新验真并渲染。

人工闸门只拍业务裁决，例如合并或拆分词条、修订纳入与排除边界、裁定告警词是否保留。
两段之间不设自由聊天环节。禁止把手抄的脚本数字作为裁决依据。

| `tag_vocab.json` 顶层字段 | 写入者 | 内容 |
|---|---|---|
| `script_gate_receipt` | 脚本 | 验真回执，含脚本版本、命令退出码和输入哈希 |
| `signoff_note` | 签字人 | 人工裁决说明，记录决定及所依据的签字页条目 |

脚本回执与本轮送签输入对应。签字人以页内锚点指向词条、告警或样例，人工说明不能充作脚本回执。
收到人工文字批复后，若批复仅要求微调词名、纳入／排除例边界、集中度／归零说明或归属名单，按批复修订草稿并重跑 `validate-vocab` 与 `render-signoff` 均退出 `0`、写入最新 `script_gate_receipt` 及顶层 `approved_by`、`approved_date`、`signoff_note` 落盘 `tag_vocab.json` 后，**直接推进至 Pass 2 闭集定标，不得再次停下发第二轮 `handoff_questions.md`**（仅当 Pass 2 发现必选槽缺词需新增词条时才重回签字节点）。

1. **冻结名单与收敛规则**。
   - 按 Stage 1 的 `product_roster.json` 冻结入围名单，再按同一名单汇总 `pass1_free_tags.json` 和预标结果。`in_report` 区分报告名单（`true`）与仅发现池腰部（`false`，`role: "discovery_waist"`）。`full` 模式的冻结名单为全量 120 款发现池，允许词条在报告名单中的命中数为 0。每轴各词条的 `hit_app_ids` 互斥，主题材覆盖冻结名单的 100%。呈现启用时也须覆盖全名单。融合命中为冻结名单的子集，单款最多命中 1 个融合词。
   - 合并同义与近义表达。颗粒相近但所指不同的词，要写清纳入与排除边界。
   - 剔除只出现 1 次且可归入上位具体词的过窄词。`validate-vocab` 按冻结名单核验 `emerging`。`pilot` 的 `emerging: true` 须为单例，该款在名单内标为新品，且 ST 生效首发日落在本轮滚动新品窗内，含起止日。扩至 `full` 后累计命中 ≥ 2 款时改回 `false`。无名单时不得签正式绿灯。命中数由脚本按 `hit_app_ids` 派生，与 `emerging` 分列。
   - 只在 120 款标签发现池出现且在报告名单零命中的标签，须在发现池命中至少 2 款才可收进签字词表并进入矩阵观察行。发现池只命中 1 款时，唯有该款属于近 12 个月已核验新品（`emerging: true`）才可单列，否则合并进上位具体词。观察行的报告名单格标 `—`，注「仅腰部发现」，业态空间轨（`venue_loop`）锁定「需求存疑（样本待观察）」，对象操作轨（`object_operation`）维持「仅作衍生参考」。观察行不直接开机会卡。
   - `full` 模式主题材单命中的三条例外与边界。其余单命中默认阻断，严禁按单款设定生造专属复合词，须归并进上位具体词或基准词。
     1. **已核验新品**（`emerging: true`）：全发现池唯一命中必须为 `is_new_release: true` 且 `effective_launch_date` 落入 `new_release_window`（含起止日），`pilot` 须为单例，`full` 累计命中达 2 款时撤掉 `emerging`（改回 `false`）；
     2. **异质噪声隔离**（`noise_isolation: true`）：须附非空 `noise_isolation_reason`，仅限 `full` 模式下 `theme_primary` 报告名单（`in_report: true`）混入的无经营循环异质孤例，全表上限 2 条，不可与 `emerging: true` 叠加，且与基准词存量单例路径互斥；发现池腰部（`in_report: false`）样本禁止使用 `noise_isolation: true` 噪声隔离例外。腰部存量单命中须归并，唯有近 12 个月已核验新品可走 `emerging: true` 路径；
     3. **基准词存量单例受控保留**（`seed_singleton_policy`）：仅适用于 `full` 模式的 `theme_primary`。当词条属于 `configs/tag_blacklist.json` 的 `seed_singleton_policy.allowed_seed_tag_ids` 与 `seed_theme_catalog`、词名（`label_zh`）、一级题材（`parent_domain`）及非空定义与目录一致、具针对唯一命中的有效非买量 `include_examples` 原证，且全发现池唯一命中为冻结名册布尔真 `in_report: true` 的非新品存量产品（未标 `noise_isolation`）时，`validate-vocab` 发出 `seed_singleton_retained` 结构化告警进签字页待人工确认，终裁 `finalize` 复验同一条件；仅命中腰部存量（`in_report: false`）的存量单例仍保持阻断。
   - 词表规模为 `pilot` **12–20 词**、`full` **30–55 词**。v0.2.1 的主题材与融合轴在 120 款发现池上从 Pass 1 全量重跑并收敛，v0.2.0 未签字草稿停用。呈现启用时直接复用配置冻结的 9 条词。
   - 所有主轴受控词的 `tag_id` 统一采用小写蛇形英文 ID（`^[a-z][a-z0-9_]{1,39}$`，对应 `tag_format.tag_id_language: "english"`），禁用拼音。每条还须填写 `label_zh`（命名 2–14 字、硬顶 16 字）、`label_en`、`axis`、`definition`、`include_examples`、`exclude_examples` 和 `hit_app_ids`（去重的统一 ID，主轴词条至少 1 个有效 ID）。`validate-vocab` 在签字前即强检每个 `theme_primary` 词条的 `naming_track`，取字符串 `"venue_loop"` 或 `"object_operation"`。`seed_theme_catalog` 成员缺省时按同 ID 的目录轨道回填。显式填写无效枚举、与目录不符的轨道或非字符串值均会阻断。主题材另填 `parent_domain`，取 `primary_domains` 的 ID。历史遗留一级 ID 通过 `legacy_domain_id_map` 兼容映射，新产出词表必须使用现行的 11 个 `primary_domains` ID（美食餐饮 `food_dining`、装修改造 `home_renovation`、商业经营 `hotel_business`、农牧乡村 `farm_countryside`、时尚文娱 `fashion_styling`、城镇与地标 `town_community`、悬疑探案 `mystery_crime`、奇幻冒险 `fantasy_realm`、动物 `animals`、工业与交通 `industry_transport`、器物工坊 `craft_workshop`）。`full_only` 一级题材只在全量使用，一级题材只作分组。
   - **基准二级词库优先归并**。收敛时先对照 `configs/tag_blacklist.json` 的 `seed_theme_catalog`（34 条实证基准二级题材），优先归入匹配的基准词并沿用其受控 `tag_id`、`parent_domain` 与标准双轨定义。唯有池内出现基准词未覆盖的独立对象或业态，且满足池内命中至少 2 款或近 12 个月已核验新品（`emerging: true`）门槛时，方可增设新二级词。收敛送签前须逐品类复核主榜前 5 名产品的预标落点，防头部代表作漏归或同系列王室/城建跨一级分家。
   - **疑难样本定向联网核实窄口**。Pass 1.5 关闭全局漫游式自由搜索，仅对副标题易误导的跨品类重包装产品（如副标题含 `Cafe Makeover` 的咖啡馆翻新产品）及拟单列孤例产品开启定向核实，单轮上限 10 次，只查另一端公开商店页或官方 Wiki 玩法介绍，URL 须记入 `tagging_input_bundle.json` 的 `sources`。
   - **主题材双轨结构命名**。按产品级 P6 四档外围循环判据分流，不以「有无外围场景」的口语描述判轨。**业态空间轨**（`naming_track: "venue_loop"`）允许在主题材词名中使用「经营」「建设」「管理」等业态动词，词名为「具体空间或商业对象 + 经营/建设/管理/翻修/营造/养成」，如「餐饮门店经营」「酒店度假村经营」「城镇地标建设」「宅邸庄园翻修」。仅凭地理或身份修饰词硬拆的纯场景词退回，如「家族酒店」「海岛农场」「河畔农庄」。
      - **对象操作轨**（`naming_track: "object_operation"`）用于无功能性经营建设循环的混合变形益智、纯棋盘消除、交通疏导与波次讨伐，词名为「核心对象类别 + 的 + 核心消解或操作方式」，如「彩色方块的滑移消解」「立体日用杂物的归类配对」「糖果甜点的棋盘消除」「车场载具的疏导整备」。严禁在定义中虚构配方解锁、园区巡游或日常照料等不存在的业态循环。
      - **P6 四档外围循环判据（全文件唯一口径）**。每款产品在 `tags_final.json` 顶层必填 `outer_loop_tier`（四档枚举）与非空 `outer_loop_evidence`，`validate-tags` 与 `finalize` 均校验；缺字段、证据为空或取值不在枚举内时退 `2`。判据以英文商店描述、实机截图与评论可核实的产品级系统机制为准：

        | `outer_loop_tier` | 档位 | 判据 | 轨道归属 | 是否计入经营建设 |
        |---|---|---|---|---|
        | `none` | 无外围循环 | 可玩内容只包含核心重复操作循环本身 | 对象操作轨 `object_operation` | 否 |
        | `cosmetic_meta` | 纯外观装修 Meta | 外围只有改造、换装、装饰、收集展示等纯外观内容，不改变资源流与局内规则；收集养成同样不计 | 对象操作轨 `object_operation` | 否 |
        | `functional_progression` | 功能性进度门槛 | 外围升级构成功能性进度门槛，需要多轨资源并决定区域、生成器、等级或体力的解锁与回流 | 业态空间轨 `venue_loop` | 是 |
        | `tycoon_sim` | 真实经营模拟 | 外围为真实经营模拟循环，含持续产出、资源管理、设施建造或人员雇佣等经营决策 | 业态空间轨 `venue_loop` | 是 |

      - **纯外观装修与收集养成不算经营建设；功能性进度门槛及以上算经营建设。** 装饰性房间、换装与收集图鉴本身不构成业态循环，不得据此把产品判入 `venue_loop`，也不得凭包装词判轨。
      - **双轨冲突优先级**：先由产品级 `outer_loop_tier` 判据定轨，再按该轨命名结构定词。档位所属轨道与 `theme_primary.naming_track` 冲突（如 `functional_progression`／`tycoon_sim` 却选了对象操作轨词，或 `none`／`cosmetic_meta` 却选了业态空间轨词）时，以档位判据为准改写词条选择；确需维持原词的，必须在产品顶层填写非空 `track_conflict_adjudication` 显式裁决，缺裁决退 `2`。题材场所包装 `venue_skin` 独立成维，不参与档位判定。
      - 二级题材描述多款产品可共享的对象、场景或业态，归属写在 `parent_domain`，词名无需重抄一级题材。同一一级题材并存对象词与业态词时，在 `exclude_examples` 写出有无点单、出餐或扩店循环等可核查边界。英文商店描述用于判定业态，截图与评论用于核验。禁用玩法词（裸玩法词不进题材轴，按 `banned_generic_terms` 拦截）。独立可玩副循环按融合轴判定。
   - **一级题材归类边界（含动物一级题材与相邻一级题材的归类边界）**。`primary_domains` 共 11 个一级题材，其中 `fantasy_realm`（奇幻冒险）、`industry_transport`（工业与交通）、`craft_workshop`（器物工坊）标有 `full_only: true` 仅在全量模式启用，其余 8 个（美食餐饮、装修改造、商业经营、农牧乡村、时尚文娱、城镇与地标、悬疑探案、动物 `animals`）在 `pilot` 与 `full` 均可用。
      - **动物（`animals`）**承接动物家园照护、水族箱收集造景、萌宠棋子消除闯关与野外幻兽捕捉养成。农牧乡村（`farm_countryside`）以农田耕牧与花艺花坊为主；美食餐饮（`food_dining`）以餐饮点单出餐与纯糖果棋盘消除为主；奇幻冒险（`fantasy_realm`）以魔法秘境修复与防线小队怪物讨伐为主。动物是唯一核心对象和主要交互目标时归入动物。
      - **装修改造（`home_renovation`）**专收住宅庄园室内翻修与私家庭院修复，三选一换家具归宅邸庄园翻修，不得与融合轴的装修副循环混为一谈；王室宫廷城堡归城镇与地标（`town_community`）而非奇幻冒险；酒店、超市、百货等商业门店归商业经营（`hotel_business`）。
      - **悬疑探案（`mystery_crime`）**承接罪案现场搜证突围与灵异奇事追索调查。二级词名禁用叙事轴保留词「悬疑」「秘闻」（按 `axis_forbidden_terms.theme_primary` 拦截），统一改用「罪案现场」「灵异奇事」等具象案场或调查对象。
      - **工业与交通（`industry_transport`）**承接矿山矿脉钻探采掘与车场载具疏导整备；器物工坊（`craft_workshop`）只收无经营循环的桌面棋盘微观操作物件与针织手作。边界存疑时在 `exclude_examples` 中写明核心循环的分界。
      - Stage 1 模拟经营仍排除 ST `Breeding`。
   - **呈现启用时固定使用 9 条冻结词**。直接采用 `configs/tag_blacklist.json` 的 `presentation_policy.frozen_vocab`（`axis_frozen: true`）。禁止自行增删或改名，`validate-vocab` 允许 `pilot` 等小池仅收录有命中的子集。

      | 英文 `tag_id` | `label_zh` | `label_en` | `definition` |
      |---|---|---|---|
      | `dark_neon` | 暗调霓虹 | Dark Neon | 暗色背景配霓虹与荧光线条，高对比发光边缘。 |
      | `isometric_bright_miniature` | 等距亮彩微缩 | Isometric Bright Miniature | 等距俯视的微缩场景，建筑与地块呈模型感，整体明亮高彩。 |
      | `pastel_soft_light` | 粉彩柔光 | Pastel Soft Light | 低饱和粉彩色、柔光与细描人物，整体轻盈柔和。 |
      | `glossy_jelly_volume` | 高光胶亮立体 | Glossy Jelly Volume | 表面呈明显胶质高光与反光，糖果与果冻质感突出，边缘圆滑。 |
      | `western_storybook` | 欧美绘本卡通 | Western Storybook Cartoon | 平涂为主、轮廓清晰、色彩柔和，呈绘本插画质感。 |
      | `flat_bright_icon` | 平涂亮彩图标 | Flat Bright Icon | 近乎无光影的平涂色块与图标化造型，画面简洁硬边。 |
      | `pixel_block` | 像素块面 | Pixel Block | 画面由像素方块与硬边网格构成，色彩块面化。 |
      | `detailed_material_volume` | 细材质立体 | Detailed Material Volume | 材质细节丰富，金属、布料、木纹与毛发可辨，光影较接近真实。 |
      | `rounded_bright_volume` | 圆润亮彩立体 | Rounded Bright Volume | 人物与物件比例圆润夸张，可见柔和体积明暗与中等高光，色彩高饱和。 |

      `legacy_id_map_v020` 仅用于对照 v0.2.0 历史草稿中的拼音键，v0.2.1 新产出禁用拼音 ID。未经实证核实，呈现词名和 ID 禁用 2D/3D，呈现定义禁含题材词。呈现词的 `include_examples.evidence_quote` 只客观描述人物物体比例、材质光影、饱和度与空间立体感，避免带入餐厅、农场、庄园、酒店、小镇、房间等 `axis_forbidden_terms.presentation` 题材词以免触发跨轴拦截。

      `glossy_jelly_volume` 的定义含「糖果与果冻质感突出」。主题材短词避免使用恰好两字的「糖果」或「果冻」，以免触发跨轴词校验冲突。

   - **融合命名**。词名写「对象 + 独立循环」，选能体现排除边界的循环用词。
     - 同一对象既有自动推进也有独立可玩决策时，用词名指明命中的独立循环。纳入例写玩家能做的操作，排除例写看似相同却没有该循环的情况。
     - Township 等模拟经营产品不因三消副循环变更 Sensor Tower 主类。符合第二节实证要求时，把同义候选词统一并入 `independent_match3_loop`。证据不能证明独立循环时，融合槽留空。
     - 词名即使看起来像独立玩法，实证仍须说明玩家的决策与循环。
   - 融合无合格词条时可归零。`full` 模式下融合轴为 0 词时，必须提供非空对象数组 `fusion_zero_audit`（不再接受纯字符串 `fusion_disposition`）；每条须填写非空字符串 `unified_app_id`，去首尾空白后全表唯一。传入 `--roster` 时，ID 须在名册内。未传时，ID 须至少 4 字、不含空白且不是占位 ID。每条还须填写不少于 6 字、不含占位词（「同上／如上／同前／见上」）且跨候选产品差异化的具体排除 `reason`（可附候选玩法、来源与反证定位），严禁跨候选粘贴重复模板理由。
   - **同品类主副玩法重复禁令**（`fusion_same_genre_rules`）。主品类为 `match_3` 的产品默认不得在 `fusion_secondary` 挂 `independent_match3_loop`，主品类为 `merge` 的产品默认不得在 `fusion_secondary` 挂 `independent_merge_loop`；确有独立可玩副循环实证时，须同时附非空 `independent_loop_evidence`（独立副循环实证）与显式终裁标记 `explicit_adjudication` 方可放行。`validate-vocab`（传入 `--roster` 时）按词条命中名单的主品类核对，`validate-tags` 按每款产品核对，违者退 `2`。主副玩法同玩法重复一律按通用规则拦截，不对任何具体产品作最终归属裁定。
   - **集中度**。主题材与融合按 40%／60% 核验。呈现轴停用时跳过，启用时执行同一阈值。单个标签占比按该词去重命中数除以该轴可计入的去重命中产品数计算。
      - 命中至少 5 款或该轴分母至少 10 款时，启动下表的集中度核验，门槛分别为 `min_hits = 5` 和 `min_axis_denominator = 10`。
     - 呈现轴按第一节处理零实机图产品。融合轴仅在有合格实证时记命中，整轴无命中时不计算占比。
     - 比较门槛用未四舍五入的占比，展示值由脚本派生。
     - 分母资格先于命中计数判定。不能计入正式呈现分布的产品也不进入该项集中度的分子。

     | 样本与占比条件 | 签字前要求 |
     |---|---|
     | 命中数与轴分母都未达门槛（命中少于 5 款且分母少于 10 款） | 报小分母提示，不要求不可再分说明 |
     | 达到计数门槛，且占比不超过 40% | 无需集中度说明 |
      | 达到计数门槛，且占比超 40%、不超过 60% | 附两层不可再分表并逐款说明，呈现轴冻结时按下文填写 `frozen_axis_note` |
      | 达到计数门槛且占比超 60% | 无论呈现轴是否冻结均不豁免，无人工 `concentration_waiver` 时脚本硬拦，已有人工豁免时仍须按轴填写集中度说明 |

     表注：门槛指命中至少 5 款或该轴分母至少 10 款，二者满足其一即可。

      呈现轴启用且冻结（`axis_frozen: true`）时，占比超 40% 且不超过 60% 的词条照常记告警并展示在签字页，免写逐款两层不可再分表，在词条填写非空 `frozen_axis_note`，注明冻结依据与本轮占比。禁用「同上／如上／同前／见上」等占位词，缺少有效说明时脚本硬拦。解冻（`axis_frozen: false`）后自动恢复两层表。

      达到计数门槛且占比超 60% 时，冻结状态不构成豁免，无人工 `concentration_waiver` 时脚本硬拦。出现硬拦时先修订草稿，或附上已有且适用于本轮词条的人工豁免，再重新验真。

   - **两层不可再分表**。主题材、融合及解冻的呈现轴中，每个触发说明的词条都在 `irreducibility_note` 下给出分组论证表和逐款明细。分组用于解释可行的拆分方式及其边界，逐款明细用于复核每个命中是否支持论证。

     | 层级 | 一行对应 | 每行所需依据 |
     |---|---|---|
     | 分组论证表 | 一个已经核查的候选分组 | 分组判据、所涉产品 ID、比较过的实证、不能按该判据再分的原因 |
     | 逐款明细 | 一款命中产品 | `unified_app_id`、对应分组、来源与证据定位、该款不能再分的具体原因 |

     - 呈现词的逐款明细带判定单元、截图序号和观察区域。主题材、融合词引用能判定对象、场景或玩法循环的原证。
     - 所有逐款明细 ID 的并集必须等于本词 `hit_app_ids`，每个 ID 能在冻结名单中找到。
     - 逐款行写本款的实证与理由，禁用「同上／如上／同前／见上」等占位词。共用判断写进分组表，逐款行仍须能独立核对。

   - **纳入例与排除例**。两类例子都要能说明定义的适用边界，名单 ID 用 `unified_app_id`。
     - `include_examples` 每条对象除 `unified_app_id` 外，必填非空 `evidence_source_id` 与真实差异化的 `evidence_quote`（对应产品描述摘录或实机画面特征），该 ID 必须属于本词 `hit_app_ids`。严禁跨 3 个及以上主题材词条重复套用同一句模板套话（如「以该业态循环为核心玩法」），否则 `validate-vocab` 直接阻断。例中依据要能在对应产品材料中查到。呈现词的 `include_examples.evidence_quote` 只客观描述人物物体比例、材质光影、饱和度与空间立体感，避免带入餐厅、农场、庄园、酒店、小镇、房间等 `axis_forbidden_terms.presentation` 题材词以免触发跨轴拦截。
     - `exclude_examples` 如带名单 ID，该 ID 不得属于本词 `hit_app_ids`。排除理由写出与纳入判据冲突的原证。
     - 合并、拆分或调整命中时，同步更新例子、逐款明细和 `hit_app_ids`。一个例子引用的 ID 必须与所写依据来自同一产品。

    - **次选排除与词表反例的反模板规则**（`exclusion_quality_policy`）。比对文本先去除空白、标点与大小写差异并剔除商品名（去商品名归一化），归一化后长度达到 `min_template_length`（24 字）的文本按模板计数。
      - 词表反例侧：`exclude_examples` 整池中同一归一化模板被词表其他词条复用的次数上限 `max_cross_tag_reuse` 为 1 次，整池 `exclude_examples` 中同一模板词条占比上限 `max_near_template_concentration` 为 0.5；排除说明相对既有模板的差异化长度不应低于 `min_diff_chars`（6 字）。跨词复用或集中度超过上限时 `validate-vocab` 直接退 `2`。
      - 次选排除侧：每款 `excluded_near_tags` 每条须具名被排除的候选词（写出其 `tag_id` 或中文名，且不得是本款终稿自身的 `tag_id`）；整池 `excluded_near_tags` 按同一归一化模板计数，模板复用集中度超过 0.5 时 `validate-tags` 退 `2`。Pass 1 的主题材候选若属另一轨（跨轨候选），终稿 `excluded_near_tags` 须逐条回应（写出该候选词的 `tag_id` 或中文名），未回应退 `2`。反模板规则按通用文本判，不点名任何具体产品。

2. **脚本预检与先验后渲**。落盘 `research/data/tag_vocab_draft.json` 后运行以下预检。

   ```text
   python -B <Skill目录>/scripts/tag_qc.py validate-vocab \
     --vocab <报告目录>/research/data/tag_vocab_draft.json \
     --preset <pilot|full> \
     --roster <报告目录>/research/data/product_roster.json \
     --pass1 <报告目录>/research/data/pass1_free_tags.json \
     [--gaps <报告目录>/research/data/gap_register.json]
   ```

   - 预检按名单逐款核对按 1–5 全扫的截图记录、词表命中、证据及缺半边的补图记录。 `full` 模式必须传入含产品记录的非空 `--roster`，即使名册全为报告名单也按 `full` 门槛校验。
   - `validate-vocab` 通过后，按剔除顶层 `script_gate_receipt` 字段后的确定性内容计算草稿的回执哈希，将回执写入 `tag_vocab_draft.json`。退出码为 0 后才执行 `render-signoff`，使用本轮回执、最终草稿、冻结名单和 Pass 1 记录。
   - `render-signoff` 是签字文件的唯一渲染来源。将 `--summary-md` 指向 `research/data/tag_vocab_draft.md`，即可与报告根目录的 `tag_vocab_signoff.html` 同趟生成。两份使用同一组输入和脚本读数。

   ```text
   python -B <Skill目录>/scripts/tag_qc.py render-signoff --vocab ... --roster ... --pass1 ... --preset <pilot|full> --output <报告目录>/tag_vocab_signoff.html [--prev-vocab ...] [--summary-md ...]
   ```

   #### 签字页五区

   正常送签使用单页静态 HTML，按以下顺序把拍板决策放在证据明细之前。零 `<script>`、零 `<form>`、零 `localStorage`。翻阅、定位词条及核对告警均可离线完成。
   回执写入草稿后，对最终 `tag_vocab_draft.json`、冻结名单与 Pass 1 记录三份文件取哈希并嵌入 HTML，Markdown 摘要显示同一组哈希。三份文件中任一改动，均须重跑 `validate-vocab` 和 `render-signoff`。

   `full` 模式下，签字页同时列出 120 款标签发现池与报告名单的双分母，顶栏与启用轴总览并列展示发现池和报告名单（`in_report: true`）各自的分母、命中数与占比，并标示「仅发现池命中、报告名单零命中」的词条。报告名单的分母取 `product_roster.json` 的 `stats.report_products`，发现池分母取 `stats.total_products`，签字页与总览同取这一口径。各轴总览表并列两组分母：「命中数」「全池覆盖率」（命中数 ÷ 发现池分母）、「轴内构成占比」（命中数 ÷ 该轴命中数，分母见各轴表题），以及「报告名单命中」「报告名单占比」（报告名单命中 ÷ 报告名单分母）；全池覆盖率与轴内构成占比分母不同，不得混用。总览表首位保留 `tag_id` 列供机检对齐，布尔值显示为「是／否」，判定单元用全中文标签，空集中度表给出说明文字。

   | 顺序 | 区域 | 脚本渲染内容 |
   |---|---|---|
   | 1 | 顶栏 | 本轮范围、脚本绿灯回执入口，以及融合轴允许部分产品留空的覆盖率提示 |
   | 2 | 3–5 张拍板决策卡 | 每张写清发生了什么、为何需人工拍板、默认与备选方案，以及可直接回复的一句话 |
   | 3 | 轮次 diff | 用 `--prev-vocab` 传入 `prev_vocab_draft.json`，按 `tag_id` 对照新增、删除、改名、边界与命中变化 |
   | 4 | 分布矩阵与词表总览 | 决策卡和可选的轮次 diff 之后，展示与看板同构的「二级题材 × 品类热力矩阵」，二级题材按一级题材分组。呈现启用时加「主题材 × 呈现交叉表」。交叉表是二维静态矩阵：行按一级题材分组列出全部二级主题材，列按冻结顺序列出本轮词表收录的受控呈现词（`full` 列齐 9 条，`pilot` 列本轮命中子集；存在 `L2` 零实机图产品时另附「零实机图（L2）」列以闭合行合计），不再截断前 20 组竖表；矩阵说明句注明中间节点展示的是词表告警与腰部观察状态，七档市场供给状态在签字后由 Stage 3 核算。词典表紧随其后，按启用的轴列出词条、定义、纳入例、排除例及发现池和报告名单各自的命中数与占比，供逐词核查 |
   | 5 | 5 款样例 | 展示预标结果与证据定位，优先覆盖易混边界、实机降级和本轮变更 |

   首轮没有 `--prev-vocab` 时省略轮次 diff 区块，只在顶栏以灰字注明「首轮无前稿」。
   页尾用一个折叠的 `<details>` 附录，依次展示带处置列的告警表、`#concentration` 集中度区（展示各启用轴的集中度说明。呈现轴启用且冻结时，展示它的 `frozen_axis_note`「冻结轴集中度说明」表）、判定单元与 `L3` 表、`fusion_zero_audit`。判定单元与 `L3` 表按品类列四种 `visual_unit` 的产品数，标出 `L3` 缺半边、`L2` 零实机图与补图结果。

   **跨轨边界通用摘要**。页尾附录的「跨轨词条边界摘要」按当前草稿动态汇总，不硬编码任何具体产品名或归词结论：命中产品的 Pass 1 主题材候选同时覆盖两轨（两轨候选并存），或对象操作轨词条的命中产品具体包装命中经营场所词（对象轨含场所张力，张力信号仅在输入携带 `venue_skin` 时计入），即列为边界复核词条；表列「标签 ID（tag_id）」「短词」「所属轨道」「命中数」「边界信号」，没有此类词条时写明空态说明。

   **词表总览与告警表**

   - 词表总览显示 `tag_id`、一级题材、中文短词、轴向、一句话定义、纳入例、排除例、预计命中数及 `emerging`。
   - 主题材的一级题材显示 `parent_domain` 对应中文名，其余轴留空。涉及集中度时显示轴分母、小分母提示，以及两层说明或 `frozen_axis_note` 的入口。
   - 告警表同一行保留 `tag_id` 与告警原文，附中文说明，处置列写处理动作或待定取舍并指向证据。告警列表为空时照载脚本的空结果，告警表仍占固定位置。
   - 告警里的数值、词条 ID 与门槛读数从本轮脚本输出带入。

   **判定单元表与样例**

   - 判定单元表能追到涉及的名单 ID 和补图记录，方便核对缺半边是否集中在同一品类。
   - 样例列出产品名、主题材、启用的呈现、融合、叙事强度、叙事类型、判定单元、截图序号与核心依据摘要。
   - 主题材先显示一级题材，再显示二级题材。空槽说明留空原因，缺截图序号时说明查过的图源。
   - 枚举值后禁加「（待复核）」「（待补证）」等括号注记，待核情况写进依据或缺口记录。
   - 签字人对照截图序号抽核五个样例。若样例降为单边，核对判定单元是否与画面相符，再试读新增词、告警词及易混词。

   **送签读数的来源**

   | 读数 | 本轮来源 |
   |---|---|
   | 词条命中、轴分母与占比 | 冻结名单、去重命中与脚本计算结果 |
   | 缺半边、零实机图与补图 | Pass 1 逐图记录、判定单元与缺口审计 |
   | 告警与脚本退出码 | 本轮脚本闸门的原始回执 |
   | 词条及命中变化 | 本轮词表草稿与 `prev_vocab_draft.json` 的差异 |

   **拍板问题**

   - 决策卡标明编号并附证据锚点。若问题涉及合并或拆分，选项应能落实到词条及命中名单。呈现轴启用且冻结时，决策卡只提示集中度观察或占比超 60% 所需的人工 `concentration_waiver`，不要求拆分呈现词。
   - 每个锚点定位到对应的词条、告警、判定单元或样例。决策卡只用静态内容展示，批复走第 3 条的文字回复。

3. **送签前收口与纯文本兜底**。两条脚本命令均为 0、签字文件与回执齐备后，送签前运行阶段收口。状态推进至 `stage2_draft_ready`，落盘 `run_state.json`、`handoff_resume.md`、`packet_manifest.json` 三件套。

   ```text
   python -B <Skill目录>/scripts/data_pipeline.py checkpoint --out-dir <报告目录> --stage stage2_draft_ready
   ```

   - 正常送签交付静态 HTML。宿主不能直接打开静态 HTML 时，使用 `render-signoff` 的 Markdown 摘要作纯文本兜底，照搬脚本渲染稿。
   - 仅纯文本兜底沿用固定顺序：先给词表总览、告警表和判定单元表，再列 5 款样例，最后列拍板问题。禁止手写任何数字。
   - 将待拍板事项按 `SKILL.md` 第二节写入 `research/data/handoff_questions.md` 的「## 待人工拍板事项」。
   - 对话只发短裁决清单（编号、问题、选项、锚点）与下载指针，请用户直接打字批复。

4. **签字落盘**。收到人工文字批复后，若批复仅要求微调词名、纳入／排除例边界、集中度／归零说明或归属名单，按意见修订草稿并重跑 `validate-vocab` 与 `render-signoff` 均退出 `0`，将最新 `script_gate_receipt` 及顶层 `approved_by`、`approved_date`、`signoff_note` 一并写入 `research/data/tag_vocab.json` 落盘后，**直接推进至 Pass 2 闭集定标，不得再次停下发第二轮 `handoff_questions.md`**。
   - `approved_by`、`approved_date`、`signoff_note` 写入顶层，随脚本写入的顶层 `script_gate_receipt` 一起保存。签字字段不作为独立对话块发送。
   - 唯有 Pass 2 必选槽缺词需新增词条、或送签后上游数据依据发生变化时，才回到脚本闸门重新验真并提请批复。

---

## 四、Pass 2：闭集定标

- **槽位硬规则**：
  - `theme_primary`：必选 **1 个**；
  - `presentation`：启用时必选 **1 个**，按第一节绑定实机证据或记录零实机图的降级情况。
  - `fusion_secondary`：选填 **0–1 个**，须通过第二节的独立可玩决策或副玩法循环判据。
  - 停用时主槽总数为 **1–2 个**，启用时为 **2–3 个**。所有 `tag_id` 必须来自签字版 `tag_vocab.json` 且轴向匹配。`full` 覆盖全量 120 款标签发现池。`narrative_intensity` 和 `narrative_motif` 单独记录，按下节联动。
- **产品级必填非受控字段「具体包装」（`venue_skin`）**：每款产品在顶层必填字符串字段 `"venue_skin"`（页面显示名**「具体包装」**，不带「三级」前缀），去首尾空白后须为 **2–8 字**平实日常的场景加场所或物件名词（如 `"小镇海滨餐厅"`、`"环球美食餐厅"`、`"甜品烘焙店"`、`"古风茶楼"`、`"社区药房"`），严禁写入 `"帝国"`、`"复仇"`、`"梦幻"`、`"治愈"`、`"史诗"`、`"传奇"`、`"保卫战"`、`"狂潮"`、`"盛宴"`、`"终极"`、`"爆款"`、`"神作"` 等 `venue_skin_policy.forbidden_hyperbole_terms` 买量浮夸词或剧情词（若遇含禁词的机构或题材名须改写为中性场所词，如将「帝国历史博物馆」改写为「历史博物馆」）。同类场所可以复用包装词，`venue_skin` 单独记录。
- **具体包装的定位证据（`venue_skin_evidence`）**：每款产品在顶层必填对象字段 `venue_skin_evidence`，含 `evidence_type`、`evidence_source_id`、`evidence_quote` 与 `marketing_only`。`evidence_type` 限非买量类型（`store_desc`、`store_screenshot`、`st_review`、`web_wiki_review`），`marketing_only` 不得为 `true`，买量素材（`ad_creative`）不得作为包装定位证据；`evidence_source_id` 须命中材料包 `bundle.sources`；`evidence_quote` 须为非空、非占位词的原证摘录。`validate-tags` 与 `finalize` 缺项、缺来源或使用买量证据时退 `2`。
- **对象轨的包装张力告警与复核（`venue_skin_tension`）**：对象操作轨产品（`theme_primary.naming_track` 为 `object_operation`，或 `outer_loop_tier` 属 `none`／`cosmetic_meta`）的 `venue_skin` 命中 `venue_skin_policy.object_track_tension_keywords` 所列经营场所词时，`validate-tags` 与 `finalize` 输出 `venue_skin_tension` 结构化告警，不硬拦、不退 `2`。主会话须逐条复核该款有无功能性经营建设循环，并在终裁记录中写明维持或修正后的包装词；包装词是产品级题材场所包装，不因命中经营场所词自动改判轨道。该告警自动进入盲测风险附加抽样池；告警码 `venue_skin_tension` 写入盲测包或 `qc_report.json` 的 `risk_sample_summary` 时，为满足盲包禁字段哨兵，统一记作 `pack_tension`（不落配置字段名）。
- **实机证据硬门禁**：每个终稿 Tag 至少绑定 1 条 `marketing_only: false` 的依据；若某产品仅靠买量文案显示某特征而实机与评论均无支撑，**严禁贴该 Tag**。

### P7 排除对象与叙事证据

- 逐款核对 `excluded_near_tags` 与终稿 `tags`。排除项不得含该款终稿自身的任何 `tag_id`，即便理由只针对该词的某种解释。
- 排除理由要能指出最接近的词在本款缺少的条件。换词后同步更新排除项，避免把新定稿的词留在旧排除记录里。
- `narrative_evidence` 写角色、事件、任务或对话如何推进。无剧情的核实记录写查过的内容及可观察到的情节缺口。
- `narrative_evidence` 不得复制呈现截图的描述。同一截图既出现景物又出现可核实的叙事内容时，分别定位呈现区域与叙事区域，各写对应观察。

### 4.1 轻剧情判据与证据阶梯

| `narrative_intensity` | 判断依据 | `narrative_motif` 联动 |
|---|---|---|
| 重剧情 | 持续的角色目标、冲突和故事推进贯穿主要进程，章节、任务或解锁与主线推进相连。 | 必填一个受控母题。 |
| 轻剧情 | 可核实的角色或事件在部分任务、章节、对话中推进。主要玩法循环可独立开展。 | 有明确证据时可填一个受控母题，否则填 `null`。 |
| 无剧情 | 核实实机体验或公开材料后，仅见题材背景、角色装饰或功能提示，未见可追踪的情节推进。 | 必须填 `null`。 |

母题显示名为「叙事类型」，取 `configs/tag_blacklist.json` 的 `narrative_motif.controlled_enum`。强度和母题都不占主槽。

- 一级来源为 `store_screenshot`、`st_review`、`web_wiki_review`。二级来源为 `store_desc`。三级买量材料仅作辅证，禁止单独用于定标，也不得写入 `narrative_evidence`。
- 轻剧情和重剧情的终稿至少有 2 条独立非买量证据，且至少 1 条来自一级来源。证据按 `evidence_type` 与 `evidence_source_id` 的组合去重。无剧情至少有 1 条非买量核实记录，交代查过的内容。
- 轻剧情或重剧情证据不足时，Pass 2 可暂记 `confidence: "low"`，在终裁前补证。终裁仍缺一级非买量叙事原证时，降为「无剧情」并将 `narrative_motif` 写为 `null`。每条叙事证据需在材料包 `sources` 中找到对应来源。

轻剧情示例（来源 ID 按实际材料包填写）：

```json
{
  "narrative_intensity": "轻剧情",
  "narrative_motif": null,
  "narrative_evidence": [
    {
      "evidence_type": "store_screenshot",
      "evidence_source_id": "shot_example_01",
      "evidence_quote": "完成订单后弹出两名角色商量餐厅重开的短对话。",
      "marketing_only": false
    },
    {
      "evidence_type": "store_desc",
      "evidence_source_id": "meta_desc_example",
      "evidence_quote": "Unlock short conversations as you restore rooms. Keep serving orders between events.",
      "marketing_only": false
    }
  ]
}
```

### 提示词模板 B：Pass 2 闭集定标（可复制）

```text
请严格依据已签字的受控词表 <报告目录>/research/data/tag_vocab.json，为下列 <N> 款产品完成闭集定标。

硬约束：
1. 每款选 1 个 `theme_primary`，按证据可加 1 个 `fusion_secondary`。呈现启用时再选 1 个 `presentation`。`tag_id` 须取自词表，`slot` 须和词条 `axis` 一致。主题材以英文商店描述判定业态与核心对象，商店截图与评论作核验。
2. 按 1 到 5 顺序全扫已落盘截图，逐张记录 screenshot_index 与 image_kind。promo_only 不得作为呈现主证。先剔除封面、剧情拼贴、人物立绘与功能弹窗，再按品类首选顺位锁定判定单元。呈现启用时，presentation 按人物与物体比例、可见材质与光影、色彩饱和度、空间立体感定标，从签字词表所收的冻结 9 条呈现词中选用英文 ID，并绑定已阅截图。呈现轴启用时，单边截图（缺半边）仅在呈现画风判定上最高 medium；呈现轴停用期间，单边实机图加商店描述足以验证主题材与外围循环时允许标 high，不加脚本硬拦。判为 promo_or_portrait_only 时，产品 confidence 必填 "low"。fusion_secondary 按第二节核实独立可玩决策或副玩法循环，严禁填剧情、抉择、故事、悬疑等叙事词。按 4.1 填写 narrative_intensity、narrative_motif 和 narrative_evidence。
3. 严禁任何 Tag 仅依赖 marketing_only=true 的买量文案；每个 Tag 至少 1 条非买量实证（store_desc / store_screenshot / st_review / web_wiki_review）。
4. 每款必须填写 excluded_near_tags（至少 1 条，说明为何排除最接近的次选词。不得含终稿自身 tag_id）、confidence（high | medium | low；材料不足或两词难分时如实标 low）与顶层必填字符串 venue_skin（页面显示名「具体包装」，不带「三级」前缀）：去首尾空白后为 2–8 字平实日常的场景加场所或物件名词（如「小镇海滨餐厅」「甜品烘焙店」「古风茶楼」「社区药房」），严禁写入「帝国」「复仇」「梦幻」「治愈」「史诗」「传奇」「保卫战」「狂潮」「盛宴」「终极」「爆款」「神作」等买量浮夸词或剧情词（含禁词的机构名须改写为中性场所词如「历史博物馆」）。同类场所可以复用包装词。每款还须填写顶层 outer_loop_tier（none | cosmetic_meta | functional_progression | tycoon_sim）、非空 outer_loop_evidence，以及与具体包装配套的顶层 venue_skin_evidence 对象（evidence_type 限非买量类型、evidence_source_id 取自材料包 sources、evidence_quote 非空非占位、marketing_only 为 false）；示例 JSON 为省行未逐款展开，产出时必须逐款补齐。narrative_evidence 不得复制呈现截图描述。
5. 若签字词表缺少正确用词，在 vocab_gap 记下缺词的轴、候选词与证据，并标 confidence: "low"。严禁硬塞错词。必选槽缺词时，回到同一个词表签字环节，补齐并取得词表增补批复后再重跑该产品。待审记录不得进入终稿校验。
6. 呈现轴默认停用，停用时省略下例中 `slot: "presentation"` 对象，仅填 `theme_primary` 与有实证时的 `fusion_secondary`。严格按以下 JSON 结构写入 <输出文件路径>：
{
  "products": [
    {
      "unified_app_id": "...",
      "app_name": "...",
      "subgenre_id": "...",
      "venue_skin": "小镇海滨餐厅",
      "screenshots_reviewed": ["<已阅相对路径1>", "<已阅相对路径2>"],
      "screenshot_review": [
        {"screenshot_index": 1, "image_kind": "raw_gameplay"},
        {"screenshot_index": 2, "image_kind": "framed_gameplay"}
      ],
      "narrative_intensity": "无剧情",
      "narrative_motif": null,
      "narrative_evidence": [
        {
          "evidence_type": "st_review",
          "evidence_source_id": "st_review_...",
          "evidence_quote": "I just complete orders and there are no story scenes between levels.",
          "marketing_only": false
        }
      ],
      "vocab_gap": [],
      "tags": [
        {
          "slot": "theme_primary",
          "tag_id": "restaurant_operations",
          "label_zh": "餐饮门店经营",
          "evidence_type": "store_desc",
          "evidence_source_id": "meta_desc_...",
          "evidence_quote": "Serve coffee, sandwiches, and seafood to rebuild your family restaurant.",
          "marketing_only": false
        },
        {
          "slot": "presentation",
          "tag_id": "rounded_bright_volume",
          "label_zh": "圆润亮彩立体",
          "evidence_type": "store_screenshot",
          "evidence_source_id": "shot_...",
          "evidence_quote": "棋盘物件比例夸张，主场景可见高饱和配色、柔和阴影和前后遮挡。",
          "marketing_only": false,
          "screenshot_index": [1, 2],
          "visual_unit": "board_and_scene_pair",
          "primary_visual_region": "第 1 张下半部棋盘，第 2 张中央主场景",
          "visual_unit_fallback_reason": null
        }
      ],
      "confidence": "high",
      "excluded_near_tags": ["mansion_renovation: 翻修对象为海滨餐厅而非封闭老宅"],
      "web_verified": false
    }
  ]
}
```

合并全部批次落盘 `research/data/tags_final.json` 后，先跑格式与证据门禁校验：
```text
python -B <Skill目录>/scripts/tag_qc.py validate-tags \
  --vocab <报告目录>/research/data/tag_vocab.json \
  --tags <报告目录>/research/data/tags_final.json \
  --roster <报告目录>/research/data/product_roster.json \
  --pass1 <报告目录>/research/data/pass1_free_tags.json \
  --bundle <报告目录>/research/data/tagging_input_bundle.json \
  --preset <pilot|full> \
  [--gaps <报告目录>/research/data/gap_register.json]
```

`validate-tags` 按冻结名单依次核对 Pass 1、Pass 2 在 1–5 范围内的全部已落盘截图，再核对闭集主证。
按第一节校验已有的 `research/data/gap_register.json`。同品类缺半边超 30% 时，补齐该品类每款缺半边产品的有效 `L3` 补图记录后再跑。

---

## 五、独立上下文盲态反向证伪重测与 `tag_qc.py` 门槛（默认两项，呈现启用时三项）

禁止模型覆盖。只有可核验的 `harness_model_record` 才能支撑模型名披露或跨模型验证；缺记录时严禁写模型名或宣称跨模型验证，统一使用固定披露话术：`独立上下文盲态重测（未指定跨模型覆盖，运行环境不暴露子代理模型标识，不等于跨模型交叉验证）`。首次在本工作区运行或宿主换版本后，按第一节用当前工作区实图重验一次 `remote` 读图通道。

1. **生成脱敏盲测输入包**（自动分层抽样并物理剥离 Pass 1、Pass 2 答案、`venue_skin` 与 ST Game IQ 字段）：
   ```text
   python -B <Skill目录>/scripts/tag_qc.py sample \
     --bundle <报告目录>/research/data/tagging_input_bundle.json \
     --tags <报告目录>/research/data/tags_final.json \
     --roster <报告目录>/research/data/product_roster.json \
     --preset <pilot|full> \
     --output <报告目录>/research/data/blind_retest_input.json
   ```
   - `pilot` 抽 5 款（1 款头部强剧情、2 款易混或脏标签、2 款新品或低置信）。`full` 在合成、三消、混变益智和模拟经营四个品类中分别抽样，每类从 `in_report: true` 的报告名单抽 3 款，从 `in_report: false` 的榜外池抽 1 款，共 16 款。报告名单优先覆盖头部、易混或低置信、新品或下载增补样本。两池各自补足配额，任一池不足时退出。相同输入和 `--seed` 复跑时，产品 ID 的顺序一致。在 16 款常规基线之外，`sample` 还从四类去重风险样本中按确定性优先级追加 0–4 款风险附加抽样，总样本 16–20 款（总上限 20 款）：Pass 1 跨轨候选未选入、合成落对象轨、带融合槽或同品类融合冲突、`venue_skin_tension` 包装张力（盲包与汇总内记 `pack_tension`）。输出 `base_sample_ids`、`risk_additional_ids` 与 `risk_sample_reasons`；后者按 `unified_app_id` 记录命中的风险信号，已落入基线 16 款的风险样本同样记录。
   - 抽样输出的 `blind_retest_input` 对象包含整数 `round` 和三个按文件原始字节计算的 SHA-256：`bundle_sha256`、`tags_sha256`、`roster_sha256`。首次抽样为第 1 轮。同一路径重跑时，先按旧轮次原样保存为 `<stem>_r<旧轮次>.json`（如 `blind_retest_input_r1.json`），再写下一轮。
2. **拉起 `isolation: "remote"` 全新子代理**（严禁 `worktree`）。首次在本工作区或宿主换版本时先按第一节完成工作区实图读图核验；若读图通道失效直接硬停并登记 `L1` 缺口。日常盲测只用 `tag_vocab.json`、`blind_retest_input.json` 及抽样产品的本地商店截图，在同一独立上下文中按 1 到 5 顺序全扫已落盘截图，先剔除封面、剧情拼贴、人物立绘与功能弹窗，再按品类首选顺位锁定判定单元。盲测独立选图，禁止读取主判序号、`pass1_free_tags.json` 或 `tags_final.json`。
   - 每张已阅截图都按第一节登记 `image_kind`。分类由盲测子代理按实图独立完成，`promo_only` 不得作为呈现主证。
   - 若正向证据分布在同一张图的两处区域，分别注明位置。若实机证据不足，按第一节记录采用的降级单元与原因。

### 提示词模板 C：独立上下文盲态反向证伪重测（直接发给 `remote` 子代理）

```text
你是独立复核编辑，正在执行盲态一致性重测。禁止模型覆盖；无 harness_model_record 时严禁写模型名或宣称跨模型验证，统一使用固定披露话术：独立上下文盲态重测（未指定跨模型覆盖，运行环境不暴露子代理模型标识，不等于跨模型交叉验证）。首次在本工作区或宿主换版本时须按第一节重验一次 remote 读图通道。只读取以下两份文件及对应产品的本地商店截图，主判截图序号与其他历史打标文件均禁止读取。
- 受控词表：<报告目录>/research/data/tag_vocab.json
- 盲测原料包：<报告目录>/research/data/blind_retest_input.json

对盲测原料包中的每款产品，严格采用「先证伪排除、后锁定定标」顺序：
1. 以英文商店描述判定主题材的业态与核心对象，用商店截图与评论样本核验。用 Read 独立按 1 到 5 顺序全扫已落盘截图，逐张记录 screenshot_index 与 image_kind。promo_only 不得作为呈现主证。先剔除封面、剧情拼贴、人物立绘与功能弹窗，再按品类首选顺位锁定判定单元。呈现启用时，presentation 按人物与物体比例、可见材质与光影、色彩饱和度、空间立体感四项可见特征定标，只从签字词表所收的冻结 9 条呈现词中选用英文 ID，并独立写入 screenshot_index、visual_unit、primary_visual_region 与对应 evidence_quote。判为 promo_or_portrait_only 时，产品 confidence 必填 "low"。若读图通道失效无法读取工作区实图，直接硬停并在返回中说明，不做猜测。
2. 先列出 2 个在词表中最容易混淆、但必须排除的近义词，并为每个排除词写出 1 句基于原文或画面的反证。
3. 再从剩余受控词中选 1 个 `theme_primary`。有独立玩法实证时可加 1 个 `fusion_secondary`，呈现启用时再选 1 个 `presentation`。每词附非买量证据。融合须有独立可玩决策或副玩法循环，禁用剧情、抉择、故事、悬疑等叙事词。按第四节独立复核叙事强度、母题与证据。缺一级非买量叙事原证时，记「无剧情」并把 narrative_motif 写为 null。盲测回包无需填写 venue_skin（该字段免计入盲测一致率与 Jaccard 分母）。
4. 将结果按如下 JSON 结构写入 <报告目录>/research/data/blind_retest_output.json。将抽样输入的 blind_retest_input 对象原样带入回包。呈现轴默认停用时省略 `slot: "presentation"` 对象。
{
  "protocol": "blind_falsification_first_remote_retest",
  "protocol_disclosure": "独立上下文盲态重测（未指定跨模型覆盖，运行环境不暴露子代理模型标识，不等于跨模型交叉验证）",
  "blind_retest_input": {
    "round": 1,
    "bundle_sha256": "<原值>",
    "tags_sha256": "<原值>",
    "roster_sha256": "<原值>"
  },
  "products": [
    {
      "unified_app_id": "...",
      "app_name": "...",
      "narrative_intensity": "轻剧情",
      "narrative_motif": null,
      "confidence": "medium",
      "screenshots_reviewed": ["<已阅相对路径1>", "<已阅相对路径2>", "<已阅相对路径3>"],
      "screenshot_review": [
        {"screenshot_index": 1, "image_kind": "promo_only"},
        {"screenshot_index": 2, "image_kind": "raw_gameplay"},
        {"screenshot_index": 3, "image_kind": "promo_only"}
      ],
      "falsified_exclusions": [
        {"tag_id": "...", "counter_evidence": "..."},
        {"tag_id": "...", "counter_evidence": "..."}
      ],
      "tags": [
        {"slot": "theme_primary", "tag_id": "<主题材 ID>", "evidence_type": "store_desc", "evidence_quote": "..."},
        {
          "slot": "presentation",
          "tag_id": "<呈现 ID>",
          "evidence_type": "store_screenshot",
          "evidence_quote": "棋盘图中的物件比例夸张，配色饱和，物体遮挡与柔和阴影可见。",
          "screenshot_index": 2,
          "visual_unit": "gameplay_board",
          "primary_visual_region": "第 2 张下半部的棋盘操作区",
          "visual_unit_fallback_reason": "合成样本已全扫所有落盘截图，仅有实机棋盘，缺主场景。"
        }
      ]
    }
  ]
}
```

3. **核算门槛（默认两项，呈现启用时三项）**：
   ```text
   python -B <Skill目录>/scripts/tag_qc.py evaluate \
     --tags <报告目录>/research/data/tags_final.json \
     --bundle <报告目录>/research/data/tagging_input_bundle.json \
     --roster <报告目录>/research/data/product_roster.json \
     --blind <报告目录>/research/data/blind_retest_output.json \
     --preset <pilot|full> \
     --output <报告目录>/research/data/qc_report.json
   ```
   - 主题材一致率 `theme_primary_agreement >= 80%`（`pilot` 至少 4/5；`full` 按实际评估款数换算，常规基线 16 款时至少 13/16，追加风险样本后同按 80% 达标线核算）。
   - 启用呈现轴时，呈现一致率 `presentation_agreement >= 80%`（`pilot` 至少 4/5，`full` 至少 13/16）。
   - 主槽标签平均 Jaccard 重叠率 ≥ 75%。逐款按 `|A ∩ B| / |A ∪ B|` 核算，再求样本平均。A、B 分别为两轮的主槽标签集合，叙事维和停用的呈现槽均从集合中排除。
   - 按启用的轴披露一致率与 `colliding_pairs_by_axis`。两轮都有判定单元时，核算 `visual_unit_agreement`。`evaluate` 自动校验 `blind_retest_output.json` 的 `protocol_disclosure`，达标后将报告写入 `qc_report.json`。`evaluate` 另报 `fusion_non_empty_count`（主判与盲测至少一方非空的融合样本数）、`fusion_non_empty_agreement`（非空融合一致占比，非空数为 0 时为 `null`）与 `risk_sample_summary`（风险信号汇总、被评估的风险样本与原因）；`finalize` 将其写入 `tagged_corpus.json` 的 `qc_summary`，附录二披露非空融合一致率，不与整轴融合一致率混用。
   - `evaluate` 用当前文件字节核对盲测回包中的抽样快照。省略 `--bundle` 或 `--roster` 时，在 `--tags` 同目录读取上面列出的同名文件。快照缺字段或哈希不符时退出 2，并保留已有报告。评估报告顶层的 `round` 独立计数，首次评估通过时为 1。同一路径再次评估通过时，先原样保存 `<stem>_r<旧轮次>.json`（如 `qc_report_r1.json`），再写下一轮。
   - 阈值不达标时，本次报告写入 `<stem>_failed.json`，已通过的 `qc_report.json` 与归档保持原样。根据失败报告定位冲突集中的词条对，修订 `tag_vocab.json` 的 `exclude_examples`。仅对受影响词条关联的产品重跑 Pass 2，再重跑盲测，直至达标。
4. **运行内终裁**。
   - 主会话读取当前档位的 `adjudication_owner`，在 `research/data/adjudications.json` 逐条记录 `unified_app_id`、`reason_type`、`resolves`、结论与证据。新写的裁决必须同时带 `reason_type` 和 `resolves`。历史裁决若两字段均缺，仍按产品统一 ID 核对覆盖。默认 `main_session` 由主会话在本次运行内终裁。仅在本次已明确取得人工裁决时记人工来源。严禁生成 `adjudications_pending.json`。
   - `reason_type: "blind_disagreement"` 的 `resolves` 填 `qc_report.json` 中该款为 `false` 的比较字段，例如 `theme_match`、`presentation_match`、`fusion_match`、`narrative_intensity_match`、`narrative_match` 或 `visual_unit_match`。每个产品和分歧字段的组合恰好裁一次，并覆盖所有分歧。主槽从 `final_tags` 采纳对应槽位，也可在 `decision` 明写「维持主判」沿用该槽。叙事强度、叙事母题和判定单元分别填写 `narrative_intensity`、`narrative_motif` 和 `visual_unit`。变更叙事时一并提供 `narrative_evidence`。终裁仍缺一级非买量叙事原证时，填对应轴的 `"无剧情"` 或 `null`，并保留至少一条非买量核实记录。
   - `reason_type: "low_confidence_review"` 的 `resolves` 填 `"confidence"` 或 `null`，只适用于主判 `confidence: "low"` 的产品。每款低置信产品都须复核，终裁后标为 `adjudicated`。仅修正具体包装时，填 `reason_type: "metadata_skin_fix"`、`resolves: "venue_skin"` 及修正后的包装词。
   - `finalize` 支持叙事字段、`venue_skin`／`final_venue_skin` 覆写、自由文本 `adjudicated_by` 和布尔标记 `adjudicated_by_human`。主会话终裁填实际裁决人并置 `false`，实际人工裁决置 `true`。用 `--bundle` 校验裁决后的叙事证据。冻结前逐款复验 `venue_skin` 长度（2–8 字）与禁词、主槽标签总数（停用时 1–2 个，启用时 2–3 个）、各槽限额、槽位与词表轴一致及同款 `tag_id` 唯一。
   - `finalize` 按 `unified_app_id` 查比较记录，在 `adjudication_note` 开头写 `【主盲核对实值：主题材 主判「原词」／盲测「重测词」】`，有多个分歧轴时在同一前缀中逐轴列出。低置信复核附置信度实值，具体包装修正附主判包装。该轴无盲测值时写「无」。已有的手写前缀由脚本剥除并重建。历史裁决没有对应比较记录或分歧轴时省略前缀。
   - 终裁改标后按最终命中复验 `emerging`、`noise_isolation`、`seed_singleton_retained` 基准词存量单例条件与 `full` 非新品单命中主题材约束。含 `emerging: true` 词条时必须传 `--roster`，复验唯一命中的新品身份与首发日窗口。基准词存量单例按最终唯一命中的 `unified_app_id` 复验词表 `include_examples` 的非买量原证和该款终稿 `theme_primary` 的非买量证据，更换唯一命中产品时也执行这两项核验。
     ```text
     python -B <Skill目录>/scripts/tag_qc.py finalize \
       --vocab <报告目录>/research/data/tag_vocab.json \
       --tags <报告目录>/research/data/tags_final.json \
       --qc <报告目录>/research/data/qc_report.json \
        --adjudications <报告目录>/research/data/adjudications.json \
        --bundle <报告目录>/research/data/tagging_input_bundle.json \
        --roster <报告目录>/research/data/product_roster.json \
        --output <报告目录>/research/data/tagged_corpus.json
      ```
   - `tagged_corpus.json` 的 `qc_summary.protocol_disclosure` 沿用 `qc_report.json` 中的披露。`finalize` 通过后，调用阶段收口命令（校验 Stage 2 产物并同步落盘 `research/run_state.json`、`research/handoff_resume.md`、`research/data/packet_manifest.json` 三件套，将状态更新为 `stage2_verified`；未到中间节点时严禁生成 `handoff_questions.md`）：
     ```text
     python -B <Skill目录>/scripts/data_pipeline.py checkpoint --out-dir <报告目录> --stage stage2_verified
     ```
