# 兼容性 / ComPat

> v0.4.0 起生效。本文件只记录**验证到什么程度**，不代替上游文档。

## 容器尺寸（先看这个）

本模组把主世界改成 **2048 格高**（`min_y = -512`、`top = 1535`、海平面 165、岩浆线 -502）。
任何按 `-64..320` 假设写死高度或 Y 带宽度的模组都可能出问题。
v0.5.0 起主世界由自定义 `issparkterrain:heightmap` 生成器负责（岩浆线、基岩、深板岩都在
生成器内按参数写）；退回 `minecraft:noise` 时，`NoiseBasedChunkGeneratorMixin` 仍会把
流体线重锚到 `min_y + 10`。

云层高度**不在** `dimension_type` 里：1.21.4 没有 `cloud_height` 字段（1.21.6 才加入）。
本模组用客户端 Mixin 把主世界云层从原版 Y=192 抬到 **Y=1024**，见下节。

## 光影 / Iris / Oculus

- 云层：原版 1.21.4 的云平面固定 Y≈192，在 2048 容器里会压在山脚（默认地形 p99≈967、
  峰顶≈1299）。本模组在客户端 `CloudRenderer.render(...)` 的 `cloudHeight` 参数上做
  `@ModifyVariable` 覆盖为 **1024**，**只对 `min_y=-512 && height=2048` 的维度生效**，
  下界/末地保持原版。
- 调整：`-Dissparkterrain.cloudHeight=1024`（任意浮点，超出 `(minY, maxY)` 时自动忽略）；
  `-Dissparkterrain.cloudHeight=0` 关闭覆盖，回到原版 192。客户端启动日志会打印
  `Cloud height override: 1024.0 (property issparkterrain.cloudHeight)`。
- 声明：`fabric.mod.json` 的 `suggests` 已列出 `iris`（Fabric 端；Oculus 是 Forge/NeoForge
  分支，不声明）。本模组**不引入** Iris API 依赖，只改原版渲染路径的参数。
- Iris 1.8.x（1.21.4）支持扩展高度容器；更旧的版本若只渲染 `-64..320`，请先升级 Iris。
- 阴影距离建议 128–192：2048 容器的高落差会把阴影贴图拉稀，靠近高峰时云影/体积云容易出
  伪影，先降 shadow distance 再排查。
- **若 shaderpack 自己绘制云**（自带云渲染管线、不经过 `CloudRenderer`），上面这个覆盖不会生效
  ——这不是 bug：改用原版云，或在 shaderpack 配置里调云层高度。官方原版路径与部分光影的
  组合**未实机验证（本机无 GPU）**。


## Distant Horizons

- 声明：`fabric.mod.json` 的 `suggests` 里已列出 `distanthorizons`（不强制依赖）。
- 版本：DH 为**客户端**模组（LOD 生成、渲染都在客户端），本仓库不附带、也不在
  `run/mods` 里安装（专用服务端会拒绝加载 client-only 模组）。
- 实机状态：**未实机验证（本机无 GPU）**。按 DH 的公开行为，2048 容器超出其默认
  `maxLevel`/`worldHeight` 假设时应由 DH 自行截断或忽略越界 LOD；如果出现 LOD 只在
  -64..320 内出现，请在 DH 配置里把垂直范围调到容器高度（`-512..1535`）。
- v0.5.0 起主世界是自定义 `ChunkGenerator`：生成器实现了完整的
  `getBaseHeight`/`getBaseColumn`，服务端结构与 LOD 查询拿到的数据一致；但 DH 是否
  直接为自定义生成器生成 LOD 仍**未实机确认**。若 DH 只认原版噪声生成器，可把
  `overworld.json` 的 `generator` 换回 `minecraft:noise`（见 `docs/HEIGHTMAP-GENERATOR.md` §8）。

## Voxy

- 声明：`suggests` 里已列出 `voxy`（不强制依赖）。
- Voxy 同样是客户端渲染模组，**未实机验证（无 GPU）**。
- 需要注意：Voxy 的 LOD 数据来自客户端世界的高度图/区块数据，2048 容器下请确认其
  垂直范围配置；本模组不改任何客户端渲染路径。自定义生成器路径与 DH 相同，属未实机项。

## 真实物理 Pro / Physics Mod（`physicsmod`）

