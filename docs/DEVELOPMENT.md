# IsparkTerrain 开发交接文档（接力开发用）

> 面向下一个接手这个仓库的人（或未来的自己）。读完这份文档应能：理解地形为什么长这样、
> 怎么改、怎么验证、哪里还有坑。
>
> 状态基线：**v0.2.0-dev，地形 / 结构 / 生物群系三段均已适配并验证；LICENSE 与 CI 已补齐。**
>
> v1.2.0 地形快照：高度图生成器（见 [HEIGHTMAP-GENERATOR.md](HEIGHTMAP-GENERATOR.md)）新增
> `landform.peaks`（山脉掩码 + 多组旋转 ridged 角峰 + 冰斗 + U 型谷）、`surface.snow_depth*`
> （按海拔增厚的雪层）与 `rivers.source_height/source_fade`（高处河流淡出）；代码缺省
> `peaks.enabled=false`、雪厚 1、源头淡出关闭，旧存档逐格不变。
>
> v1.1.0 地形快照：`landform.coast`（三段式海岸剖面 + 山体离岸缓冲）与 `landform.relief`
> （8 邻域平滑 + 尖峰限幅），打包 JSON 启用并把 `continents` / `landform` 调为 4 octave。
>
> 仓库历史与一次重要的分支融合（远端 v0.2.0 × 本地 WIP）见 [combine.md](../combine.md)。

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

### 1.1b Linux / CI 环境（v0.2 新增）

```bash
mise install java@21.0.13.1+2.0.LTS
export JAVA_HOME=/root/.local/share/mise/installs/java/21.0.13.1+2.0.LTS
export PATH="$JAVA_HOME/bin:$PATH"

# 代理只注入当前 shell，绝不写进 gradle.properties
export JAVA_TOOL_OPTIONS="-Dhttp.proxyHost=127.0.0.1 -Dhttp.proxyPort=18080 \
  -Dhttps.proxyHost=127.0.0.1 -Dhttps.proxyPort=18080 \
  -Dhttp.nonProxyHosts='localhost|127.0.0.1'"

sh gradlew build --no-daemon           # wrapper 无可执行位，用 sh
sh gradlew printProbeClasspath --no-daemon
```

- 默认 JDK 是 25，Loom 需要 21，必须显式切。
- shell 有 `http_proxy/https_proxy` 但 JVM 不读，必须走 `JAVA_TOOL_OPTIONS`。
- `tools/` 下的探针按 `JAVA_HOME/bin` → `PATH` 找 `java`/`javac`，不再硬编码 Windows 路径。
- CI 见 `.github/workflows/build.yml`：Temurin 21 + `sh gradlew build --no-daemon`，不跑探针。

### 1.2 构建

```powershell
.\gradlew.bat build --no-daemon      # 产物 build\libs\issparkterrain-0.2.0.jar（约 30 KB）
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
    data/minecraft/...                       # **23 个世界生成 JSON，全部交付物**（见 3.1）
tools/                                       # 33 个 Python 脚本（见第 6 节）；_javaenv.py 是公共路径解析
.github/workflows/build.yml                  # CI：Temurin 21 + sh gradlew build
LICENSE                                      # MIT，随 jar 打包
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
mod_version=0.2.0
maven_group=com.isspark
archives_base_name=issparkterrain
```

`gradle.properties` **必须不含** `-Djavax.net.ssl.trustStore=NONE` 之类参数——仓库初版里有一行指向
不存在的 `./java.security`，会让所有 HTTPS 抛 `SSLException: the trustAnchors parameter must be non-empty`。
已被删除，不要加回来。

---

## 3. 数据层（JSON）

```
data/minecraft/
├── dimension/overworld.json             78 KB   134 条内联 multi_noise 生物群系
├── dimension_type/overworld.json         571 B  min_y/height/logical_height
└── worldgen/
    ├── noise_settings/overworld.json     ~112 KB noise_router / surface_rule / sea_level
    ├── structure/                               ancient_city / trial_chambers（above_bottom）
    ├── placed_feature/                          35 个矿石/地下地物（v0.3 按地表 p50=0 重锚）
    └── density_function/
        ├── shift_x.json, shift_z.json
        ├── issparkterrain/                      river_* 刻槽链 + biome_continents/climate_depth/surface_pred
        ├── overworld/{base_3d_noise, continents, depth, erosion, ridges}.json
        ├── overworld/caves/{entrances, noodle, spaghetti_2d}.json
        └── overworld_amplified/{depth, factor, jaggedness, offset, sloped_cheese}.json

data/issparkterrain/worldgen/
├── configured_feature/waterfall.json          自定义瀑布（G8）
└── placed_feature/waterfall.json              count 6 + height_range 150..180
```

**`minecraft/` 下必须齐的 density_function 仍是 15 个**（2 根级 + 5 overworld + 3 caves + 5 amplified）。
少一个就会让原版引用落到 vanilla 数据上（静默，不报错）。
`issparkterrain/` 下是**额外**函数（刻槽链 + 3 个实验函数），
其中刻槽链被 `noise_router` 引用；`biome_continents/climate_depth/surface_pred` 仍未被引用，
删除它们不会改变地形。v0.3 删除了不再被引用的 `river_base_initial.json`。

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
不是内联对象；`final_density` 是内联大树。v0.3 起
`initial_density_without_jaggedness` 也改成字符串引用 `minecraft:issparkterrain/river_carve`
（原解析近似在 2048 容器下差 490 格，见 9.10 / G3）。

### 3.3 三个决定地形的机制

#### (a) 分位数映射 —— `overworld_amplified/depth.json`（1.9 KB，v0.3 起）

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
               "min": -1.5, "max": 0.810,
               "input": {"type":"minecraft:spline",
                         "coordinate": "minecraft:overworld_amplified/offset",
                         "points": [ …10 个节点… ]}}}
