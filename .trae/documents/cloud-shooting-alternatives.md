# 云端拍摄备选方案规划

## Summary

仓库已经落地“云 GPU Linux + Xvfb + `tools/promo/*.sh`”方案；当前容器没有 NVIDIA GPU，且 Gradle 缓存/内存不足，无法完成正式采集。本计划先不继续改采集代码，而是补充一份云端拍摄方案对比文档，明确在不同 GPU、预算、桌面环境和自动化需求下的可选路线，并给出选择顺序。

推荐顺序：

1. **正式 4K + Lumenite + 最快落地**：云 GPU Linux（现有方案）或 Windows 云桌面（复用现有 PowerShell 脚本）。
2. **需要可复现、可批量重跑**：在云 GPU Linux 上增加 Docker 容器化封装。
3. **没有 GPU、只想验证流程**：高核 CPU + Mesa llvmpipe 软件渲染，仅做冒烟/低规格静帧，不用于正式 4K 成片。
4. **持续集成/自动验证**：GitHub Actions 自托管 GPU runner；GitHub 托管 runner 只做预检和低规格冒烟。
5. **不想自己维护服务器**：托管云工作站/云电脑（Parsec、DCV、无影等）运行现有 Windows 脚本。
6. **本地有 GPU 但云端只有 CPU**：拆分服务端与客户端，云端跑服务端、本地跑采集客户端。

## Current State Analysis

### 现有采集链路

- 采集入口在 `src/client/java/com/isspark/terrain/client/capture/`：
  - `CaptureDirector` 驱动镜头状态机、虚拟 60 fps 时钟、区块等待和帧输出。
  - `FrameSink` 从主渲染目标读取帧，管道给 ffmpeg 编码 H.264；默认 `libx264`，可选 `h264_qsv`。
  - `CaptureConfig` 支持 `-Dissparkterrain.capture`、`.pass`、`.out`、`.world`、`.vanilla`、`.headless` 等系统属性。
- 运行配置在 `build.gradle`：
  - `run-client` 目录为 `run-client`，`-Xmx5120m`；`run-server` 目录为 `run-server`，`-Xmx3072m`。
  - Iris 与 Sodium 是 `modRuntimeOnly`，不进入发布 jar。
- 镜头事实源是 `promo/shots.json`：35 个镜头、35 个静帧、4 个 pass（`16x9`、`9x16`、`still16x9`、`still9x16`）。

### 已完成的云端脚本

- `tools/promo/env.sh`：解析 JDK 21、Python、ffmpeg/ffprobe、`xvfb-run` 和 run 目录。
- `tools/promo/check-cloud.sh`：检查 NVIDIA GPU、Xvfb 下的 OpenGL、依赖、磁盘和镜头数据；`--allow-software` 允许 llvmpipe 冒烟。
- `tools/promo/prepare.sh`：生成 `run-server`/`run-client` 配置、RCON、`ops.json`，按 `promo/assets.lock.json` 下载校验 Lumenite。
- `tools/promo/run-pass.sh`：Linux 版单 pass 编排，支持服务端+客户端、`--local`、`--vanilla`、`--skip-build`、`--timeout`。
- `tools/promo/package-output.sh`：打包 `promo/` 产物与 `VedioRecord` 文档，输出 SHA-256，便于手工下载。

### 当前环境实测结论

- CPU：2 vCPU Intel Xeon 6986P-C，3.8 GiB 内存，27 GiB 可用磁盘。
- 没有 NVIDIA GPU、`/dev/dri` 或 `/dev/nvidia*`；VAAPI/QSV/CUDA/VDPAU 均不可用。
- CPU 软解可用：H.264 1080p60 约 4.37x 实时，H.264 4K30 约 2.9x 实时，HEVC 1080p30 约 7.83x 实时。
- 安装 Xvfb、Mesa 与 JDK 21 后，软件 OpenGL 为 `llvmpipe` 4.5；`check-cloud.sh --allow-software --min-free-gb 1` 可通过预检。
- 实际采集仍被阻塞：Gradle 9.5.1 wrapper 从腾讯云镜像下载超时，且没有本地 Gradle 缓存；`run-client` 的 `-Xmx5120m` 超过当前 3.8 GiB 物理内存。

## Proposed Changes

### 1. 新增 `VedioRecord/cloud-shooting-options.md`

新增一份面向决策的方案对比文档，包含以下内容：

- **方案总览表**：方案、核心做法、适合场景、改造量、主要限制。
- **方案 A：云 GPU Linux + Xvfb（现有）**
  - 继续使用 `tools/promo/run-pass.sh`、`prepare.sh`、`package-output.sh`。
  - 适合正式 4K/60、Lumenite 光影、无人值守；需要 NVIDIA GPU 主机与 SSH。
  - 优点：已经实现；缺点：需要 GPU 实例，首次需构建和生成世界。
