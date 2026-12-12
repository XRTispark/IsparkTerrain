# 兼容性 / ComPat

> v0.4.0 起生效。本文件只记录**验证到什么程度**，不代替上游文档。

## 容器尺寸（先看这个）

本模组把主世界改成 **2048 格高**（`min_y = -512`、`top = 1535`、海平面 165、岩浆线 -502）。
任何按 `-64..320` 假设写死高度或 Y 带宽度的模组都可能出问题；`NoiseBasedChunkGenerator`
的流体线（岩浆）已由 `NoiseBasedChunkGeneratorMixin` 重锚到 `min_y + 10`。

## Distant Horizons

- 声明：`fabric.mod.json` 的 `suggests` 里已列出 `distanthorizons`（不强制依赖）。
- 版本：DH 为**客户端**模组（LOD 生成、渲染都在客户端），本仓库不附带、也不在
  `run/mods` 里安装（专用服务端会拒绝加载 client-only 模组）。
- 实机状态：**未实机验证（本机无 GPU）**。按 DH 的公开行为，2048 容器超出其默认
  `maxLevel`/`worldHeight` 假设时应由 DH 自行截断或忽略越界 LOD；如果出现 LOD 只在
  -64..320 内出现，请在 DH 配置里把垂直范围调到容器高度（`-512..1535`）。
- 与本模组的交互面：本模组只在 `fillFromNoise` 之后清理浮空薄壳、并缓存 preliminary
  surface；两者都不改变方块 ID 语义，DH 读到的是最终方块。

## Voxy

- 声明：`suggests` 里已列出 `voxy`（不强制依赖）。
- Voxy 同样是客户端渲染模组，**未实机验证（无 GPU）**。
- 需要注意：Voxy 的 LOD 数据来自客户端世界的高度图/区块数据，2048 容器下请确认其
  垂直范围配置；本模组不改任何客户端渲染路径。

## 其他

| 模组/场景 | 状态 | 说明 |
|---|---|---|
| `modmenu` | 已声明 | 仅用于配置界面入口，无交互 |
| 结构类模组 | 未测 | 本模组用 `StructureY.placeAtAnchor` 把矿井/要塞锚到本地地表下 40/96 格；其它结构模组若自己算 Y，可能与本容器不匹配 |
| 旧区块密度混合 | 自动退回原版 | preliminary surface 缓存只在 `Blender.empty()`（没有与旧区块混合）时启用，接缝处行为与不装缓存完全一致 |
| 关闭新增优化 | — | `-Dissparkterrain.surface.cache=0` 关缓存、`-Dissparkterrain.cleanShells=false` 关薄壳清理 |
