#!/usr/bin/env python3
"""Build RSS 2.0 feed from ModelScope papers API.

Endpoint (verified 2026-12-14):
    GET https://modelscope.cn/api/v1/papers?PageSize=50&PageNumber=1&SortBy=gmt_modified
Rich fields: Title / RecommendedTitle(CN) / Star / ImpactScore / PublishDate /
ArxivId / ArxivUrl / ModelDomain / AbstractCn.

Output: feeds/modelscope-papers.xml (RSS 2.0, stdlib only).
"""
import json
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
        desc = escape(
            f"⭐{p.get('Star', '-')} 影响力{p.get('ImpactScore', '-')} | {domain}\n{abstract[:400]}"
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


if __name__ == "__main__":
    sys.exit(main())
