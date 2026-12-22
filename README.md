# 跟跑助手 · 电脑版

在电脑上本地运行：B 站发现、合集/分P、内部播放、自动宝箱节点、跟随暂停、自动续播、自动连播（播完切下一分P/下一集），外加“最近搜索 / 关注 UP / 最近观看”这些本地记忆，以及游戏画面上的置顶小窗。

## 桌面版（独立应用，推荐）

双击 **跟跑助手.exe**：原生窗口（内嵌 WebView2），没有地址栏和浏览器菜单，也没有黑窗。

- 关闭窗口 = **收进托盘**，本地服务继续跑；右键托盘图标可「退出并停止服务」。
- 托盘菜单还有「在系统浏览器打开（置顶小窗）」「重启本地服务」。
- 程序自带便携 Python 运行时（`runtime\python`，约 61MB），**不需要另装 Python**。
- 发布包（guiderun-pc-win64.zip）**已自带 Tesseract 5.x 和中文模型**：解压即用，`tesseract\tesseract.exe` 随包，免安装。从源码/仓库跑才需要自备 Tesseract（装到默认路径或放到 `tesseract\tesseract.exe`）；没有 Tesseract 时只有「自动续播/OCR」不可用，其余照常。
- 只有 Windows 的 WebView2 Runtime 用系统自带的（Win11 默认有；缺失时外壳会提示改用系统浏览器打开）。
- 独立于任何别的程序运行：关掉你用来编辑/调试的编辑器不影响它；它自己拉起并守护 `server_pc.py`（20 秒看门狗，挂了自动重启）。
- 外壳源码 `shell\Program.cs`，重建脚本 `shell\build.ps1`。

电脑版**不再用手机 ADB**：自动续播直接采集电脑屏幕，用本地 Tesseract OCR 识别“获得 / 原石 / 摩拉 / 奖励…”等完成提示。

## 搜索记录、关注与最近观看（本地保存，不联网）

- 在「B 站发现」里搜过的词（找 UP 主 / 搜攻略视频两个标签分开记，最多 20 条）会自动记在搜索框下面，点一下直接重搜，旁边有“清空”。
- 搜索结果里 UP 主卡片右侧有 “＋关注”，或进 UP 页右上角 “＋ 关注”；关注列表也在搜索框下面，点一下直接看它的投稿，最多 100 个。
- “最近观看”列出你打开过的攻略（最多 8 条），点一下直接切过去，不用重新搜。
- 这些都存在浏览器本地（localStorage `guiderun.v1` 的 `hub` 字段），关掉页面/重启服务都还在；换浏览器、清站点数据才会没。

## 自动连播

- 视频条上的「自动连播」默认开启：当前分P播完 → 自动切到下一个分P（同一视频）或合集的下一集，并自动播放；已是最后一个则提示。
- 关掉勾选就只停在当前分P。实测 BV1cE4m197fY：P1 播完自动切到 P2、视频源换成新 cid。

## 自动检查更新 & 问题反馈

- **检查更新**：页面启动约 2.5 秒后自动查一次（发现新版在顶部显示横幅「发现新版本 vX」+「去更新」）；菜单里也有「检查更新」可手动查。查不到/超时静默，同一次页面加载只提示一次。
- **更新源**：`config.ini` 的 `[update] url = ...`（或环境变量 `GUIRUN_UPDATE_URL`），支持纯 JSON，也支持 `window.__GUIRUN_UPDATE({...})` 这种 JS 包裹；格式见 `docs/update.example.json`（version / url / size / sha256 / note）。服务端接口 `GET /api/update/check`，版本号来自 `server.py` 的 `APP_VERSION`。
- **问题 / 建议反馈**：菜单「问题 / 建议反馈」→ 写内容 →「保存并复制」会 POST `/api/feedback` 追加写入 `logs/feedback.jsonl` 并把整段（含诊断信息：版本、系统、浏览器、攻略数、当前攻略、三个开关状态）复制到剪贴板；「去 GitHub 提 issue」会按 `config.ini` 的 `[feedback] repo = https://github.com/<账号>/guiderun` 打开 `/issues/new` 并预填标题正文。诊断信息只在本机生成，不自动上传。

## 下载站（GitHub Pages）

