# IsparkTerrain 开发交接文档（接力开发用）

> 面向下一个接手这个仓库的人（或未来的自己）。读完这份文档应能：理解地形为什么长这样、
> 怎么改、怎么验证、哪里还有坑。
>
> 状态基线：**v0.1.0，地形部分已完成并验证；结构/生物群系适配尚未开始。**

---

## 0. 一句话概括

把 Minecraft 1.21.4 主世界的**高度容器从 384 格扩到 2048 格**（`min_y=-512`，顶部 Y=1535），
并重写密度函数使地形填满这个容器，其**垂直剖面与特征波长**对齐一个参考模组（Wilds Regrown）
的统计特征。实现是 pure data + 一个 Mixin，没有自定义 ChunkGenerator。

---

## 1. 环境与构建

### 1.1 JDK

机器上**没有独立安装的 JDK**，用 Minecraft 自带的运行时即可（它是完整 JDK 21，含 `javac`/`javap`）。
该运行时已复制进仓库：`toolchain\java-runtime-delta\`（94.4 MB，OpenJDK 21.0.7 Microsoft），
**不需要**再做任何环境变量设置——`gradlew.bat` 与所有 `tools\*.py` 都会自动用它：

```powershell
.\gradlew.bat --version        # Daemon JVM: ...\toolchain\java-runtime-delta
```

想换 JDK：python 脚本读 `ISSPARK_JAVA`；`gradlew.bat` 优先用已有的 `JAVA_HOME`，
没有才回落到 `toolchain\`。

### 1.2 构建

```powershell
.\gradlew.bat build --no-daemon      # 产物 build\libs\issparkterrain-0.1.0.jar（约 31 KB）
.\gradlew.bat runClient              # 客户端（首次会下资源，见 1.4）
.\gradlew.bat runServer --no-daemon  # 服务端（需 run/eula.txt = eula=true）
```

Gradle 9.5.1 由 wrapper 自带，发行版与所有依赖都缓存在仓库内的 `.gradle-home\`（`wrapper\dists\gradle-9.5.1-bin\`），
**不再写 `~/.gradle`**。

### 1.3 构建/临时目录全部在仓库内

`gradlew.bat` 顶部注入了一段 `ISSPARK_*` 设置（在 `setlocal` **之前**，否则会在 execute 行的
`endlocal` 中被清掉，Gradle 又跑回 C 盘建 daemon）：

| 变量 | 指向 | 内容 |
|---|---|---|
| `GRADLE_USER_HOME` | `.gradle-home\` | 依赖缓存、wrapper 发行版、daemon 日志（966 MB） |
| `TMP` / `TEMP` | `.tmp\` | 编译临时文件、探针 scratch 目录 |
| `JAVA_HOME` | `toolchain\java-runtime-delta\` | 仓库内 JDK 21 |

两者都带 `if not defined` 守卫，所以想临时用全局缓存只需 `set ISSPARK_USE_GLOBAL_CACHE=1`。
`.gitignore` 已排除 `.gradle-home/`、`.tmp/`、`toolchain/`（共约 1.1 GB，不入库）。

**不要用 `--configuration-cache`**（`gradle.properties` 已显式关掉，见 Loom issue #1349）。

**`clean` 会删掉 `build\` 下的一切**，包括 `probe-cp.txt`、`expanded.json`、探针 CSV。所以
**日志一律写 `.tmp\`**，分析产物要么重新生成、要么放到 `build` 之外。

### 1.4 两个已知的网络坑（已备好工具）

| 症状 | 原因 | 解法 |
|---|---|---|
| `DownloadException: bytes received: N of M` / `BUFFER_UNDERFLOW` | Loom 单连接下载 MC jar，网络抖动即断 | `python tools\fetch_mcjars.py --threads 16`（Range 分块 + SHA-1） |
| `:downloadAssets` 停在 262144/N 字节后 0 KB/s | 同上，索引文件断流 | `python tools\fetch_assets.py`（4041 个对象，每对象一次独立短命 `curl`） |

`fetch_assets.py` 的关键设计：**每个对象一次独立 curl 进程**（`-sL --max-time 40 --retry 2`），
Python `ThreadPoolExecutor` 限并发。不要用 `curl -K config --parallel`——Windows schannel 在
长连接下会报 `remote party requests renegotiation` 并挂死；也不要依赖 Python `urllib` 的
`timeout`——它只在 connect / 每次 socket read 生效，服务器涓流时永远轮不到 deadline 检查。

另外 bmclapi 的 GET 会返回 302，配置里缺 `location` 会写出 0 字节文件（HEAD 请求返回 200 具有欺骗性）。

### 1.5 Python

- 系统 Python：`C:\Users\34784\AppData\Local\Python\pythoncore-3.15-64\python.exe`（**无 PIL**）
- 带 PIL 的运行时：`C:\Users\34784\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe`
  （只有 `tools\render_map.py` 这类绘图脚本需要它）

`tools\_javaenv.py` 统一解析 JDK / scratch 目录，所有探针脚本都通过它取 `java.exe`、`javac.exe`
和 `tempfile` 目录，因此脚本可以从任何 cwd 启动，也不会往 C 盘写东西。脚本里的相对路径参数
用 `_javaenv.path(...)` 绝对化（Java 子进程的 cwd 不是项目根）。

构建脚本本身也可用 `python`（Store 别名不可用，请写全路径或把上面的解释器加进 PATH）。

---

## 2. 仓库结构

```
build.gradle             # Loom 1.17.21 + 自定义任务 printProbeClasspath
gradle.properties        # 版本钉选（见 2.1）
settings.gradle
gradlew.bat              # 顶部注入 ISSPARK_*：GRADLE_USER_HOME/TMP/JAVA_HOME 都指向仓库内
src/main/java/com/isspark/terrain/
    IsparkTerrain.java                       # 空壳 ModInitializer，只打日志
    mixin/NoiseBasedChunkGeneratorMixin.java  # **唯一的逻辑代码**：熔岩线重锚
