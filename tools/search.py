"""web-search：多后端搜索 + RRF 融合。

后端（有哪个启用哪个，可并发）：
- duckduckgo : 直抓 html.duckduckgo.com，无需 key（兜底）
- bing       : 直抓 bing.com 搜索页，无需 key（兜底）
- searxng    : 自建/公共 SearXNG，配 SEARXNG_URL 后启用（内部再聚合多引擎）
- tavily     : API 型，配 TAVILY_API_KEY 后启用
- brave      : API 型，配 BRAVE_API_KEY 后启用

融合：Reciprocal Rank Fusion —— 每个后端按名次给分 1/(k+rank)，
同一 URL 跨后端累加；URL 先归一化（去 utm/www/尾斜杠）再去重，
并记录每个结果被哪些后端命中（sources），命中越多越靠前。
"""
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse, urlunparse

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config  # noqa: E402

RRF_K = 60          # RRF 常数，越大名次差异越平缓
PER_BACKEND = 10    # 每个后端取多少条参与融合
HEADERS = {"User-Agent": config.USER_AGENT}


# ---------------- URL 归一化 ----------------

def normalize_url(url: str) -> str:
    try:
        p = urlparse(url)
    except Exception:
        return url
    host = p.netloc.lower().removeprefix("www.")
    query = "&".join(
        kv for kv in p.query.split("&")
        if kv and not kv.split("=")[0].lower().startswith(("utm_", "spm", "from"))
    )
    path = p.path.rstrip("/") or "/"
    return urlunparse((p.scheme.lower(), host, path, "", query, ""))


# ---------------- 各后端 ----------------
# 每个后端返回 [{"title","url","snippet"}]，按相关性排序；失败返回 []。

def backend_duckduckgo(query: str) -> list[dict]:
    from bs4 import BeautifulSoup

    with httpx.Client(headers=HEADERS, timeout=config.HTTP_TIMEOUT,
                      follow_redirects=True) as c:
        resp = c.get("https://html.duckduckgo.com/html/", params={"q": query})
        if resp.status_code != 200:
            # DDG 对机房 IP 常返回 202 人机挑战页，明确报错而不是静默返回空
            raise RuntimeError(f"DDG 返回 {resp.status_code}（疑似人机验证拦截）")
        resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "lxml")
    out = []
    for div in soup.select("div.result")[:PER_BACKEND]:
        a = div.select_one("a.result__a")
        if not a:
            continue
        href = a.get("href", "")
        # DDG 的链接是跳转形式：//duckduckgo.com/l/?uddg=<真实URL>
        qs = parse_qs(urlparse(href).query)
        if "uddg" in qs:
            href = unquote(qs["uddg"][0])
        snip = div.select_one("a.result__snippet")
        out.append({"title": a.get_text(strip=True), "url": href,
                    "snippet": snip.get_text(strip=True) if snip else ""})
    return out


def _bing_real_url(href: str) -> str:
    """Bing 结果链接是 /ck/a 跳转包装：u 参数去掉 'a1' 前缀后 base64 解码即真实 URL。"""
    import base64

    if "bing.com/ck/a" not in href:
        return href
    qs = parse_qs(urlparse(href).query)
    u = (qs.get("u") or [""])[0]
    if u.startswith("a1"):
        try:
            return base64.urlsafe_b64decode(u[2:] + "==").decode("utf-8", "ignore")
        except Exception:
            return href
    return href


def backend_bing(query: str) -> list[dict]:
    from bs4 import BeautifulSoup

    with httpx.Client(headers=HEADERS, timeout=config.HTTP_TIMEOUT,
                      follow_redirects=True) as c:
        resp = c.get("https://www.bing.com/search",
                     params={"q": query, "setlang": "zh-CN", "mkt": "zh-CN"})
        resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "lxml")
    out = []
    for li in soup.select("li.b_algo")[:PER_BACKEND]:
        a = li.select_one("h2 a")
        if not a:
            continue
        snip = li.select_one("div.b_caption p")
        out.append({"title": a.get_text(strip=True),
                    "url": _bing_real_url(a.get("href", "")),
                    "snippet": snip.get_text(strip=True) if snip else ""})
    return out


