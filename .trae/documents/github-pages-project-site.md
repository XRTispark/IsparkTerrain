# IsparkTerrain GitHub Pages 单页项目主页

## 1. 摘要

为 `XRTispark/IsparkTerrain` 创建一个中文单页项目主页，通过 GitHub Actions 发布到 GitHub Pages：

- 目标地址：`https://xrtispark.github.io/IsparkTerrain/`（最终以 Pages API 返回的 `html_url` 为准）
- 形式：纯静态 `site/index.html` + CSS + 原生 JS，无 npm / 无构建步骤
- 内容：Hero、v1.0.0 地形特性、JSON 参数示例、截图画廊、下载、兼容性、文档入口
- 部署：新增 `.github/workflows/pages.yml`，`upload-pages-artifact` 上传 `site/`，`deploy-pages` 发布
- 已确认：仓库当前未启用 Pages（`gh api repos/XRTispark/IsparkTerrain/pages` 返回 404）

## 2. 现状分析

| 项 | 现状 |
|---|---|
| 远端 | `https://github.com/XRTispark/IsparkTerrain`（public） |
| 默认分支 | `main`，当前指向 `750c20c`（v0.8.0 快照） |
| 当前工作分支 | `trae/agent-CdgoJa`，与 `origin/main` 同一提交 |
| 最新 Release | `v1.0.0`（2026-12-13，来自 `trae/agent-3Im7Jp`，不是 local main） |
| 现有 Actions | `build.yml`（push main / PR）、`release.yml`（tag `v*`） |
| 站点相关文件 | 没有 `site/`、`package.json`、Jekyll/MkDocs 配置；Pages API 404 |
| 可用图片 | `docs/img/` 共 10 张：480×270 游戏截图、384×384 俯视图、384×800 垂直切片 |
| 文档 | `README.md` 25 KB；`docs/HEIGHTMAP-GENERATOR.md`、`COMPAT.md`、`DEVELOPMENT.md`、`OPEN-GAPS.md` 均已存在 |
| 许可证 | MIT，Copyright (c) 2026 Ispark |

结论：没有现成站点可复用。`docs/img` 是唯一视觉素材，分辨率偏低，因此主页视觉以**程序化地形等高线 SVG**为主，截图放在画廊中按原生尺寸展示，避免放大后像素化。

## 3. 设计与内容（决策完成）

### 3.1 视觉方向

关键词：**深色地形图 / 勘探手册 / 石灰岩与铜色**。不使用通用紫色渐变、玻璃拟态或大圆角卡片堆叠。

CSS 变量固定为：

```css
--ink: #0a0f0c;
--ink-2: #101712;
--panel: #141c16;
--line: rgba(238, 233, 219, 0.14);
--paper: #eee9db;
--muted: #9fae9f;
--ochre: #d0a45f;
--moss: #7fa889;
--max: 1180px;
--radius: 14px;
```

- 字体：标题 `Georgia, "Noto Serif SC", "Songti SC", serif`；正文 `"Noto Sans SC", "PingFang SC", "Microsoft YaHei", system-ui, sans-serif`；标签/代码 `ui-monospace, "SFMono-Regular", Consolas, monospace`。不加载外部字体。
- 背景：`--ink` 底色 + 两层 `radial-gradient` 光晕 + 内联 SVG 等高线纹理；不使用大图背景。
- 每个 section 使用等宽小标签（如 `01 / TERRAIN`）+ 衬线大标题 + 细分隔线。
- Hero 右侧是一张“海拔剖面”SVG 卡片：层叠等高线、`Y=1536` / `Y=165` / `Y=-512` 标尺，线条用 CSS `stroke-dashoffset` 入场动画（`prefers-reduced-motion` 时关闭）。
- 响应式断点：`1100px`、`800px`、`560px`；移动端单列，Hero 先文字后剖面卡片。
- 动效：`IntersectionObserver` 给 `.reveal` 加 `is-visible`（位移 16px + 淡入 500ms）；不劫持滚动。

### 3.2 页面结构（`site/index.html`）

1. **Skip link + 顶部导航**
   - 左侧等高线图标 + `IsparkTerrain`
   - 链接：`特性` `引擎` `画廊` `下载` `兼容` `文档`
   - 右侧 `GitHub` 按钮；移动端汉堡按钮，`aria-expanded` 切换。
