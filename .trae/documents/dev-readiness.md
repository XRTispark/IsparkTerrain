# IsparkTerrain 开发准备交接文档

> 生成日期：2026-11-13 · 对照版本：Minecraft 1.21.4 / Fabric Loader 0.19.5 / Fabric API 0.119.4+1.21.4 / Loom 1.17.21 / Gradle 9.5.1 / JDK 21

## 一、结论速览

| 项目 | 状态 |
|------|------|
| 目录结构梳理 | ✅ 完成 |
| 工具链可用性（JDK / Gradle / 网络） | ⚠️ 已修复，可构建 |
| `gradlew build` | ✅ **BUILD SUCCESSFUL**（4m57s） |
| 构建产物 | ✅ `build/libs/issparkterrain-0.1.0.jar`（17.4 KB） |
| 地形数据能否真正生效 | ❌ **当前不会产生超高山脉**（见 §4） |

**一句话**：工程能编译、能出 jar，但 jar 里承载的“超高山脉”数据目前是**逻辑无效**的——高度容器扩到了 640，地形塑形却仍停留在原版 -64…256 的垂直带内。这是进入开发前必须先定的方向问题。

---

## 二、目录结构

```
E:\A CODING\IsparkTerrain\
├── build.gradle                  # Loom + maven-publish；splitEnvironmentSourceSets 已开
├── settings.gradle               # 仅 Fabric maven + mavenCentral + pluginPortal
├── gradle.properties             # 版本钉选（见下表）
├── gradlew / gradlew.bat         # Gradle 9.5.1 wrapper（腾讯云镜像分发）
├── gradle/wrapper/               # ⚠️ 非标准：含 retries / retryBackOffMs / validateDistributionUrl
│
├── src/
│   ├── main/java/com/isspark/terrain/IsparkTerrain.java    # ModInitializer，仅日志，无实际注册
│   ├── main/resources/
│   │   ├── fabric.mod.json
│   │   ├── issparkterrain.mixins.json                      # mixins 数组为空
│   │   └── data/minecraft/
│   │       ├── dimension/overworld.json                    # 74 KB，134 生物群系参数表
│   │       ├── dimension_type/overworld.json               # min_y=-128 height=640
│   │       ├── worldgen/noise_settings/overworld.json      # 109 KB（amplified 底）
│   │       └── worldgen/density_function/                  # 9 个覆盖文件
│   │           ├── overworld/{depth, caves/*}              # 绝对 Y 重映射
│   │           └── overworld_amplified/*                   # 放大化预设本体
│   │
│   └── client/java/com/isspark/terrain/client/IsparkTerrainClient.java
│       client/resources/issparkterrain.client.mixins.json
│
├── tools/                        # 开发工具链
│   ├── fetch_mcjars.py           # 并行分块下载 Minecraft jar
│   ├── regen_worldgen.py         # 从原版 jar 重新生成世界数据
│   ├── expand_density.py         # 内联密度函数引用（探针必需）
│   └── terrain_probe.py          # 离线地形高度采样
│
├── .trae/documents/terrain_mod_plan.md   # 533 行开发计划（目标 1536 格高度）
└── README.md                     # mod 侧说明（构建 / 原理 / 工具链）
```

> 已删除：`datapacks/`（3 个包）、`gradle-9.5.1-bin.zip`（133.8 MB，磁盘上已装好）、
> `fabric-example-mod-1.21.4/`（未经修改的官方模板）、三个参考资料
> （`epicterrain-0.1.4.jar`、`epicterrain_dimension_overworld.json`、`vanilla_overworld_noise.json`）。
>
> 删除全过程都以 `clean build` 产物的 SHA-256 不变来验证（`0AF1AE4E…`）。
> 工具链的数据源是 Minecraft jar 本身（`MC_JAR` 常量），不依赖任何本地 JSON 快照。

### 版本钉选（`gradle.properties`）

