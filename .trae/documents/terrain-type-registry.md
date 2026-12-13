# TerrainType 群系地形注册表

## 1. 摘要

为当前自定义高度图生成器增加一个**代码层 `TerrainType` 注册表**，以**唯一群系 ID** 为粒度，
把主世界 134 条 `multi_noise` 条目背后的 **53 个唯一群系**全部注册为 `TerrainType`。
每个 `TerrainType` 统一描述该群系的地形分类、表层材质策略、积雪/陡坡行为，生成器不再靠
`path.contains("ocean")` 这类字符串判断，而是通过注册表查询。

本方案**不注册 Minecraft `Structure`**，不会产生 `/locate structure` 条目，也不改变结构生成；
用户已明确选择“代码层 TerrainType 注册表 + 群系粒度”。

## 2. 当前状态

### 2.1 相关文件

| 文件 | 作用 |
|---|---|
| `src/main/java/com/isspark/terrain/IsparkTerrain.java` | `onInitialize()` 注册 `WaterfallFeature`、`issparkterrain:heightmap` 生成器；当前没有 TerrainType/命令 |
| `src/main/java/com/isspark/terrain/worldgen/heightmap/HeightmapChunkGenerator.java` | `buildSurface()` L515-L601 用 `path.contains(...)` 硬编码群系表层；`applyCaveBiomes()` / `applyDeepDark()` 独立处理洞穴/深暗 |
| `src/main/java/com/isspark/terrain/worldgen/heightmap/HeightmapSettings.java` | `Surface` L175-L196 和 `Surface.Blocks` L198+ 定义全局表层材质；`Surface.DEFAULT` 是全局默认 |
| `src/main/resources/data/minecraft/dimension/overworld.json` | 134 条 `multi_noise` 条目，实际唯一群系 **53** 个；同一群系有多个参数变体 |
| `docs/DEVELOPMENT.md` | §12 记录 v0.5.x 生成器实现；§9 记录结构高度适配 |
| `docs/OPEN-GAPS.md` | 已知限制：特殊群系表层是近似实现 |

### 2.2 现状问题

`buildSurface()` 当前判断链：

```java
boolean ocean = path.contains("ocean") || path.contains("river") || path.contains("beach");
if (path.contains("mushroom")) { ... }
else if (path.contains("badlands")) { ... }
else if (path.contains("old_growth") && (spruce|pine)) { ... }
else if (path.contains("desert")) { ... }
else if (ocean) { ... }
else if (temperature < snowTemperature || y > snowLine || path.contains("snow") || path.contains("frozen")) { ... }
else if (slope > slopeStone) { ... }
else { grass/dirt }
```

问题：

1. 群系地形规则分散在字符串判断里，新增/调整群系要改生成器主类；
2. 53 个唯一群系没有统一 ID、分类和元数据，无法在代码里枚举/管理；
3. 特殊群系（蘑菇岛、恶地、原始针叶林等）没有结构化描述，后续扩展只能继续加 `if`；
4. 全局 `Surface.Blocks` 与群系特例混在一起，无法按群系覆盖。

## 3. 目标设计

### 3.1 粒度

- **唯一群系 ID** 为键：`minecraft:ocean`、`minecraft:badlands` 等，共 **53** 个。
- `overworld.json` 中同一群系的 2–10 个参数变体共享同一个 `TerrainType`。
- 生成器运行时按 `Holder<Biome>` 的 key 查询；未知/模组群系走路径推导的 fallback，不阻塞生成。

### 3.2 注册表

新增包 `com.isspark.terrain.worldgen.terrain`：

| 新文件 | 内容 |
|---|---|
| `TerrainCategory.java` | `OCEAN / BEACH / RIVER / LAND / MOUNTAIN / CAVE / DEEP_DARK / SPECIAL` |
| `SurfaceKind.java` | `GRASS / SAND / GRAVEL / STONE / SNOW / MYCELIUM / PODZOL / RED_SAND / DESERT / OCEAN` |
| `TerrainType.java` | record：`ResourceLocation biome, TerrainCategory category, SurfaceKind surface, boolean snow, boolean stoneSlope` |
| `TerrainTypes.java` | 自定义 `Registry<TerrainType>`、biome 索引、`bootstrap()`、`get(...)`、`all()`、`defaultFor(...)` |

