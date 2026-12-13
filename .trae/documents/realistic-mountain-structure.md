# 现实山峰结构实施计划

## 1. 概要

在现有 `issparkterrain:heightmap` 生成器上实现“尽可能接近现实”的山峰结构，覆盖用户确认的四个特征：

1. **连续山脊线 / 分水岭**：域扭曲 + 山带掩码 + ridged multifractal，把孤立山头变成成链山脉、支脉与垭口。
2. **陡崖与山麓过渡**：山体核心陡、山麓宽缓；`foothill` 噪声补宽山脚，`ridge_sharpness` 控制峰形。
3. **岩层与雪线 / 林线**：高山按海拔分带（林线以上无树、岩线以上裸岩、雪线以上积雪），陡坡露岩并用水平岩层条带表现层理。
4. **沟谷侵蚀**：在山带内用 ridged 噪声零等值线切出放射状/树枝状冲沟。

架构按用户选择升级为**全高度体积密度**：每区块构建 `5 × (height/8+1) × 5` 的 3D 密度网格，逐格三线性插值判定实心/空气；密度场在山体表面附近允许符号反转，因此可生成悬崖凸檐、凹壁、岩架和拱状空洞。旧存档通过“新字段缺省 = 关闭”保持逐格兼容。

新世界默认启用（直接升级 `overworld.json` 默认参数）；旧世界不重新生成、不改变地形。

## 2. 现状分析

### 2.1 当前管线

`src/main/java/com/isspark/terrain/worldgen/heightmap/HeightmapChunkGenerator.java`：

- `computeColumn`（L143-194）：2D continent → land → base → hills → ridged mountain → river carve，得到 `height`。
- `fillFromNoise` / `generate`（L211-282）：按列从 `minY` 填到 `max(surface, waterLevel)`，实心/水/岩浆；洞穴由 `buildCaveGrid` + `isCave` 单独挖空。
- `buildSurface`（L523-636）：从 2D `height` 向下找第一个实心，铺 top/filler。
- `getBaseHeight` / `getBaseColumn`（L813-860）：直接返回 2D 高度/石柱。
- `Noises`（L877-909）：13 个种子独立的 `NoiseField`。

`HeightmapSettings.java`：`Landform`（L83-107）、`Surface`（L175-196）、`Surface.Blocks`（L198-258）、`DeepDark`（L261-271）。

`data/minecraft/dimension/overworld.json`：`landform`（L24-33）、`surface`（L55-78）。

设置页：`src/client/java/com/isspark/terrain/client/config/TerrainParam.java`（L63-121 参数表）、`IsparkTerrainConfigScreen.java`（L77 `listTop` 固定按 2 行 tab 计算；L88-102 建 tab；L372-380 短名）。

离线验证：`tools/heightmap_probe.py` 按 `ColumnInfo` 采样并输出 `height`（L54-63、L131-143）。

### 2.2 约束

- 世界容器 `min_y=-512`、`height=2048`、海平面 165；任何新密度都必须在 `[minY+16, minY+height-16]` 内并保留顶部 headroom。
- `level.dat` 会序列化 `HeightmapSettings`；**旧存档缺少新字段时必须走旧算法**，否则会在旧/新区块交界出现接缝。
- 无 GPU / 无法实机看地形；验收以离线探针分布、构建、smoke、静态 mixin 检查为主。
- 区块生成性能基线约 0.80 s/区块；体积密度只能用粗网格 + 三线性插值，不能逐格跑多层噪声。

## 3. 设计决策

