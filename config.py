"""配置加载：只认 .env + 环境变量，不把任何 key 写进代码。

LLM 走 OpenAI 兼容接口：agent2api 反代、DeepSeek 官方 API 等都只改这里。
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def _load_env_file():
    env_path = BASE_DIR / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip())


_load_env_file()

# httpx 解析 NO_PROXY 时会被 [::1] 这类带方括号的 IPv6 条目卡住（Invalid port），
# 部分公司/云环境默认带这种值，这里统一清洗掉方括号条目。
for _k in ("NO_PROXY", "no_proxy"):
    if os.getenv(_k):
        _clean = ",".join(e for e in os.environ[_k].split(",") if "[" not in e)
        os.environ[_k] = _clean or "localhost"

# ---- LLM（OpenAI 兼容）----
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "http://localhost:8000/v1")
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_MODEL = os.getenv("LLM_MODEL", "deepseek-chat")

# ---- 搜索后端（有哪个用哪个，融合层会自动合并）----
SEARXNG_URL = os.getenv("SEARXNG_URL", "")          # 例: https://searx.example.com
TAVILY_API_KEY = os.getenv("TAVILY_API_KEY", "")
BRAVE_API_KEY = os.getenv("BRAVE_API_KEY", "")

# ---- 通用 ----
HTTP_TIMEOUT = float(os.getenv("HTTP_TIMEOUT", "15"))
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