| 键 | 值 | 备注 |
|---|---|---|
| `minecraft_version` | 1.21.4 | |
| `loader_version` | 0.19.5 | 与技能文档 26.3 线一致，1.21 线建议值 0.19.3 |
| `loom_version` | 1.17-SNAPSHOT | ⚠️ 快照坐标，本次解析为 1.17.21；建议钉 `1.17.21` |
| `fabric_api_version` | 0.119.4+1.21.4 | |
| `mod_version` / `maven_group` | 0.1.0 / com.isspark | |
| Java | 21 | `options.release = 21`，未走 toolchain |

---

## 三、工具链：发现并已修复的问题

### 3.1 JDK 缺失 —— 已定位

系统无 `JAVA_HOME`、无 `java` 命令、无独立 JDK。唯一可用 JDK 是 Minecraft 自带的：

```
C:\Users\34784\AppData\Roaming\.minecraft\runtime\java-runtime-delta   # OpenJDK 21.0.7 Microsoft，含 javac
```

构建需显式设置（或装入系统环境变量）：

```powershell
$env:JAVA_HOME = "C:\Users\34784\AppData\Roaming\.minecraft\runtime\java-runtime-delta"
$env:PATH = "$env:JAVA_HOME\bin;$env:PATH"
```

> 建议正式安装一个 JDK 21（Temurin/Azul），避免依赖游戏运行时目录。

### 3.2 `org.gradle.jvmargs` 里的 SSL 参数会破坏 HTTPS —— **高危，建议删除**

`gradle.properties` 第 2 行：

```properties
org.gradle.jvmargs=-Xmx2G -Djavax.net.ssl.trustStore=NONE -Djavax.net.ssl.trustStoreType=jks -Djava.security.properties=./java.security
```

- `./java.security` **不存在**（工程内无此文件）。
- 实测该组合使 JVM 直接抛 `SSLException: the trustAnchors parameter must be non-empty`，一切 HTTPS 失败。
- Gradle 自身在配置阶段已告警：`Trust store file NUL does not exist or is not readable.`（来自第 9 行的 `systemProp`）
- 这正是“为绕过网络问题关闭 SSL 校验”的遗留写法，**实际效果是更糟**。

建议改为：`org.gradle.jvmargs=-Xmx2G`，并删除第 8–10 行的 `systemProp.javax.net.ssl.*` 两行。

### 3.3 Minecraft jar 下载失败 —— 已用工具绕过

首次 `build` 在 `CompileConfiguration` 阶段失败：

```
DownloadException: Failed to download
Caused by: IOException: fixed content-length: 28335587, bytes received: 8371652
Caused by: IOException: BUFFER_UNDERFLOW with EOF, 8050 bytes non decrypted
```

Loom 用 `java.net.http` 单连接整文件下载，本网络下连接会被中断，重试 3 次均失败。实测速率：

| 方式 | 速率 |
|---|---|
| Loom 单连接 | ~18–96 KB/s，且中途断流 |
| 直接 curl 单连接 | ~48–140 KB/s，易 `(28) timed out` |
| **16 线程分块 Range** | **~1.7 MB/s** ✅ |

已新增 `tools/fetch_mcjars.py`：分块 Range 并发下载 → 重试单块 → **SHA-1 校验后**才落到 Loom 缓存目录。
本次已成功灌入并校验：

```
~/.gradle/caches/fabric-loom/1.21.4/minecraft-client.jar   28,335,587 B  sha1 a7e5a602…
~/.gradle/caches/fabric-loom/1.21.4/minecraft-server.jar   56,880,250 B  sha1 4707d00e…
```

之后 `gradlew build` 一次通过。**清缓存或换版本后需重跑该脚本。**

### 3.4 其他工程隐患

| 问题 | 位置 | 影响 |
|---|---|---|
| `icon` 指向不存在的文件 | `fabric.mod.json` → `assets/issparkterrain/icon.png` | 图标缺失，不影响加载 |
| `jar { from("LICENSE") }` 但无 LICENSE | `build.gradle:55-59` | 无实际影响（`from` 是 no-op） |
| 无 `.gitignore` / 无 git 仓库 | 根目录 | `build/`、`.gradle/`、144 MB zip 会被纳入版本库 |
| `gradlew` 发行版指向第三方镜像 | `gradle/wrapper/gradle-wrapper.properties` | 可用，但非官方源；`validateDistributionUrl=false` 降低安全性 |
| `depends.fabricloader` = `>=0.15.0` 低于钉选 0.19.5 | `fabric.mod.json:33` | 建议对齐 `>=0.19.5` |

