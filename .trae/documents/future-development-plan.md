# 未来开发计划（v0.2.0 之后）

> 依据：`docs/DEVELOPMENT.md` §9/§10、`combine.md` §8。
> 已完成项的实测数据、被否掉的方案、逐列剖面证据全部留在 DEVELOPMENT §9.8/9.9；
> **本文件只保留未完成的部分**（P1.7 / P2 / P3 / P4）。

***

## 0. 已完成（一句话归档）

| 阶段     | 一句话                                                                                                | 落点                 |
| ------ | -------------------------------------------------------------------------------------------------- | ------------------ |
| P0 ✅   | 35 个 `placed_feature` 按 `SURFACE=-228` / `k=2.236` 重锚，`ore_diamond` 落到 -512..-333，9216 列基线零变化            | `e56698f` / §9.8   |
| P1a ✅  | 量清"河道全在深海"：river 占 6.9%、surface p50 -390 / max 16、`r(surface,cont)=0.53`、海平面带 0 条 river            | §9.9               |
| P1b ✅  | 海平面刻槽接入：`issparkterrain/river_{base,mask,height_window,carve}` + `final_density` 一行；9216 列 `p90` 仅 -0.5 格 | `ae2941e` / §9.9   |
| 参考实现   | SipkeDev/wildsregrown 的矢量河网不可移植（实现在私有 `worldengine`），可移植的只有"按高度往下削"的思路                                 | §9.9               |

**P1b 留下的三条硬结论（不要重走）**

1. `spline(overworld_amplified/offset)` 做横向高度闸门**做不到**：offset 只承载 `depth` 的平滑项，
   反例 offset -0.748 → 地表 -1、offset -0.783 → 地表 -320。
2. `min(S, bed)` 硬河床必须配横向闸门；加 K 上限后 `min` 失效（实测只刻动 2/2304 列）。
3. 密度域减法只降不抬 → 结构上不可能填海；但它**也无法把地表精确拉到 165**（位移 = K / 密度斜率）。

***

## 1. 当前基线（未完成阶段的验收门槛）

- 容器 `-512..1535`、海平面 **165**、seed **12345**。
- 网格：`96×96 / spacing 128 / origin (-6144,-6144)` = 9216 列（≈11 min/次）；
  局部复核用 `33×33 / spacing 32`（≈2.5 min/处）。
- 地表分布：`min -471 / p10 -427 / p50 -228 / p90 111 / p99 646 / max 1470`。
- 分布形状（决定"海平面上的河"能不能做）：`-400..0` 占 64%、`0..160` 占 8%，
  **`160..190` 仅 0.7%** —— 世界几乎没有海平面附近的陆地。
- 仍未修：缺口 4（`depth` 绝对 Y，洞穴/深暗分层错位 → P2）、缺口 5（容器 2048 生成慢 → P3）。
  缺口 1/2/3 已随 P0/P1b 修完。

***

## P1.7 河流收尾（**规划，未批准**；不改高度分布）

**前提（硬约束）**：`overworld_amplified/{offset,depth,factor}`、`base_3d_noise`、`sea_level`、
`overworld/{continents,erosion,ridges}` 一律不动。任何子项如果必须动它们，立即停下单独申请——
那是 P2 的事，不是收尾。

**为什么需要 P1.7**：P1b 的验收网格 `spacing 128` 比河道还宽（实测河宽 60–96 格），
所以"41 列改变 / 15 列新淹没"是**欠采样**的结果；它能证明"基线零漂移"，但不能证明"河像河"。
P1.7 先把度量补上，再调参。

| #   | 残留         | 现在的事实（实测）                                                                | P1.7 能否解决      |
| --- | ---------- | ------------------------------------------------------------------------ | -------------- |
| 1   | 验收网格比河还宽   | 河宽 60–96 格，正式验收 spacing **128**，整条河可能落在采样点之间                              | ✅ 换局部高分辨率网格    |
| 2   | 河岸陡        | `river_mask` 的过渡带只有 **16 格**（剖面 `0.92→0.00`），20 格深 → 45°+ 陡坎               | ✅ 拉宽 spline 过渡带 |
| 3   | 高度图不同步     | `initial_density_without_jaggedness` 未刻，`WORLD_SURFACE_WG` 与结构选址仍按旧高度   | ✅ 同步（唯一中等风险项）  |
| 4   | 深度不可控      | 单列位移 = K 除以该列的密度斜率，实测 1–193 格；夹心列（基线 298/2304 列地表恰为 -1）被抹掉薄层              | ⚠️ 只能压上限，不能定目标深度 |
| —   | 群系不对齐      | `river`/`frozen_river` 159 列 surface p90 -26、max 16，全在深海                   | ❌ 属 P2（见 1.3 判据） |

