# 准备云端 GPU Linux 宣传片拍摄 Spec

## Why
现有宣传片采集脚本（`tools/promo/*.ps1`）只适用于本地 Windows 主机，云端 GPU Linux 实例无法直接执行。需要补充 Linux 无头采集脚本、开拍前预检、产物打包与云端拍摄手册，使 35 个镜头可以在云端无人值守拍摄，并支持拍摄后手工下载素材。

## What Changes
- 新增 `tools/promo/env.sh`：解析仓库根目录、JDK 21、Python 3、ffmpeg/ffprobe、`xvfb-run`、`gradlew` 与 `run-client`/`run-server` 路径。
- 新增 `tools/promo/check-cloud.sh`：云端开拍前预检，校验 Linux、NVIDIA GPU、Xvfb 下的硬件 OpenGL 渲染器、Java 21、Python（numpy/Pillow）、ffmpeg/libx264、磁盘空间及 `promo/shots.json` 等输入。
- 新增 `tools/promo/prepare.sh`：Linux 版环境准备，创建 `run-server`/`run-client` 配置、启用 RCON、生成 `ops.json`、按 `promo/assets.lock.json` 下载并校验 Lumenite 光影。
- 新增 `tools/promo/run-pass.sh`：Linux 版单 pass 采集编排，在 Xvfb 下运行客户端，支持服务端+客户端与 `--local` 单人世界两种模式，输出到 `promo/clips/<pass>/` 与 `promo/stills/<pass>/`。
- 新增 `tools/promo/package-output.sh`：把拍摄产物与文档打包到 `VedioRecord/exports/`，供云端暂存后手工下载；排除 BGM、原始素材与本地缓存。
- 新增 `VedioRecord/cloud-shooting.md`：云端 GPU Linux 拍摄手册，覆盖实例要求、驱动/OpenGL 验证、准备、四个 pass 拍摄、异常降级、后期、打包下载与清理。
- 更新 `VedioRecord/README.md`、`VedioRecord/shooting-plan.md`、`VedioRecord/checklist.md`、`VedioRecord/recording-log.md`，在保留本地 Windows 流程的同时增加云端入口与检查项。
- 不修改 Java 采集代码、`promo/shots.json`、`promo/sites.json`、`promo/assets.lock.json`、`build.gradle`、现有 Windows PowerShell 脚本与根 `.gitignore`。

## Impact
- Affected specs: 宣传片采集流水线、云端拍摄文档
- Affected code: 新增 `tools/promo/env.sh`、`check-cloud.sh`、`prepare.sh`、`run-pass.sh`、`package-output.sh`；更新 `VedioRecord/*.md`；复用现有 Java 采集链路与 Python 后期脚本

## ADDED Requirements
### Requirement: Linux 环境解析
`tools/promo/env.sh` SHALL 提供可被其他脚本 source 的 Linux 环境解析，包含仓库根目录、JDK 21、Python 3、ffmpeg/ffprobe、`xvfb-run`、`gradlew` 与 `run-client`/`run-server` 路径，并在关键工具缺失时给出明确错误。

#### Scenario: 环境完整
- **WHEN** 在已安装 JDK 21、Python 3、ffmpeg、Xvfb 的 Linux 主机上 source `env.sh`
- **THEN** 各路径变量可解析且指向存在的可执行文件或目录

#### Scenario: 缺少工具
- **WHEN** 缺少 Java、ffmpeg 或 `xvfb-run`
- **THEN** 脚本输出缺失项名称与安装提示，并以非零状态退出

### Requirement: 云端开拍前预检
`tools/promo/check-cloud.sh` SHALL 检查 Linux x86_64、NVIDIA GPU（`nvidia-smi`）、Xvfb 下的 OpenGL 渲染器（`glxinfo -B`，默认拒绝 `llvmpipe`/`softpipe`）、Java 21、Python 的 numpy 与 Pillow、ffmpeg/ffprobe 与 libx264 编码器、`xvfb-run`、curl、sha512sum、tar、可用磁盘空间（默认 ≥40 GiB，可配置）以及 `promo/shots.json`、`promo/sites.json`、`promo/assets.lock.json`，输出检查日志并以非零状态阻断不合格环境。

#### Scenario: 云端 GPU 主机就绪
- **WHEN** 在具备 NVIDIA GPU 与硬件 OpenGL 的 Linux 主机运行 `check-cloud.sh`
- **THEN** 所有检查通过，退出码为 0，并写出预检日志

#### Scenario: 无 GPU 或软件渲染
- **WHEN** 主机没有 NVIDIA GPU，或 Xvfb 下 OpenGL 渲染器为软件渲染且未指定 `--allow-software`
- **THEN** 脚本明确报告失败原因并返回非零退出码

