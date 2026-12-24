---
name: casual-tag-market-research
description: "研究休闲游戏四品类（合成、三消、混变益智、模拟经营）市场图景与可追溯产品 Tag 供给差：用 Sensor Tower 核算全球大盘、榜单与新品，结合商店元数据与实机截图定标题材、融合与可选的呈现 Tag，输出供给差矩阵、立项机会卡与影视剧情借鉴，交付离线看板 HTML。不用于单品纯玩法竞品深挖、不用于指定 IP 改编评级、不用于文化或时代专题。"
---

# 休闲品类 Tag 市场研究与立项看板
当前版本：v0.4.1

服务休闲游戏（优先合成）立项选题。离线 HTML 看板依次展示概览、市场盘面、标签分布矩阵与立项方向、品类明细、高增新品观察、影视参考（开启时）和附录。概览一屏呈现，详细内容可展开阅读。

## 一、预设模式与配置文件

**开工直报默认值**。首段用实际日期和人话报清本次口径。默认跑合成试点，市场看最近 6 个完整自然月，新品看从一年前同日到运行当日的滚动窗口，起止日都算。低置信与盲测分歧由主会话按 `adjudication_owner` 在本次运行内终裁。用户未提出异议即开跑。若用户指定档位或日期，首段报实际采用的口径。

品类展示顺序固定为**合成、三消、混变益智、模拟经营**。合成（`merge`）等于 ST `Match Merge 2 + Match Merge 3`。

开机先读取三份配置文件（不要凭记忆改写枚举、门槛或路径）：

- 路径、读图与脱敏边界：[configs/workspace.json](configs/workspace.json)
- 四品类 ST 标签过滤、排除项、下载增补开关与 `pilot`/`full` 预设：[configs/subgenres.json](configs/subgenres.json)
- 三轴槽位（呈现轴默认停用）、叙事强度与母题、禁泛词黑名单、词表规模与盲态抽检门槛：[configs/tag_blacklist.json](configs/tag_blacklist.json)

| 预设 | 覆盖范围 | 受控词表 / 抽检 | 机会卡 / 影视 | HTML 脚本模式 | 中间节点与续跑 |
|---|---|---|---|---|---|
| `pilot`（默认首跑） | 合成（`merge`）单品类 | 12–20 词 / 抽 5 款 | 机会卡占位。影视参考默认关闭（`enable_film_refs: false`），开启后选两部作现状对照 | **严格零 `<script>`**（纯 CSS Tab + `<details>`） | 仅词表签字 1 次中间节点。签字交付单页零脚本 HTML `tag_vocab_signoff.html`，其余阶段同会话推进或按 `checkpoint` 续跑 |
| `full` | 合成、三消、混变益智、模拟经营四品类全量采用双层名单，包括 120 款标签发现池（每品类 30 款，用于打标富化与词表收敛）和报告名单（`in_report: true`，用于大盘供给、矩阵计数、产品卡、排行图与 CR10，不设腰部卡；实际款数以 `product_roster.json` 的 `stats.report_products` 为准） | 30–55 词 / 常规基线抽 16 款（每品类 4 款，其中报告名单 3 款、发现池腰部 1 款，合计报告名单 12 款、发现池 4 款），另加去重风险附加抽样最多 4 款（总上限 20 款） | 4–6 张双类机会卡（「可直接参考的题材组合」2–3 张 + 「跨品类衍生题材组合」2–3 张）。影视参考默认关闭（`enable_film_refs: false`），开启后选六到八部 | 允许白名单 ≤150 行无外链内联脚本（禁脚本仍可读） | 仅词表签字 1 次中间节点。签字交付单页零脚本 HTML `tag_vocab_signoff.html`，其余阶段同会话推进或按 `checkpoint` 续跑 |

上表的影视数量只在开启后生效。看板的 HTML 脚本模式按档位执行，词表签字页在两档均为单页静态 HTML。两档均默认停用呈现轴（`presentation_policy.enabled: false`），不按实机截图打呈现标签。