src/client/java/com/isspark/terrain/client/
    IsparkTerrainClient.java                 # 空壳 ClientModInitializer
src/main/resources/
    fabric.mod.json                          # modid=issparkterrain，依赖 loader>=0.19.5 / ~1.21.4 / java>=21
    issparkterrain.mixins.json               # 注册 NoiseBasedChunkGeneratorMixin
    data/minecraft/...                       # **世界生成 JSON，全部交付物**（见 3.1）
tools/                                       # Python 脚本（见第 6 节）；_javaenv.py 是公共路径解析
.gradle-home/                                # Gradle 用户目录（缓存 966 MB，已 gitignore）
.tmp/                                        # 临时/scratch（已 gitignore）
toolchain/java-runtime-delta/                # 仓库内 JDK 21（94 MB，已 gitignore）
.trae/documents/                             # 早期调研与计划（历史文档，结论已被 README 取代）
README.md                                    # 面向使用者的说明
docs/DEVELOPMENT.md                          # 本文件
```

### 2.1 版本钉选

```properties
minecraft_version=1.21.4
loader_version=0.19.5
loom_version=1.17.21        # 不要写 1.17-SNAPSHOT
fabric_api_version=0.119.4+1.21.4
mod_version=0.1.0
maven_group=com.isspark
archives_base_name=issparkterrain
```

`gradle.properties` **必须不含** `-Djavax.net.ssl.trustStore=NONE` 之类参数——仓库初版里有一行指向
不存在的 `./java.security`，会让所有 HTTPS 抛 `SSLException: the trustAnchors parameter must be non-empty`。
已被删除，不要加回来。

---

## 3. 数据层：22 个 JSON

```
data/minecraft/
├── dimension/overworld.json             74 KB   134 条内联 multi_noise 生物群系
├── dimension_type/overworld.json         571 B  min_y/height/logical_height
└── worldgen/
    ├── noise_settings/overworld.json    112 KB  noise_router / surface_rule / sea_level
    ├── structure/
    │   ├── ancient_city.json            1.1 KB start_height 改负偏移（无 heightmap 投影）
    │   └── trial_chambers.json          4.2 KB 同上
    └── density_function/
        ├── shift_x.json, shift_z.json
        ├── issparkterrain/{biome_continents, climate_depth}.json   气候/群系梯度重映射
        ├── overworld/{base_3d_noise, continents, depth, erosion, ridges}.json
        ├── overworld/caves/{entrances, noodle, spaghetti_2d}.json
        └── overworld_amplified/{depth, factor, jaggedness, offset, sloped_cheese}.json
