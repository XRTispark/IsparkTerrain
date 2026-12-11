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

---

## 6. 提交与推送

```
2c26b65 docs: correct jar worldgen JSON count (21 total, 18 wired + 3 experimental)
3779d99 Merge origin/main (v0.2.0) into local work, keeping v0.2 world data as baseline
          ├─ parent 1: c522db2 (本地 WIP 快照)
          └─ parent 2: 9e16761 (远端 v0.2.0, tag v0.2.0)
c522db2 chore: snapshot local work-in-progress before fusing origin/main
9e16761 chore: release v0.2.0
```

相对远端 v0.2，本次净增 **26 文件 / +2472 −63**（`git diff --stat 9e16761 3779d99`），
主要是 12 个新工具（`_javaenv.py` + 11 个拟合/扫描脚本）、3 个实验密度函数，
以及 §9.7 的留档文字。

推送后 `git rev-list --left-right --count origin/main...HEAD` = `0 0`，工作区干净。

---

## 7. 回滚

三种粒度，都在本地可用，不依赖网络：

| 想回到 | 命令 |
|---|---|
| 融合前的本地 WIP | `git checkout backup/local-wip-20261211` |
| 融合前的远端 v0.2.0 | `git checkout v0.2.0` |
| 撤销融合提交本身 | `git revert -m 1 3779d99`（保留远端侧，回到本地 WIP 的世界数据） |

`-m 1` 指向 `c522db2`：即"保留第一父提交的内容"。

---

## 8. 融合后仍然开放的事

1. **`depth` 相对地表化**（[DEVELOPMENT §9.7](docs/DEVELOPMENT.md)，当前标 ⬜）。
   实验文件 `issparkterrain/{biome_continents,surface_pred,climate_depth}.json` 在库但未接入。
   重启这条线的门槛写在 §9.7：先 `router_fit.py` 找真正预测地表的字段 →
   `fit_surface.py` 拟合 `surface(continents)` → `depth_probe.py` 核对 `rel = y − surface`。
   三步都过才允许动 `noise_router`。
   这条弯路的核心教训：**直接从注册表读密度函数拿到的是常量**（vanilla 的 `RandomState.create`
   会用 visitor 重新绑定成 cache + 真实噪声实例），必须从已解析的 `NoiseRouter` 取样。

2. **`mineshaft` 的 Y** 硬编码在代码里（`new BlockPos(..., 50, ...)`），数据层改不了，
   当前接受它待在深部。要修需 Mixin。

3. **性能**：2048 容器下生成新区块明显慢于原版，见 [DEVELOPMENT §9.5](docs/DEVELOPMENT.md)。

---

## 附：本次改动没有触及的东西

容器参数（`min_y -512` / `height 2048` / `sea_level 165`）、`final_density` 的顶部 fade（foot 1451）、
`overworld_amplified/{factor, offset}` 的输入尺度、以及唯一的 Java 逻辑代码
`NoiseBasedChunkGeneratorMixin`（熔岩线重锚 `min_y + 10`）——全部保持融合前状态。
