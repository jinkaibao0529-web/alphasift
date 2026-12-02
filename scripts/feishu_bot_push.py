#!/usr/bin/env python3
"""把 AlphaSift 的每日卡片推送到飞书自建应用机器人（私聊，不需要建群）。

用法:
    FEISHU_APP_ID=cli_xxx FEISHU_APP_SECRET=xxx FEISHU_OPEN_ID=ou_xxx \
        python scripts/feishu_bot_push.py track/site/daily_card.md

缺任意一个环境变量时静默跳过（exit 0），不会让 CI 变红。
"""

from __future__ import annotations

import json
import os
import pathlib
import sys
import urllib.error
import urllib.request

from alphasift.jsonutil import dumps_strict_json

FEISHU_BASE = "https://open.feishu.cn/open-apis"
MAX_CARD_CHARS = 12000


def _post(url: str, payload: dict, token: str | None = None, timeout: int = 20) -> dict:
    data = dumps_strict_json(payload, indent=None).encode("utf-8")
    headers = {"Content-Type": "application/json; charset=utf-8"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def tenant_token(app_id: str, app_secret: str) -> str:
    body = _post(
        f"{FEISHU_BASE}/auth/v3/tenant_access_token/internal",
        {"app_id": app_id, "app_secret": app_secret},
    )
    if body.get("code") != 0:
        raise RuntimeError(f"tenant_access_token failed: {body.get('code')} {body.get('msg')}")
    return body["tenant_access_token"]


def send(receive_id: str, receive_id_type: str, msg_type: str, content: dict, token: str) -> dict:
    return _post(
        f"{FEISHU_BASE}/im/v1/messages?receive_id_type={receive_id_type}",
        {
            "receive_id": receive_id,
            "msg_type": msg_type,
            "content": dumps_strict_json(content, indent=None),
        },
        token=token,
    )


def build_card(markdown: str, title: str) -> dict:
    return {
        "config": {"wide_screen_mode": True, "enable_forward": True},
        "header": {
            "template": "blue",
            "title": {"tag": "plain_text", "content": title},
        },
        "elements": [{"tag": "markdown", "content": markdown}],
    }


def main() -> int:
    app_id = os.getenv("FEISHU_APP_ID", "").strip()
    app_secret = os.getenv("FEISHU_APP_SECRET", "").strip()
    receive_id = os.getenv("FEISHU_OPEN_ID", "").strip()
    receive_type = "open_id"
    if not receive_id:
        receive_id = os.getenv("FEISHU_CHAT_ID", "").strip()
        receive_type = "chat_id" if receive_id.startswith("oc_") else "open_id"
    if not (app_id and app_secret and receive_id):
        print("[feishu] credentials incomplete, skip push")
        return 0

    path = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "track/site/daily_card.md")
    if not path.is_file():
        print(f"[feishu] card not found: {path}, skip push")
        return 0

    markdown = path.read_text(encoding="utf-8").strip()
    if not markdown:
        print("[feishu] card is empty, skip push")
        return 0
    truncated = False
    if len(markdown) > MAX_CARD_CHARS:
        markdown = markdown[:MAX_CARD_CHARS] + "\n\n…（卡片过长已截断，完整版见仓库 track/site/daily_report.html）"
        truncated = True

    title = os.getenv("FEISHU_CARD_TITLE", "AlphaSift 每日选股").strip() or "AlphaSift 每日选股"
    try:
        token = tenant_token(app_id, app_secret)
    except Exception as exc:  # noqa: BLE001
        print(f"[feishu] token error: {exc}")
        return 1

    try:
        body = send(receive_id, receive_type, "interactive", build_card(markdown, title), token)
        if body.get("code") != 0:
            print(f"[feishu] card rejected ({body.get('code')} {body.get('msg')}), falling back to text")
            body = send(receive_id, receive_type, "text", {"text": f"{title}\n\n{markdown}"}, token)
        if body.get("code") != 0:
            print(f"[feishu] failed: {body.get('code')} {body.get('msg')}")
            return 1
        print(f"[feishu] pushed message_id={body.get('data', {}).get('message_id')} chars={len(markdown)} truncated={truncated}")
        return 0
    except urllib.error.HTTPError as exc:
        print(f"[feishu] http error {exc.code}: {exc.read()[:300]!r}")
        return 1
    except Exception as exc:  # noqa: BLE001
        print(f"[feishu] unexpected error: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
