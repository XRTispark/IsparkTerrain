# 地形起伏 / 坡度优化与海岸山脉缓冲计划

## 1. 摘要

解决当前高度图生成器“山脉直插深海、海岸近乎垂直、山脊过陡”的问题，做三件事：

1. **三段式海岸剖面**（`landform.coast`）：深海平原 → 大陆架斜坡 → 海岸台地 → 陆地基准，把现在一步 650 格的落差拆成宽缓过渡。
2. **山体离岸缓冲**：山体掩码在海岸线之后额外留出内陆缓冲带（`inland_width + mountain_margin`），山麓从 0 逐渐长到满幅度；丘陵在海岸线附近也平滑淡入。
3. **起伏与尖峰限制**（`landform.relief`）：8 邻域环平均平滑 + 相对邻域的尖峰限幅，削减 1–8 格尺度的锯齿；同时在打包 JSON 里降低 `continents` / `landform` 的高频 octave 权重。

所有新字段遵守仓库既有兼容约定：**代码缺省 `enabled=false`，打包 `overworld.json` 显式 `true`**；旧存档（`level.dat` 中没有新字段）走原算法，9216 列逐格一致。

## 2. 现状分析

### 2.1 关键代码

`src/main/java/com/isspark/terrain/worldgen/heightmap/HeightmapChunkGenerator.java`：

- `computeColumn`（L143–194）：
  - L151 `land = smoothstep(shore - coastWidth, shore + coastWidth, continent)`；
  - L152 `base = oceanFloor + (landHeight - oceanFloor) * land`（-420 → 230，单步 650 格）；
  - L153 `hills = fbm2(...) * hillAmplitude * land`；
  - L159–162 `mountainMask = smoothstep(mountainStart, mountainFull, continent) * (0.35 + 0.65 * erosion) * land`，`mountain = pow(ridge, sharpness) * amplitude * mountainMask`；
  - L163 `uncarved = base + hills + mountain`；
  - L176–177 河流刻槽后 clamp。
- `ColumnInfo`（L120–122）只有 `height, uncarved, riverMask, continentalness, temperature`，探针看不到 `land` / `mountainMask` / `shelf`。
- `slope(x, z)`（L638–643）只用于 `buildSurface` 的陡坡露石判断，不改变高度。
- `addDebugScreenInfo`（L863–871）只打印 height / continent / river / sea / caves。
- `NoiseField.fbm2` / `ridged2`（`NoiseField.java`）：`persistence=0.5` 时每个 octave 对梯度的贡献相同（`persistence * lacunarity = 1`），所以最细的 octave 和基频一样陡。

`src/main/java/com/isspark/terrain/worldgen/heightmap/HeightmapSettings.java`：

- `Landform`（L90–113）只有 `scale/octaves/persistence/ridge_sharpness/amplitude/mountain_start/mountain_full/erosion_scale`，没有海岸剖面或起伏限制字段。
- `Continents`（L60–87）有 `shore=0.02`、`coast_width=0.08`、`ocean_floor=-420`、`land_height=230`、`hill_scale=0.004`、`hill_amplitude=80`。

`src/main/resources/data/minecraft/dimension/overworld.json`：

- `continents`（L12–23）：`scale=0.00075, octaves=5, persistence=0.55, shore=0.02, coast_width=0.08, ocean_floor=-420, land_height=230, hill_amplitude=80`。
- `landform`（L24–33）：`scale=0.0018, octaves=5, persistence=0.5, ridge_sharpness=1.1, amplitude=1800, mountain_start=-0.05, mountain_full=0.45`。

`src/client/java/com/isspark/terrain/client/config/TerrainParam.java`（L67–87）把 `landform.*` 放在 `LANDFORM` 分组；设置页支持列表滚动（`IsparkTerrainConfigScreen.layoutRows`），直接往该组追加参数即可，不需要改 tab 布局。

`tools/heightmap_probe.py` 当前只输出 `x,z,height,uncarved,river,continent,temperature`，并只统计 p50/p90/p99/max/land/river；`tools/cmp_csv.py` 只读 `surface` 列，无法比较探针的 `height`。

### 2.2 问题根因

