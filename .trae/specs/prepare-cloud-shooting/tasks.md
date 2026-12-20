# Tasks
- [x] Task 1: 新增 Linux 环境与云端预检脚本
  - [x] SubTask 1.1: 创建 `tools/promo/env.sh`，解析仓库路径、JDK 21、Python、ffmpeg/ffprobe、`xvfb-run` 与 run 目录
  - [x] SubTask 1.2: 创建 `tools/promo/check-cloud.sh`，检查 GPU/OpenGL、依赖、磁盘与 `promo/` 输入，写出预检日志
  - [x] SubTask 1.3: 验证 `bash -n` 通过；在当前无 GPU 环境运行 `check-cloud.sh` 应明确失败
- [x] Task 2: 新增云端环境准备脚本 `tools/promo/prepare.sh`
  - [x] SubTask 2.1: 写入 `run-server`/`run-client` 配置、启用 RCON、生成 `ops.json`
  - [x] SubTask 2.2: 按 `promo/assets.lock.json` 下载 Lumenite 并校验 SHA-512，写入 `iris.properties`
  - [x] SubTask 2.3: 实现幂等与 `--force`，验证配置生成逻辑
- [x] Task 3: 新增云端单 pass 采集脚本 `tools/promo/run-pass.sh`
  - [x] SubTask 3.1: 实现参数解析、原子锁、Xvfb 启动与清理 trap
  - [x] SubTask 3.2: 实现默认服务端+客户端模式：等待服务端、RCON 授权、写入 `promo-ready.flag`、等待 `done.flag`
  - [x] SubTask 3.3: 实现 `--local`、`--vanilla`、`--skip-build`、`--timeout` 与失败清理
- [x] Task 4: 新增产物打包脚本 `tools/promo/package-output.sh`
  - [x] SubTask 4.1: 收集 `promo/` 产物与 `VedioRecord` 文档，排除 BGM/缓存/旧包
  - [x] SubTask 4.2: 输出压缩包路径、大小与 SHA-256，支持 `--out`
- [x] Task 5: 编写云端拍摄手册并更新 `VedioRecord` 文档
  - [x] SubTask 5.1: 创建 `VedioRecord/cloud-shooting.md`
  - [x] SubTask 5.2: 更新 `README.md`、`shooting-plan.md`、`checklist.md`、`recording-log.md`
- [x] Task 6: 校验并提交推送
  - [x] SubTask 6.1: 运行 `bash -n`、脚本 `--help`、预检失败路径与文档一致性检查
  - [x] SubTask 6.2: 确认未修改 Java/镜头数据/Windows 脚本，提交并推送当前分支

# Task Dependencies
- Task 2 depends on Task 1
- Task 3 depends on Task 1, Task 2
- Task 4 depends on Task 3
- Task 5 depends on Task 1-4
- Task 6 depends on Task 1-5
