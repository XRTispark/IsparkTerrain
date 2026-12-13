# 模组设置页：可调节参数 + 持久化配置

## Summary

为 IsparkTerrain 增加一个**客户端设置页**（零新增硬依赖），并把当前只靠 `-D` 系统属性控制的运行时开关迁移到
`config/issparkterrain.json`。设置页可调节 6 项即时生效的参数（云层高度、3 个生成后处理开关、
surface 缓存上限、deep_dark 深度），保存后写入配置文件；有 Mod Menu 时从模组列表进入，
没有 Mod Menu 时用客户端命令 `/issparkterrain config` 打开。

地形生成参数（大陆/山脊/河流/洞穴数值）**不进入本版设置页**：它们在世界创建时由
`dimension/overworld.json` 解码并固化进 `level.dat`，运行时修改会造成新旧区块断层（见 Decisions）。

## Current State Analysis

- 没有配置系统。所有开关都是 `static final` + 系统属性，启动后不可变：
  - [ShellCleaner.java](file:///workspace/src/main/java/com/isspark/terrain/worldgen/ShellCleaner.java#L44-L49)：`ENABLED` / `MAX_SHELL` / `MIN_GAP`
  - [RiverBiomeMarker.java](file:///workspace/src/main/java/com/isspark/terrain/worldgen/RiverBiomeMarker.java#L39-L55)：`ENABLED`
  - [BiomeDepthNormalizer.java](file:///workspace/src/main/java/com/isspark/terrain/worldgen/BiomeDepthNormalizer.java#L35-L40)：`ENABLED` / `TARGET_DEPTH`
  - [PreliminarySurfaceCache.java](file:///workspace/src/main/java/com/isspark/terrain/worldgen/PreliminarySurfaceCache.java#L31)：`MAX_ENTRIES`
  - [CloudHeight.java](file:///workspace/src/client/java/com/isspark/terrain/client/CloudHeight.java#L13-L29)：`HEIGHT` 在类加载时读一次
- 客户端入口 [IsparkTerrainClient.java](file:///workspace/src/client/java/com/isspark/terrain/client/IsparkTerrainClient.java) 只打印一行日志；`fabric.mod.json` 只有 `main` / `client` entrypoint，没有 `modmenu`。
- [build.gradle](file:///workspace/build.gradle#L10-L13) 已配置 `maven.terraformersmc.com` 与 `maven.shedaniel.me` 仓库，但没有 modmenu / cloth 依赖。
- `fabric.mod.json` 的 `suggests` 已声明 `modmenu: "*"`（[fabric.mod.json](file:///workspace/src/main/resources/fabric.mod.json#L38)），`COMPAT.md` 也写着"仅用于配置界面入口，无交互"——本变更就是把它变成真入口。
- 地形参数为不可变 record：[HeightmapSettings.java](file:///workspace/src/main/java/com/isspark/terrain/worldgen/heightmap/HeightmapSettings.java#L22-L57)，
  由 [HeightmapChunkGenerator.java](file:///workspace/src/main/java/com/isspark/terrain/worldgen/heightmap/HeightmapChunkGenerator.java#L65-L91) 在构造时持有。
- 无测试框架（`test NO-SOURCE`），验证依赖 `tools/smoke.py`、`tools/check_mixins.py`、`gradlew build`。

## Decisions

| 决策 | 值 | 理由 |
|---|---|---|
| 可调项 | 云层高度、cleanShells、markRiverBiomes、normalizeDeepDark、surface cache 上限、deep_dark 深度 | 这 6 项都能在**下一次区块生成/下一帧渲染**时读到新值，改动小且无世界损坏风险 |
| 地形参数 | 不放进本版设置页，仅在页脚提示位置（`overworld.json` + 新建世界） | `HeightmapSettings` 已固化进 `level.dat`；在 `HeightmapChunkGenerator` 构造里强行覆盖会让旧世界的新区块用新参数，产生地形断层 |
| UI 实现 | 自绘 `Screen`（原版 `Button` / `CycleButton` / `AbstractSliderButton`） | 项目是双端模组；Cloth Config 是 client-only，放进 `depends` 会让专用服务器因缺依赖拒绝启动，放进 `suggests` 又会在用户未装时 NoClassDefFoundError |
| Mod Menu | `modCompileOnly` 引入 `com.terraformersmc:modmenu:13.0.4`，`fabric.mod.json` 加 `modmenu` entrypoint | 仅编译期需要 API；未安装 Mod Menu 时该 entrypoint 不会被调用，零运行时依赖 |
| 兜底入口 | 客户端命令 `/issparkterrain config`（fabric-command-api-v2，已随 fabric-api 提供） | 不装 Mod Menu 也能进设置页 |
| 配置优先级 | 显式系统属性 > `config/issparkterrain.json` > 内置默认 | CI/回归脚本与现有文档里的 `-D` 开关保持权威，行为不回退 |
| 配置文件位置 | `FabricLoader.getInstance().getConfigDir()/issparkterrain.json` | Fabric 标准位置；专用服务器与客户端各自读取本机文件（文档写明多人服需改服务端） |
| 版本 | `0.7.1` → `0.8.0` | 新增功能，不是修复 |

## Proposed Changes

### 1. 新增 `src/main/java/com/isspark/terrain/config/IsparkConfig.java`

单例 + Gson（Minecraft 自带 `com.google.gson`）。字段用 `volatile`，供生成线程读取。

```java
public final class IsparkConfig {
    private static final String FILE_NAME = "issparkterrain.json";
    private static final Gson GSON = new GsonBuilder().setPrettyPrinting().create();
    private static volatile IsparkConfig instance = new IsparkConfig();

    private volatile float cloudHeight = 1024.0F;      // <= 0 关闭
    private volatile boolean cleanShells = true;
    private volatile boolean markRiverBiomes = true;
    private volatile boolean normalizeDeepDark = true;
    private volatile int surfaceCacheEntries = 1 << 18;
    private volatile int deepDarkDepth = 221;
}
```

行为：

- `load()`：读 `config/issparkterrain.json`；文件不存在时写默认文件；解析失败打 warn 后回落默认（不覆盖损坏文件）。
- `load()` 末尾调用 `applySystemProperties()`：对 `issparkterrain.cloudHeight`、`issparkterrain.cleanShells`、
  `issparkterrain.markRiverBiomes`、`issparkterrain.normalizeDeepDark`、`issparkterrain.surface.cache`、
  `issparkterrain.deepDark.depth` 中**显式存在**的属性覆盖内存值，**不写回文件**。
- `save()`：写入配置文件，失败只打日志。
- setter 统一 clamp：`cloudHeight` 0–1536、`surfaceCacheEntries` 0–524288、`deepDarkDepth` 16–1024。
- JSON 键：`cloud_height`、`clean_shells`、`mark_river_biomes`、`normalize_deep_dark`、
  `surface_cache_entries`、`deep_dark_depth`。
- `resetToDefaults()` 供界面"重置"按钮使用（只改内存，`save()` 才落盘）。

### 2. 改造 5 个现有类读取配置

| 文件 | 改动 |
|---|---|
| [ShellCleaner.java](file:///workspace/src/main/java/com/isspark/terrain/worldgen/ShellCleaner.java#L44-L57) | 删除 `ENABLED` 常量，`enabled()` 返回 `IsparkConfig.get().cleanShells()`；`MAX_SHELL` / `MIN_GAP` 保持系统属性不动 |
| [RiverBiomeMarker.java](file:///workspace/src/main/java/com/isspark/terrain/worldgen/RiverBiomeMarker.java#L39-L55) | 删除 `ENABLED`，`enabled()` 读配置 |
| [BiomeDepthNormalizer.java](file:///workspace/src/main/java/com/isspark/terrain/worldgen/BiomeDepthNormalizer.java#L35-L40) | 删除 `ENABLED` / `TARGET_DEPTH`，`enabled()` 与目标深度改为读配置（`normalize()` 内取一次局部变量，避免循环里反复读） |
| [PreliminarySurfaceCache.java](file:///workspace/src/main/java/com/isspark/terrain/worldgen/PreliminarySurfaceCache.java#L31-L49) | 删除 `MAX_ENTRIES` 常量，`forState()` / `put()` 内改为 `int max = IsparkConfig.get().surfaceCacheEntries();` |
| [CloudHeight.java](file:///workspace/src/client/java/com/isspark/terrain/client/CloudHeight.java#L13-L35) | 删除静态 `HEIGHT` 缓存，`height()` / `enabled()` 直接读配置；保留 `PROPERTY` 常量与 `DEFAULT` 供日志/文档引用 |

`IsparkTerrain.onInitialize()` 第一行（`LOGGER.info("IsparkTerrain initializing...")` 之前）调用
`IsparkConfig.load()`，并追加一行 `LOGGER.info("Config: {} (cloud height {})", file, ...)`。

### 3. 新增 `src/client/java/com/isspark/terrain/client/config/IsparkTerrainConfigScreen.java`

`extends Screen`，构造参数 `Screen parent`：

- 构造时把当前配置**复制到局部字段**，界面只改副本；`onClose()`（Done）时写回单例并 `save()`；
  Cancel 丢弃副本直接返回父界面；Reset 把副本恢复默认值（不立即落盘）。
- 控件（单屏 7 行，无需滚动）：
  1. `Cloud height`：`AbstractSliderButton`，0–1536、步进 16，0 显示 `off`
  2. `Clean floating shells`：`CycleButton.onOff`
  3. `Mark river biomes`：`CycleButton.onOff`
  4. `Normalize deep_dark`：`CycleButton.onOff`
  5. `Surface cache entries`：`CycleButton`，选项 `0 / 65536 / 131072 / 262144 / 524288`
  6. `deep_dark depth`：`AbstractSliderButton`，16–512
  7. 页脚灰色提示：`Terrain shape is baked into overworld.json — new worlds only`
- 底部按钮：`Done` / `Cancel` / `Reset to defaults`。
- 文案用 `Component.translatable`，lang 键写入新建的 `src/main/resources/assets/issparkterrain/lang/en_us.json`
  与 `zh_cn.json`（仓库当前没有 `assets/` 目录，需一并新建）。

### 4. 新增 `src/client/java/com/isspark/terrain/client/config/ModMenuIntegration.java`

```java
public class ModMenuIntegration implements ModMenuApi {
    @Override
    public ConfigScreenFactory<?> getModConfigScreenFactory() {
        return IsparkTerrainConfigScreen::new;
    }
}
```

- 该类**不得**被 `IsparkTerrainClient` 直接引用（否则未装 Mod Menu 时类加载失败），只由 Mod Menu 反射加载。
- `build.gradle` 依赖：`modImplementation "com.terraformersmc:modmenu:13.0.4"`（仓库已存在）。
  用 `modImplementation` 而不是 `modCompileOnly`，确保 split source set 下 client 一定能解析 `ModMenuApi`，
  同时让 `runClient` 开发环境能直接看到入口；它**不会**被打进 jar，也不写入 `depends`，
  所以专用服务器不会因缺 Mod Menu 拒绝启动。

### 5. 客户端命令兜底

[IsparkTerrainClient.java](file:///workspace/src/client/java/com/isspark/terrain/client/IsparkTerrainClient.java)：

```java
ClientCommandRegistrationCallback.EVENT.register((dispatcher, access) ->
        dispatcher.register(ClientCommandManager.literal("issparkterrain")
                .then(ClientCommandManager.literal("config")
                        .executes(ctx -> {
                            Minecraft.getInstance().setScreen(
                                    new IsparkTerrainConfigScreen(null));
                            return 1;
                        }))));
```

保留现有 `Cloud height override` 日志，改为从 `IsparkConfig` 取值打印。

### 6. `src/main/resources/fabric.mod.json`

- `entrypoints` 增加 `"modmenu": ["com.isspark.terrain.client.config.ModMenuIntegration"]`
- `suggests` 保持 `modmenu: "*"`（已是）。

### 7. 文档与版本

- `gradle.properties`：`mod_version=0.8.0`
- [README.md](file:///workspace/README.md#L13)：新增 `## v0.8.0 更新（2026-12）` 段落（设置页、6 项参数、配置优先级、命令入口）。
- [docs/COMPAT.md](file:///workspace/docs/COMPAT.md#L82)：把 `modmenu` 行改为"设置页入口"；新增"配置"小节
  （文件路径、优先级、单人 vs 专用服务器差异、生效时机：新区块/下一帧）。
- [docs/OPEN-GAPS.md](file:///workspace/docs/OPEN-GAPS.md#L44-L53)：设计限制表加一行
  "设置页未实机（无 GPU）；地形参数仍只能改 overworld.json + 新建世界"。

## Implementation Order

1. `IsparkConfig` + `IsparkTerrain` 加载 + 5 个类改为读配置（此步可独立构建验证）。
2. `build.gradle` 加 `modImplementation modmenu`，`fabric.mod.json` 加 entrypoint。
3. `IsparkTerrainConfigScreen` + lang 文件 + `ModMenuIntegration` + 客户端命令。
4. 文档 + 版本号 bump。
5. 全量验证。

## Verification

```bash
sh gradlew build --no-daemon          # 编译（含 client source set）
python3 tools/check_mixins.py          # 10 个 mixin 仍 PASSED
python3 tools/smoke.py --skip-expand   # json/py/结构锚点不变
```

静态核对（无 GPU，无法真开界面）：

```bash
unzip -l build/libs/issparkterrain-0.8.0.jar | grep -E "config/|client/config"
unzip -p build/libs/issparkterrain-0.8.0.jar fabric.mod.json | python3 -m json.tool | grep -A3 modmenu
```

预期：

- 构建成功，jar 内含 `IsparkConfig.class`、`IsparkTerrainConfigScreen.class`、`ModMenuIntegration.class`；
- `fabric.mod.json` 的 `entrypoints.modmenu` 存在；
- 未安装 Mod Menu / 专用服务端加载时不出现新增硬依赖报错（modmenu 只参与编译与开发运行时，不打包、不写 depends）。

## Assumptions & Limitations

- **未实机验证 GUI**：本机无 GPU/显示，设置页的布局与交互只能靠编译与代码审查；已知风险是控件换行/高度，
  默认按 7 行单屏设计留有余量。
- **即时生效 ≠ 回溯**：开关影响此后生成的区块，已生成区块不变；云层高度影响渲染，改完下一帧可见。
- **多人服务器**：世界生成在服务端，客户端设置页只改客户端配置文件；专用服务器需直接编辑服务器端
  `config/issparkterrain.json`（文档写明）。
- **地形参数仍不在 GUI**：这是有意省略（见 Decisions），页脚有提示，不与"参数化"定位冲突。