---

## 四、核心发现：地形数据逻辑不生效

这是**开发前必须决策的问题**，不是编译错误。

### 4.1 已扩高度容器

`src/main/resources/data/minecraft/dimension_type/overworld.json`（与 jar 内原版逐字段比对，**仅两处差异**）：

```diff
- "min_y": -64,      "height": 384     # 原版
+ "min_y": -128,     "height": 640     # 本工程
```

`worldgen/noise_settings/overworld.json` 的 `noise` 块同样改为 `min_y=-128, height=640`。两处一致性正确。

### 4.2 但密度函数的垂直包络仍是原版

对 `noise_router` 做递归扫描，全部 `y_clamped_gradient` 节点：

| y 范围 | 值变化 | 含义 |
|---|---|---|
| -64 → -40 | 0.0 → 1.0 | 基岩/深层过渡带 |
| **240 → 256** | **1.0 → 0.0** | 地形在 y=256 处**归零** |

也就是说：地形仍然只填满 **-64 … 256**。新扩出的 **256 … 511（约 256 格）永远是空气**，-128 … -64 是空的虚空层。

### 4.3 结论

- 修复前 `issparkterrain` 数据 == 原版地形 + 上方 256 格空气 + 下方 64 格空隙。
- **不会出现 1000+ 高山脉、深海峡谷或落差河流。**
- 原 `datapacks/README.md` 声称“山脉放大 3.5x / 海洋放大 3.0x / 海平面 120”，与实际文件**不符**
  （`sea_level` 是 `63`，`continents`/`ridges` 仍是 vanilla 引用）。该 README 已随 `datapacks/` 删除。

> ✅ **4.2–4.4 的问题已修复**：改用 `amplified` 预设 + 仿射重映射，
> 实测山峰 265 → **455**，容器占用 61.5% → **91.2%**。
> 详见 `README.md` 与 `tools/regen_worldgen.py`。以下 §4.4 保留为方法论记录。

### 4.4 真正要做的事

按 `.trae/documents/terrain_mod_plan.md` 的目标（-512 … 1024），需要：

1. 把 `y_clamped_gradient` 端点整体重映射到新范围，并重算 `size_vertical`；
2. 用 `spline` 重写 `final_density` 的高度曲线，而不是沿用 vanilla 的 `sloped_cheese` 包络；
3. `sea_level` 提到 120 需同步改 `fluid_level_floodedness`/`fluid_level_spread`，否则水体行为错乱；
4. aquifer / ore vein 的 `-64…256` 假设需要一并复查。

---

## 五、代码与数据现状

### 5.1 主类几乎为空

`IsparkTerrain.java` 只有两条日志，未注册任何内容；两个 mixins json 的数组都是空的。即**目前 100% 依赖数据驱动**，与 `terrain_mod_plan.md` 的“阶段一”尚有距离。

### 5.2 数据包重复 ✅ 已解决

原本 `datapacks/issparkterrain/` 与 `src/main/resources/` 的 12 个数据文件**逐字节完全相同**。
已按「只发布 mod」的决定整体删除 `datapacks/`。

删除前后 `clean build` 产物的 **SHA-256 完全一致**（`0AF1AE4E…`，33 个条目），
证明这些数据包从未参与构建，删除属纯清理。

### 5.3 原数据包的两个缺陷（已随删除消失，留作教训）

- **world_preset tag 的 replace 语义**：`{ "values": [...] }` 会覆盖原版 `normal` tag 的 5 个预设，
  导致创建世界时原版选项消失。若将来再做数据包，必须写 `{"replace": false, ...}`。
