# 高度图地形生成器（v1.1.0）

主世界不再走 `minecraft:noise` + `noise_router`，而是由本模组自己的
`issparkterrain:heightmap` `ChunkGenerator` 生成。整条地形是一个**可序列化的参数集**
（写进 `data/minecraft/dimension/overworld.json` 的 `generator.settings`），
改数字就能完整重塑地形，不需要改 Java、不需要重新编译数据包。

## 1. 数据流

```
2D continent  ─┬─> landness ─> base height（洋底/陆地）
               │      └─ coast: shelf → terrace → inland（可选三段剖面）
               └─> biome continentalness（和真实陆地严格对齐）

2D hills/ridge ─> mountain mask（continentalness × erosion × 离岸缓冲）
2D relief ─> uncarved 8 邻域环平滑 + 尖峰限幅（可选）
2D warped noise ─> river mask ─┬─> carve（河谷）
                               ├─> 水面（海平面或本地水位）
                               └─> weirdness=0（river 群系跟随河道）

3D cheese/spaghetti ─> cave field（4×8×4 网格 + 三线性插值，近地表 8 格不挖）
surface pass ─> 按群系/温度/海拔/坡度铺草/沙/雪/石/恶地
deep_dark pass ─> 地表 − depth 以下统一写 deep_dark
```

每列只依赖 `(世界种子, x, z)` 和 settings：

- 区块生成顺序不影响结果，跨区块天然连续，不需要 blending；
- `getBaseHeight` / `getBaseColumn` / `fillFromNoise` / `buildSurface` 共用同一套
  `columnInfo`，离线探针和游戏内逐格解码可以逐位对账（实测差值 p50 0.0、|diff|≤1）。

## 2. 参数

文件：`src/main/resources/data/minecraft/dimension/overworld.json` →
`generator.settings`。所有字段可省略，省略时用括号里的默认值。

### 2.1 容器

| 字段 | 默认 | 说明 |
|---|---|---|
| `min_y` | -512 | 世界最低 Y |
| `height` | 2048 | 世界高度，必须是 16 的倍数 |
| `sea_level` | 165 | 海平面 |
| `lava_level` | -502 | 低于该 Y 的空腔填岩浆 |
| `bedrock_thickness` | 4 | 基岩层厚度（顶层带 1/3 随机锯齿） |
| `deepslate_y` | 0 | 低于该 Y 的实心方块换深板岩 |

### 2.2 `continents`（大陆/洋盆）

| 字段 | 默认 | 说明 |
|---|---|---|
| `scale` | 0.00075 | 大陆噪声频率，越小大陆越大 |
| `octaves` / `persistence` / `lacunarity` | 5 / 0.55 / 2.0 | fBm 参数 |
| `shore` | 0.02 | 海岸线在噪声轴上的位置 |
| `coast_width` | 0.08 | 海岸过渡宽度；`shore±coast_width` 之间从洋底过渡到陆地 |
| `ocean_floor` | -420 | 洋底高度 |
| `land_height` | 230 | 大陆基准高度 |
| `hill_scale` / `hill_amplitude` | 0.004 / 80 | 普通丘陵 |

### 2.3 `landform`（山脉）

| 字段 | 默认 | 说明 |
|---|---|---|
| `scale` | 0.0018 | 山脊噪声频率 |
| `octaves` / `persistence` | 4 / 0.45（代码默认 5 / 0.5） | fBm 参数；新世界降低高频梯度 |
| `ridge_sharpness` | 1.1 | `ridged^sharpness`，越大峰越尖 |
| `amplitude` | 1850（代码默认 1800） | 最大山体高度 |
| `mountain_start` / `mountain_full` | -0.05 / 0.30（代码默认 0.45） | 大陆度低于 start 无山，高于 full 满山；coast 开启时被离岸缓冲覆盖 |
| `erosion_scale` | 0.0012 | 侵蚀噪声频率；侵蚀低处山体打折 35% |

### 2.3.1 `landform.coast`（v1.1.0）

| 字段 | 默认 | 说明 |
|---|---|---|
| `enabled` | false（打包 true） | 启用三段式海岸剖面与山体离岸缓冲 |
| `shelf_width` | 0.27 | 深海平原 → 海岸台地的 continent 跨度；默认起点 `-0.25` 对齐 `deep_ocean` 边界 |
| `terrace` | 0.0 | 海岸台地相对 `sea_level` 的高度（格） |
| `inland_width` | 0.14 | 海岸台地 → `land_height` 的 continent 跨度 |
| `hill_ramp` | 0.22 | 从海岸线起丘陵恢复满幅度的 continent 跨度 |
| `mountain_margin` | 0.14 | 山体掩码从 0 到满值的额外内陆跨度 |

