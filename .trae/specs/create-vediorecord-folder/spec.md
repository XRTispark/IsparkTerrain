# 新建 VedioRecord 宣传片拍摄工作区 Spec

## Why
仓库已有 `promo/shots.json`、`promo/sites.json` 与 `tools/promo/` 采集工具，但缺少一个面向拍摄执行的人员工作区。新增 `VedioRecord/` 用于集中管理分镜计划、拍摄检查清单、拍摄记录模板和素材目录约定，让宣传片拍摄可以直接按仓库内文档执行，同时避免大体积素材误入库。

## What Changes
- 在仓库根目录新增 `VedioRecord/` 文件夹，名称按用户要求保留为 `VedioRecord`（不改写为 `VideoRecord`）。
- 新增 `VedioRecord/README.md`：说明工作区定位、与 `promo/` 和 `tools/promo/` 的关系、目录用途、拍摄入口与交付规格。
- 新增 `VedioRecord/shooting-plan.md`：以 `promo/shots.json` 为事实源，整理 35 个镜头（34 个世界镜头 + 1 个 GUI 镜头）、35 个静帧、4 个 pass 及后期粗剪流程。
- 新增 `VedioRecord/checklist.md`：覆盖开拍前、拍摄中、拍摄后检查项。
- 新增 `VedioRecord/recording-log.md`：提供逐镜头拍摄记录模板。
- 新增 `VedioRecord/.gitignore`，并创建 `raw/`、`clips/`、`stills/`、`audio/`、`exports/` 目录及 `.gitkeep`；目录内容不入库，目录占位与文档入库。
- 不修改现有 `promo/`、`tools/promo/`、Java 采集代码、`build.gradle` 与根 `.gitignore`。

## Impact
- Affected specs: 宣传片拍摄文档与素材工作区
- Affected code: 仅新增 `VedioRecord/`；复用现有 `promo/shots.json`、`promo/sites.json`、`promo/assets.lock.json`、`tools/promo/*` 与 `.trae/documents/promo-capture-plan.md`

## ADDED Requirements
### Requirement: VedioRecord 工作区
系统 SHALL 在仓库根目录提供 `VedioRecord/` 文件夹，包含说明文档、拍摄计划、检查清单、拍摄记录模板与分类素材目录。

#### Scenario: 首次进入工作区
- **WHEN** 维护者打开 `VedioRecord/README.md`
- **THEN** 能看到工作区用途、目录说明、现有采集工具入口和交付规格

#### Scenario: 目录占位
- **WHEN** 克隆仓库后查看 `VedioRecord/`
- **THEN** `raw/`、`clips/`、`stills/`、`audio/`、`exports/` 均存在且各含 `.gitkeep`

### Requirement: 拍摄计划与事实源一致
`VedioRecord/shooting-plan.md` SHALL 以 `promo/shots.json` 为唯一事实源，列出当前 35 个镜头、35 个静帧、4 个 pass 规格和拍摄顺序。

#### Scenario: 核对镜头清单
- **WHEN** 维护者对照 `promo/shots.json` 查看拍摄计划
- **THEN** 镜头 ID、类型、时长、时间、天气与 pass 规格一致，且文档注明以 `promo/shots.json` 为准

#### Scenario: 执行拍摄
- **WHEN** 维护者按 README 执行拍摄
- **THEN** 文档指向 `tools/promo/prepare.ps1`、`tools/promo/run-pass.ps1`、`tools/promo/manifest.py`、`tools/promo/beat_grid.py`、`tools/promo/make_cut.py` 等现有入口，不新增重复脚本

### Requirement: 拍摄检查与记录
系统 SHALL 提供 `VedioRecord/checklist.md` 与 `VedioRecord/recording-log.md`，覆盖开拍前、拍摄中、拍摄后检查及逐镜头记录。

#### Scenario: 开拍前检查
- **WHEN** 拍摄人员按 `checklist.md` 检查
- **THEN** 包含构建、工具链、光影降级、世界种子、镜头清单、磁盘空间、输出目录和 BGM 版权边界检查项

#### Scenario: 记录单镜头结果
- **WHEN** 完成一次镜头拍摄
- **THEN** 可在 `recording-log.md` 中记录日期、镜头 ID、pass、take、状态和问题备注

### Requirement: 素材不入库
`VedioRecord/.gitignore` SHALL 忽略 `raw/`、`clips/`、`stills/`、`audio/`、`exports/` 下的素材文件，同时保留各目录的 `.gitkeep` 和所有文档文件。

#### Scenario: 写入录制素材
- **WHEN** 将 mp4、png、wav、flac 等文件写入 `VedioRecord/clips/` 或其他素材目录
- **THEN** Git 不跟踪这些文件，但目录占位文件仍可被跟踪

### Requirement: 不改变现有采集链路
本次变更 SHALL NOT 修改 `promo/`、`tools/promo/`、`src/`、`build.gradle` 与根 `.gitignore` 的现有行为。

#### Scenario: 检查变更范围
- **WHEN** 执行 `git status` 和 `git diff`
- **THEN** 除 `VedioRecord/` 新增文件与本次 spec 文档外，没有现有文件被修改

### Requirement: GitHub 仓库可见
变更 SHALL 提交并推送到 `https://github.com/XRTispark/IsparkTerrain`，使 GitHub 仓库中可见 `VedioRecord/` 文件夹。

#### Scenario: GitHub 查看
- **WHEN** 打开 GitHub 仓库页面
- **THEN** 根目录存在 `VedioRecord/` 文件夹，内部包含 README 与拍摄准备文档

## MODIFIED Requirements
无

## REMOVED Requirements
无