```

**目录里始终是 15 个 density_function 文件**（2 根级 + 5 overworld + 3 caves + 5 amplified）。
少一个就会让原版引用落到 vanilla 数据上（静默，不报错）。

### 3.1 容器参数（三处必须一致）

| 位置 | 键 | 值 |
|---|---|---|
| `dimension_type/overworld.json` | `min_y` | **-512** |
| | `height` | **2048** |
| | `logical_height` | 2048 |
| `noise_settings/overworld.json` | `noise.min_y` | **-512** |
| | `noise.height` | **2048** |
| | `noise.size_horizontal` / `size_vertical` | 1 / 2 |
| | `sea_level` | **165** |
| `dimension/overworld.json` | （引用 `minecraft:overworld` dimension_type） | — |

**Minecraft 硬约束（实测，用官方 codec 验证过）**：

- `DimensionType.MIN_HEIGHT = 16`，`height ∈ [16, 4064]`
- **`min_y + height ≤ 2032`** —— 超了会抛 `min_y + height cannot be higher than: 2032`
- 因此 `-512 + 2048 = 1536` 合法；`-512/2560` 被拒

`size_horizontal`/`size_vertical` **不改噪声本身**，只改区块插值 cell 尺寸
（`getCellWidth = QuartPos.toBlock(noiseSizeHorizontal)`）。想让地形变宽变缓要用噪声 `xz_scale`，不是这个。

### 3.2 noise_router 的 15 个字段（1.21.4 精确清单）

```
barrier, fluid_level_floodedness, fluid_level_spread, lava,
temperature, vegetation, continents, erosion, depth, ridges,
initial_density_without_jaggedness, final_density,
vein_toggle, vein_ridged, vein_gap
```

**没有 `density`，没有 `weight`**（那是 1.18 之前的残留概念，凭记忆写会直接崩）。
`continents/erosion/ridges/depth` 在本工程里是**字符串引用**（`"minecraft:overworld/…"`），
不是内联对象；`initial_density_without_jaggedness` 与 `final_density` 是内联大树。

### 3.3 三个决定地形的机制

#### (a) 分位数映射 —— `overworld_amplified/depth.json`（161660 B）

**这是本项目最核心的一处改动，也是唯一"不是简单缩放"的地方。**

原版 `depth = add(y_clamped_gradient(-512→1.5, 1536→-1.5), offset)`，
而 `sloped_cheese` 里高度对 offset 是**线性**的：

```
y = min_y + (1.5 + offset) × height / 3
```

线性变换只能平移/缩放，**改不了分布形状**。所以我把它改成

```json
{"type": "minecraft:add",
 "argument1": {"type":"minecraft:y_clamped_gradient","from_y":-512,"from_value":1.5,"to_y":1536,"to_value":-1.5},
 "argument2": {"type": "minecraft:clamp",
               "min": -1.5, "max": 0.822,
               "input": {"type":"minecraft:spline",
                         "coordinate": <原版 offset 那棵巨型 spline 树>,
                         "points": [ …10 个节点… ]}}}
```

`spline` 是**单调映射 → 分位数守恒**，所以节点值就是答案，不需要反复扫参。
10 个节点（`location` = offset 值，`value` = 输出 offset）：

| location | value | derivative |
|---|---|---|
| -1.00635 | -1.56006 | 0 |
| -0.68408 | -1.55996 | 0.3643 |
| -0.62695 | -1.42184 | 1.7100 |
| -0.51562 | -1.27189 | 0.5428 |
| -0.12744 | -1.15072 | 0.4423 |
| 0.26074 | -0.92854 | 0.7127 |
| 0.70459 | -0.55775 | 1.2037 |
| 1.41797 | 0.46438 | 1.9373 |
| 1.45020 | 0.88669 | 6.0076 |
| 1.48828 | 0.88679 | 0 |

目标是（分位数 → 容器高度比例）：`p50=14.0% / p90=31.5% / p99=59.5% / max=77.4%`。

⚠️ **改这里要重新拟合，不要手改节点值**——节点值是在 offset 空间经过一轮线性残差校正收敛出来的，
手改会破坏单调性和剖面。用 `tools/fit_quantile.py`（见 6.2）。

#### (b) 熔岩线重锚 —— `NoiseBasedChunkGeneratorMixin`

原版 `NoiseBasedChunkGenerator.createFluidPicker` 把熔岩面**硬编码在 y = -54**：

```java
new Aquifer.FluidStatus(-54, LAVA)              // bipush -54
new Aquifer.FluidStatus(settings.seaLevel(), water)
new Aquifer.FluidStatus(DimensionType.MIN_Y * 2, AIR)
```

vanilla 世界 `min_y=-64`，-54 距底 10 格，所以熔岩只是地板薄层。
本项目 `min_y=-512` → **-512..-53 这 458 格全变熔岩**，65% 的海洋列（海床低于 -54）会变成熔岩湖。

Mixin 在 `HEAD` 处 `cancellable` 接管，把熔岩线改为 `min_y + 10`（= -502）：

```java
@Inject(method = "createFluidPicker", at = @At("HEAD"), cancellable = true)
private static void isspark$reanchorLavaLine(NoiseGeneratorSettings settings,
                                             CallbackInfoReturnable<Aquifer.FluidPicker> cir)
