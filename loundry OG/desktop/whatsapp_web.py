"""Attach an invoice PDF in WhatsApp Web with no API key.

This drives the user's own logged-in WhatsApp Web session in a real Chromium
window. It verifies the chat, uploads the invoice PDF as a *document*
attachment, fills the caption and then either

* **sends it** and confirms the delivered bubble (:func:`send_invoice` — what
  the Billing page and All Bills use by default), or
* **stages it** and stops at the preview, leaving the final Send tap to the
  person (:func:`attach_invoice`, also ``WHATSAPP_WEB_SEND=preview``).

    Desktop app -> chat URL -> verify phone -> attach -> send -> confirm bubble

Design rules that keep this safe:

* The chat is verified from the Contact info phone number before any file is
  touched. If it does not match, the run aborts instead of sending to the
  wrong chat.
* Success is only reported after the attachment preview actually contains the
  PDF's file name — and, when sending, after an outgoing bubble naming the PDF
  is visible. "Page opened" or "Send clicked" is never treated as delivered.
* If Send was clicked but delivery cannot be confirmed, the error says the
  invoice *may* already be sent and never invites a blind retry.
* The session lives in a dedicated Chromium profile
  (``desktop/.whatsapp_session``); the user scans the QR code once. No password,
  token or session file is ever read or stored by this module.

Limitation, stated plainly: WhatsApp Web's DOM is not a public contract. It is
minified, localised and changes without notice, and automating it violates
WhatsApp's Terms of Service (the business number can be banned). This module is
therefore opt-in (``WHATSAPP_MODE=web``) and must be re-checked after WhatsApp
Web updates. There is no API-key-free way to attach a file that is also
sanctioned by WhatsApp.

CLI self-check (run it while logged in, with a real invoice):

    python whatsapp_web.py --phone 9876543210 --pdf invoices/291.pdf \
        --name "Rahul Patil" --message "Hello, please find your invoice attached."
"""
from __future__ import annotations

import argparse
import atexit
import os
import queue
import re
import sys
import threading
import time
from concurrent.futures import Future
from pathlib import Path

from whatsapp_service import (WhatsAppValidationError, load_env_file,
                              normalize_mobile)

APP_DIR = Path(__file__).resolve().parent
PROFILE_DIR = APP_DIR / ".whatsapp_session"
WEB_URL = "https://web.whatsapp.com"

DEFAULT_TIMEOUT = 90          # seconds, whole flow
LOGIN_TIMEOUT = 120           # seconds to wait for a manual QR scan
UPLOAD_TIMEOUT = 45           # seconds for the preview to appear

# --- selectors -------------------------------------------------------------
# WhatsApp Web has no stable test ids. data-icon values are the least volatile
# hook; every one of these is a list of fallbacks, never a single guess.
SEL_QR = ('canvas[aria-label*="Scan"], [data-testid="qrcode"], '
          'div[data-ref] canvas')
SEL_APP = "#pane-side, div[role='grid']"
# The conversation header MUST be scoped to #main. A bare ``header`` also
# matches the left sidebar ("Updates in Status"), which is how a sidebar
# header was once read as the open chat.
SEL_CHAT_PANE = "#main"
SEL_HEADER = "#main header"
SEL_CHAT_TITLE = ('#main header span[title], '
                  '#main header [data-testid="conversation-info-header-chat-title"], '
                  '#main header span[dir="auto"]')
# Every titled element in the header. The FIRST span[title] is often a
# subtitle ("click here for contact info", "online"), not the contact.
SEL_HEADER_TITLES = '#main header [title]'
SEL_SEARCH_BOX = ('#side div[contenteditable="true"], '
                  'div[contenteditable="true"][aria-label*="Search"], '
                  'div[role="textbox"][aria-label*="Search"]')
SEL_SEARCH_RESULT = '#pane-side div[role="listitem"], #pane-side div[role="row"]'
# Contact info panel of the open chat: the only place that always
# shows the customer's phone number.
SEL_CHAT_INFO = ('[data-testid="chat-info-drawer"], '
                 '[data-testid="contact-info-drawer"]')
SEL_COMPOSER = "#main footer div[contenteditable='true'], footer div[contenteditable='true']"
# Live finding: the Attach control is a real <button aria-haspopup="menu"> whose
# accessible name is "Attach"; the older span[data-icon] hooks stay as fallbacks.
SEL_ATTACH = ('button[aria-label="Attach"], [aria-label="Attach"], '
              'button[aria-haspopup="menu"]:has(span[data-icon="plus"]), '
              'span[data-icon="plus"], span[data-icon="attach-menu-plus"], '
              'span[data-icon="clip"], span[data-icon="attach"]')