- `docs/` 就是下载/更新站：`index.html`（下载页，版本/大小/sha256 从 `update.json` 动态读；下载按钮与仓库链接按 GitHub Pages 域名自动推导为本仓库）、`update.json` / `update.js`（自动更新元数据）、`screenshot.png`。
- 发布：仓库 Settings → Pages → Source = Deploy from a branch → 分支 `main`、目录 `/docs`。站点地址 `https://<账号>.github.io/guiderun/`，自动更新源就是 `https://<账号>.github.io/guiderun/update.json`；下载按钮指向 `https://github.com/<账号>/guiderun/releases/latest`。
- 一键同步：`powershell -ExecutionPolicy Bypass -File tools\publish-site.ps1`（从 `git origin` 取仓库、读 `server.py` 的 `APP_VERSION` 与发布 zip，重写 `docs/update.json` / `docs/update.js`，并把本机 `config.ini` 的 `[update] url`、`[feedback] repo` 指向站点与仓库；支持 `-Repo/-Site/-Version/-Zip` 手动指定）。
- 流程：新建 GitHub 仓库 → `git remote add origin … && git push -u origin main` → 开 Pages → 跑 `publish-site.ps1` → 再 push → Releases 上传 `guiderun-pc-win64.zip`。

## Windows 快速开始

先装三样：

1. **Python 3.10+**：<https://www.python.org/downloads/>，安装时勾选 **Add python.exe to PATH**。
2. **Tesseract OCR 5.x**：Windows 安装包见 <https://github.com/UB-Mannheim/tesseract/wiki>，装到默认路径即可。  
   不需要另外安装中文语言包——压缩包里已经带了 `chi_sim` 模型。
3. **Chrome 或 Edge 116+**：用来显示页面和置顶小窗。

然后：

- 把 `guiderun-pc.zip` 解压到一个简单路径，比如 `C:\guiderun-pc`（尽量别放在中文/空格很多的目录里）。
- 双击 **run.bat**。首次运行会自动创建 `.venv` 并安装 Python 依赖（requests / Pillow，需要联网），随后自动打开 <http://127.0.0.1:8765/>。可选的 `mss` 也会尝试安装。
- **黑色控制台窗口不要关**；关掉窗口服务就停了。
- 如果 Windows 防火墙弹窗，允许“专用网络/本地”即可。
- 如果自动续播提示“不可用”：
  - 确认 Tesseract 已安装且是 5.x；
  - 或在 `config.ini` 的 `[watch]` 里填 `tesseract = C:\Program Files\Tesseract-OCR\tesseract.exe`；
  - 或设置环境变量 `TESSERACT_CMD`。
- 换端口：`run.bat --port 8766`。

## 置顶小窗（压在游戏上）

用 Chrome/Edge 打开本页后：

- 点当前步骤卡片右上角的“**小窗**”（或菜单里的“小窗（置顶视频攻略）”）。
- 真正的攻略视频会移进置顶小窗；里面还有当前步骤、方向、上一步/播放/下一步按钮，以及橙色的 **“智能跟播”** 按钮。
- 小窗是系统级置顶窗口，会浮在其他窗口上。把游戏改成 **窗口化 / 无边框全屏** 就能看到它。
- 关掉小窗，视频会回到主页面。
- 主页面所在的浏览器标签页不能关；小窗依附于它。
- B 站播放器（iframe）模式不能显示在小窗里；请用内部播放或本地视频。
- “紧凑”只是把主页面布局变小，不会浮在别的窗口上；真正置顶的是“小窗”。
- 小窗没有做点击穿透/自动避让：点小窗会切走游戏焦点，点完再点回游戏。
- **独占全屏**下 Windows 不允许外部窗口覆盖，必须用窗口化/无边框。

## 自动续播（电脑屏幕识别）

- 在视频条上勾“自动续播”，或者点小窗里的橙色“智能跟播”。  
  “智能跟播”会同时开启“跟随暂停”和“自动续播”。
- 视频到收集节点会暂停，然后在暂停期间采集电脑屏幕，用本地 Tesseract OCR 找完成提示。
- 默认关键词：`获得`、`已获得`、`原石`、`摩拉`、`冒险阅历`、`大英雄的经验`、`精锻用魔矿`、`星琼`、`信用点`、`星声`、`贝币`、`钻石`、`奖励`、`收集完成`、`已收集`、`完成收集`。  
  可在“检测设置”里改，每行一个或用逗号分隔。
