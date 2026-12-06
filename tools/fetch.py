"""web-fetch：三级降级抓取 + 正文提取，输出干净文本给模型。

1) httpx 直抓 -> trafilatura 提正文
2) trafilatura 提不到 -> BeautifulSoup 粗提全文
3) 直抓失败/被拦 -> （可选）Scrapling 兜底（装了才启用）
"""
import re
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config  # noqa: E402

MAX_CHARS = 12000  # 喂给模型的正文上限，避免爆上下文


def _extract_trafilatura(html: str, url: str) -> str:
    try:
        import trafilatura

        text = trafilatura.extract(
            html, url=url, include_comments=False, include_tables=True
        )
        return (text or "").strip()
    except Exception:
        return ""


def _extract_bs4(html: str) -> tuple[str, str]:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "lxml")
    title = soup.title.get_text(strip=True) if soup.title else ""
    for tag in soup(["script", "style", "nav", "footer", "header", "aside"]):
        tag.decompose()
    text = soup.get_text("\n", strip=True)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return title, text.strip()


def _fetch_scrapling(url: str) -> str:
    """Scrapling 兜底：只在安装了 scrapling 时可用。"""
    from scrapling.fetchers import Fetcher

    page = Fetcher.get(url, timeout=int(config.HTTP_TIMEOUT))
    return page.html_content or ""


def fetch_url(url: str) -> dict:
    """返回 {url, title, content, via}；失败时 content 为空、error 给原因。"""
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    html, via = "", "httpx"
    try:
        with httpx.Client(
            headers={"User-Agent": config.USER_AGENT},
            timeout=config.HTTP_TIMEOUT,
            follow_redirects=True,
        ) as client:
            resp = client.get(url)
            resp.raise_for_status()
            html = resp.text
    except Exception as e:
        try:
            html = _fetch_scrapling(url)
            via = "scrapling"
        except Exception:
            return {"url": url, "title": "", "content": "", "via": "",
                    "error": f"抓取失败: {e}"}

    title, content = "", _extract_trafilatura(html, url)
    if len(content) < 200:  # 正文太短，多半是提取失败，粗提兜底
        t, rough = _extract_bs4(html)
        title = t
        if len(rough) > len(content):
            content = rough
    if not title:
        m = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
        title = re.sub(r"\s+", " ", m.group(1)).strip() if m else ""
    return {
        "url": url,
        "title": title,
        "content": content[:MAX_CHARS],
        "via": via,
        "error": "",
    }


if __name__ == "__main__":
    import json

    target = sys.argv[1] if len(sys.argv) > 1 else "https://example.com"
    result = fetch_url(target)
    result["content"] = result["content"][:600] + "…[截断预览]"
    print(json.dumps(result, ensure_ascii=False, indent=2))