| 编号 | 决策 | 理由 |
|---|---|---|
| D1 | 新增 `landform.mountains`、`landform.volumetric`、`surface.alpine` 三个嵌套参数组，所有 `enabled` 在代码默认中为 `false`；打包的 `overworld.json` 显式设 `true` | 新世界默认生效；旧存档缺字段 → `false` → 旧路径逐格不变 |
| D2 | 山峰高度算法和体积密度都只在 `enabled=true` 时启用；`computeColumn`、`fillFromNoise`、`buildSurface`、`getBaseHeight`、`getBaseColumn` 都保留原分支 | 满足旧世界零差异，降低回归风险 |
| D3 | 体积密度使用区块对齐的 `5 × (height/8+1) × 5` 网格（X/Z 步长 4，Y 步长 8），逐格三线性插值；`getBaseHeight`/`getBaseColumn` 用同一套角点采样与插值顺序 | 与现有 `isCave` 网格同构，性能可控；高度图与实际方块一致 |
| D4 | 密度噪声带垂直包络 `shape = 1 - smoothstep(0.7A, 1.8A, |base|)`，只允许表面上下约 `±1.8A` 内符号反转 | 可做凸檐/拱洞，但不产生高空洞穴式浮空岛；A 默认 28 → 最大约 50 格起伏 |
| D5 | 林线通过 `applyAlpineBiomes` 在 `fillFromNoise` 末尾把 `y >= tree_line` 的群系 stamp 成 `stony_peaks` / `jagged_peaks`，不新增 Feature Mixin | 利用原版高山群系没有树特征的事实；实现简单、无需侵入 Feature 管线 |
| D6 | 岩层只用现有方块 + 新增 `minecraft:andesite`、`minecraft:granite` 两个可配置 id，按 `y + 2D 噪声 wobble` 分带 | 不改注册表、可在 JSON 替换；陡坡层理明显 |
| D7 | 新增设置页 tab `Mountains`，并修正 `listTop` 为动态 tab 行数（3 行） | 23 个新参数不再挤进 `Landform`；tab 数从 8 变 9 |
| D8 | 不新增 mixin；所有改动在生成器、参数、GUI、工具、文档内 | `check_mixins.py` 与启动风险不变 |

## 4. 参数与默认值

### 4.1 `landform.mountains`（山脊/山麓/冲沟）

| 字段 | 打包默认 | 代码缺省 | 说明 |
|---|---:|---:|---|
| `enabled` | true | false | 是否启用新山脊算法 |
| `warp_scale` | 0.0009 | 0.0009 | 山脊域扭曲频率 |
| `warp_amount` | 140.0 | 140.0 | 域扭曲幅度（格） |
| `range_scale` | 0.0007 | 0.0007 | 山带（线性山脉）频率 |
| `range_start` | -0.15 | -0.15 | 山带掩码起点 |
| `range_full` | 0.30 | 0.30 | 山带掩码满值 |
| `foothill_scale` | 0.0030 | 0.0030 | 山麓噪声频率 |
| `foothill_amplitude` | 120.0 | 120.0 | 山麓最大抬升（格） |
| `gully_scale` | 0.0045 | 0.0045 | 冲沟噪声频率 |
| `gully_depth` | 22.0 | 22.0 | 冲沟最大下切（格） |

### 4.2 `landform.volumetric`（全高度体积密度）

| 字段 | 打包默认 | 代码缺省 | 说明 |
|---|---:|---:|---|
| `enabled` | true | false | 是否启用体积密度与悬垂 |
| `scale` | 0.0045 | 0.0045 | 3D 噪声水平频率 |
| `vertical_scale` | 0.0090 | 0.0090 | 3D 噪声垂直频率 |
| `amplitude` | 28.0 | 28.0 | 表面附近最大密度位移（格） |
| `octaves` | 3 | 3 | fBm 层数（1-6） |
| `mountain_start` | 0.08 | 0.08 | 山体掩码低于该值不生成悬垂 |
| `slope_start` | 2.0 | 2.0 | 2D 坡度低于该值不生成悬垂（格/格） |
| `slope_full` | 8.0 | 8.0 | 坡度达到该值满强度 |

### 4.3 `surface.alpine`（林线/岩线/层理）

| 字段 | 打包默认 | 代码缺省 | 说明 |
|---|---:|---:|---|
| `enabled` | true | false | 是否启用高山表层与群系 stamp |
| `tree_line` | 500 | 500 | 高于该 Y 不再有树，群系 stamp 为高山 |
| `rock_line` | 590 | 590 | 高于该 Y 铺裸岩/层理 |
| `strata_scale` | 0.004 | 0.004 | 层理水平扰动频率 |
| `strata_thickness` | 6 | 6 | 层理厚度（格，1-32） |

现有 `surface.snow_line=620` 继续使用；判定顺序：`snow_line` > `rock_line` > `tree_line`。

`surface.blocks` 新增：