- 识别到就自动继续播放，并把当前节点打勾；没识别到、超时或没开，就停着等手动点“已收集，继续”。
- 默认采集**主屏**。多屏时（建议先安装可选的 mss：`.venv\Scripts\python.exe -m pip install mss`）：
  - 改 `config.ini` 里的 `monitor`：`0`=全部屏幕，`1`=主屏，`2`=第二块；
  - 或 `run.bat --monitor 2`；
  - 列出显示器：在已装好依赖的电脑上运行  
    `.venv\Scripts\python.exe server_pc.py --monitors`（macOS/Linux 用 `.venv/bin/python`）。
- 游戏必须在**这台电脑**上；游戏在手机上时电脑看不到。
- 只认屏幕上的文字提示。没有文字提示、提示词不在关键词里，或者多个词对不上，就检测不到；可以调关键词或手动继续。
- 这是屏幕 OCR，不读游戏内存、不识别小地图、不自动点击游戏。
- 截图只在本机处理，不上传、不保存。

## 宝箱节点怎么来的（来源与置信度）

“自动节点”按可信度从高到低取来源，同一时间点（±2.5 秒）只留最可信的一条：

| 优先级 | 来源 | 条件 | 置信度 |
|---|---|---|---|
| 0 | 章节 | B 站官方看点/章节（`player/v2` 的 `view_points`） | 1.0 |
| 1 | 简介 | 简介里 `00:35 某宝箱` 这类时间轴行，且标题含宝箱类关键词 | 0.95 |
| 2 | 评论 | 置顶/热门评论里的时间轴行，且含宝箱关键词 | 0.9 |
| 3 | 字幕 | 视频字幕含宝箱关键词（需登录：`config.ini` 的 `[bili] sessdata`） | 0.9 |
| 4 | 弹幕 | 只收“点位播报”型：带位置词或动作词、无第一人称/情绪/疑问、≤40 字；同 3 秒内多条算共识 | 0.6–0.9 |

- 没有任何可靠来源时**不再硬凑节点**：返回空列表 + 页面提示原因（没有时间轴 / 没有章节 / 弹幕过滤掉多少条 / 分P 标题可供手动切换）。
- 弹幕闲聊（“我 52 级了来开宝箱”“这里为啥没宝箱”）一律丢弃，实测某 3.5 小时攻略的 34 条含“宝箱”弹幕全部被过滤，不再生成 23 个假节点。
- 想要字幕这条最准的来源：浏览器登录 B 站 → F12 → Application → Cookies → 复制 `SESSDATA` → 填到 `config.ini` 的 `[bili] sessdata`（或环境变量 `BILIBILI_SESSDATA`），重启服务。
  - B 站的 `player/v2` 有时会返回**别的视频的字幕**（每次 id 不同）：代码会多请求几次、按「字幕末句时间 ≈ 当前分P时长（±5%）」挑出真正属于这一条的那份，再过滤“拿完之后呢”“大家好”“全收集”等废话句；同 10 秒内只留一个节点。
  - 实测 `BV1KX4y197gU` P1（标题 1-25 个宝箱）：登录后从 AI 字幕得到 23 个节点（未登录 0 个）。
- 视频画面抽帧识别（OCR）实测不可靠：某 12 分钟 25 宝箱的攻略，1fps 抽 515 帧只认出 8 次“获得”提示，场景切分也只切出 15 段，所以没有作为自动来源。

## 抖音（第二攻略来源）

- 「B 站发现」弹窗里新增「抖音」页：粘贴抖音分享链接（`v.douyin.com` 短链、`www.douyin.com/video/<id>`，或整段分享文案带链接），点「解析」就建成一条攻略。
- 服务端用 `iesdouyin.com` 分享页里的 `window._ROUTER_DATA` 解析（免登录）：标题 / 作者 / 封面 / 时长 / 播放地址（`playwm` 换成 `play` 去水印）；视频经本地 `/api/dyplay` 代理播放，支持 Range 拖动。
- 抖音没有弹幕和字幕：节点只从简介里的时间轴行来（有就自动生成，没有就手动「＋ 步骤」）；跟随暂停 / 自动续播 / 自动连播 / 小窗对抖音攻略同样可用。
- 接口：`GET /api/douyin?url=<链接>` 返回 JSON；`GET /api/dyplay?id=<aweme_id>` 返回视频流。实测：`https://www.douyin.com/video/6963263655114722595` → 15 秒、1 条播放流、`dyplay` HEAD 200 `video/mp4` + `Accept-Ranges: bytes`。
- **搜索 / UP 投稿**：`GET /api/douyin/search?q=<词>`、`GET /api/douyin/user?sec_uid=<用户>`，用内置纯 Python `a_bogus` 签名（`tools/dy_abogus/abogus.py`，来源 amxsa/douyin_abogus_python，依赖 `gmssl`，已打进便携运行时）。这两个接口抖音要求登录态：在 `config.ini` 的 `[douyin] cookie =` 填浏览器登录后 douyin.com 请求的整段 Cookie（含 sessionid、UIFID）；没填时页面会提示「需填 Cookie」。没 cookie 也能用视频链接解析（分享页免登录）。
- 共用一个搜索框：在「搜攻略视频」里搜一次，结果下方会追加「抖音」分区（有 cookie 时）。