| 问题 | 根因 |
|---|---|
| 海岸直插深海 | `base` 在 `shore ± coast_width`（0.16 个 continent 单位）内从 -420 跳到 230；`continent` 的 5 层 fBm 高频分量让这段过渡局部只剩几十格宽 |
| 山脉贴海 | `mountain_start=-0.05` 小于海岸线 `shore=0.02`，海岸处 `smoothstep` 已有非零值；乘以 `land` 后岸边仍可得到 0.05–0.2 的山体掩码 |
| 山脊过陡/锯齿 | `landform.persistence=0.5` + 5 octaves 使细尺度梯度与基频同量级；`amplitude=1800` 叠在很窄的掩码斜坡上 |
| 没有坡度约束 | 生成器只对最终高度做 clamp，不做平滑或尖峰限制；`slope()` 只影响表层材质 |

### 2.3 群系对齐约束

`computeColumn` 的 `biomeContinent`（L185–192）：`continent < landStart(0.10)` 时 `biomeContinent = continent - 0.21`。

- `deep_ocean` 群系边界 `biomeContinent = -0.46` → `continent = -0.25`。
- `ocean` 群系：`continent ∈ [-0.25, 0.02]`；`beach`：`[0.02, 0.06]`；陆地：`> 0.06`。

因此海岸剖面在 `continent = -0.25` 处开始从深海平原抬升，可以把 `deep_ocean` 保持为平坦深海，同时不改变 `biomeContinent` 映射。

## 3. 设计决策

| 编号 | 决策 | 理由 |
|---|---|---|
| D1 | 新增 `landform.coast` 与 `landform.relief` 两个嵌套 record，不修改既有 `Continents` / `Landform` 字段含义 | 旧 JSON / 旧世界缺字段即关闭；新字段可整体关闭回退 |
| D2 | 海岸剖面用 `shelf` + `inland` 两个 smoothstep 叠加，替换 `base`；`land` 保留给 `biomeContinent` 与旧路径 | 不改变群系气候轴，物理海岸与 `deep_ocean` 边界对齐 |
| D3 | 默认 `shelf_width = 0.27`，使 `shore - shelf_width = -0.25` 正好落在 `deep_ocean` 边界 | 深海群系对应平坦洋底，大陆架/大陆坡落在 `ocean` 群系内 |
| D4 | 山体掩码使用 `mStart = max(mountain_start, shore + inland_width)`、`mFull = max(mountain_full, mStart + mountain_margin)` | 不修改用户已有的 `mountain_start/full` 参数；海岸线后强制留出缓冲带 |
| D5 | `relief` 使用 8 邻域环（半径 `radius`）的均值混合 + 相对环 `min/max` 的尖峰限幅 | 纯函数、确定性、与区块顺序无关；只削减孤立尖峰和细碎锯齿，不反转单调坡面 |
| D6 | `relief` 在 `uncarved` 上执行（河流刻槽之前） | `uncarved` 同时驱动河流水位与表层；河床深度/宽度语义保持不变 |
| D7 | 打包 JSON 把 `continents` 调为 `octaves=4, persistence=0.5`，`landform` 调为 `octaves=4, persistence=0.45` | 降低高频梯度贡献约 30%，从源头减少锯齿；峰值高度仅小幅变化 |
| D8 | 新参数追加到 `TerrainParam.LANDFORM` 分组，不新增 tab | 设置页已有滚动；避免改动 `listTop` 的 2 行 tab 布局 |
| D9 | 探针追加列 `land,mountain,mountain_mask,shelf,slope` 并提供 `--slope`；`cmp_csv.py` 增加 `--value` | 可量化验证“山体离岸”和“坡度下降”；保持原有列前缀兼容 `promo/pick-sites.py` |
| D10 | 版本升到 `0.9.0`，只更新 README 与 docs；不改 `site/` | 站点内容与当前分支地形数据不同步，不属于本次范围 |

## 4. 参数与默认值

### 4.1 `landform.coast`

| 字段 | 打包默认 | 代码缺省 | 说明 |
|---|---:|---:|---|
| `enabled` | true | false | 启用三段式海岸剖面与山体离岸缓冲 |
| `shelf_width` | 0.27 | 0.27 | 深海平原 → 海岸台地的 continent 跨度 |
| `terrace` | 4.0 | 4.0 | 海岸台地相对 `sea_level` 的高度（格） |
| `inland_width` | 0.14 | 0.14 | 海岸台地 → `land_height` 的 continent 跨度 |
| `hill_ramp` | 0.22 | 0.22 | 从海岸线起丘陵恢复满幅度的 continent 跨度 |
| `mountain_margin` | 0.45 | 0.45 | 山体掩码从 0 到满值的额外内陆跨度 |