```json
"andesite": "minecraft:andesite",
"granite": "minecraft:granite"
```

## 5. 逐文件改动

### 5.1 `src/main/java/com/isspark/terrain/worldgen/heightmap/HeightmapSettings.java`

1. `Landform` 增加两个组件：
   ```java
   Mountains mountains,
   Volumetric volumetric
   ```
   放在 `erosionScale` 之后；`Landform.DEFAULT` 增加 `Mountains.DEFAULT, Volumetric.DEFAULT`；`Landform.CODEC` 增加两个 `optionalFieldOf("mountains", Mountains.DEFAULT)` / `optionalFieldOf("volumetric", Volumetric.DEFAULT)`。
2. 新增 `record Mountains(boolean enabled, double warpScale, double warpAmount, double rangeScale,
   double rangeStart, double rangeFull, double foothillScale, double foothillAmplitude,
   double gullyScale, double gullyDepth)`；`DEFAULT = (false, 0.0009, 140, 0.0007, -0.15, 0.30, 0.003, 120, 0.0045, 22)`。
   `CODEC` 全部 `optionalFieldOf`，字段名用下划线（`warp_scale` 等）。
3. 新增 `record Volumetric(boolean enabled, double scale, double verticalScale, double amplitude,
   int octaves, double mountainStart, double slopeStart, double slopeFull)`；`DEFAULT = (false, 0.0045, 0.009, 28, 3, 0.08, 2.0, 8.0)`。
   `octaves` 用 `Codec.intRange(1, 6)`。
4. `Surface` 增加 `Alpine alpine`（放在 `blocks` 之前或之后均可，必须与 codec group/`DEFAULT` 顺序一致）；新增 `record Alpine(boolean enabled, int treeLine, int rockLine,
   double strataScale, int strataThickness)`，`DEFAULT = (false, 500, 590, 0.004, 6)`；`strataThickness` 用 `Codec.intRange(1, 32)`。
5. `Surface.Blocks` 增加 `ResourceLocation andesite, granite`，`DEFAULT` 用 `id("andesite")` / `id("granite")`；`CODEC` 末尾追加两个 `optionalFieldOf`。

**兼容性关键**：所有新 `enabled` 的代码缺省必须是 `false`，否则旧 `level.dat` 反序列化后会得到新地形。

### 5.2 `src/main/java/com/isspark/terrain/worldgen/heightmap/HeightmapChunkGenerator.java`

#### 5.2.1 噪声与列模型

1. `Noises` 末尾追加（**不要改变已有 13 个字段及种子顺序**）：
   - `mountainWarp`、`range`、`foothill`、`density`、`strata`
   - 在 `noises()` 的构造器中追加 5 个新的 `NoiseField(seed + 常量)`。
2. `ColumnInfo` 增加 `double mountainMask`（放在 `temperature` 之后）；`computeColumn` 返回时带上该值。
3. `computeColumn` 中把现有 L157-163 的 ridge/mountain 计算改为分支：

   ```java
   double mountainMask;
   double mountain;
   if (l.mountains().enabled()) {
       Mountains m = l.mountains();
       double wx = x + n.mountainWarp.fbm2(x * m.warpScale(), z * m.warpScale(), 2, 0.5, 2.0)
               * m.warpAmount();
       double wz = z + n.mountainWarp.fbm2(x * m.warpScale() + 137.0,
               z * m.warpScale() + 271.0, 2, 0.5, 2.0) * m.warpAmount();
       double ridge = n.mountain.ridged2(wx * l.scale(), wz * l.scale(),
               l.octaves(), l.persistence(), 2.0);
       double belt = smoothstep(m.rangeStart(), m.rangeFull(),
               n.range.fbm2(x * m.rangeScale(), z * m.rangeScale(), 3, 0.5, 2.0));
       mountainMask = smoothstep(l.mountainStart(), l.mountainFull(), continent)
               * (0.35 + 0.65 * erosion) * land * belt;
       double core = Math.pow(Math.max(0.0, ridge), l.ridgeSharpness()) * l.amplitude();
       double foothill = (0.5 + 0.5 * n.foothill.fbm2(x * m.foothillScale(),
               z * m.foothillScale(), 3, 0.5, 2.0))
               * m.foothillAmplitude() * (1.0 - ridge);
       double gully = Math.pow(1.0 - n.mountain.ridged2(wx * m.gullyScale(),
               wz * m.gullyScale(), 3, 0.5, 2.0), 3.0) * m.gullyDepth() * mountainMask;
       mountain = (core + foothill) * mountainMask - gully;
   } else {
       // 保留现有 L157-162 的逐行实现，结果必须与旧版逐位一致
       double ridge = n.mountain.ridged2(x * l.scale(), z * l.scale(),
               l.octaves(), l.persistence(), 2.0);
       mountainMask = smoothstep(l.mountainStart(), l.mountainFull(), continent)
               * (0.35 + 0.65 * erosion) * land;
       mountain = Math.pow(Math.max(0.0, ridge), l.ridgeSharpness())
               * l.amplitude() * mountainMask;
   }
   double uncarved = base + hills + mountain;
   ```

   注意：旧分支的运算顺序、`Math.pow` 参数、`mountainMask` 表达式保持不变；`gully` 只在新分支参与。