SEL_MENU = 'div[role="menu"]'
SEL_MENU_ITEM = '[role="menu"] [role="menuitem"]'
# Live DOM: the entries are <button role="menuitem" aria-label="Document"> with
# no data-icon at all, so the accessible name is the only reliable hook.
SEL_DOCUMENT_ITEM = '[role="menu"] [role="menuitem"][aria-label*="document" i]'
SEL_DOCUMENT_ICON = 'span[data-icon="document"]'
# The caption box only exists while the attachment preview is open. Live DOM:
# WhatsApp moves the composer into the preview as
# <div data-testid="media-caption-input-container" contenteditable>.  (The old
# code typed into the chat composer instead, which is a different message.)
SEL_CAPTION = ('[data-testid="media-caption-input-container"], '
               '[role="dialog"] [contenteditable="true"][aria-label*="caption" i], '
               '#main [contenteditable="true"][aria-label*="caption" i]')
# The attachment preview. Live DOM: the composer becomes
# <div data-testid="media-caption-input-container"> inside a card that also
# holds "Remove attachment", "Close" and a Send button ("Send 1 selected").
# There is no role=dialog and it lives outside #main, which is why every
# earlier dialog/#main based check reported a real preview as missing.
SEL_PREVIEW_CARD = '[data-testid="media-caption-input-container"]'

# The preview card is the only place that shows the file name with a Send
# control and Remove attachment. A name in a chat bubble or in the sidebar's
# last-message preview is an earlier delivery and is deliberately ignored.
_PREVIEW_JS = """
/*ff:preview-state*/
(name) => {
  const cap = document.querySelector('[data-testid="media-caption-input-container"]');
  if (!cap) return {open: false, name: false, send: false};
  let card = cap;
  for (let i = 0; i < 12 && card; i++, card = card.parentElement) {
    if (card.querySelector('[aria-label="Remove attachment"], [aria-label*="Send" i]')) break;
  }
  if (!card) card = cap.parentElement;
  const text = (card.innerText || '');
  return {
    open: true,
    name: text.includes(name),
    send: !!card.querySelector('[aria-label*="Send" i], [data-icon="wds-ic-send-filled"]'),
    text: text.slice(0, 120),
  };
}
"""

# Live DOM: the preview's "Close" control is a <div aria-label="Close"> whose
# synthetic .click() does nothing, while "Remove attachment" (a div holding
# span[data-icon="x-alt"]) really discards the staged file. Removing the file
# leaves the chat untouched and cannot send anything.
_CLOSE_JS = """
/*ff:preview-close*/
() => {
  const el = document.querySelector('[aria-label="Remove attachment"]');
  if (!el) return false;
  el.click();
  return true;
}
"""

# The Send control lives in the same preview card as the caption, not in the
# chat footer. It is located through the caption box (the one stable anchor)
# so a "Send" in some other part of the page can never be clicked by mistake.
_SEND_JS = """
/*ff:preview-send*/
() => {
  const cap = document.querySelector('[data-testid="media-caption-input-container"]');
  if (!cap) return {ok: false, why: 'no preview'};
  let card = cap;
  // Live DOM: the Send control sits six levels above the caption box
  // ("Send 1 selected"). A 6-iteration cap stopped one level short of it.
  for (let i = 0; i < 12 && card; i++, card = card.parentElement) {
    const el = card.querySelector(
      '[aria-label*="Send" i], button[data-testid="send"], ' +
      'span[data-icon="wds-ic-send-filled"]');
    if (el) {
      const btn = el.closest('button, [role="button"]') || el;
      btn.click();
      return {ok: true, label: el.getAttribute('aria-label') || ''};
    }
  }
  return {ok: false, why: 'no Send control in the preview card'};
}
"""

# Live DOM: this WhatsApp Web build no longer marks outgoing bubbles with
# .message-out, so delivery is proven by *the newest* message changing and
# naming the invoice. The text of the newest message is captured before Send
# and compared afterwards, which cannot be satisfied by an older bubble that
# happens to show the same file name.
_LAST_ROW_JS = """
/*ff:last-row*/
() => {
  const main = document.querySelector('#main');
  if (!main) return {text: ''};
  const rows = [...main.querySelectorAll('[role="row"]')]
    .filter(r => (r.innerText || '').trim());
  const last = rows[rows.length - 1];
  return {text: last ? (last.innerText || '') : ''};
}
"""

_DELIVERED_JS = """
/*ff:delivered*/
([name, before]) => {
  const main = document.querySelector('#main');
  const preview = !!document.querySelector('[data-testid="media-caption-input-container"]');
  if (!main) return {preview: preview, found: false};
  const rows = [...main.querySelectorAll('[role="row"]')]
    .filter(r => (r.innerText || '').trim());
  const last = rows[rows.length - 1];
  if (!last) return {preview: preview, found: false};
  const text = (last.innerText || '');
  return {
    preview: preview,
    found: text.includes(name) && text !== before,
    text: text.slice(0, 200),
  };
}
"""


