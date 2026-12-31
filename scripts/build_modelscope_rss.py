#!/usr/bin/env python3
"""Build RSS 2.0 feed from ModelScope papers API.

Endpoint (verified 2026-12-14):
    GET https://modelscope.cn/api/v1/papers?PageSize=50&PageNumber=1&SortBy=gmt_modified
Rich fields: Title / RecommendedTitle(CN) / Star / ImpactScore / PublishDate /
ArxivId / ArxivUrl / ModelDomain / AbstractCn.

Output: feeds/modelscope-papers.xml (RSS 2.0, stdlib only).
"""
import html as _html
import json
import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from xml.sax.saxutils import escape

API = "https://modelscope.cn/api/v1/papers?PageSize=50&PageNumber=1&SortBy=gmt_modified"
OUT = Path(__file__).resolve().parent.parent / "feeds" / "modelscope-papers.xml"
DAYS = 7
UA = {"User-Agent": "feeds-builder/1.0 (personal research radar)"}


def fetch() -> list[dict]:
    req = urllib.request.Request(API, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.load(r)
    if data.get("Code") != 200 or not data.get("Success", True):
        raise RuntimeError(f"API error: {data.get('Message', data.get('Code'))}")
    return data["Data"]["Papers"]


def main() -> None:
    papers = fetch()
    cutoff = datetime.now(timezone.utc) - timedelta(days=DAYS)
    kept = []
    for p in papers:
        try:
            pub = datetime.fromisoformat(p["PublishDate"].replace("Z", "+00:00"))
        except (KeyError, ValueError):
            pub = None
        # 按新近排序保留；日期异常的条目兜底保留（API 已按 gmt_modified 排序）
        if pub is None or pub >= cutoff or len(kept) < 10:
            kept.append((pub, p))
    kept.sort(key=lambda t: t[0] or datetime.min.replace(tzinfo=timezone.utc), reverse=True)

    items = []
    for pub, p in kept:
        arxiv_id = escape(str(p.get("ArxivId") or ""))
        title = str(p.get("Title") or "").strip()
        cn_title = str(p.get("RecommendedTitle") or "").strip()
        full_title = escape(f"{title}｜{cn_title}" if cn_title and cn_title != title else title)
        link = escape(f"https://modelscope.cn/papers/{arxiv_id}")
        domain = str(p.get("ModelDomain") or "").strip()
        abstract = str(p.get("AbstractCn") or p.get("AbstractEn") or "").strip()
        # CodeLink 是魔搭论文条目的代码仓库（通常为 GitHub）；摘要截断前先保留 URL
        code_link = str(p.get("CodeLink") or "").strip()
        repo_line = f"\n代码：{code_link}" if code_link else ""
        desc = escape(
            f"⭐{p.get('Star', '-')} 影响力{p.get('ImpactScore', '-')} | {domain}{repo_line}\n{abstract[:400]}"
        )
        date = format_datetime(pub) if pub else format_datetime(datetime.now(timezone.utc))
        items.append(
            f"    <item>\n"
            f"      <title>{full_title}</title>\n"
            f"      <link>{link}</link>\n"
            f"      <guid isPermaLink=\"false\">modelscope-{arxiv_id}</guid>\n"
            f"      <pubDate>{date}</pubDate>\n"
            f"      <description>{desc}</description>\n"
            f"    </item>"
        )

    xml = (
        "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n"
        "<rss version=\"2.0\">\n"
        "  <channel>\n"
        "    <title>ModelScope Papers</title>\n"
        "    <link>https://modelscope.cn/papers</link>\n"
        "    <description>魔搭社区论文雷达（自建，每 2 小时更新）</description>\n"
        f"    <lastBuildDate>{format_datetime(datetime.now(timezone.utc))}</lastBuildDate>\n"
        + "\n".join(items)
        + "\n  </channel>\n</rss>\n"
    )
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(xml, encoding="utf-8")
    print(f"OK: {len(kept)} items -> {OUT}")


# ─────────────────────────────────────────────
# GitHub Trending feed (parse official trending page, keep descriptions)
# ─────────────────────────────────────────────
TRENDING_URL = "https://github.com/trending"
TRENDING_OUT = Path(__file__).resolve().parent.parent / "feeds" / "github-trending.xml"


def fetch_trending() -> list[tuple[str, str, str]]:
    """Return [(repo_path, description, stars_today), ...] from github.com/trending."""
    req = urllib.request.Request(TRENDING_URL, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        html_text = r.read().decode("utf-8")
    repos = []
    for m in re.finditer(r'<article class="Box-row">.*?</article>', html_text, re.S):
        block = m.group(0)
        h2 = re.search(r"<h2[^>]*>.*?</h2>", block, re.S)
        h = re.search(r'href="(/[^"]+)"', h2.group(0)) if h2 else None
        if not h:
            continue
        repo_path = _html.unescape(h.group(1)).strip("/")
        # 描述 = 块内最长的非空 <p> 纯文本（比锚定 class 名抗改版；避开 Sponsor/Star 按钮块）
        desc = ""
        for pm in re.finditer(r"<p[^>]*>(.*?)</p>", block, re.S):
            txt = _html.unescape(re.sub(r"<[^>]+>", " ", pm.group(1)))
            txt = " ".join(txt.split())
            if len(txt) > len(desc):
                desc = txt
        # 去除混入噪音：按钮文本、仓库名回显（全名/owner/短名）、stars 标记
        owner, short = repo_path.split("/")[0], repo_path.split("/")[-1]
        for junk in ("Sponsor", "Star", repo_path, short, owner, "stars today"):
            desc = " ".join(desc.replace(junk, " ").split())
        desc = re.sub(r"^[\s/·\-]+", "", desc)
        repos.append((repo_path, desc, st.group(1) + " stars today" if (st := re.search(r"([\d,]+)\s*stars today", block)) else ""))
    return repos


def build_trending() -> None:
    repos = fetch_trending()
    items = []
    now = format_datetime(datetime.now(timezone.utc))
    for path, desc, stars in repos:
        items.append(
            f"    <item>\n"
            f"      <title>{escape(path)}</title>\n"
            f"      <link>{escape('https://github.com/' + path)}</link>\n"
            f"      <guid isPermaLink=\"false\">trending-{escape(path)}</guid>\n"
            f"      <pubDate>{now}</pubDate>\n"
            f"      <description>{escape((stars + ' | ' if stars else '') + desc)}</description>\n"
            f"    </item>"
        )
    xml = (
        "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n"
        "<rss version=\"2.0\">\n"
        "  <channel>\n"
        "    <title>GitHub Trending Daily</title>\n"
        "    <link>https://github.com/trending</link>\n"
        "    <description>GitHub Trending（自建，带仓库描述，每 2 小时更新）</description>\n"
        f"    <lastBuildDate>{now}</lastBuildDate>\n"
        + "\n".join(items)
        + "\n  </channel>\n</rss>\n"
    )
    TRENDING_OUT.parent.mkdir(parents=True, exist_ok=True)
    TRENDING_OUT.write_text(xml, encoding="utf-8")
    print(f"OK: {len(repos)} trending repos -> {TRENDING_OUT}")


if __name__ == "__main__":
    main()
    build_trending()