2. **Hero（`id="top"`）**
   - Eyebrow：`MINECRAFT 1.21.4 · FABRIC`
   - H1：`把世界，抬到 2048 格。`
   - 副标题：`IsparkTerrain 用完全自定义的高度图 ChunkGenerator 重塑主世界：山系、悬崖悬垂、盆地湖、高原阶梯与完整海洋剖面，全部由 JSON 参数驱动。`
   - 主按钮：`下载最新版`（`data-download`，默认 `https://github.com/XRTispark/IsparkTerrain/releases/latest`）
   - 次按钮：`浏览源码`
   - 数据条：`2048` 世界高度 / `1536` 世界顶 Y / `1477` 默认最高峰 / `53` 主世界群系
3. **特性（`id="features"`）**
   - 标题：`不是把山拉高，而是重新造山。`
   - 8 张卡片（内联 SVG 线性图标）：
     | 标题 | 文案 |
     |---|---|
     | 山系与山脊 | range mask 把山峰连成山脉，crest 叠加尖锐山脊，foothill 形成宽缓山麓。 |
     | 悬崖悬垂 | 山顶 56 格用 3D 密度重算，岩檐可以在崖壁上向外悬出。 |
     | 高山垂直带 | 林线、岩线、雪线分层；高处自动 stamp `snowy_slopes` / `stony_peaks` / `frozen_peaks`。 |
     | 平原与丘陵 | 平坦度噪声压平高频起伏，丘陵带加入域扭曲，形成连续圆润的低地。 |
     | 盆地与湖 | 低频凹陷 + 平底；湖面水位保证低于盆地原始边缘，不越过周边地形。 |
     | 高原阶梯 | 抬升面 + 窄边缘 + 阶梯量化，得到平顶、陡坎和层状台地。 |
     | 完整海洋剖面 | 大陆架 → 大陆坡 → 深海平原 → 洋中脊/海山 → 海沟，一次生成。 |
     | 海床材质 | 按深度铺沙、砾石、深板岩；海沟底部钳制在岩浆面以上。 |
4. **引擎（`id="engine"`）**
   - 标题：`一个 JSON，整个世界。`
   - 左：三段要点
     - `HeightmapChunkGenerator`：地形、气候、表层共用同一列模型。
     - `overworld.json`：容器、大陆、山脉、低地、海洋、河流、洞穴、表层均可调。
     - 旧存档兼容：新字段缺省关闭，legacy 9216 列逐格 `exact 100%`。
   - 右：可复制 JSON 代码块，内容固定为：
     ```json
     {
       "min_y": -512,
       "height": 2048,
       "sea_level": 165,
       "landform": {
         "mountains": { "enabled": true, "peak_amplitude": 520.0 },
         "oceans": { "enabled": true, "shelf_depth": -70.0 }
       }
     }
     ```
   - 代码块右上角 `复制` 按钮，`aria-live="polite"` 提示复制结果。
   - 下方 3 个指标：`p50 89` / `p90 600` / `p99 974`（v1.0.0，seed 12345，96×96@128）。
5. **画廊（`id="gallery"`）**
   - 标题：`从海平面到世界顶。`
   - 6 张卡片，使用 `docs/img` 拷贝到 `site/assets/img/` 的原图：
     | 文件 | 说明 |
     |---|---|
     | `v1-eye-flyover.png` | 高空俯瞰：山系与海岸线 |
     | `v1-eye-cliff.png` | 海岸悬崖与浅海 |
     | `v1-eye-water.png` | 海面与近岸地形 |
     | `v1-top.png` | 俯视地图：大陆与群岛 |
     | `v1-slice.png` | 垂直剖面：2048 格容器 |
     | `p3-flyover.png` | 早期版本飞行视角 |
   - 图片按原生尺寸展示（`max-width: 100%`，`image-rendering: pixelated`），点击打开 `<dialog id="lightbox">`，Esc / 左右方向键 / 关闭按钮可操作。
6. **下载（`id="download"`）**
   - 动态 Release 卡片：版本号、发布日期、jar 名称与大小、`下载 .jar`。
   - JS 请求 `https://api.github.com/repos/XRTispark/IsparkTerrain/releases/latest`；失败时保留静态回退 `v1.0.0` 与 `/releases/latest` 链接。
   - 安装三步：Fabric Loader 1.21.4 → 把 jar 放入 `mods/` → 安装 Fabric API；Mod Menu 可选。
   - 说明：本项目只发布 mod jar，不提供独立数据包。
