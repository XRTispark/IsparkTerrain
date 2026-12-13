# 修复云层高度 + 光影适配（1.21.4）

## Summary

把主世界云层从原版固定 `Y≈192` 抬高到 **1024**（默认地形 p99=967，峰值 1299，多数地形在云下、少数高峰穿云），并补齐 Iris/Oculus 光影的兼容声明与文档。1.21.4 的维度类型**没有** `cloud_height` 字段（该字段 1.21.6 才加入），因此只能通过**客户端 Mixin**修改 `CloudRenderer` 收到的云层高度参数；不新增依赖、不改服务端生成逻辑。

## Current State Analysis

- `src/main/resources/data/minecraft/dimension_type/overworld.json`：`min_y=-512`、`height=2048`、`logical_height=2048`，**没有** `cloud_height`（1.21.4 原版也不支持该字段，写了会被 codec 忽略）。
- 1.21.4 原版云高固定 192：`WorldRenderer` 调用 `CloudRenderer.renderClouds(..., float cloudHeight)` 时传常量；`cloud_height` 作为维度类型字段在 1.21.6（25w15a）才加入。
- 客户端入口 `src/client/java/com/isspark/terrain/client/IsparkTerrainClient.java` 目前为空实现；`src/client/resources/issparkterrain.client.mixins.json` 的 `client` 列表为空。
- `src/main/resources/fabric.mod.json` 的 `suggests` 只有 modmenu / distanthorizons / voxy / physicsmod，没有 iris。
- `docs/COMPAT.md` 有 DH/Voxy/物理模组章节，**没有光影章节**；`README.md` v0.7.0 段落也没有云层说明。
- `tools/check_mixins.py` 只读取 `issparkterrain.mixins.json`（main），不检查 client mixin 配置。

## Decisions

| 决策 | 值 | 理由 |
|---|---|---|
| 云层高度 | **1024** | 高于默认地形 p99=967，低于峰值 1299；`alpine` 等自定义预设可再调 |
| 生效范围 | 仅 `minY=-512 && height=2048` 的维度 | 不动下界/末地云层 |
| 配置方式 | 系统属性 `-Dissparkterrain.cloudHeight=<float>`，默认 1024，`<=0` 关闭 | 与现有 `-Dissparkterrain.cleanShells` 风格一致，不引入配置框架 |
| 光影适配范围 | 数据/客户端 Mixin + `suggests` + COMPAT 文档 | 用户已确认不引入 Iris API 依赖；本机无 GPU，无法实机 |
| 版本号 | 保持 0.7.0，不发布 | 本次未要求 release |

## Proposed Changes

### 1. 新增 `src/client/java/com/isspark/terrain/client/CloudHeight.java`

职责：解析并缓存系统属性，供 Mixin 与客户端初始化日志使用。

```java
public final class CloudHeight {
    public static final String PROPERTY = "issparkterrain.cloudHeight";
    public static final float DEFAULT = 1024.0F;
    private static final float HEIGHT = read();
    public static boolean enabled() { return HEIGHT > 0.0F; }
    public static float height() { return HEIGHT; }
    private static float read() { /* System.getProperty，解析失败回落 DEFAULT */ }
}
```

### 2. 新增 `src/client/java/com/isspark/terrain/client/mixin/CloudHeightMixin.java`

- `@Mixin(CloudRenderer.class)`。
- 目标方法：**public** 的 `renderClouds(int color, CloudRenderMode mode, float cloudHeight, Matrix4f, Matrix4f, Vec3d, float ticks)`。
- `@ModifyVariable(method = "<完整描述符>", at = @At("HEAD"), argsOnly = true, index = 3)`：`this=0, color=1, mode=2, cloudHeight=3`。
- 逻辑：
  1. `!CloudHeight.enabled()` → 返回原值；
  2. `Minecraft.getInstance().level == null` → 原值；
  3. `level.dimensionType().minY() != -512 || height() != 2048` → 原值（保护下界/末地/其他维度）；
  4. 目标值超出 `(level.getMinY(), level.getMaxY())` → 原值；
  5. 否则返回 `CloudHeight.height()`。
- **描述符必须在实现时用 `javap -p -s` 确认**（`CloudRenderer` 有两个 `renderClouds` 重载，只写方法名会歧义）：
  ```bash
  javap -p -s -classpath <loom mapped jar> net.minecraft.client.renderer.CloudRenderer
  ```
  以实际 Mojang 映射为准（类名可能是 `CloudRenderer`，模式枚举名以 javap 为准）。