```

**这是原版硬编码，无法用数据文件修正。** 任何"扩大容器高度"的模组都会踩到这个坑。

#### (c) 噪声尺度重调

| 文件 | 参数 | 原版 | 本工程 |
|---|---|---|---|
| `overworld/base_3d_noise` | `xz_scale` | 0.25 | **0.0234375** (=0.25/10.667) |
| | `y_scale` | 0.125 | **0.01171875** (=0.125/10.667) |
| | `xz_factor` | 80.0 | 80.0（不变） |
| | `y_factor` | 160.0 | 160.0（不变） |
| | `smear_scale_multiplier` | 8.0 | 8.0（不变） |
| `overworld/{continents,erosion,ridges}` | `xz_scale` | 0.25 | **0.046875** (=0.25/5.333) |
| | `y_scale` | 0.0 | 0.0 |

除数含义：`STRETCH = 2048/384 = 5.3333`。`base_3d_noise` 用 `STRETCH×2 = 10.667`，
气候噪声用 `STRETCH`。这就是"变体 G"的参数，是在 9 个候选里按"land% 与局部起伏手感"挑出来的。

### 3.4 surface_rule 的绝对 Y（已修）

原版 deepslate 规则用 `{"absolute": 0}`..`{"absolute": 8}`。在 `min_y=-512` 容器里
会让底部 512 格全成深板岩、板岩层被压成怪薄带。

已改写为 `{"above_bottom": 64}` / `{"above_bottom": 72}`（等价于 vanilla 的 0/8 相对层厚）。
`bedrock_floor` 本来就是 `above_bottom` 0/5，不需要动。

**教训**：任何 `{"absolute": Y}` 的 height provider 在换容器后都要重新锚定为
`{"above_bottom": Y - (-64)}`。

### 3.5 final_density 的顶部 fade（已知限制，暂未改）

`final_density` 里有一层

```
y_clamped_gradient  y 1451..1536  value 1.0..0.0
```

由 vanilla 的 `304..320` 仿射而来。**1451 是硬上限**：任何峰顶超过它都会被削平。
实测 `p90=1493 / p99=1513` 聚集成平顶就是这个原因。当前 `max=1470`，headroom 只剩 65 格。

其它 `y_clamped_gradient`：底部 `-512..-384 0→1`；洞穴 `-224..-11 0.3→0`。

---

## 4. 实测数据（验收基线）

### 4.1 全局剖面（种子 12345，96×96 网格 @128 格，origin -6144,-6144，9216 列）

```
min -471 / p50 -228 / p90 111 / p99 646 / max 1470
ceiling used  96.8%   headroom 65   columns in top 32: 0
steeper than 1:1  3103/18240 = 17.0%
PROBE_TIME_MS ≈ 545000（约 9 分钟）
```

### 4.2 与参考模组的对标

| 指标 | Wilds 目标 | 本模组 |
|---|---|---|
| p50（占容器高） | 14.0% | **13.9%** |
| p90 | 31.5% | **30.4%** |
| p99 | 59.5% | **56.5%** |
| land%（≥海平面） | 7.9% | **7.6%** |
| 特征波长 λ | 88–208 格 | **80–160 格** |
| 最高点 | 77.4% | 71.8%（薄尾部 2 列越顶） |

参考值的出处：Wilds Regrown 未归一化管线的 size=512 采样，容器 768、sea 256。
它完整 build 后（含 lake 归一化）大世界分布是 p99=257 / max=401 / land>=256 仅 1.0%，
比未归一化更极端——我们取的是前者（更接近"能玩"的形态）。

### 4.3 离线探针 vs 游戏内对账

窗口 3056..3568 / -3088..-2592（32×32 @16）：

- 全量 324 列：exact 28.1% / ±2 44.8% / ±8 **92.6%**
- 剔除 10 个被试炼密室占用的列后 314 列：exact 29.0% / ±2 46.2% / ±8 **95.5%**，
  diff `p50 -3 / p99 +3 / max +4`

**结论：离线探针与游戏内生成一致，残留偏差来自结构覆盖。**
（`exact` 低是正常的：±1 格的差异来自含水层与高度图口径，不是密度函数错。）

---

## 5. 已核验的 API 契约（勿凭记忆写）

全部用 `javap -c` 在 remapped jar 上实读过。correct jar 是：

```
.gradle\loom-cache\minecraftMaven\net\minecraft\minecraft-common-<hash>\1.21.4-loom.mappings...\
    minecraft-common-<hash>-1.21.4-loom.mappings.1_21_4.layered+hash.2198-v2.jar
