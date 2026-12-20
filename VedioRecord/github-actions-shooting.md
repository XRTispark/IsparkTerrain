# GitHub Actions 云端拍摄手册

> 对应方案 E：GitHub Actions / CI。  
> 工作流文件：`.github/workflows/cloud-shooting.yml`。  
> 托管 runner 只做预检与脚本冒烟；正式 GPU 采集使用自托管 GPU runner。

## 1. 两种运行模式

| 模式 | Runner | 用途 | 是否正式成片 |
|---|---|---|---|
| `smoke` | `ubuntu-latest`（GitHub 托管） | 校验脚本语法、预检、软件 OpenGL、配置生成、打包 | 否 |
| `gpu-capture` | `[self-hosted, linux, x64, gpu]` | 在 NVIDIA GPU Linux 主机上执行正式 pass | 是 |

托管 runner 没有 GPU，不能用于正式 4K/Lumenite 采集；`smoke` 只验证流程不产出成片。

## 2. 自动触发的托管冒烟

以下变更会自动触发 `smoke` job：

- `.github/workflows/cloud-shooting.yml`
- `tools/promo/**`
- `VedioRecord/**`

`smoke` 会执行：

1. `python3 tools/smoke.py --skip-expand`
2. 所有 `tools/promo/*.sh` 的 `bash -n`
3. `bash tools/promo/check-cloud.sh --allow-software --min-free-gb 1`
4. `bash tools/promo/prepare.sh --skip-shader`
5. `bash tools/promo/package-output.sh --out /tmp/ispark-promo-smoke.tar.gz`
6. 上传预检日志 `cloud-preflight-log-<run-id>`

## 3. 自托管 GPU runner 准备

在云端 NVIDIA GPU Linux 主机上准备：

- Ubuntu 22.04 / 24.04 x86_64
- NVIDIA 驱动，`nvidia-smi` 正常
- JDK 21、Python 3、ffmpeg（含 `libx264`）
- `xvfb`、`xauth`、`mesa-utils`、`libgl1-mesa-dri`
- `xvfb-run -a -s "-screen 0 1920x1080x24 +extension GLX +render -noreset" glxinfo -B` 显示 NVIDIA 渲染器
- 建议 8+ vCPU、16 GB+ 内存、100 GB+ 磁盘

在 GitHub 仓库 **Settings → Actions → Runners** 添加 self-hosted runner，并确保 runner 带有 `gpu` 标签（默认标签通常包含 `self-hosted`、`linux`、`x64`）。建议以服务方式运行，并只把该 runner 用于可信的 `workflow_dispatch` 任务。

> 安全提示：不要把带 GPU 的 self-hosted runner 暴露给不可信的 fork PR。本工作流的 `gpu-capture` 只在 `workflow_dispatch` 且 `mode=gpu-capture` 时运行。

## 4. 触发拍摄

使用 GitHub CLI：

```bash
# 只跑托管冒烟
gh workflow run cloud-shooting.yml -f mode=smoke

# 正式单 pass
gh workflow run cloud-shooting.yml \
  -f mode=gpu-capture \
  -f pass=16x9

# 四个 pass 全拍（首个 pass 构建，后续自动 --skip-build）
gh workflow run cloud-shooting.yml \
  -f mode=gpu-capture \
  -f pass=all \
  -f timeout_minutes=180

# 查看运行
gh run list --workflow cloud-shooting.yml
gh run watch <run-id>
```

也可以在 GitHub Actions 页面选择 `cloud-shooting` → **Run workflow** 手动填写参数。

### 输入参数

| 参数 | 默认 | 说明 |
|---|---|---|
| `mode` | `smoke` | `smoke` 或 `gpu-capture` |
| `pass` | `all` | `all`、`16x9`、`9x16`、`still16x9`、`still9x16` |
| `vanilla` | `false` | 强制原版渲染器；为 `true` 时跳过 Lumenite 下载 |
| `local` | `false` | 使用 `run-server/promo` 复制的单人世界；要求该世界已存在 |
| `skip_build` | `false` | 跳过 `gradlew build`；`all` 模式仅首个 pass 自动构建 |
| `timeout_minutes` | `120` | 每个 pass 的超时分钟数 |

注意：`local=true` 首次使用前需要先在 runner 上跑过一次默认服务端模式生成 `run-server/promo`；否则 `run-pass.sh` 会报错。`vanilla=true` 适合 Iris/Lumenite 异常时降级。

## 5. 产物下载

GPU 采集完成后，工作流上传：

- `ispark-promo-<run-id>`：`VedioRecord/exports/ispark-promo-<run-id>.tar.gz`
- `capture-logs-<run-id>`：预检日志、`shots.log`、客户端/服务端日志

使用 GitHub CLI 下载：

```bash
mkdir -p VedioRecord/exports
gh run download <run-id> -n ispark-promo-<run-id> -D VedioRecord/exports/
```

也可以在 Actions 运行页面下载 artifact。

> GitHub Artifacts 有配额和单文件大小限制。若 4K 素材包过大或上传失败，可在 GPU runner 的仓库目录直接执行 `bash tools/promo/package-output.sh`，再用 `scp` / `rsync` 手工下载；日志仍可通过 `capture-logs-*` 获取。

## 6. 运行细节与限制

- GPU job 的 `actions/checkout` 设置了 `clean: false`，用于保留 `run-server/promo` 世界和 Gradle 缓存；不要手动删除 runner 上的这些目录，除非需要重新生成世界。
- `check-cloud.sh` 在 GPU job 中是严格模式，缺少 NVIDIA GPU/硬件 OpenGL 会直接失败。
- 工作流使用 `concurrency: cloud-shooting-<ref>`，同一分支不会并行跑两个拍摄任务。
- job 超时 360 分钟；四个 pass 若单 pass 超时较长，建议拆分多次 `workflow_dispatch`。
- BGM 和原始素材不要提交进仓库；云端拍摄仍按“云端暂存、打包后下载”处理。
- 自托管 runner 上的 `VedioRecord/exports/` 会保留历史压缩包，请定期清理，避免占满磁盘。