### P1.7.1 高分辨率河段复核（先做，是后面所有调参的判据）

- 不新增采样代码：`terrain_probe.py` 已支持任意 `--origin-x/--origin-z/--grid/--spacing`。
- 新增 `tools/river_segment.py`，**只读 CSV**，输出四组数：
  1. **水面连通性**：`surface < 165` 的列按 4-邻接分簇 → 簇数、最大簇列数、包围盒；
  2. **河宽**：每簇沿主轴量 `surface<165` 的连续宽度 → p50/p90；
  3. **河深**：`165 − surface` 的 p50/p90/max；
  4. **岸坡**：`surface` 穿过 165 等值线处的最大水平梯度（格/格）。
- 取样：以 P1b 已确认的 4 个河列为中心，各 `33×33 @ spacing 32`（覆盖 ±512 格）：
  `(-3584,-256)`、`(1536,-1792)`、`(-4864,-3840)`、`(2048,3840)`。
- CLI：`river_segment.py --csv <cols.csv> --sea 165 --report [--out build/river_seg.csv]`。
- 验收：4 处都报得出"簇数/河宽/河深/岸坡"；若某处最大簇为 0，说明那里其实没形成水面，
  必须在 DEVELOPMENT 9.9 里更正（不许留一句错结论）。

### P1.7.2 岸坡与河宽（低风险，纯调参）

- `river_mask` 的 spline 过渡带：`1.0 @ 0.006` / `0.0 @ 0.055`（现为 0.008 / 0.020），过渡带格数 ×2.5。
- `K` 保持 **0.02**（河深不变）——同样的密度差摊在更宽的过渡带上，岸坡自然变缓。
- 代价：`mask>0` 的面积从 12.6% 升到约 20%，位移 1–2 格的列变多。
- 验收：岸坡最大梯度下降 ≥50%、河宽 p50 ≤160 格；9216 列 `p50/p90/p99` 漂移 ≤1 格、改变列数 ≤1.5%。

### P1.7.3 `initial_density_without_jaggedness` 同步刻槽（唯一中等风险项）

- 为什么必须做：被刻列上 `WORLD_SURFACE_WG` 仍指向刻槽前的地表，树/矿/结构按旧高度落位；
  现在只有 0.44% 的列受影响，但 7.2 放宽带宽后受影响面积会变大。
- 做法：该字段的子树搬进 `issparkterrain/river_base_initial.json`，套**同一组**
  `river_mask` / `river_height_window` 与同一个 `K`。不新增噪声、不新增参数（所以没有新的标定负担）。
- 验收（三条全过）：
  1. `terrain_probe` 9216 列**逐位不变**（该字段不参与 `final_density`）；
  2. `density_column.py` 对 4 个河列打印 final / initial 的 topmost，差 ≤2 格（现状 20–190 格）；
  3. 局部网格里 initial 的 topmost 不得高于 final（否则水面会被"旧地表"逻辑填掉）。
- 回滚：单文件 `git checkout`（`noise_settings` 一行 + 一个 JSON），不影响 7.2/7.4。

### P1.7.4 河深上限（只压上限，不设目标深度）

- 事实：要把地表"拉到 165"需要高度信息，数据层没有；1.6 已证 `min(S,bed)` 必须配横向闸门。
  所以这里只做一件事：把"能刻掉的总高度"压小。
- 做法：`river_height_window` 从 `0@120 → 1@140 → 1@172 → 0@210` 收窄为
  `0@140 → 1@152 → 1@172 → 0@200`，理论上限从 90 格降到 60 格。
- 验收：扣除夹心列（`|Δ|>100` 且邻列位移为 0）后最大位移 ≤70 格；`p99` 漂移 0。
- 不做：不加大 `K`（只会放大夹心列的假位移），不给河床加目标 y（就是 1.6 被否的写法）。

### P1.7.5 写死"做不到"的两条（只改文档）

| 项                 | 判据（已实测）                                                                          | 结论                        |
| ----------------- | -------------------------------------------------------------------------------- | ------------------------- |
| 河道与 `river` 群系对齐 | river 群系 159 列 surface p90 -26 / max 16；扩大 weirdness 区间只会把陆地标成 river 且仍无高度信息        | 只能等 `depth` 相对化（9.7 / P2） |
| 目标河深（恰好拉到 165）    | 密度域无高度信息；`min(S,bed)` 需横向闸门，1.6 已证不可行                                              | 放弃，只保留"上限"                |

