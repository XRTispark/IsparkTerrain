# VedioRecord — IsparkTerrain 宣传片拍摄工作区

> 仓库：<https://github.com/XRTispark/IsparkTerrain>  
> 目录名按约定保留 `VedioRecord` 拼写，不改为 `VideoRecord`。

## 目的

`VedioRecord/` 是宣传片拍摄的执行工作区，集中放置分镜计划、检查清单、拍摄记录模板和素材归档目录。镜头数据与采集逻辑仍以仓库现有文件为准，本目录不重复实现采集脚本。

## 与现有目录的关系

| 路径 | 作用 |
|---|---|
| `promo/shots.json` | 镜头清单与 pass 规格的唯一事实源 |
| `promo/sites.json` | 地形选点结果 |
| `promo/assets.lock.json` | 光影/依赖版本锁定 |
| `promo/clips/`、`promo/stills/` | 采集流水线的实际输出目录（大文件不入库） |
| `tools/promo/` | 环境准备、采集、清单、卡点与粗剪脚本 |
| `.trae/documents/promo-capture-plan.md` | 采集流水线的技术方案与风险说明 |
| `VedioRecord/` | 拍摄执行文档、记录模板与人工归档目录 |

当前 `tools/promo/run-pass.ps1` / `run-pass.sh` 默认把素材写入 `promo/`。拍摄完成后，可将需要长期保留或交付的素材整理到 `VedioRecord/` 对应目录；不要修改采集脚本的默认输出路径。

## 目录结构

```text
VedioRecord/
├── README.md             # 本说明
├── shooting-plan.md      # 镜头表、pass 规格、拍摄与后期流程
├── cloud-shooting.md     # 云端 GPU Linux 拍摄手册
├── split-shooting.md     # 服务端与客户端拆分拍摄手册
├── github-actions-shooting.md  # GitHub Actions 云端拍摄手册
├── checklist.md          # 开拍前 / 拍摄中 / 拍摄后检查清单
├── recording-log.md      # 逐镜头拍摄记录模板
├── .gitignore            # 忽略素材文件，保留目录占位
├── raw/                  # 原始录制、备份素材（不入库）
├── clips/                # 整理后的视频片段（不入库）
├── stills/               # 整理后的静帧（不入库）
├── audio/                # BGM、节拍表、音效（不入库）
└── exports/              # 粗剪、全片、成片（不入库）
```

## 本地 Windows 快速开始

以下命令在仓库根目录的 Windows PowerShell 中执行。环境要求：JDK 21、带 `numpy` 与 `Pillow` 的 Python、由 `prepare.ps1` 准备的 ffmpeg。

```powershell
# 1. 一次性准备：ffmpeg、Lumenite 光影、run/ 配置
.\tools\promo\prepare.ps1

# 2. 按 pass 采集（输出到 promo/clips/<pass> 与 promo/stills/<pass>）
.\tools\promo\run-pass.ps1 -Pass 16x9
.\tools\promo\run-pass.ps1 -Pass 9x16
.\tools\promo\run-pass.ps1 -Pass still16x9
.\tools\promo\run-pass.ps1 -Pass still9x16

# 常用开关：-Local（单人世界）、-Vanilla（原版兜底）、-SkipBuild（跳过构建）

# 3. 生成并校验素材清单
python tools\promo\manifest.py

# 4. 检测 BGM 节拍
python tools\promo\beat_grid.py `
  --audio "C:\Users\34784\Downloads\YOUTH - Troye Sivan.flac" `
  --out promo\music\beats.json

# 5. 45–60 秒粗剪
python tools\promo\make_cut.py `
  --beats promo\music\beats.json `
  --audio "C:\Users\34784\Downloads\YOUTH - Troye Sivan.flac"

# 6. 拼接单 pass 全片（可选）
python tools\promo\make_full.py --pass 16x9
```

## 云端 GPU Linux 拍摄

云端 NVIDIA GPU + Linux 实例使用无头 Xvfb 流程，详细环境要求、排错与手工下载步骤见 [`cloud-shooting.md`](cloud-shooting.md)。

```bash
# 开拍前预检与准备
bash tools/promo/check-cloud.sh
bash tools/promo/prepare.sh

# 四个 pass（首个 pass 构建，后续可加 --skip-build）
bash tools/promo/run-pass.sh --pass 16x9
bash tools/promo/run-pass.sh --pass 9x16 --skip-build
bash tools/promo/run-pass.sh --pass still16x9 --skip-build
bash tools/promo/run-pass.sh --pass still9x16 --skip-build

# 拍摄后打包到 VedioRecord/exports/，再手工下载
bash tools/promo/package-output.sh
```

云端素材默认先暂存在实例的 `promo/`，打包后通过 `scp`/`rsync` 下载到本机；不要把大文件提交进 Git。

如果云端只有 CPU、本地有 GPU：云端运行 `bash tools/promo/run-server.sh`，本地客户端运行 `bash tools/promo/run-pass.sh --server 127.0.0.1:25565`（Windows 用 `-Server`），详见 [`split-shooting.md`](split-shooting.md)。

如使用 GitHub Actions：托管 runner 跑预检/冒烟，自托管 GPU runner 跑正式拍摄，说明见 [`github-actions-shooting.md`](github-actions-shooting.md)。

```bash
# 托管冒烟
gh workflow run cloud-shooting.yml -f mode=smoke

# 自托管 GPU 正式采集
gh workflow run cloud-shooting.yml -f mode=gpu-capture -f pass=16x9
```

## 交付规格

| Pass | 分辨率 | 帧率 | FOV | 输出位置 |
|---|---|---|---|---|
| `16x9` | 1920×1080 | 60 fps | 70° | `promo/clips/16x9/` |
| `9x16` | 1080×1920 | 60 fps | 82° | `promo/clips/9x16/` |
| `still16x9` | 3840×2160 | — | 70° | `promo/stills/still16x9/` |
| `still9x16` | 2160×3840 | — | 82° | `promo/stills/still9x16/` |

- 镜头与静帧数量：35 个镜头、35 个静帧，详见 `shooting-plan.md` 与 `promo/shots.json`。
- 粗剪：`promo/IsparkTerrain-rough-cut-1080p60.mp4`，45–60 秒，H.264 + AAC。
- 全片：`promo/IsparkTerrain-full-<时长>-1080p60.mp4` 或竖屏版本。
- 清单：`promo/manifest.json`；粗剪时间线：`promo/edit/edl.json`。

## 边界与约定

- `raw/`、`clips/`、`stills/`、`audio/`、`exports/` 下的素材文件不入库，只保留 `.gitkeep` 与文档。
- BGM 仅限本机粗剪使用，版权素材不复制进仓库、不随素材分发；发布前需自行确认授权。
- 光影异常时按现有方案依次尝试 Lumenite 稳定版、原版兜底，并在拍摄记录中标注降级。
- 修改镜头、机位或时长时，先改 `promo/shots.json`，再同步更新 `shooting-plan.md`；`promo/shots.json` 始终是唯一事实源。
- 详细技术方案、环境假设与风险见 `.trae/documents/promo-capture-plan.md`。