- 声明：`suggests` 里已列出 `physicsmod`（真实物理 Pro 与 Physics Mod 用同一个 mod id；不强制依赖）。
- 本机无 GPU，**未实机验证**。以下是与本模组相关的确定事实，供实机排查时对照：
  - 物理模组模拟的是"方块掉落 / 布娃娃 / 结构碎裂"，输入是客户端看到的方块与碰撞体，本模组不替换
    任何方块实体、不接管渲染，两边没有共享状态，**不存在加载冲突**。
  - 2048 容器下最大落差可达 1900 格（默认参数地表 p50 ≈ −200、p90 ≈ 586、峰顶 ≈ 1300，洋底 ≈ −420）。
    物理模组若按"离地高度"决定是否触发掉落/碎裂，这个落差会被放大：建议把物理模组的
    "最大影响高度/距离"限制在视野内（例如 64–128 格），否则玩家站在峰顶时整片山体都会进入
    模拟范围，直接掉帧。
  - **v0.5.0 自定义生成器天然没有浮空薄壳**：地形由 2D 高度场生成，洞穴在地表以下至少
    `caves.surface_clearance`（默认 8）格才开挖，所以每列地表都是连续实心；`ShellCleaner`
    只在退回 `minecraft:noise` 的旧管线里生效。物理模组看到的是普通实心方块，不会出现
    "一碰就整片塌"的悬空石壳。
  - **v0.5.1 起洞穴默认是干的**：海平面以下不再整层灌水，`caves.aquifers` 默认关闭；
    物理模组不会把整片地下当成水体，浮力/流体模拟范围明显缩小。
  - `deep_dark` 固定在地表下 `deep_dark.depth`（默认 221）格，只是群系与方块种类，不影响碰撞体。
  - 内存：2048 高度 × 128 section/区块，服务端建议 `-Xmx4G`；2 GiB 堆在 forceload
    150+ 区块并保存时可能 OOM（与物理模组无关）。
- 关闭旧管线的额外 pass 可用：`-Dissparkterrain.cleanShells=false`、
  `-Dissparkterrain.normalizeDeepDark=false`；自定义生成器对应改成
  `settings.caves.enabled=false` / `settings.deep_dark.normalize=false`。

## 其他

| 模组/场景 | 状态 | 说明 |
|---|---|---|
| `modmenu` | 已声明 | 设置页入口（v0.8.0 起真正可用）；未安装时可用 `/issparkterrain config` |
| 光影 / Iris（`iris`） | 已声明，未实机 | 云层由客户端 Mixin 抬到 Y=1024（`-Dissparkterrain.cloudHeight` 可调，0 关闭）；shaderpack 自带云可能绕过（见上节） |
| 真实物理 Pro / `physicsmod` | 已声明，未实机 | 无加载冲突；v0.5.0 高度图地形天然无浮空薄壳；2048 容器落差大，建议限制物理模组的"最大影响高度"（见上节） |
| 结构类模组 | 已实测矿井/要塞 | 本模组用 `StructureY.placeAtAnchor` + 生成器 `getBaseHeight` 把矿井/要塞锚到本地地表下 40/96 格；其它结构模组若自己算 Y，可能与本容器不匹配 |
| 旧区块密度混合 | 自动退回原版 | preliminary surface 缓存只在 `Blender.empty()`（没有与旧区块混合）时启用，接缝处行为与不装缓存完全一致 |
| 关闭新增优化 | — | 旧管线：`-Dissparkterrain.surface.cache=0`、`cleanShells=false`；自定义生成器：`settings.caves.enabled`、`settings.deep_dark.normalize` |

## 配置（`config/issparkterrain.json`）

v0.8.0 起所有可调项都有配置文件，并可从设置页修改（Mod Menu 入口或 `/issparkterrain config`）。

- **优先级**：显式系统属性（`-Dissparkterrain.*`）> 配置文件 > 内置默认。原有 `-D` 开关继续有效且
  不会被写回文件。
- **运行时组**（`cloud_height`、`clean_shells`、`mark_river_biomes`、`normalize_deep_dark`、
  `surface_cache_entries`、`deep_dark_depth`）：下一区块/下一帧生效，已生成区块不回改。
- **`terrain` 段**：`overworld.json` 的 `generator.settings` 子集，**只对新建世界生效**。
  模组在打开存档时检查 `level.dat` 是否存在：存在就完全忽略 `terrain`，保证旧世界不出现新旧区块断层。
  合并结果会随新世界写进 `level.dat`，之后再改配置不会影响该世界。
- **多人服务器**：地形生成在服务端，客户端设置页只写客户端配置；请直接编辑服务器端
  `config/issparkterrain.json` 后创建新世界。云层高度是客户端渲染，客户端改即可。
- `terrain` 合并失败（例如把 `sea_level` 调到容器外）时保留 `overworld.json` 原值并打印 warn，
  不会崩服。
- **设置页未实机验证**（本机无 GPU）；命令行与配置文件路径均已验证。
