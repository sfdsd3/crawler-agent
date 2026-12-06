"""命令行聊天入口（检查点2）：多轮 REPL，/clear 清空上下文，/exit 退出。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402
from agent import SYSTEM_PROMPT, chat_once  # noqa: E402


def main():
    if not config.LLM_API_KEY:
        print("⚠️  还没配置 LLM_API_KEY：复制 .env.example 为 .env，"
              "填入 agent2api 反代（或任意 OpenAI 兼容接口）的地址和 key。")
        print("   工具层可独立演示： python demo.py search 关键词 / python demo.py fetch URL\n")
    history = [{"role": "system", "content": SYSTEM_PROMPT}]
    print(f"crawler-agent 已启动（模型: {config.LLM_MODEL} @ {config.LLM_BASE_URL}）")
    print("输入问题开始聊天；/clear 清空上下文，/exit 退出。\n")
    while True:
        try:
            user_input = input("你 > ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not user_input:
            continue
        if user_input in ("/exit", "/quit"):
            break
        if user_input == "/clear":
            history = [{"role": "system", "content": SYSTEM_PROMPT}]
            print("（上下文已清空）\n")
            continue
        try:
            answer = chat_once(history, user_input)
        except Exception as e:
            print(f"出错了: {e}\n")
            history = history[:1]  # 回滚到只剩 system，避免脏历史
            continue
        print(f"\n助手 > {answer}\n")


if __name__ == "__main__":
    main()
