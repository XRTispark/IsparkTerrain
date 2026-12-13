# 平原 / 丘陵 / 盆地 / 高原与海洋真实化计划（Phase 2）

## 1. 概要

在 `realistic-mountain-structure.md`（Phase 1：山脊、山麓、体积密度悬垂、林线/岩层）之上，继续把其余地貌真实化：

- **平原**：低频“平坦度”掩码压低丘陵高频起伏，只保留 5–10 格的缓起伏，形成真正的平原。
- **丘陵**：给现有 `continents.hill_*` 丘陵加入域扭曲与可控 octave，形成连续、圆润的丘陵带。
- **盆地**：低频凹陷 + 平底 + 可选内流湖；低地盆地可由海平面灌水，高地盆地形成干盐湖/浅湖。
- **高原**：低频高原掩码把地表拉到抬升面，边缘用窄 `smoothstep` 形成陡坎，并用阶梯量化表现层状台地。
- **海洋**：大陆架 → 大陆坡 → 深海平原 → 洋中脊/海山 → 海沟的完整剖面；海床按深度铺沙/砾/石/深板岩，深海群系与物理深度对齐。

所有新地形都遵守 Phase 1 的兼容规则：**代码缺省 `enabled=false`，打包 `overworld.json` 显式 `true`**；旧存档缺字段 → 旧算法逐格不变。

## 2. 前置依赖