```

**不要**用 `.gradle-home/caches/fabric-loom/1.21.4/minecraft-common.jar`（即旧文档里的
`~/.gradle/caches/fabric-loom/1.21.4/minecraft-common.jar`）——那个不含 `net/minecraft` 类，
只有 `data/`、`obfuscate/`、`server/`、`util/`，javap 会报类找不到。

| 类型 | 契约 |
|---|---|
| `NoiseSettings` | record `(minY, height, noiseSizeHorizontal, noiseSizeVertical)`，JSON 键 `min_y/height/size_horizontal/size_vertical` |
| `DimensionType` | 有 `minY()` / `height()` / `logicalHeight()`，`MIN_HEIGHT = 16` |
| `Aquifer.FluidStatus` | record `(int fluidLevel, BlockState fluidType)`，有 `at(int)` |
| `Aquifer.FluidPicker` | 函数式接口，只有 `computeFluid(int,int,int)` |
| `NoiseBasedChunkGenerator.createFluidPicker` | `private static`，返回 `Aquifer$FluidPicker` |
| `JigsawStructure.findGenerationPoint` | 先 `startHeight.sample(random, new WorldGenerationContext(chunkGenerator, heightAccessor))` → 再 `new BlockPos(...)` → 再 `JigsawPlacement.addPieces(...)` |

**1.21.4 可用的密度函数图元**（从 `ecn.class` 字符串池实读）：

```
constant, y_clamped_gradient, noise, old_blended_noise, shifted_noise,
shift, shift_a, shift_b, blend_density, blend_alpha, blend_offset,
clamp, spline, range_choice, weird_scaled_sampler, end_islands, beardifier
```
外加 `add/mul/min/max/abs/quarter_negative/half_negative/squeeze/interpolate/flat_cache/cache_2d/cache_once` 等运算类。

**没有** `terrace`、`fbm`、`perlin`、自定义噪声频率——这些是 Wilds 自研的，原版图元里不存在。
所以"参照它的噪声"只能用 `noise`（指名 noise 注册表项 + 振幅表）与 `shifted_noise` 做频谱近似。

---

## 6. 工具链详解

所有脚本都可以从**任意目录**运行：`tools/_javaenv.py` 把 JDK、scratch 目录和 CLI 相对路径
统一按项目根解析（`_javaenv.path()`），探针的 Scratch 落在 `.tmp\`。`tools/` 下有 28 个 `.py`（含 `_javaenv.py`）。

### 6.1 生成 / 探针

| 脚本 | 用途 | 关键参数 |
|---|---|---|
| `regen_worldgen.py` | 从原版 jar 重新生成全部 worldgen JSON | `--height 2048 --min-y -512 --preset amplified` |
| `expand_density.py` | 把 `minecraft:overworld/depth` 这类引用**内联展开** | `--settings <path> --out <path>` |
| `terrain_probe.py` | 用真实 MC codec 采样 `final_density`，输出剖分位 | `--settings --min-y --height --grid --spacing --origin-x --origin-z --csv-out --quiet` |
| `density_column.py` | 逐 Y 打印单列 final/initial 密度 | `--settings --x --z` |

**`expand_density.py` 不能省。** 探针离线运行，不内联的话密度函数引用会解析到
**原版**数据而非模组覆盖值——测出来是原版地形，**而且不报错**。这是本项目最贵的坑之一。

**`--min-y` / `--height` 必须显式传**（默认是 -128/640）。不传会得到错误容器，
曾因此得出"max=511、lambda 全错"的假结论。

前置：`.\gradlew.bat printProbeClasspath` 生成 `build/probe-cp.txt`（**`clean` 会清掉它**）。

### 6.2 剖面拟合

| 脚本 | 用途 |
|---|---|
| `fit_quantile.py` | **主力**。分位数映射拟合，把剖面拉到目标分布 |
| `fit_wilds.py` | 早期变体扫描（W1–W7），已被 fit_quantile 取代 |
| `profile_wilds.py` | bias/k 线性扫描（P/Q/R/S 系列），失败路线的存档 |
| `tune_shape.py` | 噪声尺度变体 A–O 扫描，选出变体 G |
| `compare_shape.py` | 等相对分辨率下的公平对照 |
| `validate_fit.py` | 换窗口泛化检查（暴露过拟合） |

`fit_quantile.py` 的完整拟合命令（约 20 分钟）：

```powershell
python tools\fit_quantile.py --baseline build\bigmap.csv ^
    --grid 96 --spacing 128 --origin-x -6144 --origin-z -6144 ^
    --gain 1.0 --passes 2 --timeout 1500
