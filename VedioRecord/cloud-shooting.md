# 云端 GPU Linux 拍摄手册

> 适用环境：云端 NVIDIA GPU + Linux + Xvfb；素材先保存在云端，拍摄完成后打包并手工下载。<br>
> 本地 Windows PowerShell 流程见 `README.md` 与 `shooting-plan.md`；本手册不改变现有采集逻辑。<br>
> 云端只跑服务端、本地 GPU 跑客户端的拆分方案见 [`split-shooting.md`](split-shooting.md)；GitHub Actions 方案见 [`github-actions-shooting.md`](github-actions-shooting.md)。

## 1. 实例要求

| 项 | 要求 |
|---|---|
| 系统 | Ubuntu 22.04 / 24.04 x86_64 |
| GPU | NVIDIA GPU，驱动支持硬件 OpenGL；不要用软件渲染完成正式拍摄 |
| 内存 | 建议 16 GB 以上，32 GB 更稳 |
| 磁盘 | 仓库所在分区至少 40 GB 可用，建议 100 GB |
| 网络 | 仅需 SSH；RCON 端口 `25575` 只监听本机，不要暴露公网 |
| 显示 | 通过 `xvfb-run` 提供虚拟 X11/GLX，不需要桌面环境 |

## 2. 安装依赖

```bash
sudo apt-get update
sudo apt-get install -y \
  openjdk-21-jdk python3 python3-pip python3-venv \
  ffmpeg xvfb mesa-utils curl coreutils tar util-linux
```

如果系统 Python 受 PEP 668 管理，建议使用虚拟环境：

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install numpy Pillow
export PYTHON="$PWD/.venv/bin/python"
```

## 3. 验证 GPU 与 OpenGL

```bash
nvidia-smi
xvfb-run -a -s "-screen 0 1920x1080x24 +extension GLX +render -noreset" \
  glxinfo -B | grep -E "OpenGL renderer|OpenGL version"
```

期望看到 NVIDIA 渲染器（例如 `NVIDIA GeForce RTX ...`），而不是 `llvmpipe` / `softpipe`。若显示软件渲染，先排查 NVIDIA 驱动或实例 GPU 配置，不要直接开始正式拍摄。

## 4. 获取仓库

```bash
git clone https://github.com/XRTispark/IsparkTerrain.git
cd IsparkTerrain
git checkout main
```

## 5. 预检与准备

```bash
# 开拍前检查：GPU/OpenGL、JDK 21、Python、ffmpeg/libx264、Xvfb、磁盘与输入文件
bash tools/promo/check-cloud.sh

# 准备 run-server / run-client 配置、RCON、ops.json 与 Lumenite 光影
bash tools/promo/prepare.sh
```

- 预检日志：`promo/capture/cloud-preflight.log`。
- `check-cloud.sh` 默认拒绝软件渲染；仅在只做流程冒烟时使用 `--allow-software`。
- `prepare.sh` 按 `promo/assets.lock.json` 下载 Lumenite 并校验 SHA-512；重复执行会保留有效文件，`--force` 可覆盖配置。
- 仅想重写配置、不下载光影时可加 `--skip-shader`。

## 6. 拍摄四个 pass

在仓库根目录执行：

```bash
# 第一个 pass 会先构建
bash tools/promo/run-pass.sh --pass 16x9

# 后续 pass 可跳过构建
bash tools/promo/run-pass.sh --pass 9x16 --skip-build
bash tools/promo/run-pass.sh --pass still16x9 --skip-build
bash tools/promo/run-pass.sh --pass still9x16 --skip-build
```

常用选项：

| 选项 | 说明 |
|---|---|
| `--pass NAME` | `16x9`、`9x16`、`still16x9`、`still9x16` |
| `--shots PATH` | 指定镜头清单，默认 `promo/shots.json` |
| `--vanilla` | 强制原版渲染器，Iris/Lumenite 异常时兜底 |
| `--local` | 使用单人世界（复制 `run-server/promo` 到 `run-client/saves/promo`），不启动服务端/RCON |
| `--skip-build` | 跳过 `gradlew build` |
| `--timeout MINUTES` | 单个 pass 超时时间，默认 120 分钟 |

说明：

- 默认模式启动 dev server + 客户端，客户端通过 `xvfb-run` 运行，输出落在 `promo/clips/<pass>/` 与 `promo/stills/<pass>/`。
- 首次拍摄会由服务端生成 `run-server/promo` 世界；之后如需避开服务端连接问题，可改用 `--local`。
- `--local` 要求 `run-server/promo` 已存在；全新实例先跑一次默认模式。
- 同一时间只允许一个 `run-pass.sh` 运行（脚本使用 `.tmp/run-pass.lock` 原子锁）。

## 7. 监控与日志

```bash
tail -f promo/capture/shots.log
ls -l promo/capture/done.flag
```

主要日志位置：

| 路径 | 内容 |
|---|---|
| `promo/capture/shots.log` | 每个镜头的 `START` / `END` / `STILL` / `WAIT` |
| `promo/capture/done.flag` | pass 完成标记 |
| `run-server/logs/latest.log` | 服务端日志 |
| `run-client/logs/latest.log` | 客户端游戏日志 |
| `run-client/logs/promo-client.out` | 客户端 Gradle 输出 |
| `run-server/logs/promo-server.out` | 服务端 Gradle 输出 |

## 8. 后期处理

先把本机 BGM 上传到云端（不要提交进仓库），再执行：

```bash
python3 tools/promo/manifest.py