`enabled=true` 时：`shelf = smoothstep(shore - shelf_width, shore, continent)`，
`inland = smoothstep(shore, shore + inland_width, continent)`，
`base = ocean_floor + (terraceY - ocean_floor) * shelf + (land_height - terraceY) * inland`；
`mStart = max(mountain_start, shore + inland_width)`，`mFull = max(mountain_full, mStart + mountain_margin)`。
默认下 `continent < 0.16` 时山体为 0，`0.30` 达到满掩码。

### 2.3.2 `landform.peaks`（v1.2.0）

| 字段 | 默认 | 说明 |
|---|---|---|
| `enabled` | false（打包 true） | 启用多角峰 / 山脉 / 冰斗 / U 型谷模型 |
| `range_scale` / `range_start` / `range_full` | 0.0006 / -0.35 / 0.15 | 低频山脉掩码；连接成脉，`0.55 + 0.45 * smoothstep` 保留山麓底 |
| `warp_scale` / `warp_amount` | 0.0009 / 120 | 山体域扭曲，让山脊弯曲 |
| `peak_scale` / `peaks` | 0.0035 / 3 | 旋转/偏移的 ridged 场数量（1–5）与频率；叠加成多个角峰 |
| `peak_sharpness` / `peak_base` | 1.25 / 0.6 | 角峰尖锐度与宽阔山体基座比例 |
| `cirque_scale` / `cirque_threshold` / `cirque_depth` | 0.0016 / 0.25 / 110 | 高处冰斗洼地 |
| `valley_scale` / `valley_width` / `valley_floor` | 0.0010 / 0.055 / 100 | U 型谷频率、宽度与相对 `base+hills` 的谷底高度 |

### 2.3.3 `landform.relief`（v1.1.0）

| 字段 | 默认 | 说明 |
|---|---|---|
| `enabled` | false（打包 true） | 启用局部起伏平滑与尖峰限制 |
| `radius` | 4 | 8 邻域采样半径（格，1–16） |
| `smooth` | 0.45 | 向 8 邻域平均值混合的比例（0–1） |
| `max_slope` | 4.0 | 相对邻域环的最大尖峰高差/格；0 关闭 |

在河流刻槽前对 `uncarved` 执行：先向邻域环均值混合，再把高度夹到
`[ringMin - max_slope * maxDist, ringMax + max_slope * maxDist]`。纯函数，跨区块连续。

### 2.4 `rivers`

| 字段 | 默认 | 说明 |
|---|---|---|
| `enabled` | true | 关掉后 `riverMask=0`，河道和 river 群系一起消失 |
| `scale` | 0.0011 | 河网频率 |
| `width` | 0.02 | 河道半宽（噪声单位）；越大河越宽 |
| `depth` | 26 | 最大下切深度 |
| `warp_scale` / `warp_amount` | 0.0015 / 60 | 河道扭曲 |
| `mountain_falloff` | 0.6 | 高大陆度处河道减弱比例 |
| `water_above_sea` | true | 内陆河在本地水位灌水；false 时只高于海平面的河道不灌水 |
| `source_height` / `source_fade` | 380 / 240 | 高于该海拔后 `riverMask` 在 `source_fade` 格内淡出；620 以上不再刻槽/灌水（代码默认 0/0 关闭） |

同一 `riverMask` 同时驱动：刻槽、水面、`weirdness=0`（river/frozen_river 群系）、
河床沙/砾石。三者不会错位。

### 2.5 `caves`

| 字段 | 默认 | 说明 |
|---|---|---|
| `enabled` | true | 关闭后地下全实心 |
| `cheese_scale` / `cheese_threshold` | 0.0045 / 0.58 | 大空腔（cheese） |
| `spaghetti_scale` / `spaghetti_threshold` | 0.006 / 0.12 | 隧道（两条 3D 噪声的等值线） |
| `surface_clearance` | 8 | 地表以下多少格内不挖，保证地表完整、`getBaseHeight` 可信 |
| `legacy_flooded` | true（旧存档缺省） | 0.5.0 兼容：为 true 时海平面以下洞穴仍灌水；新世界 JSON 写 false |
| `aquifers` | false | 开启后按 `aquifer_threshold` 在部分洞穴生成地下水，默认关闭以保证洞穴可走 |
| `aquifer_threshold` | 0.72 | 3D 噪声高于该值才灌水；越大水越少 |

