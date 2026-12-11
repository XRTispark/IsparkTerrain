# IsparkTerrain 接续开发计划

> 范围：从 v0.1.0「地形已完成」推进到可正常游玩的完整世界。
> 依据：`docs/DEVELOPMENT.md` §9/§10、仓库实际数据、以及 2026-12-11 的环境核对。
> 执行前提：所有改动都在新分支上进行；每个阶段完成后按本文验收，不通过不进入下一阶段。

---

## 0. 总结

按 6 个阶段推进：

| 阶段 | 目标 | 风险 | 是否必做 |
|---|---|---|---|
| Phase 0 | 恢复可复现的构建与离线探针 | 低 | 必做 |
| Phase 1 | 修数据基线：BOM、surface_rule 绝对 Y | 低 | 必做 |
| Phase 2 | 结构高度适配（地下结构贴地） | 中 | 必做 |
| Phase 3 | 生物群系 depth 带重标定 | 中 | 必做 |
| Phase 4 | 顶部 fade / factor-offset / 性能精修 | 高 | 可选，需单独批准 |
| Phase 5 | LICENSE、CI、文档收尾 | 低 | 必做 |

**当前状态（2026-12-11 核对）**：git 干净，停在 `fc1776e`；分支 `trae/agent-vXpjJZ`。
构建缓存、`build/`、JDK 21 均不存在（环境被重置），上一轮的工具链补丁也未保留。
因此 Phase 0 必须从零恢复，且要重新应用工具补丁。

---

## 1. 现状分析（已核对）

### 1.1 容器与数据