落点：README 已知限制 7、DEVELOPMENT 9.9 的"残留限制"，并在 9.9 写明 `river_mask` **与群系无关**
（JSON 不能写注释，只能写在文档里）。

### P1.7 验收汇总与顺序

| 子项  | 交付物                                          | 验收                     | 风险     |
| --- | -------------------------------------------- | ---------------------- | ------ |
| 7.1 | `tools/river_segment.py` + 4 段局部 CSV          | 4 处都报出簇/宽/深/坡           | 无（只读）  |
| 7.2 | `river_mask.json` 调参                          | 岸坡梯度 -50%、漂移 ≤1 格      | 低      |
| 7.3 | `river_base_initial.json` + `noise_settings` 一行 | topmost 差 ≤2 格、9216 逐位不变 | 中      |
| 7.4 | `river_height_window.json` 调参                 | 扣除夹心列后最大位移 ≤70 格        | 低      |
| 7.5 | 文档                                           | 9.9 / README 两条"不做"写明   | 无      |

执行顺序：**7.1 → 7.2 → 7.4 → 7.3**（7.3 放最后：带宽定稿后同步高度图才有意义）。
每项单独提交；9216 列基线是硬门槛，`p50/p90/p99` 漂移 >1 格即回退。
预算参考（本容器实测）：9216 列一次 probe ≈ 11 min，局部 33×33@32 ≈ 2.5 min/处。

***

## P2 `depth` 相对地表化（修 9.2/9.7 的根因）

**目标**：把 `depth` 从"绝对 Y 线性"改成"相对局部地表"，使洞穴带与 `deep_dark` 的边界
回到可预测的深度（`deep_dark` 顶端 ≈ -221，而不是 -460）。

**门槛（决定 D3**）：现有 `surface_pred` 对陆地低估 527 格、`|err|<32` 命中率 0%，
**必须先修好预测器才允许改 `noise_router`**；否则地表会整片落进洞穴带（已在本地 WIP 复现）。

### P2.1 找可用字段

`python3 tools/router_fit.py ...` 对已解析的 `NoiseRouter`（不是注册表裸实例，§9.7 教训）
逐字段与探针 CSV 的 `surface` 做 Pearson r，取 top-3；把 `continentalness`/`erosion`/`offset`
的组合与 surface 做二维分箱，确认最强单调轴。

### P2.2 拟合 `surface_pred`

- `tools/fit_surface.py` 输入：探针 CSV（96×96，spacing 128）+ 该网格的字段值；输出：
  1D（或 2D）spline 节点，直接写成 `issparkterrain/surface_pred.json` 的格式。
- 通过标准（三条全中才算过）：陆地列（`surface > 165`）`|err| p50 ≤ 16`、`p90 ≤ 48`、
  `|err| < 32` 命中率 ≥ 70%。

### P2.3 接 `climate_depth`

- `issparkterrain/climate_depth.json` 改为 `clamp(0.45 + (surface_pred − y) × 0.0078125, −1.5, 2.0)`
  （文件已在库），把 `noise_settings.noise_router.depth` 指向它。
- 然后按 9.2 的同一方法重测 `d(Y)`：此时 `depth` 应满足"地表≈0、往下线性增"，再据此把
  `lush_caves`/`dripstone_caves`/`deep_dark` 三组带**重新按深度比例**标定
  （预期回到接近原版的 `[0.1,1.2]/[0.3,1.2]/[1,2]` 量级，因为 depth 已归一化）。

### P2.4 验收与回滚

- 离线：`--biome-scan` 32×32，`deep_dark` 最低命中高度应从 -460 抬到 **-230±30**；
  地表 0/165/400 不得出现任何 `*_caves`（这是本阶段最容易出的事故）。
- 游戏内：`execute if biome` 在 -400/-250/-200/-50 四点验证 `deep_dark` 边界；
  再 `locate structure ancient_city` 确认仍存在（它依赖 `deep_dark`）。
- 回滚：`git checkout v0.2.0 -- src/main/resources/data/minecraft/worldgen/noise_settings/overworld.json`
  - 恢复三个 depth 带（改动集中在 4 个文件，全部可单文件回滚）。
- **任何一步未过，立即回退 `noise_router` 到原版引用**，把失败数据留在仓库但不接入（沿用 §9.7 的做法）。

***

## P3 性能：先量化，再决定改不改

**目标**：给出可复现的生成耗时基线，并在**不改变地形外观**的前提下拿到收益；拿不到就明确"不改"。

### P3.1 量化

- 新增 `tools/perf_probe.py`：给定 (grid, spacing)，分别记录
  `expand_density` 时间、`terrain_probe` 总耗时与每列耗时、JVM 峰值内存；
  输出 CSV，支持 `--repeat 3` 取中位数。