本计划假设已经按 [realistic-mountain-structure.md](file:///workspace/.trae/documents/realistic-mountain-structure.md) 完成：

- `HeightmapSettings.Landform` 已含 `mountains`、`volumetric`，`Surface` 已含 `alpine`。
- `HeightmapChunkGenerator` 已有 `mountainMask`、体积密度网格、`topHeight`、`DensityColumn`、`buildSurfaceVolumetric`、`applyAlpineBiomes`。
- 设置页已有 `Mountains` tab，`listTop` 已按 tab 行数动态计算。
- `heightmap_probe.py` 已输出 `top`/`mountain`，并支持 `--slope`。
- 版本已到 `0.9.0`。

若 Phase 1 尚未实施，先实施 Phase 1，再执行本计划；本计划不重复山脉/体积密度细节。

## 3. 现状分析

`src/main/java/com/isspark/terrain/worldgen/heightmap/HeightmapChunkGenerator.java`：

- `computeColumn`（L143-194）：`base = lerp(ocean_floor, land_height, land)`；海洋 `land=0` 时洋底恒为 `ocean_floor`（默认 -420），没有大陆架/海沟/海山；`hills * land`、`mountain * land` 在海洋全为 0。
- `waterLevel`（L196-205）：只考虑海平面与河道本地水位，没有盆地湖。
- `buildSurface`（L523-636）：`SurfaceKind.OCEAN` 仅按 `y < sea_level - 24` 选砾石/沙，不区分大陆架、深海、海沟。
- `TerrainType.surface()` 与 `TerrainCategory`（`terrain/TerrainType.java`、`terrain/TerrainCategory.java`）已能区分 OCEAN/BEACH/RIVER/LAND/MOUNTAIN。
- 群系 `biomeContinent`（L181-192）：海洋部分与 `continent` 1:1 映射；深海洋群系阈值是 `-0.46`，对应 `continent ≈ -0.35`，可用于校准大陆架/大陆坡宽度。

`HeightmapSettings.java`：

- `Continents`（L66-90）已有 `ocean_floor`、`land_height`、`hill_scale`、`hill_amplitude`。
- `Landform`（L83-107）在 Phase 1 后已有 `mountains`、`volumetric`。
- `Surface`（L175-196）在 Phase 1 后已有 `alpine`。

`data/minecraft/dimension/overworld.json`：`continents`（L12-23）、`landform`（L24-33）、`surface`（L55-78）。

设置页：`TerrainParam.java`（L63-121）、`IsparkTerrainConfigScreen.java`（L77 `listTop`、L88-102 `buildTabs`、L372-380 `shortName`）。

## 4. 设计决策

| 编号 | 决策 | 理由 |
|---|---|---|
| D1 | 新增 `landform.lowlands`（含 `plains`/`hills`/`basins`/`plateaus`）与 `landform.oceans` 两个嵌套组 | 与 Phase 1 的 `mountains`/`volumetric` 结构一致；旧存档缺字段即关闭 |
| D2 | `computeColumn` 的计算顺序改为：洋底剖面 → 丘陵 → 平原压平 → 盆地 → 高原 → 山脉/沟谷 → 河流刻槽 | 高原不能压平山脉，盆地不能吃掉山体；旧路径在全部 `enabled=false` 时保持原运算顺序 |
| D3 | 海洋剖面只替换 `base`，仍用 `land` 混合到 `land_height`；`hills/mountain` 继续乘 `land` | 保证海岸过渡连续；`land=0` 时完全由新洋底控制 |
| D4 | 大陆架宽度用 `shore - continent` 的“离岸距离”衡量；`shelfWidth + slopeWidth ≈ 0.37`，使深海从 `continent≈-0.35`（biomeContinent≈-0.46）开始 | 让 `deep_ocean` 等群系与物理深海对齐 |
| D5 | 海沟下界钳制在 `lava_level + 8`（默认 -494） | 避免海沟被岩浆灌满；保留 8 格安全边距 |
| D6 | 盆地湖使用 `ColumnInfo.basinWater` 绝对 Y；`waterLevel = max(sea, river, basinWater)`；`lakeFill <= 0.6` 保证水面低于盆地原始边缘 | 不新增 water Feature，不改变现有地表水填充语义 |
| D7 | 高原用“目标高度混合 + 窄边缘 + 阶梯量化”，不做 3D 台地 | 只改 2D 高度场即可得到平顶、陡坎和层状台地；性能不变 |
| D8 | 海床材质用 `SurfaceKind` 现有值 + 新增 `DEEPSLATE`；不新增方块 id | 深海默认铺深板岩/石/砾/沙；旧世界不会选中 `DEEPSLATE` |
| D9 | 设置页新增 `Lowlands`、`Oceans` 两个 tab；沿用 Phase 1 的动态 tab 行数 | 新参数多，单独分组；总 tab 数 11，仍为 3 行 |

## 5. 参数与默认值

### 5.1 `landform.lowlands.plains`

| 字段 | 打包默认 | 代码缺省 | 说明 |
|---|---:|---:|---|
| `enabled` | true | false | 是否启用平原压平 |
| `scale` | 0.0009 | 0.0009 | 平坦度噪声频率 |
| `flatten` | 0.75 | 0.75 | 丘陵高频压平比例（0–1） |
| `roughness` | 8.0 | 8.0 | 平原残余缓起伏（格） |

固定阈值：`plainsMask = smoothstep(0.15, 0.55, plainsNoise) * land`；细节噪声频率固定 `0.012`。

### 5.2 `landform.lowlands.hills`

| 字段 | 打包默认 | 代码缺省 | 说明 |
|---|---:|---:|---|
| `enabled` | true | false | 是否启用丘陵域扭曲 |
| `warp_scale` | 0.0015 | 0.0015 | 丘陵域扭曲频率 |
| `warp_amount` | 60.0 | 60.0 | 域扭曲幅度（格） |
| `octaves` | 4 | 4 | 丘陵 fBm 层数（1–8） |

仍使用 `continents.hill_scale` / `hill_amplitude` 控制频率和幅度。

### 5.3 `landform.lowlands.basins`

| 字段 | 打包默认 | 代码缺省 | 说明 |
|---|---:|---:|---|
| `enabled` | true | false | 是否启用内陆盆地 |
| `scale` | 0.0011 | 0.0011 | 盆地噪声频率 |
| `threshold` | -0.15 | -0.15 | 低于该噪声值的区域开始成盆 |
| `depth` | 45.0 | 45.0 | 最大下切深度（格） |
| `lake` | true | true | 是否在盆地内形成湖 |
| `lake_fill` | 0.55 | 0.55 | 湖面相对盆底的高度比例（≤0.6） |

固定：`basinMask = (1 - smoothstep(threshold, threshold+0.25, noise)) * land * (1 - mountainMask)`；`basinWater = mask > 0.6 && lake ? floor + depth*lake_fill : 0`。

### 5.4 `landform.lowlands.plateaus`

| 字段 | 打包默认 | 代码缺省 | 说明 |
|---|---:|---:|---|
| `enabled` | true | false | 是否启用高原 |
| `scale` | 0.0008 | 0.0008 | 高原掩码频率 |
| `rise` | 260.0 | 260.0 | 高原相对本地基准的抬升（格） |
| `roughness` | 15.0 | 15.0 | 高原顶面残余起伏（格） |
| `terrace_step` | 20 | 20 | 阶梯高度（格；0 关闭） |
| `terrace_strength` | 0.7 | 0.7 | 阶梯量化强度（0–1） |

固定：`plateauMask = smoothstep(0.15, 0.35, plateauNoise) * land * (1 - mountainMask)`；边缘窄过渡自然形成陡坎。

### 5.5 `landform.oceans`

| 字段 | 打包默认 | 代码缺省 | 说明 |
|---|---:|---:|---|
| `enabled` | true | false | 是否启用新海洋剖面 |
| `shelf_depth` | -70.0 | -70.0 | 大陆架基准高度（Y） |
| `shelf_width` | 0.14 | 0.14 | 大陆架宽度（离岸距离，噪声单位） |
| `slope_width` | 0.23 | 0.23 | 大陆坡宽度 |
| `abyss_roughness` | 28.0 | 28.0 | 深海平原起伏（格） |
| `detail_scale` | 0.0025 | 0.0025 | 海床细节噪声频率 |
| `ridge_scale` | 0.0012 | 0.0012 | 洋中脊频率 |
| `ridge_amplitude` | 160.0 | 160.0 | 洋中脊最大抬升（格） |
| `seamount_scale` | 0.0032 | 0.0032 | 海山频率 |
| `seamount_amplitude` | 140.0 | 140.0 | 海山最大高度（格） |
| `seamount_threshold` | 0.62 | 0.62 | 海山噪声阈值；越高海山越少 |
| `trench_scale` | 0.0011 | 0.0011 | 海沟频率 |
| `trench_width` | 0.04 | 0.04 | 海沟宽度（噪声单位） |
| `trench_depth` | 60.0 | 60.0 | 海沟最大下切（格） |

洋底基准仍用现有 `continents.ocean_floor`（默认 -420）作为深海平原高度；`continents.land_height` 作为陆地基准。

## 6. 逐文件改动

### 6.1 `HeightmapSettings.java`

1. `Landform` 在 Phase 1 的 `mountains`、`volumetric` 之后追加：
   ```java
   Lowlands lowlands,
   Oceans oceans
   ```
   `Landform.DEFAULT` 与 `Landform.CODEC` 同步追加 `optionalFieldOf("lowlands", Lowlands.DEFAULT)`、`optionalFieldOf("oceans", Oceans.DEFAULT)`。
2. 新增：
   ```java
   record Lowlands(Plains plains, Hills hills, Basins basins, Plateaus plateaus)
   record Plains(boolean enabled, double scale, double flatten, double roughness)
   record Hills(boolean enabled, double warpScale, double warpAmount, int octaves)
   record Basins(boolean enabled, double scale, double threshold, double depth,
                 boolean lake, double lakeFill)
   record Plateaus(boolean enabled, double scale, double rise, double roughness,
                   int terraceStep, double terraceStrength)
   record Oceans(boolean enabled, double shelfDepth, double shelfWidth, double slopeWidth,
                 double abyssRoughness, double detailScale,
                 double ridgeScale, double ridgeAmplitude,
                 double seamountScale, double seamountAmplitude, double seamountThreshold,
                 double trenchScale, double trenchWidth, double trenchDepth)
   ```
   - 每个 record 都有 `DEFAULT`（全部 `enabled=false`）和 `CODEC`（全部 `optionalFieldOf`，字段名下划线）。
   - `Lowlands.DEFAULT = (Plains.DEFAULT, Hills.DEFAULT, Basins.DEFAULT, Plateaus.DEFAULT)`。
   - `octaves` 用 `Codec.intRange(1, 8)`，`terraceStep` 用 `Codec.intRange(0, 64)`。
3. 不新增 `Surface.Blocks` 字段；海床复用现有 `sand`/`gravel`/`stone`/`deepslate`。

### 6.2 `HeightmapChunkGenerator.java`

#### 6.2.1 噪声与 `ColumnInfo`

1. `Noises` 末尾追加（不改变 Phase 1 已有字段和种子顺序）：
   - `plains`、`plainsDetail`、`hillWarp`、`basin`、`plateau`、`plateauDetail`
   - `oceanDetail`、`oceanRidge`、`oceanSeamount`、`oceanTrench`
   - 共 10 个新 `NoiseField(seed + 常量)`。
2. `ColumnInfo` 在 Phase 1 的 `mountainMask` 之后追加：
   ```java
   double plainsMask,
   double basinMask,
   double basinWater,
   double plateauMask,
   double oceanShelf,
   ```
   `computeColumn` 统一返回这些值；旧路径填 0。

#### 6.2.2 `computeColumn` 新顺序

在保留 Phase 1 山脉/沟谷代码的前提下，按以下顺序重排：

```java
double continent = ...;
double land = ...;
double erosion = ...;
double mountainMask = ...;          // Phase 1 已算，提前复用

// 1) 洋底 / 陆地基准
double oceanShelf = 0.0;
double base;
if (l.oceans().enabled()) {
    OceanProfile op = oceanProfile(x, z, continent, land);
    base = op.base();
    oceanShelf = op.shelf();
} else {
    base = c.oceanFloor() + (c.landHeight() - c.oceanFloor()) * land;
}

// 2) 丘陵（可域扭曲）
double hills = hills(x, z, land, c, l.lowlands().hills());

// 3) 平原压平
double plainsMask = 0.0;
if (l.lowlands().plains().enabled()) {
    plainsMask = plainsMask(x, z, land, l.lowlands().plains());
    hills = plainsApply(hills, x, z, plainsMask, l.lowlands().plains());
}
double surface2d = base + hills;

// 4) 盆地
double basinMask = 0.0;
double basinWater = 0.0;
if (l.lowlands().basins().enabled()) {
    BasinResult basin = basin(x, z, surface2d, base, hills, land, mountainMask,
            l.lowlands().basins());
    surface2d = basin.height();
    basinMask = basin.mask();
    basinWater = basin.water();
}

// 5) 高原
double plateauMask = 0.0;
if (l.lowlands().plateaus().enabled()) {
    PlateauResult plateau = plateau(x, z, surface2d, base, land, mountainMask,
            l.lowlands().plateaus());
    surface2d = plateau.height();
    plateauMask = plateau.mask();
}

// 6) 山脉/沟谷（Phase 1）
double mountain = ...;              // Phase 1 的 core/foothill/gully 结果
double uncarved = surface2d + mountain;

// 7) 河流刻槽（原逻辑）
double height = uncarved - r.depth() * Math.pow(riverMask, 0.75);
height = clamp(...);
```

**兼容性**：当 `plains/hills/basins/plateaus/oceans` 全部 `enabled=false` 时，`hills` 必须走原 `n.hills.fbm2(...,4,0.5,2)` 分支，`surface2d = base + hills`，`uncarved = surface2d + mountain`，与原实现逐位一致。

`OceanProfile`、`BasinResult`、`PlateauResult` 用私有 record 承载，避免方法参数爆炸。

#### 6.2.3 海洋剖面

```java
private OceanProfile oceanProfile(int x, int z, double continent, double land) {
    Continents c = settings.continents();
    Oceans o = settings.landform().oceans();
    Noises n = noises();
    double dist = Math.max(0.0, c.shore() - continent);
    double shelf = 1.0 - smoothstep(o.shelfWidth(), o.shelfWidth() + o.slopeWidth(), dist);
    double deep = 1.0 - shelf;

    double abyss = c.oceanFloor() + o.abyssRoughness()
            * n.oceanDetail.fbm2(x * o.detailScale(), z * o.detailScale(), 3, 0.5, 2.0);
    double shelfFloor = o.shelfDepth() + o.abyssRoughness() * 0.3
            * n.oceanDetail.fbm2(x * o.detailScale() * 2.0, z * o.detailScale() * 2.0,
                    2, 0.5, 2.0);
    double floor = abyss + (shelfFloor - abyss) * shelf;

    double ridge = n.oceanRidge.ridged2(x * o.ridgeScale(), z * o.ridgeScale(),
            3, 0.5, 2.0);
    floor += o.ridgeAmplitude() * Math.pow(ridge, 3.0) * deep;

    double seamount = smoothstep(o.seamountThreshold(), 1.0,
            n.oceanSeamount.fbm2(x * o.seamountScale(), z * o.seamountScale(),
                    3, 0.5, 2.0));
    floor += o.seamountAmplitude() * seamount * seamount * deep;

    double trench = 1.0 - smoothstep(0.0, o.trenchWidth(),
            Math.abs(n.oceanTrench.fbm2(x * o.trenchScale(), z * o.trenchScale(),
                    3, 0.5, 2.0)));
    floor -= o.trenchDepth() * Math.pow(trench, 2.0) * deep;

    floor = Math.max(settings.lavaLevel() + 8, floor);
    double base = floor + (c.landHeight() - floor) * land;
    return new OceanProfile(base, shelf);
}
```

- `deep = 1 - shelf` 保证大陆架上不出现海山/海沟。
- 海沟最深默认 `-420 - 60 = -480`；钳制后不会进入岩浆。

#### 6.2.4 平原 / 丘陵 / 盆地 / 高原

```java
private double hills(int x, int z, double land, Continents c, Hills h) {
    Noises n = noises();
    if (!h.enabled()) {
        return n.hills.fbm2(x * c.hillScale(), z * c.hillScale(), 4, 0.5, 2.0)
                * c.hillAmplitude() * land;
    }
    double wx = x + n.hillWarp.fbm2(x * h.warpScale(), z * h.warpScale(),
            2, 0.5, 2.0) * h.warpAmount();
    double wz = z + n.hillWarp.fbm2(x * h.warpScale() + 137.0,
            z * h.warpScale() + 271.0, 2, 0.5, 2.0) * h.warpAmount();
    return n.hills.fbm2(wx * c.hillScale(), wz * c.hillScale(),
            h.octaves(), 0.5, 2.0) * c.hillAmplitude() * land;
}

private double plainsMask(int x, int z, double land, Plains p) {
    double noise = noises().plains.fbm2(x * p.scale(), z * p.scale(), 3, 0.5, 2.0);
    return smoothstep(0.15, 0.55, noise) * land;
}

private double plainsApply(double hills, int x, int z, double mask, Plains p) {
    double detail = noises().plainsDetail.fbm2(x * 0.012, z * 0.012, 2, 0.5, 2.0)
            * p.roughness();
    return hills * (1.0 - p.flatten() * mask) + detail * mask;
}
```

盆地：

```java
double noise = n.basin.fbm2(x * b.scale(), z * b.scale(), 3, 0.5, 2.0);
double mask = (1.0 - smoothstep(b.threshold(), b.threshold() + 0.25, noise))
        * land * (1.0 - mountainMask);
double floor = base + hills * 0.2 - b.depth();
double height = surface2d - b.depth() * mask;
height = lerp(height, floor, 0.55 * mask);
double water = (b.lake() && mask > 0.6)
        ? floor + b.depth() * b.lakeFill()
        : 0.0;
```

高原：

```java
double noise = n.plateau.fbm2(x * p.scale(), z * p.scale(), 3, 0.5, 2.0);
double mask = smoothstep(0.15, 0.35, noise) * land * (1.0 - mountainMask);
double target = base + p.rise()
        + n.plateauDetail.fbm2(x * 0.006, z * 0.006, 2, 0.5, 2.0) * p.roughness();
double height = lerp(surface2d, target, mask);
if (p.terraceStep() > 0) {
    double stepped = Math.floor(height / p.terraceStep()) * p.terraceStep();
    height = lerp(height, stepped, p.terraceStrength() * mask);
}
```

- 所有结果最后仍走原有 `clamp(minY+16, minY+height-16)`。
- `lerp` 用现有/新增的静态 helper。

#### 6.2.5 水位与盆地湖

`waterLevel(ColumnInfo info)` 追加：

```java
if (settings.landform().lowlands().basins().enabled()
        && info.basinWater() > level) {
    level = info.basinWater();
}
```

- 保留海平面、河道本地水位的 `max` 语义。
- `basinWater` 已保证低于盆地原始边缘（`lake_fill <= 0.6`）。

#### 6.2.6 表层材质

1. `SurfaceKind` 新增 `DEEPSLATE`（`SurfaceKind.java`）。
2. `buildSurface` 的材质选择抽成 `chooseSurfaceKind(...)`，`buildSurfaceClassic` 与 `buildSurfaceVolumetric` 共用：
   ```java
   private SurfaceKind chooseSurfaceKind(ColumnInfo info, TerrainType terrain,
                                         int x, int z, int y, int slope) {
       if (settings.landform().oceans().enabled()
               && terrain.category() == TerrainCategory.OCEAN) {
           return oceanKind(info, y);
       }
       if (settings.landform().lowlands().basins().enabled()
               && info.basinMask() > 0.5) {
           return info.basinWater() > 0.0 ? SurfaceKind.OCEAN : SurfaceKind.SAND;
       }
       // Phase 1 原有 alpine / 雪线 / 坡度逻辑，原样保留
       ...
   }
   ```
3. `oceanKind`：
   ```java
   private SurfaceKind oceanKind(ColumnInfo info, int y) {
       int depth = settings.seaLevel() - y;
       double shelfTop = settings.seaLevel() - settings.landform().oceans().shelfDepth();
       double abyssTop = settings.seaLevel() - settings.continents().oceanFloor();
       if (info.oceanShelf() > 0.55 && depth < shelfTop * 1.1) return SurfaceKind.SAND;
       if (depth < shelfTop * 0.6) return SurfaceKind.SAND;
       if (depth < shelfTop) return SurfaceKind.GRAVEL;
       if (depth < abyssTop * 0.85) return SurfaceKind.GRAVEL;
       return SurfaceKind.DEEPSLATE;
   }
   ```
4. `case DEEPSLATE -> { top = deepslate; filler = deepslate; }`；`buildSurface` 顶部加载 `deepslate` 的 `BlockState`。
5. `SurfaceKind.OCEAN` 原有“深水砾/浅水沙”逻辑保留给河流/海滩/盆地湖；海洋列由 `oceanKind` 覆盖。
6. 旧世界 `DEEPSLATE` 不会出现，classic 路径材质不变。

#### 6.2.7 群系对齐

- 不修改 `biomeContinent` 映射；通过 `shelfWidth + slopeWidth` 默认值把深海起点对齐到 `continent≈-0.35`。
- `applyAlpineBiomes`（Phase 1）不变；海洋列 `mountainMask=0`，不会被 stamp。

#### 6.2.8 调试信息

`addDebugScreenInfo` 追加 `plains=`、`basin=`、`lake=`、`plateau=`、`shelf=`。

### 6.3 `overworld.json`

在 `landform` 的 `volumetric` 之后加入：

```json
"lowlands": {
  "plains": {
    "enabled": true,
    "scale": 0.0009,
    "flatten": 0.75,
    "roughness": 8.0
  },
  "hills": {
    "enabled": true,
    "warp_scale": 0.0015,
    "warp_amount": 60.0,
    "octaves": 4
  },
  "basins": {
    "enabled": true,
    "scale": 0.0011,
    "threshold": -0.15,
    "depth": 45.0,
    "lake": true,
    "lake_fill": 0.55
  },
  "plateaus": {
    "enabled": true,
    "scale": 0.0008,
    "rise": 260.0,
    "roughness": 15.0,
    "terrace_step": 20,
    "terrace_strength": 0.7
  }
},
"oceans": {
  "enabled": true,
  "shelf_depth": -70.0,
  "shelf_width": 0.14,
  "slope_width": 0.23,
  "abyss_roughness": 28.0,
  "detail_scale": 0.0025,
  "ridge_scale": 0.0012,
  "ridge_amplitude": 160.0,
  "seamount_scale": 0.0032,
  "seamount_amplitude": 140.0,
  "seamount_threshold": 0.62,
  "trench_scale": 0.0011,
  "trench_width": 0.04,
  "trench_depth": 60.0
}
```

### 6.4 设置页

`TerrainParam.java`：

- 新增 `LOWLANDS = "Lowlands"`、`OCEANS = "Oceans"`，加入 `GROUPS`（在 `MOUNTAINS` 之后）。
- 新增参数：
  - `landform.lowlands.plains.enabled`（bool）
  - `plains.scale` 0.0001–0.01 step 0.0001；`flatten` 0–1 step 0.05；`roughness` 0–40 step 1
  - `landform.lowlands.hills.enabled`（bool）
  - `hills.warp_scale` 0.0001–0.01 step 0.0001；`warp_amount` 0–200 step 5；`octaves` 1–8 step 1
  - `landform.lowlands.basins.enabled`（bool）
  - `basins.scale` 0.0001–0.01 step 0.0001；`threshold` -1–1 step 0.05；`depth` 0–150 step 1
  - `basins.lake`（bool）；`lake_fill` 0–0.6 step 0.05
  - `landform.lowlands.plateaus.enabled`（bool）
  - `plateaus.scale` 0.0001–0.01 step 0.0001；`rise` 0–600 step 10；`roughness` 0–80 step 1
  - `plateaus.terrace_step` 0–64 step 1；`terrace_strength` 0–1 step 0.05
  - `landform.oceans.enabled`（bool）
  - `shelf_depth` -256–0 step 4；`shelf_width` 0–0.5 step 0.01；`slope_width` 0–0.5 step 0.01
  - `abyss_roughness` 0–120 step 1；`detail_scale` 0.0001–0.01 step 0.0001
  - `ridge_scale` 0.0001–0.01 step 0.0001；`ridge_amplitude` 0–400 step 10
  - `seamount_scale` 0.0001–0.01 step 0.0001；`seamount_amplitude` 0–400 step 10；`seamount_threshold` -1–1 step 0.01
  - `trench_scale` 0.0001–0.01 step 0.0001；`trench_width` 0–0.2 step 0.005；`trench_depth` 0–150 step 1
- `IsparkTerrainConfigScreen.shortName` 增加 `LOWLANDS -> "Low"`、`OCEANS -> "Ocean"`。
- 延续 Phase 1 的动态 `listTop`；11 个 tab 占 3 行。

### 6.5 `tools/heightmap_probe.py` / `cmp_csv.py`

- Java 输出表头追加：`plains,basin,basin_water,plateau,shelf`。
- Python 统计追加：
  - `plains%`（`plains > 0.5`）、`basin%`（`basin > 0.5`）、`lake%`（`basin_water > 0` 占 basin 列的比例）、`plateau%`（`plateau > 0.5`）。
  - `shelf%`（`shelf > 0.5` 的海洋列比例）、`abyss%`（`shelf < 0.1` 且 `height < sea-300`）。
  - 海洋深度：`shelf depth p50`、`abyss depth p50`、`trench max depth`、`ocean relief max`。
- `--slope` 模式（Phase 1 已加）额外按 `plains/basin/plateau` 掩码分组输出坡度 p50/p90。
- `cmp_csv.py --value height` 保持 Phase 1 的旧/新比较能力。

### 6.6 文档与版本

- `README.md`：新增 `v0.10.0` 段（平原/丘陵/盆地/高原/海洋剖面、参数组、旧世界不受影响）。
- `docs/HEIGHTMAP-GENERATOR.md`：
  - 数据流图加入 `ocean profile`、`plains/basins/plateaus`。
  - 新增 `landform.lowlands`、`landform.oceans` 参数表。
  - 表层章节补充海洋深度材质与盆地盐湖。
  - 已知限制：高原边缘受 2D 高度场限制；海沟钳制在岩浆面以上；无实机观感。
- `docs/OPEN-GAPS.md`：新增“平原/高原/海洋未实机”验证缺口，记录离线指标。
- `docs/DEVELOPMENT.md`：更新 `HeightmapSettings` / `HeightmapChunkGenerator` 描述与参数快照。
- `gradle.properties`：`mod_version=0.9.0` → `0.10.0`（若 Phase 1 与本计划合并发布，可直接用 0.10.0，但实施顺序不变）。

## 7. 实施顺序

1. 确认 Phase 1 已完成并回归通过；取当前 `heightmap-baseline.csv`（含 Phase 1 后的基线）。
2. 改 `HeightmapSettings.java`（新增 `Lowlands`/`Oceans` 记录，缺省 false）。
3. 改 `HeightmapChunkGenerator.java`：
   - `Noises` + `ColumnInfo` 新字段；
   - `oceanProfile`、`hills`、`plains*`、`basin`、`plateau`；
   - `computeColumn` 重排；
   - `waterLevel` 盆地湖；
   - `SurfaceKind.DEEPSLATE` + `chooseSurfaceKind`；
   - 调试信息。
4. 改 `overworld.json` 启用新参数。
5. 改 `TerrainParam.java` + `IsparkTerrainConfigScreen.java`（新建 `Lowlands`/`Oceans` tab）。
6. 改 `heightmap_probe.py` 输出与统计。
7. 旧世界回归 + 新世界分布调参。
8. 更新 README/docs/版本。
9. `build` + `check_mixins` + `smoke`。

## 8. 验证

### 8.1 旧世界逐格回归（必须 100%）

构造 `build/dim-legacy.json`：在 Phase 1 的 legacy JSON 基础上再删除 `landform.lowlands`、`landform.oceans`（以及 Phase 1 已删的新字段）。运行：

```bash
python3 tools/heightmap_probe.py --dimension build/dim-legacy.json \
    --grid 96 --spacing 128 --seed 12345 --csv build/heightmap-legacy2.csv
python3 tools/cmp_csv.py build/heightmap-baseline.csv build/heightmap-legacy2.csv \
    baseline legacy --value height --drop 0
```

验收：`exact 100%`，`diff min/p50/p99/max = 0`。

### 8.2 新世界离线分布

```bash
python3 tools/heightmap_probe.py --grid 96 --spacing 128 --seed 12345 \
    --csv build/heightmap-lowlands-oceans.csv --slope
```

验收目标：

| 指标 | 目标 |
|---|---|
| 总高度 p50 | -250 ~ 100 |
| p90 / p99 | ≥ 600 / ≥ 950 |
| max | ≤ 1450 |
| land% | 25% ~ 45% |
| 海洋 `shelf > 0.5` 占比 | 15% ~ 45% |
| 海洋 `shelf < 0.1` 且深海占比 | ≥ 35% |
| 大陆架深度 p50 | -120 ~ -40 |
| 深海平原深度 p50 | -450 ~ -350 |
| 海沟最深 | ≥ lava_level+8（-494），且 ≤ -450 的列占 0.1%–3% |
| 海洋最大起伏（max - 深海 p50） | ≥ 80 |
| `plains > 0.5` 占陆地 | 10% ~ 30% |
| 平原内坡度 p50（4 格间距） | ≤ 0.2 |
| `plateau > 0.5` 占陆地 | 5% ~ 20% |
| 高原内部坡度 p50 / 边缘 p90 | ≤ 0.25 / ≥ 0.8 |
| `basin > 0.5` 占陆地 | 2% ~ 10% |
| 盆地有湖比例 | 10% ~ 50% |
| 深海洋群系对齐 | `continent < -0.46` 的列中 `shelf < 0.15` 占 ≥ 90% |

若超阈值：
- 海沟过深 → 降 `trench_depth`；深海过浅/过深 → 调 `ocean_floor`。
- 大陆架过宽/过窄 → 调 `shelf_width`/`slope_width`，保持两者之和约 0.37。
- 高原过多 → 升 `plateaus.scale` 或收窄 mask；边缘太陡 → 降 `terrace_strength`。
- 盆地湖溢出 → 降 `lake_fill`（≤0.6）。

### 8.3 构建与静态检查

```bash
export JAVA_HOME=/root/.local/share/mise/installs/java/25.0.4+101.0.LTS
export JAVA_TOOL_OPTIONS="-Dhttp.proxyHost=127.0.0.1 -Dhttp.proxyPort=18080 -Dhttps.proxyHost=127.0.0.1 -Dhttps.proxyPort=18080 -Dhttp.nonProxyHosts='localhost|127.0.0.1'"
sh gradlew build --no-daemon
python3 tools/check_mixins.py
python3 tools/smoke.py --skip-expand
```

### 8.4 结构与水体回归

- `python3 tools/check_caves.py`（有服务器产物时）：高地洞穴水占比 <1%、底部非基岩 0、洞穴群系 >0。
- 盆地湖/海洋水位：抽查 `waterLevel` 与方块解码，确认湖面低于盆地边缘、海沟不灌岩浆。
- 结构：`mineshaft` / `stronghold` 继续用 Phase 1 的 `getBaseHeight` 锚定；高原/海底地形不应让结构悬空（有服务器时抽查，否则在 OPEN-GAPS 标记）。

## 9. 风险与回退

| 风险 | 缓解 |
|---|---|
| 旧存档接缝 | 所有新 `enabled` 缺省 false；8.1 逐格回归 |
| 高原边缘出现“刀切”直线 | 窄 `smoothstep` + 阶梯量化；探针检查边缘 p90 坡度，不要无限增大 `rise` |
| 盆地湖溢出/倒灌 | `lake_fill ≤ 0.6`，`basinWater` 低于原始边缘；水面只填地表以上 |
| 海沟进入岩浆 | `floor = max(lava_level+8, floor)`；默认 trench_depth 60 留 22 格余量 |
| 深海群系与物理深度错位 | `shelf_width+slope_width ≈ 0.37`；8.2 的 `biomeContinent` 对齐检查 |
| 性能下降 | 新增全部是 2D 噪声；Phase 1 体积密度才是主成本；目标 ≤ +10% |
| 无 GPU 无法看观感 | 离线探针 + 服务器方块解码；OPEN-GAPS 记录 |

回退：把 `landform.lowlands.*.enabled`、`landform.oceans.enabled` 设为 `false`，即恢复 Phase 1 地形（新世界）；旧世界本来就走旧路径。

## 10. 参考

- `docs/HEIGHTMAP-GENERATOR.md` 当前管线与参数表。
- `.trae/documents/terrain_mod_plan.md` 3.1–3.4：海洋深度、大陆架、深海平原、海沟、海山、高原/台地的目标区间。
- `.trae/documents/realistic-mountain-structure.md`：Phase 1 的山脊、体积密度、林线/岩层与兼容策略。