- **noise_router 非法键**：`flow_liquid, ice, density, weight` 不存在于 `NoiseRouter`
  （`javap` 核验该类**恰好 15 个字段**；`density`/`weight` 是 1.18 之前的残留概念），
  会导致反序列化失败、数据包显示红色 X。

---

## 六、已核验的 API 契约（勿凭记忆写）

本工程用 **Mojang 官方映射**（`loom.officialMojangMappings()`）。以下均由 `javap` 对 remapped jar 实读确认：

**`net.minecraft.world.level.levelgen.NoiseRouter`** —— 15 个字段，JSON 键名即：
`barrier` · `fluid_level_floodedness` · `fluid_level_spread` · `lava` · `temperature` · `vegetation` · `continents` · `erosion` · `depth` · `ridges` · `initial_density_without_jaggedness` · `final_density` · `vein_toggle` · `vein_ridged` · `vein_gap`

**`net.minecraft.world.level.levelgen.NoiseSettings`** —— record `(minY, height, noiseSizeHorizontal, noiseSizeVertical)`，JSON 键 `min_y` / `height` / `size_horizontal` / `size_vertical`。

**`net.minecraft.world.level.dimension.DimensionType`** —— `minY()` / `height()` / `logicalHeight()`；`MIN_HEIGHT` 常量存在。

> 计划文档里提到的 `density_factor` / `density_offset` 字段**在 1.21.4 已不存在**（那是旧版概念），实现时不要照抄。

---

## 七、可复现的构建方式

```powershell
# 1) JDK
$env:JAVA_HOME = "C:\Users\34784\AppData\Roaming\.minecraft\runtime\java-runtime-delta"
$env:PATH = "$env:JAVA_HOME\bin;$env:PATH"

# 2) 若 Loom 缓存内无 MC jar（首次/换版本/清缓存）
python tools\fetch_mcjars.py --threads 16

# 3) 构建
cd "E:\A CODING\IsparkTerrain"
.\gradlew.bat build --no-daemon
# 产物：build\libs\issparkterrain-0.1.0.jar

# 4) 本地实测
.\gradlew.bat runClient
```

首次 Loom 配置约 5 分钟（含 Fabric API 逐模块 remap）。

---

## 八、建议的开发前决策（需你确认）

1. **目标高度**：仍按计划文档的 -512…1024（1536 格），还是先用 -128…512（640 格，即当前容器）跑通？
   → 1536 格区块内存与生成开销显著上升，建议先小后大。
2. **交付形态**：纯 mod（jar 内 data）还是 mod + 数据包双轨？
   → 二者目前内容重复，建议只留 mod。
3. **是否现在就重写 `final_density`**（§4.4）——这是“地形是否像高山”的唯一开关。
4. **是否修 `gradle.properties` 的 SSL 参数**（建议修，属低风险高收益）。
5. **是否初始化 git**（当前无仓库、无 `.gitignore`）。

---

## 九、待办清单

- [x] 删除 `gradle.properties` 的 SSL 参数与 `systemProp`
- [x] `loom_version` 由 `1.17-SNAPSHOT` 钉为 `1.17.21`
- [x] `fabric.mod.json`：`fabricloader` → `>=0.19.5`；删除指向缺失文件的 `icon` 字段
- [x] 新增 `.gitignore`
- [x] 决定 `datapacks/issparkterrain` 去留 → **已整体删除，只发布 mod**
- [x] 重写高度包络 → 采用 `amplified` 预设 + 仿射重映射，山峰 265 → 455
- [x] 新增工具链：`regen_worldgen.py` / `terrain_probe.py` / `expand_density.py`
- [x] 补充根目录 `README.md`（原数据包 README 随删除丢失）
- [x] 删除 `gradle-9.5.1-bin.zip`（133.8 MB；Gradle 9.5.1 已装在 `~/.gradle/wrapper/dists`）
- [ ] 实测：`gradlew runClient` 观察地形观感与生成耗时
- [ ] 结构/矿脉的高度适配（当前仅做了 Y 范围重映射，未逐项实测）
- [ ] 若地形要更高：`python tools/regen_worldgen.py --height 1024 --min-y -288 --preset amplified`