`TerrainTypes` 用 Fabric API 创建简单注册表：

```java
public static final ResourceKey<Registry<TerrainType>> KEY =
        ResourceKey.createRegistryKey(ResourceLocation.fromNamespaceAndPath(MOD_ID, "terrain_type"));

public static final Registry<TerrainType> REGISTRY =
        FabricRegistryBuilder.createSimple(KEY).buildAndRegister();
```

- 注册表 ID：`issparkterrain:terrain_type`。
- 条目 ID：`issparkterrain:<biome_path>`，例如 `issparkterrain:badlands`。
- `TerrainType.biome()` 保存原始群系 ID，便于反查。
- `bootstrap()` 在 `IsparkTerrain.onInitialize()` 中调用，遍历 `BuiltInRegistries.BIOME.keySet()`，
  为每个群系生成并注册默认 `TerrainType`，再用 `SPECIAL_OVERRIDES` 覆盖特殊群系。
- `get(Holder<Biome>)` 先查索引；未注册的 modded 群系用 `defaultFor(id)` 即时构造并缓存到
  `ConcurrentHashMap`，不写入已冻结的注册表，保证线程安全。

### 3.3 默认推导规则

`defaultFor(ResourceLocation biome)` 分两部分：**分类**（管理元数据）和**表层**（生成行为）。

分类规则（按顺序命中）：

| 路径条件 | category |
|---|---|
| 含 `ocean` | OCEAN |
| 含 `beach` / `stony_shore` | BEACH |
| 含 `river` | RIVER |
| 含 `deep_dark` | DEEP_DARK |
| 含 `caves` | CAVE |
| 含 `peaks` / `slopes` / `grove` / `meadow` / `windswept` | MOUNTAIN |
| 含 `mushroom` | SPECIAL |
| 其他 | LAND |

表层规则（按顺序命中，保持当前 `buildSurface()` 输出）：

| 路径条件 | surface | snow | stoneSlope |
|---|---|---|---|
| 含 `ocean` | OCEAN | false | false |
| 含 `river` | OCEAN | false | false |
| 含 `beach` | SAND | false | false |
| 含 `stony_shore` | GRASS | false | true |
| 含 `mushroom` | MYCELIUM | false | false |
| 含 `badlands` | RED_SAND | false | false |
| 含 `desert` | DESERT | false | false |
| 含 `old_growth` 且含 `spruce`/`pine` | PODZOL | false | false |
| 含 `snow` / `frozen` | SNOW | true | false |
| 含 `caves` / `deep_dark` | STONE | false | false |
| 其他 | GRASS | false | true |

> `RIVER` 使用 `SurfaceKind.OCEAN` 是为了保留当前“低于海平面 24 格用 gravel”的行为；
> `grove`/`ice_spikes`/`jagged_peaks`/`stony_peaks` 不强制 `SNOW`，仍由
> `snowTemperature`/`snowLine` 与 `stoneSlope` 决定，避免改变现有输出。

> `RIVER` 使用 `SurfaceKind.OCEAN` 是为了保留当前“低于海平面 24 格用 gravel”的行为；
> `grove`/`ice_spikes`/`jagged_peaks`/`stony_peaks` 不强制 `SNOW`，仍由
> `snowTemperature`/`snowLine` 与 `stoneSlope` 决定，避免改变现有输出。

**例外固定值**（仍走注册表，不写在生成器里）：

- `minecraft:stony_peaks`：`MOUNTAIN / GRASS / stoneSlope=true`（保持当前行为：平地草、陡坡石）。
- `minecraft:windswept_gravelly_hills`：`MOUNTAIN / GRASS / stoneSlope=true`（保持当前行为）。
- `minecraft:snowy_beach`：`BEACH / SAND`（保持当前 `ocean` 分支优先的行为）。
- `minecraft:lush_caves`、`minecraft:dripstone_caves`、`minecraft:deep_dark`：`CAVE`/`DEEP_DARK`，
  表层 `STONE`；它们的实际洞穴群系由 `applyCaveBiomes()` 处理，不受 `buildSurface()` 影响。

