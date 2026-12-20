# Tasks
- [ ] Task 1: 创建 `VedioRecord/` 目录骨架与忽略规则
  - [ ] SubTask 1.1: 创建 `VedioRecord/raw/`、`clips/`、`stills/`、`audio/`、`exports/` 及各自 `.gitkeep`
  - [ ] SubTask 1.2: 创建 `VedioRecord/.gitignore`，忽略上述目录内容但保留 `.gitkeep`
  - [ ] SubTask 1.3: 验证 `git check-ignore` 对素材文件生效且 `.gitkeep` 未被忽略
- [ ] Task 2: 编写工作区说明 `VedioRecord/README.md`
  - [ ] SubTask 2.1: 说明用途、目录结构、与 `promo/` 和 `tools/promo/` 的关系
  - [ ] SubTask 2.2: 列出采集入口、4 个 pass 规格与交付物路径
  - [ ] SubTask 2.3: 写明素材不入库、BGM 版权与光影降级边界
- [ ] Task 3: 编写拍摄计划与记录模板
  - [ ] SubTask 3.1: 从 `promo/shots.json` 生成/核对 35 个镜头与 35 个静帧清单，写入 `VedioRecord/shooting-plan.md`
  - [ ] SubTask 3.2: 写明拍摄顺序、验收命令与光影降级流程
  - [ ] SubTask 3.3: 创建 `VedioRecord/recording-log.md` 模板
- [ ] Task 4: 编写拍摄检查清单 `VedioRecord/checklist.md`
  - [ ] SubTask 4.1: 覆盖开拍前、拍摄中、拍摄后检查项
  - [ ] SubTask 4.2: 核对清单中的路径/命令与仓库现有脚本一致
- [ ] Task 5: 校验并提交到 GitHub
  - [ ] SubTask 5.1: 运行 `git status`、`git diff --stat` 与忽略规则检查，确认只新增 `VedioRecord/` 和 spec 文档
  - [ ] SubTask 5.2: 提交变更并推送到 `origin`，确认 GitHub 仓库可见 `VedioRecord/`

# Task Dependencies
- Task 2 depends on Task 1
- Task 3 depends on Task 2
- Task 4 depends on Task 3
- Task 5 depends on Task 1-4
