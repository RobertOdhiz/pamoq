"""Transactional pamoq emails with a consistent, email-client-safe layout."""

from datetime import UTC, datetime
from html import escape

import httpx

from pamoq.config import Settings

LINK_MINUTES = 15
PENDING_COOKIE = "pamoq_email_pending"


def enabled(settings: Settings) -> bool:
    return bool(settings.brevo_api_key.get_secret_value() and settings.brevo_sender_email)


def email_html(*, title: str, label: str, message: str, action: str, url: str,
               detail_label: str = "", detail: str = "", note: str = "",
               legal_base: str = "") -> str:
    """One primary action; all dynamic content is escaped before it enters HTML."""
    title, label, message, action = map(escape, (title, label, message, action))
    detail_label, detail, note = map(escape, (detail_label, detail, note))
    url = escape(url, quote=True)
    legal_block = ""
    if legal_base:
        base = escape(legal_base.rstrip("/"), quote=True)
        legal_block = (f'<tr><td class="muted gutter" style="padding:16px 28px 0;color:#716d79;'
                       f'font-size:12px;line-height:18px;">'
                       f'<a class="label" href="{base}/terms" style="color:#6251d7;">Terms of use</a> · '
                       f'<a class="label" href="{base}/privacy" style="color:#6251d7;">Privacy policy</a>'
                       f'</td></tr>')
    detail_block = (f'<tr><td class="gutter" style="padding:0 28px 22px;"><table role="presentation" width="100%" '
                    f'cellpadding="0" cellspacing="0" class="detail" style="background:#f6f5fb;'
                    f'border:1px solid #e5e2f3;border-radius:10px;"><tr><td style="padding:14px 16px;">'
                    f'<span class="muted" style="display:block;color:#625f70;font-size:12px;'
                    f'line-height:18px;">{detail_label}</span><strong class="ink" style="color:#201b32;'
                    f'font-size:15px;line-height:22px;word-break:break-word;">{detail}</strong>'
                    f'</td></tr></table></td></tr>') if detail else ""
    note_block = (f'<tr><td class="muted gutter" style="padding:18px 28px 0;color:#625f70;'
                  f'font-size:13px;line-height:20px;">{note}</td></tr>') if note else ""
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark"><title>{title}</title>
<style>@media only screen and (max-width: 480px) {{
 .gutter {{padding-left:20px!important;padding-right:20px!important}}
 .outer {{padding-top:24px!important;padding-bottom:24px!important}}
}}
@media (prefers-color-scheme: dark) {{
 .page {{background:#121118!important}} .card {{background:#1d1b26!important;border-color:#383443!important}}
 .ink {{color:#f5f2fb!important}} .muted {{color:#bbb5c8!important}}
 .label {{color:#b3a4ff!important}} .detail {{background:#272332!important;border-color:#40394e!important}}
}}</style></head>
<body class="page" style="margin:0;background:#f7f7f5;font-family:Arial,Helvetica,sans-serif;">
<div style="display:none;max-height:0;overflow:hidden;opacity:0;">{message}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" class="page" style="background:#f7f7f5;">
<tr><td class="outer" align="center" style="padding:32px 16px;">
<!--[if mso]><table role="presentation" width="520" cellpadding="0" cellspacing="0"><tr><td><![endif]-->
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:520px;text-align:left;">
<tr><td><table role="presentation" width="100%" cellpadding="0" cellspacing="0" class="card" style="background:#fff;border:1px solid #e7e4e0;border-radius:14px;">
<tr><td class="gutter" style="padding:26px 28px 22px;"><span class="ink" style="color:#201b32;font-size:22px;font-weight:700;letter-spacing:-.7px;">pamoq<span class="label" style="color:#6251d7;">.</span></span></td></tr>
<tr><td class="label gutter" style="padding:0 28px;color:#6251d7;font-size:11px;line-height:16px;font-weight:700;letter-spacing:1.2px;text-transform:uppercase;">{label}</td></tr>
<tr><td class="ink gutter" style="padding:8px 28px 0;color:#201b32;font-size:26px;line-height:33px;font-weight:700;">{title}</td></tr>
<tr><td class="muted gutter" style="padding:12px 28px 22px;color:#625f70;font-size:15px;line-height:23px;">{message}</td></tr>
{detail_block}
<tr><td class="gutter" style="padding:0 28px;">
<table role="presentation" cellpadding="0" cellspacing="0"><tr><td align="center" bgcolor="#4f46e5" style="background:#4f46e5;border-radius:8px;mso-padding-alt:12px 22px;">
<a href="{url}" style="display:inline-block;padding:12px 22px;color:#fff;font-size:14px;line-height:20px;font-weight:700;text-decoration:none;text-align:center;mso-padding-alt:0;">{action}</a>
</td></tr></table></td></tr>
<tr><td class="muted gutter" style="padding:18px 28px 0;color:#625f70;font-size:12px;line-height:18px;">
If the button doesn’t open, use this link or paste it into your browser.<br>
<a class="label" href="{url}" style="color:#6251d7;word-break:break-all;overflow-wrap:anywhere;">{url}</a></td></tr>
{note_block}
<tr><td height="26" style="height:26px;font-size:0;line-height:0;">&nbsp;</td></tr>
</table></td></tr>
{legal_block}
<tr><td class="muted gutter" style="padding:12px 28px 0;color:#716d79;font-size:12px;line-height:18px;">© {datetime.now(UTC).year} pamoq. All rights reserved.</td></tr>
</table><!--[if mso]></td></tr></table><![endif]-->
</td></tr></table></body></html>"""


def sign_in_email(public_url: str, token: str) -> tuple[str, str]:
    base_url = public_url.rstrip("/")
    url = f"{base_url}/login/email#token={token}"
    text = (f"Sign in to pamoq\n\nUse this one-time link to sign in or create your account. "
            f"It expires in {LINK_MINUTES} minutes.\n\n{url}\n\n"
            "If you did not request this link, you can ignore this email.\n\n"
            f"Terms of use: {base_url}/terms\nPrivacy policy: {base_url}/privacy\n"
            f"© {datetime.now(UTC).year} pamoq. All rights reserved.")
    html = email_html(title="Sign in to pamoq", label="Secure sign-in",
                      message=f"Use this one-time link to sign in or create your account. It expires in {LINK_MINUTES} minutes.",
                      action="Continue to pamoq", url=url,
                      note="If you did not request this link, you can ignore this email.",
                      legal_base=base_url)
    return text, html


def invitation_email(url: str, invited_by: str, workspace: str) -> tuple[str, str]:
    text = (f"{invited_by} invited you to {workspace} on pamoq.\n\n"
            f"Sign in with this email address, then accept the invitation: {url}\n\n"
            "This invitation expires in seven days.")
    html = email_html(title="Join the workspace", label="Workspace invitation",
                      message=f"{invited_by} invited you to collaborate in pamoq. Sign in with this email address to accept.",
                      detail_label="Workspace", detail=workspace, action="View invitation", url=url,
                      note="This invitation expires in seven days. If you were not expecting it, you can ignore this email.")
    return text, html


def incident_email(url: str, reference: str) -> tuple[str, str]:
    text = (f"A pamoq issue was reported.\n\nReference: {reference}\n\n"
            f"Open the private, read-only incident view: {url}\n\nThis link expires in seven days.")
    html = email_html(title="Issue reported", label="Private diagnostic",
                      message="A user reported an issue. Open the read-only incident view to inspect its events and ask diagnostic questions.",
                      detail_label="Reference", detail=reference, action="Open incident", url=url,
                      note="Private link · expires in seven days · read-only access. Keep this email private.")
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
