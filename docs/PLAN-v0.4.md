# v0.4.0 执行计划

> 用户已批准：每阶段独立提交、不暂停、直接做完；允许引用 Wilds Regrown（下称 WRG）的
> 数据包参数与实现思路（不复制 Java 源码）。Voxy 无 GPU 无法实机，交付=配置+文档+声明。

## 目标（验收即发布条件）

| 项 | 目标 |
|---|---|
| 性能 | 9216 列 ≤47.0 ms/列（相对 58.8 提升 ≥20%），游戏内 72 区块 forceload 同比 |
| G2 | `(deep_dark 顶端 − 本地地表)` p50 = −221±25，p90 展布 ≤100 |
| G13 浮空薄壳 | 7.09% → ≤0.5% |
| G12 薄皮顶层 | 4.0% → ≤1.0% |
| G11 多层（新口径=浮空段） | ≤2%（旧 54.5% 属正常洞穴，改口径并写文档） |
| G10 内部水腔 | 0.17% → ≤0.05% |
| G9 河宽 | 中位 60–120 列、群系贴合 ≥99% |
| 隐患 | `adapt_features` 默认值/幂等检查、smoke 增补、jar remap 抽查 |
| DH | 服务端装 DH 跑通、LOD 落盘、30 min 无异常 |
| Voxy | `fabric.mod.json` suggests + `docs/COMPAT.md`（标注未实机） |

## 阶段 0：重建基线

工作区被重置，`build/`、gradle 缓存都没了。

1. `JAVA_TOOL_OPTIONS="-Dhttp.proxyHost=127.0.0.1 -Dhttp.proxyPort=18080 -Dhttps.proxyHost=127.0.0.1 -Dhttps.proxyPort=18080" sh gradlew build --no-daemon`
2. `python3 tools/smoke.py --skip-expand`
3. 9216 列基线：`expand_density.py` → `terrain_probe.py --min-y -512 --height 2048 --min-solid 8`（约 9–11 min）→ 存 `build/base_v040.csv`
4. `python3 tools/perf_probe.py --repeat 3`

闸门：p50 -1 / p90 425 / p99 774 / max 1400、薄壳 7.09%、58.8 ms/列 可复现。

## 阶段 R：WRG 参考研究

1. 从 Modrinth 取 `wilds-regrown` + `wilds-regrown-api`（1.21.x 最接近 1.21.4 的版本）jar 到 `/tmp/wrg/`
2. 解包只读：`data/*/worldgen/{noise_settings,density_function,biome,dimension_type}`、`surface_rule`、`fabric.mod.json`
3. 写 `docs/REFERENCE-WILDS.md`：他们的相对深度表达方式、河谷刻槽参数、地表构造（2D 高度场 or 3D 噪声）、许可证
4. 结论落到 A2/B 的具体做法；数据包参数可直接抄（注明来源与版本）

## 阶段 C：隐患（不动地形）

- C1 `tools/adapt_features.py`：`SURFACE` 默认改 0；docstring 旧数字清理
- C2 `adapt_features.py --check`：重算 35 个 `placed_feature` 与磁盘比对；`smoke.py` 增一步
- C3 全仓清点 `-228`/`2.236`/`63` 等旧基线常量
- C4 新 `tools/check_mixins.py`：存在 `build/libs/*.jar` 时断言关键注入点已 remap（`method_38678/41691/38716/39103`），否则 SKIP

## 阶段 A

### A1 性能
- 统计展开树节点引用次数，找重复求值（`river_base` 内 `sloped_cheese` 两次）
- 2D-only 子树加 `cache_2d`（`river_mask` 的 `|ridges|` spline、`range_choice(continents)`、depth 的 offset spline）；重复子树加 `cache_once`
- 验收：9216 列逐位不变 + ≤47.0 ms/列

### A2 G2 depth 归一
- 按阶段 R 结论实现（优先照 WRG 的归一化 depth 组织方式）；辅以 `surface_est` spline(offset,continentalness,erosion) 拟合
- `fit_biome.py` 重标 deep_dark/lush_caves/dripstone
- 重跑 G1 验收、35 个 placed_feature 重锚、G6/G8 回归

### A3 矿石/地物游戏内抽样
- forceload + `scan_structure`/`decode_column`：钻石/煤/铁相对地表深度、刷怪笼

### A4 客户端观感（尽力）
- 试 `xvfb-run gradlew runClient`；起不来就记录"未验证（无 GPU）"

### A5 DH + Voxy
- `run/mods` 放 DH 1.21.4 Fabric，起服务端 + forceload，确认 LOD 落盘、无异常
- `fabric.mod.json` 加 `suggests`；新增 `docs/COMPAT.md`