# --------------------------------------------------------------------- errors
class WhatsAppWebError(Exception):
    """Base error. ``stage`` is shown in the UI next to the failure."""

    stage = "WhatsApp Web"

    def __init__(self, message, detail=None):
        super().__init__(message)
        self.message = message
        self.detail = detail

    def __str__(self):
        return self.message


class WebNotInstalled(WhatsAppWebError):
    stage = "WhatsApp Web (missing dependency)"


class WebBusy(WhatsAppWebError):
    stage = "WhatsApp Web (busy)"


class WebLoginRequired(WhatsAppWebError):
    stage = "WhatsApp Web login"


class WebChatMismatch(WhatsAppWebError):
    stage = "WhatsApp Web chat verification"


class WebAttachmentFailed(WhatsAppWebError):
    stage = "WhatsApp Web attachment"


class WebTimeout(WhatsAppWebError):
    stage = "WhatsApp Web timeout"


class WebFailed(WhatsAppWebError):
    """Any Playwright/Chromium failure, wrapped with a readable message."""

    stage = "WhatsApp Web (automation)"


class WebDeliveryUnconfirmed(WhatsAppWebError):
    """Send was pressed, but the sent bubble could not be verified.

    ``maybe_sent`` tells the UI not to offer a blind retry: the invoice may
    already be in the customer's chat.
    """

    stage = "WhatsApp Web delivery (unconfirmed)"
    maybe_sent = True


def auto_send():
    """True when a share should actually deliver, not just stage a preview.

    ``WHATSAPP_WEB_SEND=preview`` restores the old attach-only behaviour for
    anyone who wants to review every invoice by hand. The default is ``send``:
    pressing Save & WhatsApp (or Send on a bill) delivers the invoice and the
    delivery is then recorded on the bill.
    """
    env = os.environ.get("WHATSAPP_WEB_SEND")
    if not (env or "").strip():
        env = load_env_file().get("WHATSAPP_WEB_SEND")
    value = (env or "send").strip().lower()
    return value not in ("preview", "attach", "off", "0", "false", "no")


# ----------------------------------------------------------------- validation
def validate_pdf(pdf_path):
    """Return an absolute Path for a readable, non-empty PDF. Never guesses."""
    path = Path(pdf_path)
    if not path.is_file():
        raise WebAttachmentFailed(f"Invoice PDF not found: {path}")
    try:
        size = path.stat().st_size
    except OSError as e:
        raise WebAttachmentFailed(f"Invoice PDF is not readable: {path} ({e})")
    if size == 0:
        raise WebAttachmentFailed(f"Invoice PDF is empty (0 bytes): {path}")
    try:
        with path.open("rb") as fh:
            magic = fh.read(5)
    except OSError as e:
        raise WebAttachmentFailed(f"Invoice PDF is not readable: {path} ({e})")
    if magic != b"%PDF-":
        raise WebAttachmentFailed(
            f"{path.name} is not a PDF (file starts with {magic!r}).")
    return path.resolve()


def chat_url(number, message="", country_code=None):
    """Return ``(url, e164)`` for the customer's chat.

    Uses the documented click-to-chat URL so WhatsApp opens that specific chat.
    The message is passed as a draft, never sent.
    """
    from urllib.parse import quote

    e164 = normalize_mobile(number, country_code)
    url = f"{WEB_URL}/send?phone={e164.lstrip('+')}"
    if message:
        url += f"&text={quote(message, safe='')}"
    return url, e164


# ------------------------------------------------------------------- session
class _Session:
    """Single owner thread for Playwright.

    Playwright's sync API is thread-affine, and Chromium allows only one
    instance per profile directory, so every run must be executed on one
    long-lived thread that keeps the browser open between button clicks.
    """

    def __init__(self):
        self._q = queue.Queue()
        self._thread = threading.Thread(target=self._serve, name="whatsapp-web",
                                        daemon=True)
        self._thread.start()

    # -------------------------------------------------------------- thread
    def _serve(self):
        self._startup_error = None
        try:
            from playwright.sync_api import sync_playwright
            _pw_cm = sync_playwright()
            pw = _pw_cm.__enter__()
        except BaseException as exc:
            # Never leave a caller waiting on a thread that already died.
            self._startup_error = exc
            while True:
                item = self._q.get()
                if item is None:
                    return
                _, fut = item
                fut.set_exception(exc)

        ctx = None
        try:
            while True:
                item = self._q.get()
                if item is None:
                    break
                fn, fut = item
                try:
                    if ctx is None:
                        try:
                            ctx = pw.chromium.launch_persistent_context(
                                user_data_dir=str(PROFILE_DIR),
                                headless=False,
                                no_viewport=True,
                                args=["--start-maximized"],
                            )
                        except Exception as exc:
                            if "install" in str(exc).lower():
                                raise WebNotInstalled(
                                    "Chromium is not installed for Playwright. "
                                    "Run:  python -m playwright install chromium"
                                ) from exc
                            raise
                        ctx.set_default_timeout(DEFAULT_TIMEOUT * 1000)
                    # A closed window (user or OS) must not kill the run.
                    page = next((p for p in ctx.pages if not p.is_closed()), None)
                    if page is None:
                        page = ctx.new_page()
                    fut.set_result(fn(page))
                except BaseException as exc:      # surfaced to the caller
                    fut.set_exception(exc)
        finally:
            try:
                _pw_cm.__exit__(None, None, None)
            except Exception:
                pass

    def run(self, fn):
        startup_error = getattr(self, "_startup_error", None)
        if startup_error is not None:
            raise startup_error
        fut = Future()
        self._q.put((fn, fut))
        return fut.result()


