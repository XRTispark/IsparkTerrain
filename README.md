# IsparkTerrain

Minecraft **1.21.4** Fabric 模组，提供超高、超大尺度的地形：**2048 格高度容器**，山峰可达 Y≈1500。
v0.5.0 起主世界由完全自定义的 `issparkterrain:heightmap` ChunkGenerator 生成，地形参数全部写在
`dimension/overworld.json` 里，改 JSON 就能完整重塑大陆、山脉、河流、洞穴与表层。

> 本项目**只发布 mod（jar）**，不提供独立数据包。所有世界生成数据随 jar 分发。

> **要接着开发？** 先读 [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md)。它记录了完整的
> 参数快照、已验证的 API 契约、8 个走过的坑、以及剩余工作（Phase 4 地形精修）的具体起点。
> 本 README 面向使用者。

> **在线主页**：[xrtispark.github.io/IsparkTerrain](https://xrtispark.github.io/IsparkTerrain/)

## v1.2.0 更新（2026-12）

修复山顶不拟真、河流从山顶发源的问题：

- **多角峰与山脉**（`landform.peaks`）：低频山脉掩码把山体连结成山脉；3 组旋转/偏移的 ridged
  噪声叠加成多个角峰与刃脊，不再是一根细长直脊；`peak_base=0.6` 提供宽阔山体基座。
- **冰斗与 U 型谷**：`cirque_*` 在高处侵蚀出冰斗洼地；`valley_*` 切出平底、陡壁的 U 型谷。
- **雪层随高度增厚**（`surface.snow_depth=12`、`snow_depth_scale=90`）：雪线 620 以上每升高
  90 格雪层加厚 1 格，最高 12 格；雪线以下保持 1 格（旧行为）。
- **河流不再从山顶发源**（`rivers.source_height=380`、`source_fade=240`）：河流掩码在 380–620
  格之间逐渐淡出，620 以上不再刻槽/灌水。
- **设置页**：`Landform` 组新增 `peaks` 16 项参数；`Rivers` 新增源头 2 项；`Surface` 新增雪厚 2 项。
- **兼容**：`peaks` 代码缺省 `enabled=false`，河流源头默认关闭，雪厚默认 1；旧存档 9216 列逐格
  **exact 100%**。
- **离线验收**（seed 12345，96×96@128）：陆地 44.7%，p50 154.7 / p90 435.4 / p99 1180.0 /
  max 1417.5；坡度 p90 3.48（旧 3.66），steep(>2/格) 25.6%（旧 27.7%）；海岸带山体掩码 0.00%。
  密集窗口（64×64@16）中 >1100 高峰 14 个（旧 8 个），>900 高地区域连成 1 个整体（旧 5 个孤立块）；
  海拔 >620 的河流掩码 >0.35 占比 **0.00%**（旧 2.44%）；雪层最大厚度 9 格。
- **验证**：`gradlew build`、`check_mixins`（13 mixins）、`smoke --skip-expand` 全部通过。
  本机无 GPU，游戏内观感与设置页未实机。

## v1.1.0 更新（2026-12）

优化地形起伏与坡度，避免山脉直插深海：

- **三段式海岸剖面**（`landform.coast`）：深海平原（-420）→ 大陆架斜坡 → 海岸台地（海平面）
  → 陆地基准（230）；默认 `shelf_width=0.27`，大陆架起点正好落在 `deep_ocean` 群系边界
  （`continent=-0.25`），深海仍保持平坦洋底。
- **山体离岸缓冲**：`inland_width=0.14` + `mountain_margin=0.14`，山体掩码从海岸线后
  `continent=0.16` 才开始，到 `0.30` 达到满幅；丘陵在海岸线附近用 `hill_ramp=0.22` 平滑淡入。
- **起伏与尖峰限制**（`landform.relief`）：8 邻域环平均平滑（`radius=4, smooth=0.45`）+
  相对邻域环的尖峰限幅（`max_slope=4.0`），削减块级锯齿和针状尖峰。
- **高频 octave 降权**：打包 JSON 的 `continents` 调为 `octaves=4, persistence=0.5`，
  `landform` 调为 `octaves=4, persistence=0.45`、`mountain_full=0.30`。
- **设置页**：`Landform` 组新增 10 个参数（coast / relief 全部可调），仍只对新建世界生效。
- **兼容**：新字段代码缺省 `enabled=false`，打包 JSON 显式 `true`；旧存档缺字段走原算法，
  9216 列逐格 **exact 100%**。
- **离线验收**（seed 12345，96×96@128）：陆地 44.7%，p50 154.7 / p90 471.7 / p99 1144.7 /
  max 1457.2；坡度 p90 3.66（旧 6.25，-41%），steep(>2/格) 27.7%（旧 46.8%，-41%）；
  海岸带（`uncarved < sea+60`）`mountain_mask>0.05` 占 **0.00%**（旧 3.69%），
  `mountain_mask>0.05` 的最小 `continent` 为 0.181；深海最高列 -419.8。
- **验证**：`gradlew build`、`check_mixins`（13 mixins）、`smoke --skip-expand` 全部通过。
  本机无 GPU，设置页与游戏内观感未实机。

## v0.8.0 更新（2026-12）

新增**模组设置页**，把原先只能靠 `-D` 系统属性调的参数搬进 GUI，并持久化到
`config/issparkterrain.json`：

- **运行时组**（改完下一帧/下一区块生效）：云层高度、薄壳清理、河群系改写、deep_dark 归一、
  surface 缓存上限、deep_dark 深度。
- **地形组**（共 48 项，**仅新建世界生效**）：`overworld.json` 的 `generator.settings` 数值与开关
  （world / continents / landform / rivers / caves / surface / deep_dark）。已存在世界不受影响，
  因为它把自己的设置存在 `level.dat` 里。
- 入口：装 Mod Menu 时从模组列表进入；没有 Mod Menu 时用客户端命令 `/issparkterrain config`。
- 配置优先级：显式 `-Dissparkterrain.*` 系统属性 > `config/issparkterrain.json` > 内置默认，
  原有启动参数与回归脚本行为不变。
- 专用服务器：世界生成在服务端，请直接编辑服务器端 `config/issparkterrain.json`。

## v0.7.1 更新（2026-12）

- 主世界云层抬到 **Y=1024**：1.21.4 的 `dimension_type` 没有 `cloud_height` 字段（1.21.6 才加入），
  因此由客户端 Mixin 覆盖 `CloudRenderer.render(...)` 的 `cloudHeight` 参数；只对
  `min_y=-512 && height=2048` 的维度生效，下界/末地保持原版。
- 可用 `-Dissparkterrain.cloudHeight=<float>` 调整，`0` 关闭覆盖（回到原版 Y≈192）；
  客户端启动日志打印 `Cloud height override: 1024.0 (property issparkterrain.cloudHeight)`。
- `fabric.mod.json` 的 `suggests` 增加 `iris`；Iris/Oculus 与 shaderpack 自带云的说明见
  [docs/COMPAT.md](docs/COMPAT.md#光影--iris--oculus)。
- 未实机验证渲染效果（本机无 GPU）；回归 `build` / `check_mixins` / `smoke` 全部通过。

## v0.7.0 更新（2026-12）

把表层材质从"群系路径字符串匹配"重构为**代码层地形类型注册表** `issparkterrain:terrain_type`：

- 53 个主世界群系各自注册一个 `TerrainType`（id、`TerrainCategory`、`SurfaceKind`、雪线策略），
  启动日志输出 `Registered 53 terrain types (53 / 53 overworld biomes)`。
- `HeightmapChunkGenerator.buildSurface()` 改为查注册表，不再用 `path.contains(...)` 硬编码；
  新增/模组群系走 `defaultFor()` 推导并缓存，不写入已冻结的注册表。
- 行为保持：53 个群系的表层规则与 0.5.1 逐群系比对一致；寒冷群系显式注册为 `SNOW`，
  与原先由温度触发的雪面等价。
- 不改高度场、河流、洞穴算法，也不注册 Minecraft `Structure`（`/locate structure` 行为不变）。

新增文件位于 `src/main/java/com/isspark/terrain/worldgen/terrain/`。

## v0.5.1 更新（2026-12）

修复 v0.5.0 发布后发现的两个洞穴问题，并增强洞穴与特殊群系的现实观感：

- **洞穴不再被水灌满**：水面只填地表以上（海洋/河流/低洼盆地），洞穴默认留空气；新增
  `caves.aquifers`（默认关闭）生成少量地下水，`caves.legacy_flooded` 保证 0.5.0 旧世界
  边界行为不变。基岩层也不会再被洞穴挖穿。
- **洞穴群系生效**：放宽 `lush_caves`/`dripstone_caves` 气候参数，并增加洞穴群系 pass，
  把繁茂/滴水石群系写入真实洞穴空气；实测 130 个 full 区块中 `lush_caves` 14,488 格、
  `dripstone_caves` 563 格，洞穴里能看到苔藓、杜鹃、发光地衣和滴水石。
- **特殊地表**：蘑菇岛用菌丝、恶地用红沙+陶瓦、原始云杉/松林用灰化土。
- **回归工具**：`python3 tools/check_caves.py --world run/world-hm`，门槛为高地洞穴水
  占比 <1%、底部非基岩 0、洞穴群系 >0。

实测（seed 12345，130 个 full 区块）：高地（地表>200）y<150 的空气 2,514,587 格、
水 369 格（0.015%）；底部非基岩 0；`check_caves: PASSED`。

## v0.5.0 更新（2026-12）

主世界换成**完全自定义的 `issparkterrain:heightmap` ChunkGenerator**：地形不再由原版
`noise_router` 决定，而是由 `dimension/overworld.json` 里一套可序列化参数生成。改 JSON 就能
完整重塑地形，不需要改 Java。

| 验收项 | 结果 |
|---|---|
| 自定义地形生成函数 | `HeightmapChunkGenerator`（`src/main/java/com/isspark/terrain/worldgen/heightmap/`）：2D 大陆 → 山脊 → 扭曲河网 → 3D 洞穴 → 群系/表层，全部自己算；`fillFromNoise`/`buildSurface`/`getBaseHeight`/`getBaseColumn`/`createBiomes` 共用同一列模型 |
| 高自定义能力 | 参数覆盖 min_y/height/sea_level、大陆频率/洋底/陆地高度/丘陵、山脊频率/幅度/起始大陆度/侵蚀、河宽/河深/扭曲/山地衰减、洞穴 cheese/spaghetti/地表净空、表层方块与厚度/雪线/陡坡露石、deep_dark 深度；完整参考见 [docs/HEIGHTMAP-GENERATOR.md](docs/HEIGHTMAP-GENERATOR.md) |
| 可完整重塑 | 9216 列实测：默认 p50 -200 / p90 586 / max 1299；`alpine` p90 1512 / max 1520；`archipelago` p50 -496 / 陆地 10.2%。同一 seed、只改 JSON |
| 游戏内正确性 | 离线探针 vs 游戏内逐列解码：1089 列 p50 差 0、100% 在 ±1；河流水面/河床沙、river 群系、deep_dark 地表-221、stronghold/mineshaft 均实测 |
| 性能 | 新区域 81 区块 65.2 s ≈ **0.80 s/区块**（v0.4 同口径 2.99 s/区块） |
| 真实物理 Pro | 见 [docs/COMPAT.md](docs/COMPAT.md)：自定义生成器是高度图地形，天然无浮空薄壳；近地表 8 格不挖洞；服务端建议 `-Xmx4G` |

验证工具：`python3 tools/heightmap_probe.py --grid 96 --spacing 128 --seed 12345`。
退回原版噪声管线的方法见 [docs/HEIGHTMAP-GENERATOR.md](docs/HEIGHTMAP-GENERATOR.md) §8。

## v0.4.2 更新（2026-12）

补齐 v0.4 唯一遗留的 **G9（河宽）**，并把真实物理 Pro 写进兼容声明。

| 项 | 内容 |
|---|---|
| 河宽（G9） | 根因是刻槽门控用的是**绝对 Y**（`river_height_window` 140..200）：G1 抬升地表后，river 群系的地表中位只有 48、p90 337，绝大多数落在窗口外，4 段抽样里 2 段完全没有被刻到。改为**相对地表**的 `river_surface_window = spline(\|sloped_cheese\|)`（≤0.002 权重 1、≥0.012 归零），`sloped_cheese` 本来就被 `cache_once` 包着，额外引用不重复求值 |
| 群系贴合 | 掩码 `\|ridges\|` 与 river 群系的 `weirdness+depth` 在 9216 列上有 **97.9%** 一致，差的 7 列（5 plains / 2 ocean）会把贴合拉到 99% 以下。新增 `RiverBiomeMarker`：`fillFromNoise` 之后按同一掩码把被刻列的表层群系改写为 `river`/`frozen_river`（按温度选），surface rules 因此也铺河床材料 |
| 实测 | 4 段 33×33@32 控制组 Δsurface：刻槽带宽 **p50 64 / 64 / 32 / 64**（目标 60–120），被刻列群系贴合 **100%**；17×17@32 另一处 p50 80 / p90 118。游戏内 256 区块解码：735 个被刻列 **735/735 = 100%** 为 river 群系 |
| 回归 | 9216 列分布不变（p50 −1 / p90 425 / p99 774 / max 1400）；`deep_dark` 仍为 p50 −223 / 展布 3；同一窗口浮空薄壳 2.48%（不刻槽对照 2.57%，`ShellCleaner` 照常清理）；性能同口径 72 区块 forceload **202.4 s**（v0.4.0 A1 实测 215.5 s，无回退）；144 区块 forceload 291 s = 2.02 s/区块 |
| 开关 | `-Dissparkterrain.markRiverBiomes=false` 关群系改写；`river_surface_window` 随数据包生效 |

真实物理 Pro 的适配见 [docs/COMPAT.md](docs/COMPAT.md)：`suggests` 已声明 `physicsmod`，
文档写明 2048 容器下需要放宽的最大落差/区块物理范围。

## v0.4.0 更新（2026-12）

这一版解决三件事：**生成速度**、**浮空薄壳/薄皮**、**兼容性声明**。

| 项 | 内容 |
|---|---|
| 性能（F1） | 服务端 JFR 定位到真正热点：含水层为每个区块扫描 5×5 区块邻域内的世界列（每列从 y=1536 下扫 ~190 步），同一列被相邻区块重复计算。改成按 `RandomState` 的 (x,z)→surface 共享缓存（有密度混合时自动禁用）：**出生点 150.4 s → 118.8 s（-21.0%）**、**72 区块 forceload 304.8 s → 215.5 s（-29.3%）**，命中率 90.2%。正确性实测：153 113 次实算 / 18 642 列，同列重复 134 471 次，值冲突 **0** |
| 浮空薄壳（G13/G12） | 薄壳来自 `base_3d_noise` 自身悬垂，不是刻槽。新增 `ShellCleaner`：`fillFromNoise` 之后把海平面以上、与底床断开 ≥8 格的薄段清掉。9216 列口径 gap≥8 浮空段 **0.27% → 0.02%**、薄皮 **0.52% → 0.17%**；8000 列区域解码复核浮空段 **0 列** |
| 内部水腔（G10/G11） | 同一次清理后，浮空"屋顶"下的水腔 0 列（0.00% ≤ 0.05%）；新口径浮空段 0.00%（≤2%） |
| 兼容（A5） | `fabric.mod.json` 的 `suggests` 增加 `distanthorizons`/`voxy`/`physicsmod`；新增 [docs/COMPAT.md](docs/COMPAT.md)（DH/Voxy 未实机，本机无 GPU，已写明 2048 容器需要调的配置） |
| 深暗层（G2） | 群系参数定不住 `deep_dark` 顶端（由 climate 竞争决定，实测 −528/展布 399）。新增 `BiomeDepthNormalizer`：`fillFromNoise` 之后按实心方块读出本地地表，把 `deep_dark` 带重锚到 `地表 − 221`。游戏内 338 区块 / 2304 个深暗列解码：`(顶端 − 地表)` **p50 −223、展布 3**（目标 −221±25 / ≤100） |
| 开关 | `-Dissparkterrain.surface.cache=0` 关缓存、`-Dissparkterrain.cleanShells=false` 关薄壳清理、`-Dissparkterrain.normalizeDeepDark=false` 关深暗层归一，均可退回原版行为 |

~~未达标项~~ G9 已在 v0.4.2 解决（见上）；**G2** 也已解决（见上表）。详见 [docs/OPEN-GAPS.md](docs/OPEN-GAPS.md)。

## v0.3.0 更新（2026-12）

这一版把"地表几乎全在地下"这个最大的观感问题处理掉了，并补齐结构定位与瀑布。

| 项 | 内容 |
|---|---|
| 高度（G1） | `depth` 按新档位 `--target g1` 重拟合：p50 **-228 → -1**、p90 111→425、p99 646→774、max 1470→1400；`-103..102` 带占 41%，陆地（>165）7.6%→**24.2%**，`<-400` 从 20.6% 降到 0.1% |
| 地物 | 35 个 `placed_feature` 按地表 p50=0 重锚（`k=4.03`），矿石铺满地下体积 |
| 结构（G6） | 矿井/要塞 Y 改成"本地地表下 40 / 96 格"：`moveBelowSeaLevel` 在 2048 容器里会把结构撒到地下数百格，现由 Mixin 接管。实测矿井 384..408（地表 440）、要塞 39..69（地表 122） |
| 恶地（崩溃修复） | `SurfaceSystem.getBand` 的黏土带下标在 y < -192 时越界，恶地区块生成直接崩服；改为 `floorMod` 后正常 |
| 高度图（G3） | `initial_density_without_jaggedness` 改为直接引用 `river_carve`：`WORLD_SURFACE_WG` 与真实地形逐格一致（原差 490 格） |
| 河流（G7） | 刻槽掩码改用与 `river` 群系同源的 `|weirdness|` + `continentalness`，被刻的列必然落在 river 群系内 |
| 瀑布（G8） | 新增 `issparkterrain:waterfall`：崖壁上有连续水柱，不再是"干台阶 + 水潭" |
| 工具 | `fit_quantile --target g1`、`perf_probe --variant`、`column_surface` 过滤植被并核对列数 |

完整证据与验收表见 [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) 9.10。

## v0.2 更新（2026-12）

**改动**

| 项 | 内容 |
|---|---|
| surface_rule | 10 处 `anchor.absolute` 按海平面比例重锚：`newY = round(165 + (oldY - 63) × 5.3333)`；沼泽水面回到 165，恶地分层落在 224 / 346 / 1194 |
| 结构 | `ancient_city` → `above_bottom 37`、`trial_chambers` → `above_bottom 24..44`；新增 `tools/adapt_structures.py`（可重复生成覆盖文件） |
| 生物群系 | `lush_caves [0.04, 0.5]`、`dripstone_caves [0.13, 0.5]`、`deep_dark [0.42, 0.84]`，按地下厚度比例（×0.42）重标定 |
| 数据 | 去掉 `dimension/overworld.json` 的 UTF-8 BOM |
| 工具 | 探针改为按 `JAVA_HOME`/`PATH` 找 JDK（跨平台）；`density_column.py` 新增 `--depth-scan` 与 `--biome-scan` |
| 工程 | 新增 MIT [LICENSE](LICENSE) 与 [.github/workflows/build.yml](.github/workflows/build.yml)（Temurin 21 构建） |

**产物变更**

- `build/libs/issparkterrain-0.3.0.jar` 新增 `data/minecraft/worldgen/structure/{ancient_city,trial_chambers}.json`
  与 `LICENSE_issparkterrain`；jar 内共 21 个世界生成 JSON，其中 **18 个接入**、
  3 个是**未接入**的实验密度函数（见下）。
- 容器、海平面、密度函数与全量基线**未变**（结构/群系改动不参与 `final_density` 采样）。

**本分支相对 v0.2 的增量**

`data/minecraft/worldgen/density_function/issparkterrain/{biome_continents,surface_pred,climate_depth}.json`
是"让 `depth` 相对局部地表"的实验路线。**当前未接入**——`noise_router.continents` / `depth`
仍指向原版 `overworld/continents` 与 `overworld_amplified/depth`，因为实测 `surface_pred`
对陆地系统性低估约 527 格（1024 列采样里陆地仅 63 列、`|err|<32` 命中 0%）。接入前必须重拟合。
详见 [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) 9.2。

**验证成果**

- 全量基线复现：`min -471 / p50 -228 / p90 111 / p99 646 / max 1470`，ceiling 96.8%。
- 全新世界游戏内：古城深板岩砖在 -470..-499、无水火；试炼密室 -456..-475、9 区块内 lava 数为 0；
  村庄 y 164..173、前哨 164..181 未下沉；`deep_dark` 只在 -500..-475、`dripstone_caves` 在 -500..-450，
  地表群系（plains/desert）仍在 y=165。
- 残留限制：depth 函数的横向噪声与地下梯度同量级，`deep_dark` 顶端实测约 -460（详见 DEVELOPMENT 9.2）。

## 构建

需要 JDK 21。本地工作副本里已放好一份（`toolchain\java-runtime-delta`，OpenJDK 21.0.7），
**不需要安装 JDK、也不需要设置任何环境变量**。Linux/CI 上则用 `JAVA_HOME` 指向任一 JDK 21：

```bash
export JAVA_HOME=/path/to/jdk-21
sh gradlew build          # 产物：build/libs/issparkterrain-0.3.0.jar
```

Windows 若 `toolchain\` 为空，也可以直接用 Minecraft 自带的运行时：

```powershell
$env:JAVA_HOME = "$env:APPDATA\.minecraft\runtime\java-runtime-delta"
$env:PATH = "$env:JAVA_HOME\bin;$env:PATH"
```

```powershell
.\gradlew.bat build          # 产物：build\libs\issparkterrain-0.3.0.jar
.\gradlew.bat runClient      # 本地测试
.\gradlew.bat runServer      # 服务端测试（需 run/eula.txt）
```

所有依赖缓存、临时文件和 JDK 都放在仓库目录内（`.gradle-home\`、`.tmp\`、`toolchain\`，
共约 1.1 GB，都在 `.gitignore` 里，不入库），不会写入 `C:\Users\...`。
裸克隆没有这三者时，`gradlew` 会退回用 `JAVA_HOME` / `PATH` 上的 JDK 与机器级 Gradle 缓存，
也可以手动补：`toolchain\` 放一份 JDK 21，首次构建会把缓存下载到 `.gradle-home\`。
想改回机器级缓存就 `set ISSPARK_USE_GLOBAL_CACHE=1`。

### 若首次构建卡在下载 Minecraft jar

Loom 的下载器是单连接、固定 content-length，网络不稳时会报
`DownloadException: bytes received: N of M`。用附带的并行下载器预置缓存即可
（分块 Range + SHA-1 校验，实测 ~1.7 MB/s）：

```powershell
python tools\fetch_mcjars.py --threads 16
```

### 若 `:downloadAssets` 卡住

Loom 拉取资源索引时同样会断流。用 `tools/fetch_assets.py` 预置全部 4041 个资源对象
（每个对象一次独立短命 curl，绕过 Windows schannel 长连接挂死问题）：

```powershell
python tools\fetch_assets.py
```

## 地形实现

### 1. 容器与海平面

| 项 | 值 |
|----|----|
| `min_y` | **-512** |
| `height` | **2048**（世界顶 Y=1535） |
| `logical_height` | 2048 |
| `sea_level` | **165** |

Minecraft 硬约束：`min_y + height ≤ 2032`，`height ∈ [16, 4064]`。
`-512 + 2048 = 1536` 满足；`-512/2560` 会被拒（"min_y + height cannot be higher than: 2032"）。

### 2. 为什么不能只改 height

**容器高度和地形高度是两回事**。把 `height` 改大只会让区块变高，
地形本身仍停在密度函数里**硬编码的绝对 Y**，多出来的空间永远是空气。

纯仿射缩放（2048/384 = 5.33 倍）也不行：只拉伸 Y、水平不变，
山体会变成垂直墙——实测 45.4% 的相邻列坡度 >45°（原版 0.0%）。

### 3. 参照 Wilds Regrown 的统计特征

目标不是复制它的代码（**All-Rights-Reserved，不可复制**），
而是 clean-room 复现它的**地形统计特征**：

| 指标 | Wilds 目标 | 本模组实测 |
|------|-----------|-----------|
| p50（占容器高） | 14.0% | **13.9%** |
| p90 | 31.5% | **30.4%** |
| p99 | 59.5% | **56.5%** |
| 陆地占比（≥海平面） | 7.9% | **7.6%** |
| 特征波长 λ | 88–208 格 | **80–160 格** |
| 最高点 | 77.4% | 71.8%（薄尾部 2 列越顶，被顶部 fade 兜住） |

实测剖面（种子 12345，96×96 网格 @128 格，9216 列，`min_y=-512 height=2048`）：
v0.2 基线 `p50 -228 / p90 111 / p99 646 / max 1470`；
**v0.3.0：`p50 -1 / p90 425 / p99 774 / max 1400`**（G1 中度抬升，见 9.10）。

### 4. 三个关键机制

**(a) 分位数映射（`overworld_amplified/depth`）**

线性 `bias/k` 只能平移缩放，改不了分布形状。原版密度函数里
`y = min_y + (1.5 + offset) × height / 3` 是**线性**的，所以把 depth 改写成
`add(y_clamped_gradient(…), spline(coordinate="…/offset", points=[…]))`
——单调 spline 保序，节点值直接就是答案，一轮线性残差校正即收敛。

**(b) 熔岩线重锚（Mixin，必需）**

原版 `NoiseBasedChunkGenerator.createFluidPicker` 把熔岩线**硬编码在 y=-54**。
在 `min_y=-512` 的容器里这意味着 -512..-53 这 **458 格全是熔岩**，
65% 的海洋列海床低于 -54 → 海底变熔岩湖。

本项目用 `NoiseBasedChunkGeneratorMixin` 把熔岩线改为 `min_y + 10`（= -502），
与原版"距世界底 10 格"的语义一致。这是原版硬编码，**无法用数据文件修正**。

**(c) 噪声尺度重调**

`overworld/base_3d_noise` 的 `xz_scale`/`y_scale` 与气候噪声
（`continents`/`erosion`/`ridges` + `shift_x`/`shift_z`）的 `xz_scale`
按 2048 容器重算，使特征波长落在 Wilds 区间。

### 5. surface_rule 绝对 Y

原版 `deepslate` 规则用 `{"absolute": 0}`..`{"absolute": 8}`。
在 `min_y=-512` 容器里会让底部 512 格全变深板岩。
已改写为 `{"above_bottom": 64}` / `{"above_bottom": 72}`，保持原版层厚。

## 工具链

| 脚本 | 用途 |
|------|------|
| `tools/regen_worldgen.py` | 从原版 jar 重新生成全部世界数据（支持预设与任意高度） |
| `tools/terrain_probe.py` | 离线采样真实 `final_density`，输出分位数与垂直剖面 |
| `tools/expand_density.py` | 内联密度函数引用（探针必需，见下） |
| `tools/fit_quantile.py` | 分位数映射拟合：把剖面拉到目标分布 |
| `tools/tune_shape.py` | 噪声尺度变体扫描（A–O） |
| `tools/analyze_surface.py` | 从 CSV 计算 p50/p90/p99、land%、steep%、λ |
| `tools/read_world.py` | 读 Anvil 区块高度图（OCEAN_FLOOR） |
| `tools/column_surface.py` | 直接解 `block_states` 取岩石面（绕过冰/雪/结构污染） |
| `tools/cmp_csv.py` | 按 (x,z) join 两个 surface CSV 并统计差异 |
| `tools/density_column.py` | 逐 Y 打印单列密度；`--depth-scan` 采样 depth 路由，`--biome-scan` 统计各高度实际群系 |
| `tools/adapt_structures.py` | 把无 heightmap 投影的地下结构重锚到容器（预览 / `--apply`） |
| `tools/rcon.py` / `tools/rcon_long.py` | RCON 客户端（后者为长耗时命令准备，1800s 超时） |
| `tools/render_map.py` | 把 surface CSV 渲染成俯视 PNG（需要 Pillow） |
| `tools/fetch_mcjars.py` | 并行分块下载 Minecraft jar |
| `tools/fetch_assets.py` | 并行下载游戏资源 |
| `tools/smoke.py` | 秒级自检：`py_compile` 全部工具、68 个 JSON 查 BOM/解析、结构 Y 不变量、classpath 无缺失、`expand_density` 全解析（CI 已接入） |
| `tools/perf_probe.py` | 计时基线：`expand` + 探针分段耗时、`ms/列`、子进程峰值 RSS，输出 CSV（`--repeat` 取中位数） |
| `tools/river_segment.py` | 河段分析：绝对口径（簇/宽度/水深/岸坡）+ `--control` 对照口径（Δsurface 邻列跳变 = 湿崖壁）+ `--auto-sites` 自动选址 |

### 验证地形高度

```powershell
.\gradlew.bat printProbeClasspath
python tools\expand_density.py --settings src\main\resources\data\minecraft\worldgen\noise_settings\overworld.json --out build\expanded.json
python tools\terrain_probe.py --settings build\expanded.json --min-y -512 --height 2048
```

> ⚠️ `expand_density.py` **不能省**，`--min-y`/`--height` **必须显式传**
> （默认是 -128/640）。探针离线运行，密度函数引用（如 `minecraft:overworld/depth`）
> 会解析到**原版**数据而非本模组覆盖值，测出来的是原版地形且不会报错——
> 会静默给出错误结论。

### 游戏内对账

```powershell
# 1. 启动服务端，forceload 窗口（上限 256 区块），save-all flush
python tools\rcon_long.py "forceload add 3056 -3088 3311 -2833"
python tools\rcon_long.py "save-all flush"

# 2. 从区块 block_states 直接提取岩石面（绕过被冰/雪/结构污染的高度图）
python tools\column_surface.py --world run\terrain2048 --grid 32 --spacing 16 ^
    --origin-x 3056 --origin-z -3088 --csv build\rock_mtn.csv

# 3. 与离线探针同窗口比对
python tools\terrain_probe.py --settings build\expanded.json --min-y -512 --height 2048 ^
    --grid 32 --spacing 16 --origin-x 3056 --origin-z -3088 --csv-out build\probe_mtn.csv --quiet
python tools\cmp_csv.py build\probe_mtn.csv build\rock_mtn.csv probe rock
```

对账结果（排除 10 个被试炼密室结构占用的列）：314 列中
exact 29.0%、±2 格内 46.2%、**±8 格内 95.5%**，diff p50 -3。
说明离线探针与游戏内生成一致。

## 已知限制

1. **性能**：离线实测 **58.8 ms/列**（9216 列 / 541 s，峰值 463 MB）。分段（`perf_probe --variant`）：
   `river_carve`（基础地形 + 刻槽）61.1 ms/列、洞穴 13.9、合起来 66.6 → **92% 在基础地形树**。
   游戏内生成新区块明显比原版慢，正常游玩（小视距）影响小得多。
2. **结构**：`ancient_city` / `trial_chambers` 走数据层 `above_bottom`；`mineshaft` / `stronghold`
   的 Y 在代码里，且最终位置由 `StructurePiecesBuilder.moveBelowSeaLevel` 的随机区间决定
   （区间随容器高度放大，2048 容器里会深达数百格），v0.3 用 Mixin 把结构顶端钉在
   "本地地表下 40 / 96 格"。游戏内实测：矿井 384..408（地表 440）、要塞 39..69（地表 122）。
3. **生物群系**：三组洞穴/深暗 depth 带随地表上移，`deep_dark` 顶端实测 **-360**
   （目标 -221，仍差 139；根因是 depth 用绝对 Y，单场重拟合 R²≤0.28 已判死）。
   极高海拔（y > 400）仍是原版气候群系。
4. **顶部 fade**：`final_density` 在 Y=1451 起淡出，但 G1 后 max=1400、顶部 32 格 0 列，
   fade 实际不生效，没有削顶。
5. **`overworld_amplified/{factor,offset}`**：仍是原版巨型 spline，未做尺度重调；
   实测坡度剖面（p90 1.45、>45° 17.1%）与 G1 前一致，重调只会破坏现状。
6. **地物/矿石**：35 个 `placed_feature` 已按地表 p50=0 重锚（k=4.03），离线验收通过；
   游戏内抽样（钻石/煤/铁相对地表深度、刷怪笼）尚未跑。
7. **河流**：刻槽现在是"减密度横带"，掩码与 `river` 群系同源（weirdness ≤0.02 + continentalness），
   9216 列里 0.6% 的列被刻、y=165 处 river 群系 528 列（5.7%）。仍有两条限制：
   1. 全世界只有约 2% 的列落在海平面 ±30 格内，能真正形成水面的河仍然不多；
   2. 约 0.17% 的列会在山体内部多出一个水腔（基线本身就有 54.5% 的列是多层的）。
   瀑布由 `issparkterrain:waterfall` 在崖壁补连续水柱（游戏内实测 `(2936,-484)`
   列水块 145..211，落差 67 格）。
8. **高度分布**：v0.3 有意偏离 Wilds 参考剖面（p50 25% vs 14%、陆地 24% vs 7.9%），
   因为参考剖面会让河/海岸/瀑布只出现在约 1% 的列；想要参考剖面可用
   `fit_quantile.py --target wilds` 重新拟合回去。
9. **恶地**：黏土带（`SurfaceSystem.getBand`）的下标在 2048 容器里会越界，
   已由 `SurfaceSystemBandMixin` 改成 `floorMod`；对原版高度范围完全等价。

## 许可证

MIT，见 [LICENSE](LICENSE)。

## 测试建议

1. 创造模式飞行看地形整体观感
2. 检查多个高度带：Y=-400 / 0 / 200 / 800 / 1400
3. 多换几个种子验证多样性
4. 确认海洋是水而非熔岩（Y < -54 的海底）