### Requirement: 云端环境准备
`tools/promo/prepare.sh` SHALL 创建 `run-server/`、`run-client/` 所需目录与配置，写入 `eula.txt`、启用 RCON 的 `server.properties`（端口 25575、密码 `promo`）、`options.txt`、`iris.properties`，生成 `Player000..Player999` 的离线 UUID `ops.json`，并按 `promo/assets.lock.json` 下载 Lumenite 到 `run-client/shaderpacks/` 后校验 SHA-512；脚本幂等，支持 `--force` 覆盖。

#### Scenario: 首次准备
- **WHEN** 在全新云端 Linux 实例运行 `prepare.sh`
- **THEN** 服务端/客户端配置、`ops.json` 与光影包就绪，且光影文件通过 SHA-512 校验

#### Scenario: 重复执行与校验失败
- **WHEN** 再次运行 `prepare.sh`，或下载文件 SHA-512 不匹配
- **THEN** 重复执行不破坏已有有效文件；校验失败时停止并返回非零状态

### Requirement: 单 pass 云端采集
`tools/promo/run-pass.sh` SHALL 接受 `--pass 16x9|9x16|still16x9|still9x16`、`--shots`、`--vanilla`、`--local`、`--skip-build`、`--timeout` 参数，使用原子锁避免并发 pass；默认模式启动 dev server、等待 `Done (` 与 RCON、在 `xvfb-run` 下启动客户端、等待玩家加入后通过 `rcon.py` 授权并设置 spectator/gamerule、写入 `run-client/promo-ready.flag`、等待 `promo/capture/done.flag`；`--local` 模式复制 `run-server/promo` 到 `run-client/saves/promo` 并走单人世界；结束时清理进程与锁，失败或超时返回非零。

#### Scenario: 完成 16:9 pass
- **WHEN** 在云端执行 `run-pass.sh --pass 16x9`
- **THEN** 生成 `promo/clips/16x9/*.mp4`、`promo/capture/shots.log` 与 `promo/capture/done.flag`，脚本退出码为 0

#### Scenario: 使用原版兜底或本地模式
- **WHEN** 使用 `--vanilla` 或 `--local`
- **THEN** 分别设置原版渲染属性或单人世界模式，输出仍落在 `promo/` 对应 pass 目录

#### Scenario: 超时或异常退出
- **WHEN** 等待服务端、客户端或 `done.flag` 超时
- **THEN** 脚本停止本次启动的进程、释放锁，保留日志并返回非零状态

### Requirement: 产物打包与手工回传
`tools/promo/package-output.sh` SHALL 将 `promo/clips`、`promo/stills`、`promo/manifest.json`、`promo/edit`、`promo/capture`、`promo/IsparkTerrain-*.mp4`、`promo/shots.json`、`promo/sites.json`、`promo/assets.lock.json`、`promo/music/beats.json` 及 `VedioRecord/*.md` 打包到 `VedioRecord/exports/`（可指定 `--out`），排除 BGM 音频、`VedioRecord/raw`、`VedioRecord/audio`、旧导出包、`run-*`、`toolchain`、`build` 与 `.git`；输出压缩包路径、大小与 SHA-256。

#### Scenario: 拍摄完成后打包
- **WHEN** 在云端执行 `package-output.sh`
- **THEN** 在 `VedioRecord/exports/` 生成压缩包，包含预期视频、静帧、清单与文档，且不包含 BGM 或缓存目录

### Requirement: 云端拍摄手册与文档入口
`VedioRecord/cloud-shooting.md` SHALL 记录云端实例要求、NVIDIA/OpenGL/Xvfb 验证、准备与四个 pass 拍摄命令、监控与重试、`--vanilla`/`--local` 降级、后期处理、打包与 `scp`/`rsync` 手工下载、清理与安全注意事项；`VedioRecord/README.md`、`shooting-plan.md`、`checklist.md`、`recording-log.md` SHALL 增加云端入口或检查项。

#### Scenario: 按手册完成云端拍摄
- **WHEN** 操作者按 `cloud-shooting.md` 在云端 GPU Linux 主机执行
- **THEN** 可以完成预检、准备、四个 pass 拍摄、打包下载，并在 `recording-log.md` 记录云端环境信息

### Requirement: 不改变现有采集行为
本次变更 SHALL NOT 修改 Java 采集代码、镜头/选点/锁定数据、`build.gradle`、现有 Windows PowerShell 脚本与根 `.gitignore`。

#### Scenario: 变更范围检查
- **WHEN** 执行 `git diff` 与 `git status`
- **THEN** 仅新增 Linux 脚本与文档，现有 Windows 流程和采集逻辑保持不变

## MODIFIED Requirements
### Requirement: VedioRecord 拍摄工作区
`VedioRecord/` 工作区 SHALL 在保留本地 Windows 拍摄说明的同时，提供云端 GPU Linux 拍摄手册链接、云端命令入口与云端环境检查项。

## REMOVED Requirements
无
