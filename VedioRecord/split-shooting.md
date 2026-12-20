# 服务端与客户端拆分拍摄手册

> 对应方案 G：云端只跑服务端，本地或另一台有 GPU 的机器跑采集客户端。  
> 云端不需要 GPU；客户端需要 NVIDIA/OpenGL 和 ffmpeg。素材直接写在本机 `promo/`，不再需要从云端下载大文件。

## 1. 架构

```text
云端 CPU 主机                        本地 GPU 机器
┌──────────────────────┐            ┌──────────────────────┐
│ tools/promo/         │  25565     │ tools/promo/         │
│   run-server.sh      │◄──────────►│   run-pass.sh        │
│ run-server/promo     │  RCON 25575│   (或 run-pass.ps1)  │
└──────────────────────┘            └──────────────────────┘
      世界与区块生成                        OpenGL 渲染 / 编码
```

- 服务端负责世界、区块生成和 RCON；`run-server.sh` 只启动服务端。
- 客户端负责渲染、录制、编码和输出；`--server` / `-Server` 跳过本地服务端，直接连远端。
- 客户端脚本会通过远端 RCON 查询 `list`，找到加入的玩家后自动 `op`、切 spectator、设置 gamerules，再写本地 `run-client/promo-ready.flag`，采集才会开始。

## 2. 云端服务端

在云端 CPU Linux 主机上（建议 8 核以上、16 GB 内存、100 GB 磁盘）：

```bash
git clone https://github.com/XRTispark/IsparkTerrain.git
cd IsparkTerrain

# 只需要 JDK 21 + Python 3，不需要 GPU、Xvfb 或 ffmpeg
sudo apt-get update
sudo apt-get install -y openjdk-21-jdk python3

# 生成 run-server 配置；服务端不需要光影
bash tools/promo/prepare.sh --skip-shader

# 推荐：只监听本机，客户端通过 SSH 隧道访问，不把 25575 暴露到公网
bash tools/promo/run-server.sh --bind 127.0.0.1
```

服务端会先构建、启动 `runServer`，等到日志出现 `Done (` 且 RCON 端口可连接后打印 ready。保持该进程运行；用 `tmux` / `screen` / `nohup` 均可。按 `Ctrl-C` 停止。

如果客户端和服务器在同一内网/私有网络，可以省略 `--bind 127.0.0.1`，改为在云安全组中只放行客户端 IP 访问 `25565`，并且不要放行 `25575`（RCON 走 SSH 隧道）。

## 3. 网络连接

### 推荐：SSH 本地端口转发

在本地 GPU 机器执行（保持终端开着）：

```bash
ssh -N \
  -L 25565:127.0.0.1:25565 \
  -L 25575:127.0.0.1:25575 \
  user@your-cloud-host
```

之后客户端连接 `127.0.0.1:25565`，RCON 使用 `127.0.0.1:25575`。

### 直连（仅限可信内网）

如果确实需要直连，确保云安全组/防火墙只允许客户端 IP 访问 `25565`，并且不要把 `25575` 暴露公网；同时修改 `run-server/server.properties` 的 `rcon.password`，并在客户端命令中传对应的 `--rcon-password` / `-RconPassword`。

## 4. 本地 GPU 客户端

本地机器需要：JDK 21、带 `numpy`/`Pillow` 的 Python、ffmpeg、可用的 GPU OpenGL；Linux 还需要 `xvfb-run`。先执行一次 `prepare.sh` 获取光影和客户端配置。

### Linux 客户端

```bash
bash tools/promo/prepare.sh

# 通过 SSH 隧道连接云端服务端
bash tools/promo/run-pass.sh --pass 16x9 --server 127.0.0.1:25565

# 后续 pass 可跳过构建
bash tools/promo/run-pass.sh --pass 9x16 --server 127.0.0.1:25565 --skip-build
bash tools/promo/run-pass.sh --pass still16x9 --server 127.0.0.1:25565 --skip-build
bash tools/promo/run-pass.sh --pass still9x16 --server 127.0.0.1:25565 --skip-build
```

### Windows 客户端

```powershell
.\tools\promo\prepare.ps1

.\tools\promo\run-pass.ps1 -Pass 16x9 -Server 127.0.0.1:25565
.\tools\promo\run-pass.ps1 -Pass 9x16 -Server 127.0.0.1:25565 -SkipBuild
```

常用参数：

| 参数（Linux / Windows） | 默认 | 说明 |
|---|---|---|
| `--server HOST:PORT` / `-Server HOST:PORT` | 空 | 连接已运行的服务端，不启动本地服务端 |
| `--rcon-host` / `-RconHost` | 从 `--server` 推导 | 远端 RCON 主机 |
| `--rcon-port` / `-RconPort` | `25575` | 远端 RCON 端口 |
| `--rcon-password` / `-RconPassword` | `promo` | 远端 RCON 密码 |
| `--vanilla` / `-Vanilla` | 关 | 原版渲染兜底 |
| `--skip-build` / `-SkipBuild` | 关 | 跳过 Gradle 构建 |

## 5. 注意事项

- `--server` / `-Server` 不能与 `--local` / `-Local` 同时使用。
- 服务端必须先完成 `prepare.sh --skip-shader` 并保持运行；客户端连接前确认 SSH 隧道已建立。
- 客户端输出仍在本地 `promo/clips/<pass>/` 与 `promo/stills/<pass>/`；不需要云端打包下载。
- 远端 RCON 只在采集期间使用；不要把 `25575` 暴露到公网，也不要把密码提交进仓库。
- 网络延迟会影响区块流式加载；如果出现卡区块/等待超时，优先检查 SSH 隧道稳定性和云端带宽，必要时改用同区域云主机或方案 A。
- 服务端 `run-server/promo` 世界会持续保留；如需重新生成，删除该目录后重新运行 `run-server.sh`。
- 同一时间只让一个客户端连接并采集；`run-pass.sh` 的锁只保护本机，不跨机器互斥。