```

- `--baseline` 省略时会自动探针现交付数据取同窗口基线（但那会导致**局部过拟合**，
  见 8.3 的教训）。
- `--apply TAG` 会把结果写回交付数据。

### 6.3 读世界 / 对账

| 脚本 | 用途 |
|---|---|
| `read_world.py` | 读 Anvil 区块**高度图**（`--compare` 逐列比对） |
| `column_surface.py` | 直接解 `block_states` 取岩石面，输出 `x,z,surface` CSV |
| `cmp_csv.py` | 按 (x,z) join 两个 surface CSV 并统计 exact/±2/±8 与最差列 |
| `rcon.py` | RCON 客户端（默认 timeout 30s） |
| `rcon_long.py` | 同上，但每条命令新建连接 + 1800s 超时（`forceload`/`save-all` 必需） |
| `render_map.py` | surface CSV → 俯视 PNG（需 Pillow，见 1.5） |

⚠️ `read_world.py` 读的是**世界自己的高度图**，不是方块。两个坑：
1. 必须用 **OCEAN_FLOOR** 高度图（`MOTION_BLOCKING` 会把海洋列算高 80+ 格）。
2. OCEAN_FLOOR 会把**冰/雪当实心**，冰原生物群系里报的是冰面而非海床。

所以真正对账要用 `column_surface.py` 直接解 `block_states`（见 7.2）。`read_world.py --compare`
只能用来验证它自己读的高度图，不能拿来验证 `column_surface.py` 产出的 CSV。

### 6.4 下载器

| 脚本 | 用途 |
|---|---|
| `fetch_mcjars.py` | 并行分块下 MC client/server jar 到 Loom 缓存 |
| `fetch_assets.py` | 并行下 4041 个资源对象（每对象一次独立 curl） |

### 6.5 生物群系 / 结构

| 脚本 | 用途 |
|---|---|
| `climate_probe.py` | 打印 6 个气候参数（continents/erosion/depth/weirdness/temp/vegetation）与所选群系、地表高度 |
| `fit_climate.py` | 气候参数缩放拟合（把 MC 气候分布拉伸到目标振幅） |
| `fit_biome.py` | 群系梯度拟合：`--point-raw` / `--point-final` / `--build` / `--dry-run` |
| `biome_gradient.py` | 群系梯度实测与写回（`--measure` / `--apply` / `--dry-run`） |
| `scan_biomes.py` | 扫描已生成世界的区块群系（`--world --chunk-x --chunk-z --size` / `--all`） |
| `scan_structure.py` | 扫描结构中实际放置的方块，验证高度锚点（`--chunk-x --chunk-z --size --blocks`） |
| `fit_structures.py` | 重锚没有 heightmap 投影的原版结构（`start_height` 视为相对地表偏移）；`--dry-run` 只报告 |
| `decode_column.py` | 解码单列方块状态，排查结构/流体 |
| `analyze_surface.py` | surface CSV 统计（`--sea` / `--detrend`） |

**结构锚点的关键机制**（`JigsawPlacement`）：有 `project_start_to_heightmap` 时
`y = startHeight.sample() + getFirstFreeHeight()`（相对偏移，容器高度无关，**不要动**：
村庄/掠夺者前哨绝对 0、trail ruins 地表下 15）；没有投影时 `start_height` 是绝对 Y，
在 2048 容器里会飘，必须改成负的地表偏移。所以 `fit_structures.py` 只处理后者。

---

## 7. 验证流程（改完地形必须走一遍）

### 7.1 离线（快，先做）

```powershell
.\gradlew.bat printProbeClasspath
python tools\expand_density.py --settings src\main\resources\data\minecraft\worldgen\noise_settings\overworld.json --out build\ex.json
python tools\terrain_probe.py --settings build\ex.json --min-y -512 --height 2048 --grid 96 --spacing 128 --origin-x -6144 --origin-z -6144 --quiet
```

对照 4.1 的基线。约 9 分钟。

### 7.2 游戏内（慢，只在必要时）

```powershell
# 0) 删旧世界（旧区块用旧 fluid picker 生成，必须重生成）
Remove-Item -Recurse -Force run\terrain2048
.\gradlew.bat runServer --no-daemon        # 约 19 分钟（含 forceload 与 save）

# 1) forceload 窗口：上限 256 区块！
python tools\rcon_long.py "forceload add 3056 -3088 3311 -2833"
python tools\rcon_long.py "save-all flush"

# 2) 从 block_states 提取岩石面（绕过被冰/雪/结构污染的高度图）
python tools\column_surface.py --world run\terrain2048 --grid 32 --spacing 16 --origin-x 3056 --origin-z -3088 --csv build\rock.csv

# 3) 同窗口跑探针，再按 (x,z) join 比对
python tools\terrain_probe.py --settings build\ex.json --min-y -512 --height 2048 --grid 32 --spacing 16 --origin-x 3056 --origin-z -3088 --csv-out build\probe.csv --quiet
python tools\cmp_csv.py build\probe.csv build\rock.csv probe rock
```

**性能硬约束**：2048 高容器 + forceload 256 区块，服务端会持续报
`Can't keep up! ... Running 89735ms or 1794 ticks behind`，单次 `save-all flush` 需 1–2 分钟。
留足时间，别以为卡死了。

**RCON 坑**：`forceload` / `save-all` 超过 30s 会导致回复流错位。用 `build/rcon_long.py`
（每条命令新建连接、`timeout=1800`）。

---

## 8. 踩过的坑（按代价排序）

### 8.1 容器高度 ≠ 地形高度（最贵的认知）

改 `height` 只让区块变高，地形仍停在密度函数里**硬编码的绝对 Y**，多出来的全是空气。
初版工程 `min_y=-128 height=640`，但 `final_density` 的渐变仍是 `-64→-40 / 240→256`，
地形止步 y=256，上面 384 格纯空气。