_SESSION = None
_SESSION_LOCK = threading.Lock()
_BUSY = threading.Lock()


def _ensure_playwright():
    try:
        import playwright.sync_api  # noqa: F401
    except ImportError as e:
        raise WebNotInstalled(
            "Playwright is not installed, so WhatsApp Web cannot be automated. "
            "Run:  pip install playwright  then  python -m playwright install "
            "chromium   (one-time, ~150 MB)."
        ) from e


def _session():
    global _SESSION
    with _SESSION_LOCK:
        if _SESSION is None:
            _ensure_playwright()
            _SESSION = _Session()
            atexit.register(_shutdown)
        return _SESSION


def _shutdown():
    global _SESSION
    session, _SESSION = _SESSION, None
    if session is not None:
        try:
            session._q.put(None)
        except Exception:
            pass


def reset_session():
    """Drop the browser session (used after a hard failure)."""
    _shutdown()


# --------------------------------------------------------------- DOM helpers
def _first(page, selector):
    handle = page.query_selector(selector)
    return handle


def _text(handle):
    try:
        return (handle.inner_text() or "").strip()
    except Exception:
        return ""


def _wait_login(page, timeout):
    """Wait for the chat list, asking the user to scan the QR if needed."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if page.query_selector(SEL_APP):
            return
        if page.query_selector(SEL_QR):
            # Keep waiting: the user may still be scanning.
            time.sleep(1.5)
            continue
        time.sleep(0.5)
    raise WebLoginRequired(
        "WhatsApp Web is not logged in. A Chromium window is open — scan the "
        "QR code with the shop phone, wait for chats to load, then retry.",
        detail=f"waited {timeout}s for the QR scan",
    )


def _norm(value):
    """Case- and whitespace-insensitive form for name comparison."""
    return " ".join(str(value or "").split()).casefold()


def _only_digits(value):
    return re.sub(r"\D", "", str(value or ""))


def preview_open(page):
    """True when an attachment preview is armed in the composer."""
    try:
        return page.query_selector(SEL_PREVIEW_CARD) is not None
    except Exception:
        return False


def close_preview(page, timeout=15):
    """Discard an unsent preview left open by an earlier attempt.

    A preview owns the composer, so leaving one armed both blocks this run and
    hides the chat it belongs to. Closing never sends anything.
    """
    if not preview_open(page):
        return True
    deadline = time.time() + timeout
    while time.time() < deadline:
        # One staged file is removed per pass; a multi-select preview simply
        # needs a few more passes. Escape is the last resort.
        try:
            page.evaluate(_CLOSE_JS)
        except Exception:
            try:
                page.keyboard.press("Escape")
            except Exception:
                pass
        for _ in range(6):
            if not preview_open(page):
                return True
            time.sleep(0.25)
        if preview_open(page):
            try:
                page.keyboard.press("Escape")
            except Exception:
                pass
            time.sleep(0.5)
            if not preview_open(page):
                return True
    return not preview_open(page)


def read_chat_titles(page):
    """Every title shown for the OPEN conversation, in DOM order.

    Only ``#main`` is read, never a bare ``header`` (that is how the sidebar's
    "Updates in Status" leaked in). All titles are returned because the first
    one is frequently a subtitle such as "click here for contact info".
    """
    if page.query_selector(SEL_CHAT_PANE) is None:
        return []
    found = []
    try:
        for el in page.query_selector_all(SEL_HEADER_TITLES):
            try:
                title = el.get_attribute("title")
            except Exception:
                title = None
            if title and title.strip():
                found.append(title.strip())
    except Exception:
        pass
    header = page.query_selector(SEL_HEADER)
    if header is not None:
        text = _text(header)
        if text:
            found.append(text)
    seen, unique = set(), []
    for value in found:
        if value not in seen:
            seen.add(value)
            unique.append(value)
    return unique


def read_chat_title(page):
    """Best single title for the open chat ("" when none is open)."""
    titles = read_chat_titles(page)
    return titles[0] if titles else ""


def chat_label(page):
    """The open conversation's own label (first line of its header).

    Not ``titles[0]``: on a saved contact the first ``title`` attribute belongs
    to the avatar ("Profile details"), which reads like the wrong chat.
    """
    header = page.query_selector(SEL_HEADER)
    if header is None:
        return ""
    text = _text(header)
    return text.splitlines()[0].strip() if text else ""


def wait_for_chat(page, timeout=20):
    """Wait until a conversation header shows any title. Returns [] on timeout."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        titles = read_chat_titles(page)
        if titles:
            return titles
        time.sleep(0.4)
    return []


