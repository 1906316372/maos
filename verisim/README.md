# Verisim · 拟真测试台

用已知的浏览器自动化与反检测工具，压力测试你自己的「真人 / 机器人」判定程序，
并且可跨你未来做的任何网站复用。

> 核心命题：**反检测不是一个工具，而是一个栈。** 没有单一工具能同时骗过
> 环境、网络、行为三条轴；真正像人的爬虫是逐层叠出来的。本测试台把每一层
> 做成可替换的积木，只在配置文件里组合。

架构规范全文见随附的架构文档 Artifact。

---

## 快速开始

零依赖自检（不装任何东西即可跑，用来验证架构与接口拼装）：

```bash
cd verisim
python run.py --stack stub --persona desktop-win-chrome --site example
```

列出全部可选项：

```bash
python run.py --list
```

第 0 档基线（真实 Playwright，裸奔，应被你的检测器轻松识别）：

```bash
pip install playwright && playwright install chromium
python run.py --stack baseline --persona desktop-win-chrome --site example --out runlog.json
```

---

## 三条正交配置轴

| 轴 | 含义 | 文件 | 换它 = |
|----|------|------|--------|
| **A · Stack** | 用哪些工具 | `stacks/*.yaml` | 穷举工具组合 |
| **B · Persona** | 模拟谁 | `personas/*.json` | 换身份指纹 |
| **C · Site** | 测哪个站 | `sites/*.yaml` | **测新网站** |

三者独立替换、互不污染：

```bash
python run.py --stack baseline --persona mobile-ios-safari --site your-site
```

**测一个新网站 = 复制一份 `sites/*.yaml` 改内容**，已有的 stack 与 persona 全部照常复用。

---

## 目录结构

```
verisim/
├── run.py            入口：读 stack+persona+site → 组装 → 执行 → RunLog
├── core/             与工具无关的接口、Persona、校验器、Runner、配置加载
│   ├── interfaces.py   每层一个抽象基类（接口契约）
│   ├── persona.py      Persona 数据模型（唯一真相源）
│   ├── validator.py    一致性校验器（消除工具间自相矛盾）
│   ├── runner.py       编排器
│   ├── config.py       YAML 加载（PyYAML 或内置极简解析器）
│   ├── registry.py     adapter 名 → 实现的映射
│   └── runlog.py       一次运行发出的所有信号
├── adapters/         每个工具一块封装，只通过 core 接口对外
│   ├── engine/         stub（零依赖自检）· playwright（第0档）· 〔待接: camoufox/nodriver/udc〕
│   ├── behavior/       naive（基线）· 〔待接: ghost_cursor/human_cursor〕
│   ├── network/        direct · 〔待接: proxy/thermoptic〕
│   └── persona/        static · 〔待接: browserforge〕
├── scenarios/        通用语义剧本，跨站复用
├── personas/         身份文件（轴 B）
├── stacks/           工具组合（轴 A）
└── sites/            站点档案（轴 C）
```

---

## 一致性机制（消除自相矛盾）

`Persona` 是唯一真相源，所有 adapter **只读不造**。启动前 `validator` 交叉校验其自洽性，
输出的「矛盾点清单」正是你自己的检测器该盯的特征 —— 两边可共用一份规则。例：

```
✗ [os-ua-mismatch]     os=macos 但 UA 未包含 'Mac OS X'
! [webgl-server-gpu]   renderer 含服务器/无头特征 'SwiftShader'，真人极少出现
! [tz-locale-mismatch] locale=zh-CN 与 timezone=America/New_York 不太吻合
```

硬矛盾（error）默认阻止运行，`--force` 可强行跑。

---

## 扩展：接一个新工具

1. 在 `adapters/<层>/` 下新建文件，实现该层接口（见 `core/interfaces.py`）。
2. 在 `core/registry.py` 对应表里加一行 `名字 → (模块, 类)`。
3. 在某个 `stacks/*.yaml` 里引用这个名字。

无需改动 core 或其他 adapter —— 这就是「只通过接口 + 配置组合」的意义。

---

## 四档测试栈

四档全部实现。重型引擎依赖惰性加载，未安装时给出安装指引而非崩溃。