python3 tools/promo/beat_grid.py \
  --audio "/path/to/YOUTH - Troye Sivan.flac" \
  --out promo/music/beats.json

python3 tools/promo/make_cut.py \
  --beats promo/music/beats.json \
  --audio "/path/to/YOUTH - Troye Sivan.flac"

python3 tools/promo/make_full.py --pass 16x9

python3 tools/promo/check_edl.py promo/edit/edl.json promo/music/beats.json
```

## 9. 打包与手工下载

```bash
# 默认输出到 VedioRecord/exports/ispark-promo-<UTC>.tar.gz
bash tools/promo/package-output.sh

# 或指定输出路径
bash tools/promo/package-output.sh --out VedioRecord/exports/my-shoot.tar.gz
```

脚本会输出压缩包路径、大小与 SHA-256，并排除 BGM 音频、`VedioRecord/raw`、`VedioRecord/audio`、旧导出包、`run-*`、`toolchain`、`build` 与 `.git`。

在本机下载（把 `USER@HOST` 与路径替换为实际值）：

```bash
# 方式一：scp
scp USER@HOST:/path/to/IsparkTerrain/VedioRecord/exports/ispark-promo-*.tar.gz \
  ./VedioRecord/exports/

# 方式二：rsync（可断点续传）
rsync -avP USER@HOST:/path/to/IsparkTerrain/VedioRecord/exports/ \
  ./VedioRecord/exports/
```

下载后在本机校验：

```bash
sha256sum ./VedioRecord/exports/ispark-promo-*.tar.gz
```

压缩包解压后仍保持 `promo/` 与 `VedioRecord/` 的相对目录结构；大文件不要提交进 Git。

## 10. 异常排查

| 现象 | 处理 |
|---|---|
| `check-cloud.sh` 报 `nvidia-smi` 缺失 | 使用带 NVIDIA 驱动的 GPU 实例，或安装驱动后重跑 |
| OpenGL 渲染器为 `llvmpipe` / `softpipe` | 检查 NVIDIA 驱动、Xvfb GLX 与实例 GPU 配置；正式拍摄不要使用软件渲染 |
| JDK 版本不是 21 | 安装 `openjdk-21-jdk`，并把 `JAVA_HOME` 指向 JDK 21 |
| `ffmpeg has no libx264` | 安装发行版完整 ffmpeg，确认 `ffmpeg -encoders` 包含 `libx264` |
| Iris/Lumenite 报错或花屏 | 使用 `--vanilla` 重跑对应 pass，并在 `recording-log.md` 记录降级 |
| RCON 连接失败 | 检查 `run-server/server.properties` 的 `enable-rcon` / `rcon.port` / `rcon.password`，必要时 `prepare.sh --force` 后重试 |
| 区块等待超时 | 确认服务端已加载世界；可改用 `--local` 或增大 `--timeout` |
| 4K/竖屏窗口异常 | 确认 `xvfb-run` 屏幕参数由脚本按 pass 自动设置；检查显存与内存 |
| 磁盘不足 | 先下载并清理旧导出包，或扩容后重跑 |

## 11. 清理与安全

- 拍摄和打包完成后停止云实例，避免继续计费。
- 删除云端临时 BGM、下载凭证与不需要的原始素材；BGM 不要提交进仓库。
- 不要把 `25565` / `25575` 暴露到公网；RCON 仅本机使用。
- 回到本机后执行 `git status`，确认仓库只包含文档/脚本变更，不包含视频、静帧、音频或压缩包。