`enabled=true` 时的计算（`computeColumn` / `rawTerrain`）：

```java
double shelf = smoothstep(shore - shelfWidth, shore, continent);
double inland = smoothstep(shore, shore + inlandWidth, continent);
double terraceY = settings.seaLevel() + terrace;
double base = oceanFloor
        + (terraceY - oceanFloor) * shelf
        + (landHeight - terraceY) * inland;

double hillFactor = smoothstep(shore, shore + hillRamp, continent);
double hills = n.hills.fbm2(...) * hillAmplitude * hillFactor;

double mStart = Math.max(l.mountainStart(), shore + inlandWidth);
double mFull = Math.max(l.mountainFull(), mStart + mountainMargin);
double mountainMask = smoothstep(mStart, mFull, continent)
        * (0.35 + 0.65 * erosion) * land;
```

默认值下的关键点：

- `continent <= -0.25`：`shelf=0, inland=0` → `base = -420`（平坦深海）。
- `continent = 0.02`（岸线）：`shelf=1, inland=0` → `base = 169`。
- `continent >= 0.16`：`shelf=1, inland=1` → `base = 230`。
- 山体：`continent < 0.16` 时 `mountainMask = 0`；`continent = 0.61` 达到满掩码。

### 4.2 `landform.relief`

| 字段 | 打包默认 | 代码缺省 | 说明 |
|---|---:|---:|---|
| `enabled` | true | false | 启用起伏平滑与尖峰限制 |
| `radius` | 4 | 4 | 8 邻域采样半径（格，`Codec.intRange(1, 16)`） |
| `smooth` | 0.45 | 0.45 | 向邻域平均混合的比例（0–1） |
| `max_slope` | 4.0 | 4.0 | 相对邻域环的最大尖峰高差/格；0 关闭 |

算法（对 `uncarved`）：

```java
double sum = 0, min = +INF, max = -INF, maxDist = 0;
for (int i = -1; i <= 1; i++)
    for (int j = -1; j <= 1; j++) {
        if (i == 0 && j == 0) continue;
        double n = rawTerrain(x + i * radius, z + j * radius).height();
        sum += n; min = Math.min(min, n); max = Math.max(max, n);
        maxDist = Math.max(maxDist, Math.hypot(i * radius, j * radius));
    }
double avg = sum / 8.0;
double h = rawHeight + (avg - rawHeight) * smooth;
if (maxSlope > 0) {
    double limit = maxSlope * maxDist;
    h = clamp(h, min - limit, max + limit);
}
```

### 4.3 打包 JSON 既有参数微调

`overworld.json` 同步修改：

- `continents.octaves`: 5 → 4
- `continents.persistence`: 0.55 → 0.5
- `landform.octaves`: 5 → 4
- `landform.persistence`: 0.5 → 0.45

其余既有参数不变。若验收时 `land%` 或 `p90` 偏离门槛，按 §7.3 的固定顺序只调 JSON，不改算法。

## 5. 逐文件改动

### 5.1 `HeightmapSettings.java`

1. `Landform` record 末尾追加 `Coast coast, Relief relief`；`Landform.DEFAULT` 追加 `Coast.DEFAULT, Relief.DEFAULT`；`Landform.CODEC` 追加：
   ```java
   Coast.CODEC.optionalFieldOf("coast", Coast.DEFAULT).forGetter(Landform::coast),
   Relief.CODEC.optionalFieldOf("relief", Relief.DEFAULT).forGetter(Landform::relief)
   ```
