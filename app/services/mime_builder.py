"""RFC 2822 MIME message generator with threading headers and idempotency tags."""

import base64
import re
from email.message import EmailMessage
from email.utils import formataddr, getaddresses

_HEADER_NEWLINE_RE = re.compile(r"[\r\n]+")


def _clean_header(value: str) -> str:
    """Strip CR/LF characters to prevent header injection or ValueError."""
    return _HEADER_NEWLINE_RE.sub(" ", value).strip()


def build_mime_reply(
    from_addr: str,
    to_addr: str,
    subject: str,
    body: str,
    in_reply_to: str | None = None,
    references: str | None = None,
    idempotency_key: str | None = None,
    is_reply: bool = True,
) -> str:
    """Build an RFC 2822 MIME message for replying to an existing thread or sending a new email.

    Returns standard base64url string suitable for Gmail API send raw.
    """
    addrs = [
        (name, addr)
        for name, addr in getaddresses([_clean_header(to_addr)])
        if addr and "@" in addr
    ]
    if not addrs:
        raise ValueError("Invalid recipient email address")
    first_name, first_addr = addrs[0]
    safe_to = formataddr((first_name, first_addr)) if first_name else first_addr

    msg = EmailMessage()
    msg["From"] = _clean_header(from_addr)
    msg["To"] = safe_to

    clean_subject = _clean_header(subject)
    # Subject with Re: handling only for replies
    if is_reply:
        if not re.match(r"(?i)^re:\s*", clean_subject):
            normalized_subject = f"Re: {clean_subject}"
        else:
            normalized_subject = clean_subject
    else:
        normalized_subject = clean_subject
    msg["Subject"] = normalized_subject

    # Threading RFC headers
    clean_in_reply_to = _clean_header(in_reply_to) if in_reply_to else None
    clean_references = _clean_header(references) if references else None
    if clean_in_reply_to:
        msg["In-Reply-To"] = clean_in_reply_to
        # If references exists, append in_reply_to if not already present
        if clean_references:
            if clean_in_reply_to not in clean_references:
                msg["References"] = f"{clean_references} {clean_in_reply_to}"
            else:
                msg["References"] = clean_references
        else:
            msg["References"] = clean_in_reply_to

    # Custom idempotency tracking header
    if idempotency_key:
        msg["X-Idempotency-Key"] = _clean_header(idempotency_key)

    # Email body (UTF-8 plain text)
    msg.set_content(body, charset="utf-8")

    # Encode as base64url
    raw_bytes = msg.as_bytes()
    return base64.urlsafe_b64encode(raw_bytes).decode("ascii")