7. **兼容性（`id="compat"`）**
   - 必装：Minecraft 1.21.4、Fabric Loader、Java 21、Fabric API。
   - 可选：Mod Menu、Distant Horizons、Voxy、Iris、Physics Mod（标注“已声明，未实机”）。
   - 链接：`docs/COMPAT.md` 的 GitHub 渲染页。
8. **文档（`id="docs"`）**
   - 4 张链接卡：
     - 高度图生成器 → `https://github.com/XRTispark/IsparkTerrain/blob/main/docs/HEIGHTMAP-GENERATOR.md`
     - 开发与参数快照 → `.../docs/DEVELOPMENT.md`
     - 兼容性 → `.../docs/COMPAT.md`
     - 已知限制 → `.../docs/OPEN-GAPS.md`
   - 说明：文档以 GitHub 渲染为准，主页不复制全文。
9. **Footer**
   - `IsparkTerrain · MIT License`、`Minecraft 1.21.4 · Fabric`、GitHub / Releases / Issues。

### 3.3 SEO 与可访问性

- `<html lang="zh-CN">`
- `<title>IsparkTerrain — 2048 格高的 Minecraft 地形模组</title>`
- description：`Minecraft 1.21.4 Fabric 模组：2048 格高度容器、自定义高度图 ChunkGenerator、山系/悬垂/盆地/高原/海洋，全部由 JSON 参数驱动。`
- canonical、`og:title`、`og:description`、`og:image`、`og:url`、`twitter:card`，`og:image` 使用绝对地址 `https://xrtispark.github.io/IsparkTerrain/assets/img/v1-eye-flyover.png`。
- `theme-color` = `#0a0f0c`；favicon 使用 `site/assets/favicon.svg`（等高线方框 + `IT` 字标）。
- 所有 `<img>` 带具体 `alt`、`width`/`height`、`loading="lazy"`；Hero 不依赖图片。
- 键盘焦点可见；`<dialog>` 使用原生焦点管理；`prefers-reduced-motion` 关闭动画。

## 4. 逐文件改动

### 4.1 新增 `site/index.html`

按 §3.2 完成全部静态结构。所有动态 Release 字段加 `data-*` 钩子：

- `[data-release-version]`
- `[data-release-date]`
- `[data-release-size]`
- `[data-download]`

无 JS 时页面仍完整可读，下载按钮指向 `/releases/latest`。

### 4.2 新增 `site/assets/css/site.css`

- `:root` 设计变量、reset、排版、容器、section 间距。
- 组件：`.nav`、`.hero`、`.profile-card`（SVG 剖面）、`.stat`、`.feature-grid`、`.feature-card`、`.engine`、`.code-block`、`.gallery`、`.shot`、`.release-card`、`.compat`、`.doc-card`、`.footer`。
- `@media (prefers-reduced-motion: reduce)` 关闭动画与平滑滚动。
- `@media (max-width: 1100px / 800px / 560px)` 调整列数与字号。
- 画廊图片使用 `image-rendering: pixelated`；垂直切片卡片跨两行。

### 4.3 新增 `site/assets/js/site.js`

只做 5 件事，无第三方依赖：

1. 移动端导航开关，维护 `aria-expanded`。
2. `IntersectionObserver` 添加 `.is-visible`。
3. 复制 JSON：`navigator.clipboard.writeText`，失败时 `document.execCommand('copy')`。
4. 画廊 `<dialog>` 打开/关闭、Esc、左右切换。
5. 拉取最新 Release 并填充 `data-*`；`AbortController` 5 秒超时；失败静默保留静态回退。

### 4.4 新增 `site/assets/img/*.png`

把 `docs/img/` 的 10 张 PNG 全部复制到 `site/assets/img/`，保持文件名不变。原因是 Pages artifact 只上传 `site/`，不能引用 `../docs/img`。

复制命令：

```bash
mkdir -p site/assets/img
cp docs/img/*.png site/assets/img/
```

### 4.5 新增 `site/assets/favicon.svg` 与 `site/.nojekyll`