## 抖音的两种取数方式

| 方式 | 说明 |
|---|---|
| 纯接口（快） | 单视频链接解析、视频搜索、UP 作品。抖音现在对 `aweme/post` 要求**请求头签名**：把 cookie 里的 UIFID 当请求头发出后报错会从 `Uifid Not Found` 变成 `Signature Not Found`，纯 Python 的 `a_bogus` 补不上头签名 |
| **浏览器模式（稳）** | 起一个独立 profile 的 Edge + CDP，注入 `config.ini [douyin] cookie`，打开 `douyin.com/user/<sec_uid>`，监听 `aweme/post` 的响应体读回 JSON。实测 21 条、`has_more=1`、`max_cursor` 可翻页，字段齐全（`aweme_id/desc/video/statistics/cover`）。`/api/douyin/user` 在接口 403 时会**自动降级**到浏览器模式 |

- 抖音**站内搜索**会被拦到「验证码中间页」（cookie 全对也一样），所以菜单里加了 **「抖音验证（过滑块，之后能搜索）」**：它开一个**可见**窗口 + 持久 profile（`data/dy-verify-profile`），你过掉验证码后窗口留着，之后搜索走这个 profile 的浏览器模式。
- 接口：`POST /api/douyin/verify/start`、`GET /api/douyin/verify/status`、`POST /api/douyin/verify/stop`；`GET /api/douyin/user?sec_uid=&mode=auto|browser`。
- 抖音 UP 的入口：单视频链接 → 解析出 `author.sec_uid` → `/api/douyin/user` 拉他的作品库 → 点任意一条播放/建攻略。

## 空间接口被风控（412）时怎么还能看到大 UP 的投稿

B 站 `space/wbi/arc/search` 会间歇性回 **HTTP 412**（实测一次批量核验 54 个 UP 里有 36 次被拦），名字响的大 UP 反而更容易撞上。现在 `api_up` 是三级链路，任一级成功就返回：

| 级 | 通道 | 说明 |
|---|---|---|
| 1 | `space/wbi/arc/search` **重试 3 次** | 每次清风控缓存 + 重置 2.5s 节流计时，退避 0/5/10 秒；实测 412 多半是间歇的，第二次就过 |
| 2 | **合集/系列聚合**（不吃空间接口） | `x/polymer/web-space/seasons_series_list` → `seasons_archives_list`（page_size 最大 100）/ `x/series/archives`；跳过「直播回放/杂谈/切片」类合集，攻略类标题排前，最多聚合 150 条。实测 5 个 UP 全部 `code=0`，从不 412 |
| 3 | 站内搜索按 UP 名 + mid 过滤 | 最后兜底，可能不全 |

实测（2026-12-22）：`你的影月月`（mid 431073645）总投稿 2409、`叫我棉被`（mid 6014992）总投稿 3101，都能正常列出；`莴苣某人` 空间接口被风控时用合集聚合拿到 150 条（142 条攻略类）。新增接口：`GET /api/up/collections?mid=`、`GET /api/up/season?mid=&season_id=`、`GET /api/up/series?mid=&series_id=`。

### 攻略号判定（v1.2.2）

