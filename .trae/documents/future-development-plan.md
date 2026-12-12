# 未来开发计划（v0.2.0 之后）

> 依据：`docs/DEVELOPMENT.md` §9/§10、`combine.md` §8、以及本轮对世界生成数据的实测探查。
> 组织方式：按缺陷优先级 P0 → P4，每个阶段独立可发布、有可复现验收。
> 当前基线：seed 12345、9216 列 `min -471 / p50 -228 / p90 111 / p99 646 / max 1470`，
> 容器 `-512..1535`、海平面 165、地表中位数 **-228**（下文多处要用这个数）。
>
> 进度：P0 ✅（提交 `e56698f`，35 个 `placed_feature` 覆盖，基线零变化）；
> P1a ✅（测量，零风险）；P1b ✅（刻槽已接入 `issparkterrain/river_*`，**闸门方案被实测推翻**，
> 见 P1.6 的"执行结果"）；P1.7 已规划待批准（河流收尾，**不改高度分布**，见 P1.7 章）；
> P2–P4 未开始。

***

## 0. 实测到的五个缺口（按玩法影响排序）

| # | 缺口                  | 证据（本轮实测）                                                                                                                                                         | 影响                                             |
| - | ------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------- |
| 1 | **地物/矿石仍用原版绝对高度**   | `ore_diamond` 的 `height_range` 是 `trapezoid above_bottom -80..80`，在 `min_y=-512` 下等于 **y -592..-432**，大半落到世界底以下                                                  | 钻石带只剩底部 80 格；其它矿种可能整段落空                        |
| 2 | **地牢/熔岩湖锚在 y=0 以上** | `monster_room`、`lake_lava_underground` 都是 `height_range uniform absolute 0 .. below_top 0`（y 0..1535）                                                            | 这两个地物只能在山体里出现，/locate 之外几乎遇不到                  |
| 3 | **河流群系全部落在深水里**     | 实测 2304 列：`river`/`frozen_river` 占 **6.9%**，其地表 p10 **-445** / p50 **-390** / p90 -26 / max **16**；`\|surface-165\|` p50 = 555；海平面带（140..190）46 列里 river **0** 条 | 不是"悬崖上的河/干河谷"（实测 0 条），而是**深海里的河**：群系标签错位，水本来就有 |
| 4 | `depth` 仍是绝对 Y 线性映射 | depth p50：-512→+0.359、-228→≈0、165→-0.633；洞穴带只能压在深部，`deep_dark` 顶端实测 -460 而非 -221                                                                                 | 深暗/洞穴分层不自然（9.2 残留限制、9.7 未接入的实验）                |
| 5 | 2048 容器生成慢          | 9 分钟/9216 列探针；服务端 `save-all flush` 1–2 分钟、`Can't keep up 1794 ticks`（DEVELOPMENT §7.2）                                                                           | 开新图/远行体验差；只影响体验不影响正确性                          |

另有两个已知但**不在本计划内**的项：`mineshaft` 的 Y=50 在代码里（§9.1，需要 Mixin，列为 P4 可选项）；
`fade foot 1451` / `overworld_amplified/{factor,offset}` 未重调（§9.3/9.4，属于观感提升，不做）。

***

## P0 地物与矿石高度适配（最高优先）

**目标**：矿石、地牢、熔岩湖、泉、晶洞、化石等 `placed_feature` 的生成高度回到"地表以下的可玩范围"，
并让矿石的垂直分带仍然可辨认。

**现状**：`src/main/resources/data/minecraft/worldgen/` 下只有 `density_function/`、`noise_settings/`、
`structure/` 三类覆盖，**没有任何 `placed_feature/` 覆盖**，所以 1.21.4 原版放置规则原样生效。

### P0.1 新增 `tools/adapt_features.py`（照 `adapt_structures.py` 的骨架）