### 3. 修改 `src/client/resources/issparkterrain.client.mixins.json`

在 `client` 数组加入 `"CloudHeightMixin"`（package 已是 `com.isspark.terrain.client.mixin`，无需改）。

### 4. 修改 `src/client/java/com/isspark/terrain/client/IsparkTerrainClient.java`

`onInitializeClient()` 增加一行启动日志，便于用户确认覆盖是否生效：

```java
LOGGER.info("Cloud height override: {} (property {})",
        CloudHeight.enabled() ? CloudHeight.height() : "off", CloudHeight.PROPERTY);
```

### 5. 修改 `src/main/resources/fabric.mod.json`

`suggests` 增加 `"iris": "*"`（Fabric 端 Iris；Oculus 为 Forge/NeoForge 分支，不声明）。

### 6. 修改 `docs/COMPAT.md`

新增章节「光影 / Iris / Oculus」：

- 1.21.4 原版云高固定 192；本模组用客户端 Mixin 覆盖为 1024，仅主世界；
- `-Dissparkterrain.cloudHeight=1024` 调整，`0` 关闭；
- Iris 1.8.x（1.21.4）支持 `min_y=-512` 扩展高度；旧版可能只渲染 -64..320；
- 阴影距离建议 128–192，体积云/云阴影在高峰附近出现伪影时先降 shadow distance；
- 若 shaderpack 自己绘制云并绕过 `CloudRenderer`，覆盖可能不生效：改用原版云或在包内调云高；
- **未实机验证（无 GPU）**。

同时在「容器尺寸」段落补一句云层高度来源，避免读者误以为 `dimension_type` 可配。

### 7. 修改 `README.md`

在 v0.7.0 段落加一条：

> 主世界云层抬到 Y=1024（客户端 Mixin；`-Dissparkterrain.cloudHeight` 可调），Iris/Oculus 设置见 [docs/COMPAT.md](docs/COMPAT.md)。

### 8. 修改 `docs/OPEN-GAPS.md`

在「2. 设计限制」表加一行：

> 光影 / Iris：云高覆盖只走原版 `CloudRenderer` 路径；shaderpack 自带云可能忽略，未实机（无 GPU）。

### 9. 扩展 `tools/check_mixins.py`

- 增加读取 `src/client/resources/issparkterrain.client.mixins.json`；
- 要求其中声明的类存在于 jar；
- 为 `CloudHeightMixin` 增加 `EXPECTED` 条目，值用构建后 jar 里实际出现的 `method_*` id（实现时先 build 一次，用 `zipgrep`/javap 确认后写入）。
- 输出仍为 `check_mixins: PASSED`。

## Implementation Order

1. 用 `javap` 确认 `CloudRenderer.renderClouds` 的 Mojang 方法名与完整描述符（以及参数槽位）。
2. 新增 `CloudHeight.java` 与 `CloudHeightMixin.java`，注册 client mixin。
3. 更新客户端入口日志、`fabric.mod.json`。
4. 构建，读取 jar 中 `CloudHeightMixin.class` 的 `method_*` id，补 `check_mixins.py` 的 `EXPECTED`。
5. 更新 COMPAT / README / OPEN-GAPS。
6. 运行验证命令。

## Verification

```bash
# 1. 构建（环境无缓存时首次会下载依赖）
sh gradlew build --no-daemon

# 2. client mixin 已声明、类在 jar 内、目标方法已 remap 成 method_*
python3 tools/check_mixins.py

# 3. 数据与工具回归
python3 tools/smoke.py --skip-expand
```

预期：
- `check_mixins: PASSED`，输出包含 `CloudHeightMixin`；
- `smoke: PASSED`；
- jar 内存在 `com/isspark/terrain/client/mixin/CloudHeightMixin.class`；
- 客户端启动日志出现 `Cloud height override: 1024.0`（无 GPU 环境无法启动客户端，此项仅作为实机验证清单，不在 CI 断言）。

## Assumptions & Limitations

- **1.21.4 无 `cloud_height` 维度字段**（1.21.6 才加入），所以不能只改 JSON；这是对先前“改 cloud_height”选项的机制修正，交付目标（1024、无新依赖、文档+元数据）不变。
- 无 GPU/显示环境，客户端渲染无法实机验证；本次以构建、mixin remap 检查、文档为验收证据。
- Iris 若自带云渲染管线，Mixin 不保证覆盖；文档明确给出降级方案（关闭 shader 云/调包内云高）。
- 云层是平面渲染，1024 以下的高峰仍会穿云；这是预期效果，不是 bug。
