# 模组设置页：运行时参数 + 地形参数（新建世界生效）

## Summary

为 IsparkTerrain 增加**客户端设置页**（零新增硬依赖），并把原先只靠 `-D` 系统属性控制的开关迁移到
`config/issparkterrain.json`。

- **运行时组**（6 项，改完下一帧/下一区块生效）：云层高度、cleanShells、markRiverBiomes、
  normalizeDeepDark、surface 缓存上限、deep_dark 深度。
- **地形组**（48 项，**仅新建世界生效**）：`overworld.json` 中 `generator.settings` 的全部数值与布尔参数
  （world / continents / landform / rivers / caves / surface / deep_dark），保存为配置文件的 `terrain` 覆盖段。
- 生效机制：`LevelStorageAccess` 构造时检测 `level.dat` 是否存在；**不存在（新世界）**才把 `terrain`
  覆盖合并进 `HeightmapSettings`，旧世界永远走 `level.dat` 里的原值，不会产生区块断层。
- 入口：Mod Menu（仅开发期依赖，不打包、不写 depends）+ 客户端命令 `/issparkterrain config`。

## Current State Analysis

- 无配置系统，开关均为 `static final` + 系统属性：
  [ShellCleaner.java](file:///workspace/src/main/java/com/isspark/terrain/worldgen/ShellCleaner.java#L44-L57)、
  [RiverBiomeMarker.java](file:///workspace/src/main/java/com/isspark/terrain/worldgen/RiverBiomeMarker.java#L39-L55)、
  [BiomeDepthNormalizer.java](file:///workspace/src/main/java/com/isspark/terrain/worldgen/BiomeDepthNormalizer.java#L35-L40)、
  [PreliminarySurfaceCache.java](file:///workspace/src/main/java/com/isspark/terrain/worldgen/PreliminarySurfaceCache.java#L31)、
  [CloudHeight.java](file:///workspace/src/client/java/com/isspark/terrain/client/CloudHeight.java#L13-L29)。
- 地形参数是不可变 record [HeightmapSettings.java](file:///workspace/src/main/java/com/isspark/terrain/worldgen/heightmap/HeightmapSettings.java#L22-L280)，由
  [HeightmapChunkGenerator.java](file:///workspace/src/main/java/com/isspark/terrain/worldgen/heightmap/HeightmapChunkGenerator.java#L65-L91) 构造时持有；
  `overworld.json` 的 `generator.settings` 包含 `min_y/height/sea_level/lava_level/bedrock_thickness/deepslate_y`
  与 6 个分组，共约 52 个字段（`surface.blocks` 不计入）。
- `LevelStorageSource.LevelStorageAccess` 的包私有构造 `(LevelStorageSource, String, Path)` 在
  `WorldLoader` 解码 generator **之前**执行，且提供 `getLevelPath(LevelResource.LEVEL_DATA_FILE)`，
  可用来判断"世界是否已存在"。
- 客户端只有 [IsparkTerrainClient.java](file:///workspace/src/client/java/com/isspark/terrain/client/IsparkTerrainClient.java)；
  `fabric.mod.json` 无 `modmenu` entrypoint；`suggests` 已含 `modmenu: "*"`。
- `build.gradle` 已有 terraformersmc 仓库；Mod Menu 1.21.4 对应 `13.0.4`。

## Decisions

| 决策 | 值 | 理由 |
|---|---|---|
| 运行时项 | 6 项，见 Summary | 下一次区块生成/下一帧渲染即可读到新值，无世界损坏风险 |
| 地形项生效时机 | **仅新建世界** | `HeightmapSettings` 会随 generator 序列化进 `level.dat`；对旧世界注入会造成已生成/新生成区块断层 |
| 新世界判定 | `LevelStorageAccess` 构造时 `Files.exists(getLevelPath(LEVEL_DATA_FILE))`，默认 `existingWorld=true` | 该构造早于 generator 解码，且旧世界必然有 `level.dat`；默认 true 保证"不确定时不覆盖" |
| 覆盖存储 | 配置文件 `terrain` 段，存**与基线不同的键**（JSON 子集） | 不需要镜像 50 个 Java 字段；`overworld.json` 升级后未改项自动跟随新默认值 |
| 合并方式 | `HeightmapSettings.CODEC` 编码 → 深度合并 JSON → 解码；失败回落原 settings 并记 warn | 复用现有 codec，无需手写 merge |
| UI 实现 | 自绘 `Screen`：顶部 2 行 tab（Runtime/World/Continents/Landform/Rivers/Caves/Surface/DeepDark），中间 scissor 裁剪的自绘滚动区，底部 Done/Cancel/Reset | Cloth Config 是 client-only，放进 `depends` 会让专用服务器拒绝启动；自绘可零依赖 |
| Mod Menu | `modImplementation "com.terraformersmc:modmenu:13.0.4"`，`fabric.mod.json` 加 `modmenu` entrypoint | 只参与编译/开发运行时，不打包、不写 depends；未安装时 entrypoint 不被调用 |
| 兜底入口 | 客户端命令 `/issparkterrain config` | 不装 Mod Menu 也能进 |
| 配置优先级 | 显式系统属性 > 配置文件 > 内置默认 | 现有 `-D` 文档与 CI 脚本行为不变 |
| 版本 | `0.7.1` → `0.8.0` | 新增功能 |

## Proposed Changes

### 1. 新增 `src/main/java/com/isspark/terrain/config/IsparkConfig.java`

- 单例、`volatile` 字段、Gson 读写 `config/issparkterrain.json`：
  `cloud_height`(float, 0–1536, 0=off)、`clean_shells`、`mark_river_biomes`、`normalize_deep_dark`、
  `surface_cache_entries`(0–524288)、`deep_dark_depth`(16–1024)、`terrain`(JsonObject)。
- `load()`：文件缺失时写默认文件；解析失败记 warn 并用默认；随后 `applySystemProperties()`，
  对 6 个属性中**显式存在**者覆盖内存值且**不写回文件**。
- `save()`：失败只记日志。
- 基线：`classpath:/data/minecraft/dimension/overworld.json` 的 `generator.settings`，解析为 JsonObject 缓存。
- `terrainValue(path)` / `terrainCopy()` / `setTerrain(JsonObject)`（保存时只保留与基线不同的键，深拷贝）。
- `applyTerrainOverrides(HeightmapSettings)`：`terrain` 为空直接返回原值；否则编码→深合并→解码，
  `DataResult` 失败时 warn + 返回原值。
- `setExistingWorld(boolean)` / `existingWorld()`：由 Mixin 写入，默认 `true`。
- `resetToDefaults()` 供界面 Reset。

### 2. 改造现有类读配置

| 文件 | 改动 |
|---|---|
| [ShellCleaner.java](file:///workspace/src/main/java/com/isspark/terrain/worldgen/ShellCleaner.java#L44-L57) | 删 `ENABLED`，`enabled()` 读配置；`MAX_SHELL`/`MIN_GAP` 保持系统属性 |
| [RiverBiomeMarker.java](file:///workspace/src/main/java/com/isspark/terrain/worldgen/RiverBiomeMarker.java#L39-L55) | 删 `ENABLED`，`enabled()` 读配置 |
| [BiomeDepthNormalizer.java](file:///workspace/src/main/java/com/isspark/terrain/worldgen/BiomeDepthNormalizer.java#L35-L40) | 删 `ENABLED`/`TARGET_DEPTH`，`normalize()` 开头取一次局部值 |
| [PreliminarySurfaceCache.java](file:///workspace/src/main/java/com/isspark/terrain/worldgen/PreliminarySurfaceCache.java#L31-L49) | 删 `MAX_ENTRIES`，`forState()`/`put()` 内读配置 |
| [CloudHeight.java](file:///workspace/src/client/java/com/isspark/terrain/client/CloudHeight.java#L13-L35) | 删静态 `HEIGHT`，`height()`/`enabled()` 读配置；保留 `PROPERTY`/`DEFAULT` 常量 |

`IsparkTerrain.onInitialize()` 首行调用 `IsparkConfig.load()` 并打印配置文件路径与当前值。

### 3. 新世界判定 + 地形覆盖接入

- 新增 `src/main/java/com/isspark/terrain/mixin/LevelStorageAccessMixin.java`：
  `@Mixin(LevelStorageSource.LevelStorageAccess.class)`，`@Inject(method = "<init>", at = @At("TAIL"))`，
  `@Shadow public abstract Path getLevelPath(LevelResource)`，调用
  `IsparkConfig.setExistingWorld(Files.exists(getLevelPath(LevelResource.LEVEL_DATA_FILE)))`。
  注册进 `issparkterrain.mixins.json` 的 `mixins` 数组。
- [HeightmapChunkGenerator.java](file:///workspace/src/main/java/com/isspark/terrain/worldgen/heightmap/HeightmapChunkGenerator.java#L84-L87) 构造器：
  `this.settings = IsparkConfig.get().existingWorld() ? settings : IsparkConfig.get().applyTerrainOverrides(settings);`
  并在覆盖生效时 `LOGGER.info("Applying terrain overrides to new world: {} key(s)", ...)`。

### 4. 新增客户端设置页（`src/client/java/com/isspark/terrain/client/config/`）

- `TerrainParam.java`：参数描述 record + 静态表 `ALL`（54 项：6 runtime + 48 terrain），字段
  `group`、`jsonPath`（`continents.land_height`）、`labelKey`、`min`、`max`、`step`、`kind`
  （DOUBLE/INT/BOOL）；区间取 `HeightmapSettings` codec 的允许范围，`min_y`/`height` **不提供**（容器固定）。
- `ConfigSlider.java`：`AbstractSliderButton` 子类，按 step 量化、按 kind 格式化文本。
- `IsparkTerrainConfigScreen.java`：
  - 顶部 2 行、每行 4 个 tab 按钮切换分组（Runtime / World / Continents / Landform / Rivers / Caves / Surface / DeepDark）；
  - 中间自绘滚动区（`enableScissor` + `scrollOffset` + `mouseScrolled`），每行 22px：label + 滑条/开关；
  - 地形组顶部一条灰色提示 `Terrain changes apply to NEW worlds only`；
  - 底部 Done（写回并 `save()`）/ Cancel / Reset；
  - 编辑期间只改局部副本（runtime 标量 + `JsonObject terrainCopy`），Cancel 不落盘。
- `ModMenuIntegration.java`：`implements ModMenuApi`，返回 `IsparkTerrainConfigScreen::new`；
  **不得**被 `IsparkTerrainClient` 直接引用。
- `IsparkTerrainClient`：注册 `ClientCommandRegistrationCallback` 的 `/issparkterrain config`，
  保留云层日志（改读配置）。

### 5. 依赖与元数据

- `build.gradle`：`modImplementation "com.terraformersmc:modmenu:13.0.4"`。
- `fabric.mod.json`：`entrypoints` 增加 `"modmenu": ["com.isspark.terrain.client.config.ModMenuIntegration"]`；
  `suggests` 保持 `modmenu: "*"`。
- 新建 `src/main/resources/assets/issparkterrain/lang/en_us.json` 与 `zh_cn.json`（设置页文案）。

### 6. 文档与版本

- `gradle.properties`：`mod_version=0.8.0`。
- README 新增 `## v0.8.0 更新`（设置页、两组参数、生效边界、入口、配置优先级）。
- `docs/COMPAT.md`：`modmenu` 行改为设置页入口；新增"配置"小节（文件路径、优先级、单人 vs 专用服务器、
  地形参数仅新建世界）。
- `docs/OPEN-GAPS.md`：设计限制表加"设置页未实机（无 GPU）"。

## Implementation Order

1. `IsparkConfig` + `IsparkTerrain` 加载 + 5 个类改读配置 → 构建。
2. `LevelStorageAccessMixin` + mixins.json + `HeightmapChunkGenerator` 覆盖接入 → 构建 + `check_mixins`。
3. `TerrainParam` / `ConfigSlider` / `IsparkTerrainConfigScreen` / lang。
4. `build.gradle` + `fabric.mod.json` + `ModMenuIntegration` + 客户端命令。
5. 文档 + 版本 bump。
6. 全量验证。

## Verification

```bash
sh gradlew build --no-daemon
python3 tools/check_mixins.py          # 11 个 mixin（含新增 LevelStorageAccessMixin）
python3 tools/smoke.py --skip-expand
```

静态核对：

```bash
unzip -l build/libs/issparkterrain-0.8.0.jar | grep -E "config/|LevelStorageAccessMixin|lang/"
unzip -p build/libs/issparkterrain-0.8.0.jar fabric.mod.json | python3 -m json.tool | grep -A3 modmenu
python3 -c "import json;d=json.load(open('src/main/resources/data/minecraft/dimension/overworld.json'));print(len(d['generator']['settings']))"
```

## Assumptions & Limitations

- **GUI 未实机**（无 GPU/显示）：布局按 320×240 逻辑分辨率设计，滚动区保证任意参数数量可访问；
  已知风险是控件命中区域，代码按坐标裁剪。
- 地形覆盖只在**新建世界**时应用；已存在世界（有 `level.dat`）永不覆盖。
- 专用服务器：世界生成在服务端，需直接编辑服务器端 `config/issparkterrain.json`；客户端设置页只影响本机存档
  （单人集成服务器同 JVM、同 config 目录，故生效）。
- `min_y` / `height` 不暴露：容器尺寸与结构锚定、云层判断强耦合。
- 覆盖合并失败（例如同时把 `sea_level` 调到容器外）时保留原 settings 并记 warn，不会崩服。
