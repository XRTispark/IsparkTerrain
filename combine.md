# combine.md — 远端 v0.2.0 与本地 WIP 的融合记录

本文件记录 **2026-12-11** 那次 `origin/main`(v0.2.0) 与本地工作副本的融合：
为什么合、冲突怎么判、验证做了什么、怎么回滚。
面向"下一次要接着改这里的人"，不是面向使用者（使用者请看 [README.md](README.md)）。

---

## 1. 融合前的两条线

| | 内容 | 顶点提交 |
|---|---|---|
| 本地 WIP | 2048 容器地形 + 一整套拟合/探针工具 + 一条**未完成**的"`depth` 相对地表"实验 | `c522db2` |
| 远端 main | v0.2.0：surface_rule 重锚、结构重锚、群系 depth 带、LICENSE、CI | `9e16761`（tag `v0.2.0`） |

两条线都改世界生成数据，且**改的是同一个文件的同一批字段**——这是全部冲突的来源。

融合前先给本地留了快照分支，避免任何一步回不去：

```powershell
git branch backup/local-wip-20261211 c522db2
```

> 该快照分支**只存在于作者那台机器**，从未推送；远端也没有 `c522db2`。见 §7。

---

## 2. 七个冲突文件与判定

`git merge origin/main --no-commit --no-ff` 报出 7 个冲突：

| 文件 | 冲突性质 | 判定 |
|---|---|---|
| `worldgen/structure/ancient_city.json` | add/add，3 hunk | **取远端**（`above_bottom 37`） |
| `worldgen/structure/trial_chambers.json` | add/add，10 hunk | **取远端**（uniform `above_bottom 24..44`） |
| `README.md` | 文档叙述 | 手工合并双方 |
| `docs/DEVELOPMENT.md` | 文档叙述 | 手工合并双方 |
| `tools/density_column.py` | 4 hunk，JDK 解析 | 手工合并（§4） |
| `tools/render_map.py` | 2 hunk，Pillow 提示 | 手工合并（§4） |
| `tools/terrain_probe.py` | 1 hunk，JDK 解析 | 手工合并（§4） |

自动合并成功、**但结果仍需人工判定**的两个（它们才是真正危险的地方——没有任何冲突标记）：

- `worldgen/noise_settings/overworld.json` 的 **10 处 `surface_rule` anchor** 干净地拿到了远端值
  `346, 160, 165, 149, 165, 1194, 224, 165, 165, 224`（规则 `newY = round(165 + (oldY − 63) × 5.3333)`）。
  本地原值是 `97, 62, 63, 60, 63, 256, 74, 63, 63, 74`——按原版 63 海平面写的，与 `sea_level=165` 脱节。
  **这部分必须取远端**，取本地会让 63..165 段海床拿不到水下规则。
- 同一文件的 `noise_router` 被拼成两边各取一半（见 §3）。
- `dimension/overworld.json` 同时拿到了远端的"去 BOM"与三条地下群系 `depth`（78124 B，134 条群系）。

---

## 3. 真正的难点：两套 `depth` 语义互斥

合并工具把 `noise_router` 拼成了**两边各取一半**的状态：

```
continents → minecraft:issparkterrain/biome_continents   ← 本地实验函数
depth      → minecraft:issparkterrain/climate_depth      ← 本地实验函数
```

而群系 `depth` 带来自远端、按**绝对深度**标定（`deep_dark [0.42, 0.84]` 等）。
本地实验函数的整套前提却是 **`depth` 相对地表**：

```
climate_depth = clamp(0.45 + (surface_pred − y) × 0.0078125, −1.5, 2.0)
```

两套语义混在一起的后果不是报错，而是**地表整片落进洞穴带**——静默的、产生不了任何告警的地形灾难。

判定依据是本地那条线**从未达标**：

| 指标 | 实测 | 要求 |
|---|---|---|
| `surface_pred` 对陆地偏差 | 系统性低估约 **527 格** | ≈ 0 |
| `\|err\| < 32` 命中率 | **0%** | 大部分列 |
| 1024 列采样中陆地列数 | 63 | — |