### 3.4 生成器改造

`HeightmapChunkGenerator.buildSurface()` L515-L601：

1. 通过 `chunk.getNoiseBiome(...)` 得到 `Holder<Biome>` 后，调用 `TerrainTypes.get(biome)`；
2. 用 `type.category()`、`type.surface()`、`type.snow()`、`type.stoneSlope()` 替换 `path` 判断链；
3. `SurfaceKind` 到方块的选择仍使用现有 `Surface.Blocks`，保持 JSON 可替换；
4. 保留 `surfaceSettings.snowTemperature()` 与 `snowLine()`：仅当 `kind == GRASS` 时应用，
   与当前“特殊材质优先、普通草地在高海拔转雪”的顺序一致；
5. `ocean` 的“深海 24 格以下用 gravel”仍在 `SurfaceKind.OCEAN` 分支内实现。

伪代码：

```java
TerrainType type = TerrainTypes.get(biome);
BlockState top;
BlockState filler;
switch (type.surface()) {
    case OCEAN -> { top = y < seaLevel - 24 ? gravel : sand; filler = sand; }
    case SAND -> { top = sand; filler = sand; }
    case RED_SAND -> { top = redSand; filler = terracotta; }
    case DESERT -> { top = sand; filler = sandstone; }
    case MYCELIUM -> { top = mycelium; filler = dirt; }
    case PODZOL -> { top = podzol; filler = dirt; }
    case SNOW -> { top = snow; filler = dirt; }
    case STONE -> { top = stone; filler = stone; }
    case GRAVEL -> { top = gravel; filler = gravel; }
    case GRASS -> {
        if (temperature < surfaceSettings.snowTemperature() || y > surfaceSettings.snowLine()) {
            top = snow; filler = dirt;
        } else if (type.stoneSlope() && slope > surfaceSettings.slopeStone()) {
            top = stone; filler = stone;
        } else {
            top = grass; filler = dirt;
        }
    }
}
```

`applyCaveBiomes()` 的 `lush_caves`/`dripstone_caves` 查找保持不变；`applyDeepDark()` 不变。
`TerrainTypes` 只作为“群系地形元数据”的唯一来源，不参与高度场计算，避免与气候采样形成循环。

### 3.5 注册与启动校验

`IsparkTerrain.onInitialize()` 在注册 generator 之后调用：

```java
TerrainTypes.bootstrap();
```

`bootstrap()` 完成后输出：

```
TerrainTypes: registered N types for M biomes (dimension uses 53 unique biomes)
```

并做一次一致性检查：

- `REGISTRY.keySet().size()` 与索引大小一致；
- 不存在重复 `biome` ID；
- 53 个当前维度群系全部可在索引中命中（可在 `TerrainTypes` 内硬编码 53 个 ID 列表做启动校验；
  该列表仅用于校验，不作为注册来源）。

不在 `onInitialize()` 里读取 `overworld.json`，避免数据包加载顺序问题。

## 4. 明确不做

- 不注册 Minecraft `Structure`，不新增 `structure_set`，不改变 `/locate structure`。
- 不新增数据包 JSON 或 `/reload` 热重载；注册表是代码层静态注册。
- 不按 134 条参数变体分别注册；只按 53 个唯一群系注册。
- 不改变高度场、河流、洞穴、`deep_dark` 的生成算法。
- 不改变 `Surface.Blocks` 的字段和 JSON 结构。
- 不新增游戏内命令（如 `/issparkterrain terrain list`）；`TerrainTypes.all()` 先作为代码 API，
  后续需要 UI/命令时再接入。

## 5. 假设与决策