#### 5.2.2 体积密度

新增私有方法：

```java
private double densitySample(int x, int y, int z, ColumnInfo info, double slope) {
    double base = info.height() - y;
    Volumetric v = settings.landform().volumetric();
    if (!v.enabled()) return base;
    double mask = smoothstep(v.mountainStart(), v.mountainStart() + 0.25,
                    info.mountainMask())
            * smoothstep(v.slopeStart(), v.slopeFull(), slope);
    if (mask <= 0.0) return base;
    double shape = 1.0 - smoothstep(v.amplitude() * 0.7, v.amplitude() * 1.8,
            Math.abs(base));
    if (shape <= 0.0) return base;
    double n = noises().density.fbm3(x * v.scale(), y * v.verticalScale(),
            z * v.scale(), v.octaves(), 0.5, 2.0);
    return base + v.amplitude() * n * shape * mask;
}
```

- `slope(x,z)` 继续使用 L638-643 的 2D 最大邻差。
- 新增 `maxDensityReach()`：`(int) Math.ceil(amplitude * 1.8) + 2`；`volumetric.enabled=false` 时返回 0。
- 新增三线性插值 helper，**fill 和列采样共用同一角点顺序**（建议参数顺序：`c000,c100,c001,c101,c010,c110,c011,c111,tx,ty,tz`）。

#### 5.2.3 体积填充

把现有 `generate` 拆成 `generateClassic`（原样移动 L221-282）和 `generateVolumetric`；`generate` 只做分支：

```java
private void generate(ChunkAccess chunk) {
    if (!settings.landform().volumetric().enabled()) {
        generateClassic(chunk);
        return;
    }
    generateVolumetric(chunk);
}
```

`generateVolumetric` 要点：

1. `int ySamples = settings.height() / 8 + 1;`
2. 构建 `5 × ySamples × 5` 密度网格：
   - 对 25 个角点 `(baseX+ix*4, baseZ+iz*4)` 预计算 `ColumnInfo`、`slope`、`densitySample` 用的 mask（避免每个 y 重复算）。
   - 对每个 `iy` 调 `densitySample`，写入 `grid[(ix*ySamples+iy)*5+iz]`。
3. 洞穴网格仍用 `buildCaveGrid`（行为不变）。
4. 每列：
   - `int surface = (int) Math.floor(info.height());`
   - `int reach = maxDensityReach();`
   - `int top = Math.min(settings.minY()+settings.height()-1,
         Math.max(surface + reach, waterLevel(info)));`
   - `top = Math.max(top, settings.lavaLevel());`
   - `for y = minY..top`：
     - `boolean solid = sampleDensityGrid(grid, ySamples, lx, y, lz) > 0;`
     - `boolean cave = caveGrid != null && y > bedrockTop && y <= surface
             && isCave(caveGrid, ySamples, lx, y, lz, surface);`
     - `solid && !cave` → 现有基岩/深板岩/石头规则（原 L249-258 顺序）。
     - `y <= lavaLevel` → lava。
     - `y > surface && y <= waterLevel` → water（只灌地表水；旧世界 `legacy_flooded` 行为不变）。
     - `y < surface && y <= waterLevel && legacyFlooded` → water。
     - `aquifers && y < surface && y <= waterLevel && aquiferAt(...)` → water。
   - 其余留空。