```

（v0.2 里 `coordinate` 内联了整棵 offset 树，文件 161 KB；v0.3 起改为字符串引用，
本地 `overworld_amplified/offset.json` 就是原版 amplified 的 offset，功能等价。）

`spline` 是**单调映射 → 分位数守恒**，所以节点值就是答案，不需要反复扫参。
10 个节点（`location` = offset 值，`value` = 输出 offset）：

| location | value | derivative |
|---|---|---|
| -1.43994 | -2.55322 | 0 |
| -1.40332 | -2.55312 | 0.3018 |
| -1.37549 | -2.53377 | 5.4974 |
| -1.31836 | -2.08605 | 3.4653 |
| -1.08398 | -1.52361 | 1.5337 |
| -0.75146 | -1.21658 | 1.1747 |
| -0.58740 | -0.94025 | 0.5829 |
| 0.19607 | -0.66428 | 0.6802 |
| 0.38232 | -0.28068 | 0.6654 |
| 1.40332 | 0.13904 | 0 |

⚠️ `value` 低于 -1.5 或高于 0.810 的部分会被外层 `clamp` 截掉，所以前四个节点
在成品里是"饱和段"（不要把 -2.55 当成实际 offset 读）。

目标是（分位数 → 容器高度比例）：
- **v0.2（Wilds 参考）**：`p50=14.0% / p90=31.5% / p99=59.5% / max=77.4%`
- **v0.3（G1 中度抬升）**：`p50=28.0% / p90=47.0% / p99=62.0% / max=77.0%`

档位在 `tools/fit_quantile.py` 的 `PROFILES` 里，`--target wilds|g1` 选择；
两档都可复现，不要手改节点值。9.10 有 G1 的实测结果与代价。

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

### 3.4 v0.2 新增的两类数据改动

**surface_rule 绝对 Y 重锚**（`noise_settings/overworld.json`，10 处 `anchor.absolute`）。
按海平面比例缩放：`newY = round(165 + (oldY - 63) × 5.3333)`。

| 旧 | 新 | 用途 |
|---|---|---|
| 60 | 149 | 红树林沼泽水面下沿 |
| 62 | 160 | 沼泽水面下沿 |
| 63 | 165 | 海平面（4 处） |
| 74 | 224 | 恶地分层（2 处） |
| 97 | 346 | 恶地粗土 |
| 256 | 1194 | 橙色陶土上限 |

只改 `surface_rule` 里 `y_above` 的 `anchor`；`vertical_gradient` 的 `above_bottom` 与
`y_clamped_gradient` 的 1451/1536 不要动。

**结构覆盖**（`worldgen/structure/{ancient_city,trial_chambers}.json`）：由
`tools/adapt_structures.py --apply` 生成，只改无 `project_start_to_heightmap` 的地下结构，
详见 9.1。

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
统一按项目根解析（`_javaenv.path()`），探针的 Scratch 落在 `.tmp\`。`tools/` 下有 33 个 `.py`（含 `_javaenv.py`）。

### 6.1 生成 / 探针

| 脚本 | 用途 | 关键参数 |
|---|---|---|
| `regen_worldgen.py` | 从原版 jar 重新生成全部 worldgen JSON | `--height 2048 --min-y -512 --preset amplified` |
| `expand_density.py` | 把 `minecraft:overworld/depth` 这类引用**内联展开** | `--settings <path> --out <path>` |
| `terrain_probe.py` | 用真实 MC codec 采样 `final_density`，输出剖分位 | `--settings --min-y --height --grid --spacing --origin-x --origin-z --csv-out --quiet` |
| `density_column.py` | 逐 Y 打印单列 final/initial 密度；`--depth-scan` 采样 `depth` 路由，`--biome-scan` 统计各高度实际选中的群系 | `--settings --x --z` / `--depth-scan` / `--biome-scan --dimension --ys --grid --spacing` |
| `adapt_structures.py` | 把无 heightmap 投影的地下结构 `absolute` 改成 `above_bottom` | 无参数=表格预览；`--apply` 写覆盖文件 |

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
| `density_candidates.py` | 对同一批列采样所有候选 2D 密度函数，与真实地表 Y 求 Pearson r，挑真正驱动高度的坐标 |
| `router_fit.py` | 从**已解析**的 `NoiseRouter` 取气候字段并与地表拟合（`density_candidates` 直接读注册表拿到的是常量，是假象） |
| `fit_surface.py` | 拟合 `surface(continents)`，让气候 `depth` 可以相对地表而不是相对绝对 Y |
| `depth_probe.py` | 沿一列从 `min_y` 走到顶部，报告每层群系选择器看到的气候参数与实际选中的群系（`rel = y − surface`） |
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

**先确认 `build/ex.json` 是当前资源展开出来的**（`expand_density.py` 的产物不会自动跟着
`src/main/resources` 走；2026-12 曾用它做过一次对账，exact 只有 17.4%，重展开后升到 42.4%）。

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

## 9. 剩余工作与已完成项（v0.2 更新）

### 9.1 结构高度适配 ✅ 已完成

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

**已落地（v0.2）**：`tools/adapt_structures.py` 是可重复运行的生成器
（不带参数只打印表格，`--apply` 才写文件）。它只改写**没有 `project_start_to_heightmap`**
的结构，规则与 `regen_worldgen.py` 的 `height_provider()` 一致：
`{"absolute": Y}` → `{"above_bottom": Y + 64}`。34 个原版结构里只有 2 个命中：

```
ancient_city    absolute -27     → above_bottom 37
trial_chambers  uniform -40..-20 → above_bottom 24..44
```

跳过：`bastion_remnant`（下界）、`end_city`（末地）、`trail_ruins`/`village_*`/
`pillager_outpost`（有 `WORLD_SURFACE_WG`，`absolute` 是相对偏移，改了会沉地）、
`mineshaft`/`stronghold`（无 `start_height`，Y 在代码里）。

**实测（全新世界，seed 12345）**：古城深板岩砖在 -470..-499、上下均为 stone/deepslate，
-500..-370 无 water/lava；试炼密室凝灰岩砖 -456..-475、结构最低点 -508、9 个区块内 lava 数为 0；
村庄 y 164..173、前哨 164..181，均未下沉。

`mineshaft` 的 Y=50 在数据里仍改不了，需要 Mixin 或接受它待在深部（当前接受）。

### 9.2 生物群系梯度适配 ✅ 已完成（有残留限制）

`dimension/overworld.json` 内联 134 条 multi_noise：131 条 `depth = 0`，另外三条已重标定。

**测量**：`python3 tools/density_column.py --settings build/expanded.json --depth-scan`
（16×16，512 格间距，origin -6144,-6144）给出 `d(Y)` 的 p50：

```
Y      -512   -400   -300   -221   -100     0    165    400   1000
p50  +0.359 +0.195 +0.048 -0.068 -0.245 -0.391 -0.633 -0.977 -1.856
```

单列对照（地表 -320 处 depth ≈ -0.06）确认：`depth` 以地表为 0，向下为正。
地下可用厚度中位数 284 格（-228 → -512），原版 127 格，容器拉伸 2048/384 = 5.333，
因此缩放系数 `(284/127) / 5.333 ≈ 0.42`：

| 群系 | 原值 | 新值 |
|---|---|---|
| `lush_caves` | `[0.1, 1.2]` | `[0.04, 0.5]` |
| `dripstone_caves` | `[0.3, 1.2]` | `[0.13, 0.5]` |
| `deep_dark` | `[1, 2]` | `[0.42, 0.84]` |

**不要**用「绝对 Y 比例」直接反推（那样会得到 `[-0.33, -0.07]`），实测会让 lush 跑到
y=0/165/400 的地表与空中——洞穴带必须严格为正。

**离线验证**（`--biome-scan`，32×32=1024 列；深暗/滴水/繁茂 命中数）：
-512 → 10/35/49，-450 → 7/19/37，-350 → 4/10/26，-250 → 0/8/15，0 → 0/2/6，165 → 0/1/2。

**游戏内验证**：`deep_dark` 在 -500..-475 命中、-450 起失败；`dripstone_caves` 在
-500..-450 命中、-400 起失败；`lush_caves` 出现在 -155（该列地表 164，确为地下）；
`plains`/`desert` 仍位于 y=165 地表。

**残留限制**：`overworld_amplified/depth` 的 spline 被 clamp 在 `[-1.5, 0.822]`，
横向噪声（±0.4）与整段地下梯度（0~0.43）同量级，所以洞穴落位由气候噪声主导，
`deep_dark` 顶端实测在 -460 左右而不是 -221。要真正把它抬到 -221 必须改 depth 函数
本身（属 9.4 一类改动，需要重新拟合）。

### 9.3 顶部 fade 与 base_3d_noise 尾部

> **v0.3.0 结论**：G1 后 max=1400、顶部 32 格 0 列，fade 起点 1451 从未被触发，
> 不需要改。见 9.10(f) 与 OPEN-GAPS G4。

`final_density` 的 fade foot = 1451，当前 max 1470 已进入 fade 带（只削掉 2/9216 列，可接受）。
若要更高的山，必须同时下调 fade foot 或改 `base_3d_noise` 尾部——注意 fade 是保护机制，
去掉后峰顶会直接撞 1535 天花板变成平坦切面。

### 9.4 `overworld_amplified/{factor, offset}` 未重调

> **v0.3.0 结论**：G1 前后坡度剖面基本不变（p90 1.555→1.453、>45° 17.0%→17.1%），
> 重调只会破坏现状，实测无需改。见 9.10(f) 与 OPEN-GAPS G5。

这两个文件（35 KB / 61 KB）是**原版巨型嵌套 spline**，控制大陆尺度分布与
`depth` 的 spline 坐标来源。当前只改了 `depth` 的输出映射，没有动这两棵树的输入尺度。
如果要改变"大陆/海洋的宏观格局"，需要从这里入手。

### 9.5 性能（已量化，未优化）

基线（`python tools/perf_probe.py --repeat 1`，9216 列 = 96×96 @128，本容器 2 核）：

| 阶段 | 耗时 | 单位成本 | 子进程峰值 RSS |
|---|---|---|---|
| `expand_density` | **0.12 s** | — | 28 MB |
| `terrain_probe`（9216 列） | **637.6 s** | **69.2 ms/列** | 480 MB |

与 9.9.1 记的 653 s（71 ms/列）一致，说明测量本身稳定、差异是机器状态而非数据改动。
拆解方向（未做）：`size_horizontal` 已试并回退（9.9.3 / F2），下一步只剩"洞穴/aquifer 分支
各占多少"这种分段剖析，不改地形外观；`perf_probe.py` 的 `--repeat` 可直接取中位数做前后对比。

### 9.6 工程质量 ✅ 已补齐

- **LICENSE**：根目录已有 MIT（`Copyright (c) 2026 Ispark`），`jar { from("LICENSE") }`
  会把它打进 jar（`jar tf ... | grep -i license` 可验证）。
- **CI**：`.github/workflows/build.yml`，Temurin 21 + `python3 tools/smoke.py --skip-expand`
  + `sh gradlew build --no-daemon`；`release.yml` 在 `push tags v*` 时构建并上传 jar。
  两者都不跑 11 分钟探针。
- **`tools/smoke.py`**（秒级）：全部工具 `py_compile`、68 个 JSON 逐个查 BOM/解析、
  结构 `start_height.absolute` 不得落在原版 -40..-20、`probe-cp.txt` 0 条缺失、
  `expand_density` 全解析（无 classpath 的 CI 用 `--skip-expand` 跳过最后一项）。
- **`tools/perf_probe.py`**：分段计时 + `ms/列` + 子进程峰值 RSS，CSV 输出、`--repeat` 取中位数。
- 仍**没有单元测试**；地形验证依赖 `tools/` 脚本，脚本按 `JAVA_HOME`/`PATH` 找 JDK。
- 改动工具时先用小窗口（`--grid 8 --spacing 16`）冒烟，再上大网格。

### 9.7 未接入的实验：让 `depth` 相对地表（失败，留档）

9.2 的残留限制（`deep_dark` 顶端只到 -460 而不是 -221）根因是 `depth` 由**绝对 Y** 线性映射：

```
depth = 1.5 − (y − min_y) × 3 / height
```

它只在"地形贴着 y=64..150"时才有意义。想彻底修好，必须把 `depth` 变成**相对局部地表**的量。
本仓库里有三个为此写的密度函数，**当前未接入**（`noise_router` 仍指向原版）：

| 文件 | 作用 |
|---|---|
| `issparkterrain/biome_continents.json` | 用 `overworld_amplified/offset` 的 3 点 spline 重映射 continents（-0.7871→-1.05, 0.759368→-0.175, 1.4508→1.0） |
| `issparkterrain/surface_pred.json` | `biome_continents` 的 12 点 spline，value −425…488，试图直接预测地表 Y |
| `issparkterrain/climate_depth.json` | `clamp(0.45 + (surface_pred − y) × 0.0078125, −1.5, 2.0)` |

**为什么放弃**：`surface_pred` 对陆地系统性低估约 **527 格**（1024 列采样中陆地仅 63 列，
`|err| < 32` 的命中率 **0%**）。它不可用之前不能接管 `depth`，否则地表会整片落进
`deep_dark`/`lush_caves` 带——实测就是这样。

**教训**：`density_candidates.py` 直接从注册表读 `overworld_amplified/offset` 得到的是**常量**，
因为 vanilla 的 `RandomState.create` 会用 visitor 重新绑定（cache + 真实噪声实例），
注册表里的裸实例不是生成时用的那个。要对拟合**必须**用 `router_fit.py` 从已解析的
`NoiseRouter` 取值。这条弯路走完了才发现，写在这里省下一次。

**若要重启这条线**：先用 `router_fit.py` 找出与地表 Pearson r 最高的路由字段，
再用 `fit_surface.py` 拟合 `surface(continents)`，最后用 `depth_probe.py` 沿列核对
`rel = y − surface` 是否与 9.2 的目标带一致。三步都通过才允许改 `noise_router`。

### 9.8 地物与矿石高度适配 ✅ 已完成（P0）

`placed_feature` 的 `height_range` 是原版为 -64..320 容器标定的高度。容器换成
-512..1535 后，`ore_diamond` 的 `above_bottom -80..80` 实际落在 y -592..-432（大半在世界底以下），
`monster_room` / `lake_lava_underground` 的 `absolute 0 .. below_top 0` 则让它们只能待在山体里。

**维度判定要先反查**：1.21.4 的 placed_feature 文件**没有 `biomes` 字段**，维度信息只在
`worldgen/biome/*.json` 的 `features` 里。`adapt_features.py` 扫一遍群系建反查表，
再交给 `adapt_structures.dimension_of` 判下界/末地。

生成器：`tools/adapt_features.py`（无参数=表格预览，`--apply` 落盘，`--only ore_` 分批）。
换算（计划决定 D1；`SURFACE=-228` 是 4.1 实测地表 p50）：

```
k      = 284 / 127 = 2.236
y_new  = round(-228 + (y_van - 63) * k)      clamp(-512, 1535)
{"absolute": y} / {"above_bottom": y}  ->  {"above_bottom": y_new + 512}
```

`below_top` 保持原值（它相对容器顶，语义没坏）。只改矿石与地下结构性地物（D2）：

| 地物 | 原 | 新 |
|---|---|---|
| `ore_diamond` / `_buried` / `_large` | trapezoid `above_bottom -80..80` | `above_bottom 0..179`（-512..-333） |
| `ore_diamond_medium` | uniform `absolute -64..-4` | `above_bottom 0..134`（-512..-378） |
| `ore_coal_lower` | trapezoid `absolute 0..192` | `above_bottom 143..572`（-369..60） |
| `ore_iron_middle` | trapezoid `absolute -24..56` | `above_bottom 89..268`（-423..-244） |
| `monster_room` | `absolute 0 .. below_top 0` | `above_bottom 143 .. below_top 0`（-369 起） |
| `monster_room_deep` | `above_bottom 6 .. absolute -1` | `above_bottom 13..141`（-499..-371） |
| `lake_lava_underground` / `fossil_upper` | `absolute 0 .. below_top 0` | `above_bottom 143 .. below_top` |
| `amethyst_geode` | `above_bottom 6 .. absolute 30` | `above_bottom 13..210`（-499..-302） |

**35 个文件**被改写。跳过的：下界 34、末地 5、装饰性地物 116（树/花/pile，它们跟
`WORLD_SURFACE_WG`，改了反而会沉）、`ore_gravel` 与 `spring_lava*`（换算后与原值同值，不写文件）、
`lake_lava_surface`（无 `height_range`）。另有 44 个"未知维度"是树/堆叠类，只在父地物的
`features` 里被引用、不在群系清单里，同样不动。

**离线验收**：`ore_diamond` = `above_bottom 0..179`；全表无 `above_bottom` 越界（0..2047）；
jar 内 `placed_feature/*.json` = 35，`json.load` 全通过、无 BOM、每个文件只差 `height_range` 一项；
9216 列基线六项数字零变化（地物不参与 `final_density`）。
**游戏内抽样尚未跑**：钻石 -500..-460、煤/铁 -330..-260、`spawner` 全部位于当地地表以下。

### 9.9 河流刻槽 ✅ 已接入（P1b，有残留限制）

**症状**（9.2 的延伸）：`river`/`frozen_river` 占 6.9% 但地表 p50 是 **-390**、最高 16；
海平面带 140..190 的 46 列里 river **0** 条。不是"悬崖上的河"，是**深海里的河**：水本来就有，
错的只是群系标签。

**P1.6 原方案的闸门被实测否掉。** 原计划用 `spline(overworld_amplified/offset)` 做横向窗函数，
理由是 `r(surface, offset) = 0.839`。但**相关系数高不等于能当闸门**：

| (x,z) | offset | surface |
|---|---|---|
| 4352, -6144 | -0.748 | **-1** |
| -6144, -6144 | -0.783 | **-320** |

两列 offset 只差 0.035（折算约 24 格），地表却差 319 格。原因是 `depth` 只承载"平滑项"，
真正决定高度的是 `base_3d_noise`（±1.7），而 JSON 里**无法在固定 y 上求值任何一个带 y 的噪声**
（`minecraft:noise` 只能靠 `y_scale: 0` 变成二维），所以"横向高度闸门"在 1.21.4 的
density_function 词汇表里**做不到**。任何 `spline(offset)` 窗口的假阳性都会把山脉整段削到 165。

**实际接入**（4 个新文件，`final_density` 只改一行）：

```
river_base           = 原来的 squeeze(...) 子树（原样搬出，避免重复求值）
river_mask           = spline(abs(old_blended_noise(xz_scale 0.01, y_scale 0.001)))  1 → 0
river_height_window  = spline(y)  0@120 → 1@140 → 1@172 → 0@210
river_carve          = river_base − 0.02 · mask · window
final_density        = min(river_carve, overworld/caves/noodle)
```

三处偏离 P1.6，都是被上面的实测逼出来的：

1. **闸门换成 y 方向窗口 + 有界减法**，不用 offset：减法只降低密度、不会抬高，所以
   P1.6 坑 1（`lerp` 把海洋列填成石头）结构上不可能发生；y 窗口保证 y>210 的山体完全不动。
2. **没有硬河床**（`min(S, bed)`）：`min` 让 y>166 一律变空气，山脉列在窗内会被整段砍成
   "悬浮山"，加 K 上限又会让 `min` 失效——实测 `max(min(S,bed_m), S−K·p)` 只刻动 2/2304 列，
   等于没接。硬河床必须配横向闸门才安全，而闸门不存在。
3. **噪声用 `old_blended_noise`** 而不是新注册的 `noise/issparkterrain_river.json`：
   离线探针用 `VanillaRegistries.createLookup()`，新噪声 id 解析不了，`expand_density` 之后
   就测不了。`old_blended_noise` 自带参数、无需注册表，离线与游戏内一致。

**实测（seed 12345，48×48 / spacing 256 / origin -6144，2304 列）**

| 指标 | 基线 | 接入后 |
|---|---|---|
| 改变列 | — | 14 / 2304 = **0.61%**，位移 -1..-67 格 |
| 新淹没列（≥165 → <165） | — | **4**（177→157、178→159、193→151、203→136） |
| min / p10 / p50 / p90 / p99 / max | -471 / -428 / -225 / 101.4 / 646 / 1284 | **逐位相同** |

**9216 列正式验收**（96×96 / spacing 128）：`min -471 / p10 -427 / p50 -228 / p99 645.9 / max 1470`
全部不变，`p90` 111 → **110.5**（-0.5 格，判据 ≤6）；改变 41 列 = **0.44%**，
其中 **15 列新淹没**；位移 >20 格的有 18 列、>40 格的 6 列。

位移最大的那列要单独说明：`(-4608, 6016)` 192 → -1（-193），邻列全部 0 位移。用
`density_column.py` 对照剖面后确认**不是深坑**：该列本来就是"夹心"列（192、160..185、128..136
三片 `|d|<0.007` 的薄浮空岩层），0.02 的密度差把这三片整体抹掉，最上面的实体落到 -1 的基岩，
所以"地表"读数跳了 193 格。这类列在基线里就有 298/2304（地表读数恰好 -1），不是本次引入的。

**残留限制（写进 README）**

- 世界只有 **1%** 的列落在海平面 ±20 格内（实测 -400..0 占 64%、0..160 占 8%、160..190 仅 0.7%），
  所以"海平面上的河"天然只可能出现在这 1% 里；2304 列里只有 4 列真正形成水面。
  这不是实现问题，是 9.4 的高度分布问题。
- 河道不跟 `river` 群系走（群系带里根本没有 y>16 的列），所以会出现"只有水、群系不是 river"的河。
- 密度场在部分列上近乎平（`d` 在数百格内都在 ±0.005），同样的密度差在这些列上折成 30–70 格，
  会挖出偏深的水道；窗函数把它们限制在 y≤210。
- `initial_density_without_jaggedness` 已同步刻槽，但见 9.9.1 末段：**没有可观察效果**，
  因为该字段本来就整段判空。

### 9.9.1 P1.7 执行结果（2026-12-12，A1+A2+A4）

**参数定稿**（都在 `density_function/issparkterrain/`）

| 文件 | 旧 | 新 |
|---|---|---|
| `river_mask` | `1@0.008 → 0@0.020` | `1@0.006 → 0@0.040`，外套 `cache_2d` |
| `river_height_window` | 0@120 / 1@140 / 1@172 / 0@210 | **0@140 / 1@152 / 1@172 / 0@200** |
| `river_step`（新） | — | `s<0.02→1.0`、`0.02..0.16→2.0`、`≥0.16→3.0` |
| `river_step_noise`（新） | — | `cache_2d(old_blended_noise xz_scale 0.02)` |
| `river_carve_term`（新） | 内联在 `river_carve` | `−0.02·mask·window·step`，`final` 与 `initial` 共用 |
| `river_base_initial`（新） | — | 原 `initial_density_without_jaggedness` 子树 |

标定都是实测，三处与计划不同：

1. **掩码阈值 0.040，不是计划里的 0.085**：`abs(noise)` 在 4096 点网格上的分布是
   `<0.020` 10.6%、`<0.040` 20.1%、`<0.085` **43.7%**。计划把 0.085 当成"覆盖 22%"写错了，
   真按 0.085 会把半个世界浅刻一遍。
2. **台阶档界 0.02 / 0.16**：同一噪声的 62 / 89 分位（计划初值 0.10 / 0.45 作废）。
3. **必须套 `cache_2d`**：`old_blended_noise` 的 `y_scale` 下限是 **0.001**（写 0 被 codec 拒绝），
   实测同一列 mask 从 y=60 的 0.43 漂到 y=220 的 0.95；套 `cache_2d` 后才是真正的二维列掩码，
   崖壁不再随高度倾斜。

**9216 列验收**（96×96 / spacing 128，对照不刻槽的 `ex.json`）

| 层 | 门槛 | 实测 | |
|---|---|---|---|
| 台阶（位移 ≥8） | ≤0.5% | 40 列 = **0.43%** | ✅ |
| 浅刻（位移 ≥2） | ≤5% | 55 列 = **0.60%** | ✅ |
| 分布 p50/p90/p99 | 漂移 ≤1 格 | min -471 / p50 -228 / p90 111 / p99 646 / max 1470 **逐位相同** | ✅ |
| 极限（扣除夹心列后） | ≤60 格 | 最小位移 **-56** | ✅ |
| 新淹没列 | — | **27**（P1b 15） | — |
| 湿崖壁（Δ 跳变 ≥8 且跨 165） | ≥1 | **15 段** | ✅ |

**高分辨率河段**（33×33 / spacing 32，对照 P1b 构建）

| 段 | 改变列 | 位移 | 新淹没 | 湿崖壁 |
|---|---|---|---|---|
| 1 (-3584,-256) | 15 (1.4%) | -8..+10 | 0 | 0 |
| 2 (1536,-1792) | 25 (2.3%) | -23..+20 | 1 | 1 |
| 3 (-4864,-3840) | 77 (7.1%) | -50..+65 | 8 | 3 |
| 4 (2048,3840) | 124 (11.4%) | -42..+68 | 16 | 3 |

**两个方法论更正（比参数更重要）**

1. 计划里那 4 个"P1b 已确认的河列"**是海面下的列，不是河**：第 1 段 55.6% 的列 `surface<165`、
   水深 p50 166，最大"水簇"588 列是整片海。
2. 绝对落差指标在本世界**没有意义**：32 格间距上 63.5% 的相邻列本来就差 ≥8 格（p50 19 / p90 101）。
   所以 `river_segment.py` 加了 `--control`：对照"同网格不刻槽"，量 **Δsurface 的邻列跳变**，
   而不是地形本身的落差。上表所有"湿崖壁"都是这个口径。

**7.3：同步了，但不可观察**

`initial_density_without_jaggedness` 已抽成 `river_base_initial` + 同一个 `river_carve_term`；
`final_density` 9216 列逐位不变（33×33 段 CSV 对比 `identical`）。
但 9.7 的判据（final / initial 的 topmost 差 ≤2 格）**不成立，且与本次改动无关**：
实测 `(-3584,-4608)` 列 `initial = -1.19`、`final = +0.005`，两者差 **600 格**，initial 在
y≥-433 整段判空。这是 9.2 `depth` 绝对锚定的后果，`−0.06` 的刻槽加在 `−1.19` 上改不了符号。
同步保留（语义正确、零副作用），**要等 9.7 修好 `depth` 才生效**。

**水平空腔：查过了，不是系统性问题**

逐列扫 `final_density` 的符号（64×64 / spacing 128 / origin -6144，4096 列），数"实体→空气→实体"的层数：

| | 多层列 | 空腔 ≥8 格 | 相对基线新增多层 |
|---|---|---|---|
| 基线（不刻槽） | 2231 (54.5%) | 1213 (29.6%) | — |
| P1.7 | 2231 (54.5%) | 1215 (29.7%) | **7 列**（另有 9 列层数减少） |

世界的**多层**列本来就占 54.5%（9.9 的夹心列是同一现象），刻槽只多出 **7/4096 = 0.17%**，
还被 9 列"层数减少"抵掉。逐列看新空腔确实存在，最干净的一例 `(-1664,-1280)`：1 层 → 2 层、
空腔 **50 格**、顶层仍是 212（山体内多了一个 50 格厚的洞）；其余几例叠在已有 3–6 层的列上，
无法单独归因。

**"多层"不等于"顶层是浮皮"**（对口径的校验，2304 列）：把地表定义改成"顶层实心段 ≥8 格厚的顶"，
与现有的"最上面正密度格"对比——**93% 完全一致**，4.0% 低 ≥8 格，0.65% 低 ≥50，0.17% 低 ≥200。
即 `terrain_probe` 的读数在 93% 的列上就是真地表，多层列里多出来的层是**地表以下**的空腔。
不要改用阈值法：`--threshold 0.02` 会让 88% 的列平移、中位 **-14**（近地表密度梯度平缓，
0.02 对应十几格），那是系统偏差而不是修正。

结论：**不回退参数**。要消掉这 0.17% 只能压 `K_peak`（3.0→2.0）或把窗口下缘抬到 150 以上，
代价是瀑布落差同步变小。

---

### 9.9.2 游戏内验证（V1，2026-12-12）

`gradlew runServer` + RCON，seed 12345、`generate-structures=false`、forceload 256 区块
@ `(-3328,-4608)..(-3073,-4353)`（`forceload` 794 s、`save-all flush` 78 s，服务端 2048 容器
下总耗时约 15 min）。

1. **刻槽列确实积水**。`(-3200,-4480)`：岩面 146（gravel）、水 147..164（18 格深）；
   `(-3272,-4400)`：岩面 93（gravel）、水 94..164（**70 格深**）。"台阶 + 底部水潭"成立。
2. **内部空腔是水，不是空气**。同一列 36..21、-13..-33、-235..-243 全是 `minecraft:water`
   ——aquifer 把密度 ≤0 的洞灌满。9.9.1 里"多层列"就是这个（G11），不是浮空石头。
3. **刻出来的是宽水盆，不是窄河道**。33×33@8 的岩石面图里 `y<165` 的连续区域跨度 ≥200 格，
   东侧直接接 210..250 高地；跨海平面的相邻列 145 条边、落差 p50 **71 格**。
   G9（河宽 150–200）在游戏内确认。
4. **离线 vs 游戏内对账**（同窗口 33×33@8）：exact 42.4%、within2 73.5%、within8 83.9%、p50 **0**；
   离群全部是叶子被 `column_surface.py` 当成岩石（`jungle_leaves` 在 218，探针 95）+ 薄皮列。
5. **取数坑**：196 列（12 个区块）在 forceload 完成后仍未落盘，工具直接跳过；
   另外 `build/ex.json` 是 P1b 期的旧展开（对账 exact 只有 17.4%），
   必须先按当前资源重新 `expand_density.py`。

**视觉（离线渲染，`tools/render_eye.py`）**

无客户端可用，改用「从 region 读方块 + 体素射线投射」出图（盒 `(-3248,-3152,-4528,-4432)`，
`y 40..240`）。只画几何、不画材质/光照，盒外一律天空。

| 图                                                     | 看到什么                                                     |
| ----------------------------------------------------- | -------------------------------------------------------- |
| [v1-top.png](img/v1-top.png)                          | 俯视 96×96：水成片，陆地是**岛状**，不是带状河道                            |
| [v1-slice.png](img/v1-slice.png)                      | 剖面 z=-4480：水面 164、水层 ~18 格、**水面与河床都近乎水平**；空气=黑          |
| [v1-eye-water.png](img/v1-eye-water.png)              | 低机位：水面向远处铺开，两岸近垂直石壁、顶上有草与树                               |
| [v1-eye-cliff.png](img/v1-eye-cliff.png)              | 80 格落差处：岸线是**细石柱/尖齿**，不是连续崖壁                             |
| [v1-eye-flyover.png](img/v1-eye-flyover.png)          | 高空：水域夹在林地之间，宽度接近"河"；盒边界即天际线，不能据此判断全图                     |

渲染出的**浮空薄壳已用 `decode_column.py` 核对为真**：`(-3160,-4480)` 是
草 206 / 土 204..205 / 石 195..203 / **空气 165..194** / 水 146..164 ——
一块 12 格厚的浮岛悬在水面上方 30 格。剖面图左上那棵"悬空树"同理。
这类碎块**不是基础地形**：它由 9.9 的 `river_height_window`（140..200）把峰体挖掉一条横带造成，
收窄掩码后同一列的空隙消失——详见 9.9.3。也因此 P3.2 试 `size_horizontal` 时，
除了看耗时，还要用这套出图做一次目视对比（该参数对 `terrain_probe` 结构性失明）。

### 9.9.3 收紧掩码 + `size_horizontal` 试验（2026-12-12，前者保留、后者回退）

按"修浮空薄壳"的设想改了两处，结果只有一处成立：

| 改动               | 离线（9216 列）                          | 游戏内（同窗口重生成 + 渲染）                                            | 结论     |
| ---------------- | ---------------------------------- | ------------------------------------------------------------ | ------ |
| `river_mask` 0.040→**0.020** | 被刻列 40 → **30**（台阶 ≥8 格）           | `(-3160,-4480)` 那块"浮岛"**合上了**；z=-4480 剖面的 18 格深水盆收窄成窄槽 | **保留** |
| `size_horizontal` 1→**2** | **完全看不见**：exact 99.7%、p50 0        | 地形整体变了（同窗口水面几乎消失、地表抬 30–40 格）；forceload 794→**814 s**（无收益） | **回退** |

**关键纠正：那块浮岛是刻槽造成的，不是基础地形。** 9.9.2 里我写的是"来自基础地形"，
错。证据：`(-3160,-4480)` 原来 草 206 / 石 195..203 / **空气 165..194** / 水 146..164，
空隙 165..194 正好落在 `river_height_window` 的 140..200 内；把掩码收窄到 0.020（刻槽不作用到该列）
之后，同一列变成 草 206 / 石 203..-66，**空隙消失**。即"窗内峰被挖掉一条横带 → 上半截变浮空"。

**为什么 `size_horizontal` 不可用**：`terrain_probe` 直接求 `final_density`，
绕过了 `NoiseChunk` 的 cell 插值，所以离线对 `size_horizontal` **结构性失明**
（这次实测 exact 99.7% 就是证据）。它的真实效果只能进游戏看，而看到的效果是"整片地形重排"，
超出 P3"不改外观"的前提，且没有任何耗时收益（`1<<size_horizontal` = cell 2→4 格，
不是原先以为的"1 格 → 2 格"）。

**留下的缺口**：收窄掩码只是减少刻槽面积，`river_height_window` 挖横带的机制仍在——
只要某列在 165..200 内有山体、且 `K·mask` 超过局部密度梯度，仍会切出浮空薄片。
重测见 9.9.4：0.020 下刻槽**不再净增**薄壳。

---

### 9.9.4 0.020 掩码复验 + 薄壳归因 + 自动选址（2026-12-12）

**9216 列（96×96 @128，origin -6144,-6144）** 对照 `cols_base`（不刻槽）

| 判据 | 0.040（9.9.1） | **0.020（本次）** | |
|---|---|---|---|
| 台阶（≥8） | 40 列 0.43% | **25 列 0.27%** | ✅ 门槛 ≤0.5% |
| 浅刻（≥2） | 55 列 0.60% | **29 列 0.31%** | ✅ 门槛 ≤5% |
| 新淹没列 | 27 | **15** | — |
| 湿崖壁（128 网格，Δ 跳变 ≥8 且跨 165） | 15 段 | **11 段** | ✅ ≥1 |
| 极限位移 | -56 | **-56** | ✅ ≤60 |
| p50 / p90 / p99 / max | -228 / 111 / 646 / 1470 | **逐位相同** | ✅ 漂移 0 |
| exact / within8 | 99.7% / — | **9186 (99.7%) / 9194 (99.8%)** | — |
| 刻槽带宽（窄边，128 分辨率） | — | **p50 128 / p90 256** | 见 G9 |

**4 段高分辨率（33×33 @32）**：选址由 `river_segment --auto-sites 4` 自动给出
（"新淹没"聚类 + 深刻带补位），不再是 P1.7 手选的 4 个坐标；因此这 4 段是**最重**的河段，
数字不能与 9.9.1 的表直接横比（那 4 段里有一段只改了 15 列）。

| 段 | 中心 | 改动 ≥8 | 位移 | 新淹没 | 湿崖壁 | 带宽 p50 / max |
|---|---|---|---|---|---|---|
| 1 | -2752,-4992 | 43 (3.95%) | -171..0 | 30 | 5 | 96 / 128 |
| 2 | -4928,-3840 | 32 (2.94%) | -48..0 | 19 | 5 | 160 / 160 |
| 3 | -4011,-5035 | 20 (1.84%) | -415..0 | 8 | 2 | 64 / 128 |
| 4 | -4054, 5077 | 57 (5.23%) | -50..0 | 25 | 5 | 96 / 224 |

**G13 薄壳归因（`--min-solid 8` 新增口径）**

| 范围 | 薄壳 ≥8 格（刻槽） | 薄壳 ≥8 格（不刻槽） | 改差 / 改好 |
|---|---|---|---|
| 9216 列 @128 | 653 (7.09%) | 655 (7.11%) | **1 列 / 4 列** |
| seg1 33×33 @32 | 82 / 1089 (7.53%) | 88 / 1089 (8.08%) | **2 列 / 9 列** |

结论：**0.020 掩码下刻槽不再净增薄壳**。幸存的那 7.09% 薄壳在不刻槽的 `river_base` 上一样存在
（与 G11/G12 的"54.5% 多层列"同源），刻槽甚至把一部分薄盖挖掉（改好 9 列）。
9.9.2 里那块"整块浮岛"的量级已降到个位数；`river_height_window` 的挖横带机制仍在，
只有在"薄盖 + 下方本来就是空腔"的列上才会切出新壳，属于已接受的残余（同 G10）。

大位移列（-171、-415）不是"切出深谷"，而是**薄盖被切走后露出了原有空腔**：
这类列在不刻槽构建里 `surface - surface_min_solid` 本来就有 400+ 格。
所以不能用 `min(Δ)` 单独衡量"河有多深"。

**G9 河宽**：0.020 下刻槽带窄边 p50 64–160、max 224 格（0.040 时估计 150–200，且只能靠 33×33
手工段确认）。仍比"河"宽，但已从"水盆"回到"宽河道"；再窄要动 `river_mask` 的斜率，会连带给
掩码覆盖率打折，暂无必要。

***

### 9.10 v0.3.0：G1 高度抬升 + 结构/瀑布/群系对齐（2026-12-12）

用户批准"中度抬升"后一次性处理 G1/G3/G4/G5/G6/G7/G8/G9/T5/T8。核心数字全部为
9216 列（96×96@128，origin -6144,-6144）实测。

#### (a) G1 高度分布

`tools/fit_quantile.py` 新增 `--target g1` 档位（`PROFILES`），走原来的两轮分位数校正：

| 指标 | v0.2 基线 | v0.3（G1） | 目标 |
|---|---|---|---|
| p50 | -228 | **-1** | +61 |
| p90 | 111 | **425** | 451 |
| p99 | 646 | **774** | 758 |
| max | 1470 | **1400** | ≤1065 预测 + base_3d_noise |
| 陆地（>165） | 7.6% | **24.2%** | ~35–40% |
| `-103..102` 带 | — | **41%** | — |
| `<-400` | 20.6% | **0.1%** | — |
| `0..300` | 11.1% | **27.9%** | — |

p50 落在 -1 是因为基线有 11.8% 的列读数恰为 -1（夹心列，见 9.9.4）；
剔除这些列后中位数是 **+2**。陆地只到 24%（而不是估的 35–40%）：
地表不是 offset 的纯函数，`base_3d_noise` 与 `sloped_cheese` 的项让分位数映射
只能搬中位数、不能压缩形状；这一点在 9.7 已经用 R²=0.839 记录过。

35 个 `placed_feature` 用 `--surface 0` 重锚（`k=(0+512)/127=4.03`，原 -228/2.236），
矿石现在铺满 -512..约 1300 的地下体积。

#### (b) G7 河流群系对齐

`river_mask` 从独立的 `old_blended_noise` 换成
`spline(|overworld/ridges|) × range_choice(overworld/continents>=-0.2)`——
这正是 `river`/`frozen_river` 的 weirdness(-0.02..0.02) 与 continentalness(-0.2..1) 参数。
与 G1 后对比：99.4% 列不变、`|Δ|≤49`、坡度/极值不动；y=165 处 river 群系 528 列（5.7%）；
旧掩码产生的 22 列"非 river 群系的水"被移除、新增 5 列群系内水。

#### (c) G3 `initial_density_without_jaggedness`

原值是 vanilla 的解析近似，在 2048 容器里与 final 差 **490 格**
（`(-3584,-4608)`：initial 顶面 -247、final 243），所有 `WORLD_SURFACE_WG`
查询都不可信。改成直接引用 `minecraft:issparkterrain/river_carve`
（= final 去掉 noodle 洞穴项）后，4 个抽样列 initial/final 顶面逐格一致
（243/243、-1/-1、-164/-164、-1/-1）；`final_density` 576 列 100% 未变。
代价是高度图查询要算一遍基础密度，但只影响结构/地物定位，不进每方块路径。

#### (d) G6 矿井/要塞 Y

代码事实（反编译 1.21.4 确认）：

- `MineshaftStructure.findGenerationPoint` 的 `bipush 50` 只是 `GenerationStub` 的
  起始位置；`MineshaftPieces$MineShaftRoom.<init>` 里另有一个 `bipush 50 / 54`，
  才是起始房间的初始包围盒。
- 两者都不是最终 Y：`generatePiecesAndAdjust` / `generatePieces` 末尾调用
  `StructurePiecesBuilder.moveBelowSeaLevel(minY, seaLevel, random, 10)`，它在
  `[minY + 结构高 + 1, seaLevel - 10]` 里随机取底。原版 384 容器只有约 100 格可选，
  2048 容器却是 **600 多格**，所以矿井/要塞会被撒到地表以下数百格。

只改常量不够（第一版实测：矿井落在 y -29..-5，而同区地表 440）。现在：

- `StructureYAnchorMixin` 在 `findGenerationPoint` HEAD 量本地 `WORLD_SURFACE_WG`，
  矿井取地表下 40、要塞取地表下 96，存线程本地；RETURN 清除。
- `StructureY.placeAtAnchor` 接管 `moveBelowSeaLevel`：把结构**顶端**钉在锚点
  （`offsetPiecesVertically(anchor - bb.maxY())`），未命中时回落原实现。
- `MineshaftPlacementMixin` / `StrongholdPlacementMixin` 用 `@Redirect` 接这次调用。
  要塞的 `generatePieces` 是 `GenerationStub` 的惰性回调（`findGenerationPoint`
  返回后才执行），因此锚点在它的 HEAD 重新发布一次。
- 两个 `@ModifyConstant`（50 / 64）保留，只影响初始布局；最终位置由 redirect 决定。

游戏内实测（seed 12345，全新世界）：

| 结构 | 定位 | 区块中心地表 | 锚点 | 实测方块 Y |
|---|---|---|---|---|
| 矿井 | `496,-304` | 448 | 408 | 木板/铁轨/蜘蛛网 **384..408** |
| 要塞 | `1776,416` | 165 | 69 | 石砖 **39..69**、末地传送门框 60 |

（`column_surface` 在 `496,-304` 量到的地表是 440，锚点用区块中心 448，差 8 格是
同一列内的高度起伏。）

#### (e) G8 连续水柱

`issparkterrain:waterfall`：水线附近（`sea-64 <= top <= sea-1`）的低柱，
四邻找高于 `sea+4`、落差 ≤48 的崖顶，用源头水填 `sea..崖顶-1` 的空气；
只替换空气。经 `BiomeModifications.addFeature(..., TOP_LAYER_MODIFICATION, ...)`
挂到主世界所有群系，不覆盖 134 个群系 JSON。

游戏内验证：`/place feature issparkterrain:waterfall 2936 166 -484` 返回 Placed，
该列解码为水 **145..211**（落差 67 格，145..164 是原有海面下水体）；
在 `0 166 0`（地表 -164）返回 `Failed to place feature`，符合守卫逻辑。

#### (f) G2/G4/G5（实测后维持/关闭）

- G2：deep_dark 顶端 **-460 → -360**（目标 -221），洞穴带整体上移；根因未变，维持 P2 结论。
- G4：max 1400 < fade 起点 1451，顶部 32 格 0 列、headroom 135 → fade 不生效，不改。
- G5：坡度 p50 0.211→0.266、p90 1.555→1.453、p99 3.29→3.50、max 8.13→7.76、
  >45° 17.0%→17.1% → 陡度剖面保持，不重调。

#### (g) T5/T8

- `perf_probe.py --variant carve|noodle`：min 66.6 / carve 61.1 / noodle 13.9 ms 每列
  → 92% 在基础地形树，不改数据没有安全收益。
- `column_surface.py` 过滤树叶/原木/藤根，并打印 `columns N/expected` 与缺失区块数。

#### (h) 恶地黏土带越界（世界生成崩溃）

`SurfaceSystem.getBand` 用 `(y + offset + len) % len` 取黏土带。Java 的 `%` 对负数
返回负数，而原版只有 `min_y = -64`、`len = 192`，`y + offset + len` 恒为正。
2048 容器底面 -512，恶地地表低于约 -192 时下标变负：

```
ArrayIndexOutOfBoundsException: Index -1 out of bounds for length 192
  at net.minecraft.world.level.levelgen.SurfaceSystem.getBand(SurfaceSystem.java:376)
```

实测 `(2936,-484)` 一带 forceload 时崩服（chunk source 线程抛错、命令卡死）。
`SurfaceSystemBandMixin` 把该方法整体改成 `Math.floorMod(y + offset, len)`：
在原版可达的 y 上与旧表达式逐位一致，只在深部改变结果。修复后同区域 56 区块
正常生成、该列解码正常。

#### 验收表（v0.3.0）

| 判据 | 结果 |
|---|---|
| 9216 列无地形列 | 0 |
| p50 / p90 / p99 / max | -1 / 425 / 774 / 1400 |
| 顶部 32 格 | 0 列 |
| 陡坡 >45° | 17.1% |
| 与 G1 前逐列对比 | p50 Δ -243（预期内的整体抬升） |
| G7 vs G1 | 99.4% 列逐位不变，`|Δ|max` 49 |
| G3 initial vs final | 抽样 4 列逐格一致，final 576 列 100% 不变 |
| G6 游戏内 | 矿井 384..408（地表 440）、要塞 39..69（地表 122） |
| G8 游戏内 | `(2936,-484)` 水块 145..211；地表 -164 的列正确拒绝 |
| G14 游戏内 | 恶地区域 56 区块生成无异常（修复前崩服） |

***

## 10. 接力路线（v0.3 状态）

1. ✅ **跑通构建与离线探针**：`printProbeClasspath` → `expand_density.py` → `terrain_probe.py`，
   4.1 基线可复现（min -471 / p50 -228 / p90 111 / p99 646 / max 1470）。
2. ✅ **补 LICENSE**（MIT）。
3. ✅ **结构适配**（9.1）：`adapt_structures.py` + 两个覆盖文件，已在游戏内验证。
4. ✅ **生物群系适配**（9.2）：三组 depth 带按地下厚度比例重标定，残留限制见该节。
5. ✅ **地物/矿石高度适配**（9.8）：`adapt_features.py` + 35 个 `placed_feature` 覆盖；
   v0.3 按 G1 后的地表 p50=0 重锚（9.10）。
6. ✅ **河流刻槽**（9.9）：`issparkterrain/river_{base,mask,height_window,carve}`；
   横向"高度闸门"实测不可行，改成 y 窗口 + 有界减法，9216 列分布零漂移。
7. ✅ **河流收尾（P1.7）**：`tools/river_segment.py`（带 `--control` 对照口径）、
   掩码/窗口/三档台阶调参；9216 列四层判据全过，见 9.9.1。
8. ✅ **地形精修**（9.3/9.4 → G1/G4/G5）：改用 `--target g1` 档位重拟合，见 9.10；
   fade 实测不生效、坡度剖面保持，无需再动 amplified。
9. ⬜ **`depth` 相对地表化**（9.7）：实验文件已在仓库但未接入，需先解决 `surface_pred` 的 527 格偏差。
10. ✅ **G1 高度抬升**（9.10）：p50 -228→-1、陆地 7.6%→24.2%。
11. ✅ **G7 群系对齐 / G3 高度图 / G6 结构 Y / G8 瀑布 / T8 取数过滤**（9.10）。
12. ✅ **游戏内确认 G6/G8**（9.10）：全新世界实测矿井 384..408、要塞 39..69、
    瀑布水柱 145..211；同时发现并修复恶地黏土带越界崩溃（G14）。
13. ✅ **G2**（v0.4 已修）：群系参数定不住 deep_dark 顶端（726 列实测 p50 **−528**、展布 **399**，带下沿不生效）。
    改为 `BiomeDepthNormalizer`：`fillFromNoise` 之后读实心方块得到本地地表，把该列 `deep_dark` 带重锚到
    `地表 − 221`（水平分布仍是 multi_noise 原样，4 格量化）。游戏内 338 区块 / 2304 个深暗列解码：
    `p10 −224 / p50 −223 / p90 −221，展布 3`。开关 `-Dissparkterrain.normalizeDeepDark=false`。
14. ✅ **P3 性能**（v0.4）：热点不是密度树，而是 `NoiseChunk.computePreliminarySurfaceLevel`
    （每区块扫描 5×5 区块邻域的世界列，每列 ~190 步）。加跨区块共享缓存后出生点 -21.0%、
    72 区块 forceload -29.3%（A/B 同 jar）。**离线探针绕过 `NoiseChunk`，所以 123.5 ms/列不变**——
    以后判断性能只在服务端 `forceload` 口径下做 A/B，不要用探针。
15. ✅ **G13/G12/G10/G11 薄壳/水腔**（v0.4）：`ShellCleaner` 在 `fillFromNoise` 后清海平面以上、
    与底床断开 ≥8 格的薄段；浮空段 0.27%→0.02%，8000 列解码复核 0。可 `-Dissparkterrain.cleanShells=false` 关闭。
16. ✅ **G9 河宽**（v0.4.2 已修）：旧 `river_height_window` 是绝对 Y 140..200；G1 抬升地表后
    river 群系地表 p50=48 / p90=337，4 段里 2 段没有任何列落在窗口内（刻槽等于没做）。
    改成 `river_surface_window = spline(|overworld_amplified/sloped_cheese|)`（≤0.002→1、≥0.012→0），
    刻槽只削地表上下约 5 格且与海拔无关；`sloped_cheese` 已被 `cache_once` 包裹，额外引用不重复求值。
    掩码与 river 群系（`weirdness+depth`）在 9216 列上 97.9% 一致，差的 7 列由 `RiverBiomeMarker`
    在 `fillFromNoise` 后按同一掩码改写表层群系（`-Dissparkterrain.markRiverBiomes=false` 可关）。
    实测：4 段 33×33@32 控制组 Δsurface 带宽 **p50 64/64/32/64**（目标 60–120）、贴合 **100%**；
    17×17@32 另一处 p50 80/p90 118；游戏内 256 区块解码 **735/735 = 100%** river；
    9216 分布不变（p50 −1/p90 425/p99 774/max 1400），deep_dark 仍 p50 −223/展布 3；
    同一窗口浮空薄壳 2.48%（不刻槽 2.57%，ShellCleaner 照常）；性能同口径 72 区块 forceload
    **202.4 s**（v0.4.0 A1 的 215.5 s 为同一区块范围，无回退；`sloped_cheese` 的额外引用在游戏内
    共享 `cache_once`，离线探针按值展开会慢 ~2.7×，那是工具口径，不是游戏内开销）。
17. 🟡 **A5 DH/Voxy/真实物理Pro**：`suggests` + `docs/COMPAT.md` 已交付；本机无 GPU，LOD 与物理效果未实机。
18. ⬜ **9.7 `depth` 相对地表化**：G2 已用 biome pass 绕过；若要连地形密度也相对化，仍需先修正 `surface_pred` 的 527 格偏差。

每次改地形数据务必重跑 7.1 对照 4.1；改结构与群系走 7.2。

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

---

## 12. v0.5.0：自定义高度图生成器

### 12.1 为什么换掉 noise_router

v0.4.x 的所有地形都锁在 `noise_settings/overworld.json` 的 `noise_router` 里：
`river_height_window` 只能改绝对 Y，G9 只能做"相对地表"的 spline 近似；G2 只能绕开
`depth`；想换一种地形（群岛、台地、巨型山系）必须重写整套 density_function 并重新拟合
每一个 spline。v0.5.0 改成自己实现 `ChunkGenerator`，参数直接进 dimension JSON。

### 12.2 文件

| 文件 | 作用 |
|---|---|
| `worldgen/heightmap/HeightmapSettings.java` | 可序列化参数（continent/landform/rivers/caves/surface/deep_dark），全部 `optionalFieldOf` |
| `worldgen/heightmap/NoiseField.java` | 自带种子置换表的 2D/3D Perlin + fBm/ridged，不依赖 MC 噪声注册表 |
| `worldgen/heightmap/HeightmapChunkGenerator.java` | `ChunkGenerator` 实现：列模型、地形填充、洞穴网格、表层、climate sampler、deep_dark pass |
| `IsparkTerrain.java` | 注册 `issparkterrain:heightmap` 到 `BuiltInRegistries.CHUNK_GENERATOR` |
| `data/minecraft/dimension/overworld.json` | `generator.type = issparkterrain:heightmap` + 完整 settings + 原 134 条 multi_noise |

### 12.3 关键实现点

- **列模型唯一**：`ColumnInfo(height, uncarved, riverMask, continentalness, temperature)`
  被地形、水面、群系、表层共用；`columnCache`（上限 2^18，超过即清空）保证
  `getBaseHeight`/`buildSurface`/`fillFromNoise` 不重复算 fBm。
- **世界种子**：`createState(..., seed)` 里记录；`getBaseHeight` 等没有 seed 参数，
  因此这是唯一可靠的注入点。`createState` 同时清空 `noises`/`climateSampler`/`columnCache`。
- **气候采样器**：自定义 `Climate.Sampler`，六个轴都是 `DensityFunction`。注意
  `Climate.Sampler.sample` 内部会把 quart 坐标 `QuartPos.toBlock`，所以
  `DensityFunction.compute` 收到的已经是**方块坐标**；第一版多乘了一次 4，
  导致群系整体偏移、河群系选不中（已修，见 12.5）。
- **河流三合一**：同一个 `riverMask` 驱动刻槽、水面（`water_above_sea` 时本地水位）、
  `weirdness=0`。`weirdness` 在河道外强制 `|w|≥0.05`，避免 near-zero 等值线产生假河。
- **洞穴**：`cheese`（fBm×1.8−threshold）和 `spaghetti`（两条 3D 噪声的等值线）取 max，
  在 5×5×257 的 (4,8,4) 网格上采样后三线性插值；`surface_clearance` 内直接返回 false。
- **deep_dark**：`applyDeepDark` 把 `qy <= floor((surface-depth)/4)` 的 biome 统一写成
  deep_dark；不再依赖 multi_noise 的绝对 depth 轴，也不依赖 `BiomeDepthNormalizer`。
- **表层**：按群系路径 + 温度 + 海拔 + 坡度选草/沙/砂岩/砾石/陶瓦/雪/石；
  水下 24 格以深用砾石；陡坡（相邻高差 > `slope_stone`）露石。
- **结构**：矿井/要塞的 `StructureY.placeAtAnchor` 仍然调用 `getBaseHeight`，
  自定义生成器实现后自动适配；实测 stronghold 1824,336 区块解码出全部 stone_bricks 变体，
  mineshaft 64,-16。

### 12.4 验证命令与数据

```bash
# 离线分布（不需要启动游戏）
python3 tools/heightmap_probe.py --grid 96 --spacing 128 --seed 12345 \
    --csv build/heightmap.csv

# 游戏内
sh gradlew runServer --no-daemon        # run/server.properties: level-seed=12345
python3 tools/rcon_long.py "forceload add -160 -544 -96 -480"
python3 tools/column_surface.py --world run/world-hm --grid 33 --spacing 4 \
    --origin-x -256 --origin-z -512 --csv build/river4.csv
python3 tools/decode_column.py --world run/world-hm -8 -32 0 0
python3 tools/scan_biomes.py --world run/world-hm --chunk-x -10 --chunk-z -34 --size 5
```

结果：

- 离线 vs 游戏内 1089 列：差值 p50 0、|diff|≤1 占 100%。
- 河流 (-128,-512)：水面 370、河床 sand 361..357、水深 ~8；跨河 30–60 格。
- deep_dark：地表−240 必为 deep_dark、地表−200 为原群系；顶端 ≈ 地表−221。
- 148 列群系/地形抽样：海洋群系在高地 0 列；深海低地 forest 0 列。
- 81 新区块 65.2 s（0.80 s/区块，v0.4 同口径 2.99 s/区块）。
- 三种参数集（默认 / alpine / archipelago）：p90 586 / 1512 / 171，max 1299 / 1520 / 398。

### 12.5 过程中修掉的两个 bug

1. **气候坐标多乘 4**：`Climate.Sampler.sample` 已把 quart 转 block，第一版在
   `density2d` 里又乘 4，群系按 16 格偏移采样：深海出现 forest、river 群系完全不出现。
   去掉后 river/frozen_river 正常，`ocean-on-highland` 从 30 列降到 0。
2. **`column_surface.py` 负数 region 串档**：旧版用 `(cx & 31, cz & 31)` 做键，不同
   region 的同索引区块互相覆盖，导致负坐标区域误报 "missing"。改成绝对 `(cx, cz)` 后
   负坐标解码正常。

### 12.6 内存

2048×2048 容器每区块 128 个 section；2 GiB 堆在 forceload 150+ 区块并同时
`locate structure`/`locate biome` 时会 OOM（保存阶段 `PalettedContainer.pack`）。
这是测试环境（3.9 GiB 总内存 + Gradle）限制，不是生成器泄漏；正常视距下建议服务端
`-Xmx4G`，本机验证改用 25–81 区块。

### 12.7 v0.5.1 洞穴修复

0.5.0 发布后发现两个问题，0.5.1 已修：

1. **洞穴全灌水**：`generate()` 原来对所有 `y <= waterLevel` 的洞穴填水，导致海平面
   以下洞穴（以及 deep_dark）被水淹没，sculk 悬在水中。现在只对 `y > surface` 填水；
   `caves.legacy_flooded`（旧世界缺省 true）保留 0.5.0 行为，新世界 JSON 写 false。
   同时 `cave` 判定增加 `y > bedrockTop`，基岩不再被挖穿。
2. **洞穴群系不出现**：放宽 `lush_caves`（温度 -0.5..0.6、湿度 0.35..1）和
   `dripstone_caves`（温度 0.4..1、湿度 0.25..1）参数后仍为 0，因此在 `applyDeepDark`
   之前增加 `applyCaveBiomes`：对 `surface-221 < y < surface-8` 的**空气**格子，用
   3D 噪声 + 温度写入 lush/dripstone；deep_dark 之后覆盖深部，顺序不能反。
3. **特殊地表**：`Surface.Blocks` 增加 `mycelium`/`podzol`/`red_sand`，`buildSurface`
   按群系路径选择；旧存档缺字段时走默认值。

回归（`tools/check_caves.py`，130 个 full 区块，seed 12345）：

```
highland air  (< y=150): 2,514,587
highland water(< y=150): 369  (0.015%)
bottom-layer non-bedrock: 0
cave biome cells: {'lush_caves': 14488, 'dripstone_caves': 563}
check_caves: PASSED
```

洞穴特征方块实测：`moss_block` 170、`azalea` 45、`flowering_azalea` 40、
`glow_lichen` 351、`pointed_dripstone` 34、`dripstone_block` 17。

### 12.8 v0.7.0 群系地形类型注册表

表层原来在 `buildSurface()` 里用 `path.contains(...)` 链硬编码，53 个群系的规则散落在
if/else 中，新增或调整群系容易漏。v0.7.0 改为代码层注册表：

| 文件 | 作用 |
|---|---|
| `worldgen/terrain/TerrainCategory.java` | `OCEAN/BEACH/RIVER/LAND/MOUNTAIN/CAVE/DEEP_DARK/SPECIAL` 分组 |
| `worldgen/terrain/SurfaceKind.java` | `GRASS/SAND/GRAVEL/STONE/SNOW/MYCELIUM/PODZOL/RED_SAND/DESERT/OCEAN` |
| `worldgen/terrain/TerrainType.java` | record：id + category + surface + `climateSnow` + `altitudeSnow` |
| `worldgen/terrain/TerrainTypes.java` | `FabricRegistryBuilder` 创建 `issparkterrain:terrain_type`；注册 53 条；`defaultFor()` fallback |

要点：

- `IsparkTerrain.onInitialize()` 在注册 generator 前调用 `TerrainTypes.bootstrap()`；启动日志
  `Registered 53 terrain types (53 / 53 overworld biomes)`，数量不符会打 warn。
- `buildSurface()` 先取 `TerrainType.surface()`；只有 `GRASS` 会继续应用温度/雪线雪与陡坡露石，
  其余 kind 直接映射到方块，顺序与旧 if/else 链一致。
- **行为保持**：用脚本把旧链与新表逐群系比对，53 个全部一致；`frozen_peaks`、`jagged_peaks`、
  `grove`、`ice_spikes` 在旧链里由 `temperature < 0.15` 触发雪面，新表显式注册 `SNOW`，等价。
- 未注册群系（模组/后续新增）走 `TerrainTypes.defaultFor(path)`，与旧链同样的
  ocean → mushroom → badlands → old_growth → desert → snow → grass 推导，结果缓存在
  `ConcurrentHashMap`，不向已冻结注册表写入。
- 不注册 Minecraft `Structure`，`/locate structure` 行为不变；高度场、河流、洞穴算法均未改。

实测（seed 12345，全新世界 `run/world-hm`）：

```
启动日志: Registered 53 terrain types (53 / 53 overworld biomes)
check_caves: full chunks 49 / highland air 649,928 / water 370 (0.057%)
             bottom-layer non-bedrock 0
             cave biome cells {'lush_caves': 8774, 'dripstone_caves': 563}
             PASSED
```