- 读 `<gradle-user-home>/caches/fabric-loom/1.21.4/minecraft-common.jar` 的
  `data/minecraft/worldgen/placed_feature/*.json`（约 200 个），只处理**主世界**地物：
  跳过引用了 `minecraft:nether`/`end` 生物群系标签的（用 `biomes` 字段判定，复用
  `adapt_structures.py` 里 `resolve_biomes`/`dimension_of` 的实现，直接 import 过来）。
- 遍历 `placement[]`，只重写带 `height_range` 的项；对 `absolute` / `above_bottom` 两类锚点做换算，
  `below_top` 保持原值（它相对容器顶，语义没坏）。
- 换算规则（**决定 D1**）：

  ```
  k          = 284 / 127 = 2.236      # 新地下厚度 / 原版地下厚度（63 → -64）
  SURFACE    = -228                   # 实测地表 p50，见 §4.1
  y_new      = round(SURFACE + (y_van - 63) * k)
  y_new      = clamp(y_new, -512, 1535)
  anchor     = {"above_bottom": y_new + 512}
  ```

  例：`ore_diamond` 的 -144..16 → **-512..-333**（原版 -144..16 夹到 -64..16，即底部 128 格；
  新带是底部 179 格，比例接近）；`monster_room` 的 0 → **-369**，上界仍是 `below_top 0`，
  因为地牢必须落在实心方块里，落在空中的尝试会自然失败。
- 输出到 `src/main/resources/data/minecraft/worldgen/placed_feature/<name>.json`，
  `indent=2`、UTF-8 无 BOM，只写真正被改动的文件。
- CLI 与 `adapt_structures.py` 对齐：无参数 = 表格预览（name / 原 height\_range / 新 height\_range / 动作），
  `--apply` 才落盘；再加 `--only <前缀,前缀>` 便于分批试。

### P0.2 分类策略（**决定 D2**）

| 类别      | 例子                                                                              | 处理                  |
| ------- | ------------------------------------------------------------------------------- | ------------------- |
| 矿石      | `ore_*`、`ore_diamond_*`、`ore_gold_*`                                            | 按 D1 换算（这是本阶段的主要目的） |
| 地下结构性地物 | `monster_room`、`lake_lava_*`、`spring_lava*`、`fossil_*`、`geode`、`amethyst_geode` | 按 D1 换算             |
| 植被/地表装饰 | `trees_*`、`flower_*`、`patch_*` 等用 `WORLD_SURFACE_WG`/`below_top` 的              | **不动**（本来就跟地表）      |
| 下界/末地   | `*_nether`、`*_end`                                                              | **跳过**              |

工具必须打印每类的计数与跳过原因，便于人工复核。

### P0.3 验收

1. 离线：`python3 tools/adapt_features.py` 表格里 `ore_diamond` 落在 `-512..-333`，
   且没有任何地物出现 `above_bottom < -512` 或 `> 1535`。
2. 构建：`sh gradlew build`，jar 内 `placed_feature/` 数量 = 被改写数量。
3. 游戏内（新世界，forceload 4×4 区块，`decode_column.py` + `read_world.py` 统计）：
   - 选中一列 `y=-500..-460` 应能看到 `deepslate_diamond_ore`；
   - `y=-330..-260` 应能看到 `coal_ore`/`iron_ore`；
   - 全图不得出现"地表以上的 `monster_room`"（抽查 3 个 `locate structure` 无效，改为统计
     `spawner` 方块的 Y 分布：应全部 < 当地地表）。
4. 回归：重跑 9216 列基线，六项数字与 §4.1 完全一致（地物不改密度函数，必须零变化）。

***

## P1 河流：先测清楚（P1a），再按 Wilds Regrown 的河道刻槽复刻（P1b）

**结论先行（2026-12-12 实测，2304 列 = 48×48、spacing 256、origin -6144、seed 12345）**

