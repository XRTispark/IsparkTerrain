# IsparkTerrain 宣传片拍摄计划

> 事实源：`promo/shots.json`、`promo/sites.json`、`promo/assets.lock.json`。  
> 本文件用于拍摄执行索引；镜头、机位、时长、天气或 pass 变更时，先改 `promo/shots.json`，再同步更新本文件。

## 项目参数

| 项 | 值 |
|---|---|
| 仓库 | <https://github.com/XRTispark/IsparkTerrain> |
| 世界种子 | `12345` |
| 世界名 | `promo` |
| 海平面 | `Y=165` |
| 世界范围 | `min_y=-512`，`height=2048`（`-512..1535`） |
| 镜头总数 | 35（34 个世界镜头 + 1 个 GUI 镜头） |
| 镜头总时长 | 348.0 秒（约 5 分 48 秒） |
| 静帧总数 | 35（每个镜头对应 1 张） |
| 光影 | Lumenite `2.29.25`（锁定见 `promo/assets.lock.json`，异常时按原版兜底） |
| BGM | 本机 `YOUTH - Troye Sivan.flac`，仅用于本机粗剪，不入库 |

## Pass 规格

| Pass | 分辨率 | 帧率 | FOV | 输出目录 |
|---|---|---|---|---|
| `16x9` | 1920×1080 | 60 fps | 70° | `promo/clips/16x9/` |
| `9x16` | 1080×1920 | 60 fps | 82° | `promo/clips/9x16/` |
| `still16x9` | 3840×2160 | — | 70° | `promo/stills/still16x9/` |
| `still9x16` | 2160×3840 | — | 82° | `promo/stills/still9x16/` |

## 镜头清单

按 `promo/shots.json` 中的顺序排列。`type=gui` 为无世界镜头的设置页画面。

| # | 镜头 ID | 类型 | 时长 (s) | 时间 (tick) | 天气 | 静帧 at (s) |
|---|---|---|---|---|---|---|
| 1 | `01-hero-sunrise` | clip | 12.0 | 0 | clear | - |
| 2 | `02-peak-orbit` | clip | 12.0 | 3000 | clear | - |
| 3 | `03-peak-climb` | clip | 10.0 | 1000 | clear | - |
| 4 | `04-cloud-dive` | clip | 8.0 | 1500 | clear | - |
| 5 | `13-snowline-band` | clip | 10.0 | 3000 | clear | - |
| 6 | `16-sunset-ridge` | clip | 12.0 | 12800 | clear | - |
| 7 | `17-night-stars` | clip | 8.0 | 18000 | clear | - |
| 8 | `05-ridge-traverse` | clip | 12.0 | 2000 | clear | - |
| 9 | `06-cliff-profile` | clip | 10.0 | 4000 | clear | - |
| 10 | `07-coast-cliff` | clip | 10.0 | 2400 | clear | - |
| 11 | `08-shore-skim` | clip | 8.0 | 1200 | clear | - |
| 12 | `19-crest-arch` | clip | 10.0 | 3800 | clear | - |
| 13 | `20-coast-pullback` | clip | 10.0 | 2600 | clear | - |
| 14 | `21-nw-peak-orbit` | clip | 12.0 | 600 | clear | - |
| 15 | `22-nw-ridge-rise` | clip | 10.0 | 2200 | clear | - |
| 16 | `23-nw-descend` | clip | 8.0 | 3400 | clear | - |
| 17 | `24-nw-needle-dolly` | clip | 10.0 | 5000 | clear | - |
| 18 | `25-nw-sunset` | clip | 12.0 | 12600 | clear | - |
| 19 | `26-central-orbit` | clip | 12.0 | 900 | clear | - |
| 20 | `27-central-climb` | clip | 10.0 | 1600 | clear | - |
| 21 | `10-lake-valley` | clip | 10.0 | 6000 | clear | - |
| 22 | `12-lake-basin` | clip | 10.0 | 4000 | clear | - |
| 23 | `28-lake-reflection` | clip | 8.0 | 2400 | clear | - |
| 24 | `29-se-massif-orbit` | clip | 12.0 | 1000 | clear | - |
| 25 | `30-se-massif-rise` | clip | 10.0 | 1800 | clear | - |
| 26 | `31-se-lateral` | clip | 10.0 | 4200 | clear | - |
| 27 | `11-river-mouth` | clip | 10.0 | 2400 | clear | - |
| 28 | `32-mouth-pullback` | clip | 10.0 | 5200 | clear | - |
| 29 | `14-ocean-shelf` | clip | 10.0 | 2000 | clear | - |
| 30 | `15-ocean-trench` | clip | 8.0 | 2000 | clear | - |
| 31 | `33-reef-glide` | clip | 10.0 | 3200 | clear | - |
| 32 | `34-west-peak-orbit` | clip | 10.0 | 1200 | clear | - |
| 33 | `35-south-peak-rise` | clip | 10.0 | 3000 | clear | - |
| 34 | `36-deep-descent` | clip | 8.0 | 9000 | clear | - |
| 35 | `18-config-ui` | gui | 6.0 | 6000 | clear | - |