所以**世界数据整体取远端已验证的 v0.2 基线**，`noise_router` 改回原版引用：

```
continents → minecraft:overworld/continents
depth      → minecraft:overworld_amplified/depth
```

本地三个实验密度函数**保留在仓库里但不接入**（`noise_router` 对它们零引用，删除不影响地形，
仅作为 [DEVELOPMENT §9.7](docs/DEVELOPMENT.md) 的留档与后续重启基线）。

> 这一步的判据是"已验证 vs 未验证"，不是"新的 vs 旧的"。本地那条线思路正确（[DEVELOPMENT §9.2](docs/DEVELOPMENT.md)
> 的残留限制根因确实是 `depth` 用绝对 Y），但预测器不合格，不能拿世界数据去赌。

---

## 4. 工具链的合并取向

两条线各自改过同一批脚本，取向不同：

- 远端：加了 `--depth-scan` / `--biome-scan`，JDK 按 `JAVA_HOME`/`PATH` 找（跨平台），但**必须从项目根目录**运行。
- 本地：抽出 `tools/_javaenv.py` 统一解析 JDK / scratch / CLI 相对路径，**任意目录可运行**。

合并策略：**保留 `_javaenv` 作为唯一解析层**，把远端的模式分发与提示文案接进来。

| 文件 | 处理 |
|---|---|
| `tools/terrain_probe.py` | `import _javaenv` + `JAVA = _javaenv.java()`，删掉远端重复的 `_find_jdk_tool`（`_javaenv` 覆盖同功能且更全） |
| `tools/density_column.py` | 同上；保留远端 `--depth-scan`/`--biome-scan` 的 `args[1]` 分发，`cp_file` 走 `_javaenv.PROJECT`，`--dimension`/`--settings` 过 `_javaenv.path()` |
| `tools/render_map.py` | docstring 合并双语提示；Pillow 缺失的 `SystemExit` 文案取远端详尽版 |

> **复核发现一处合并回退（已修）**：融合后的 `_javaenv._candidates()` 把可执行名硬编码成
> `java.exe` / `javac.exe`，在 Linux 上必然走到 `no JDK found`。这是"用本地解析层整体替掉远端
> 跨平台实现"带来的副作用——§5 的验证跑在 Windows 上，所以没暴露。现改为按 `os.name` 拼可执行名
> （Windows 仍 `java.exe`），并补回远端原有的 `PATH` 兜底作为第 5 顺位。

---

## 5. 验证

融合后重跑了完整验证链，**基线必须逐位复现**才算合并成功。

### 5.1 构建

```
gradlew build  →  build/libs/issparkterrain-0.2.0.jar  (32 KB)
```

jar 内容核对：

- 21 个 `worldgen/**/*.json` = **18 个接入** + 3 个未接入实验函数
- `LICENSE_issparkterrain` 在包内
- `data/minecraft/dimension/overworld.json` 首字节 `7B 0D 0A`（`{` 开头，**无 BOM**）

### 5.2 脚本

`tools/` 下 33 个 `.py` 全部 `python -m py_compile` 通过；无残留冲突标记；除
`from __future__ import annotations` 外无未用 import。

### 5.3 全量基线复跑（关键）

```powershell
gradlew.bat printProbeClasspath
python tools\expand_density.py --settings src\main\resources\data\minecraft\worldgen\noise_settings\overworld.json --out build\expanded.json
python tools\terrain_probe.py --settings build\expanded.json --min-y -512 --height 2048 --grid 96 --spacing 128 --origin-x -6144 --origin-z -6144 --csv-out build\verify_merge.csv
```

9216 列，结果与 v0.2 文档基线**逐位吻合**：

```
min -471 / p50 -228 / p90 111 / p99 646 / max 1470    ceiling 96.8%
headroom 65 blocks, columns in top 32: 0 (0.00%)
slope p50 0.211 / p90 1.555 / p99 3.289 / max 8.133
```

分位数一个不差 → 合并没有引入任何地形回归。

### 5.4 独立复核（Linux 容器，2026-12-11 二次执行）