- 记录基线：当前 9216 列 ≈ 653 s（≈ 71 ms/列，P1b 接入后实测），并记录 `size_horizontal=1`
  （当前值，见 `noise_settings`）下的时间。

### P3.2 只试两个低成本杠杆

1. `noise.size_horizontal` 1 → 2/4（插值 cell 变粗，密度函数调用量按立方下降）；
2. 若 P0 之后地物数量下降明显（大量空中尝试被省掉），记录其带来的附带收益。

判定：地形外观回归用 9216 列基线 + `analyze_surface.py` 的 `lambda`（spacing 16 才可信，§8.4）
双重把关；`p50/p90/p99` 漂移 > 6 格或 lambda 漂移 > 15% 即判失败，回退。

### P3.3 不做的事

- 不降 `height`（会推翻所有已验收的世界数据，收益/风险比不合格）；
- 不改 `final_density` 结构（9.3）。

***

## P4 工程化与发布（与 P1.7–P3 并行，不阻塞）

1. **`tools/smoke.py`（新增，CI 可跑）**
   - 全部 `tools/*.py` `py_compile`；
   - `src/main/resources/**/*.json` 逐个 `json.load(encoding="utf-8")`（顺带卡 BOM）；
   - 结构覆盖不变量：`structure/*.json` 里不得出现 `absolute: -27/-40..-20`；
   - `expand_density.py` 能解析全部引用（需要 `build/probe-cp.txt`，缺失则跳过并给出提示）。
   - CI 增加一步 `python3 tools/smoke.py`（不跑 11 分钟探针）。
2. **发布自动化**：`.github/workflows/release.yml`，`on: push: tags: ["v*"]` → 构建 + 上传 jar 到 Release
   （等价于本次手工 `gh release create`）。
3. **Mixin 评估（可选）**：`mineshaft` 的 `new BlockPos(..., 50, ...)`；如果 P0 之后玩家仍反馈废弃矿井过深，
   再写一个 `StructureStartMixin` 把 50 换成 `min_y + 114`。先出评估结论，不默认实现。
4. **文档**：每完成一项，更新 `docs/DEVELOPMENT.md` §9 与 README 的"已知限制"，
   并把 `combine.md` §8 的开放项勾掉。

***

## 关键决策（执行时不再追问）

| 编号 | 决策                                                            | 理由                                                                          |
| -- | ------------------------------------------------------------- | --------------------------------------------------------------------------- |
| D3 | P2 必须过"预测器三指标"才接入 `noise_router`                              | 9.7 已证明预测器不合格时是静默的地形灾难                                                      |
| D4 | P3 只试 `size_horizontal`，其余不动                                   | 唯一不改世界数据就能试的旋钮                                                              |
| D5 | 每阶段独立提交、独立验收；P2 失败则整段回退                                       | 世界数据改坏很难回滚                                                                  |
| D6 | `mineshaft`/`stronghold` 默认不动                                 | Y 在代码里，Mixin 成本高于收益                                                          |
| D8 | P1.7 只调 `river_*` 与 `initial_density_without_jaggedness`，不碰高度分布 | 河流真正的修复要改 `offset`/`depth`（9.3/9.4），风险等同 P2，必须单独批准                             |

***

## 执行顺序与验收汇总（未完成部分）

| 阶段      | 交付物                                                       | 验收命令（本仓库可直接跑）                                     |
| ------- | --------------------------------------------------------- | ------------------------------------------------- |
| P1.7 ⬜  | 见 P1.7 章（`river_segment.py` + 3 处调参 + 文档，**不改高度分布**）      | 局部 33×33@32 四段：簇/河宽/河深/岸坡；9216 列漂移 ≤1 格           |
| P2      | 新 `surface_pred` + `climate_depth` 接入 + 三组 depth 带          | `--depth-scan`/`--biome-scan`；`execute if biome` 四点  |
| P3      | `tools/perf_probe.py` + 一份结论（改或不改）                         | 基线 + `analyze_surface.py` 对比                       |
| P4      | `tools/smoke.py`、`release.yml`、文档                           | `python3 tools/smoke.py`；打 tag 出 jar               |

已完成阶段（P0/P1a/P1b）的交付物与验收见 §0 与 DEVELOPMENT §9.8/9.9，不再重复。

环境注意（本容器已踩过，见 `combine.md` §5.4）：Java 直连下载会卡 0 字节，需 `curl` 预置发行版 +
`JAVA_TOOL_OPTIONS` 代理；探针要 `<project>/.gradle-home` 指向真实 Gradle 缓存；
JDK 25 可构建（`sourceCompatibility=21`）。
