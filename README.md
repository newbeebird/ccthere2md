# ccthere2md

## **仅限学术交流**

收集 [西西河](https://ccthere.org)（淘客熙熙）转换成 Markdown。

思路参考 [pisces76/cc-spider](https://github.com/pisces76/cc-spider)，重写并改进：

- **零第三方依赖**：只用 `urllib` + `lxml`，不装 requests / bs4
- **输出 Markdown**：合集 + 每篇单独文件
- **自动翻页**：不依赖站点的分页控件（它只显示最近两页的页码，会误导）
- **区分主题帖 / 跟帖**：额外抓「主题帖」列表做对照
- **按时间排序**：跨页拼接后统一重排
- **断点续传**：`state.json` 记录已抓 id，中断后重跑只补缺的

## 依赖

Python 3.8+ 和 lxml：

```bash
pip install lxml
```

## 用法

```bash
python ccthere2md.py
```

全部配置走环境变量：

| 变量 | 默认 | 说明 |
|---|---|---|
| `CC_BASE` | `https://ccthere.org/` | 站点根。talkcc.com 已失效，其他镜像见下方 |
| `CC_USER` | `某某某ID` | 要抓的用户名，使用时替换成真实 ID |
| `CC_SLEEP` | `3` | 每篇间隔秒数，别调太小 |
| `CC_OUT` | `./西西河-<USER>` | 输出目录 |
| `CC_COOKIE` | 空 | 正文需要登录，填 `cc=<值>` |
| `CC_MAXPAGE` | `0` | 最多抓多少页，0=一直翻到空页 |
| `CC_PROBE` | 空 | 设为 `1` 只看页面结构，不写文件 |

### 例子

```bash
# Bash
export CC_USER="葡萄"
export CC_OUT="./西西河-葡萄"
export CC_COOKIE="cc=你的cookie值"
python ccthere2md.py
```

```powershell
# PowerShell
$env:CC_USER = "葡萄"
$env:CC_OUT  = ".\西西河-葡萄"
$env:CC_COOKIE = "cc=你的cookie值"
python ccthere2md.py
```

## 关于登录

西西河把**正文**锁给在线用户：

```html
<div class="sErr">【大浪淘沙】在线用户才可以。。可在页面右上注册新用户，或获取临时通行。</div>
```

不带 cookie 只能抓到标题和时间，正文全空。

**拿 cookie 的方法**：

1. 浏览器登录 ccthere.org
2. F12 → Application → Cookies → `https://ccthere.org` → 找到 `cc`
3. 复制它的值，拼成 `cc=<值>` 传给 `CC_COOKIE`

值的原始形态是 URL 编码的（含 `%3D`、`%2B`），**保留编码，不要自己解码**。脚本会正确处理。

## 输出结构

```
西西河-<USER>/
├── 西西河-<USER>.md     全部合集，按时间升序
├── posts/                每篇单独文件
│   ├── <id>-<标题>.md
│   └── ...
└── state.json            断点记录（删掉即全量重抓）
```

每篇的格式：

```markdown
## 1. 文章标题

- 类型：主题帖 / 跟帖
- 时间：2026-05-26 12:49:54
- 原文：https://ccthere.org/article/5140003

正文……
```

## 页面结构备忘

抓取逻辑依赖这些选择器，站点改版时需要更新：

| 部分 | 选择器 |
|---|---|
| 列表项 | `div.s_FW` |
| 列表链接 | `.//a[contains(@href,"/article/")]` |
| 正文容器 | `//article`，退路 `div.s_PCont` |
| 标题 | 正文容器内最长且非「字N」的 `<b>` |
| 发布时间 | `div.s_FW_L > span` |
| 分页 URL | `/user/<名字>/所有帖/<页码>`（路径式） |

## 可用镜像

`talkcc.com` 已失效，以下域名可尝试（改 `CC_BASE`）：

```
https://ccthere.org/     ← 当前默认，实测可用
https://www.ccthere.com/
https://www.ccthere.net/
https://www.talkcc.net/
https://www.talkcc.org/
```

## 注意

- **默认间隔 3 秒**，别调太低。站点是个人维护的，别给人添麻烦。
- **仅限个人存档**。抓下来的内容版权归原作者，不要二次分发。
- cookie 等同账号凭证，别提交到仓库、别外传。用完可以在网站上退出登录使其失效。

## 使用限制

- 仅用于个人学术研究与本地存档
- 抓取内容版权归原作者所有
- 不得用于商业用途或二次分发
- 请遵守目标站点的服务条款与 robots 规则
- 使用本工具产生的任何后果由使用者自行承担

## License

MIT

## 更新记录

- 2026-12-09：初始化仓库，首次发布。