| 档 | stack | 组合 | 补的轴 | 安装 |
|----|-------|------|--------|------|
| 0 · 基线 | `baseline` | playwright + naive | — | `pip install playwright && playwright install chromium` |
| 1 · 环境 | `env-only` | undetected-chromedriver + naive | ① | `pip install undetected-chromedriver selenium` |
| 2 · 环境+行为 | `env-behavior` | nodriver + human | ①③ | `pip install nodriver` |
| 3 · 全栈 | `fullstack` | camoufox + browserforge + human + proxy | ①②③ | `pip install camoufox[geoip] browserforge && python -m camoufox fetch` |

第 3 档运行（**目标难度**）：

```bash
pip install camoufox[geoip] browserforge && python -m camoufox fetch
export VERISIM_PROXY=http://user:pass@host:port      # 可选；不设则直连降级
# camoufox 是 Firefox 引擎，必须配 Firefox 身份（否则注入 Chrome 指纹会被 camoufox 拒绝）
python run.py --stack fullstack --persona desktop-win-firefox --site example --out runlog.json
```

> **引擎与身份要匹配**：camoufox=Firefox → 用 `desktop-win-firefox`；
> undetected / nodriver=Chrome → 用 `desktop-win-chrome`。给 Firefox 引擎喂 Chrome
> 指纹本身就是自相矛盾，camoufox 会直接拦截（也正印证了本测试台"消除矛盾"的设计）。

> 行为轴的 `human` 是自包含的拟人运动模型（贝塞尔轨迹 + 过冲 + 抖动 + 变节奏打字），
> 引擎无关，可套在任意引擎上；如需换成 ghost-cursor / HumanCursor 真库，在
> `adapters/behavior/` 内替换即可，上下游不动。

---

## 登录态复用（路 B · 持久 profile）

需要"登录后"再拟真的站点（如知乎），**不脚本化账号密码**（密码登录几乎必触发验证码/风控），
而是「登一次、之后自动带登录态」：cookie 落在一个持久 profile 目录里，跟你平时开浏览器一样。

新增一条轴无关的能力：给任意 stack 加 `--profile <名>` 即启用持久 profile
（`profiles/<名>/`，各引擎自动读取）。配套两个开关与两个通用剧本：

| 开关 / 剧本 | 作用 |
|------|------|
| `--profile <名>` | 启用持久 profile；cookie 读写到 `profiles/<名>/`，登录态自动续期 |
| `--login` | 登录引导：有头打开站点，你手动扫码/登录，成功后自动存进 profile（必须配 `--profile`） |
| `manual_login` 剧本 | `--login` 专用：轮询登录态（cookie 地基真相优先），检测到登录成功即落盘收尾 |
| `browse_feed` 剧本 | 登录态知乎全流程：**登录态自检** → 刷信息流逐条点进读到底再退出 → 回首页**搜索热词**→ 浏览结果点进读。开链接用"hover 留轨迹 + href + 同标签 goto"，绕开知乎 SPA 点击开新标签的坑 |

**知乎实操：**

```bash
# 1) 首次登录（有头，手动扫码；成功后自动存进 profile，只需一次）
python run.py --login --profile zhihu-chrome \
  --stack env-behavior --persona desktop-win-chrome --site zhihu

# 2) 之后每次拟真跑（自动就是登录态；去掉 --login 即可）
python run.py --profile zhihu-chrome \
  --stack env-behavior --persona desktop-win-chrome --site zhihu --out runlog.json
```

会话过期时：`browse_feed` 的登录态自检会在终端与 RunLog 里提示"⚠ 会话已过期"，
重跑第 1 步的 `--login` 命令刷新即可（cookie 写回同一 profile，无需删档）。

> **profile 与引擎要配对**：Chrome 系（`nodriver` / `undetected` / `playwright`）共用一份
> Chrome profile + Chrome persona；`camoufox` 是 Firefox 引擎，profile 格式不互通，
> 需另起一个名（如 `zhihu-firefox`）配 `desktop-win-firefox` 单独登一次。
> **用哪套栈登录，之后就用同一套跑**——避免"签发环境"与"使用环境"指纹不一致（本测试台一贯的"消除矛盾"原则）。

---

## 合规

本测试台仅用于测试**你自己拥有或获授权的网站**。反检测工具具双用途，请勿指向未授权的第三方站点。
知乎场景仅限**你自己拥有/授权的账号**做行为测试，勿抓取、勿规模化。