上面 §5.1–5.3 跑在 Windows 机器上。发布后又在纯 Linux 容器里从零重跑了一遍，结论一致，
顺带暴露了 §4 那条 `_javaenv` 的 Windows-only 回退。

```
构建         sh gradlew build --no-daemon  →  BUILD SUCCESSFUL in 13m 14s
             build/libs/issparkterrain-0.2.0.jar  32098 B（§5.1 记的是 32 KB，一致）
jar 内容      worldgen/**/*.json = 21、worldgen/structure/ 两个覆盖文件、LICENSE_issparkterrain、
             data/minecraft/dimension/overworld.json 首字节 `{`（无 BOM）
探针         9216 列，PROBE_TIME_MS 572761
```

六项统计与 §5.3 逐位相同：

```
min -471 / p50 -228 / p90 111 / p99 646 / max 1470    ceiling 96.8%
headroom 65 blocks, columns in top 32: 0 (0.00%)
slope p50 0.211 / p90 1.555 / p99 3.289 / max 8.133    steeper than 45°: 3103/18240 = 17.0%
```

`analyze_surface.py` 的横向量也一致：`land% 7.6 / steep% 17.4 / lambda 768`。

三个环境坑（容器里没有的东西，下次别再踩）：

1. **Java 直连下载会卡死在 0 字节**。`gradlew` 下发行版超时四次，但同一 URL 用 `curl` 是 35 MB/s。
   解法：`curl` 把 `gradle-9.5.1-bin.zip` 预置进 `~/.gradle/wrapper/dists/gradle-9.5.1-bin/<hash>/`，
   再给 JVM 挂代理 `JAVA_TOOL_OPTIONS=-Dhttps.proxyHost=127.0.0.1 -Dhttps.proxyPort=18080`（见 DEVELOPMENT §1.1b）。
2. **JDK 25 也能构建**。容器里 mise 只有 11/17/25，没有 21；`sourceCompatibility = 21` 走 `--release` 目标，
   产物与 JDK 21 一致。所以 §1.1b "必须切 21" 只在 CI 严格对齐时必要。
3. **探针要仓库内 `.gradle-home`**。工具里 `MC_JAR` 硬编码 `<project>/.gradle-home/caches/fabric-loom/1.21.4/minecraft-common.jar`，
   而容器构建把缓存放在 `~/.gradle`。对齐方式：`ln -s /root/.gradle .gradle-home`（`.gradle-home/` 已在
   `.gitignore`，但符号链接本身会以未跟踪形式出现在 `git status`）或构建时设 `GRADLE_USER_HOME=/workspace/.gradle-home`。

---

## 6. 提交与推送

### 6.1 融合本来长这样（在作者那台机器上）

```
2c26b65 docs: correct jar worldgen JSON count (21 total, 18 wired + 3 experimental)
3779d99 Merge origin/main (v0.2.0) into local work, keeping v0.2 world data as baseline
          ├─ parent 1: c522db2 (本地 WIP 快照)
          └─ parent 2: 9e16761 (远端 v0.2.0, tag v0.2.0)
c522db2 chore: snapshot local work-in-progress before fusing origin/main
9e16761 chore: release v0.2.0
```

### 6.2 实际发布出去的历史（被压平了）

推送后 `origin/main` 只留下**一个根提交**，融合树以完整快照的形式提交：

```
ddd9b08 docs: add combine.md recording the v0.2.0 x local WIP merge decisions and verification
        （无父提交；作者 XRTispark，2026-12-11 22:39 +0800）
```

所以 `c522db2` / `3779d99` / `2c26b65` 以及 `backup/local-wip-20261211` 分支在远端和后续克隆里**都不存在**。
旧内容仍可通过这两条引用取到（远端都在）：

| 引用 | 指向 | 用途 |
|---|---|---|
| `refs/tags/v0.2.0` | tag 对象 `ce9478a` → `9e16761` | 融合前的远端 v0.2.0 |
| `refs/heads/trae/agent-vXpjJZ` | `9e16761` | 同上（tag 丢失时的备份路径） |

净差异（`git diff v0.2.0 ddd9b08`）**27 文件 / +2679 −63**；不含 `combine.md` 自身 204 行时是
**26 文件 / +2475 −63**，与融合时记的 `26 / +2472` 相差的 3 行来自后来的文档更正提交。

内容是 12 个新工具（`_javaenv.py` + 11 个拟合/扫描脚本）、3 个实验密度函数、§9.7 的留档文字，
以及本文件。

## 7. 回滚

历史压平后，`git revert -m 1 3779d99` 在本仓库**跑不通**（对象不存在）。能用的粒度是引用而不是提交：

| 想回到 | 命令 | 说明 |
|---|---|---|
| 融合前的远端 v0.2.0 | `git fetch origin tag v0.2.0` 然后 `git checkout v0.2.0` | tag 在远端仍在 |
| 同上（tag 不可用） | `git fetch origin trae/agent-vXpjJZ && git checkout 9e16761` | 同一棵树 |
| 撤销融合（保留世界数据回退、不动历史） | `git checkout v0.2.0 -- <path>` 逐目录取回 | 融合提交无第二父，不能 `revert -m` |
| 回到融合前的本地 WIP | 只能在作者那台机器上 `git checkout backup/local-wip-20261211` | 未推送，远端没有 |

`main` 的历史已经不可"退"，只能"取文件"。若确实要恢复一条可分叉的历史，需在作者机器上重新推送
`3779d99` 及其祖先，并强推 `main`。

---

## 8. 融合后仍然开放的事

> **2026-12-12 v0.3.0 收口**：G1 高度抬升、G7 群系对齐、G8 瀑布、G6 结构 Y、G3 高度图、
> G4/G5 实测、T5 分段、T8 取数过滤全部完成；G6/G8 已在全新世界跑过，顺带修掉恶地
> 黏土带越界崩溃（G14）。证据在 [DEVELOPMENT §9.10](docs/DEVELOPMENT.md) 与
> [OPEN-GAPS](docs/OPEN-GAPS.md)。下面只留**还没做**的。

1. ~~**游戏内确认 G6/G8**~~ → ✅ **已做（9.10）**：全新世界实测矿井 384..408（地表 440）、
   要塞 39..69（地表 122）、瀑布 `(2936,-484)` 水柱 145..211；`mixin apply failed` 无。
   期间发现恶地区块生成崩溃（`SurfaceSystem.getBand` 负下标），已用 `floorMod` 修复。

2. **`depth` 相对地表化**（[DEVELOPMENT §9.7](docs/DEVELOPMENT.md)）。
   实验文件 `issparkterrain/{biome_continents,surface_pred,climate_depth}.json` 在库但未接入。
   `router_fit.py` 的 0 行 bug 已修，`r(surface, depth) = 0.84` 是所有单场里最高的，
   但 P2 已判定**单场不够**（残差 p90 ≈290 格 vs 门槛 48），所以 `depth` 继续绝对锚定；
   G1 已把 deep_dark 顶端从 -460 抬到 -360，离目标 -221 还差 139。

3. **性能**：G7 实测 58.8 ms/列（9216 列 541 s、峰值 463 MB）。
   `perf_probe --variant` 分段：`river_carve` 61.1、洞穴 13.9、`min` 66.6 ms/列
   → **92% 在基础地形树**（vanilla 的 `range_choice(sloped_cheese)` 会二次求值）。
   `size_horizontal` 试过并回退（§9.9.3）；再往下只能重构 vanilla 密度树，风险大于收益。

---

## 附：本次改动没有触及的东西

容器参数（`min_y -512` / `height 2048` / `sea_level 165`）、`overworld_amplified/{factor, offset}`
的输入尺度、`NoiseBasedChunkGeneratorMixin`（熔岩线重锚 `min_y + 10`）——保持融合前状态。
顶部 fade 仍是 foot 1451，但 G1 后 max=1400、顶部 32 格 0 列，实测不生效。
唯一的 Java 逻辑新增是结构 Mixin（锚点 + 放置 redirect）、`SurfaceSystemBandMixin`
与 G8 的 `WaterfallFeature`。