def read_chat_phone(page, timeout=15):
    """Read the open chat's phone number from its Contact info panel.

    Live finding: the conversation header does not always show a number. For a
    saved contact it shows the display name, and its first ``title`` attribute
    is the avatar's ("Profile details") - matching names alone is how the wrong
    chat gets accepted. The Contact info panel always shows the number, so it
    is opened, read, and closed again. Returns digits (no ``+``) or ``""``.
    """
    header = page.query_selector(SEL_HEADER)
    if header is None:
        return ""
    try:
        header.click()
    except Exception:
        return ""

    found = ""
    panel = None
    deadline = time.time() + timeout
    while time.time() < deadline:
        panel = page.query_selector(SEL_CHAT_INFO)
        if panel is not None:
            break
        time.sleep(0.3)
    if panel is not None:
        # One read: the panel is static once open.
        for chunk in re.findall(r"\+?\d[\d\s()-]{8,}\d", _text(panel)):
            digits = _only_digits(chunk)
            if 10 <= len(digits) <= 15:
                found = digits
                break

    # Close the panel again, so the chat is left exactly as it was found.
    try:
        page.keyboard.press("Escape")
    except Exception:
        pass
    deadline = time.time() + 6
    while time.time() < deadline and page.query_selector(SEL_CHAT_INFO):
        time.sleep(0.25)
    return found


def verify_chat(page, digits, contact_name=None, timeout=20):
    """Abort unless the OPEN conversation is the intended customer.

    The phone number is the primary signal, read from Contact info. The header
    (which shows the number only for unsaved contacts) and the display name are
    fallbacks used solely when no number can be read. A chat that never loads is
    reported as such, not as a mismatch, and nothing is uploaded on a guess.
    """
    if preview_open(page) and not close_preview(page):
        raise WebChatMismatch(
            "A file preview is already open in WhatsApp Web and could not be "
            "closed, so the chat cannot be verified. Close it and click "
            "again. Nothing was uploaded.",
            detail="preview still open before verification",
        )

    titles = wait_for_chat(page, timeout)
    if not titles:
        raise WebChatMismatch(
            "WhatsApp Web has no conversation open, so there is nothing to "
            "attach the invoice to. Nothing was uploaded.",
            detail="no #main header title after waiting",
        )
    label = chat_label(page) or titles[0]

    header_digits = [_only_digits(t) for t in titles]
    header_ok = bool(digits) and any(len(n) >= 10 and digits in n
                                     for n in header_digits)
    name_ok = bool(contact_name) and any(_norm(contact_name) in _norm(t)
                                         for t in titles)
    phone = read_chat_phone(page)

    if phone and digits in phone:
        return {"header": label, "matched_by": "phone", "phone": f"+{phone}"}
    if phone:
        raise WebChatMismatch(
            f"Refusing to attach: the open chat is \"{label}\" (+{phone}), "
            f"but the invoice is for {contact_name or 'the customer'} "
            f"(+{digits}). Nothing was uploaded.",
            detail=f"header={titles!r} phone=***{phone[-4:]} "
                   f"digits=***{digits[-4:]}",
        )
    if header_ok:
        return {"header": label, "matched_by": "number"}
    if name_ok:
        return {"header": label, "matched_by": "name",
                "phone": f"+{digits}"}
    raise WebChatMismatch(
        f"Refusing to attach: the open chat is \"{label}\", but the invoice "
        f"is for {contact_name or 'the customer'} (+{digits}), and its phone "
        f"number could not be read to confirm it. Nothing was uploaded.",
        detail=f"header titles={titles!r} expected name={contact_name!r} "
               f"digits=***{digits[-4:]}",
    )


def open_chat_by_phone(page, digits, contact_name=None, timeout=45):
    """Find and open the customer's chat through the sidebar search.

    Used when the deep link lands on the chat list (or on the wrong chat) after
    a QR login. Matches a result by phone digits, or by the customer name when
    the number is not shown, then waits for that conversation to load.
    """
    box = page.query_selector(SEL_SEARCH_BOX)
    if box is None:
        return False
    try:
        box.click()
        keyboard = getattr(page, "keyboard", None)
        if keyboard is not None:
            keyboard.press("Control+A")
            keyboard.press("Backspace")
        box.type(digits, delay=40)
    except Exception:
        return False

    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            rows = page.query_selector_all(SEL_SEARCH_RESULT)
        except Exception:
            rows = []
        for row in rows[:5]:
            text = _text(row)
            # Saved contacts are listed by name, unsaved ones by number. Either
            # signal may identify the row; the opened chat is verified after.
            row_matches = digits in _only_digits(text) or (
                contact_name and _norm(contact_name) in _norm(text))
            if row_matches:
                try:
                    row.click()
                except Exception:
                    continue
                return bool(wait_for_chat(page, 15))
        time.sleep(0.4)
    return False