| 指标                                                          | 实测值                                                |
| ----------------------------------------------------------- | -------------------------------------------------- |
| `river` + `frozen_river` 列                                  | 159 / 2304 = **6.9%**                              |
| 这些列的地表                                                      | p10 **-445** / p50 **-390** / p90 -26 / max **16** |
| `\|surface-165\|`                                           | p50 **555** 格                                      |
| 海平面带 140..190 的列                                            | 46 列（2.0%），其中 river **0** 条                        |
| `r(surface, continentalness / erosion / weirdness / depth)` | **+0.53** / -0.19 / +0.19 / -0.50                  |

三条判断（对应原计划的判据）：

1. **原判据 `|r| ≥ 0.7` 不成立**：continentalness 只解释 28% 的高度方差，窗口化无法把河钉在 165。
   更硬的一条：`weirdness ≈ 0`（占 5.2% 列）与"地表接近 165"几乎不重叠——海平面带 46 列里 0 条 river。
2. **"悬崖上的河 / 干河谷"在当前构建里不存在**：river 列最高 y=16，全部潜在水下。真正症状是
   **深海里的河**（群系标签错位），水由 aquifer 按 `sea_level=165` 正常填充。
3. **根因在选择器之外**：原版 `river` 的 `depth: 0` 对应 y≈63（海平面）；本世界 depth 零点被重锚到
   地表 p50（-228），且 `offset` spline 重拟合后"`weirdness≈0` → 谷底贴海平面"的塑形已经丢失。
   选择器只有 6 个气候参数、没有高度信息（`offset` 字段是 `Climate$ParameterPoint` 的 **long tiebreaker**，
   javap 已确认：`ParameterPoint(6×Parameter, long offset)`，不参与地形采样）。

→ 所以 P1 拆成两段：**P1a 只做测量**（下表与工具，零风险），**P1b 参照 Wilds Regrown 的刻槽做法改地形**
（见 P1.5/P1.6，需单独批准，因为会动 9216 基线）。

### P1.1 `tools/river_probe.py`（P1a 的唯一代码交付）

- 骨架照 `biome_gradient.py --measure` 的 Java 采样段，**不要**新写 `RandomState`：
  `RandomState.create(settings, lookup, 12345L)` → `rs.sampler()`；
  群系用 `MultiNoiseBiomeSource.CODEC` 解析 `dimension/overworld.json` 的 `biome_source`，
  再 `biomeSource.getNoiseBiome(x>>2, surface>>2, z>>2, sampler)`（与 `climate_probe.py` 同法）。
- 输入：`terrain_probe.py --csv-out` 的 `x,z,surface` CSV。
  参数：`--settings build/ex.json --dimension src/main/resources/data/minecraft/dimension/overworld.json --csv <cols.csv> --out build/river_probe.csv [--report]`。
- 每列输出（列序与 `climate_probe.py` 对齐）：
  `x,z,surface,continentalness,erosion,depth,weirdness,temperature,humidity,biome`。
- `--report` 打印：river 列数/占比、surface 的 p10/p50/p90、`|s-165|` 的 p50/p90、
  `surface∈[140,190]` 的列数与其中 river 数、四个参数的 Pearson r、
  cont（0.1 宽）与 weirdness（0.05 宽）的分箱表（p10/p50/p90）。
- 缺 `build/probe-cp.txt` 时按现有工具的方式提示 `gradlew printProbeClasspath`。

### P1.2 数据改动：无

`dimension/overworld.json`、`noise_settings`、`placed_feature` 一行都不动。本阶段仓库改动只有
新增工具与文档，所以 9216 列基线**结构上不可能变**。

### P1.3 验收

1. `python3 tools/river_probe.py --settings build/ex.json --dimension <dim> --csv /tmp/cols.csv --out build/river_probe.csv --report` 的六项关键数字与上表一致（±2% 以内，容许网格差异）。
2. `git status` 无任何 `src/main/resources/**` 改动；`sh gradlew build` 产出的 jar 与 P0 同尺寸
   （46,296 B）、`placed_feature` 仍 35 个。
