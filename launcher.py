"""Start Personal RAG and open the local HTML interface."""

from __future__ import annotations

import argparse
from pathlib import Path
import socket
import sys
import threading
import time
from urllib.error import URLError
from urllib.request import urlopen
import webbrowser


PROJECT_ROOT = Path(__file__).resolve().parent
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))


def port_is_open(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as connection:
        connection.settimeout(0.4)
        return connection.connect_ex((host, port)) == 0


def personal_rag_is_ready(url: str) -> bool:
    try:
        with urlopen(f"{url}/health/ready", timeout=1.5) as response:
            return response.status == 200
    except (OSError, URLError):
        return False


def open_when_ready(url: str, *, timeout_seconds: int = 90) -> None:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        if personal_rag_is_ready(url):
            print(f"\nPersonal RAG 已启动：{url}")
            webbrowser.open(url)
            return
        time.sleep(0.4)
    print("\n服务启动超时，请查看上方日志。", file=sys.stderr)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    url = f"http://{args.host}:{args.port}"
    if port_is_open(args.host, args.port):
        if personal_rag_is_ready(url):
            print(f"Personal RAG 已经在运行：{url}")
            if not args.no_browser:
                webbrowser.open(url)
            return
        raise SystemExit(f"端口 {args.port} 已被其他程序占用，请关闭该程序或使用 --port 指定新端口。")

    if not args.no_browser:
        threading.Thread(target=open_when_ready, args=(url,), daemon=True).start()

    import uvicorn

    uvicorn.run(
        "personal_rag.api.main:app",
        host=args.host,
        port=args.port,
        reload=False,
        access_log=True,
    )


if __name__ == "__main__":
    main()