- 关键词表从 17 个扩到 47 个：`攻略|宝箱|神瞳|全收集|一条龙|收集|探索|任务|解谜|地图|路线|教学|速刷|速通|教程|跑图|瞳|进度|成就|指南|测评|评测|对比|配队|阵容|机制|解析|推荐|入坑|开荒|养成|强度|手法|演示|保姆|新手|全流程|通关|打法|思路|技巧|要点|汇总|大全|位置|坐标|获取|材料|刷取`
- 负向词：`直播回放|回放|录播|杂谈|切片|整活|抽奖|广告|恰饭|代肝|接单|吐槽|乐子|水友|连麦|道歉|澄清|公告`（**不加**「剧情/解说/实况/混剪」——实测只会误伤《邀约事件全成就攻略（无剧透）》这类真攻略）
- **游戏别名表**：星铁/翁星/千星城→星穹铁道、燕云→燕云十六声、暖暖→无限暖暖、提瓦特/至冬/纳塔/蒙德/璃月/稻妻/须弥/枫丹→原神、Minecraft→我的世界、Palworld→幻兽帕鲁、Subnautica→深海迷航、ZZZ→绝区零 等
- 门槛：`攻略≥5 且（命中≥3 或（命中≥1 且攻略≥12））`；为控时只核前 12 个候选（按投稿数/粉丝排序）、凑够 8 个停、总预算 50 秒
- 41 个 UP 对照组实测：通过数 33 → 40（卡特亚 攻略 2→17、周红线女侠 命中 2→14）



## 应用内登录（抖音 / B 站）

菜单 `⋯` 里有两个登录入口：**抖音登录**、**B 站登录**。

1. 点它 → 应用会开一个独立 Edge 窗口（临时 profile，不碰你平时用的 Edge 数据）打开登录页
2. 扫码或输手机号登录
3. 应用通过 CDP 读 Cookie：抖音看到 `sessionid` 就把整段 Cookie 写进 `config.ini` 的 `[douyin] cookie`；B 站看到 `SESSDATA` 就写进 `[bili] sessdata`；随后窗口自动关闭
4. 状态在页面右下 toast 提示；5 分钟没完成会自动超时并关窗口
5. 登录态存在 `config.ini`，重启还在；过期了再点一次登录即可（也可手动粘 Cookie）

- 接口：`POST /api/login/start {platform:'douyin'|'bilibili'}`、`GET /api/login/status?platform=`、`POST /api/login/cancel`
- 依赖 `websocket-client`（已打进便携运行时）；需要本机有 Edge

**刷新登录状态**：菜单里有「刷新登录状态」按钮，状态行本身也可点；会带 `?refresh=1` 绕过 60 秒缓存重新查（B 站查 `nav` 的 isLogin，抖音试一次搜索并识别 `verify_check`）。

## macOS / Linux

先装：

- Python 3.10+ 和 `python3-venv`；
- Tesseract 5.x（Ubuntu/Debian：`sudo apt install tesseract-ocr python3-venv`；macOS：`brew install tesseract`；中文模型已随包提供）。

然后：

```bash
chmod +x start.sh
./start.sh
```

- macOS 第一次采集屏幕时，需要到 **系统设置 → 隐私与安全性 → 屏幕录制** 给终端/Python 权限，然后重开服务。
- Linux 建议 X11；Wayland 下屏幕采集可能失败，可切换到 X11 会话。
- 小窗同样需要桌面版 Chrome/Edge 116+，游戏用窗口化/无边框。

## 手机（Termux）运行与开发

Android 手机（aarch64）上能用 Termux 直接跑这个项目（Python 服务 + 网页本体，不含 Windows 外壳）：

1. 装 Termux（F-Droid 版），在里面执行：

```bash
bash tools/termux-setup.sh
# 换端口： bash tools/termux-setup.sh --port 8766
```

脚本会 `pkg install python git tesseract`、`pip install requests Pillow`，然后启动 `server_pc.py --no-browser`。

2. 手机浏览器打开 `http://127.0.0.1:8765/` 即可：B 站发现/搜索、合集/分P、自动宝箱节点、内部播放、跟随暂停、自动连播、本地记忆都可用。

3. 手机端的限制：
   - **自动续播（识屏 OCR）不可用**：Termux 拿不到手机屏幕（没有 mss / Pillow ImageGrab 的采集权限），节点暂停后点「已收集，继续」手动继续。
   - **置顶小窗不可用**：手机浏览器没有 Document PiP，小窗按钮会自动隐藏。
   - **不能编译 `跟跑助手.exe`**：外壳是 Windows 的 WinForms/WebView2，只能在 Windows 上 `shell\\build.ps1`。
4. 在手机上改代码：`git clone` 仓库 → 用 Termux 里的 vim/nano（或 GitHub 网页）改 → `git add/commit/push`（首次 push 要在手机上登 GitHub）。手机改 `server.py`/`index.html`，电脑 `git pull` 后再编译 exe、发版。
5. 字幕源（可选）：自己建 `config.ini` 填 `[bili] sessdata`（该文件已被 .gitignore 排除，别提交）。