5. 末尾仍调用 `applyCaveBiomes(chunk);` → **新增** `applyAlpineBiomes(chunk);` → `applyDeepDark(chunk);`。

#### 5.2.4 高度图 / LOD 列

1. 新增 `TopCache`：`ConcurrentHashMap<Long,Integer> topCache`，在 `createState` 中与 `columnCache` 一起 `clear()`；大小超过 `MAX_CACHED_COLUMNS` 时清空。
2. 新增 `public int topHeight(int x, int z)`：
   - 体积密度关闭 → 直接 `surfaceHeight(x,z)`（旧行为）。
   - 命中缓存返回。
   - 用 `DensityColumn` 采样器（见下）从 `surface + reach` 向下扫到 `surface - reach`，第一个 `sample > 0` 的 Y 即顶面；找不到时回退 `surface`。
   - 写入缓存。
3. `DensityColumn` 私有静态/内部类：
   - 构造时记录 `x,z` 所在区块的 `baseX = x & ~15`、`baseZ = z & ~15`，预计算 4 个水平角点的 `ColumnInfo`、`slope`。
   - 维护两个 8 格 Y 层的 4 个角点密度值；`sample(y)` 按 `fy=(y-minY)/8.0`、`tx=(x-baseX)/4.0`、`tz=(z-baseZ)/4.0` 做与 `sampleDensityGrid` **完全相同**的三线性插值。
   - 这样 `topHeight` 与 `fillFromNoise` 得到逐格一致的结果，且每列只需每 8 格算 4 个角点。
4. `getBaseHeight`（L813-826）：
   - 关闭体积密度 → 保留原实现。
   - 开启 → `int top = topHeight(x,z); int water = waterLevel(info);` 按现有 `includeWater` 逻辑返回 `max(top, water)+1`，仍受 `level.getMaxY()` 限制。
5. `getBaseColumn`（L828-860）：
   - 关闭 → 保留原实现。
   - 开启 → 用 `DensityColumn` 逐 Y 采样：`solid` → 基岩/深板岩/石头；否则 `y <= lavaLevel` → lava；`y > surface && y <= waterLevel` → water；其余 air。保持 `NoiseColumn(minY, column)` 结构。

#### 5.2.5 表层（体积路径）

新增 `buildSurfaceVolumetric`，由 `buildSurface` 顶部按 `volumetric().enabled()` 分支调用；经典路径原样保留。

`buildSurfaceVolumetric` 要点：

1. 读取 `andesite`、`granite` 的 `BlockState`。
2. 每列：
   - `int top = topHeight(x,z);`
   - `int surface = (int) Math.floor(info.height());`
   - `int bottom = Math.max(minY + bedrockThickness, surface - reach - 8);`
   - 从 `top` 向下扫到 `bottom`：
     - 当前格非空气且非流体；上一格（`y+1`）是空气或流体 → 这是一个暴露顶面。
     - 按 `topDepth + fillerDepth` 向下涂 top/filler；遇到空气/流体停止；涂完把循环 Y 下移 `depth-1`。
   - 这样主地形、悬垂凸檐、岩架都得到表层；拱洞/凸檐的**底面**保持石头，符合裸岩崖壁。
3. 材质选择：
   - 先按现有 `TerrainType.surface()` 得到 `kind`。
   - `boolean alpine = alpine().enabled() && info.mountainMask() >= 0.05;`
   - `alpine && y >= snowLine` → `SNOW`；
   - `alpine && y >= rockLine` → `STONE`；
   - `alpine && y >= treeLine` 且 `kind == GRASS` → 保持 `GRASS`（高山草甸，树已由群系 stamp 抑制）。
   - 原有 `slope > slope_stone` 露石逻辑保留（非 alpine 区）。
4. `STONE` 且 `alpine && y >= treeLine` 时，`top`/`filler` 用 `strataBlock(x,z,y)`：

   ```java
   double wobble = noises().strata.noise2(x * a.strataScale(), z * a.strataScale())
           * a.strataThickness() * 2.0;
   int band = Math.floorDiv((int) Math.floor(y + wobble), a.strataThickness());
   return switch (Math.floorMod(band, 3)) {
       case 0 -> stone;
       case 1 -> andesite;
       default -> granite;
   };
   ```