### 8.2 纯仿射缩放会把山变成墙

`2048/384 = 5.33×` 只拉伸 Y、水平不变 → 实测 **45.4%** 的相邻列坡度 >45°（原版 0.0%）。
必须在拉高的同时放宽噪声的水平尺度。

### 8.3 分位数映射只在"基线分布与评估区域一致"时成立

第一版拟合用 `build/bigmap.csv`（12288 格跨度）作基线，却在 (-1024,-1024) 的 2048 格窗口评估
→ 剖面数字漂亮但**换窗口立刻失效**：标定窗口整片沉入水下（max -28），另一区域冲到 1322。
必须用**全局样本标定 + 匹配跨度测量**。

### 8.4 `lambda`（特征波长）在粗间距下完全无意义

自相关长度的下限被采样步长钳住。`--spacing 128` 时报 `lam 128` 是假象；
`--spacing 64` 时报 64 也是假象。**只有 `spacing ≤ 16` 且 `detrend=0` 才可信。**
`analyze_surface.py --detrend` 会引入新的钳制（同一 CSV 下 detrend 0→80、128→16、256→32）。

### 8.5 climate 噪声不是调"山宽"的杠杆

climate 除数一旦 ≥2×，地形整体塌成无地形（max 变负 = 该列无实心方块），
且 3×/4×/6× 结果逐字节相同（气候噪声被压太宽后 spline 全落同一档）。

### 8.6 试炼密室会抬高高度图 400+ 格

`chunk 191,-187` 的列解出 `tuff_bricks` / `polished_tuff` / `waxed_oxidized_cut_copper` →
不是地形 bug，是结构覆盖。对账时要剔除 `|diff|>100` 的列。

### 8.7 NBT / region 解析的四个具体坑

1. 压缩类型字段是 **1 字节 bytes**（`b'\x02'`=zlib），不是 int
2. 键名是**大写**：`Heightmaps` / `yPos` / `xPos` / `zPos`
3. 1.21 高度图是**位宽随世界高度变化**的打包 long：`bits = ceil(log2(height+1))`，
   2048 容器 → **12 bits**（旧代码硬编码 9 bits 会算错）
4. section 的 `Y` 是 **signed byte**（`sy = raw - 256 if raw > 127 else raw`），
   列内方块索引是 `(ly*16 + lz)*16 + lx`

### 8.8 其它

- `clean` 会删掉 `build/ref/`、`build/*.csv`、`build/probe-cp.txt` —— 重建耗时
- bmclapi 的 GET 返回 302，缺 `location` 会写出 0 字节
- 裸 `javap` 不在 PATH，要用 `& "$env:JAVA_HOME\bin\javap.exe"`
- `pwsh` 的 `workdir` 指向不存在目录会报 `ENOENT`
- `Rcon` 类**不支持 with 语句**，必须 `rc = Rcon(...)` / `rc.close()`
- RCON 的 `say` 输出不回到 RCON 响应，只写日志——要读日志并用唯一 tag 正则匹配

---

## 9. 未完成的工作（有明确起点）

### 9.1 结构高度适配 ⭐ 优先级最高

**诊断**（已用 javap 确认）：

- `JigsawPlacement.addPieces` 里 `project_start_to_heightmap` 是**相对叠加**：
  `start_y + chunkGenerator.getFirstFreeHeight(...)`。所以**地上结构其实会正确贴地**——
  村庄的 `start_height.absolute:0` + `WORLD_SURFACE_WG` = 地表高度 + 0。
- 真正埋进地下的是**没有 heightmap 投影的结构**：

| 结构 | 硬编码 | 在 `min_y=-512` 下的问题 |
|---|---|---|
| `ancient_city` | `start_height {"absolute": -27}` | 深了 448 格 |
| `trial_chambers` | `uniform{-40..-20 absolute}` | 深了 448 格 |
| `trail_ruins` | `{"absolute": -15}` + `WORLD_SURFACE_WG` | 相对可接受 |
| `bastion_remnant` | `{"absolute": 33}`（下界，无影响） | — |
| `mineshaft` | **`new BlockPos(..., 50, ...)` 硬编码在代码里** | 从"地下 114 格"变成"地下 562 格" |
| `stronghold` | Y 由 `StrongholdPieces$StartPiece` 内部决定 | 需实测 |

**建议做法**：新建 `src/main/resources/data/minecraft/worldgen/structure/*.json` 覆盖，
把 `{"absolute": Y}` 换成 `{"above_bottom": Y + 64}`：

```
ancient_city   -27 → above_bottom 37
trial_chambers -40..-20 → above_bottom 24..44
trail_ruins    -15 → above_bottom 49
village_*      0 → above_bottom 64（或保持不变，heightmap 会修正）
pillager_outpost 0 → above_bottom 64（同上）
```