def _debug_screenshot(page, label="chat"):
    """Save a screenshot for diagnosis; never raise from here.

    Written to the system temp folder, not the project: a diagnostic image is
    not source and must never litter the app directory.
    """
    try:
        import tempfile

        folder = Path(tempfile.gettempdir()) / "laundry-whatsapp-debug"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{label}_{time.strftime('%Y%m%d_%H%M%S')}.png"
        page.screenshot(path=str(path))
        return str(path)
    except Exception:
        return ""


def _focus_page(page):
    """Bring the Chromium window to the front and focus it.

    Live finding: while the window is not focused, WhatsApp Web swallows the
    Attach click and never opens its menu. The old code clicked Attach on an
    unfocused page, saw no menu, and reported a failed attachment.
    """
    try:
        page.bring_to_front()
    except Exception:
        pass
    try:
        page.evaluate("() => window.focus()")
    except Exception:
        pass


def open_attach_menu(page, attempts=3, timeout=8):
    """Click Attach and return the open menu locator.

    Returns ``None`` when the menu never appears (layout change, minimised
    window, or a chat that never loaded). Nothing is uploaded here.
    """
    attach = page.locator(SEL_ATTACH).first
    menu = page.locator(SEL_MENU).first
    for attempt in range(attempts):
        try:
            attach.wait_for(state="visible", timeout=timeout * 1000)
            attach.click(timeout=timeout * 1000)
        except Exception:
            if attempt == 0:
                _focus_page(page)
                continue
            return None
        try:
            menu.wait_for(state="visible", timeout=4000)
            return menu
        except Exception:
            _focus_page(page)
            time.sleep(0.4)
    return None


def _document_item(page):
    """The menu's Document entry: by accessible name, then by icon.

    The current build renders it as ``<button role="menuitem"
    aria-label="Document">``; older ones put a document icon inside the item.
    Nothing here ever guesses an item by position (the next entry is
    "Photos & videos", which would attach the wrong way).
    """
    candidates = [
        page.locator(SEL_DOCUMENT_ITEM),
        page.locator(SEL_MENU_ITEM).filter(has=page.locator(SEL_DOCUMENT_ICON)),
    ]
    for loc in candidates:
        try:
            if loc.count():
                return loc
        except Exception:
            continue
    return page.locator(SEL_DOCUMENT_ICON)


def choose_document(page, pdf, timeout=UPLOAD_TIMEOUT):
    """Click Document and hand ``pdf`` to the file picker it opens.

    WhatsApp mounts its document input only after this menu item is clicked, so
    the file arrives through the real picker. The menu re-renders between
    clicks, so the entry is looked up again on every attempt instead of being
    held as a stale handle.
    """
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            item = _document_item(page)
            if not item.count():
                raise LookupError("no Document entry in the Attach menu")
            remaining = max(1000, int((deadline - time.time()) * 1000))
            with page.expect_file_chooser(timeout=min(remaining, 8000)) as info:
                # Key, never a mouse click. Live finding: clicking the entry
                # sends mouseup to the chat footer once the menu unmounts, and
                # that stray Send delivered the invoice immediately instead of
                # opening a preview. A key press has no coordinates to miss.
                item.first.press("Enter")
            info.value.set_files(str(pdf))
            return True
        except Exception:
            # A detached menu cannot be clicked again: reopen it and retry.
            if open_attach_menu(page, attempts=1) is None:
                time.sleep(0.4)
    return False


def preview_state(page, filename):
    """``{open, name, send}`` for the attachment preview; ``name`` is the proof."""
    try:
        state = page.evaluate(_PREVIEW_JS, filename)
    except Exception:
        return {}
    return state if isinstance(state, dict) else {}


def preview_showing(page, filename):
    """True when the attachment preview (not a sent bubble) names ``filename``."""
    return bool(preview_state(page, filename).get("name"))


def attach_document(page, pdf, filename, timeout=UPLOAD_TIMEOUT):
    """Attach ``pdf`` the way a person does: Attach -> Document -> picker.

    Success is decided by the preview naming the file, never by a call merely
    returning; no build of WhatsApp Web is trusted to keep a hidden input.
    """
    _focus_page(page)
    if open_attach_menu(page) is None:
        raise WebAttachmentFailed(
            "WhatsApp Web did not open the Attach menu, so the invoice could "
            "not be added. Keep the WhatsApp window visible (not minimised) "
            "with the customer's chat open, then retry. Nothing was sent.")
    if not choose_document(page, pdf, timeout=timeout):
        raise WebAttachmentFailed(
            "WhatsApp Web did not accept the invoice through Attach -> "
            "Document. Nothing was sent. Try again, or attach the file "
            "manually.")
    if not wait_for_preview(page, filename, timeout=timeout):
        raise WebAttachmentFailed(
            f"WhatsApp Web did not show an attachment preview for {filename}. "
            f"Nothing was sent. Try again, or attach the file manually.")
    return True