## 二、目录黑板、环境自检与阶段收口

1. **目录位置**：报告目录建在 Skill 之外，显式 `--out-dir` 优先；未指定时按 `configs/workspace.json` 的 `default_report_subdir` 与 `report_root_resolution` 推导为 `<pwd>/reports/<报告目录名>/`；脚本仍强制通过 `--out-dir` 传入绝对路径，**不向技能目录或 `readonly_paths_blacklist`（如 `/data-cfs-extra/project_data/用研市场调研助手`）写入任何文件**。
2. **开机自检与按需加载**：开工先跑 `python -B <Skill目录>/scripts/data_pipeline.py doctor --out-dir <报告目录> --write-probe`，校验环境、配置与路径边界；`doctor` 输出的 `agent_level_checks_pending` 须由主会话补跑两条只读 MCP 探针（ST 与元数据通道），首次在本工作区运行或宿主换版本时再补一次 `remote` 子代理读图核验。单人跨会话续跑时先读 `<报告目录>/research/handoff_resume.md` 与 `<报告目录>/research/run_state.json`，**只加载当前阶段对应的 1–2 份 `references/`**，不要整目录读入。
3. **子代理规则**：本工作区默认单模型通跑；并发富化或盲态重测拉起子代理时**只用 `isolation: "remote"`，严禁 `worktree`**。主会话与新拉起子代理在取数前须确认只读 MCP 探针可用再取数。
4. **阶段收口与续跑**：四个阶段末统一调用 `python -B <Skill目录>/scripts/data_pipeline.py checkpoint --out-dir <报告目录> --stage <阶段>`（`stage1_done`、`stage2_draft_ready`、`stage2_verified`、`stage3_done`、`stage4_built`、`delivered`），落盘并校验 `run_state.json`、`handoff_resume.md`、`packet_manifest.json` 三件套；取消为防上下文长度而强行换会话的手写接力仪式，单人跨会话续跑先读 `research/handoff_resume.md`。**未到中间节点时严禁生成 `handoff_questions.md`**。
5. **中间节点与提问形式**。受控词表签字是全流程唯一中间节点，仅在该节点按需将待确认事项逐段写入 `research/data/handoff_questions.md` 的「## 待人工拍板事项」，并在对话中用纯文本说明（未到中间节点时严禁生成 `handoff_questions.md`）。每段写清「现在要你做什么」「为什么要你确认」「不做或直接通过会怎样」，末尾请用户直接用中文打字回复。禁止选项卡片与「请选择 A/B/C」式提问。若卡片已经弹出，用纯文本重述问题，并说明「忽略上方卡片，直接打字回复」。用户既点卡片又发文字时，以文字为准。

6. **两段闸门**。脚本闸门先核验输入并拦截错误。按顺序执行 `validate-vocab` 和 `render-signoff`，两者退出码均为 0 且告警完整、词表草稿、冻结名单与 Pass 1 记录的哈希齐备时才放行。人工闸门只拍业务裁决。
   - 脚本写入 `script_gate_receipt`，人工裁决写入 `signoff_note`。两项均保存在 `tag_vocab.json` 顶层。
   - 收到人工文字批复后，若意见要求微调词名、边界、证据或命中名单，按意见更新草稿并重跑 `validate-vocab` 与 `render-signoff` 均退 0，将最新 `script_gate_receipt` 与顶层签字字段（`approved_by`、`approved_date`、`signoff_note`）写入 `tag_vocab.json` 落盘后，**直接进入 Pass 2 闭集定标，严禁就同一批复再次停下生成第二轮 `handoff_questions.md` 请求二次签字**（唯有 Pass 2 发现必选槽缺词需新增词条时才回到签字节点）。
   - 对话只传短裁决清单和下载指针。禁止手抄脚本数字充作裁决依据。签字页格式及纯文本兜底见 [Stage 2 第三节](references/stage2-tagging.md)。