## 常见问题

- **自动续播不可用**：看设置里的原因。通常是没装 Tesseract、没有屏幕采集权限，或当前没有图形桌面。
- **小窗是黑屏/没有画面**：检查是否在使用内部播放或本地视频；B 站 iframe 模式不支持小窗视频。也确认游戏不是独占全屏。
- **识别不到完成提示**：在“检测设置”里加上你游戏实际显示的文字。不同游戏/不同语言的提示词不一样。
- **第一次打开很慢**：正在创建 `.venv` 和安装依赖，需要联网。装好后以后启动会快很多。  
  要重装依赖，删掉 `.venv` 文件夹再运行 `run.bat`。
- **小窗被游戏挡住**：游戏切到“窗口化”或“无边框窗口”。

## 文件

- `run.bat`：Windows 一键启动
- `start.sh`：macOS / Linux 启动
- `server_pc.py`：电脑版入口（本地服务 + 电脑屏幕采集 + OCR）
- `server.py`：共用本地服务（B 站接口、播放代理、自动节点、检测接口）
- `index.html`：页面
- `config.ini`：采集屏幕 / Tesseract 路径设置
- `requirements.txt` / `requirements-optional.txt`：Python 必需依赖 / 可选 mss
- `tessdata/chi_sim.traineddata`：Tesseract 简体中文模型（Apache-2.0，许可见 `tessdata/LICENSE-chi_sim.txt`）
- `sw.js` / `manifest.json` / `icon-*.png`：PWA 外壳与图标
- `shell/Program.cs` / `shell/build.ps1`：桌面外壳（WinForms + WebView2）源码与构建脚本
- `docs/screenshot.png`：界面截图

## 仓库 / 构建 / 开源

- 目录：`跟跑助手.exe`（桌面外壳）、`shell\Program.cs`（外壳源码）、`server.py` / `server_pc.py` / `index.html`（应用本体）、`runtime\python\`（便携 Python 运行时，发布包含，**不入库**）、`tessdata\`、`config.example.ini`。
- 构建外壳：把 Microsoft.Web.WebView2 NuGet 包里的 `Microsoft.Web.WebView2.Core.dll`、`Microsoft.Web.WebView2.WinForms.dll`、`WebView2Loader.dll` 放到根目录，然后 `powershell -ExecutionPolicy Bypass -File shell\build.ps1`（需要 Windows 自带的 .NET Framework 4.x `csc.exe`），产出 `跟跑助手.exe`。
- 打包便携运行：把 Python 3.10+ 的 `Lib` / `DLLs` / `python.exe` / `python315.dll` / `vcruntime*.dll` 拷成 `runtime\python\`，再把 `requests` `certifi` `charset_normalizer` `idna` `urllib3` `PIL` `mss` 拷进 `runtime\python\Lib\site-packages\`。
- OCR：发布包自带 `tesseract\`（Tesseract 5.4 运行时 + 全部 DLL，约 160MB，Apache-2.0，许可见 `tesseract\LICENSE-tesseract.txt`；不入库，只进发布包）；从源码跑可装 Tesseract 5.x，或放 portable 到 `tesseract\tesseract.exe`（程序会自动找）。中文模型用自带的 `tessdata\chi_sim.traineddata`。
- 配置：复制 `config.example.ini` 为 `config.ini`；`config.ini` 里有你的 B 站 SESSDATA（如果在用字幕源），**已被 .gitignore 排除**，不要提交。
- 许可证：MIT（见 `LICENSE`）；`tessdata\chi_sim.traineddata` 来自 Tesseract，Apache-2.0（见 `tessdata\LICENSE-chi_sim.txt`）。

## 限制

- 已在 Windows 11（Edge WebView2 159 / Python 3.15）实机跑过并做过两轮校验；macOS/Linux 未测。
- 置顶小窗和屏幕采集都受系统限制：独占全屏游戏无法被覆盖；macOS 需要屏幕录制权限；Wayland 可能不支持。
- 自动续播是 OCR 文字匹配，不是游戏状态读取；会有误判/漏判。
- 暂未做全局热键、点击穿透、自动避让或自动点击游戏。
- 独立桌面应用（跟跑助手.exe，内嵌 WebView2）自带便携 Python、Tesseract 和中文模型，整包解压双击即可（仅 WebView2 Runtime 用系统自带的）。仍保留 `run.bat` + 浏览器方式用于开发/调试。