3. 9216 列基线复跑，六项逐位一致（预期不变，仍跑一次留证）。
4. 文档：DEVELOPMENT 新增 §9.9「河流为何不在海平面」（本表 + 根因 + `offset` 是 tiebreaker 的 javap 证据）；
   README 已知限制加一条；combine.md §8 标注 P1 结案（不改数据）。

### P1.4 交给 P2 的接口

- P2 重拟合 `offset`/`depth` 时，验收改为让 `weirdness≈0` 的列落到 160..170：
  用 `river_probe.py --report` 判定 river 列 surface 的 **p10..p90 ⊆ \[140,190]**，且 river 占比 ≥0.5%。
- 若 P2 走不通，P1a 的结论即最终状态：河流全部在水下，只剩群系标签差异。

### P1.5 参考实现：SipkeDev/wildsregrown（P1b 的依据）

> 用户给的 `SipkeDev/wildsregrownfork` 不存在；实际仓库是 `SipkeDev/wildsregrown`（另一公开库是 `wrg_vanilla`）。
> 仓库里**没有**世界生成代码（只有 `register(Placement.Biome.river, Biomes.temperateRiver)` 这类群系绑定），
> 实现在私有库 `worldengine`/`noiselib`。但 **Modrinth 的 1.21.4 jar（0.4.0）把 `com.sipke.*` 一起打进去了**，
> CFR 反编译后有 14 个河道类可读。复现方式（产物不入库）：
> `curl -o wr.jar https://cdn.modrinth.com/data/L7LwKdb3/versions/WAReDlOd/wildsregrown-0.4.0.jar` →
> `java -jar cfr.jar wr.jar --outputdir out --jarfilter "com.sipke.api.rivers.*|com.sipke.builder.task.rivers.*|com.sipke.generator.heightmap.task.RiverNoise|com.sipke.generator.heightmap.task.RenderRiverGraph"`。
> 结论如下：

| 层    | 类                                                                | 关键实现                                                                                                                                                                                                                                                          |
| ---- | ---------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 数据模型 | `api/rivers/{River,RiverBasin,RiverNode,RiverPoint,RiverSpline}` | 河 = `RiverNode(x,y,z,volume,velocity)` 折线；XZ 用 Catmull-Rom，Y 用 quintic 并在 `clamp=range(y,sea,256,0,0.215)` 上缓动（入海口自动变平）；`\|Δy\|>5` 记瀑布                                                                                                                        |
| 建图   | `builder/task/rivers/BuildRivers`                                | 每 basin 撒粒子沿高度场梯度下坡（`inertia 0.32`、`friction 0.78`），每 `nodeDistance=4` 格记一节点；`y = 地表-3` 且**单调不升**（`latestY=min`）；到 `sea-0.15` 收口；流量按降雨累积（起点 `3.4+growthRate/2+rainfall*growthRate`，`growthRate=3.2`，每步 `×0.99`），汇流时 `volume` 相加、下游 `y` 取 min                  |
| 刻图   | `generator/heightmap/task/RenderRiverGraph`                      | `tangent = 1 - clamp(dist / min(6*volume, 192))` 是河道影响因子；`slopeWidth = 0.82+(1-velocity)*0.17`；`tangent>slopeWidth` 走岸坡（下切 `clamp(velocity*0.5*volume,0.5,16)`，高山另加 `lerp(0,24,youthfulNess(128..512))`），否则地表 lerp 到 `point.y+2`；**水面 = `max(sea, point.y)`** |
| 河缘噪声 | `generator/heightmap/task/RiverNoise`                            | ridged(34) 与 voronoi(64,hybrid) 按 `velocity` 三段混合，域扭曲 32/128；只在 `height<128 && volume>12` 时叠加                                                                                                                                                                 |
| 常数   | `api/rivers/RiverConstants`                                      | `maxRiverSlopeRadius 192`、`maxLakeWithRadius 300`、`noiseRivers 0.5`、`volumeMod π`                                                                                                                                                                             |

**能移植 / 不能移植**