## 三、全阶段硬红线

1. **量化唯一源与全球口径**：大盘、Top10、新品收入/下载、近似 RPD、近 3 月环比与增量全部来自 Sensor Tower MCP，并经 `research_tools.py market` 核算，正文与图表一律用 `[[metric]]` 绑定。统一采用 **ST 全球口径（`regions: []`，含中国大陆 iOS）**；纯国服产品在产品卡 `<details>` 展开层标注地区属性。第三方元数据接口只补发行日、英文商店描述、截图、买量辅证与新游线索，绝不混入 ST 数值计算。
2. **ST 接口纪律**。禁用必报类型错的 `sensortower-get-unified-app-details` 与 `sensortower-get-app-details`。主榜开启 `include_app_details=true` 直接取发行商与双端商店 ID。边缘产品的 Game IQ 标签核查使用 `sensortower-get-sub-app-details(app_id, country="US")`。新品初筛组合使用运行日滚动近一年的 `Release Date (WW)` 月枚举、`unified_app_primary_categories: ["6014"]` 与 `custom_fields_include_unified_apps: false`，再核实 ST 全球生效首发日。门槛日含当天。第三方新游榜只提供发现线索，排序池仅纳入经 ST 数据核验合格的候选。
3. **混变与正交维度纪律**：混变按 `Hybridcasual × Puzzle` 标签筛选并排除经典二合/三合/三消及传统字谜/脑筋急转弯/潜行解谜；仅对配置登记的单一标签缺口特例（`Match Factory!`）单列披露，**绝不放开整个 `Match Pair + Casual`**。混变与其余三类玩法品类（合成、三消、模拟经营）维度正交，**绝不与这三类相加求和大盘**；白名单特例、模拟经营/混变的下载增补位与仅发现池腰部（`discovery_waist`、`in_report: false`）均**不计入对应品类 CR10 的主榜 Top10 净收入合计**。

   Township 等含独立三消副循环的模拟经营产品，维持 Sensor Tower 主类，仍计入 `simulation` 大盘及原 CR10 口径，不转归 `match_3`。有实证时用 `fusion_secondary` 的规范 ID `independent_match3_loop` 标注，并在模拟经营与三消的品类页眉及相关产品卡说明统计归属。