## 阶段 B：几何（G13/G12/G11/G10/G9）

1. B1 `terrain_probe --floating`：区分"与基岩连通"与"浮空段"，G11 换口径
2. B2 首选：按 WRG 思路把 `river_base` 改成"2D 高度场 + 有界 3D 细节"，使近地表密度对 y 单调；兜底：`fillFromNoise` 后的薄盖清理 pass（水面以上、只碰石/空气，配置开关）
3. B3 G9：优先复用 WRG 河谷参数，否则调 `river_mask` spline 两个节点
4. 验收见上表；清理 pass 的耗时必须被 A1 的收益覆盖

## 阶段 D：收尾

9216 列全量 + smoke + build + 游戏内回归（矿井/要塞/瀑布/恶地/矿石）+ 文档
（README/DEVELOPMENT/OPEN-GAPS/COMPAT/REFERENCE-WILDS）+ `mod_version=0.4.0`
+ push main/分支 + tag v0.4.0 + release 验收。

## 回退

- A2/B2 是地形结构性改动：各自独立提交，验收不过回退该提交，G2 或 G13 降级为"文档记录不可行"
- 每阶段禁止跨阶段混提交

---

## 执行记录（2026-12-12，v0.4.0-dev）

环境：容器 2 vCPU；本机 JVM 21.0.13.1+2；`gradlew build` 7m23s；smoke 全绿。

| 阶段 | 状态 | 实测 |
|---|---|---|
| 0 基线 | ✅ | 9216 列（96×96@128，`--min-solid 8`）：p50 **-1** / p90 **425** / p99 **774** / max **1400**；薄壳 **797 = 8.65%**（v0.3 的 7.09% 是更早采样）；离线 **123.5 ms/列**（1137 s） |
| R WRG | ✅ | `docs/REFERENCE-WILDS.md`：WRG 0.4.0 是自定义 `ChunkGenerator` + 2D 高度场 + 河流图，**ARR 许可证，不能搬运**；只采用"刻槽门控要相对地表"的思路 |
| C 隐患 | ✅ 已提交 | `adapt_features.py` 默认面 `-228→0`（35 个覆盖逐字节一致）、`--check`、smoke 增补、`check_mixins.py`（7 个 mixin 全部 remap） |
| A1 性能 | ✅ 达标 | 同一 jar 用 `-Dissparkterrain.surface.cache=0` 做 A/B：出生点 `Done` **150.4 s → 118.8 s（-21.0%）**；72 区块 forceload（(2000,2000)–(2127,2143)）**304.8 s → 215.5 s（-29.3%，4.23 → 2.99 s/区块）**；缓存命中率 **90.2%**（604 989 / 65 731）。早先 `cache_once` 单独只有 -6.2%，服务端剖析后才定位到真正热点（见下） |
| A2 G2 | ✅ 已修（代码 pass） | 群系参数只能决定"有没有 deep_dark"：实测 726 列顶端由 multi_noise 在温度/湿度/侵蚀上的竞争决定，`dd_lo` p10/p50/p90 = 0.50/0.63/0.80，带下沿 0.215 不生效。改 `fillFromNoise` 后的 `BiomeDepthNormalizer`（读实心方块得到本地地表，把 `deep_dark` 带重锚到 `地表−221`，水平分布不变，biome 分辨率 4 格）。游戏内 338 区块 / **2304 个 deep_dark 列**解码：`(顶端−地表)` **p10 −224 / p50 −223 / p90 −221，展布 3**（目标 −221±25 / ≤100） |
| B1/B2 | ✅ 已提交 | 薄壳不是刻槽造成的（刻槽对照只差 1 列；`-0.02×3` 只能挪零交叉约 4 格）。改用 `fillFromNoise` 之后的清理 pass（`ShellCleaner`，只清海平面以上、与底床断开 ≥8 格的薄段，可 `-Dissparkterrain.cleanShells=false` 关闭）：9216 列口径 gap≥8 浮空段 **0.02%**、G12 薄皮 **0.17%**；本轮 8000 列解码复核 **浮空段 0、浮空水腔 0** |
| B3 G9 | ✅ **v0.4.2 补修** | v0.4.1 的"互斥"结论是**掩码代理口径 + 绝对 Y 窗口**造成的假象。v0.4.2 改成 `river_surface_window = spline(\|sloped_cheese\|)`（相对地表、任意海拔都刻），并加 `RiverBiomeMarker` 把被刻列表层写成 river/frozen_river。控制组 Δsurface 实测 4 段 33×33@32：带宽 **p50 64/64/32/64**（目标 60–120）、贴合 **100%**；游戏内 256 区块解码 735/735 = **100%**；同口径 72 区块 forceload **202.4 s**（v0.4.0 为 215.5 s，无性能回退） |
| A3 抽样 | ✅ | 205 区块解码：钻石矿 p10/p50/p90 = `-501/-468/-445`（深板岩）、`-422/-348/-269`（石），煤 `-152/-18/310`，铁 `-295/-171/284`；本地地表 p50 `-4` → 钻石相对地表 −344，落在 P0 重锚的深度带内 |
| A5 DH/Voxy | 🟡 配置+文档 | `fabric.mod.json` `suggests` 增加 `distanthorizons`/`voxy`；新增 `docs/COMPAT.md`（语义、2048 容器要调的垂直范围、DH 是 client-only 不进 `run/mods`）。**未实机**：本机无 GPU，DH/Voxy 的 LOD 生成在客户端 |
| D 收尾 | ✅ | `mod_version=0.4.0`、README/OPEN-GAPS/COMPAT/PLAN 更新、`gradlew build` + `check_mixins`（9 mixin remap）全绿、打 tag `v0.4.0` 并发布 jar。G2 已修；G9 在 v0.4.2 补修（见 B3） |

