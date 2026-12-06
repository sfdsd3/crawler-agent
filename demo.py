"""工具层独立演示（不需要 LLM key，方便单独检查 search / fetch 进度）。

用法:
  python demo.py search <关键词...>   # 多后端融合搜索
  python demo.py fetch <URL>          # 抓取并提取正文
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tools.fetch import fetch_url  # noqa: E402
from tools.search import web_search  # noqa: E402


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return
    cmd, arg = sys.argv[1], " ".join(sys.argv[2:])
    if cmd == "search":
        out = web_search(arg)
        print(f"启用后端: {out['backends_used']}  失败: {out['errors']}\n")
        for i, r in enumerate(out["results"], 1):
            print(f"{i}. [{'+'.join(r['sources'])}] {r['title']}")
            print(f"   {r['url']}\n   {r['snippet'][:120]}")
    elif cmd == "fetch":
        out = fetch_url(arg)
        print(json.dumps({**out, "content": out["content"][:800]},
                         ensure_ascii=False, indent=2))
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
