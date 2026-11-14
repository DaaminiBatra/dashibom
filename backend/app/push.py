"""Web push notifications (they appear on the iPhone, and from there on the
Apple Watch). Requires VAPID keys; see docs/deploy.md."""
from __future__ import annotations

import json

from .config import settings


class PushUnavailable(RuntimeError):
    pass


def send(subscription: dict, title: str, body: str, url: str = "/review") -> bool:
    """Returns False if the subscription is gone (should be deleted)."""
    if not settings.vapid_private_key:
        raise PushUnavailable("VAPID keys are not configured")
    from pywebpush import WebPushException, webpush
    try:
        webpush(
            subscription_info={"endpoint": subscription["endpoint"],
                               "keys": {"p256dh": subscription["p256dh"],
                                        "auth": subscription["auth"]}},
            data=json.dumps({"title": title, "body": body, "url": url}),
            vapid_private_key=settings.vapid_private_key,
            vapid_claims={"sub": settings.vapid_subject},
            ttl=3600,
        )
        return True
    except WebPushException as e:
        status = getattr(e.response, "status_code", None)
        if status in (404, 410):
            return False
        raise
