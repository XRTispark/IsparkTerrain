# 本机自主拍摄宣传素材（IsparkTerrain）执行计划 · rev2

> 目标：在这台机器上无人值守地拍出宣传片用的**视频片段 + 高分辨率静帧**，并附一条 45–60 秒、以 **Youth** 为 BGM 的简约风粗剪。
> 画面路线：**Lumenite Shaders（Modrinth）+ Iris 1.8.8+1.21.4-fabric，失败自动降级原版**。
> 规格：16:9 1920×1080@60、9:16 1080×1920@60、静帧 3840×2160 与 2160×3840。

---

## 1. Summary

不做桌面录屏，改为**直接抓取游戏主帧缓冲**（`glGetTextureImage`），原始 RGBA 通过管道喂给 ffmpeg：

- 窗口可以大于显示器（4K / 竖屏），不受桌面分辨率、其他窗口、任务栏干扰；
- 相机由 `Camera` Mixin 接管，按 **1/60 秒虚拟时钟**推进，输出恒定 60 fps，不受真实帧率抖动影响；
- 玩家只负责加载区块（spectator + 每 10 帧 `/tp` 到相机位），不出现在画面里；
- 每个镜头独立起一个 ffmpeg 进程，直接落 `promo/clips/<pass>/<id>.mp4`，无需事后切分。

镜头从 rev1 的 10 个扩到 **18 个（17 个地形 + 1 个 UI）**，覆盖山系、峰顶、山脊、悬崖、海岸、河口、瀑布、河谷、湖盆、台地、大陆架、海沟、日落、夜景。

交付物（仓库内；视频/音频不入库）：

```
promo/
  shots.json                      # 镜头清单（唯一事实源，入库）
  sites.json                      # probe 选点结果（入库）
  manifest.json                   # 生成：规格/时长/用途（入库）
  edit/edl.json                   # 生成：粗剪时间线与卡点（入库）
  capture/shots.log               # 运行时 START/END/STILL 日志
  clips/16x9/<id>.mp4             # 1920×1080@60
  clips/9x16/<id>.mp4             # 1080×1920@60
  stills/16x9/<id>.png            # 3840×2160
  stills/9x16/<id>.png            # 2160×3840
  music/youth.m4a                 # 从 FLAC 转出的 AAC（不入库）
  IsparkTerrain-rough-cut-1080p60.mp4   # 45–60 s，Youth，简约硬切
```

---

## 2. Current State Analysis

### 2.1 环境（本机实测）

