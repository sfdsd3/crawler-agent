"""Agent 主循环：OpenAI 兼容接口 + 工具调用（web_search / web_fetch）。

模型自己决定何时搜、搜什么、抓哪条链接；工具结果回喂模型，直到给出最终回答。
接口只认 OpenAI 格式，所以 agent2api 反代 / DeepSeek / 官方 API 换 .env 即可。
"""
import json
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402
from tools.fetch import fetch_url  # noqa: E402
from tools.search import web_search  # noqa: E402

SYSTEM_PROMPT = """你是一个带联网能力的助手。遇到需要最新信息、事实核查或具体网页内容的问题时，
先用 web_search 搜索，再用 web_fetch 抓取最相关的页面原文，然后基于原文回答。
回答时给出处链接。不知道就说不知道，不要编造。"""

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": "多后端融合搜索网络，返回标题、链接、摘要和来源后端",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "搜索关键词"},
                    "top_n": {"type": "integer", "description": "返回条数，默认8"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "web_fetch",
            "description": "抓取指定网页的正文内容（已做正文提取）",
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "网页完整 URL"},
                },
                "required": ["url"],
            },
        },
    },
]

MAX_ROUNDS = 6  # 单个问题最多几轮工具调用，防止死循环


def _call_llm(messages: list[dict]) -> dict:
    with httpx.Client(timeout=120) as c:
        resp = c.post(
            config.LLM_BASE_URL.rstrip("/") + "/chat/completions",
            headers={"Authorization": f"Bearer {config.LLM_API_KEY}"},
            json={"model": config.LLM_MODEL, "messages": messages,
                  "tools": TOOLS, "temperature": 0.3},
        )
        resp.raise_for_status()
    return resp.json()["choices"][0]["message"]


def _run_tool(name: str, args: dict) -> str:
    if name == "web_search":
        out = web_search(args["query"], top_n=args.get("top_n", 8))
        return json.dumps(out, ensure_ascii=False)
    if name == "web_fetch":
        return json.dumps(fetch_url(args["url"]), ensure_ascii=False)
    return json.dumps({"error": f"未知工具 {name}"}, ensure_ascii=False)


def chat_once(history: list[dict], user_input: str,
              verbose: bool = True) -> str:
    """跑一轮对话（含工具循环），返回最终回答，并把过程写回 history。"""
    history.append({"role": "user", "content": user_input})
    for _ in range(MAX_ROUNDS):
        msg = _call_llm(history)
        history.append(msg)
        tool_calls = msg.get("tool_calls") or []
        if not tool_calls:
            return msg.get("content") or ""
        for call in tool_calls:
            fn = call["function"]
            args = json.loads(fn.get("arguments") or "{}")
            if verbose:
                print(f"  [调用工具] {fn['name']}({args})", file=sys.stderr)
            result = _run_tool(fn["name"], args)
            history.append({"role": "tool", "tool_call_id": call["id"],
                            "content": result})
    return "（工具调用轮数用完，未能得出最终回答）"
