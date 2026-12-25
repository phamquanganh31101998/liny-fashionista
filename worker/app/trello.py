"""Tạo thẻ Trello từ góp ý của người dùng."""

from typing import Any

import httpx2 as httpx

from app.config import get_settings

URL = "https://api.trello.com/1/cards"
MAX_TITLE = 80
KINDS = {"bug": "Lỗi", "idea": "Góp ý"}


class TrelloBusy(Exception):
    """Quá nhiều yêu cầu hoặc Trello đang hỏng: thử lại sau."""


class TrelloRejected(Exception):
    """Sai key, token hoặc cột: thử lại cũng vô ích. Nội dung không chứa key hay token."""


# Lỗi tạm thời, đáng để thử lại.
TRANSIENT = (httpx.TransportError, TrelloBusy)

post = httpx.post  # test thay bằng Trello giả


def make_card(feedback: dict[str, Any]) -> dict[str, str]:
    settings = get_settings()
    lists = {"bug": settings.trello_bug_list_id, "idea": settings.trello_idea_list_id}
    kind, message = feedback["kind"], feedback["message"]
    title = " ".join(message.split())
    if len(title) > MAX_TITLE:
        title = title[: MAX_TITLE - 1].rstrip() + "…"
    return {
        "idList": lists[kind],
        "name": f"[{KINDS[kind]}] {title}",
        "desc": f"{message}\n\n---\nGửi từ app bởi {feedback['username']},"
        f" {feedback['sent_at']} (giờ Việt Nam)",
        "pos": "top",
    }


def create_card(feedback: dict[str, Any]) -> str:
    """Trả về địa chỉ thẻ vừa tạo."""
    settings = get_settings()
    key = settings.trello_api_key.get_secret_value().strip()
    token = settings.trello_token.get_secret_value().strip()
    response = post(
        URL,
        json=make_card(feedback),
        # Để ở header chứ không ở địa chỉ, vì địa chỉ hay bị ghi vào log.
        headers={"Authorization": f'OAuth oauth_consumer_key="{key}", oauth_token="{token}"'},
        timeout=15,
    )
    if response.status_code == 429 or response.status_code >= 500:
        raise TrelloBusy(f"Trello trả {response.status_code}")
    if response.status_code != 200:
        raise TrelloRejected(f"Trello trả {response.status_code}: {response.text[:200]}")
    return response.json()["shortUrl"]