| 项                                      | 结论                                                   |
| -------------------------------------- | ---------------------------------------------------- |
| 河网图（建图 + 每块求最近折线）                      | ❌ 需要自定义 `ChunkGenerator`；本模组是纯 JSON 数据 + 一个熔岩线 Mixin |
| `水面 = max(sea, river_y)`（河在 165 以上也有水） | ❌ 原版只靠 aquifer 在水面以下填水，`y>165` 不可能有水；他们能这么做是因为自己写方块  |
| 把河道刻到海平面 + 岸坡 + 影响掩码                   | ✅ `density_function` 可复刻                             |
| `RiverNoise` 配方                        | ✅ 可简化为 `noise + abs + spline`（JSON 没有 domain warp）   |

另注：他们的世界 768 高、`sea≈102`（`coast.elevation=0.4 × 256`），常数不能照抄，只能照搬结构。

### P1.6 JSON 方案（P1b，已执行；闸门被实测推翻）

```
river_mask  = spline(abs(noise(river, xz_scale=48, y_scale=0)))     # 0=河心 1=远离
                0.00 -> 1.0 ; 0.06 -> 0.55 ; 0.12 -> 0.0
river_bed   = y_clamped_gradient(164 -> +1, 167 -> -1)              # 165 以上空气、以下实心
river_carve = add(mul(mask, bed), mul(add(1, mul(-1, mask)), current_density))   # lerp(current, bed, mask)
```

- 接入点：`final_density` 的 `squeeze(...)` 之后套一层 `river_carve`。
- **必须有高度闸门**：固定 165 的河床在 y=1400 的山里就是 1235 格深峡谷。用 `overworld/continents`
  （或 `overworld_amplified/offset`）做窗函数 `gate`，`mask' = mul(mask, gate)`；窗口由 P1a 实测给出
  （当前估计 `cont 0.85..0.98`，2304 列里 19 列落在 `cont≥0.9`、p50=156）。
- 水由 `aquifers_enabled` + `sea_level=165` 自动填，不需要写水。
- **必须用 `min` 而不是 `lerp`**（实现前发现的坑）：`lerp(current, bed, mask)` 在海洋列（地表 -400）会把
  164 以下全填成石头、把海底抬到 164；正确写法是 `carved = min(current, bed_masked)`，
  `bed_masked = 2 + mask*(bed - 2)`（mask=0 时是常数 2，等价于不变；mask=1 时就是 bed）。
- **闸门取自 `depth` 的结构**：`overworld_amplified/depth.json` = `y_clamped_gradient(1.5@-512 → -1.5@1536)`
  `+ clamp(<offset spline>)`，所以每列常数 = `offset`，且 `ygrad(165) = 0.508`。闸门写成
  `spline(minecraft:overworld_amplified/offset)`，窗口用"surface∈[165,205] 的列"实测标定；
  不闸门的话，y=1400 的山会被整段削到 165。
- 代价：改地形 → 9216 基线要重新验收（D5），判据沿用 P3：`p50/p90/p99` 漂移 ≤6 格、`max` 下降 ≤20 格；
  只有表面在 `165..205` 的列会被刻（当前约 0.5%~2%，即需要 `gate` 足够窄）。
- 验收：`terrain_probe` CSV 增加"165 平台"统计——`surface∈[163,167]` 的列占比应等于被刻列（预期 0.3%\~2%），
  且全部落在 `gate` 窗口内；另在游戏内抽查 3 个村庄是否被刻槽切开（结构会有 terrain adaptation，但要眼见为实）。

**执行结果（2026-12-12，与上面的 `offset` 闸门不同）**

上面三条被实测否掉两条，实际接入的是另一套（细节与数据见 DEVELOPMENT 9.9）：