### 2.6 `surface`

| 字段 | 默认 | 说明 |
|---|---|---|
| `enabled` | true | 关闭后只保留 stone/deepslate/bedrock |
| `top_depth` / `filler_depth` | 1 / 4 | 顶层/填充层厚度 |
| `snow_temperature` | 0.15 | 群系基础温度低于该值铺雪 |
| `snow_line` | 620 | 海拔高于该值铺雪 |
| `slope_stone` | 6 | 相邻列高差大于该值时露石（陡坡不铺草） |
| `snow_depth` / `snow_depth_scale` | 12 / 90 | 雪层最大厚度与增厚步长：`1 + floor((y - snow_line) / scale)`，雪线以下为 1 格（代码默认 1 / 0） |
| `blocks` | 见 JSON | 可替换 stone/deepslate/bedrock/water/lava/grass/dirt/sand/gravel/sandstone/terracotta/snow/mycelium/podzol/red_sand 的方块 id |

### 2.7 `deep_dark`

| 字段 | 默认 | 说明 |
|---|---|---|
| `enabled` | true | 是否生成深暗层 |
| `depth` | 221 | 深暗层顶端 = 本地地表 − depth |
| `normalize` | true | false 时交还给 multi_noise 的原始选择（会变得很稀疏） |

## 3. 群系怎么跟上地形

`biome_source` 仍是原来的 134 条 `multi_noise`，但 climate 采样器由生成器提供：

| 轴 | 来源 |
|---|---|
| `continentalness` | 由 2D 大陆噪声映射：海岸线以下 1:1（深海必然是 ocean 群系），陆地部分放大 1.6 倍，保留高山群系 |
| `depth` | `(本地地表 − y) / (height/2)`，**相对地表**；因此 `lush_caves`/`dripstone_caves`/`deep_dark` 的 depth 区间在每列都落在同一相对深度 |
| `weirdness` | 河道内强制 0（river 群系必然选中），河道外强制 `|w|≥0.05`（避免细碎的假河） |
| `temperature` / `humidity` / `erosion` | 独立 2D 噪声，只影响群系选择 |

`deep_dark` 另外由 `applyDeepDark` 后处理：每列从 `地表 − depth` 往下统一写 `deep_dark`，
量化到 4 格；实测顶端 = 地表 −221（±4 量化）。

洞穴群系由 `applyCaveBiomes` 在 `applyDeepDark` 之前 stamp：只对
`地表 − deep_dark.depth < y < 地表 − surface_clearance` 的**空气**格子，用 3D 噪声和
温度写入 `lush_caves`/`dripstone_caves`；因此洞穴生态不依赖 multi_noise 是否恰好选中，
同时不会覆盖深暗层。

## 4. 完整重塑示例（9216 列，seed 12345）

| 参数集 | p50 | p90 | p99 | max | 陆地(≥165) |
|---|---|---|---|---|---|
| v0.8.0 默认（单步海岸，无 relief） | -200 | 586 | 967 | 1299 | 36.0% |
| **v1.1.0 默认**（coast + relief，4 octave） | 155 | 472 | 1145 | 1457 | 44.7% |
| **v1.2.0 默认**（+ peaks / 雪厚 / 河流源头淡出） | 155 | 435 | 1180 | 1418 | 44.7% |
| `alpine`：`land_height=560`、`amplitude=2600`、`sea_level=240`、关河 | -94 | 1512 | 1520 | 1520 | 46.6% |
| `archipelago`：`shore=0.16`、`ocean_floor=-620`、`land_height=120`、`amplitude=450` | -496 | 171 | 303 | 398 | 10.2% |

v1.2.0 默认参数下（`--slope`，96×96@128，seed 12345）：坡度 p50/p90/p99 =
0.85 / 3.48 / 10.94 格/格，`steep(>2)` 25.6%（旧 27.7%）；海岸带
`uncarved < sea+60 && mountain_mask > 0.05` 为 0.00%；`mountain_mask > 0.05`
的最小 `raw_continent` 为 0.181；`deep_ocean`（`raw_continent < -0.25`）最高列 -419.8；
海拔 >620 的河流掩码 >0.35 占比 0.00%（旧 0.49%）；雪层最大厚度 9 格。
密集窗口（64×64@16，围绕 640,2944）中 >1100 局部峰 14 个（旧 8 个），
>900 高地区域连成 1 个整体 496 格（旧为 5 个孤立块共 428 格）。

复现：

```bash
python tools/heightmap_probe.py --grid 96 --spacing 128 --seed 12345 \
    --dimension build/dim-alpine.json --csv build/heightmap-alpine.csv
```

