# Wilds Regrown 参考研究（阶段 R）

> 目的：为 v0.4.0 的 G2（depth 归一）与 B2（浮空薄壳）找可借鉴的做法。
> **许可证：WRG 0.4.0 的 `fabric.mod.json` 写的是 `All right reserved`（保留所有权利），
> 因此本仓库不复制、不反编译转载其 Java 源码，也不重新分发其任何文件。**
> 下文只记录从发布产物中观察到的事实（类名、公开常量、数据包结构）与本仓库自己的实现方案。

## 1. 取样对象

| 项 | 值 |
|---|---|
| 项目 | Modrinth `wildsregrown`（project `L7LwKdb3`） |
| 版本 | `0.4.0-hotfix`（游戏版本 1.21.4，Fabric） |
| 文件 | `wildsregrown-0.4.0.jar`，19,263,921 B，19,596 个条目 |
| 类 | 934 个 `.class`，主要世界生成包 `com/wildsregrown/world`、`com/sipke` |
| 数据包 | `data/wildsregrown/worldgen/{biome,world_preset}`（只有 1 个空群系 + 1 个 preset） |

获取方式：Modrinth API `https://api.modrinth.com/v2/project/wildsregrown/version`，
CDN 分块并发下载后按 `Range` 重组并做 `zipfile.testzip()` 校验。

## 2. 它是什么架构

`data/wildsregrown/worldgen/world_preset/customwg.json` 把主世界换成自定义生成器：

```json
{"dimensions":{"minecraft:overworld":{"type":"wildsregrown:wrg_dimension",
 "generator":{"type":"wildsregrown:wrg_chunk","settings":"minecraft:overworld"}}}}
```

也就是说 **WRG 不用 density_function 数据包**：它替换了 `ChunkGenerator`，
世界生成在自己的代码里完成。观察到的生成阶段（类名即文档）：

```
HeightMapGenerator.apply()
  -> applyContinent() -> applyLandform() -> applyEcosystem()
  -> applyRivers() -> applyFlowErosion() -> distributeWater()
  -> biomeTransformers() / applySurfaceSmoother()
```

配套是 2D `HeightMap` 网格（`ChunkTile`/`Column`）+ `FastNoiseLite`；
仓库里还带三张 `heightmaps/*.jpg`（antartica/england/europa），说明部分世界直接以图片为高度场。

**结论：WRG 的做法无法作为数据包参数搬运到本仓库。** 本仓库的地形完全由
`noise_router` 的 density_function 决定，没有可插入自定义生成器的位置（也不应该为一个
参数问题换掉整条原版生成管线）。可借鉴的只有"思路"，见 §3。

## 3. 可借鉴的数值与思路（非源码）

### 3.1 海拔按容器比例分档（概念）

`com.sipke.api.categorization.Placement$Elevation` 的公开枚举常量是**占世界高度的比例**：

| 档位 | 比例 |
|---|---|
| mountain | 0.85 |
| highland | 0.70 |
| lowland | 0.50 |
| coast | 0.40 |
| sea | 0.15 |
| ocean | 0.00 |

`WorldConstants.worldHeight = 768`，海平面 `sea = floor(coast * 256) = 102`，
即**海平面在容器中约 13% 高度**（从底部算起约 22%）。

本仓库：`height=2048`、`sea_level=165`，海平面在容器中 `(165+512)/2048 = 33%`。
两者都满足"海平面明显低于 worldHeight 的中位"，但本仓库更高（G1 抬升的代价）。
这条只用于**核对我们的分档是否合理**，不参与实现。

### 3.2 河道是 2D 图，不是 3D 横带（关键思路）

WRG 的河流由 `RiverNode`/`RiverBasin`/`BuildRivers`/`FilterRivers`/`BufferRiverGraph`
构成一张**平面上连通的图**，宽度/深度由汇流量（`RiverConstants.volumeMod`、
`growthRate`、`nodeDistance` 等公开静态字段）决定，最后在 `distributeWater` 阶段
按高度场把水灌进低洼处。

对比本仓库现状（v0.4.1 之前）：`issparkterrain/river_height_window` 是一个**绝对 Y 的横带**
（140..200 之间权重 1，之外为 0），`river_carve_term` 以 `-0.02` 的幅度在整个横带上削减密度。
后果有两个：G13 的浮空薄壳（地表高于 200 的列被横带削掉一层），以及 v0.3 抬升地表后
**绝大多数 river 群系（地表 −66..337）都落在窗口外**，刻槽实际不起作用。
**这也是 B2/G9 的直接依据：刻槽门控必须相对地表，而不是绝对 Y。**

### 3.3 "水面由高度场决定"而不是"3D 密度刻槽"

WRG 先用 2D 高度场决定哪一列低于水面，再把水填到 `sea`。
本仓库没有 2D 高度场可写（只有 `WORLD_SURFACE_WG` 与 density_function），
但 density_function 自己就能给出"离地表多近"：`overworld_amplified/sloped_cheese`
（已被 `cache_once` 包裹）的**零交叉就是本地地表**，|值| 越小越靠近地表。
v0.4.2 因此把 `river_height_window` 换成 `river_surface_window = spline(|sloped_cheese|)`
（≤0.002 权重 1、≥0.012 归零），刻槽只作用在地表上下约 5 格内，且**与海拔无关**；
`sloped_cheese` 同时被 `river_base` 引用，`cache_once` 让额外引用不重复求值。
这比 `surface_pred` 的 527 格误差可靠，也不需要额外的 2D 高度场。

### 3.4 侵蚀在最后一步

WRG 在河流之后跑 `applyFlowErosion`，把坡度削平。本仓库对应的是
`overworld_amplified/factor` 与 `sloped_cheese` 的 `quarter_negative`，
G5 已实测"重调只会破坏现状"，因此**不动**。

## 4. 对本仓库 v0.4 的落点

| 阶段 | 采用 | 依据 |
|---|---|---|
| A2（G2） | 不改 `depth` 函数的结构，改 `dimension/overworld.json` 里 `deep_dark`/`lush_caves`/`dripstone_caves` 的 `depth` 参数区间，使 deep_dark 顶端相对地表上移；用 `--biome-scan` 逐档验证 | §3.1 的比例分档说明"绝对 Y 反推"不可行，改群系区间不改变地形密度（比改 depth 函数风险低一个量级） |
| B2（G13/G12） | `river_height_window` 的绝对 Y 换成 `river_surface_window = spline(|sloped_cheese|)`（v0.4.2），刻槽只削地表上下约 5 格；另加 `ShellCleaner` 清理生成后薄盖 | §3.2、§3.3 |
| B3（G9） | 保持 `river_mask` 的 `|ridges|` spline 口径；刻槽窗口改为相对地表后，river 群系在各海拔都能被刻到（宽度/贴合实测见 DEVELOPMENT 9.12） | WRG 的图算法无法搬运；v0.4.1 的绝对窗口让多数 river 群系落在窗口外 |

## 5. 未采用 / 明确不做

- 不引入自定义 `ChunkGenerator`（与远距离 LOD、DH/Voxy 兼容性冲突，且改动面远大于收益）。
- 不复制 WRG 的任何 Java 类、常量表或数据文件（许可证为 ARR）。
- 不使用其 `heightmaps/*.jpg`（版权 + 与本仓库 seed 地形不一致）。