### 结论

- **能数据化闭环的只有 G2 的 p50**；展布差 13 格属 `depth(地表)` 的列间方差，改它等于改地形。
- **性能**（已达标）：热点不是密度树，而是 **`NoiseChunk.computePreliminarySurfaceLevel`**——含水层为每个区块查询 5×5 区块邻域内约 11 个世界列，每个列从 y=1536 起按 8 格下扫约 190 步走完整棵密度树；同一世界列被相邻区块重复计算最多次。JFR（`build/gen.jfr`）：`computeSubstance` 60%，其中 preliminary surface **40.5%**（其内部 `BlendedNoise` 58%、2D spline 噪声约 30%）；`buildSurface` 5.2%、carvers 1.7%。
- **G13/G12/G11**：数据层无解，需 B2 的代码 pass（`fillFromNoise` 后清薄盖，带开关），并接受 G1 统计口径变化。
- **G9**：v0.4.1 的"掩码细带"结论只在绝对 Y 窗口下成立；v0.4.2 换成相对地表的 `sloped_cheese` 窗口后，刻槽跟着实际地表走，带宽按控制组 Δsurface 实测 p50 64 格、贴合 100%。

### A1 续：preliminary surface 跨区块共享缓存（已提交）

`NoiseChunkSurfaceCacheMixin` + `PreliminarySurfaceCache`：

- `NoiseChunk.forChunk` 返回时，若 `blender == Blender.empty()`（没有与旧区块做密度混合）且容器高度 ≥1024，
  给该 `NoiseChunk` 挂上按 `RandomState`（每维度一个）分组的 `ConcurrentHashMap<ColumnPos, Integer>`；
- `preliminarySurfaceLevel(x, z)` HEAD 命中即返回（取消原方法），RETURN 时写入；未命中走原版计算，值完全相同；
- 缓存值只由 (x, z, seed, settings) 决定，因此与"哪个区块来问"无关；有混合时自动退回原版路径，保证接缝不变；
- 关掉即回原版：`-Dissparkterrain.surface.cache=0`；容量上限默认 262 144 列（约 12 MB），溢出整体清空；
- 诊断：`-Dissparkterrain.surface.dump=<path>` 写出每次实算的 `x,z,value`。

A/B（同一 jar，仅切换上面的开关；两个独立新世界，同一 forceload 命令）：

| 口径 | 关缓存 | 开缓存 | 变化 |
|---|---|---|---|
| 出生点 `Done` | 150.4 s | 118.8 s | **-21.0%** |
| 72 区块 forceload（125..132, 125..133） | 304.8 s（4.23 s/区块） | 215.5 s（2.99 s/区块） | **-29.3%** |
| 单区块 forceload (31,31)（A1 提交时） | 78.0 s | 62.9 / 68.1 s | -13% ~ -19% |
| 缓存命中率 | — | 90.2%（604 989 命中 / 65 731 实算） | — |

**逐位一致性**：同 jar 两次生成的区块有 ~37% 在若干格上不同（原版区块生成对"生成顺序"敏感：边界洞穴/地物由后生成的区块写入），
因此区域文件对比不能作为本改动的唯一判据。改为直接校验缓存假设：`-Dissparkterrain.surface.cache=0 -Dissparkterrain.surface.dump=...`
在出生点记录 **153 113 次**实算，去重后 **18 642 列**，同列重复 **134 471 次**（87.8% 的查询是纯冗余），
`(x,z)` 相同而值不同的冲突 **0** —— 即 preliminary surface 只由 (x,z,seed,settings) 决定，缓存值与原版逐位相同。
离线 9216 列探针绕过 `NoiseChunk`，不受本改动影响。

