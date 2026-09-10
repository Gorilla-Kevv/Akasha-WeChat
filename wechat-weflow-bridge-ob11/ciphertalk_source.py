"""
CipherTalk MCP 消息源模块。

以轮询方式替代 WeFlow 的 SSE 推送：

  list_sessions  →  找出有新消息的会话（按 lastTimestampMs 水位线判断）
  get_messages   →  拉取增量消息（order=desc + startTime 过滤）

依赖：CipherTalk 桌面端已运行，且其内部 MCP 代理已开启
（默认 http://127.0.0.1:5032，见 CipherTalk 的 mcpProxyService）。
"""

import logging
import time

import requests

import config

log = logging.getLogger("ob11-bridge")


def _clean_local_path(p):
    """把 CipherTalk 返回的 media.localPath 转成可直接 open() 的本地路径。

    实测两种格式：
      - 图片: file:///D:/CipherTalkDB/Images/xxx_thumb.jpg?v=1787831450769
      - 表情: D:\\CipherTalkDB\\Emojis\\xxx.gif
    """
    if not p:
        return None
    p = str(p)
    if p.startswith("file://"):
        p = p[len("file://"):].lstrip("/")
    if "?" in p:
        p = p.split("?", 1)[0]
    try:
        from urllib.parse import unquote
        p = unquote(p)
    except Exception:
        pass
    return p or None


def normalize_message(session, item):
    """把 CipherTalk MCP 消息转换为 bridge 内部使用的 WeFlow 风格 dict。

    CipherTalk McpMessageItem 结构（见 electron/services/mcp/types.ts）：
      messageId / timestamp / timestampMs / direction('in'|'out') / kind /
      text / sender{username,displayName,isSelf} / cursor / media{localPath,...}
    """
    if item.get("direction") == "out":
        return None  # 自己发出的消息，忽略

    kind = item.get("kind", "text") or "text"
    text = item.get("text") or ""

    session_id = session.get("sessionId", "") or ""
    is_group = session.get("kind") == "group" or "@chatroom" in session_id

    if kind == "image":
        content = "[图片]"
    elif kind == "emoji":
        content = "[动画表情]"
    elif kind == "voice":
        content = "[语音]"
    elif kind == "video":
        content = "[视频]"
    else:
        content = text or f"[{kind}]"

    sender = item.get("sender") or {}
    media = item.get("media") or {}

    return {
        "content": content,
        "type": {"voice": 34}.get(kind, 0),
        "sourceName": sender.get("displayName") or session.get("displayName") or "",
        "talkerId": sender.get("username") or "",
        "sessionId": session_id,
        "groupName": session.get("displayName") if is_group else "",
        "sessionType": "group" if is_group else "",
        "senderName": sender.get("displayName") or "",
        "rawid": f"{session_id}:{item.get('messageId')}",
        "timestamp": int(item.get("timestamp") or 0),
        "mediaType": kind,
        "mediaUrl": "",
        "media_local_path": _clean_local_path(media.get("localPath")),
    }


class CipherTalkSource:
    """CipherTalk MCP 消息源（轮询）。"""

    def __init__(self):
        self.base_url = (config.CIPHERTALK_MCP_URL or "http://127.0.0.1:5032").rstrip("/")
        self.token = config.CIPHERTALK_MCP_TOKEN or ""
        # 每个会话的消息时间戳水位线（毫秒）。首次运行只取启动之后的新消息。
        self._start_ms = int(time.time() * 1000)
        self._last_seen_ms = {}
        self._dead_sessions = set()  # 无消息表的会话（如折叠聊天占位），跳过

    # ---------- HTTP ----------

    def _headers(self):
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def _call_tool(self, tool, args):
        url = f"{self.base_url}/tool/{tool}"
        resp = requests.post(url, json={"args": args}, headers=self._headers(), timeout=60)
        if resp.status_code != 200:
            raise RuntimeError(f"MCP {tool} HTTP {resp.status_code}: {resp.text[:200]}")
        body = resp.json()
        if body.get("success") is False:
            raise RuntimeError(f"MCP {tool} 失败: {body}")
        return body.get("data", body)

    def health_check(self):
        resp = requests.get(f"{self.base_url}/health", headers=self._headers(), timeout=5)
        return resp.status_code == 200

    # ---------- 拉取 ----------

    def _list_sessions(self):
        """返回所有会话（翻页，上限 1000 个，按 sessionId 去重）。"""
        seen = set()
        sessions = []
        offset = 0
        while offset < 1000:
            payload = self._call_tool("list_sessions", {"offset": offset, "limit": 200})
            items = payload.get("items", []) if isinstance(payload, dict) else []
            for it in items:
                sid = it.get("sessionId", "")
                if sid and sid not in seen:
                    seen.add(sid)
                    sessions.append(it)
            if not items or not payload.get("hasMore"):
                break
            offset += len(items)
        return sessions

    def _fetch_latest(self, session):
        """拉取会话最新 N 条（order=desc 从最新开始，只查 1 批，避免大群扫库超时）。

        不传 startTime：CipherTalk 的 get_messages 传 startTime 时会从最新往下扫到 5000 条
        去找匹配（活跃群会 30s 超时）；改为拉最新一批，再由 poll_once 按时间戳过滤。
        """
        session_id = session.get("sessionId", "")
        payload = self._call_tool("get_messages", {
            "sessionId": session_id,
            "order": "desc",
            "limit": 50,
            "includeMediaPaths": True,
        })
        return payload.get("items", []) if isinstance(payload, dict) else []

    def poll_once(self):
        """生成器：逐会话拉取新消息并 yield（WeFlow 风格 dict）。

        每处理完一个会话就 yield 该会话的新消息，让上层（_handle_incoming）尽早处理，
        而不是等所有会话（可能很慢的大群）都拉完才返回。
        """
        for session in self._list_sessions():
            session_id = session.get("sessionId", "")
            if session_id.startswith("@placeholder") or session_id in self._dead_sessions:
                continue  # 折叠聊天占位 / 无消息表的会话，跳过

            last_ms = max(self._last_seen_ms.get(session_id, 0), self._start_ms)

            # 会话无新活动则跳过（用 lastTimestampMs 快速判断，避免逐会话扫库）
            if (session.get("lastTimestampMs") or 0) <= last_ms:
                continue

            try:
                items = self._fetch_latest(session)
            except Exception as e:
                if "SESSION_NOT_FOUND" in str(e):
                    self._dead_sessions.add(session_id)
                    log.debug(f"[CipherTalk] 会话 {session_id} 无消息表，跳过")
                else:
                    log.warning(f"[CipherTalk] 拉取会话 {session_id} 失败: {e}")
                continue

            max_item_ms = self._last_seen_ms.get(session_id, 0)
            for item in items:
                ts_ms = item.get("timestampMs") or (item.get("timestamp") or 0) * 1000
                if ts_ms > max_item_ms:
                    max_item_ms = ts_ms
                if ts_ms <= last_ms:
                    continue  # 早于水位线的旧消息，跳过
                norm = normalize_message(session, item)
                if norm is not None:
                    yield norm

            # 推进水位线：用最新消息时间戳；没拉到则用会话最后活动时间兜底。
            new_watermark = max(max_item_ms, self._last_seen_ms.get(session_id, 0))
            if not items:
                new_watermark = max(new_watermark, session.get("lastTimestampMs") or 0)
            self._last_seen_ms[session_id] = new_watermark
