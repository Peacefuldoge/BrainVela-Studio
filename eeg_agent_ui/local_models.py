"""Discover only models served by the session's configured loopback endpoint."""
import http.client
import json
import os
from urllib.parse import urlsplit

from eeg_agent_ui.rag_format import setting


DEEPSEEK = "https://api.deepseek.com"
CLOUD_MODELS = ("deepseek-flash", "deepseek-v4-pro")


def is_cloud(url):
    return url.rstrip("/") in (DEEPSEEK, DEEPSEEK + "/v1")


def cloud_ready():
    return bool(setting("DEEPSEEK_API_KEY", os.getenv("DEEPSEEK_API_KEY", "")).strip())


def local_endpoint(url):
    if not is_cloud(url):
        return url
    configured = setting("LLM_BASE_URL")
    return configured if configured and not is_cloud(configured) else "http://127.0.0.1:8000/v1"


def discover(base_url):
    try:
        url = urlsplit(base_url)
        if (url.scheme not in ("http", "https") or url.hostname not in ("localhost", "127.0.0.1", "::1")
                or url.username is not None or url.query or url.fragment):
            return {"models": [], "notice": "仅自动检测本机模型服务，当前配置保持不变。"}
        client = http.client.HTTPSConnection if url.scheme == "https" else http.client.HTTPConnection
        connection = client(url.hostname, url.port, timeout=2)
        try:
            key = setting("LLM_API_KEY")
            headers = {"Authorization": "Bearer " + key} if key else {}
            connection.request("GET", url.path.rstrip("/") + "/models", headers=headers)
            response = connection.getresponse()
            if response.status != 200:
                return {"models": [], "notice": f"模型服务返回 HTTP {response.status}，请检查服务配置。"}
            payload = json.loads(response.read(1024 * 1024))
        finally:
            connection.close()
        if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
            raise ValueError("Invalid model list")
        names = [item.get("id") for item in payload["data"] if isinstance(item, dict)]
        models = list(dict.fromkeys(name for name in names if isinstance(name, str) and name.strip()))
        if models:
            return {"models": models}
        return {"models": [], "notice": "本地服务尚未加载模型，启动后请刷新。"}
    except (OSError, http.client.HTTPException, ValueError):
        return {"models": [], "notice": "无法读取本地模型列表，请检查服务并刷新。"}