- **方案 B：Windows 云桌面/云电脑**
  - 直接复用 `tools/promo/prepare.ps1`、`run-pass.ps1`；支持 `-Local`、`-Vanilla`、`-SkipBuild`。
  - 需要带 GPU 的 Windows 实例和可用的 OpenGL 桌面会话（Parsec/DCV 等虚拟显示），避免普通 RDP 对 OpenGL 的限制。
  - 优点：几乎零代码改动；缺点：Windows 许可、桌面会话依赖、成本通常高于同规格 Linux。
- **方案 C：云 GPU + Docker 容器化**
  - 在 GPU Linux 主机上用 NVIDIA Container Toolkit，把 JDK 21、Python、ffmpeg、Xvfb、Mesa 固化到镜像，挂载仓库后执行 `run-pass.sh`。
  - 优点：环境可复现、可批量重跑、便于迁移到其他 GPU 云；缺点：需要维护 Dockerfile/入口脚本与 GPU 驱动兼容性。
- **方案 D：高核 CPU + 软件渲染（llvmpipe）**
  - 使用 `--allow-software` 预检、`--vanilla` 关闭光影，必要时降低分辨率或只拍静帧/单镜头。
  - 适合流程验证、无 GPU 低预算试拍；不适合正式 4K Lumenite 成片。
  - 需要至少 16 GB 内存、预缓存 Gradle、较高核心数；当前 2 vCPU/3.8 GiB 容器不满足。
- **方案 E：GitHub Actions / CI**
  - GitHub 托管 `ubuntu-latest` 无 GPU，只适合跑 `smoke.py`、预检、文档检查和低规格软件渲染冒烟。
  - 正式采集需要自托管 GPU runner（带 NVIDIA 驱动与 Xvfb），通过 `workflow_dispatch` 触发，产物用 artifact 或手工下载。
  - 注意 GitHub Artifacts 配额与单文件大小限制，4K 素材更适合手工下载或对象存储。
- **方案 F：托管云工作站/云渲染/云电脑**
  - 使用 Parsec、AWS DCV、Azure GPU 桌面、阿里云无影等带 GPU 的托管桌面，运行现有 Windows 脚本。
  - 优点：开通即用、桌面体验好；缺点：成本较高、长时间无人值守和文件传输需要额外配置。
- **方案 G：服务端与客户端拆分**
  - 云端只跑 dev server（`run-server`），本地或另一台有 GPU 的机器跑 `run-client`；利用现有 `-Dissparkterrain.capture.server` 属性。
  - 适合本地有 GPU 但 CPU/磁盘不足，或云端只愿开 CPU 实例的情况；依赖网络稳定性和区块流式加载。
- **选择决策树**
  - 要正式 4K + Lumenite + 最少改动：A 或 B。
  - 已有 Windows 云桌面：B。
  - 要可复现/批量/迁移：C。
  - 没有 GPU、只验证流程：D（仅冒烟）。
  - 要 CI 自动验证：E；正式成片用自托管 GPU runner。
  - 不想运维服务器：F。
  - 本地有 GPU：G。

### 2. 更新 `VedioRecord/README.md` 与 `VedioRecord/cloud-shooting.md`

- 在 README 的“云端 GPU Linux 拍摄”段落增加“其他云端方案对比”链接。
- 在 `cloud-shooting.md` 开头增加“其他备选方案”链接，并说明本文档只覆盖方案 A。
- 不修改 `tools/promo/*.sh`、Java 采集代码、`promo/shots.json`、`build.gradle` 和现有 Windows 脚本。

### 3. 暂不实现的后续选项

以下内容不在本次文档计划中直接实现，等选定具体方案后再单独开 spec：

- Windows 云桌面快速开始文档或 PowerShell 包装脚本。
- GPU Dockerfile / 容器入口脚本。
- GitHub Actions 自托管 GPU runner workflow。
- 软件渲染专用低规格 shot list 或单镜头冒烟脚本。

## Assumptions & Decisions

- 本次目标是给出“还有哪些云端拍摄方案”的决策材料，不直接采购云资源、不修改采集行为。
- 正式成片仍以 NVIDIA GPU + 硬件 OpenGL 为推荐路径；软件渲染只作为验证和降级手段。
- 素材回传继续遵循已确认的“云端暂存后手工下载”，不引入对象存储依赖。
- 现有 Windows 脚本和 Linux 脚本都保留，方案 B 不需要重写采集逻辑。
- 当前容器不具备正式拍摄条件，文档中会明确标注实测限制。

## Verification

- `VedioRecord/cloud-shooting-options.md` 存在，包含 A–G 方案、对比表和选择决策树。
- `VedioRecord/README.md` 与 `VedioRecord/cloud-shooting.md` 中的链接可定位到新文档。
- `git diff --check` 通过。
- 确认没有修改 `src/`、`tools/promo/*.sh`、`tools/promo/*.ps1`、`promo/shots.json`、`build.gradle`。
- 文档中的命令、路径与现有脚本一致（`run-pass.sh`、`prepare.sh`、`package-output.sh`、`run-pass.ps1`）。