2. 新增两个嵌套 record（放在 `Landform` 之后）：
   ```java
   public record Coast(boolean enabled, double shelfWidth, double terrace,
                       double inlandWidth, double hillRamp, double mountainMargin) {
       public static final Coast DEFAULT = new Coast(false, 0.27, 4.0, 0.14, 0.22, 0.45);
       public static final Codec<Coast> CODEC = RecordCodecBuilder.create(instance -> instance.group(
               Codec.BOOL.optionalFieldOf("enabled", false).forGetter(Coast::enabled),
               Codec.DOUBLE.optionalFieldOf("shelf_width", 0.27).forGetter(Coast::shelfWidth),
               Codec.DOUBLE.optionalFieldOf("terrace", 4.0).forGetter(Coast::terrace),
               Codec.DOUBLE.optionalFieldOf("inland_width", 0.14).forGetter(Coast::inlandWidth),
               Codec.DOUBLE.optionalFieldOf("hill_ramp", 0.22).forGetter(Coast::hillRamp),
               Codec.DOUBLE.optionalFieldOf("mountain_margin", 0.45).forGetter(Coast::mountainMargin)
       ).apply(instance, Coast::new));
   }

   public record Relief(boolean enabled, int radius, double smooth, double maxSlope) {
       public static final Relief DEFAULT = new Relief(false, 4, 0.45, 4.0);
       public static final Codec<Relief> CODEC = RecordCodecBuilder.create(instance -> instance.group(
               Codec.BOOL.optionalFieldOf("enabled", false).forGetter(Relief::enabled),
               Codec.intRange(1, 16).optionalFieldOf("radius", 4).forGetter(Relief::radius),
               Codec.DOUBLE.optionalFieldOf("smooth", 0.45).forGetter(Relief::smooth),
               Codec.DOUBLE.optionalFieldOf("max_slope", 4.0).forGetter(Relief::maxSlope)
       ).apply(instance, Relief::new));
   }
   ```

### 5.2 `HeightmapChunkGenerator.java`

1. `ColumnInfo`（L120–122）追加诊断字段：
   ```java
   public record ColumnInfo(double height, double uncarved, double riverMask,
                            double continentalness, double temperature,
                            double land, double mountain, double mountainMask, double shelf) {}
   ```
2. 把现有 `computeColumn` 中“地形高度”部分抽成私有方法：
   ```java
   private record RawTerrain(double height, double continent, double land,
                             double mountainMask, double mountain, double shelf) {}

   private RawTerrain rawTerrain(int x, int z) { ... }
   ```
   - 内部按原顺序计算 `continent / land / erosion / base / hills / erosion / ridge / mountainMask / mountain`；
   - `coast.enabled()` 时按 §4.1 计算 `base / hills / mountainMask`；否则保留原来的表达式（逐位一致）；
   - `shelf = coast.enabled() ? smoothstep(shore - shelfWidth, shore, continent) : 0.0`；
   - 返回 `height = base + hills + mountain`。
3. `computeColumn(int x, int z)` 改为：
   - 调用 `RawTerrain raw = rawTerrain(x, z)`；
   - `double uncarved = raw.height();`
   - 若 `l.relief().enabled()`，`uncarved = relief(x, z, uncarved, l.relief())`；
   - 用 `raw.continent()` 计算 `riverMask`（与原来同一表达式）；
   - `height = uncarved - r.depth() * Math.pow(riverMask, 0.75)` + clamp；
   - `temperature`、`biomeContinent` 与原来相同；
   - 返回 `new ColumnInfo(height, uncarved, riverMask, biomeContinent, temperature, raw.land(), raw.mountain(), raw.mountainMask(), raw.shelf())`。
4. 新增 `private double relief(int x, int z, double rawHeight, HeightmapSettings.Relief rel)`，实现 §4.2。
5. `addDebugScreenInfo` 追加 `mountain/mask/shelf` 便于实机排查（可选，保持一行内）。

**兼容性关键**：`coast.enabled=false && relief.enabled=false` 时，`rawTerrain` 的表达式、运算顺序与旧代码完全相同，`computeColumn` 不做 relief，返回的 `height/uncarved` 逐位一致。

### 5.3 `overworld.json`

在 `landform` 对象内、`erosion_scale` 之后追加：

```json
"coast": {
  "enabled": true,
  "shelf_width": 0.27,
  "terrace": 4.0,
  "inland_width": 0.14,
  "hill_ramp": 0.22,
  "mountain_margin": 0.45
},
"relief": {
  "enabled": true,
  "radius": 4,
  "smooth": 0.45,
  "max_slope": 4.0
}
```

并把 `continents` 的 `octaves` 改为 4、`persistence` 改为 0.5，`landform` 的 `octaves` 改为 4、`persistence` 改为 0.45。

### 5.4 `TerrainParam.java`

在 `LANDFORM` 分组（`landform.erosion_scale` 之后）追加：

