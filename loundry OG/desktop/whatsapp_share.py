"""Free, zero-account WhatsApp sharing via click-to-chat links.

WhatsApp's click-to-chat links (``wa.me`` / ``whatsapp://``) can pre-fill a
message but **cannot attach a file** — that is a platform limitation, not
something a parameter or an API key can fix. So this module does the two things
that are actually possible without an account, in this order:

1. open the chat with the bill summary already typed, and
2. reveal the generated PDF in the file manager so the owner attaches it with
   the paperclip / "+" button.

It needs no Meta account, no token and makes no network call, so it cannot be
rate-limited or billed. ``whatsapp_web`` can attach the PDF automatically through
the user's own logged-in session; pick between the two with ``WHATSAPP_MODE``
— see :func:`share_mode`.

Usage:
    from whatsapp_share import build_share, open_chat, reveal_file
    link = build_share("9876543210", "invoices/REG-2026-0001.pdf", caption)
    open_chat(link.url, link.to, link.message)   # opens the WhatsApp chat
    reveal_file(link.pdf)        # Explorer/Finder opens with the PDF selected
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import webbrowser
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

import whatsapp_service
from whatsapp_service import normalize_mobile

MODE_LINK = "link"              # free: pre-filled chat, manual attach
MODE_WEB = "web"                # WhatsApp Web automation: auto-attach, no API
VALID_MODES = (MODE_LINK, MODE_WEB)

# invoice_pdf.build_caption ends with a claim that only an attachment can keep.
_ATTACHED_CLAIM = re.compile(r"\s*Your invoice PDF is attached\.\s*$", re.IGNORECASE)


@dataclass(frozen=True)
class ShareLink:
    """A prepared click-to-chat link plus the file the user must attach."""

    to: str          # E.164 recipient, e.g. "+919876543210"
    url: str         # https://wa.me/<digits>?text=<encoded>
    pdf: str         # absolute path of the PDF to attach manually
    message: str     # the same text that is pre-filled in the chat

    @property
    def manual_attach(self):
        """Click-to-chat never carries the file; the owner attaches it."""
        return True


# ------------------------------------------------------------------- settings
def share_mode():
    """Return ``"link"`` or ``"web"``.

    ``WHATSAPP_MODE`` wins when set to a valid value. With no explicit setting
    the answer is always ``link``: ``web`` is unofficial automation that must
    be a deliberate opt-in, and a click must always open WhatsApp.
    """
    env = os.environ.get("WHATSAPP_MODE")
    if not (env or "").strip():
        env = whatsapp_service.load_env_file().get("WHATSAPP_MODE")
    mode = (env or "").strip().lower()
    if mode in VALID_MODES:
        return mode
    return MODE_LINK


# ---------------------------------------------------------------- link building
def for_link(message):
    """Make a Cloud-API caption true for a click-to-chat link.

    ``build_caption`` ends with "Your invoice PDF is attached.", which is only
    true when the API attaches it. A link carries no file, so drop the claim
    instead of telling the customer to expect something that never arrives.
    """
    return _ATTACHED_CLAIM.sub("", message or "").strip()


def wa_deep_link(number, text="", country_code=None):
    """Build a click-to-chat URL for ``number``. Raises on an unusable number."""
    e164 = normalize_mobile(number, country_code)
    digits = e164.lstrip("+")
    return f"https://wa.me/{digits}?text={quote(text or '', safe='')}"


def build_share(number, pdf_path, message="", country_code=None):
    """Validate the number and prepare a :class:`ShareLink`.

    Pure and side-effect free, so it is safe to call from a worker thread.
    Raises ``WhatsAppValidationError`` when the mobile number is unusable.
    """
    e164 = normalize_mobile(number, country_code)
    digits = e164.lstrip("+")
    path = Path(pdf_path)
    try:
        pdf = str(path.resolve())
    except OSError:                      # exotic path; keep what we were given
        pdf = str(path)
    text = for_link(message)
    return ShareLink(
        to=e164,
        url=f"https://wa.me/{digits}?text={quote(text, safe='')}",
        pdf=pdf,
        message=text,
    )


# --------------------------------------------------------------- OS hand-off
def protocol_link(number, text="", country_code=None):
    """``whatsapp://send?...`` URL that opens the WhatsApp desktop app."""
    e164 = normalize_mobile(number, country_code)
    link = f"whatsapp://send?phone={e164.lstrip('+')}"
    if text:
        link += f"&text={quote(text, safe='')}"
    return link


def open_chat(url, number=None, text=None):
    """Open WhatsApp, trying the desktop app first and the browser second.

    A plain ``webbrowser.open`` is not enough on machines with no registered
    default browser (it returns False and nothing happens). Order:

    1. ``whatsapp://`` — opens WhatsApp Desktop when it is installed;
    2. the default browser with the ``wa.me`` URL;
    3. the OS shell handler for the URL (Windows), which still reaches the
       browser even when ``webbrowser`` cannot find one.

    Returns True when at least one launcher accepted the request.
    """
    if number:
        proto = protocol_link(number, text or "")
        try:
            if sys.platform.startswith("win"):
                os.startfile(proto)          # noqa: S606 - opens the app
                return True
            if sys.platform == "darwin":
                subprocess.Popen(["open", proto])
                return True
        except OSError:
            pass                             # app not installed; use browser
        except Exception:
            pass
    try:
        if webbrowser.open(url, new=2):
            return True
    except Exception:
        pass
    if sys.platform.startswith("win"):
        try:
            os.startfile(url)                # noqa: S606 - shell default handler
            return True
        except OSError:
            pass
        except Exception:
            pass
    return False


def reveal_file(path):
    """Show ``path`` selected in Explorer / Finder (or its folder on Linux).

    This is what makes manual attach practical: the owner clicks Attach and the
    file is already highlighted. Returns False (never raises) when the file is
    missing or the file manager cannot be started.
    """
    target = Path(path)
    try:
        if not target.is_file():
            return False
        if sys.platform.startswith("win"):
            # /select, must stay attached to the path for explorer.exe.
            subprocess.Popen(["explorer", "/select,", os.path.normpath(str(target))])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", str(target)])
        else:
            subprocess.Popen(["xdg-open", str(target.parent)])
        return True
    except Exception:
        return False


def attach_hint(pdf_path):
    """One-line instruction shown after the chat opens."""
    return (f"Attach {Path(pdf_path).name} in WhatsApp (paperclip / “+” button). "
            f"WhatsApp links can pre-fill text but cannot attach files.")