4. **合成双子类合并与明细留痕**。收入、下载各用一次 ST 大盘查询，同时取 `Match Merge 2` 与 `Match Merge 3`。6 个完整月的两项指标均须有双子类月值。`data_pipeline.py` 按月合并为 `merge`，在 `subgenre_breakdown_audit.merge` 保留双子类月值与期间合计。收入榜用 `check-coverage` 核验合并榜的统一 ID 都能归入两个单子类榜的并集，要求 `unattributable_rows == 0`，并按 `0.5%` 容差核对末位（第 50 名）。
5. **读图与 Tag 门禁**。每款最多下载 5 张商店截图。按 1–5 顺序全扫全部已落盘商店截图，锁定受控判定单元并记录截图序号与观察区域。零实机图按 Stage 2 的 `L2` 规则处理。每款终稿锁定 **1–2 个受控 Tag**（1 主题材 + 0–1 融合），呈现启用时再加 1 个呈现词，总数为 2–3 个，禁黑名单泛词，严禁只凭买量素材（`marketing_only`）定稿。呈现启用时直接采用 `configs/tag_blacklist.json` 的 `presentation_policy.frozen_vocab` 冻结的 9 条受控呈现词，所有受控词的 `tag_id` 统一使用英文 ID，禁用拼音。呈现命名未经渲染技术实证不得含 2D/3D，定义禁含题材词。标为 `promo_only` 的截图不得作为呈现主证。融合轴允许按实证留空。

   `configs/tag_blacklist.json` 的 `presentation_policy.enabled` 默认为 `false`。停用时，呈现槽退出必填槽位和主槽计数，盲测把呈现一致率标为「未启用」。看板收起呈现矩阵行、主题材 × 呈现组合、机会卡的建议呈现和呈现胶囊，以及产品筛选栏里的呈现按钮。改为 `true` 后，按 Stage 2 补齐呈现词，再重跑打标核验与编译。启用时，产品顶层 `zero_gameplay: true`、顶层 `visual_unit: "promo_or_portrait_only"` 或呈现标签内同值，任一成立即从呈现格的款数、收入、代表作、下钻和组合统计中剔除该产品。

   集中度核查覆盖主题材与融合。呈现轴停用时跳过，启用时执行同一阈值。命中数至少 5 款，或该轴分母至少 10 款时，占比超 40% 的标签须附说明。主题材与融合附两层不可再分表，呈现轴启用且冻结时以非空 `frozen_axis_note` 代替。占比超 60% 时，脚本在没有人工 `concentration_waiver` 的情况下硬拦。两项计数都低于门槛时，报小分母提示。

   `full` 模式的词表签字页同时列出 120 款标签发现池与报告名单两个分母，报告名单的款数以 `product_roster.json` 的 `stats.report_products` 为准。只在 120 款发现池出现且在报告名单零命中的标签，须在发现池命中至少 2 款，或为近 12 个月已核验新品（`emerging: true`），才收进词表并进入矩阵观察行。

   受控词表签字是唯一中间节点。签字后进入闭集定标，再用独立 `remote` 子代理剥离历史结果与 Game IQ，按反向证伪提示词重测。禁止模型覆盖；无 `harness_model_record` 时严禁写模型名或宣称跨模型验证，统一使用固定披露话术：`独立上下文盲态重测（未指定跨模型覆盖，运行环境不暴露子代理模型标识，不等于跨模型交叉验证）`；宿主换版本或首次在本工作区运行时重验一次 `remote` 读图通道。`full` 盲测常规基线抽 16 款（每品类 4 款，其中报告名单 3 款、发现池腰部 1 款，合计报告名单 12 款、发现池 4 款），另加去重风险附加抽样最多 4 款（总上限 20 款）。`tag_qc.py` 核对主题材一致率 ≥ 80% 与主槽标签平均 Jaccard 重叠率 ≥ 75%。呈现启用时另核对呈现一致率 ≥ 80%。`full` 的主题材与启用的呈现一致率各须至少 80%（常规基线 16 款时至少 13/16，追加风险样本后按实际评估款数换算），附录按 Stage 2 披露重测通道与非空融合一致率。主会话按 `adjudication_owner` 在运行内完成终裁。