```java
list.add(b(LANDFORM, "landform.coast.enabled"));
list.add(d(LANDFORM, "landform.coast.shelf_width", 0.0, 1.0, 0.01));
list.add(d(LANDFORM, "landform.coast.terrace", -50, 200, 0.5));
list.add(d(LANDFORM, "landform.coast.inland_width", 0.0, 0.5, 0.01));
list.add(d(LANDFORM, "landform.coast.hill_ramp", 0.0, 0.5, 0.01));
list.add(d(LANDFORM, "landform.coast.mountain_margin", 0.0, 1.0, 0.05));
list.add(b(LANDFORM, "landform.relief.enabled"));
list.add(d(LANDFORM, "landform.relief.radius", 1, 16, 1));
list.add(d(LANDFORM, "landform.relief.smooth", 0.0, 1.0, 0.05));
list.add(d(LANDFORM, "landform.relief.max_slope", 0.0, 16.0, 0.5));
```

不需要修改 `IsparkTerrainConfigScreen`（分组仍为 8 个、2 行 tab，列表自动滚动）。

### 5.5 `tools/heightmap_probe.py`

1. Java 探针 `SRC`：
   - 接收第 7 个参数 `slopeFlag`（`"1"`/`"0"`，缺省 `"0"`）；
   - 输出表头改为：
     `x,z,height,uncarved,river,continent,temperature,land,mountain,mountain_mask,shelf,slope`
     （保留前 7 列名称与顺序，兼容 `tools/promo/pick-sites.py`）；
   - `--slope` 为 1 时，用 `columnInfo(x + 4, z)` 与 `columnInfo(x, z + 4)` 计算 `slope = max(|dh|) / 4.0`，否则输出 0。
2. Python 侧：
   - 增加 `--slope` 开关并传给 Java；
   - `pct` 支持传入自定义列表；
   - 追加统计输出：
     - `slope: p50=... p90=... p99=... steep(>2/格)=...%`
     - `masks: land>0.5=...% mountain>0.1=...% shelf>0.5=...%`
     - `coast: uncarved<sea+60 且 mountain_mask>0.05 占比=...%; mountain_mask>0.05 的最小 continent=...`
3. 更新文件头 docstring 的示例命令。

### 5.6 `tools/cmp_csv.py`

1. 增加 `--value` 参数（默认 `surface`），`read_csv` 按该列解析为 `float`；
2. 输出保持原格式，exact 判定为 `d == 0.0`（CSV 精度 0.001 格）。

### 5.7 文档与版本

- `gradle.properties`：`mod_version=0.8.0` → `0.9.0`。
- `README.md`：在顶部版本段落最前增加 `## v0.9.0 更新（2026-12）`，说明海岸剖面、山体离岸缓冲、起伏限制、配置项与离线验收数字。
- `docs/HEIGHTMAP-GENERATOR.md`：
  - 数据流图加入 `coast` / `relief`；
  - §2.3 `landform` 下新增 `coast` 与 `relief` 参数表（与 §4.1/4.2 一致）；
  - §4 表格增加 v0.9.0 默认参数行；
  - §7 已知限制补充“relief 是局部 8 邻域平滑，不改变大尺度山脉位置”。
- `docs/DEVELOPMENT.md`：在顶部状态基线处追加 v0.9.0 地形快照（新增字段、计算顺序、兼容性）。
- 不修改 `site/`。

## 6. 兼容性与性能

- **旧世界**：`Landform.CODEC` 全部 `optionalFieldOf`；旧 `level.dat` / 旧 JSON 没有 `coast`/`relief` → 使用代码缺省 `enabled=false` → 原算法逐位一致。`dim-legacy.json` 9216 列 `height` 对比要求 exact 100%。
- **新世界**：打包 JSON 显式 `enabled=true`，并降低 octave 权重。
- **性能**：`relief` 启用时每列额外做 8 次 `rawTerrain`（每次约 17 次 2D noise），每区块约多 2–4 ms；`columnCache` 与 2048 高度容器下 256k 次方块写入相比可忽略。`radius` 上限 16 防止误配拖慢。

## 7. 验证步骤

### 7.1 改动前基线

```bash
sh gradlew printProbeClasspath --no-daemon
cp src/main/resources/data/minecraft/dimension/overworld.json build/dim-legacy.json
python3 tools/heightmap_probe.py --grid 96 --spacing 128 --seed 12345 \
    --csv build/heightmap-baseline.csv
```