| 原方案 | 实测结论 | 实际做法 |
|---|---|---|
| `spline(overworld_amplified/offset)` 闸门 | ❌ `r=0.839` 但残差 ~190 格；反例：offset -0.748→地表 -1、-0.783→地表 -320 | 闸门改为 **y 方向窗函数**（0@120→1@140→1@172→0@210）+ 有界减法 |
| `min(current, bed_masked)` 硬河床 | ❌ 需要横向闸门才安全；加了 K 上限后 `min` 失效（实测只刻动 2/2304 列） | 不设河床，`carve = base − 0.02·mask·window`（只降不抬，`lerp` 坑结构上不存在） |
| 新建 `noise/issparkterrain_river.json` | ⚠️ 新噪声 id 在离线探针（`VanillaRegistries`）里解析不了 | 用自带参数的 `old_blended_noise`（xz 0.01 / y 0.001） |

2304 列结果：14 列（0.61%）位移 -1..-67 格，**4 列新淹没**，六项分布统计逐位不变。
9216 列正式验收：`min/p10/p50/p99/max` 全不变、`p90` 111→110.5（-0.5 格），
改变 41 列（0.44%）、其中 15 列新淹没——比原判据（0.3%\~2%）略低，原因见下。
根因级别的结论没变：全世界只有 1% 的列在海平面 ±20 格内，真正的修复属于 9.3/9.4（P2 之后）。

***

## P1.7 河流收尾（**规划，未批准**；不改高度分布）

**前提（硬约束）**：`overworld_amplified/{offset,depth,factor}`、`base_3d_noise`、`sea_level`、
`overworld/{continents,erosion,ridges}` 一律不动。任何子项如果必须动它们，立即停下单独申请——
那是 P2 的事，不是收尾。

**为什么需要 P1.7**：P1b 的验收网格 `spacing 128` 比河道还宽（实测河宽 60–96 格），
所以"41 列改变 / 15 列新淹没"是**欠采样**的结果；它能证明"基线零漂移"，但不能证明"河像河"。
P1.7 先把度量补上，再调参。

| # | 残留 | 现在的事实（实测） | P1.7 能否解决 |
| - | -- | --------- | --------- |
| 1 | 验收网格比河还宽 | 河宽 60–96 格，正式验收 spacing **128**，整条河可能落在采样点之间 | ✅ 换局部高分辨率网格 |
| 2 | 河岸陡 | `river_mask` 的过渡带只有 **16 格**（剖面 `0.92→0.00`），20 格深 → 45°+ 陡坎 | ✅ 拉宽 spline 过渡带 |
| 3 | 高度图不同步 | `initial_density_without_jaggedness` 未刻，`WORLD_SURFACE_WG` 与结构选址仍按旧高度 | ✅ 同步（唯一中等风险项） |
| 4 | 深度不可控 | 单列位移 = K 除以该列的密度斜率，实测 1–193 格；夹心列（基线 298/2304 列地表恰为 -1）被抹掉薄层 | ⚠️ 只能压上限，不能定目标深度 |
| — | 群系不对齐 | `river`/`frozen_river` 159 列 surface p90 -26、max 16，全在深海 | ❌ 属 P2（见 1.3 判据） |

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
  现在只有 0.44% 的列受影响，但 1.7.2 放宽带宽后受影响面积会变大。
- 做法：该字段的子树搬进 `issparkterrain/river_base_initial.json`，套**同一组**
  `river_mask` / `river_height_window` 与同一个 `K`。不新增噪声、不新增参数（所以没有新的标定负担）。
- 验收（三条全过）：
  1. `terrain_probe` 9216 列**逐位不变**（该字段不参与 `final_density`）；
  2. `density_column.py` 对 4 个河列打印 final / initial 的 topmost，差 ≤2 格（现状 20–190 格）；
  3. 局部网格里 initial 的 topmost 不得高于 final（否则水面会被"旧地表"逻辑填掉）。
- 回滚：单文件 `git checkout`（`noise_settings` 一行 + 一个 JSON），不影响 1.7.2/1.7.4。

### P1.7.4 河深上限（只压上限，不设目标深度）

- 事实：要把地表"拉到 165"需要高度信息，数据层没有；1.6 已证 `min(S,bed)` 必须配横向闸门。
  所以这里只做一件事：把"能刻掉的总高度"压小。
