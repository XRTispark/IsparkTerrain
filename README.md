# IsparkTerrain

Minecraft **1.21.4** Fabric 模组，提供超高、超大尺度的地形：**2048 格高度容器**，山峰可达 Y≈1500。

> 本项目**只发布 mod（jar）**，不提供独立数据包。所有世界生成数据随 jar 分发。

> **要接着开发？** 先读 [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md)。它记录了完整的
> 参数快照、已验证的 API 契约、8 个走过的坑、以及未完成工作（结构适配 / 生物群系梯度）
> 的具体起点。本 README 面向使用者。

## 构建

需要 JDK 21。本地工作副本里已放好一份（`toolchain\java-runtime-delta`，OpenJDK 21.0.7），
**不需要安装 JDK、也不需要设置任何环境变量**：

```powershell
.\gradlew.bat build          # 产物：build\libs\issparkterrain-0.1.0.jar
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

实测剖面（种子 12345，96×96 网格 @128 格，9216 列，
`min_y=-512 height=2048`）：`p50 -228 / p90 111 / p99 646 / max 1470`。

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
| `tools/density_column.py` | 逐 Y 打印单列的 final/initial 密度，用于对账 |
| `tools/rcon.py` / `tools/rcon_long.py` | RCON 客户端（后者为长耗时命令准备，1800s 超时） |
| `tools/render_map.py` | 把 surface CSV 渲染成俯视 PNG（需要 Pillow） |
| `tools/fetch_mcjars.py` | 并行分块下载 Minecraft jar |
| `tools/fetch_assets.py` | 并行下载游戏资源 |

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

1. **性能**：2048 格容器 + forceload 256 区块，服务端会持续报
   `Can't keep up! ... Running 89735ms or 1794 ticks behind`；单次 `save-all flush`
   需 1–2 分钟。正常游玩（小视距）影响小得多，但生成新区块明显比原版慢。
2. **结构**：村庄、试炼密室等结构未做高度适配，会覆盖地形表面
   （实测 far-north 有 10 列被试炼密室抬高 400+ 格）。
3. **生物群系**：仍用原版分布，极高海拔可能出现不匹配。
4. **顶部 fade**：`final_density` 在 Y=1451 起淡出，极少数薄尾部列（实测 2/9216）
   会被削平；`base_3d_noise` 的尾部是主因，`depth` 的 clamp 压不住它。
5. **`overworld_amplified/{factor,offset}`** 仍是原版巨型嵌套 spline（35KB / 61KB），
   未做尺度重调，它们控制大陆尺度分布。

## 测试建议

1. 创造模式飞行看地形整体观感
2. 检查多个高度带：Y=-400 / 0 / 200 / 800 / 1400
3. 多换几个种子验证多样性
4. 确认海洋是水而非熔岩（Y < -54 的海底）