### 7.2 改动后检查

```bash
# 构建与静态检查
sh gradlew build --no-daemon
python3 tools/check_mixins.py
python3 tools/smoke.py --skip-expand

# 旧世界逐格兼容（build/dim-legacy.json 无 coast/relief，旧 octaves）
python3 tools/heightmap_probe.py --dimension build/dim-legacy.json \
    --grid 96 --spacing 128 --seed 12345 --csv build/heightmap-legacy.csv
python3 tools/cmp_csv.py build/heightmap-baseline.csv build/heightmap-legacy.csv \
    baseline legacy --value height --drop 0

# 新世界分布 + 坡度
python3 tools/heightmap_probe.py --grid 96 --spacing 128 --seed 12345 \
    --slope --csv build/heightmap-new.csv
python3 tools/heightmap_probe.py --dimension build/dim-legacy.json \
    --grid 96 --spacing 128 --seed 12345 --slope --csv build/heightmap-legacy-slope.csv
```

### 7.3 验收门槛

| 指标 | 门槛 |
|---|---|
| legacy vs baseline `height` | exact 100%（9216/9216，diff 全 0） |
| 新世界 `land%` | 30%–55% |
| 新世界 `p90` | 350–700 |
| 新世界 `max` | ≥ 1000 且 ≤ 1535 |
| 新世界坡度 p90（4 格局部） | 比 legacy 降低 ≥ 25% |
| `steep%`（slope > 2/格） | 比 legacy 降低 ≥ 30% |
| `uncarved < sea+60 && mountain_mask > 0.05` | 0% |
| `mountain_mask > 0.05` 的最小 `continent` | ≥ 0.16（`shore + inland_width`） |
| `deep_ocean`（`continent < -0.25`）最高列 | ≤ -410 |

若未达标，按固定顺序只调 JSON 并重跑探针：

1. 坡度仍偏高 → 增大 `coast.shelf_width`（每次 +0.03）或 `coast.mountain_margin`（每次 +0.05），或提高 `relief.smooth`（+0.05）；
2. `p90/max` 偏低 → 减小 `coast.mountain_margin`（每次 -0.05）；
3. `land%` 偏离 30%–55% → 把 `continents.octaves/persistence` 恢复为 5/0.55，重跑。

### 7.4 代码级检查

- 确认 `coast.enabled=false && relief.enabled=false` 时 `computeColumn` 不进入新分支（可临时用 `build/dim-legacy.json` 验证 exact）。
- `python3 -c "import json; json.load(open('src/main/resources/data/minecraft/dimension/overworld.json'))"` 通过（`smoke.py` 已覆盖）。
- 在 `addDebugScreenInfo` 中确认新增字段不抛异常（编译通过即可；本机无 GPU，设置页与游戏内观感仍标注未实机）。

## 8. 假设与决策

- 不新增 tab，参数并入 `LANDFORM` 组；设置页滚动列表已支持。
- 不修改 `biomeContinent` 映射与群系 JSON，群系分布仍由 `continent` 决定；默认 `shelf_width` 与 `deep_ocean` 边界对齐。
- `relief` 只作用于 `uncarved`，河流刻槽仍在最后执行。
- 不自动提交/推送；执行完成后由用户决定是否提交。
- 本机无 GPU，不运行客户端；游戏内视觉与设置页渲染未实机，以离线探针与构建检查为准。

## 9. 执行清单

- [ ] 采集基线 `build/heightmap-baseline.csv`，保存 `build/dim-legacy.json`
- [ ] `HeightmapSettings.java` 新增 `Coast` / `Relief` 与 codec
- [ ] `HeightmapChunkGenerator.java` 重构 `rawTerrain` + `coast` + `relief` + `ColumnInfo` 扩展
- [ ] `overworld.json` 启用新组并微调 octaves/persistence
- [ ] `TerrainParam.java` 追加 10 个参数
- [ ] `tools/heightmap_probe.py` 扩展列与 `--slope` 统计
- [ ] `tools/cmp_csv.py` 支持 `--value`
- [ ] 跑构建 / `check_mixins` / `smoke` / legacy exact / 新世界验收
- [ ] 更新 README、HEIGHTMAP-GENERATOR、DEVELOPMENT 与版本 0.9.0