def backend_searxng(query: str) -> list[dict]:
    if not config.SEARXNG_URL:
        return []
    with httpx.Client(headers=HEADERS, timeout=config.HTTP_TIMEOUT) as c:
        resp = c.get(config.SEARXNG_URL.rstrip("/") + "/search",
                     params={"q": query, "format": "json"})
        resp.raise_for_status()
    return [{"title": r.get("title", ""), "url": r.get("url", ""),
             "snippet": r.get("content", "")}
            for r in resp.json().get("results", [])[:PER_BACKEND]]


def backend_tavily(query: str) -> list[dict]:
    if not config.TAVILY_API_KEY:
        return []
    with httpx.Client(timeout=config.HTTP_TIMEOUT) as c:
        resp = c.post("https://api.tavily.com/search", json={
            "api_key": config.TAVILY_API_KEY, "query": query,
            "max_results": PER_BACKEND,
        })
        resp.raise_for_status()
    return [{"title": r.get("title", ""), "url": r.get("url", ""),
             "snippet": r.get("content", "")}
            for r in resp.json().get("results", [])]


def backend_brave(query: str) -> list[dict]:
    if not config.BRAVE_API_KEY:
        return []
    with httpx.Client(timeout=config.HTTP_TIMEOUT, headers={
        "X-Subscription-Token": config.BRAVE_API_KEY,
        "Accept": "application/json",
    }) as c:
        resp = c.get("https://api.search.brave.com/res/v1/web/search",
                     params={"q": query, "count": PER_BACKEND})
        resp.raise_for_status()
    results = resp.json().get("web", {}).get("results", [])
    return [{"title": r.get("title", ""), "url": r.get("url", ""),
             "snippet": r.get("description", "")} for r in results]


BACKENDS = {
    "duckduckgo": backend_duckduckgo,
    "bing": backend_bing,
    "searxng": backend_searxng,
    "tavily": backend_tavily,
    "brave": backend_brave,
}


# ---------------- RRF 融合 ----------------

def fuse(rankings: dict[str, list[dict]], top_n: int = 8) -> list[dict]:
    merged: dict[str, dict] = {}
    for backend, results in rankings.items():
        for rank, item in enumerate(results):
            key = normalize_url(item["url"])
            if not key:
                continue
            entry = merged.setdefault(key, {
                "title": item["title"], "url": item["url"],
                "snippet": item["snippet"], "score": 0.0, "sources": [],
            })
            entry["score"] += 1.0 / (RRF_K + rank + 1)
            if backend not in entry["sources"]:
                entry["sources"].append(backend)
            if len(item["snippet"]) > len(entry["snippet"]):
                entry["snippet"] = item["snippet"]  # 保留信息量最大的摘要
    ranked = sorted(merged.values(), key=lambda x: -x["score"])
    return ranked[:top_n]


def web_search(query: str, top_n: int = 8) -> dict:
    """并发跑所有可用后端并融合。返回 {results, backends_used, errors}。"""
    rankings, errors = {}, {}
    with ThreadPoolExecutor(max_workers=len(BACKENDS)) as pool:
        futures = {name: pool.submit(fn, query) for name, fn in BACKENDS.items()}
        for name, fut in futures.items():
            try:
                results = fut.result()
                if results:
                    rankings[name] = results
            except Exception as e:
                errors[name] = str(e)[:120]
    return {
        "results": fuse(rankings, top_n=top_n),
        "backends_used": sorted(rankings.keys()),
        "errors": errors,
    }


if __name__ == "__main__":
    import json

    q = " ".join(sys.argv[1:]) or "Python 3.13 新特性"
    out = web_search(q)
    print(f"查询: {q}\n启用后端: {out['backends_used']}  失败: {out['errors']}\n")
    for i, r in enumerate(out["results"], 1):
        print(f"{i}. [{'+'.join(r['sources'])}] {r['title']}")
        print(f"   {r['url']}\n   {r['snippet'][:100]}")
    print("\n--- JSON 首条 ---")
    print(json.dumps(out["results"][0] if out["results"] else {},
                     ensure_ascii=False, indent=2))
