# GTA6 100% 全收集超清路网导航

[![docker](https://github.com/pancras-loe/gta6-100-nav/actions/workflows/docker.yml/badge.svg)](https://github.com/pancras-loe/gta6-100-nav/actions/workflows/docker.yml) [![image](https://img.shields.io/badge/ghcr.io-pancras--loe%2Fgta6--100--nav-blue?logo=docker)](https://github.com/pancras-loe/gta6-100-nav/pkgs/container/gta6-100-nav) [![license](https://img.shields.io/badge/code-MIT-green)](LICENSE)

> ⚠️ **非官方粉丝工具**，与 Rockstar Games、Take-Two Interactive、游民星空均无任何关联。仅供个人学习交流，**禁止任何商业用途**。详见文末[版权与免责声明](#版权与免责声明)。

一个网页工具：把 GTA6 的 100% 全收集点位（收藏卡、爽窥、火烈鸟、篮球框、冥想、杂志、造型、水下发现、特技等 18 大类 1368 点）排成一条**沿真实街道行驶、顺序最优**的路线，配合超清矢量地图、实景图和玩家指引，逐站导航。

![全图路线总览](docs/screenshots/01-overview.jpg)

<p align="center"><b>全岛 673 站路线总览</b>：每个点用对应分类的图标显示，按真实沿路距离排出最优顺序</p>

## 页面展示

### 🧭 街道级逐站导航
路线沿街道中心线行驶（粉色是从刚完成的点到当前站的路，青绿色是后面的路）。切到新的一站时，地图按这段路的长短自动缩放，两头都看得见。已完成的点和线默认不显示，只留刚完成的那一站（绿色），点错了可以回头；想看全部时在图层按钮里打开"显示已完成的点和线"。地图铺满整个页面，左侧任务卡写明这一站要做什么、往哪走多远，下面是实景图、位置说明和玩家提示。

点大按钮或按空格标记完成并跳到下一站，按错了可以撤销。底部一排是接下来几站，图标和文字都标明类型；地图上当前站和下一站也直接写出类型。

![街道级导航](docs/screenshots/02-navigation.jpg)

### 🔎 顺路发现：彩蛋、宝藏、特殊物品
地图上的小图标是路线之外的参考点。任务卡里的"去这一站的路上可以顺便看"按沿途先后列出它们，并写明离路线多远。

![顺路可看](docs/screenshots/03-discover-list.jpg)

点开任意一个参考点，整张任务卡换成紫色的参考点介绍，地图上同步标出位置和类型，点"返回"回到路线。

![参考点详情](docs/screenshots/04-discover-detail.jpg)

### ⚙️ 自定义收集内容
点右上角"设置"，可以选交通工具、一键套餐、18 大类收集内容、15/18 套卡和剪枝，改完点"按这些设置重排路线"。地图参考点的 109 个分类也能单独勾选。旁边的"清单"里能按顺序、分段或达标进度查看全部站点。

![配置面板](docs/screenshots/05-config.jpg)

### 📱 手机、平板横竖屏
手机竖屏时任务写在顶部，"完成"大按钮在底部拇指够得着的位置，下面直接就是实景图、位置说明和玩家提示，往上拖能看更多；平板竖屏时任务卡在底部分两栏；横屏时任务卡在左侧。支持"添加到主屏幕"。

![手机竖屏与横屏](docs/screenshots/06-phone.jpg)

## 功能

- **超清矢量地图**：Z9 ~ Z18 建筑级，滚轮无极缩放。
- **沿街道导航**：从矢量地图的道路面提取中心线路网，路线贴着街道走，区分立交桥上下层。
- **最优站点顺序**：按真实沿路距离排序，再用 2-opt 和片段搬移反复优化。
- **从任意位置重新规划**：点右上角"换起点"，再点地图上你现在的位置（或直接用当前站），就从那里重排勾选了、还没做的内容。起点会保存，刷新后路线不变，重排后也能撤销。
- **同一栋房子按楼层走**：先屋外，再进屋，从一楼往上，不会先上三楼再回二楼。
- **抵达方式开关**：🚗 开车 / 🚤 船只 / 🚁 直升机，可以把只能靠船或直升机到达的点从路线里剔除。
- **分类图标**：每个点都用对应分类的图标显示。
- **🔎 发现图层**：彩蛋、保险箱、随机黄盒、改款武器、宝藏等约 3600 个参考点。页面会提示"去这一站的路上可以顺便看"，点开能看说明和实景图。
- **按达标要求剪枝**：只保留 100% 达标必需的点，自动跳过最偏远的可选点。
- **进度保存与多设备同步**：进度存在浏览器本地，可以导出、导入备份。用 Docker 或 `server.js` 部署时，在"设置"最下面点"多设备同步"开启云同步：进度存到你自己的服务器上，换手机、换电脑时输入同步码（或打开同步链接）就能接着收集。两台设备都改过时会自动合并。
- **多端适配**：手机、平板横竖屏都能用，也可以"添加到主屏幕"像 App 一样使用。

## 快速开始

### 方式一：Docker（推荐用于服务器）

```bash
docker run -d --name gta6-nav -p 8765:8080 --restart unless-stopped \
  -v gta6-nav-data:/data ghcr.io/pancras-loe/gta6-100-nav:latest
```

启动后用浏览器访问 `http://服务器IP:8765/`。同步的进度保存在数据卷 `gta6-nav-data` 里（每个同步码一个 JSON 文件），更新镜像、重建容器都不会丢。不需要同步功能可以加 `-e SYNC=0`，页面会自动隐藏同步按钮。

也可以用仓库里的 [`docker-compose.yml`](docker-compose.yml)：执行 `docker compose up -d`。更新到最新版用 `docker compose pull && docker compose up -d`。

镜像基于 Node.js 22 Alpine，运行零依赖的 `server.js`（非 root 运行），支持 amd64 和 arm64（树莓派、NAS 也能跑），只读文件系统也能运行，健康检查地址是 `/healthz`。

要自己构建镜像：

```bash
docker build -t gta6-100-nav .
docker run -d -p 8765:8080 -v gta6-nav-data:/data gta6-100-nav
```

### 方式二：Windows 本地直接运行

下载或克隆仓库后，双击 `双击启动超清矢量导航.bat`，浏览器会自动打开 `http://127.0.0.1:8765/`。电脑装了 Node.js 就用 Node，没装会自动改用系统自带的 PowerShell。

> 不能直接双击打开 `index.html`，因为浏览器会拦截本地文件读取地图数据，必须通过本地服务器访问。

### 方式三：任意静态托管

路线都在浏览器里计算，站点本身是静态文件，放到 nginx、GitHub Pages、Cloudflare Pages、对象存储等任何静态托管上都能用。所有路径都是相对路径，放在子路径下也可以。纯静态托管没有同步接口，同步按钮会自动隐藏，进度只能用备份 / 恢复迁移。具体见 [部署到服务器说明.txt](部署到服务器说明.txt)。

## 目录结构

| 文件 | 说明 |
|---|---|
| `index.html` | 主程序（界面、路线求解、导航） |
| `map-engine.js` | 矢量地图引擎（基于 Mapbox GL JS v1.13，BSD-3） |
| `road_graph.js` | 道路中心线路网，由 `tools/build_road_graph.py` 生成 |
| `street_nav_grid.js` | 旧版网格寻路，作为兜底 |
| `all_100_data.js` / `all_100_rich.js` | 100% 收集点位、文字指引、实景图链接、玩家评论 |
| `gs_extra.js` + `img/cat-sprite.png` | 发现图层的参考点和分类图标，由 `tools/build_gamersky_extra.py` 生成 |
| `img/map.jpg` | 离线底图 |
| `sync.js` | 进度云同步（服务器提供 `/api/sync` 时启用） |
| `server.js` | 零依赖 Node 服务器：静态文件 + 进度同步接口，Docker 镜像和本地启动都用它 |
| `Dockerfile` / `deploy/` / `.github/workflows/` | 镜像构建、CI 检查和自动化构建 |
| `server.ps1` / `*.bat` | Windows 本地启动用（没装 Node 时用 PowerShell，不带同步） |

## 更新数据

```bash
pip install numpy scipy scikit-image pillow   # 路网构建需要；发现图层只需要 pillow
python tools/build_gamersky_extra.py          # 重新拉取发现图层的点位和图标
python tools/build_road_graph.py              # 重新生成道路路网（耗时较长）
```

## 自动化 CI

推送到 `main` 分支或打 `v*` 标签时，GitHub Actions（[`.github/workflows/docker.yml`](.github/workflows/docker.yml)）会依次：

1. 检查文件引用是否完整、JS 语法是否正确，以及 Dockerfile 是否漏了文件（`deploy/check.mjs`）；
2. 构建镜像，并启动容器做冒烟测试（页面、数据、gzip，以及禁止访问的路径）；
3. 构建 amd64 和 arm64 双架构镜像，推送到 `ghcr.io/pancras-loe/gta6-100-nav`。

镜像标签规则如下：

| 触发 | 镜像标签 |
|---|---|
| 推送到 `main` | `latest`、`sha-xxxxxxx` |
| 打标签 `v1.2.3` | `1.2.3`、`1.2` |
| Pull Request | 只构建和测试，不推送 |

## 版权与免责声明

- 本项目是**非官方**的粉丝制作工具，与 Rockstar Games、Take-Two Interactive、游民星空（gamersky.com）均无关联，也未获得其认可。
- 《Grand Theft Auto VI》及其游戏地图、名称、图标等相关内容的版权和商标归 **Rockstar Games / Take-Two Interactive** 所有。
- 以下内容的版权归**游民星空**及原作者（包括发表评论的玩家）所有，本项目仅作整理和展示，并在页面中注明出处、链接回原页面：
    - 收集点位、位置文字说明、分类图标、矢量地图瓦片与离线底图；
    - 实景图和玩家评论。实景图和评论图片只存链接，不存图片本身。
- 矢量地图瓦片、实景图和参考点详情在使用时**实时从游民星空服务器加载**，本项目不做镜像存储。
- 本项目**仅供个人学习交流，禁止用于任何商业用途**，包括但不限于付费售卖、植入广告、收费部署。
- **权利方如认为本项目侵犯了您的权益，请在本仓库 [提交 Issue](../../issues)，我们会第一时间删除相关内容或下架仓库。**

## 许可

本项目**自行编写的代码**（路线求解、路网提取与构建脚本、界面、部署配置等）以 [MIT 许可](LICENSE) 开源。第三方数据和素材**不在 MIT 许可范围内**，其版权归各自权利人所有，详见上一节。

`map-engine.js` 基于 [Mapbox GL JS v1.13](https://github.com/mapbox/mapbox-gl-js/blob/v1.13.0/LICENSE.txt)（BSD-3-Clause），内含 [fflate](https://github.com/101arrowz/fflate)（MIT）。
