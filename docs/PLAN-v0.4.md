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