- favicon：32×32 视口，深色底、铜色等高线、`IT` 字标。
- `.nojekyll` 空文件，避免任何 Jekyll 处理。

### 4.6 新增 `tools/check_site.py`

一个零依赖静态检查脚本，供本地和 Pages workflow 使用：

- 用 `html.parser` 解析 `site/index.html`。
- 检查必需 id：`top`、`features`、`engine`、`gallery`、`download`、`compat`、`docs`。
- 收集 `href` / `src`，跳过 `http:`、`https:`、`mailto:`、`#`、`data:`，其余相对路径必须存在于 `site/` 下。
- 每个 `<img>` 必须有非空 `alt`。
- 检查重复 id。
- 失败打印具体文件/标签并以 1 退出；成功打印 `check_site: PASSED (n links, n images)`。

### 4.7 新增 `.github/workflows/pages.yml`

```yaml
name: pages

on:
  push:
    branches: [main]
  workflow_dispatch:

permissions:
  contents: read
  pages: write
  id-token: write

concurrency:
  group: pages
  cancel-in-progress: false

jobs:
  deploy:
    environment:
      name: github-pages
      url: ${{ steps.deployment.outputs.page_url }}
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: Check site
        run: python3 tools/check_site.py
      - uses: actions/configure-pages@v5
      - uses: actions/upload-pages-artifact@v3
        with:
          path: site
      - name: Deploy
        id: deployment
        uses: actions/deploy-pages@v4
```

### 4.8 修改 `README.md`

在开头两段引用块之后、`## v0.8.0 更新` 之前加一行：

```markdown
> **在线主页**：[xrtispark.github.io/IsparkTerrain](https://xrtispark.github.io/IsparkTerrain/)
```

### 4.9 仓库主页（非文件改动）

Pages 验证通过后执行：

```bash
gh repo edit XRTispark/IsparkTerrain --homepage https://xrtispark.github.io/IsparkTerrain/
```

## 5. 部署配置与执行顺序

1. **创建站点文件**：§4.1–4.5。
2. **本地检查**：新增 §4.6，运行 `python3 tools/check_site.py`。
3. **本地预览**：`python3 -m http.server 8000 --directory site`，浏览器验证桌面/移动端与交互。
4. **提交**：`site/`、`tools/check_site.py`、`.github/workflows/pages.yml`、`README.md` 一起提交。
5. **推到当前分支**：`git push origin trae/agent-CdgoJa`。
6. **快进 main**：
   - 先确认 `git merge-base --is-ancestor origin/main HEAD` 成功，且 `git log --oneline origin/main..HEAD` 只有站点提交。
   - 执行 `git push origin HEAD:main`。
   - 若不再是 fast-forward，停止直接推送，改为开 PR，不做强推。
7. **启用 Pages**：
   ```bash
   gh api --method POST repos/XRTispark/IsparkTerrain/pages -f build_type=workflow
   gh api repos/XRTispark/IsparkTerrain/pages -q '.html_url, .build_type'
   ```
   - 若已存在返回 409/422：改用 `--method PUT`。
   - 若 403：提示用户在 Settings → Pages → Source 选择 **GitHub Actions**，然后重跑 workflow。
8. **触发/等待部署**：
   - push main 会自动触发 `pages.yml`；也可 `gh workflow run pages.yml --ref main`。
   - `gh run list --workflow pages.yml --limit 1` + `gh run watch <run-id>`。
9. **读取真实地址**：`gh api repos/XRTispark/IsparkTerrain/pages -q .html_url`，后续验证使用该 URL。
10. **更新仓库 homepage**：§4.9。

## 6. 验证步骤

### 6.1 本地

- `python3 tools/check_site.py` 输出 `PASSED`。
- `python3 -m http.server 8000 --directory site` 后：
  - 桌面 1440×900：Hero 标题、4 个数据、8 张特性卡、画廊、下载卡全部可见；无横向滚动。
  - 移动 390×844：导航可展开/收起，Hero 单列，画廊单列，代码块可横向滚动。
  - 点击画廊图片打开 dialog，Esc 关闭，左右键切换。
  - 点击复制按钮有成功提示。
  - 下载按钮默认指向 `/releases/latest`，JS 成功后指向最新 jar 的 `browser_download_url`。
  - 浏览器控制台无报错。