6. **`pilot` 不出立项结论**。矩阵只报供给分布，机会卡只写判据、所需数据与启用阈值。影视按高频现状标签挂接，并标「现状对照·非立项推荐」（卡片灰标用「高频现状对照·非立项推荐」）。
7. **影视红线**：`full` 按机会卡分组选片，**欧美高知名度剧影优先**（仅当机会卡明确指向亚洲文化时补日韩作品）。两档均须遵守以下格式。每部必写 **2–3 段完整剧情介绍**（禁仅摘 IMDb 短梗概），**必须报 4 位整数年份 `release_year`**，中文名加《》，英文原名用 `<i>` 斜体。具体上映日期（月/日）、演员与目标受众仍禁止。
8. **成品与来源卡脱敏**：正文、卡片、附录与 `[[sources]]` 来源卡一律只写研究定义与客观来源名（`Sensor Tower`、应用商店公开元数据、第三方投放监测素材、公开维基与影评资料），**禁止出现服务器绝对路径（`/data-cfs-extra/...`）、MCP 前缀（`mcp__xiaoqi-...`）、内部平台简称、模型运行时名以及「运营月报 / 运营口径」字样**；`raw_file` 仅留相对报告目录的路径。
9. **分层终止与禁止手写长 HTML**：ST 大盘或目标品类主榜不可得时硬终止；单品评论、个别截图或买量素材缺失时标 `data-status="missing"` 并登记附录。缺口若涉及必选槽，按 Stage 4 的 `L1` 闸门在签字前拦截。所有数据、Tag、机会与影视均落结构化 JSON，由 `compile_report.py` 生成稿源并走 `research_tools.py html/validate` 输出双版 HTML，严禁手写长 HTML。
10. **三层题材框架与对外称谓（2026-12-06 定案）**。一级题材和二级题材合计占一个主题材槽，页面按一级、二级顺序显示。

   - **第一层：一级题材**。`parent_domain` 取自 `primary_domains`，是不同于四个玩法品类的 11 类内容题材域：美食餐饮、装修改造、商业经营、农牧乡村、时尚文娱、城镇与地标、悬疑探案、奇幻冒险、动物 `animals`、工业与交通、器物工坊。动物与相邻一级题材的归类边界见 [Stage 2 第三节](references/stage2-tagging.md)。
   - **第二层：二级题材**。`theme_primary` 受控词条须声明 `naming_track`，两轨按不同结构命名：
     - `venue_loop` 业态空间轨，对外全称「有明确的经营建设或养成要素的游戏」。产品级外围循环档位 `outer_loop_tier` 属 `functional_progression`（功能性进度门槛）或 `tycoon_sim`（真实经营模拟）时归此轨，词名用「具体空间或商业对象 + 经营/建设/管理/翻修/营造/养成」。仅凭修饰词硬拆的纯场景词退回。
     - `object_operation` 对象操作轨，对外全称「有明确的重复操作对象、无功能性经营建设循环的游戏」。`outer_loop_tier` 属 `none`（无外围循环）或 `cosmetic_meta`（纯外观装修 Meta，含收集养成）时归此轨，混合变形益智、纯棋盘消除、交通疏导与波次讨伐等产品，词名用「核心对象类别 + 的 + 核心消解或操作方式」，如「彩色方块的滑移消解」「糖果甜点的棋盘消除」。严禁从定义生硬摘字缩写。
     - **P6 四档外围循环判据**（`configs/tag_blacklist.json` 的 `outer_loop_policy`，每款产品必填 `outer_loop_tier` 与非空 `outer_loop_evidence`）：
       - `none` 无外围循环：可玩内容只包含核心重复操作循环本身；
       - `cosmetic_meta` 纯外观装修 Meta：外围只有改造、换装、装饰、收集展示等纯外观内容，不改变资源流与局内规则，纯外观装修与收集养成不算经营建设，归对象轨；
       - `functional_progression` 功能性进度门槛：外围升级需多轨资源，决定区域、生成器、等级或体力的解锁与回流，算经营建设，归业态空间轨；
       - `tycoon_sim` 真实经营模拟：外围含持续产出、资源管理、设施建造或人员雇佣等经营决策，算经营建设，归业态空间轨。
       - 判据只看产品级系统机制，`venue_skin`（具体包装、题材场所包装）独立成维，不参与档位判定，也不从包装词反推轨道。双轨冲突优先级：先以 `outer_loop_tier` 判据定轨，`theme_primary.naming_track` 与档位所属轨道冲突时须填写非空 `track_conflict_adjudication` 显式裁决，缺裁决脚本退 `2`（详见 Stage 2）。
     - 仅对象操作轨另配「**场景标签**」。Stage 3 写入 `scene_tags.json`，供表 2.1b 和跨品类衍生机会卡使用，不进 Stage 2 词表。每行给 2–3 条短卡，每条四格：场所、循环一句、冲突引子、证据档次。`full` 阶段 `scene_tags.json` 与跨品类衍生卡的两段式字段（`mechanism_evidence`、`scene_tags`）为必产件，缺失脚本退 `2`，旧兼容仅限 `pilot` 与草稿。表 2.1b 注明「场景标签为 AI 发散成果，仅供参考」，该句仅在当次存在真实场景数据时输出。
   - **第三层：具体包装**。`venue_skin` 是产品级必填非受控字段。用 2–8 字平实日常的场景加场所或物件名词，如「小镇海滨餐厅」「甜品烘焙店」「古风茶楼」「社区药房」。禁用「帝国」「复仇」「梦幻」「治愈」「保卫战」等买量浮夸词或剧情词（完整禁词见 `configs/tag_blacklist.json` 的 `venue_skin_policy`）。同类场所可复用包装词。具体包装单独记录，盲测时剥离且免计一致率。

   裸玩法词不进题材轴。收敛词表时优先对照 `seed_theme_catalog` 基准词库归并。独立实物介质或专有空间基准词须在许可名单内，且在 `full` 仅命中 1 款报告名单存量产品（`in_report: true`、非新品、未标 `noise_isolation`）。词义与非买量原证符合目录定义时，按 `seed_singleton_policy` 发结构化告警保留进签字。腰部存量单命中仍默认阻断，该保留路径与 `noise_isolation` 互斥。所有主轴受控词的 `tag_id` 统一使用小写蛇形英文 ID，禁用拼音。

   供给状态徽章的判据统称「供给判断依据」。矩阵切换项称「供给判断依据／产品与包装」，「产品与包装」视图延至下一版。

   主题材矩阵的展示口径统一为「收入榜样本」与「其他报告席位」。主题材单格胶囊写「收入榜样本 N 款（含前十报告 M 款）」：N 为该格主榜收入前十的报告产品与发现池第十一至第三十名非报告产品的合计，属混合样本，不是按本格收入重排的实榜；M 为 N 中已入报告名单的前十款数。金额行分列「报告 X 款 · US$ …」，X 按该格完整报告名单计，有缺收入时附「（有效收入 cov/cnt 款）」；报告产品缺产品级收入时保留 `null` 并显示「收入未取到（见附录五缺项登记）」，不写 US$ 0.00。无品类名次的报告产品（近一年新品、下载增补位、白名单特例）不入收入榜样本，列在行下明细的「其他报告席位」。表 2.1b 表题为「有明确的重复操作对象、无功能性经营建设循环的游戏」，其一级题材在表 2.1a 没有对应分组时加灰标「本期未收录同一级题材的经营建设词」；两张主题材表行内均按行汇集 `venue_skin` 包装词，但仅表 2.1b（对象操作轨）在包装词组首加「具体包装：」前缀（`.row-scene-chips-prefix`）并对胶囊套用 `.is-venue-skin-chip` 中性弱化样式，表 2.1a 沿用原 `.row-scene-chip` 胶囊、无前缀；对象轨行在「仅作衍生参考」徽章下附合成供给事实。

   叙事维必填 `narrative_intensity`（重剧情／轻剧情／无剧情），并按强度联动填写可选的 `narrative_motif`。两字段均不占主槽。