- 做法：`river_height_window` 从 `0@120 → 1@140 → 1@172 → 0@210` 收窄为
  `0@140 → 1@152 → 1@172 → 0@200`，理论上限从 90 格降到 60 格。
- 验收：扣除夹心列（`|Δ|>100` 且邻列位移为 0）后最大位移 ≤70 格；`p99` 漂移 0。
- 不做：不加大 `K`（只会放大夹心列的假位移），不给河床加目标 y（就是 1.6 被否的写法）。

### P1.7.5 写死"做不到"的两条（只改文档）

| 项 | 判据（已实测） | 结论 |
| -- | ------- | -- |
| 河道与 `river` 群系对齐 | river 群系 159 列 surface p90 -26 / max 16；扩大 weirdness 区间只会把陆地标成 river 且仍无高度信息 | 只能等 `depth` 相对化（9.7 / P2） |
| 目标河深（恰好拉到 165） | 密度域无高度信息；`min(S,bed)` 需横向闸门，1.6 已证不可行 | 放弃，只保留"上限" |

落点：README 已知限制 7、DEVELOPMENT 9.9 的"残留限制"，并在 9.9 写明 `river_mask` **与群系无关**
（JSON 不能写注释，只能写在文档里）。

### P1.7 验收汇总与顺序

| 子项 | 交付物 | 验收 | 风险 |
| -- | --- | -- | -- |
| 7.1 | `tools/river_segment.py` + 4 段局部 CSV | 4 处都报出簇/宽/深/坡 | 无（只读） |
| 7.2 | `river_mask.json` 调参 | 岸坡梯度 -50%、漂移 ≤1 格 | 低 |
| 7.3 | `river_base_initial.json` + `noise_settings` 一行 | topmost 差 ≤2 格、9216 逐位不变 | 中 |
| 7.4 | `river_height_window.json` 调参 | 扣除夹心列后最大位移 ≤70 格 | 低 |
| 7.5 | 文档 | 9.9 / README 两条"不做"写明 | 无 |

执行顺序：**7.1 → 7.2 → 7.4 → 7.3**（7.3 放最后：带宽定稿后同步高度图才有意义）。
每项单独提交，D5 不变；9216 列基线是硬门槛，`p50/p90/p99` 漂移 >1 格即回退。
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
- 记录基线：当前 9216 列 ≈ 573 s（≈ 62 ms/列），并记录 `size_horizontal=1`（当前值，
  见 `noise_settings`）下的时间。

### P3.2 只试两个低成本杠杆

1. `noise.size_horizontal` 1 → 2/4（插值 cell 变粗，密度函数调用量按立方下降）；
2. 若 P0 之后地物数量下降明显（大量空中尝试被省掉），记录其带来的附带收益。

判定：地形外观回归用 9216 列基线 + `analyze_surface.py` 的 `lambda`（spacing 16 才可信，§8.4）
双重把关；`p50/p90/p99` 漂移 > 6 格或 lambda 漂移 > 15% 即判失败，回退。

### P3.3 不做的事

- 不降 `height`（会推翻所有已验收的世界数据，收益/风险比不合格）；
- 不改 `final_density` 结构（9.3）。

***

## P4 工程化与发布（与 P0–P3 并行，不阻塞）

1. **`tools/smoke.py`（新增，CI 可跑）**
   - 全部 `tools/*.py` `py_compile`；
   - `src/main/resources/**/*.json` 逐个 `json.load(encoding="utf-8")`（顺带卡 BOM）；
   - 结构覆盖不变量：`structure/*.json` 里不得出现 `absolute: -27/-40..-20`；
   - `expand_density.py` 能解析全部引用（需要 `build/probe-cp.txt`，缺失则跳过并给出提示）。
   - CI 增加一步 `python3 tools/smoke.py`（不跑 9 分钟探针）。
2. **发布自动化**：`.github/workflows/release.yml`，`on: push: tags: ["v*"]` → 构建 + 上传 jar 到 Release
   （等价于本次手工 `gh release create`）。
