"""Send pamoq's transactional sign-in email."""

from datetime import UTC, datetime
from html import escape

import httpx

from pamoq.config import Settings

LINK_MINUTES = 15
PENDING_COOKIE = "pamoq_email_pending"


def enabled(settings: Settings) -> bool:
    return bool(settings.brevo_api_key.get_secret_value() and settings.brevo_sender_email)


def sign_in_email(public_url: str, token: str) -> tuple[str, str]:
    base_url = public_url.rstrip("/")
    url = f"{base_url}/login/email#token={token}"
    terms_url = f"{base_url}/terms"
    privacy_url = f"{base_url}/privacy"
    copyright_notice = f"© {datetime.now(UTC).year} pamoq. All rights reserved."
    text = (f"Continue to pamoq\n\nOpen this one-time link to sign in or create your account. "
            f"It expires in {LINK_MINUTES} minutes.\n\n{url}\n\n"
            "If you didn’t request this link, you can ignore this email.\n\n"
            f"Terms of use: {terms_url}\nPrivacy policy: {privacy_url}\n{copyright_notice}")
    html = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<meta name="supported-color-schemes" content="light dark">
<title>Continue to pamoq</title>
<style>
  :root {{ color-scheme: light dark; supported-color-schemes: light dark; }}
  @media (prefers-color-scheme: dark) {{
    .page {{ background: #111111 !important; }}
    .card {{ background: #1a1a1a !important; border-color: #2c2c2c !important; }}
    .ink {{ color: #ededed !important; }}
    .muted {{ color: #a0a0a0 !important; }}
    .accent {{ color: #818cf8 !important; }}
  }}
</style>
</head>
<body class="page" style="margin:0;background:#f7f7f5;font-family:Arial,sans-serif;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" class="page"
       style="background:#f7f7f5;">
<tr><td align="center" style="padding:32px 16px;">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" class="card"
         style="max-width:480px;background:#ffffff;border:1px solid #e4e4e0;border-radius:16px;">
  <tr><td style="padding:28px;">
    <p class="ink" style="margin:0 0 28px;color:#1a1a1a;font-size:22px;font-weight:600;
                          letter-spacing:-0.5px;">pamoq<span class="accent" style="color:#4f46e5;">.</span></p>
    <h1 class="ink" style="margin:0 0 12px;color:#1a1a1a;font-size:25px;">Continue to pamoq</h1>
    <p class="muted" style="margin:0 0 24px;color:#6b6b6b;line-height:1.5;">
      Use this one-time link to sign in or create your account. It expires in {LINK_MINUTES} minutes.
    </p>
    <a href="{escape(url, quote=True)}"
       style="display:inline-block;background:#4f46e5;color:#ffffff;border-radius:8px;padding:12px 18px;
              font-size:15px;font-weight:600;text-decoration:none;">Continue to pamoq</a>
    <p class="muted" style="margin:20px 0 6px;color:#6b6b6b;font-size:14px;line-height:1.5;">
      If the button doesn’t work, copy and paste this link into your browser.
    </p>
    <p class="accent" style="margin:0;color:#4f46e5;font-size:14px;line-height:1.5;word-break:break-all;">
      {escape(url)}
    </p>
    <p class="muted" style="margin:24px 0 0;color:#6b6b6b;font-size:14px;line-height:1.5;">
      If you didn’t request this link, you can ignore this email.
    </p>
  </td></tr></table>
  <p style="margin:16px 0 6px;font-size:13px;line-height:1.5;">
    <a class="accent" style="color:#4f46e5;" href="{escape(terms_url, quote=True)}">Terms of use</a>
    <span class="muted" style="color:#6b6b6b;"> · </span>
    <a class="accent" style="color:#4f46e5;" href="{escape(privacy_url, quote=True)}">Privacy policy</a>
  </p>
  <p class="muted" style="margin:0;color:#6b6b6b;font-size:12px;line-height:1.5;">
    {copyright_notice}
  </p>
</td></tr></table>
</body></html>"""
    return text, html


async def send_link(settings: Settings, recipient: str, token: str) -> None:
    text, html = sign_in_email(settings.public_url, token)
    await send_message(settings, recipient, "Your pamoq sign-in link", text, html)


async def send_message(settings: Settings, recipient: str, subject: str,
                       text: str, html: str | None = None) -> None:
    content = {"textContent": text}
    if html is not None:
        content["htmlContent"] = html
    async with httpx.AsyncClient(timeout=10) as client:
        response = await client.post(
            "https://api.brevo.com/v3/smtp/email",
            headers={"api-key": settings.brevo_api_key.get_secret_value()},
            json={
                "sender": {"name": "pamoq", "email": settings.brevo_sender_email},
                "to": [{"email": recipient, "contactPixelTrackingConsent": False}],
                "subject": subject,
                **content,
            },
        )
        response.raise_for_status()