`mineshaft` 的 Y=50 在数据里改不了，需要 Mixin 或接受它待在深部。

**验证**：forceload 一个已知有村庄的区块，用 `tools/decode_column.py <cx> <cz> <lx> <lz>`
看列里有没有 `oak_planks` 等建筑方块。

### 9.2 生物群系梯度适配 ⭐

`dimension/overworld.json` 内联了 **134 条** multi_noise 生物群系。当前 `depth` 分档：

- 131 条 `depth = 0`
- 1 条 `[0.1, 1.2]`（lush caves）
- 1 条 `[0.3, 1.2]`（dripstone caves）
- 1 条 `[1, 2]`（deep_dark）

`depth` 参数的语义是"相对地表的深度比例"，容器从 384 拉到 2048 后这些带会错位：
deep_dark 会跑到容器底部附近（y ≈ -300）而不是"地表下 1 个容器高"。
另外极高海拔（y > 400）目前仍是原版生物群系（雪原/山地），观感可能不匹配。

**起点**：先量一遍实际地形高度分布（4.1），再把 `depth` 带按"占容器比例"重标定；
极端高度可考虑新增/覆盖 `minecraft:jagged_peaks` 一类的高山生物群系。

### 9.3 顶部 fade 与 base_3d_noise 尾部

`final_density` 的 fade foot = 1451，当前 max 1470 已进入 fade 带（只削掉 2/9216 列，可接受）。
若要更高的山，必须同时下调 fade foot 或改 `base_3d_noise` 尾部——注意 fade 是保护机制，
去掉后峰顶会直接撞 1535 天花板变成平坦切面。

### 9.4 `overworld_amplified/{factor, offset}` 未重调

这两个文件（35 KB / 61 KB）是**原版巨型嵌套 spline**，控制大陆尺度分布与
`depth` 的 spline 坐标来源。当前只改了 `depth` 的输出映射，没有动这两棵树的输入尺度。
如果要改变"大陆/海洋的宏观格局"，需要从这里入手。

### 9.5 性能

服务端在 2048 容器下生成新区块明显比原版慢。可考虑的方向：
`size_horizontal` 加大（减小区块插值 cell）、裁掉过深的地下段（当前保留了 512 格地下）、
或提供配置项按需降高度。

### 9.6 工程质量

- **没有 LICENSE 文件**（`fabric.mod.json` 里写的是 MIT，但仓库里没有实际 LICENSE 文件）。
  `build.gradle` 的 `jar { from("LICENSE") }` 会静默跳过——不会报错，只是许可证没打进去。
  补之前需要先决定用什么许可证。
- 没有单元测试 / CI。地形验证全靠 `tools/` 下的脚本，脚本本身也依赖机器上的 JDK 路径
  （`terrain_probe.py` 要读 `build/probe-cp.txt`，而它由 Gradle 任务生成）。
- 工具脚本没有 `--help` 之外的自检。改动工具时建议先用小窗口（`--grid 8 --spacing 16`）
  冒烟一遍，确认 CSV 有内容、分位数合理，再上大网格。

---

## 10. 推荐的接力路线

1. **先跑通构建与离线探针**（第 1、7.1 节），确认能复现 4.1 的基线数字。这一步不通，后面全是盲改。
2. **补 LICENSE**，把 `build/` 下的对账脚本挪进 `tools/`。
3. **做 9.1 结构适配**：纯数据覆盖，风险低、见效快，是当前最明显的体验缺陷。
4. **做 9.2 生物群系适配**：需要先有可信的高度分布数据。
5. 最后再考虑 9.3/9.4 的地形精修——那是锦上添花，且改坏了很难回滚。

每次改完地形数据，务必重跑 7.1 并对照 4.1；改完结构/群系则走 7.2。

---

## 11. 参考：8 个验证过的容器配置

用官方 codec 实测，以下 `(min_y, height)` 均合法（`min_y + height ≤ 2032`、`height ∈ [16,4064]`）：

```
-128 / 640      -512 / 2048 (top 1535)     -1024 / 2048
-512 / 1536     -2032 / 4064               -496 / 2528
```

被拒的例子：`-512/2560`（超 2032）、`-512/4096`（`Value 4096 outside of range [16:4064]`）。

换容器时，以下全部要跟着改，缺一不可：

1. `dimension_type/overworld.json` 的 `min_y` / `height` / `logical_height`
2. `noise_settings/overworld.json` 的 `noise.min_y` / `noise.height` / `sea_level`
3. 所有密度函数里的 `y_clamped_gradient` 端点（含 `final_density` 的 fade foot）
4. `surface_rule` 里的 `{"absolute": Y}` → `{"above_bottom": Y + 64}`
5. `overworld_amplified/depth.json` 的 spline（重新拟合，不要手改）
6. 熔岩线由 Mixin 自动跟随 `min_y`，无需改（除非你移除 Mixin）