def wait_for_preview(page, filename, timeout=UPLOAD_TIMEOUT):
    """True when the attachment preview shows ``filename``."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if preview_showing(page, filename):
            return True
        time.sleep(0.4)
    return False


def wait_upload_ready(page, filename, timeout=UPLOAD_TIMEOUT):
    """True when the preview shows this PDF and is ready to be sent."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        state = preview_state(page, filename)
        if state.get("name") and state.get("send"):
            return True
        time.sleep(0.4)
    return False


def fill_caption(page, message, timeout=15):
    """Type ``message`` into the attachment preview's caption box.

    While a preview is open the composer is not the right target: typing there
    produces a second, text-only message. If no caption field can be found the
    caption is reported as unavailable and nothing is typed anywhere else.
    """
    if not message:
        return "skipped"
    deadline = time.time() + timeout
    while time.time() < deadline:
        field = page.query_selector(SEL_CAPTION)
        if field is not None:
            try:
                field.click()
                # Replace, do not append: WhatsApp seeds the caption with any
                # draft that was already in the composer.
                fill = getattr(field, "fill", None)
                if callable(fill):
                    fill(message)
                else:
                    field.type(message, delay=12)
                return "caption"
            except Exception:
                pass
        time.sleep(0.3)
    return "unavailable"


# ------------------------------------------------------------------ the flow
def attach_via_page(page, pdf, number, message="", contact_name=None,
                    timeout=DEFAULT_TIMEOUT, send=False):
    """Drive one page from "wrong chat" to a delivered or staged invoice.

    Pure DOM orchestration so it can be tested against a scripted page double.
    With ``send=False`` the flow stops at the preview and never clicks Send;
    with ``send=True`` it clicks Send in the preview card and only reports
    success after an outgoing message bubble naming the PDF is visible.
    """
    pdf = validate_pdf(pdf)
    # No ``?text=`` prefill here on purpose: the message belongs in the document
    # caption. A prefilled composer would leave a text-only message behind if
    # the attach failed, which looks like "a message was sent without the PDF".
    url, e164 = chat_url(number)
    digits = e164.lstrip("+")
    filename = pdf.name

    page.goto(url, wait_until="domcontentloaded")
    _wait_login(page, LOGIN_TIMEOUT)
    # A preview left armed by an earlier run hides the chat header behind
    # "Profile details"; clear it before reading anything.
    close_preview(page)

    try:
        verified = verify_chat(page, digits, contact_name,
                               timeout=min(timeout, 20))
    except WebChatMismatch as first_error:
        # The deep link may leave the chat list (or another chat) open, which is
        # normal after a QR login. Search the customer's number and open that
        # conversation, then verify again — never attach on trust.
        if not open_chat_by_phone(page, digits, contact_name,
                                  timeout=min(timeout, 45)):
            shot = _debug_screenshot(page, "chat-mismatch")
            if shot:
                first_error.detail = f"{first_error.detail or ''} screenshot={shot}"
            raise
        verified = verify_chat(page, digits, contact_name,
                               timeout=min(timeout, 20))

    # The composer must exist before touching the Attach menu.
    page.wait_for_selector(SEL_COMPOSER, timeout=min(timeout, 30) * 1000)

    # Path of the PDF handed to WhatsApp is exactly the invoice file the app
    # generated for this bill (<invoices>/<bill_no>.pdf); it is never copied or
    # re-rendered here.
    attach_document(page, pdf, filename)

    if not wait_upload_ready(page, filename, timeout=min(timeout, 20)):
        raise WebTimeout(
            "The PDF was selected but WhatsApp Web never finished preparing "
            "the attachment. Nothing was sent.")

    caption = fill_caption(page, message)

    # Final proof: the preview must still be there with the PDF in it. Without
    # this, "attached" could be reported for a dialog the user never got.
    if not wait_for_preview(page, filename, timeout=3):
        raise WebAttachmentFailed(
            f"The attachment preview for {filename} disappeared before it could "
            f"be sent. Nothing was sent.")

    result = {
        "attached": True,
        "verified": True,          # the preview really names the PDF
        "to": e164,
        "url": url,
        "pdf": str(pdf),
        "filename": filename,
        "caption": caption,
        "sent": False,
        "chat": verified,
    }
    if not send:
        return result

    before = last_message_text(page)
    click_send(page, filename, timeout=min(timeout, 30))
    proof = wait_for_delivery(page, filename, before=before,
                              timeout=min(timeout, 45))
    if not proof:
        raise WebDeliveryUnconfirmed(
            f"Send was pressed for {filename}, but the delivered invoice could "
            f"not be confirmed in the chat. Open the chat and check before "
            f"retrying — it may already be delivered.",
            detail="no outgoing bubble naming the PDF after Send",
        )
    result.update({
        "sent": True,
        "delivered": True,
        "sent_at": time.strftime("%Y-%m-%d %H:%M"),
        "message": proof.get("text", ""),
    })
    return result