> `shots[]` 条目未单独设置 `stillAt`，上表静帧列为 `-`；静帧由 `stills[]` 独立清单生成。

## 静帧清单

- 静帧 ID 与上表 35 个镜头一一对应。
- `still16x9` 与 `still9x16` 两个 pass 分别输出 3840×2160 与 2160×3840。
- `18-config-ui` 的静帧通过 `gui=true` 截取设置页，其余静帧在对应机位截取。

## 拍摄顺序

1. **环境准备**：`.\tools\promo\prepare.ps1`，确认 ffmpeg、Lumenite 与 `run/` 配置就绪。
2. **16:9 视频**：`.\tools\promo\run-pass.ps1 -Pass 16x9`。
3. **9:16 视频**：`.\tools\promo\run-pass.ps1 -Pass 9x16`。
4. **16:9 静帧**：`.\tools\promo\run-pass.ps1 -Pass still16x9`。
5. **9:16 静帧**：`.\tools\promo\run-pass.ps1 -Pass still9x16`。
6. **清单校验**：`python tools\promo\manifest.py`。
7. **节拍检测**：`python tools\promo\beat_grid.py --audio "<BGM路径>" --out promo\music\beats.json`。
8. **粗剪**：`python tools\promo\make_cut.py --beats promo\music\beats.json --audio "<BGM路径>"`。
9. **全片拼接（可选）**：`python tools\promo\make_full.py --pass 16x9` 或 `--pass 9x16`。
10. **归档**：将需要保留的素材/成片整理到 `VedioRecord/` 对应目录，并在 `recording-log.md` 记录结果。

> 说明：`tools/promo/make_cut.py` 当前使用脚本内置的 `CLIPS` 列表选片，缺失的片段会自动跳过。若需要调整粗剪选段，修改该列表后再运行；不要改动 `promo/shots.json` 的事实源地位。

## 云端 GPU Linux 执行

云端 NVIDIA GPU + Xvfb 环境使用 Linux 脚本，完整说明见 [`cloud-shooting.md`](cloud-shooting.md)：

1. **预检**：`bash tools/promo/check-cloud.sh`，确认 GPU/OpenGL、JDK 21、Python、ffmpeg/libx264、Xvfb 与磁盘。
2. **准备**：`bash tools/promo/prepare.sh`，生成 `run-server`/`run-client` 配置与 Lumenite 光影。
3. **拍摄**：依次执行 `bash tools/promo/run-pass.sh --pass 16x9`、`9x16`、`still16x9`、`still9x16`；首个 pass 会构建，后续可加 `--skip-build`。
4. **降级**：Iris/Lumenite 异常时加 `--vanilla`；服务端连接异常且 `run-server/promo` 已存在时可加 `--local`。
5. **打包**：`bash tools/promo/package-output.sh`，将产物打包到 `VedioRecord/exports/` 后手工下载。

## 验收标准

- 每个视频片段的分辨率、帧率与对应 pass 一致，时长与 `promo/shots.json` 偏差不超过 0.2 秒。
- 静帧尺寸符合 `still16x9` / `still9x16` 规格。
- 画面无 HUD、准星、窗口边框；无未加载区块、穿地/穿模；云雾不遮死主体。
- `python tools\promo\manifest.py` 输出 `problems=0`。
- 粗剪时长 45–60 秒，包含音频流，无明显黑场；`python tools\promo\check_edl.py promo\edit\edl.json promo\music\beats.json` 通过。
- 光影降级、跳过镜头或重拍情况已写入 `recording-log.md`。
