"""
启动预检：检查 config.json、消息源（CipherTalk / WeFlow）、AstrBot、桌面微信是否就绪。

独立于 config.py（config 模块在 config.json 缺失时会直接报错），直接读 JSON。
退出码：0 = 全部就绪；1 = 存在问题（启动脚本据此给出提示，但允许继续启动）。
"""

import json
import os
import socket
import sys

# 强制 stdout/stderr 走 UTF-8，避免 GBK 控制台（或输出被重定向）下 emoji 触发 UnicodeEncodeError。
# start.bat 里已执行 chcp 65001，二者配合可正确显示中文与 emoji。
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

try:
    import requests
except ImportError:
    print("  ❌ 缺少依赖 requests，请先运行：pip install -r requirements.txt")
    sys.exit(1)

BRIDGE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.path.join(BRIDGE_DIR, "config.json")


def ok(msg):
    print(f"  ✅ {msg}")


def warn(msg):
    print(f"  ❌ {msg}")


def parse_ws_url(url):
    """ws://host:port/path -> (host, port)"""
    try:
        rest = url.split("://", 1)[1]
        hostport = rest.split("/", 1)[0]
        if ":" in hostport:
            host, port = hostport.rsplit(":", 1)
            return host, int(port)
        return hostport, 80
    except Exception:
        return None, None


def check_tcp(host, port, timeout=3):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        s.connect((host, port))
        return True
    except Exception:
        return False
    finally:
        s.close()


def check_wechat():
    """桌面微信是否在运行（UIA 发送依赖）。进程名按 3.x/4.x 兼容匹配。"""
    try:
        import subprocess
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "Get-Process | Where-Object { $_.ProcessName -match 'wechat|weixin' } | Select-Object -First 1 -ExpandProperty ProcessName"],
            capture_output=True, text=True, timeout=10,
        )
        name = (out.stdout or "").strip()
        if name:
            ok(f"检测到桌面微信进程: {name}")
            return True
        warn("未检测到桌面微信进程（发送消息靠 UIA 操作微信窗口，请确认已登录桌面微信）")
        return False
    except Exception as e:
        warn(f"检查桌面微信进程失败: {e}")
        return False


def main():
    print("=== 启动预检 ===")
    problems = []

    if not os.path.exists(CONFIG_FILE):
        warn("config.json 不存在，请先复制 config.example.json 并填写配置")
        return 1

    with open(CONFIG_FILE, "r", encoding="utf-8") as f:
        cfg = json.load(f)

    # ---- 消息源 ----
    source = cfg.get("source", "weflow")
    if source == "ciphertalk":
        url = (cfg.get("ciphertalk_mcp_url") or "http://127.0.0.1:5032").rstrip("/")
        token = cfg.get("ciphertalk_mcp_token") or ""
        try:
            r = requests.get(f"{url}/health", timeout=5)
            if r.status_code == 200:
                ok(f"CipherTalk MCP 可达: {url}")
                if token:
                    r2 = requests.get(f"{url}/status", headers={"Authorization": f"Bearer {token}"}, timeout=5)
                    if r2.status_code == 200:
                        ok("CipherTalk MCP token 有效")
                    else:
                        warn(f"CipherTalk MCP token 无效 (HTTP {r2.status_code})，请核对 ciphertalk_mcp_token")
                        problems.append("ciphertalk token")
            else:
                warn(f"CipherTalk MCP 未响应 (HTTP {r.status_code})")
                problems.append("ciphertalk")
        except Exception as e:
            warn(f"无法连接 CipherTalk MCP ({e})，请确认密语已运行且 MCP 代理已开启")
            problems.append("ciphertalk")
    else:
        url = cfg.get("weflow_base_url", "http://127.0.0.1:5031")
        token = cfg.get("access_token", "")
        try:
            r = requests.get(f"{url}/api/v1/messages?limit=1&access_token={token}", timeout=5)
            if r.status_code == 200:
                ok(f"WeFlow API 可达: {url}")
            elif r.status_code == 401:
                warn("WeFlow Access Token 无效")
                problems.append("weflow token")
            else:
                warn(f"WeFlow API 响应异常 (HTTP {r.status_code})")
                problems.append("weflow")
        except Exception as e:
            warn(f"无法连接 WeFlow ({e})")
            problems.append("weflow")

    # ---- AstrBot ----
    ob_url = cfg.get("astrbot_ob_url", "ws://127.0.0.1:11229/ws")
    host, port = parse_ws_url(ob_url)
    if host and port:
        if check_tcp(host, port):
            ok(f"AstrBot 端口可达: {host}:{port}")
        else:
            warn(f"AstrBot 未运行或端口不通: {host}:{port}（请确认 aiocqhttp 已开启，且端口与 astrbot_ob_url 一致）")
            problems.append("astrbot")
    else:
        warn(f"无法解析 astrbot_ob_url: {ob_url}")
        problems.append("astrbot url")

    # ---- 桌面微信 ----
    check_wechat()

    print()
    if problems:
        print(f"发现 {len(problems)} 个问题，桥接可能无法正常工作。")
        return 1
    print("预检通过，准备启动桥接...")
    return 0


if __name__ == "__main__":
    sys.exit(main())