5. `SNOW` 且 `alpine && y >= treeLine` 时 `filler = stone`，避免雪下出现泥土。
6. `GRAVEL`/`SAND`/`RED_SAND` 等原有分支不变。

#### 5.2.6 林线群系 stamp

新增 `applyAlpineBiomes(ChunkAccess chunk)`，实现方式复制 `applyDeepDark` 的 biome 快照 + `fillBiomesFromNoise` 结构：

```java
Alpine a = settings.surface().alpine();
if (!a.enabled()) return;
Holder<Biome> stony = findBiome("stony_peaks");
Holder<Biome> jagged = findBiome("jagged_peaks");
if (stony == null && jagged == null) return;
// 快照原始 biome...
// 每个 biome cell:
//   y = qy*4+2
//   if (y < a.treeLine()) 保持原样
//   ColumnInfo info = columnInfo(x,z);
//   if (info.mountainMask() < 0.05) 保持原样
//   if (y >= settings.surface().snowLine()) 用 jagged（缺省回退 stony）
//   否则用 stony（缺省回退 jagged）
```

- 调用顺序：`applyCaveBiomes` 之后、`applyDeepDark` 之前。
- 不改变 `TerrainTypes` 注册表；`stony_peaks` 仍是 GRASS，但表层 pass 在 `rockLine` 以上强制石头。

#### 5.2.7 调试信息

`addDebugScreenInfo` 增加 `mount=`、`top=`、`vol=`（`topHeight` 与 `volumetric.enabled()`），便于实机排查。

### 5.3 `src/main/resources/data/minecraft/dimension/overworld.json`

在 `landform` 末尾加入：

```json
"mountains": {
  "enabled": true,
  "warp_scale": 0.0009,
  "warp_amount": 140.0,
  "range_scale": 0.0007,
  "range_start": -0.15,
  "range_full": 0.30,
  "foothill_scale": 0.003,
  "foothill_amplitude": 120.0,
  "gully_scale": 0.0045,
  "gully_depth": 22.0
},
"volumetric": {
  "enabled": true,
  "scale": 0.0045,
  "vertical_scale": 0.009,
  "amplitude": 28.0,
  "octaves": 3,
  "mountain_start": 0.08,
  "slope_start": 2.0,
  "slope_full": 8.0
}
```

在 `surface` 末尾加入：

```json
"alpine": {
  "enabled": true,
  "tree_line": 500,
  "rock_line": 590,
  "strata_scale": 0.004,
  "strata_thickness": 6
}
```

在 `surface.blocks` 末尾加入 `andesite`、`granite`。

### 5.4 设置页

`TerrainParam.java`：

- 新增 `MOUNTAINS = "Mountains"`，加入 `GROUPS`（放在 `LANDFORM` 之后）。
- 新增参数（全部 group `MOUNTAINS`）：
  - `landform.mountains.enabled`（bool）
  - `warp_scale` 0.0001–0.01 step 0.0001；`warp_amount` 0–400 step 10
  - `range_scale` 0.0001–0.01；`range_start` -1–1 step 0.05；`range_full` -1–1 step 0.05
  - `foothill_scale` 0.0001–0.02；`foothill_amplitude` 0–600 step 10
  - `gully_scale` 0.0001–0.02；`gully_depth` 0–120 step 1
  - `landform.volumetric.enabled`（bool）
  - `scale` 0.0005–0.05 step 0.0005；`vertical_scale` 0.0005–0.05 step 0.0005
  - `amplitude` 0–40 step 1；`octaves` 1–6 step 1
  - `mountain_start` -1–1 step 0.01；`slope_start` 0–32 step 1；`slope_full` 0–32 step 1
  - `surface.alpine.enabled`（bool）
  - `tree_line` 0–1536 step 10；`rock_line` 0–1536 step 10
  - `strata_scale` 0.0001–0.02 step 0.0001；`strata_thickness` 1–32 step 1
- 不新增 `surface.blocks` 参数（方块 id 仍走 JSON）。

`IsparkTerrainConfigScreen.java`：