| 项 | 状态 |
|---|---|
| JDK | PATH 无 `java`；`C:\Users\34784\AppData\Roaming\.minecraft\runtime\java-runtime-delta`（OpenJDK 21，含 `javac/javap`） |
| Gradle | `~\.gradle\wrapper\dists\gradle-9.5.1-bin`、`~\.gradle\caches\fabric-loom\1.21.4`（MC jars + mappings 2198-v2 + assets 4041 对象）、Fabric API 与 Loom 插件模块均在 |
| 仓库内缓存 | `toolchain\`、`.gradle-home\`、`build\`、`run\` 全不存在 → 必须 `ISSPARK_USE_GLOBAL_CACHE=1` + 显式 `JAVA_HOME` |
| Python | 系统 3.15 无 numpy/PIL；`C:\Users\34784\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe`（3.12，numpy 2.3.5 + Pillow 12.3.0） |
| ffmpeg | 未安装 → 静态包解压到 `toolchain\ffmpeg\`（`toolchain/` 已 gitignore） |
| 显示/GPU | 交互会话 Session 1；`\\.\DISPLAY1 1920×1080`（Parsec Virtual Display）；GPU `Intel Arc A750`；OpenGL 可用性未验证 |
| 资源 | 内存 23.9 GB，E: 余 90.4 GB |
| BGM | `C:\Users\34784\Downloads\YOUTH - Troye Sivan.flac`（22.0 MB，时长 3:05，已确认存在） |
| 光影 | Modrinth `lumenite-shaders`：最新 `Lumenite-2.29.25-unstable.zip`（11.2 MB），支持 1.21.4；Iris 为 `1.8.8+1.21.4-fabric` |

### 2.2 代码现状

- 客户端仅 [IsparkTerrainClient.java](file:///e:/A%20CODING/IsparkTerrainVedio/src/client/java/com/isspark/terrain/client/IsparkTerrainClient.java)、[CloudHeight.java](file:///e:/A%20CODING/IsparkTerrainVedio/src/client/java/com/isspark/terrain/client/CloudHeight.java)、设置页 4 类、[CloudHeightMixin.java](file:///e:/A%20CODING/IsparkTerrainVedio/src/client/java/com/isspark/terrain/client/mixin/CloudHeightMixin.java)；[issparkterrain.client.mixins.json](file:///e:/A%20CODING/IsparkTerrainVedio/src/client/resources/issparkterrain.client.mixins.json) 的 `client` 只有 1 项。
- `build.gradle` 无 `loom.runs` 自定义，run 目录默认 `run/`。
- 现有图片全部来自离线 [render_eye.py](file:///e:/A%20CODING/IsparkTerrainVedio/tools/render_eye.py)（色块、无材质/光照/云），不适合做宣传片素材。

### 2.3 需构建后 `javap` 实读确认的 API

| 用途 | 预期（Mojang 映射 1.21.4） |
|---|---|
| 主帧缓冲 | `Minecraft.getMainRenderTarget()`、`RenderTarget.getColorTextureId()` |
| 帧读取兜底 | LWJGL `GL45.glGetTextureImage(int,int,int,int,ByteBuffer)` |
| 窗口 | `Minecraft.getWindow()` → `Window.getWindow()`；`GLFW.glfwGetFramebufferSize` |
| 相机 | `Camera.setup(BlockGetter,Entity,boolean,boolean,float)`、`setPosition(double,double,double)`、`setRotation(float,float)` |
| 隐藏 HUD | `Minecraft.options.hideGui` |

---

## 3. Decisions

| 编号 | 决策 | 理由 |
|---|---|---|
| D1 | 采集 = **GL 帧缓冲 + ffmpeg rawvideo 管道**，不用 gdigrab/ddagrab | 4K/竖屏窗口可超出屏幕；不受焦点、其他窗口、桌面合成影响 |
| D2 | **虚拟时钟** 1/60 每帧，输出恒 60 fps | 真实帧率不足时成片仍平滑、可复现 |
| D3 | 光影 = **Lumenite**（Modrinth，pin `Lumenite-2.29.25-unstable.zip`）+ Iris 1.8.8；启动异常自动降级原版重跑 | 满足指定光影；unstable 版本有风险，故做两级兜底（上一个稳定版 → 原版） |
| D4 | 相机由 `Camera` Mixin 覆盖；玩家 spectator + 每 10 帧 `/tp` | 区块围绕相机加载，玩家不入画，无需逐帧发包 |
| D5 | 世界固定 `seed 12345`、`level-name=promo`；专用服务器 + `--quickPlayMultiplayer` 自动进服；`run/ops.json` 离线 UUID 授权命令 | 无人值守、可复现 |
| D6 | 采集代码在 `src/client`，`-Dissparkterrain.capture=<shots.json>` 开启；未设置时零行为变化；不新增编译依赖 | 不改变发布行为 |
| D7 | 每镜头一个 ffmpeg 进程直出 mp4 | 免切分，单镜头失败不拖累全局 |
| D8 | `promo/` 白名单入库：只留 `shots.json` / `sites.json` / `manifest.json` / `edit/edl.json` | 二进制体积 |
| D9 | 粗剪：**Youth**（本地 FLAC）→ AAC；**卡点硬切**、极简文字卡、无花哨转场；45–60 s | 用户指定 BGM 与"简约"风格 |
| D10 | 不新增离线 `render_eye` 出图 | 4K 游戏内静帧质量更高 |
| D11 | 竖屏同机位、`fov` +12° | 竖屏垂直 FOV 更窄，避免主体被裁 |
| D12 | 选点规则化：probe CSV → `pick-sites.py` 依规则产出 10 类地形锚点，无解时回落固定锚点 | "更多机位"必须可复现，不能手挑 |

---

## 4. Proposed Changes

### 4.1 `tools/promo/env.ps1`（新增）

导出 `JAVA_HOME`（优先 `toolchain\java-runtime-delta`，否则 MC 运行时）、`ISSPARK_USE_GLOBAL_CACHE=1`、`$FFMPEG`、`$PY`（DSH Python 3.12）。其余脚本 dot-source。

### 4.2 `tools/promo/prepare.ps1`（新增）

1. ffmpeg 静态包（gyan.dev essentials，失败换 BtbN）→ `toolchain\ffmpeg\`，断言 `ffmpeg -version`。
2. 从 Modrinth 下载：
   - Iris：`/v2/project/iris/version?game_versions=["1.21.4"]&loaders=["fabric"]` → 取 `1.8.8+1.21.4-fabric`
   - Lumenite：`/v2/project/lumenite-shaders/version` → 取 `Lumenite-2.29.25-unstable.zip`，落 `run/shaderpacks/`
   - 版本写入 `gradle.properties`（`iris_version=1.8.8+1.21.4-fabric`）并记 `promo/assets.lock.json`
3. 写运行配置（`run/` 已 gitignore）：
   - `run/eula.txt`：`eula=true`
   - `run/server.properties`：`online-mode=false`、`enforce-secure-profile=false`、`level-name=promo`、`level-seed=12345`、`spawn-protection=0`、`allow-flight=true`、`view-distance=12`、`simulation-distance=10`、`max-tick-time=-1`、`sync-chunk-writes=false`
   - `run/options.txt`：`fullscreen:false`、`pauseOnLostFocus:false`、`maxFps:120`、`renderDistance:12`、`simulationDistance:10`、`bobView:false`、`fov:0.0`、`guiScale:2`、`gamma:1.0`
   - `run/config/iris.properties`：`shaderPack=Lumenite-2.29.25-unstable.zip`、`enableShaders=true`
4. 首次启动后从 `run/logs/latest.log` 抓 `Setting user: <name>`，用离线 UUID（MD5 v3：`UUID.nameUUIDFromBytes("OfflinePlayer:"+name)`）写 `run/ops.json`（`level:4`）。脚本幂等。

### 4.3 Java：采集模块（`src/client/java/com/isspark/terrain/client/capture/`）

| 文件 | 职责 |
|---|---|
| `CaptureConfig` | 系统属性 `issparkterrain.capture`、`.pass`、`.out`、`.vanilla`；未开启直接短路 |
| `ShotList` | Gson 解析 shots.json：`passes` / `defaults` / `shots[]`（`id/type/duration/time/weather/fov/fovOffset/keyframes[{t,pos,yaw,pitch}]/stillAt`）/ `stills[]` |
| `CaptureDirector` | 状态机 `WARMUP → RUNNING → DONE`；每帧推进虚拟时钟、算姿态、驱动 `FrameSink`；结束写 `done.flag` 与 `shots.log` |
| `FrameSink` | 起 ffmpeg：`-f rawvideo -pixel_format rgba -video_size WxH -framerate 60 -i - -vf vflip -c:v libx264 -preset veryfast -crf 16 -pix_fmt yuv420p <out>.mp4`；后台线程写 stdin；`grabStill()` 用 ImageIO 写 PNG；帧尺寸以 `glfwGetFramebufferSize` 实测写入日志 |
| `CameraRig` | Catmull-Rom 位置 + 角度最短弧 + 平滑起停 |
| `CapturePose` | `static volatile` 相机位姿 |
| `GuiShot` | 无世界镜头：`setScreen(new IsparkTerrainConfigScreen(null))`，等 N 帧后抓图 |

接线：`IsparkTerrainClient.onInitializeClient()` 末尾 `CaptureBootstrap.register()`；每帧在 `WorldRenderEvents.END`（世界已渲染、GUI 未画）回调。

进服后一次性指令：`gamemode spectator`、`gamerule doDaylightCycle false`、`doWeatherCycle false`、`doMobSpawning false`、`randomTickSpeed 0`、`doFireTick false`、`time set <t>`、`weather clear`、`forceload add <包围盒+64>`。

### 4.4 Java：Mixin

新增 `src/client/java/com/isspark/terrain/client/mixin/CameraPoseMixin.java`：

```java
@Mixin(Camera.class)
public class CameraPoseMixin {
    @Inject(method = "setup", at = @At("TAIL"))
    private void issparkterrain$applyCapturePose(BlockGetter level, Entity entity,
            boolean detached, boolean thirdPersonReverse, float partialTick, CallbackInfo ci) {
        if (!CapturePose.active) return;
        Camera self = (Camera) (Object) this;
        self.setPosition(CapturePose.x, CapturePose.y, CapturePose.z);
        self.setRotation(CapturePose.yaw, CapturePose.pitch);
    }
}
```

同步在 [issparkterrain.client.mixins.json](file:///e:/A%20CODING/IsparkTerrainVedio/src/client/resources/issparkterrain.client.mixins.json) 的 `client` 数组加 `"CameraPoseMixin"`；并更新 `tools/check_mixins.py` 的期望数量（1 → 2）。

### 4.5 `tools/promo/pick-sites.py` + `promo/sites.json`（新增）

输入 `build/promo/heightmap.csv`（`heightmap_probe.py --seed 12345 --grid 96 --spacing 128 --origin -6144 --csv ...`），输出 10 类锚点：

| 锚点 | 规则（网格 128 格） |
|---|---|
| `peak` | `surface` 最大格中心；距原点 ≤6144 |
| `crest` | `surface ≥ p99` 且 5×5 局部起伏 ≥120 的格中，距 `peak` 最近的 |
| `cliff` | 陆地格中 5×5 起伏最大者 |
| `coast` | 陆地格（`surface ≥ sea-2`）且邻格 `surface < sea-20`，取靠近 `(-3178,-4458)` 者 |
| `river` | `sea-25 ≤ surface ≤ sea+5` 且四周均为陆地，坡度中等的格 |
| `mouth` | 邻接海洋且海洋深度 < −60 的河口格 |
| `lake` | 3×3 局部最低、`sea+10 ≤ surface ≤ sea+80`、邻格高出 ≥30 |
| `plateau` | `sea+250 ≤ surface ≤ sea+450` 且 5×5 内起伏 ≤2 的大片格 |
| `shelf` | `−120 ≤ surface ≤ −40` 且 1024 格内有海洋 |
| `trench` | `surface` 最小格 |

每条规则都写 `fallback` 固定坐标（已知锚点：`(-3178,172,-4458)`、瀑布 `(2936,166,-484)`、出生点 `(30,166,13)`），任何规则无解时用回落值并在 `sites.json` 标 `"fallback": true`。

### 4.6 `tools/promo/shots.json`（新增，18 个镜头）

每个镜头：`id / duration / time / weather / fov / fovOffset / keyframes[{t,pos:[x,y,z],yaw,pitch}] / stillAt`。`pos` 在步骤 2 由 `sites.json` 代入并**冻结为字面量**。

| id | 时长 | 机位与运动 | time | 天气 | 地形看点 |
|---|---|---|---|---|---|
| `01-hero-sunrise` | 12 s | 云下高空 `y≈900` 向山脊俯冲并前推 240 格 | 0 | clear | 日出 + 山系全貌（开场） |
| `02-peak-orbit` | 10 s | 绕 `peak` 半径 220，`y=峰顶+60`，yaw 0→360 | 3000 | clear | 高度与峰形 |
| `03-peak-climb` | 10 s | 山脚垂直拉升到 `峰顶−20` | 1000 | clear | 垂直 2048 容器 |
| `04-cloud-dive` | 8 s | `y 1150 → 960` 穿云（云高 1024） | 1500 | clear | 云层/高度感 |
| `05-ridge-traverse` | 12 s | 沿 `crest` 低空前进 300 格，`y=地表+40` | 2000 | clear | 山脊连续性与悬垂 |
| `06-cliff-profile` | 10 s | `cliff` 正侧向横移 120 格 | 4000 | clear | 陡崖剖面、岩层 |
| `07-coast-cliff` | 10 s | 已知锚点海岸崖壁贴海横移 80 格 | 2400 | clear | 海崖与浅海 |
| `08-shore-skim` | 8 s | 贴水面 3 格掠过 `coast` 海岸线 | 1200 | clear | 海岸细节/水反 |
| `09-waterfall` | 8 s | 正对瀑布 `(2936,-484)`，`y 150 → 85` | 3000 | rain | 瀑布与水雾 |
| `10-river-canyon` | 10 s | 沿 `river` 河谷 `y=地表+35` 跟随 160 格 | 6000 | clear | 刻槽河与峡谷 |
| `11-river-mouth` | 10 s | 从 `mouth` 向海推进 140 格 | 2400 | clear | 河口/三角洲 |
| `12-lake-basin` | 10 s | 绕 `lake` 半圈（r=90，`y=湖面+45`） | 4000 | clear | 盆地湖与封闭地形 |
| `13-plateau-steps` | 10 s | `plateau` 横移 140 格，平视台地边缘 | 3000 | clear | 阶梯台地 |
| `14-ocean-shelf` | 10 s | `shelf` 水下 `y=-70` 前推 120 格 | 2000 | clear | 大陆架/海床材质 |
| `15-ocean-trench` | 8 s | `trench` 上方 `y=-120 → -300` 下降 | 2000 | clear | 海沟深度 |
| `16-sunset-ridge` | 12 s | `peak` 山脊广角缓推 100 格 | 12800 | clear | 日落暖调 |
| `17-night-stars` | 8 s | `peak` 静止缓推，星空 | 18000 | clear | 夜景/星空 |
| `18-config-ui` | 6 s | 设置页 GUI（无世界） | — | — | 功能 b-roll |

静帧：17 个世界镜头各 1 张（`stillAt` 取镜头中段）+ `18-config-ui` 1 张，共 18 张 × 2 规格（16:9 3840×2160、9:16 2160×3840）。

### 4.7 `build.gradle` / `gradle.properties`（小改）

```gradle
repositories { maven { url "https://api.modrinth.com/maven" } }