## 四、四阶段执行流与按需查阅

| 阶段 | 必读参考文档 | 核心动作与脚本 | 阶段产物与闸门 |
|---|---|---|---|
| **Stage 1 · 取数与核算** | [stage1-acquisition.md](references/stage1-acquisition.md)、[sensortower-rules.md](references/sensortower-rules.md)、[yilan-rules.md](references/yilan-rules.md) | 先跑 `python -B <Skill目录>/scripts/data_pipeline.py doctor --out-dir <报告目录> --write-probe` 与两条只读 MCP 探针，再跑 `init-run`；查 ST 大盘（含宏观与合成双子类）、主榜/下载榜/新品榜与单品 6 月序列；按双端 ID 补商店元数据、核心截图与买量素材；运行 `data_pipeline.py build`（为所有已启用且具备完整 6 个月收入与下载序列的品类生成 `{sg_id}_dual_axis_spec.json`）与 `research_tools.py market`，随后执行 `python -B <Skill目录>/scripts/data_pipeline.py add-lifetime-downloads --out-dir <报告目录>` 写入报告名单累计下载量，再对宏观、全启用品类双轴与排行 `spec` 运行 `research_tools.py chart` 出图；末步运行 `python -B <Skill目录>/scripts/data_pipeline.py checkpoint --out-dir <报告目录> --stage stage1_done` | `research/data/market_result.json`、`product_roster.json`、`tagging_input_bundle.json`、大盘/全启用品类双轴与榜单 SVG 及 `stage1_done` 三件套（`run_state.json`、`handoff_resume.md`、`packet_manifest.json`） |
| **Stage 2 · 打标与盲检** | [stage2-tagging.md](references/stage2-tagging.md) | 跨会话续跑可按需复跑 `python -B <Skill目录>/scripts/data_pipeline.py doctor --out-dir <报告目录>`；`full` 的 Pass 1 与 Pass 2 覆盖全量 120 款标签发现池，呈现启用时从冻结的 9 条中直选，签字页展示发现池与报告名单双分母；Pass 1 读文并按 1–5 顺序全扫全部已落盘商店截图，锁定受控判定单元并记录截图序号与观察区域，产出 5–8 个候选词。Pass 1.5 收敛词表草稿（`full` 无融合词时须在 `fusion_zero_audit` 按候选产品填写非模板差异化理由），先用 `validate-vocab` 核验，再用 `python -B <Skill目录>/scripts/tag_qc.py render-signoff` 输出决策前置的静态 HTML 与纯文本兜底用的 Markdown 摘要，两个命令均通过后运行 `checkpoint --stage stage2_draft_ready`，进入人工签字（唯一中间节点；文字批复微调重验退 0 并落盘 `tag_vocab.json` 后直接进 Pass 2，不二次停下请求签字），随后执行 Pass 2 闭集定标并同步填写 `venue_skin`（「具体包装」，盲测剥离免计一致率）。由 `remote` 子代理独立盲测，`tag_qc.py` 核算，主会话在运行内终裁并运行 `python -B <Skill目录>/scripts/data_pipeline.py checkpoint --out-dir <报告目录> --stage stage2_verified` | `tag_vocab_signoff.html`、`research/data/tag_vocab_draft.md`、`tag_vocab.json`、`tags_final.json`、`qc_report.json`、`adjudications.json`、`tagged_corpus.json`（`tag_qc.py` 退出码 0）及 `stage2_draft_ready` / `stage2_verified` 三件套 |
| **Stage 3 · 矩阵、机会与影视** | [stage3-synthesis-films.md](references/stage3-synthesis-films.md) | 跨会话续跑可按需复跑 `python -B <Skill目录>/scripts/data_pipeline.py doctor --out-dir <报告目录>`；以方案 B 汇总 Tag 供给差矩阵，按轨拆为表 2.1a 和表 2.1b。胶囊显示「收入榜样本 N 款（含前十报告 M 款）」及报告名单近 6 月收入，收入和供给徽章均按完整报告名单计算。行下多开，分别展示按品类排名的产品和「其他报告席位」的产品，每条产品明细保留原有「具体包装」字段（无冒号）。两张主题材表行内均按行汇集 `venue_skin` 包装词，仅表 2.1b（对象操作轨）在包装词组首加「具体包装：」前缀（`.row-scene-chips-prefix`）并对胶囊套用 `.is-venue-skin-chip` 中性弱化样式，表 2.1a 沿用原 `.row-scene-chip` 胶囊、无前缀。对象轨行在「仅作衍生参考」徽章下附合成供给事实。七档徽章包含合成主榜前 10 单品直标无括注「供给充足」和对象操作轨单标「仅作衍生参考」。矩阵后接机会卡。呈现启用时增列呈现矩阵行及「主题材 × 呈现」二元组合。`full` 输出 **4–6 张**双类机会卡（「可直接参考的题材组合」2–3 张 + 「跨品类衍生题材组合」2–3 张，必含合成适配条件、反例与代价），`pilot` 只展示供给分布和机会卡占位。影视默认关闭（`enable_film_refs: false`），此时跳过选片，`stage3_done` 跳过 `film_refs.json`。开启后，`full` 按机会卡配影视，`pilot` 按高频现状标签选两部欧美剧影。两档均深读 Wikipedia Plot 或长影评，每部写 2–3 段完整剧情；末步运行 `python -B <Skill目录>/scripts/data_pipeline.py checkpoint --out-dir <报告目录> --stage stage3_done` | `research/data/supply_matrix.json`、`opportunities.json`、`film_refs.json`（开启影视后）与 `stage3_done` 三件套 |
| **Stage 4 · 看板编译与交付** | [stage4-html-delivery.md](references/stage4-html-delivery.md) | 跨会话续跑可按需复跑 `python -B <Skill目录>/scripts/data_pipeline.py doctor --out-dir <报告目录>`；运行 `compile_report.py` 编译看板。矩阵沿用 Stage 3 的方案 B，分为表 2.1a 和表 2.1b。胶囊显示「收入榜样本 N 款（含前十报告 M 款）」和报告名单近 6 月收入，支持行下多开，榜外段称「其他报告席位」；行内包装词仅表 2.1b（对象操作轨）带「具体包装：」前缀（`.row-scene-chips-prefix`，胶囊套用 `.is-venue-skin-chip` 中性弱化样式），表 2.1a 沿用原 `.row-scene-chip` 胶囊、无前缀，展开层沿用原有「具体包装」字段。保留七档供给徽章，包括无括注「供给充足」和「仅作衍生参考」。`full` 展示 **4–6 张**机会卡，分为「可直接参考的题材组合」和「跨品类衍生题材组合」。看板还包括一屏概览、品类明细及 `<details>` 折叠深读。按本页开头的看板顺序编排并做脱敏校验。影视默认关闭（`enable_film_refs: false`），开启后才展示影视卡片墙。再依次运行 `research_tools.py html`、`research_tools.py validate` 和 `checkpoint --stage stage4_built`。用 `chromium-headless` 截图并用 `Read` 逐张目检，上传知识库 `~` 并删临时 `upload.sh`。最后运行 `python -B <Skill目录>/scripts/data_pipeline.py checkpoint --out-dir <报告目录> --stage delivered` | `<报告名>.html`、`<报告名>.base64.html`（< 3 MB）、`<报告名>_bundle.zip`、`research/delivery.json`、验收截图与 `stage4_built` / `delivered` 三件套 |

## 五、交付形态与验收出口

- **双包与打开说明**：同时交付单文件自包含 `<报告名>.base64.html`（推荐直接下载本地双击浏览）与含 `image/` 的 `<报告名>_bundle.zip`。知识库上传回执首部必须附固定说明：短链受门户鉴权限制，不提供在线静态网页托管，请下载 `.base64.html` 在本地浏览器打开。
- **完整交付边界**：仅当全部满足 ① `research_tools.py market` 与 `tag_qc.py` 退出码均为 0；② 词表经人工批复且盲态重测达标；③ `research_tools.py validate` 返回 `checked` 且脱敏扫描零命中；④ `chromium-headless` 实际截图经 `Read` 确认中文字体、SVG、卡片栅格、折叠层与窄屏/打印布局无异常时，才可声明**完整交付**（完整 10 项验收读数见 [stage4-html-delivery.md](references/stage4-html-delivery.md)）。
- **无截图硬降级**：若运行环境无法完成浏览器截图，严禁宣称完整交付，必须在交付首段声明「仅完成结构与数据绑定校验（`validate == checked`），未完成浏览器视觉目检，请在本地浏览器人工复核」。