3. **Mixin 评估（可选）**：`mineshaft` 的 `new BlockPos(..., 50, ...)`；如果 P0 之后玩家仍反馈废弃矿井过深，
   再写一个 `StructureStartMixin` 把 50 换成 `min_y + 114`。先出评估结论，不默认实现。
4. **文档**：P0/P1/P2 每完成一项，更新 `docs/DEVELOPMENT.md` §9 与 README 的"已知限制"，
   并把 `combine.md` §8 的开放项勾掉。

***

## 关键决策（执行时不再追问）

| 编号 | 决策                                                     | 理由                                                                                                    |
| -- | ------------------------------------------------------ | ----------------------------------------------------------------------------------------------------- |
| D1 | 地物高度按 `SURFACE=-228` 锚定、`k=2.236` 缩放，`below_top` 不动    | 与 §4.1 实测中位地表一致；`below_top` 语义本就相对容器顶                                                                 |
| D2 | 只改矿石/地下结构性地物，地表装饰一律不动                                  | 地表装饰已用 `WORLD_SURFACE_WG`，改了反而会沉                                                                      |
| D3 | P2 必须过"预测器三指标"才接入 `noise_router`                       | 9.7 已证明预测器不合格时是静默的地形灾难                                                                                |
| D4 | P3 只试 `size_horizontal`，其余不动                           | 唯一不改世界数据就能试的旋钮                                                                                        |
| D5 | 每阶段独立提交、独立验收；P2 失败则整段回退                                | 世界数据改坏很难回滚                                                                                            |
| D6 | `mineshaft`/`stronghold` 默认不动                          | Y 在代码里，Mixin 成本高于收益                                                                                   |
| D7 | P1a 只交付测量工具与结论，**不改世界数据**；P1b（参照 Wilds Regrown 刻槽）单独批准 | 实测 `r(surface, cont)=0.53 < 0.7`、海平面带 0 条 river，数据层改不出河；P1b 会动 `final_density` → 必须重验 9216 基线，风险等同 P2 |

***

## 执行顺序与验收汇总

| 阶段   | 交付物                                                               | 验收命令（本仓库可直接跑）                                                                |
| ---- | ----------------------------------------------------------------- | ---------------------------------------------------------------------------- |
| P0 ✅ | `tools/adapt_features.py` + 35 个 `placed_feature/*.json`          | `python3 tools/adapt_features.py`；`sh gradlew build`；基线复跑                    |
| P1a  | `tools/river_probe.py` + 文档（**不改世界数据**）                           | `river_probe.py --report` 复现六项数字；`git status` 无 `src/main/resources/**`；基线复跑 |
| P1b  | `issparkterrain/river_{mask,bed,carve}.json` + `final_density` 接入 | "165 平台"列占比与 gate 窗口吻合；基线漂移 ≤6 格；村庄抽查                                        |
| P1.7 ⬜ | 见 P1.7 章（`river_segment.py` + 3 处调参 + 文档，**不改高度分布**）            | 局部 33×33@32 四段：簇/河宽/河深/岸坡；9216 列漂移 ≤1 格                                        |
| P2   | 新 `surface_pred` + `climate_depth` 接入 + 三组 depth 带                | `--depth-scan`/`--biome-scan`；`execute if biome` 四点                          |
| P3   | `tools/perf_probe.py` + 一份结论（改或不改）                                | 基线 + `analyze_surface.py` 对比                                                 |
| P4   | `tools/smoke.py`、`release.yml`、文档                                 | `python3 tools/smoke.py`；打 tag 出 jar                                         |

环境注意（本容器已踩过，见 `combine.md` §5.4）：Java 直连下载会卡 0 字节，需 `curl` 预置发行版 +
`JAVA_TOOL_OPTIONS` 代理；探针要 `<project>/.gradle-home` 指向真实 Gradle 缓存；
JDK 25 可构建（`sourceCompatibility=21`）。