dependencies {
    // 仅开发运行时；Iris 声明 environment=client，专用服务器不会加载
    modRuntimeOnly "maven.modrinth:iris:${project.iris_version}"
}
```

`gradle.properties`：`iris_version=1.8.8+1.21.4-fabric`。

### 4.8 `tools/promo/run-pass.ps1`（新增，编排）

`-Pass 16x9|9x16|still`：

1. `env.ps1`；首次 `gradlew.bat build --no-daemon`。
2. 后台 `gradlew.bat runServer --no-daemon`，轮询 `run/logs/latest.log` 的 `Done (`（180 s 超时）。
3. 前台 `gradlew.bat runClient --no-daemon --args="--width <W> --height <H> --quickPlayMultiplayer 127.0.0.1:25565"`，JVM 参数 `-Dissparkterrain.capture=... -Dissparkterrain.capture.pass=<pass>`。
4. 轮询 `promo/capture/done.flag` → 停客户端、停服务器。
5. 日志出现 `Iris` 报错 / `Failed to load shader` → 先换 Lumenite 上一稳定版重跑一次；仍失败则 `-Dissparkterrain.capture.vanilla` 重跑，并在 `shots.log` 头部记录降级。

### 4.9 `tools/promo/beat_grid.py`（新增，卡点）

1. `ffmpeg -i "C:\Users\34784\Downloads\YOUTH - Troye Sivan.flac" -ac 1 -ar 22050 -f f32le -` → numpy。
2. 频谱通量（STFT 1024/hop 512）→ 峰值拾取（最小间隔 0.25 s）→ 自相关估 BPM → 生成节拍表。
3. 输出 `promo/music/beats.json`（BPM、beat_times、建议选段起点：取第 2 段副歌前 8 拍）。
4. BPM 置信度低时退回"4 s 一切"的固定网格，并在 `edl.json` 标 `"grid":"fixed"`。
5. 音频转码：`ffmpeg -i <flac> -c:a aac -b:a 192k promo/music/youth.m4a`。

### 4.10 `tools/promo/make-cut.ps1` + `manifest.ps1`（新增）

- `manifest.ps1`：`ffprobe` 扫描 `promo/clips/*/*.mp4`、`promo/stills/*/*.png`，生成 `promo/manifest.json`（`id/pass/w/h/fps/duration/bytes/purpose`），并断言规格。
- `make-cut.ps1`：
  - 选段：`01 / 05 / 06 / 09 / 12 / 13 / 16 / 17` 共 8 段（覆盖不同地形），按节拍硬切，每段 4–6 s；
  - 开头 2.5 s 文字卡 `IsparkTerrain`，结尾 2.5 s `Y=1536 · 2048 blocks`（`drawtext` + `C:\Windows\Fonts\msyh.ttc`，缺失则纯黑卡）；细衬线、居中、无动画（简约）；
  - 音频：`youth.m4a` 取 `beats.json` 建议起点，`loudnorm=I=-16`，`-shortest`；
  - 输出 `promo/IsparkTerrain-rough-cut-1080p60.mp4`（H.264 + AAC，45–60 s），并写 `promo/edit/edl.json`（每个切点的源文件、入点、出点、对应 beat 序号）。

### 4.11 `.gitignore`（改）

```
# Promo capture output (large binaries)
promo/*
!promo/shots.json
!promo/sites.json
!promo/manifest.json
!promo/edit/
!promo/edit/edl.json
```

`run/`、`toolchain/` 已有条目。

### 4.12 文档（小改）

在 [DEVELOPMENT.md](file:///e:/A%20CODING/IsparkTerrainVedio/docs/DEVELOPMENT.md) 新增「素材采集」一节：`tools/promo/` 用法、`-Dissparkterrain.capture` 语义、"帧缓冲直读 + 虚拟时钟 60 fps"口径、发布行为不受影响。

---

## 5. Implementation Order

1. **环境闸门**：`env.ps1` → `gradlew build` 成功；`runClient` 起窗 90 s，日志确认 GLFW/OpenGL（失败按 R1 处理）。
2. **选点**：`printProbeClasspath` → `heightmap_probe.py` → `pick-sites.py` → 把锚点写死进 `promo/shots.json`（同时校验每个机位在地表以上/预期水下）。
3. **采集骨架**：`CaptureConfig/ShotList/CapturePose/CameraRig/FrameSink/CaptureDirector/GuiShot` + `CameraPoseMixin` + 接线 + mixins.json + `check_mixins.py`。
4. **单镜头验证（原版）**：`01-hero-sunrise@16x9`，确认无 HUD、无空洞、mp4 规格正确。
5. **光影**：`prepare.ps1` 装 Iris + Lumenite → 同镜头复拍对比；确认水下/夜晚/雨天的 Lumenite 表现；异常按 D3 降级。
6. **全量 16:9 → 全量 9:16 → 静帧 pass**（4K 与竖屏）。
7. **卡点 + 粗剪**：`beat_grid.py` → `make-cut.ps1` → `manifest.ps1`。
8. **验收**（§6）→ 收尾：`git status` 只含源码/脚本/清单。

---

## 6. Verification

```powershell
# 0) 工程
.\gradlew.bat build --no-daemon
& $PY tools\check_mixins.py            # 期望 2 个客户端 mixin 注入点全部 remap
& $PY tools\smoke.py --skip-expand
# jar 内含 capture 包
& $PY -c "import zipfile;print([n for n in zipfile.ZipFile('build/libs/issparkterrain-0.8.0.jar').namelist() if '/capture/' in n])"

# 1) 视频规格（逐文件）
ffprobe -v error -select_streams v:0 -show_entries stream=width,height,r_frame_rate -show_entries format=duration -of csv=p=0 promo\clips\16x9\01-hero-sunrise.mp4
# 期望 1920,1080,60/1；duration 与 shots.json 差 ≤0.2 s

# 2) 静帧规格
& $PY -c "from PIL import Image;print(Image.open('promo/stills/16x9/01-hero-sunrise.png').size)"   # (3840,2160)
& $PY -c "from PIL import Image;print(Image.open('promo/stills/9x16/01-hero-sunrise.png').size)"   # (2160,3840)

# 3) 画面自检：每镜头首/中/尾三帧拼图
ffmpeg -i promo\clips\16x9\05-ridge-traverse.mp4 -vf "select='eq(n,0)+eq(n,300)+eq(n,600)',tile=3x1" -frames:v 1 build\promo\check-05.png

# 4) 粗剪
ffprobe -v error -show_entries format=duration -of csv=p=0 promo\IsparkTerrain-rough-cut-1080p60.mp4   # 45–60
ffprobe -v error -select_streams a:0 -show_entries stream=codec_name,duration -of csv=p=0 promo\IsparkTerrain-rough-cut-1080p60.mp4
ffmpeg -i promo\IsparkTerrain-rough-cut-1080p60.mp4 -vf blackdetect=d=0.4 -f null - 2>&1 | Select-String black

# 5) 卡点一致性
& $PY tools\promo\check_edl.py promo\edit\edl.json promo\music\beats.json   # 每个切点与最近 beat 偏差 ≤40 ms
```

人工抽查：无 HUD/准星/窗口边框；无未加载区块；无穿地/穿模；云雾不遮死主体；水下画面不浑浊到看不清；日落/夜景色温符合 Lumenite 观感。

---

## 7. Risks & Fallbacks

| 编号 | 风险 | 兜底 |
|---|---|---|
| R1 | Parsec 虚拟显示器上 GLFW/OpenGL 起不来 | 立即停止并报告 `latest.log` 的 GL 段；接真实显示器重跑或换机器，不用离线图冒充 |
| R2 | `Camera#setup` / `getMainRenderTarget` / `getColorTextureId` 映射不同 | 构建后 `javap` 实读校正；帧读取始终有 LWJGL `GL45.glGetTextureImage` 兜底 |
| R3 | 4K 窗口被系统钳制 | 降 2560×1440，`manifest.json` 标 `resolutionFallback`，不放大冒充 |
| R4 | Lumenite 为 `unstable` 构建，崩溃/花屏 | 依次尝试：上一稳定版 → 原版；降级写入 `shots.log` |
| R5 | 相机过快导致区块空洞 | 预热 60 帧 + `forceload` 包围盒 + 单镜头位移 ≤300 格；空洞镜头降速重拍 |
| R6 | 编码跟不上 | 虚拟时钟保证 60 fps；必要时 `renderDistance=8`、关动态阴影 |
| R7 | 服务器/客户端认证或快速加入失败 | `online-mode=false` + 离线 UUID ops；再失败改单人世界（`run/promo` → `run/saves/promo`，改 `level.dat` 允许命令） |
| R8 | Modrinth/ffmpeg 下载被拦 | ffmpeg 换 BtbN；Iris 换 Modrinth maven；光影缺失则原版（已授权降级） |
| R9 | BGM 版权 | 仅本机粗剪使用，文件不复制进仓库、不随素材分发；发布前需你自行确认授权 |
| R10 | 卡点检测不准 | 退回 4 s 固定网格，`edl.json` 标 `grid:"fixed"`，不影响画面质量 |

---

## 8. Assumptions

- 允许联网下载 ffmpeg、Iris、Lumenite，且允许把 Iris 作为 `modRuntimeOnly`（不进 jar）。
- 允许在 `src/client` 加默认关闭的采集代码，并写 `run/` 下的 `server.properties`/`eula.txt`/`ops.json`（`run/` 已 gitignore）。
- BGM 使用本机 `C:\Users\34784\Downloads\YOUTH - Troye Sivan.flac`，只做本机粗剪；`promo/music/` 不入库。
- 发布 jar 行为不变：未设置 `-Dissparkterrain.capture` 时采集链路完全短路。
- 最终选片由人完成；本计划只保证技术规格、镜头覆盖与可复现性。