- 容器：`min_y=-512`、`height=2048`、`logical_height=2048`、`sea_level=165`
  - [dimension_type/overworld.json](file:///workspace/src/main/resources/data/minecraft/dimension_type/overworld.json#L9-L12)
  - [noise_settings/overworld.json](file:///workspace/src/main/resources/data/minecraft/worldgen/noise_settings/overworld.json#L14-L29)
- `noise_router.depth` 指向 `minecraft:overworld_amplified/depth`（分位数 spline 的交付文件），
  不是 `overworld/depth`。
- `final_density` 顶部 fade：`y_clamped_gradient 1451..1536, 1.0→0.0`
  - [noise_settings/overworld.json](file:///workspace/src/main/resources/data/minecraft/worldgen/noise_settings/overworld.json#L64-L66)，另一处同值在 L204-L206。
- 生物群系：134 条 multi_noise，`depth` 分布为
  - 131 条 `0`
  - `lush_caves [0.1, 1.2]`（L3542）
  - `dripstone_caves [0.3, 1.2]`（L3572）
  - `deep_dark [1, 2]`（L3602）
  - 见 [dimension/overworld.json](file:///workspace/src/main/resources/data/minecraft/dimension/overworld.json#L3542-L3612)

### 1.2 已发现但文档未覆盖的问题

1. **surface_rule 仍有 10 处绝对 Y 未重锚**（不是 deepslate 的 `vertical_gradient`，而是 `y_above` 的 `anchor`）：
   - `97`、`62`、`63`、`60`、`63`、`256`、`74`、`63`、`63`、`74`
   - 位置：[noise_settings/overworld.json](file:///workspace/src/main/resources/data/minecraft/worldgen/noise_settings/overworld.json#L442)、[L541](file:///workspace/src/main/resources/data/minecraft/worldgen/noise_settings/overworld.json#L541)、[L553](file:///workspace/src/main/resources/data/minecraft/worldgen/noise_settings/overworld.json#L553)、[L593](file:///workspace/src/main/resources/data/minecraft/worldgen/noise_settings/overworld.json#L593)、[L605](file:///workspace/src/main/resources/data/minecraft/worldgen/noise_settings/overworld.json#L605)、[L665](file:///workspace/src/main/resources/data/minecraft/worldgen/noise_settings/overworld.json#L665)、[L682](file:///workspace/src/main/resources/data/minecraft/worldgen/noise_settings/overworld.json#L682)、[L842](file:///workspace/src/main/resources/data/minecraft/worldgen/noise_settings/overworld.json#L842)、[L855](file:///workspace/src/main/resources/data/minecraft/worldgen/noise_settings/overworld.json#L855)、[L867](file:///workspace/src/main/resources/data/minecraft/worldgen/noise_settings/overworld.json#L867)
   - 影响：沼泽/红树林沼泽的水面仍按 y=62/63 放置；恶地分层锚在 74/97/256。
2. **`dimension/overworld.json` 带 UTF-8 BOM**，其余 17 个 JSON 没有；Python 默认 `utf-8` 读取会报错。
3. **工具链硬编码 Windows 路径**：
   - [terrain_probe.py](file:///workspace/tools/terrain_probe.py#L30-L32)
   - [density_column.py](file:///workspace/tools/density_column.py#L15)
   - [render_map.py](file:///workspace/tools/render_map.py#L3-L7)
4. **没有结构覆盖文件**：`src/main/resources/data/minecraft/worldgen/structure/` 不存在。
5. **没有 LICENSE**，但 `build.gradle` 的 `jar { from("LICENSE") }` 已存在；`fabric.mod.json` 写的是 MIT。

### 1.3 环境事实

- 默认 JDK 25；mise 中已有 8/11/17/25，**没有 21**。
- shell 有 `http_proxy/https_proxy=http://127.0.0.1:18080`，但 JVM 不自动读取；必须显式传 `JAVA_TOOL_OPTIONS`。
- `gradlew` 没有可执行位；用 `sh gradlew` 或先 `chmod +x gradlew`。
- Gradle wrapper 走腾讯云镜像，首次构建约 10 分钟；之后 `build` 约 1 分钟。

---

## 2. Phase 0：恢复工具链（必做，第一个门）

### 2.1 环境步骤

```bash
cd /workspace
mise install java@21.0.13.1+2.0.LTS
export JAVA_HOME=/root/.local/share/mise/installs/java/21.0.13.1+2.0.LTS
export PATH="$JAVA_HOME/bin:$PATH"

# 仅当前 shell；绝不写入 gradle.properties
export JAVA_TOOL_OPTIONS="-Dhttp.proxyHost=127.0.0.1 -Dhttp.proxyPort=18080 \
  -Dhttps.proxyHost=127.0.0.1 -Dhttps.proxyPort=18080 \
  -Dhttp.nonProxyHosts='localhost|127.0.0.1'"
```

### 2.2 重新应用工具补丁

| 文件 | 改动 |
|---|---|
| `tools/terrain_probe.py` | 新增 `_find_jdk_tool(name)`：先 `JAVA_HOME/bin`，再 `shutil.which`；缺失 classpath 提示改为 `./gradlew printProbeClasspath`（兼容 Windows） |
| `tools/density_column.py` | 同上；并新增 `JAVAC = _find_jdk_tool("javac")`，不再拼 `.exe` |
| `tools/render_map.py` | 删除 Windows Python 路径，错误提示改为 `python -m pip install pillow` |

> 这三个补丁属于「跨平台化」，不改变任何地形行为。

### 2.3 构建与验收

```bash
sh gradlew build --no-daemon
sh gradlew printProbeClasspath --no-daemon

python3 tools/expand_density.py \
  --settings src/main/resources/data/minecraft/worldgen/noise_settings/overworld.json \
  --out build/expanded.json

# 冒烟：约 6 秒
python3 tools/terrain_probe.py --settings build/expanded.json \
  --min-y -512 --height 2048 --grid 8 --spacing 16 \
  --origin-x -6144 --origin-z -6144 --quiet

# 基线：约 9 分钟，必须与 DEVELOPMENT.md §4.1 对齐
python3 tools/terrain_probe.py --settings build/expanded.json \
  --min-y -512 --height 2048 --grid 96 --spacing 128 \
  --origin-x -6144 --origin-z -6144 --quiet
```

**验收标准（全部满足才进入 Phase 1）**

- `build/libs/issparkterrain-0.1.0.jar` 存在，约 28 KB。
- `build/probe-cp.txt` 存在。
- 冒烟输出：`decoded OK minY=-512 height=2048 top=1535 sea=165`。
- 全量基线复现：`min -471 / p50 -228 / p90 111 / p99 646 / max 1470`（允许 ±1 的舍入差）。
- `git diff` 只包含上述 3 个工具文件。

---

## 3. Phase 1：数据基线修复

### 3.1 去掉 BOM（低风险）

- 目标文件：`src/main/resources/data/minecraft/dimension/overworld.json`
- 做法：按二进制读取，若前三字节为 `EF BB BF` 则只删除这 3 字节，其余字节原样写回。
  不重新序列化，避免 74 KB 文件出现无意义 diff。
- 验收：扫描 `src/main/resources/**/*.json`，BOM 数量为 0；所有文件可被 `json.load(encoding="utf-8")` 解析。
- 后续新增的任何 Python 读取统一用 `encoding="utf-8-sig"` 作为防御。

### 3.2 重锚 surface_rule 的 10 处绝对 Y

**决策：按海平面比例缩放**（用户已确认）。

公式：

```
STRETCH = 2048 / 384 = 5.333333...
newY = round(165 + (oldY - 63) * STRETCH)
```

映射表：

| 旧值 | 新值 | 用途 |
|---|---|---|
| 60 | 149 | 红树林沼泽水面下沿 |
| 62 | 160 | 沼泽水面下沿 |
| 63 | 165 | 海平面（精确对齐） |
| 74 | 224 | 恶地赤陶土分层 |
| 97 | 346 | 恶地/疏林恶地粗土 |
| 256 | 1194 | 恶地橙色陶土上限 |

**做法**

- 写一次性 Python 转换脚本（可内联，不新增长期工具）：
  - 读取 `noise_settings/overworld.json`（`utf-8-sig`）。
  - 只遍历 `surface_rule`，定位所有 `{"anchor": {"absolute": Y}}`。
  - 用上表替换 `absolute` 值；断言恰好替换 10 处，否则报错退出。
  - 以 `indent=2, ensure_ascii=False` 写回（UTF-8 无 BOM）。
- **不要动**：
  - `vertical_gradient` 的 `above_bottom 72/64`（deepslate 已修）
  - `bedrock_floor` 的 `above_bottom 0/5`
  - 任何 `y_clamped_gradient` 的 1451/1536（这是地形 fade，不是 surface rule）

**验收**

- `grep '"absolute"' noise_settings/overworld.json` 返回 0 行。
- JSON 可解析；`git diff` 只有这 10 个数字变化。
- 重跑 Phase 0 的全量基线：**必须与 Phase 0 完全一致**（surface_rule 不参与 final_density 采样）。
- 游戏内（Phase 2 一起做）：沼泽水面在 Y=165；恶地分层出现在 224/346/1194 附近。

---

## 4. Phase 2：结构高度适配（体验优先级最高）

### 4.1 原理与决策

- 有 `project_start_to_heightmap` 的结构：`start_height` 是**相对偏移**，会叠加到高度图上。
  **不能改**，否则村庄等地表结构会下沉。
- 没有 heightmap 投影的地下结构：`start_height` 是绝对 Y，必须随容器重锚。
- 转换规则与 `tools/regen_worldgen.py` 的 `height_provider()` 一致：
  `{"absolute": Y}` → `{"above_bottom": Y - (-64)}`。

### 4.2 新增 `tools/adapt_structures.py`

该脚本是**可重复的生成器**，不是一次性手改：

```
用法：
  python3 tools/adapt_structures.py            # dry-run，只打印表格
  python3 tools/adapt_structures.py --apply    # 写入覆盖文件
```

行为：

1. 从 `~/.gradle/caches/fabric-loom/1.21.4/minecraft-common.jar` 读取
   `data/minecraft/worldgen/structure/*.json`。
2. 对每个结构打印：结构名、`start_height`、是否有 `project_start_to_heightmap`、是否改写。
3. 仅当 **没有** `project_start_to_heightmap` 且 `start_height` 含 `absolute` 时改写：
   - `absolute`：`above_bottom = Y + 64`
   - `uniform`：`min_inclusive` / `max_inclusive` 分别转换
4. `--apply` 时只把被改写的结构写到
   `src/main/resources/data/minecraft/worldgen/structure/<name>.json`，
   UTF-8 无 BOM、`indent=2`。
5. 打印汇总；若有结构被跳过，写明原因（heightmap / 非主世界 / 无 absolute）。

### 4.3 预期目标（dry-run 确认）

| 结构 | 原 start_height | 目标 | 说明 |
|---|---|---|---|
| `ancient_city` | `absolute -27` | `above_bottom 37` | 无 heightmap，深部 |
| `trial_chambers` | `uniform -40..-20` | `above_bottom 24..44` | 无 heightmap，深部 |
| `trail_ruins` | `absolute -15` | 预计跳过 | 有 `WORLD_SURFACE_WG` |
| `village_*` / `pillager_outpost` | `absolute 0` | 跳过 | 有 heightmap，保持相对 |
| `bastion_remnant` | `absolute 33` | 跳过 | 下界结构，不受主世界容器影响 |
| `mineshaft` | 代码内 `Y=50` | 不改 | 数据层无法修；作为已知限制 |
| `stronghold` | 代码内部决定 | 不改 | 先测量并记录 |

> `mineshaft` 若实测完全不可用，再单独讨论 Mixin；本计划默认接受深部矿道。

### 4.4 游戏内验证

```bash
# 旧区块不会更新，必须删世界
rm -rf run/terrain2048
sh gradlew runServer --no-daemon   # 首次约 19 分钟

# 用 RCON 定位并 forceload
python3 tools/rcon_long.py "locate structure minecraft:ancient_city 0 0"
python3 tools/rcon_long.py "forceload add <cx1> <cz1> <cx2> <cz2>"
python3 tools/rcon_long.py "save-all flush"

# 直接看方块，不看高度图
python3 tools/decode_column.py <chunk_x> <chunk_z> <local_x> <local_z> --world run/terrain2048
```

**验收标准**

- `ancient_city` 的深板岩砖/凝灰岩砖出现在 Y≈-475..-445，结构整体嵌在实心岩石中，没有悬空/泡水。
- `trial_chambers` 出现在 Y≈-488..-468；**重点检查底部是否触及熔岩线 -502**。
  - 若发现熔岩灌入：把 band 整体上移 20 格（`above_bottom 44..64`），重测。
- 地表村庄、掠夺者前哨没有被压到地下（抽查 1-2 个 `/locate structure` 结果）。
- 旧世界不参与验收。

---

## 5. Phase 3：生物群系 depth 带重标定

### 5.1 关键认知

- `multi_noise` 的 `depth` 参数来自 `noise_router.depth`，与地形塑形**共用同一个密度函数**。
- 因此**只改生物群系的 depth 参数区间**，绝不能再改 `overworld_amplified/depth` 本身。
- 131 条 `depth=0` 的地表群系保持不变。

### 5.2 测量

新增/扩展一个只读探针（二选一，推荐扩展 `density_column.py`）：

- 采样 `settings.noiseRouter().depth()`，在多个 (x,z) 上打印
  Y = -512, -400, -300, -221, -100, 0, 165, 400, 1000 的 min/p50/max。
- 目的：得到 `d(Y)`，即每个目标高度对应的 depth 输出区间。

### 5.3 映射规则（容器相对）

用与地形一致的仿射变换把 vanilla 的洞穴/深暗高度映射到新容器：

```
newY = -512 + (oldY + 64) * 5.3333
```

目标区间：

| 群系 | vanilla 参考 Y | 新容器目标 Y | 新 depth 区间 |
|---|---|---|---|
| `deep_dark` | -64 .. -8 | -512 .. -221 | `[d(-512), d(-221)]` |
| `lush_caves` | -10 .. 40 | -224 .. -43 | `[d(-224), d(-43)]` |
| `dripstone_caves` | -40 .. 0 | -384 .. -171 | `[d(-384), d(-171)]` |

执行时用测量得到的 `d(Y)` 计算实际数值；若区间出现重叠，按
`deep_dark` 最深、`dripstone` 居中、`lush` 最浅的顺序调整边界，保证互斥。

修改位置：[dimension/overworld.json](file:///workspace/src/main/resources/data/minecraft/dimension/overworld.json#L3542-L3612) 的三处 `depth` 数组。

### 5.4 高海拔群系的决策

- 不改。`multi_noise` 没有 Y 参数，无法按海拔选择群系；y>400 继续使用原版气候群系。
- 在 `docs/DEVELOPMENT.md` 的已知限制中写清楚，避免后续误以为漏做。

### 5.5 验收

- 离线：depth 采样表显示 `deep_dark` 的目标区间不与地表 `0` 重叠。
- 游戏内（forceload 窗口）：

```bash
python3 tools/rcon_long.py "execute positioned <x> -400 <z> if biome ~ ~ ~ minecraft:deep_dark run say deep_-400"
python3 tools/rcon_long.py "execute positioned <x> -250 <z> if biome ~ ~ ~ minecraft:deep_dark run say deep_-250"
python3 tools/rcon_long.py "execute positioned <x> -200 <z> if biome ~ ~ ~ minecraft:deep_dark run say deep_-200"
python3 tools/rcon_long.py "execute positioned <x> -50 <z> if biome ~ ~ ~ minecraft:deep_dark run say deep_-50"
```

**验收标准**

- `deep_dark` 只出现在目标深度以下（约 y < -221）。
- `lush_caves` / `dripstone_caves` 出现在各自区间，不再堆在容器底部。
- 地表群系没有明显回归（抽查 5 个不同 continentalness 的点）。
- 地形全量基线不变（Phase 3 只改生物群系参数，final_density 不应受影响）。

---

## 6. Phase 4：地形精修（可选，需单独批准）

> 默认**不做**。只有在前三阶段验收通过、且明确需要更高山峰/不同宏观格局时才启动。

### 6.1 顶部 fade

- 现状：fade foot 1451，max 1470，仅 2/9216 列被削。
- 可选实验：把 fade foot 提到 1500–1520，重跑全量基线。
- 回滚条件：出现平顶（`max` 贴近 1535）或 `columns in top 32 > 0`，立即回滚。

### 6.2 `overworld_amplified/{factor,offset}`

- 这是原版巨型 spline（35 KB / 60 KB），控制大陆/海洋宏观格局。
- **禁止手改**。若要改，必须走完整拟合流程：
  `tools/tune_shape.py` → `tools/fit_quantile.py` → 全量基线 → 游戏内对账。
- 需要单独批准，且单独分支。

### 6.3 性能

- 记录 `PROBE_TIME_MS` 与服务端 `Can't keep up!` 告警。
- 可尝试 `size_horizontal=2`（更粗插值，更快但更糊）；或评估缩小地下段。
- 任一改动都会影响容器锚点，必须重跑 Phase 0/2/3 的验收。

---

## 7. Phase 5：工程质量

### 7.1 LICENSE

- 新增根目录 `LICENSE`，MIT，`Copyright (c) 2026 Ispark`。
- 现有 `jar { from("LICENSE") }` 会自动把它打进 jar。
- 验收：`jar tf build/libs/issparkterrain-0.1.0.jar | grep -i license` 有输出。

### 7.2 CI

- 新增 `.github/workflows/build.yml`：
  - `actions/setup-java`，Temurin 21
  - `./gradlew build --no-daemon`
- 不在 CI 里跑 9 分钟探针；只验证编译与 jar。

### 7.3 文档

更新 `docs/DEVELOPMENT.md`：

- Phase 0 的 Linux/proxy 起手式（代理只写 shell，不写 `gradle.properties`）。
- surface_rule 10 处锚点的映射表。
- 结构覆盖清单与 `adapt_structures.py` 用法。
- 生物群系三组 depth 区间的测量值与最终值。
- 已知限制：mineshaft、stronghold、高海拔群系、fade。

---

## 8. 执行顺序与门禁

```
Phase 0 ──► 基线完全复现
   │
   ▼
Phase 1 ──► 基线不变 + 无 absolute 锚点
   │
   ▼
Phase 2 ──► dry-run 表正确 + 游戏内结构嵌岩、无熔岩
   │
   ▼
Phase 3 ──► 群系区间正确 + 地表无回归
   │
   ├──► Phase 4（可选，单独批准）
   │
   ▼
Phase 5 ──► LICENSE 进 jar + CI 绿 + 文档一致
```

**每次改动后的固定复验**

1. `sh gradlew build --no-daemon`
2. `expand_density.py` + 全量 `terrain_probe.py`（对照 §4.1）
3. 若涉及 surface/structure/biome：删 `run/terrain2048`，重开服务器，按 Phase 2/3 的游戏内检查。

---

## 9. 假设与决策记录

| 编号 | 决策 | 理由 |
|---|---|---|
| D1 | 使用 Temurin JDK 21（mise 安装） | 项目钉选 Java 21；避免 JDK 25 与 Loom/游戏运行的不确定性 |
| D2 | 代理只通过 `JAVA_TOOL_OPTIONS` 注入 | 代理是环境相关，不能写进仓库 |
| D3 | surface_rule 绝对 Y 按海平面比例缩放 | 保留恶地分层厚度与相对海平面位置；水面精确对齐 165 |
| D4 | 结构只改写「无 heightmap 投影」的地下结构 | 地表结构是相对偏移，改了就下沉 |
| D5 | `mineshaft` 本轮接受深部位置 | 数据层不可修；Mixin 风险/收益比不划算 |
| D6 | 生物群系只改 depth 区间，不改 density function | depth 与地形共用，改函数会破坏 Phase 0 基线 |
| D7 | 高海拔群系不新增 | multi_noise 无 Y 维度；需要替换 biome source，超出本轮范围 |
| D8 | Phase 4 默认不做 | 当前 max 1470 可接受；改动风险高且难回滚 |
| D9 | BOM 用二进制删除，不重排 JSON | 避免 74 KB 文件产生无意义 diff |

---

## 10. 风险与回滚

| 风险 | 触发条件 | 回滚 |
|---|---|---|
| 环境再次重置 | 新会话无 JDK 21/build | 重跑 Phase 0；补丁在 git 中可恢复 |
| 结构覆盖导致浮空/下沉 | 游戏内 decode 发现结构不在岩石中 | 删除对应覆盖 JSON，回到 vanilla 结构 |
| trial chambers 触熔岩 | 底部方块出现 lava | band 上移 20 格；仍不行则放弃覆盖 |
| 群系区间重叠 | depth 采样显示目标区间相交 | 按 deep_dark > dripstone > lush 的顺序收缩边界 |
| fade 改动削峰 | 平顶/`top 32` 列数 >0 | 恢复 fade foot 1451 |
| 旧世界不更新 | 用旧 `run/terrain2048` 测试 | 删世界重新生成 |

---

## 11. 本轮交付物清单

- [ ] `tools/terrain_probe.py` 跨平台 Java 解析
- [ ] `tools/density_column.py` 跨平台 java/javac 解析
- [ ] `tools/render_map.py` 通用 Pillow 提示
- [ ] `dimension/overworld.json` 去 BOM
- [ ] `noise_settings/overworld.json` 10 处 surface_rule 锚点重锚
- [ ] `tools/adapt_structures.py` + 2 个结构覆盖 JSON
- [ ] `dimension/overworld.json` 3 组 depth 区间
- [ ] `LICENSE`
- [ ] `.github/workflows/build.yml`（可选）
- [ ] `docs/DEVELOPMENT.md` 更新

---

## 12. 快速命令索引

```bash
# 环境
mise install java@21.0.13.1+2.0.LTS
export JAVA_HOME=/root/.local/share/mise/installs/java/21.0.13.1+2.0.LTS
export PATH="$JAVA_HOME/bin:$PATH"
export JAVA_TOOL_OPTIONS="-Dhttp.proxyHost=127.0.0.1 -Dhttp.proxyPort=18080 \
  -Dhttps.proxyHost=127.0.0.1 -Dhttps.proxyPort=18080 \
  -Dhttp.nonProxyHosts='localhost|127.0.0.1'"

# 构建
sh gradlew build --no-daemon
sh gradlew printProbeClasspath --no-daemon

# 探针
python3 tools/expand_density.py \
  --settings src/main/resources/data/minecraft/worldgen/noise_settings/overworld.json \
  --out build/expanded.json
python3 tools/terrain_probe.py --settings build/expanded.json \
  --min-y -512 --height 2048 --grid 96 --spacing 128 \
  --origin-x -6144 --origin-z -6144 --quiet

# 结构
python3 tools/adapt_structures.py            # dry-run
python3 tools/adapt_structures.py --apply

# 游戏内
rm -rf run/terrain2048
sh gradlew runServer --no-daemon
python3 tools/rcon_long.py "locate structure minecraft:ancient_city 0 0"
python3 tools/rcon_long.py "forceload add <x1> <z1> <x2> <z2>"
python3 tools/rcon_long.py "save-all flush"
python3 tools/decode_column.py <cx> <cz> <lx> <lz> --world run/terrain2048
```
