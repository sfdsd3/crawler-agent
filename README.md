# crawler-agent

一个带联网能力的**命令行聊天 Agent**：用户在终端提问，模型自主决定调用
`web_search` / `web_fetch` 工具查证，再基于网页原文回答并给出处。

## 架构

```
chat.py    命令行 REPL（多轮对话、/clear、/exit）
agent.py   工具调用循环（OpenAI 兼容接口，模型决定何时搜/抓）
tools/
  search.py  多后端搜索 + RRF 融合
  fetch.py   网页抓取 + 正文提取（三级降级）
config.py  .env 配置（接口地址、key、后端开关）
demo.py    工具层独立演示（无需 LLM key）
```

## web-search：多后端融合

| 后端 | 类型 | 启用条件 |
|---|---|---|
| DuckDuckGo | 直抓 HTML 页 | 默认（免 key） |
| Bing | 直抓搜索页 | 默认（免 key） |
| SearXNG | 聚合 API | 配置 `SEARXNG_URL` |
| Tavily | 搜索 API | 配置 `TAVILY_API_KEY` |
| Brave | 搜索 API | 配置 `BRAVE_API_KEY` |

所有后端**并发**查询，结果用 **RRF（Reciprocal Rank Fusion）** 融合：
每个后端按名次贡献 `1/(k+rank)` 分，同一 URL 跨后端累加；
融合前先做 URL 归一化（去 `www.`、`utm_*` 参数、尾斜杠）去重，
每条结果标注命中它的后端（`sources`），多后端共同命中的结果自然靠前。

## web-fetch：三级降级

1. `httpx` 直抓 → `trafilatura` 正文提取
2. 提取结果过短 → BeautifulSoup 粗提兜底
3. 直抓被拦/失败 → Scrapling 兜底（可选依赖，装了才启用）

正文截断到 12000 字符再喂模型，避免撑爆上下文。

## 快速开始

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # 填 LLM 接口（agent2api 反代或任意 OpenAI 兼容 API）

python demo.py search 大模型 最新发布     # 先单独验搜索（免 key）
python demo.py fetch https://example.com  # 再验抓取（免 key）
python chat.py                            # 启动命令行聊天
```

## 设计说明（查重/答辩要点）

- **接口解耦**：LLM 只认 OpenAI 兼容格式，换反代/换官方 API 只改 `.env`。
- **融合而非拼接**：RRF 按名次融合而非简单合并去重，多源共识自动加权。
- **抓取分层**：快路径（直抓+提取）与慢路径（Scrapling）分级，速度与成功率兼顾。