- `listTop` 改为按 `TerrainParam.GROUPS.size()` 动态计算：

  ```java
  int tabRows = (TerrainParam.GROUPS.size() + TAB_COLUMNS - 1) / TAB_COLUMNS;
  this.listTop = 22 + tabRows * (TAB_HEIGHT + TAB_GAP) + 8;
  ```

- `shortName` 增加 `case TerrainParam.MOUNTAINS -> "Mtns";`。
- 其余滚动/保存逻辑不变；`terrainNumber`/`store` 已支持三段点路径。

### 5.5 `tools/heightmap_probe.py` 与 `tools/cmp_csv.py`

`heightmap_probe.py`：

- Java 源输出表头增加 `top,mountain`：`top = heightmap.topHeight(x,z)`、`mountain = c.mountainMask()`。
- 统计输出增加：
  - `overhang columns = count(top > floor(height)+1)/n`、`max(top - floor(height))`
  - 可选 `--slope`：按 `--slope-spacing 4`、`--slope-grid 96` 额外采样一次，输出 `slope p50/p90/p99`、`steep%`（`|dh|/spacing >= 1.0`，即 ≥45°）。
- 保持 `height` CSV 列名不变，避免破坏现有脚本。

`cmp_csv.py`：

- 增加 `--value`（默认 `surface`），用于旧/新 CSV 比较 `height` 列。
- 回归命令：`python3 tools/cmp_csv.py baseline.csv legacy.csv baseline legacy --value height --drop 0`。

### 5.6 文档与版本

- `README.md`：在 v0.8.0 之前增加 `v0.9.0` 段，列出山脊/山麓/体积悬垂/林线岩层/沟谷、参数组、旧世界不受影响。
- `docs/HEIGHTMAP-GENERATOR.md`：
  - 数据流图加入 `mountain belt → warped ridge → volumetric density (4×8×4) → alpine surface`。
  - 新增 2.3.1 `mountains`、2.3.2 `volumetric`、2.6.1 `alpine` 表。
  - 更新已知限制：悬垂仅在表面 `±1.8×amplitude` 内；无浮空岛；旧世界缺省关闭；无 GPU 实机观感待验证。
- `docs/OPEN-GAPS.md`：更新设置页参数数量；新增“体积悬垂/层理未实机”验证缺口；记录性能实测值（实施后填）。
- `docs/DEVELOPMENT.md`：更新 `HeightmapSettings` / `HeightmapChunkGenerator` 描述（L1311-1313）与示例命令说明。
- `gradle.properties`：`mod_version=0.8.0` → `0.9.0`。

## 6. 实施顺序

1. **先取旧基线**（在任何 Java 改动前）：
   ```bash
   export JAVA_HOME=/root/.local/share/mise/installs/java/25.0.4+101.0.LTS
   python3 tools/heightmap_probe.py --grid 96 --spacing 128 --seed 12345 \
       --csv build/heightmap-baseline.csv
   ```
2. 改 `HeightmapSettings.java`（新记录 + 缺省 false）。
3. 改 `HeightmapChunkGenerator.java`：
   - 分支 `computeColumn`（先只让 `mountains.enabled=false` 回归通过）；
   - 体积密度网格 + `generateVolumetric`；
   - `topHeight`/`DensityColumn`/`getBaseHeight`/`getBaseColumn`；
   - `buildSurfaceVolumetric` + strata；
   - `applyAlpineBiomes`。
4. 改 `overworld.json` 启用新参数。
5. 改 `TerrainParam.java` + `IsparkTerrainConfigScreen.java`。
6. 改 `heightmap_probe.py` + `cmp_csv.py`。
7. 构建 + 旧世界回归 + 新世界分布调参（按第 7 节阈值）。
8. 更新 README/docs/版本。
9. 最后跑 `check_mixins`、`smoke`。

## 7. 验证

### 7.1 旧世界逐格回归（必须 100%）

1. 构造 `build/dim-legacy.json`：复制当前 `overworld.json`，删除 `landform.mountains`、`landform.volumetric`、`surface.alpine`、`surface.blocks.andesite/granite`（模拟旧 `level.dat` 缺字段）。
2. 用旧代码产出的 `build/heightmap-baseline.csv` 与新代码运行：

