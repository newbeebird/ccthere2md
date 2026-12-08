#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
cc-spider-md v2 —— 抓取西西河用户全部发言，输出 Markdown。

基于 pisces76/cc-spider 的页面结构分析重写，选择器一致：
  列表页  div.s_Tree  →  a[href*="/article/"]  +  small(时间)
  详情页  div.s_Sec   →  第 2 个 <b> 为标题，所有 <p> 为正文
  分页    /user/<名字>/所有帖/<页码>

相对原版的改进：
  · 零第三方依赖（urllib + lxml，不用 requests / bs4 / python-docx）
  · 输出 Markdown（一个大文件 + 每篇单独文件）
  · 断点续传（state.json 记录已抓 id）
  · 自动探测总页数
  · 失败重试 + 退避
  · 保留原文链接、时间、图片链接
  · CC_PROBE=1 只抓一页并打印结构，不写文件

依赖：
    只需 lxml。DSH 自带 python 已包含；系统 python 需 `pip install lxml`。

用法：
    python cc-spider-md.py

环境变量（都可选）：
    CC_BASE    站点根，默认 https://ccthere.org/
    CC_USER    用户名，默认 某某某ID
    CC_SLEEP   每篇间隔秒数，默认 3
    CC_MAXPAGE 最多抓多少页，0=自动探测
    CC_OUT     输出目录，默认 ./西西河-<USER>
    CC_COOKIE  可选，形如 cc=xxxx（需要登录才可见的版面）
    CC_PROBE   设为 1 只探测结构