def click_send(page, filename="", timeout=30):
    """Click Send in the attachment preview. Raises if it cannot be found.

    Retries the lookup: the caption box re-renders while the upload finishes,
    and an early click can land on a disabled button.
    """
    deadline = time.time() + timeout
    last = {}
    while time.time() < deadline:
        if not preview_open(page):
            # Something already sent it (or the draft was removed). Delivery
            # proof below decides whether that was this invoice.
            return True
        try:
            last = page.evaluate(_SEND_JS) or {}
        except Exception as exc:
            last = {"ok": False, "why": str(exc)}
        if last.get("ok"):
            return True
        time.sleep(0.4)
    raise WebAttachmentFailed(
        f"WhatsApp Web did not offer a Send button for {filename or 'the invoice'}. "
        f"The invoice is still staged in the preview and nothing was sent.",
        detail=f"send lookup: {last}",
    )


def last_message_text(page):
    """Text of the newest chat message ("" when the chat is empty)."""
    try:
        return (page.evaluate(_LAST_ROW_JS) or {}).get("text", "") or ""
    except Exception:
        return ""


def wait_for_delivery(page, filename, before="", timeout=45):
    """Return proof that a new message naming the file appeared, else ``{}``."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            state = page.evaluate(_DELIVERED_JS, [filename, before]) or {}
        except Exception:
            state = {}
        if state.get("found") and not state.get("preview"):
            return state
        time.sleep(0.5)
    return {}


def attach_invoice(number, pdf_path, message="", contact_name=None,
                   timeout=DEFAULT_TIMEOUT):
    """Attach ``pdf_path`` in the customer's WhatsApp Web chat (no send).

    Returns a dict; ``sent`` is always False. Raises a :class:`WhatsAppWebError`
    subclass on every failure path, leaving the app's data untouched.
    """
    return _run(number, pdf_path, message, contact_name, timeout, send=False)


def send_invoice(number, pdf_path, message="", contact_name=None,
                 timeout=DEFAULT_TIMEOUT):
    """Attach the PDF *and* deliver it in WhatsApp Web.

    Success is only returned after the sent chat bubble naming the invoice is
    found. If Send was pressed but that proof is missing, the error says the
    invoice may already be delivered instead of inviting a duplicate resend.
    """
    return _run(number, pdf_path, message, contact_name, timeout, send=True)


def _run(number, pdf_path, message, contact_name, timeout, send):
    if not _BUSY.acquire(blocking=False):
        raise WebBusy("A WhatsApp Web share is already in progress. "
                      "Finish or close that window first.")
    try:
        pdf = validate_pdf(pdf_path)
        _, e164 = chat_url(number, message)
        session = _session()
        try:
            return session.run(lambda page: attach_via_page(
                page, pdf, number, message, contact_name, timeout, send))
        except (WhatsAppWebError, WhatsAppValidationError):
            raise
        except Exception as exc:      # Playwright/Chromium/OS failure
            suffix = ("Nothing was sent." if not send
                      else "Check the chat before retrying.")
            raise WebFailed(
                f"WhatsApp Web automation failed: {exc}. {suffix}")
    finally:
        _BUSY.release()


# ---------------------------------------------------------------------- CLI
def _main(argv=None):
    ap = argparse.ArgumentParser(description="Attach or send an invoice PDF in "
                                             "WhatsApp Web (no API).")
    ap.add_argument("--phone", required=True)
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--name", default=None,
                    help="contact name shown in the chat header (recommended)")
    ap.add_argument("--message", default="Hello, please find your invoice attached. Thank you!")
    ap.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT)
    ap.add_argument("--send", action="store_true",
                    help="press Send and confirm delivery (default: attach only)")
    args = ap.parse_args(argv)

    print("PDF :", args.pdf)
    print("To  :", args.phone)
    runner = send_invoice if args.send else attach_invoice
    try:
        result = runner(args.phone, args.pdf, args.message, args.name,
                        args.timeout)
    except WhatsAppWebError as e:
        print(f"\nFAILED [{e.stage}]: {e}")
        if e.detail:
            print("detail:", e.detail)
        return 1
    except WhatsAppValidationError as e:
        print(f"\nFAILED [Validation]: {e}")
        return 1

    if result.get("sent"):
        print("\nSENT and confirmed in the chat.")
    else:
        print("\nATTACHED (not sent). Review the message in WhatsApp and click Send.")
    for key in ("to", "filename", "caption", "sent", "delivered", "sent_at", "chat"):
        if key in result:
            print(f"  {key}: {result[key]}")
    return 0


if __name__ == "__main__":
    sys.exit(_main())