| 编号 | 决策 | 理由 |
|---|---|---|
| D1 | 以唯一群系 ID 为键，53 个 | `multi_noise` 的 134 条是参数变体；管理粒度按群系而不是条目 |
| D2 | 使用 Fabric `FabricRegistryBuilder.createSimple` | 真正的 `Registry<TerrainType>`，可枚举、可扩展；不需要 Mixin |
| D3 | 行为保持优先 | 本次是注册表重构，默认 53 个群系的表层输出应与当前一致；特殊材质的进一步现实化留到后续单独改动 |
| D4 | 未知群系 fallback | 兼容其他模组群系，避免 `get` 返回 null 导致生成崩溃 |
| D5 | 不读取维度 JSON | 避免数据包加载顺序和专用服务器启动阶段问题；启动校验用硬编码 53 列表 |
| D6 | 只注册不生成 | `TerrainType` 是元数据，不产生结构/方块；符合“代码层注册表”的选择 |

## 6. 实施步骤

1. 新增 `TerrainCategory`、`SurfaceKind`、`TerrainType`、`TerrainTypes` 四个文件。
2. 在 `TerrainTypes` 中实现 `SPECIAL_OVERRIDES`、`defaultFor`、`bootstrap`、`get`、`all`。
3. 在 `IsparkTerrain.onInitialize()` 调用 `TerrainTypes.bootstrap()`，加启动日志。
4. 改 `HeightmapChunkGenerator.buildSurface()` 使用 `TerrainTypes`；删除 `path.contains` 判断链。
5. 编译并修复泛型/注册表 API 问题。
6. 按 §7 验证；确认表层输出与基线一致（除明确的默认推导差异外应为 0）。
7. 更新 `docs/DEVELOPMENT.md` §12 和 `docs/OPEN-GAPS.md`，记录注册表 API 和 53 群系粒度。

## 7. 验证

### 7.1 构建与静态检查

```bash
sh gradlew build --no-daemon
python3 tools/smoke.py --skip-expand
python3 tools/check_mixins.py
```

### 7.2 启动校验

```bash
sh gradlew runServer --no-daemon
```

检查日志：

- `TerrainTypes: registered ...` 出现；
- 数量与 `BuiltInRegistries.BIOME` 一致；
- 53 个维度群系全部命中，无 `missing biome` 警告。

### 7.3 行为回归

在改动前对当前世界 `run/world-hm` 采样一组固定列并保存 CSV：

```bash
python3 tools/decode_column.py --world run/world-hm <chunkX> <chunkZ> <lx> <lz>
```

覆盖至少：海洋、河流、沙滩、沙漠、恶地、蘑菇岛、雪原、雪坡、森林、原始针叶林。
改动后用同一坐标重新解码，比较顶层/填充方块 ID；期望**完全一致**。
若某列因 `SurfaceKind` 映射不一致产生差异，修映射而不是接受差异。

### 7.4 洞穴回归

```bash
python3 tools/check_caves.py --world run/world-hm
```

期望仍为 `PASSED`，确认注册表重构未影响洞穴。

## 8. 风险与回滚

| 风险 | 处理 |
|---|---|
| 自定义注册表在 `onInitialize` 阶段被冻结/顺序错误 | 用 `FabricRegistryBuilder.createSimple` 在静态字段创建；若报错，改为纯 `Map<ResourceLocation, TerrainType>` 注册表（保留 `all/get` API，行为不变） |
| 模组群系在 `bootstrap` 之后注册 | `get` 走 `defaultFor` fallback 并缓存，不写冻结注册表 |
| `SurfaceKind` 映射漏掉群系导致材质变化 | 启动校验 53 列表 + 行为回归 CSV；漏项按默认 `GRASS` 处理并补映射 |
| 生成器主类改动引入编译/性能问题 | 只替换 `buildSurface` 的材质选择，不碰高度/洞穴/结构；`build` + 25 区块实测 |
| 旧世界不兼容 | `TerrainType` 不进入 `level.dat`，只影响新生成区块；默认映射与当前行为一致，旧世界边界无额外变化 |

## 9. 交付物

- 新增 4 个 Java 文件（`TerrainCategory`、`SurfaceKind`、`TerrainType`、`TerrainTypes`）。
- `IsparkTerrain` 注册调用与启动日志。
- `HeightmapChunkGenerator.buildSurface()` 注册表化。
- 文档更新：`docs/DEVELOPMENT.md`、`docs/OPEN-GAPS.md`。
- 验证记录：启动日志、固定列 CSV 对比、`check_caves` 结果。