"""

import os
import re
import sys
import json
import time
import random
import urllib.request
import urllib.error
import urllib.parse
from pathlib import Path

try:
    from lxml import html as LH
except ImportError:
    sys.exit("需要 lxml：pip install lxml（或用 DSH 自带的 python 跑）")

BASE = os.environ.get("CC_BASE", "https://ccthere.org/").rstrip("/") + "/"
USER = os.environ.get("CC_USER", "某某某ID")
SLEEP = float(os.environ.get("CC_SLEEP", "3"))
MAXPAGE = int(os.environ.get("CC_MAXPAGE", "0"))
OUTDIR = Path(os.environ.get("CC_OUT", f"./西西河-{USER}"))
COOKIE = os.environ.get("CC_COOKIE", "").strip()
PROBE = os.environ.get("CC_PROBE", "") == "1"

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
      "AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")

LIST_BASE = BASE + "user/" + urllib.parse.quote(USER) + "/" + urllib.parse.quote("所有帖") + "/"


def list_url(page):
    return f"{LIST_BASE}{page}"


def fetch(url, retries=3):
    """返回 bytes，失败返回 None。"""
    for i in range(retries):
        try:
            headers = {"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9"}
            if COOKIE:
                headers["Cookie"] = COOKIE
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=30) as r:
                if r.status == 200:
                    return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            print(f"  ! HTTP {e.code} {url}")
        except Exception as e:
            print(f"  ! 请求失败({i+1}/{retries}): {type(e).__name__} {e}")
        time.sleep(2 * (i + 1) + random.random())
    return None


def to_tree(raw):
    """bytes → lxml 树，容错。"""
    if raw is None:
        return None
    try:
        return LH.fromstring(raw)
    except Exception:
        try:
            return LH.document_fromstring(raw.decode("utf-8", "replace"))
        except Exception:
            return None


# ---------- 列表页 ----------

def parse_list(tree):
    """返回 [(article_id, url, title, date)]，保持页面顺序。

    新版 ccthere.org 的列表项结构：
        div.s_Sec > div.s_SecC.s__UC > div.s_FW > div.s_FW_L > a[href="/article/N"]
    旧版（talkcc）是 div.s_Tree，一并兼容。
    """
    items = tree.xpath('//div[contains(concat(" ", normalize-space(@class), " "), " s_FW ")]')
    if not items:
        items = tree.xpath('//div[contains(concat(" ", normalize-space(@class), " "), " s_Tree ")]')
    if not items:
        # 最后兜底：全页找 article 链接，按父级分组
        items = tree.xpath('//div[contains(@class,"s_SecC")]')

    out = []
    for it in items:
        anchors = [a for a in it.xpath('.//a[@href]') if "/article/" in (a.get("href") or "")]
        if not anchors:
            continue
        a = anchors[0]
        href = a.get("href")
        m = re.search(r"/article/(\d+)", href)
        if not m:
            continue
        title = a.text_content().strip()
        smalls = it.xpath('.//small')
        date = smalls[0].text_content().strip() if smalls else ""
        out.append((m.group(1), urllib.parse.urljoin(BASE, href), title, date))

    # 去重保序
    seen = set()
    uniq = []
    for a in out:
        if a[0] in seen:
            continue
        seen.add(a[0])
        uniq.append(a)
    return uniq


def detect_last_page(tree):
    """从分页控件找最大页码。"""
    nums = []
    for a in tree.xpath('//a[@href]'):
        h = a.get("href") or ""
        if "所有帖" not in h:
            continue
        m = re.search(r"/所有帖/(\d+)", urllib.parse.unquote(h))
        if m:
            nums.append(int(m.group(1)))
    for t in tree.xpath('//text()'):
        m = re.search(r"共\s*(\d+)\s*页", t)
        if m:
            nums.append(int(m.group(1)))
    return max(nums) if nums else 0


# ---------- 详情页 ----------

def parse_article(tree, aid, list_date):
    # 权限栅栏：未登录时正文页返回 sErr「在线用户才可以」
    errs = tree.xpath('//div[contains(@class,"sErr")]')
    for e in errs:
        txt = e.text_content()
        if "在线用户" in txt or "注册" in txt and "通行" in txt:
            return {"id": aid, "title": "", "date": list_date, "body": "",
                    "error": "need_login"}

    # 正文：新版 ccthere.org 用 <article>；旧版/兼容走 div.s_PCont
    body_el = None
    arts = tree.xpath('//article')
    if arts:
        body_el = arts[0]
    else:
        pcont = tree.xpath('//div[contains(@class,"s_PCont")]')
        if pcont:
            body_el = pcont[0]

    if body_el is None:
        return {"id": aid, "title": "", "date": list_date, "body": "",
                "error": "no_body"}

    # 标题：正文容器内的 <b>，排除纯数字与「字N」字数标记，取最长的一个
    title = ""
    cands = []
    for b in body_el.xpath('.//b'):
        t = b.text_content().strip()
        if not t:
            continue
        if re.fullmatch(r"\d+", t):
            continue
        if re.fullmatch(r"字\s*\d+", t):
            continue
        cands.append(t)
    if cands:
        title = max(cands, key=len)

    # 分段处理：图片、链接、普通段落
    parts = []
    for p in body_el.xpath('.//p'):
        imgs = p.xpath('.//img/@src')
        if imgs:
            for src in imgs:
                parts.append(f"![图片]({urllib.parse.urljoin(BASE, src)})")
            continue
        links = p.xpath('.//a[@href]')
        text = p.text_content().strip()
        if text and links and len(text) <= 200:
            href = links[0].get("href")
            parts.append(f"[{text}]({urllib.parse.urljoin(BASE, href)})")
            continue
        if text:
            parts.append(text)

    if not parts:
        # 没有 <p> 结构时退回整块文本
        raw_text = body_el.text_content().strip()
        if title and raw_text.startswith(title):
            raw_text = raw_text[len(title):].strip()
        parts = [raw_text] if raw_text else []

    body = "\n\n".join(parts).strip()

    # 时间：文章本身的发布时间在 div.s_FW_L 内的 span；
    # 退路才是第一个 small（回复列表）与列表页带过来的值
    date = ""
    for span in tree.xpath('//div[contains(@class,"s_FW_L")]//span'):
        m = re.search(r"\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}", span.text_content())
        if m:
            date = m.group(0)
            break
    if not date:
        for s in tree.xpath('//small'):
            m = re.search(r"\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}", s.text_content())
            if m:
                date = m.group(0)
                break
    if not date:
        m = re.search(r"\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}", list_date or "")
        if m:
            date = m.group(0)

    return {"id": aid, "title": title, "date": date, "body": body}


# ---------- 探测 ----------

def probe(tree, raw_len):
    print("=" * 60)
    print(f"页面长度: {raw_len} 字符")
    print("=" * 60)

    fw = tree.xpath('//div[contains(concat(" ", normalize-space(@class), " "), " s_FW ")]')
    print(f"div.s_FW（列表项）命中: {len(fw)}")
    errs = tree.xpath('//div[contains(@class,"sErr")]')
    print(f"div.sErr（权限/错误）命中: {len(errs)}")
    for e in errs[:2]:
        print(f"    {e.text_content().strip()[:90]}")
    secs = tree.xpath('//div[@class="s_Sec"]')
    print(f"div.s_Sec 命中: {len(secs)}")

    arts = parse_list(tree)
    print(f"\n解析出文章 {len(arts)} 篇：")
    for aid, url, title, date in arts[:8]:
        print(f"    {aid}  {date:<20} {title[:40]}")

    print(f"\n探测最大页码: {detect_last_page(tree)}")


# ---------- 主流程 ----------

def main():
    print(f"用户: {USER}")
    print(f"站点: {BASE}")
    print(f"输出: {OUTDIR}")
    print(f"间隔: {SLEEP}s")
    if COOKIE:
        print("Cookie: 已提供")
    print()

    raw = fetch(list_url(1))
    if raw is None:
        sys.exit("列表页抓不到，检查网络 / CC_BASE / 是否需要 CC_COOKIE")
    tree = to_tree(raw)
    if tree is None:
        sys.exit("HTML 解析失败")

    if PROBE:
        probe(tree, len(raw))
        return

    # 输出目录与断点状态
    OUTDIR.mkdir(parents=True, exist_ok=True)
    posts_dir = OUTDIR / "posts"
    posts_dir.mkdir(exist_ok=True)
    state_path = OUTDIR / "state.json"

    state = {"done": [], "failed": []}
    if state_path.exists():
        try:
            state = json.loads(state_path.read_text(encoding="utf-8"))
        except Exception:
            pass
    done = set(state.get("done", []))

    # 收集所有文章：一直翻页，直到某页没有新文章为止。
    # 不能依赖分页控件——站点只显示最近两页的页码链接，会误导。
    print("开始翻页收集 ...")
    entries = []
    seen = set()
    page = 1
    while True:
        if page > 1:
            time.sleep(SLEEP)
        t = to_tree(fetch(list_url(page)))
        if t is None:
            print(f"  第 {page} 页抓不到，停止")
            break
        arts = parse_list(t)
        new = [a for a in arts if a[0] not in seen]
        print(f"  第 {page} 页: {len(arts)} 篇（新增 {len(new)}）")
        if not new:
            break
        for a in new:
            seen.add(a[0])
            entries.append(a)
        page += 1
        if MAXPAGE and page > MAXPAGE:
            break
        if page > 500:
            print("  已达 500 页安全上限，停止")
            break

    # 额外抓「主题帖」列表，用于区分主题帖 / 跟帖
    print("\n抓取主题帖列表以区分类型 ...")
    topic_ids = set()
    tpage = 1
    while tpage <= 50:
        t = to_tree(fetch(BASE + "user/" + urllib.parse.quote(USER) + "/"
                          + urllib.parse.quote("主题帖") + "/" + str(tpage)))
        if t is None:
            break
        rows = parse_list(t)
        new = [r for r in rows if r[0] not in topic_ids]
        if not new:
            break
        for r in new:
            topic_ids.add(r[0])
        tpage += 1
        time.sleep(SLEEP)
    print(f"  主题帖 {len(topic_ids)} 篇，其余视为跟帖")

    print(f"\n去重后 {len(entries)} 篇，开始抓正文 ...\n")

    records = []
    need_login = 0
    for i, (aid, url, title, date) in enumerate(entries, 1):
        if aid in done:
            continue
        t = to_tree(fetch(url))
        if t is None:
            print(f"  [{i}/{len(entries)}] ✗ {aid}")
            state.setdefault("failed", []).append(aid)
            continue
        rec = parse_article(t, aid, date)
        if rec.get("error") == "need_login":
            need_login += 1
            if need_login == 1:
                print("\n  !! 正文页要求登录：「在线用户才可以」")
                print("     请在浏览器登录 ccthere.org，复制 Cookie 里的 cc 值，")
                print("     然后设置环境变量 CC_COOKIE=cc=xxxx 后重跑。\n")
            if need_login >= 3 and not COOKIE:
                print("  连续 3 篇都需要登录，停止抓正文。")
                break
            continue
        if rec.get("error"):
            print(f"  [{i}/{len(entries)}] ✗ {aid} {rec['error']}")
            state.setdefault("failed", []).append(aid)
            continue
        rec["url"] = url
        if not rec["title"]:
            rec["title"] = title
        records.append(rec)
        done.add(aid)
        state["done"] = sorted(done)
        state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"  [{i}/{len(entries)}] ✓ {rec['date'] or '?'} {rec['title'][:36]}")
        time.sleep(SLEEP + random.random())

    # ---------- 按时间排序 ----------
    # 站点列表是分页拼接的，跨页不保证时间序，这里统一按时间升序重排。
    records.sort(key=lambda r: (r.get("date") or "9999"))

    # ---------- 输出 Markdown ----------
    md = OUTDIR / f"西西河-{USER}.md"
    with md.open("w", encoding="utf-8") as f:
        f.write(f"# 西西河 · {USER} · 全部发言\n\n")
        f.write(f"> 来源：{BASE}\n")
        f.write(f"> 主页：{LIST_BASE}\n")
        f.write(f"> 抓取时间：{time.strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write(f"> 篇数：{len(records)}\n\n---\n\n")

        for i, r in enumerate(records, 1):
            kind = "主题帖" if r["id"] in topic_ids else "跟帖"
            f.write(f"## {i}. {r['title']}\n\n")
            f.write(f"- 类型：{kind}\n")
            f.write(f"- 时间：{r['date'] or '未知'}\n")
            f.write(f"- 原文：{r['url']}\n\n")
            f.write(r["body"] or "(正文未解析到)")
            f.write("\n\n---\n\n")

            safe = re.sub(r'[\\/:*?"<>|]', "_", r["title"])[:60] or r["id"]
            (posts_dir / f"{r['id']}-{safe}.md").write_text(
                f"# {r['title']}\n\n- 类型：{kind}\n- 时间：{r['date']}\n- 原文：{r['url']}\n\n{r['body']}\n",
                encoding="utf-8",
            )

    print(f"\n完成：{md}")
    print(f"单篇：{posts_dir}")
    if state.get("failed"):
        print(f"失败 {len(state['failed'])} 篇，重跑会重试")


if __name__ == "__main__":
    main()