```bash
python3 tools/heightmap_probe.py --dimension build/dim-legacy.json \
    --grid 96 --spacing 128 --seed 12345 --csv build/heightmap-legacy.csv
python3 tools/cmp_csv.py build/heightmap-baseline.csv build/heightmap-legacy.csv \
    baseline legacy --value height --drop 0
```

验收：`diff min/p50/p99/max` 全为 0，`exact 100%`。

### 7.2 新世界分布

```bash
python3 tools/heightmap_probe.py --grid 96 --spacing 128 --seed 12345 \
    --csv build/heightmap-realistic.csv --slope
```

记录并验收：

| 指标 | 目标 |
|---|---|
| 旧基线（当前默认） | p50 -200、p90 586、p99 967、max 1299、land 36.0% |
| 新默认 p50 | -250 ~ 100 |
| 新默认 p90 | ≥ 600 |
| 新默认 p99 | ≥ 950 |
| 新默认 max | ≤ 1450（保留 ≥ 80 格 headroom） |
| land% | 25% ~ 45% |
| 有悬垂列比例（`top > floor(height)+1`） | 2% ~ 20% |
| 单列最大悬垂 | ≤ 34 格（`amplitude 28 × 1.2`） |
| `--slope` 的 steep%（≥45°） | ≥ 2% |
| 最低列 | ≥ minY+16 = -496 |

若超阈值：优先调小 `volumetric.amplitude`、调大 `range_full`、调小 `foothill_amplitude`；不要改 `height`/`min_y`。

### 7.3 构建与静态检查

```bash
export JAVA_HOME=/root/.local/share/mise/installs/java/25.0.4+101.0.LTS
export JAVA_TOOL_OPTIONS="-Dhttp.proxyHost=127.0.0.1 -Dhttp.proxyPort=18080 -Dhttps.proxyHost=127.0.0.1 -Dhttps.proxyPort=18080 -Dhttp.nonProxyHosts='localhost|127.0.0.1'"
sh gradlew build --no-daemon
python3 tools/check_mixins.py
python3 tools/smoke.py --skip-expand
```

### 7.4 洞穴/结构回归

- `python3 tools/check_caves.py`（若需要服务器产物，按现有脚本说明执行）：高地洞穴水占比 <1%、底部非基岩 0、洞穴群系 >0。
- 体积密度开启后，`StructureY` 的 `getBaseHeight` 会返回最高实心面；重点抽查 `mineshaft` / `stronghold` 不悬空（有服务器时用现有 `rcon`/`scan_structure` 流程；无服务器则在 OPEN-GAPS 标记待验证）。

## 8. 风险与回退

| 风险 | 缓解 |
|---|---|
| 旧存档接缝 | 所有新 `enabled` 代码缺省 false；7.1 逐格回归 |
| 体积密度产生薄浮空片 | `shape` 垂直包络 + 示例阈值限制最大悬垂；探针监控 |
| 区块生成变慢 | 粗网格 4×8×4 + 列采样缓存；目标 ≤ 2.5 s/区块；超标先降 `amplitude` |
| 林线 stamp 影响非山地区 | 只在 `mountainMask >= 0.05` 且 `y >= tree_line` 时 stamp |
| 层理方块 id 被数据包替换 | `surface.blocks.andesite/granite` 可配置，缺省 vanilla |
| 无 GPU 无法看观感 | OPEN-GAPS 明确记录；离线探针 + 服务器方块解码作为替代 |

回退：把 `overworld.json` 的 `landform.mountains.enabled`、`landform.volumetric.enabled`、`surface.alpine.enabled` 设为 `false`，即恢复当前地形（新世界）；旧世界本来就走旧路径。

## 9. 参考

- NVIDIA GPU Gems 3, “Generating Complex Procedural Terrains Using the GPU”（多 octave 噪声叠加山峰/峡谷）。
- “The Mountains of Madness — Interactive Terrain Generation Algorithms”（Ridged Multifractal）。
- “A Review of Digital Terrain Modeling”（domain warping）。
- “Interactive Terrain Modeling Using Hydraulic Erosion” / “Fast Hydraulic and Thermal Erosion on the GPU”（沟谷与侵蚀形态）。
- TerraForge / Unreal Landscape Mountains 文档（按海拔、坡度、朝向布置 rock/scree/snow 层）。