`--dimension` 直接读一份完整的 `dimension/overworld.json`，所以任何参数改动都能在
不启动游戏的情况下先看分布。

## 5. 游戏内验证（默认参数）

| 项 | 结果 |
|---|---|
| 地形对账 | 出生区 256 列 + 河流区 1089 列，游戏内实际地表 vs 离线探针：p50 差 0、\|diff\|≤1 占 100% |
| 河流 | (-128,-512) 水面 370、河床沙 361..357、水深 ~8；跨河剖面 ~30–60 格宽 |
| 河群系 | 河心 `minecraft:river`；`frozen_river` 由温度自动选择 |
| 深暗层 | 多列解码：地表−240 必为 `deep_dark`，地表−200 为原群系；顶端 ≈ 地表−221 |
| 群系/地形对齐 | 148 列抽样：海洋群系在高地 0 列；深海低地被 forest 0 列（剩余 9 列是河谷/石岸） |
| 结构 | `/locate structure minecraft:stronghold` → 1824,336；该区 25 区块解码出 stone_bricks/cracked/mossy/infested/wall_torch 等；`mineshaft` → 64,-16 |
| 洞穴 | 区块 (2,2) 256/256 列有地表以下空腔；近地表 8 格保持实心 |
| 性能 | 新区域 forceload 81 区块 **65.2 s ≈ 0.80 s/区块**（v0.4 同口径 2.99 s/区块） |

## 6. 工具

- `tools/heightmap_probe.py`：解析真实 dimension JSON 的 `generator.settings`（codec 错误会在这里报），
  按网格采样 `ColumnInfo`，输出 CSV + p50/p90/p99/max/河流占比。
- `tools/column_surface.py`：已修负数区块坐标索引（旧版会把不同 region 的同索引区块互相覆盖）。
- `tools/decode_column.py` / `scan_biomes.py`：逐列看方块与群系。
- `tools/check_caves.py`：洞穴回归门槛（高地洞穴水占比 <1%、底部非基岩 0、洞穴群系 >0）。

## 7. 已知限制

- **DH / Voxy**：本机无 GPU，未实机。生成器实现了完整的 `getBaseHeight` / `getBaseColumn`，
  服务端结构与 LOD 查询有正确数据；但 LOD 模组是否直接读取自定义 `ChunkGenerator` 仍需客户端实机确认。
- **内存**：2048 高度 × 128 个 section/区块，`forceload` 150+ 区块并在 2 GiB 堆上保存会 OOM。
  服务端建议 `-Xmx4G`；正常游玩视距下 2–3 GiB 通常够用。
- **原版 carver 不运行**：洞穴由本生成器的 3D 噪声直接写，`applyCarvers` 为空；
  依赖 carver 的模组（例如自定义洞穴装饰）不会生效。
- **surface_rule 数据包不生效**：表层由 `surface` 参数决定；要恢复原版表层规则，把
  `generator` 换回 `minecraft:noise`（见下）。
- **`relief` 是局部平滑**：只做 8 邻域环平均和尖峰限幅，不改变大尺度山脉位置；
  若把 `radius` 调得很大，会同时削低山脊高度并增加列采样开销。
- **`coast` 改变海岸线定义**：`shelf_width=0.27` 时海平面与 `shore` 对齐（`terrace=0`），
  若调整 `shore` 或 `shelf_width`，需要同步检查 `deep_ocean` 群系边界（`continent=-0.25`）。
- **`peaks` 是纯 2D 高度场**：角峰/冰斗/U 型谷都由 2D 噪声组合得到，不做 3D 悬垂或冰川流动模拟；
  `valley_floor` 是相对 `base + hills` 的高度，因此谷底仍保留丘陵起伏。
- **雪层厚度只作用于 SNOW 表层**：非雪群系且低于 `snow_line` 的列保持 1 格或按原规则露石；
  雪层是堆在岩面之上的 `snow_block`，会抬高可见峰顶但不改变 `ColumnInfo.height`。

## 8. 退回原版噪声管线

把 `data/minecraft/dimension/overworld.json` 的 `generator` 改回：

```json
"generator": {
  "type": "minecraft:noise",
  "settings": "minecraft:overworld",
  "biome_source": { "...": "保留原来的 134 条 multi_noise" }
}
```

`NoiseBasedChunkGeneratorMixin` / `ShellCleaner` / `BiomeDepthNormalizer` /
`RiverBiomeMarker` 仍然保留，退回后 v0.4.2 的 G1/G2/G9 行为不变。
