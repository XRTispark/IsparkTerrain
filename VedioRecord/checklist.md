# 宣传片拍摄检查清单

## 开拍前

- [ ] 已确认仓库位于目标 commit，工作区无意外改动（`git status`）
- [ ] 已阅读 `VedioRecord/shooting-plan.md` 与 `promo/shots.json`，确认镜头数量、pass 与输出规格
- [ ] JDK 21、带 `numpy`/`Pillow` 的 Python、ffmpeg 可用
- [ ] 已运行 `.\tools\promo\prepare.ps1`，`run/` 配置与 Lumenite 光影就绪
- [ ] 已确认世界参数：seed `12345`、世界名 `promo`、海平面 `Y=165`
- [ ] 已确认 `promo/shots.json` 与 `promo/sites.json` 存在且可解析
- [ ] 已确认磁盘空间足够存放 4 个 pass 的视频与 4K 静帧
- [ ] 已确认 `promo/clips/`、`promo/stills/`、`promo/music/`、`promo/edit/` 输出目录可写
- [ ] 已确认 BGM 文件存在；版权素材不复制进仓库、不随素材分发
- [ ] 已准备 `VedioRecord/recording-log.md`，填写本次环境信息

## 拍摄中

- [ ] 采集日志出现每个镜头的 `START` / `END`（静帧为 `STILL`），无长时间卡住
- [ ] 16:9 pass 输出为 1920×1080@60，9:16 pass 输出为 1080×1920@60
- [ ] `still16x9` 输出为 3840×2160，`still9x16` 输出为 2160×3840
- [ ] 画面无 HUD、准星、窗口边框
- [ ] 无未加载区块、空洞、穿地或穿模
- [ ] 云雾、水下、日落、夜景等场景主体清晰可见
- [ ] 天气与时间符合镜头表要求
- [ ] 光影加载异常时已按 Lumenite 稳定版 → 原版顺序降级，并记录到 `recording-log.md`
- [ ] 发现失败镜头时已记录镜头 ID、pass 与重拍原因

## 拍摄后

- [ ] 已运行 `python tools\promo\manifest.py`，确认 `problems=0`
- [ ] 已用 `ffprobe` 抽查视频分辨率、帧率与时长
- [ ] 已抽查静帧尺寸与画面质量
- [ ] 已运行 `python tools\promo\beat_grid.py` 生成 `promo/music/beats.json`
- [ ] 已运行 `python tools\promo\make_cut.py` 生成粗剪与 `promo/edit/edl.json`
- [ ] 粗剪时长在 45–60 秒，包含音频流且无明显黑场
- [ ] 已运行 `python tools\promo\check_edl.py promo\edit\edl.json promo\music\beats.json` 并确认切点偏差在 40 ms 内
- [ ] 已更新 `recording-log.md` 的完成镜头、重拍/跳过与降级记录
- [ ] 已将需要保留的素材/成片整理到 `VedioRecord/` 对应目录
- [ ] 已确认 `git status` 不含素材大文件，仓库只保留文档与清单