### 6.2 部署后

```bash
SITE=$(gh api repos/XRTispark/IsparkTerrain/pages -q .html_url)
curl -sS -o /dev/null -w '%{http_code}\n' "$SITE"
curl -sS "$SITE" | grep -q 'IsparkTerrain'
curl -sS -o /dev/null -w '%{http_code}\n' "${SITE%/}/assets/css/site.css"
curl -sS -o /dev/null -w '%{http_code}\n' "${SITE%/}/assets/js/site.js"
curl -sS -o /dev/null -w '%{http_code}\n' "${SITE%/}/assets/img/v1-eye-flyover.png"
```

要求：全部 `200`；HTML 包含标题与 `id="download"`；Release 卡片显示 `v1.0.0` 或更新版本。

用 browser_use 打开部署后的 URL，检查：
- Hero、特性、画廊、下载区渲染正常；
- 移动端导航可用；
- 下载按钮 href 指向 `github.com/.../releases/download/v1.0.0/issparkterrain-1.0.0.jar`；
- 无 404 资源、无控制台错误。

### 6.3 收尾

- `gh repo view XRTispark/IsparkTerrain --json homepageUrl` 返回 Pages 地址。
- README 在线主页链接可点击。
- `git status` 干净。

## 7. 假设与决策

| 编号 | 决策 | 理由 |
|---|---|---|
| D1 | 单页中文主页，不做多页文档站 | 用户已确认；降低维护成本，文档继续由 GitHub 渲染 |
| D2 | 纯静态 HTML/CSS/JS，零构建 | 无 npm 依赖，Pages workflow 只做校验和上传 |
| D3 | 站点源码放 `site/`，Actions 上传整个目录 | 与 `docs/` 的 Markdown 分离，避免 Pages 直接把 `.md` 当正文 |
| D4 | 截图复制到 `site/assets/img/` | artifact 只含 `site/`，不能跨目录引用 `docs/img` |
| D5 | 主页内容对齐最新 Release v1.0.0 | 当前 local main 是 v0.8.0，但用户下载的是 v1.0.0；下载区动态读取 latest |
| D6 | 不使用外部字体/图床/统计脚本 | 离线可预览、无隐私与可用性依赖 |
| D7 | 部署走 `main` 快进 + Pages Actions | 当前分支就是 main + 站点提交，可安全 fast-forward；未来 main push 自动更新 |
| D8 | 低分辨率截图按原生尺寸展示 | 放大到全宽会明显像素化，画廊用原生尺寸 + 像素化渲染更诚实 |

## 8. 风险与回退

1. **Pages API 403 / 需要管理员**：保留 `pages.yml`，提示用户手动在 Settings → Pages 选择 GitHub Actions；启用后 `gh workflow run pages.yml --ref main`。
2. **`deploy-pages` 因环境分支保护失败**：确认 workflow 由 `main` 触发；若环境只允许受保护分支，先在仓库 Settings → Environments → `github-pages` 放行 `main`。
3. **main 不能 fast-forward**：不推送、不强推；改为当前分支 PR，合并后再触发 workflow。
4. **Release API 限流**：页面静态回退显示 `v1.0.0` 与 `/releases/latest`，不影响下载。
5. **图片路径错误**：`tools/check_site.py` 在 workflow 上传前失败，阻止坏站点发布。

## 9. 执行清单

- [ ] 建 `site/` 目录与 10 张图片拷贝
- [ ] 写 `site/index.html`（9 个区块 + SEO/OG）
- [ ] 写 `site/assets/css/site.css`（设计变量、响应式、动效）
- [ ] 写 `site/assets/js/site.js`（导航、reveal、复制、lightbox、Release）
- [ ] 写 `site/assets/favicon.svg`、`site/.nojekyll`
- [ ] 写 `tools/check_site.py` 并本地 PASS
- [ ] 本地 8000 端口预览 + 桌面/移动浏览器验证
- [ ] 写 `.github/workflows/pages.yml`
- [ ] README 加在线主页链接
- [ ] 提交并推送当前分支
- [ ] 快进 main 并推送
- [ ] 启用 Pages，等待 `pages.yml` 成功
- [ ] curl + 浏览器验证线上 URL
- [ ] `gh repo edit` 设置 homepage
