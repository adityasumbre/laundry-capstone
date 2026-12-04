"""Tests for the WhatsApp Web share flow, using a scripted page double.

These prove the automation *logic* (ordering, guards, verification, and the
attach-vs-send distinction) without a real browser or a WhatsApp account. The
real DOM is covered by the live run and the CLI self-check.

    cd desktop && python tests/test_whatsapp_web.py
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import whatsapp_web as ww  # noqa: E402
from whatsapp_service import WhatsAppValidationError  # noqa: E402

os.environ["WHATSAPP_COUNTRY_CODE"] = "91"


class FakeKeyboard:
    def __init__(self, page=None):
        self.page = page

    def press(self, key):
        if key == "Escape" and self.page is not None:
            self.page.contact_info_open = False


class FakeEl:
    """One scripted DOM node."""

    def __init__(self, page, kind, accept="", text="", title=""):
        self.page = page
        self.kind = kind
        self.accept = accept
        self.text = text
        self.title = title
        self.typed = ""
        self.clicks = 0

    def inner_text(self):
        return self.text

    def get_attribute(self, name):
        if name == "accept":
            return self.accept
        if name == "title":
            return self.title
        return None

    def set_input_files(self, path):
        self.page.receive_file(path)

    def click(self):
        self.clicks += 1
        if self.kind == "header":
            self.page.contact_info_open = True
        elif self.kind == "send":
            self.page.send_it()
        elif self.kind == "attach":
            # Live finding: the menu only opens once the window is focused.
            self.page.menu_opened = self.page.focused and self.page.attach
        elif self.kind in ("doc-item", "doc-icon"):
            cm = self.page.chooser_cm
            if cm is not None:
                cm.value = FakeChooser(self.page)
        elif self.kind == "result":
            self.page.chat_open = True
            self.page.header = self.page.search_target[1]

    def type(self, text, delay=0):
        self.typed += text
        if self.kind == "search":
            self.page.search_open = True

    def fill(self, text):
        self.typed = text

    def query_selector(self, sel):
        return None


class FakeChooser:
    def __init__(self, page):
        self.page = page

    def set_files(self, path):
        self.page.receive_file(path)


class _ChooserCM:
    """Playwright's ``expect_file_chooser`` context manager."""

    def __init__(self, page):
        self.page = page
        self.value = None

    def __enter__(self):
        self.page.chooser_cm = self
        return self

    def __exit__(self, *exc):
        self.page.chooser_cm = None
        return False


class FakeLocator:
    def __init__(self, page, sel):
        self.page = page
        self.sel = sel

    @property
    def first(self):
        return self

    def count(self):
        for part in self.sel.split(","):
            if self.page._match(part.strip()) is not None:
                return 1
        return 0

    def nth(self, i):
        return self.first

    def filter(self, has=None):
        return self

    def wait_for(self, state=None, timeout=None):
        if self.count() == 0:
            raise AssertionError(f"wait_for: nothing matched {self.sel}")

    def click(self, timeout=None):
        for part in self.sel.split(","):
            el = self.page._match(part.strip())
            if el is not None:
                el.click()
                return
        raise AssertionError(f"click: nothing matched {self.sel}")

    def press(self, key):
        # Keyboard activation of a menu item (no mouse coordinates).
        for part in self.sel.split(","):
            el = self.page._match(part.strip())
            if el is not None:
                el.click()
                return
        raise AssertionError(f"press: nothing matched {self.sel}")


class FakePage:
    def __init__(self, *, header="Amit Kumar", logged_in=True, preview=True,
                 send_icon=True, caption_field=True, attach=True, chat_open=True,
                 search_box=True, search_target=None, header_titles=None,
                 allow_focus=True, chat_phone="919876543210",
                 delivery_proof=True):
        self.allow_focus = allow_focus
        self.delivery_proof = delivery_proof
        self.message_sent = False
        self.sent_name = None
        self.messages = []
        self.chat_phone = chat_phone
        self.contact_info_open = False
        self.attach = attach
        self.header_titles = header_titles or [header]
        self.chat_open = chat_open
        self.search_box = search_box
        self.search_target = search_target
        self.search_open = False
        self.keyboard = FakeKeyboard(self)
        self.menu_opened = False
        self.focused = False
        self.chooser_cm = None
        self.url = ""
        self.header = header
        self.logged_in = logged_in
        self.preview_enabled = preview
        self.has_send_icon = send_icon
        self.files_set = []
        self.attached_name = None
        self.preview_visible = False
        self.caption_field = FakeEl(self, "caption") if caption_field else None
        self.send_clicks = 0

    # ---------------------------------------------------------- Playwright API
    def goto(self, url, wait_until=None):
        self.url = url

    def bring_to_front(self):
        self.focused = self.allow_focus

    def evaluate(self, script, arg=None):
        if "window.focus" in script:
            self.focused = self.allow_focus
            return None
        if "ff:preview-close" in script:
            self.preview_visible = False
            return False
        if "ff:preview-send" in script:
            if not (self.preview_visible and self.has_send_icon):
                return {"ok": False, "why": "no Send control in the preview card"}
            self.send_it()
            return {"ok": True, "label": "Send"}
        if "ff:last-row" in script:
            return {"text": self.messages[-1] if self.messages else ""}
        if "ff:delivered" in script:
            name, before = arg if isinstance(arg, (list, tuple)) else (arg, "")
            last = self.messages[-1] if self.messages else ""
            found = bool(self.delivery_proof and self.message_sent
                         and name and name in last and last != before)
            return {"preview": self.preview_visible, "found": found,
                    "text": last}
        if "ff:preview-state" in script:
            return {"open": self.preview_visible,
                    "name": self.preview_visible,
                    "send": bool(self.preview_visible and self.has_send_icon)}
        return self.preview_visible

    def send_it(self):
        """Simulate the human/button pressing Send in the preview card."""
        self.send_clicks += 1
        self.message_sent = True
        self.sent_name = self.attached_name
        self.preview_visible = False
        self.messages.append(f"{self.sent_name}\nCaption")

    def expect_file_chooser(self, timeout=None):
        return _ChooserCM(self)

    def query_selector(self, sel):
        for part in sel.split(","):
            el = self._match(part.strip())
            if el is not None:
                return el
        return None

    def query_selector_all(self, sel):
        if 'role="listitem"' in sel or 'role="row"' in sel:
            if self.search_open and self.search_target:
                return [FakeEl(self, "result", text=self.search_target[1])]
            return []
        if "#main header [title]" in sel:
            if not self.chat_open:
                return []
            return [FakeEl(self, "header", text=t, title=t)
                    for t in self.header_titles]
        el = self.query_selector(sel)
        return [el] if el is not None else []

    def wait_for_selector(self, sel, timeout=None, state=None):
        el = self.query_selector(sel)
        if el is None:
            raise AssertionError(f"wait_for_selector found nothing for {sel}")
        return el

    def locator(self, sel):
        return FakeLocator(self, sel)

    def on(self, event, fn):
        return None

    def remove_listener(self, event, fn):
        return None

    # ------------------------------------------------------------- behaviour
    def _match(self, part):
        if ('aria-label="Attach"' in part or 'data-icon="plus"' in part
                or 'data-icon="clip"' in part or 'data-icon="attach' in part):
            return FakeEl(self, "attach") if self.attach else None
        if part == 'div[role="menu"]':
            return FakeEl(self, "menu") if self.menu_opened else None
        if part == '[role="menu"] [role="menuitem"]':
            return FakeEl(self, "doc-item") if self.menu_opened else None
        if 'aria-label*="document"' in part.lower():
            # Live DOM: <button role="menuitem" aria-label="Document">.
            return FakeEl(self, "doc-item") if self.menu_opened else None
        if "chat-info-drawer" in part or "contact-info-drawer" in part:
            if not self.contact_info_open:
                return None
            # The panel always shows the phone for a saved contact.
            text = f"Contact info\n{self.header}"
            if self.chat_phone:
                text += f"\n+91 {self.chat_phone[2:7]} {self.chat_phone[7:]}"
            return FakeEl(self, "chat-info", text=text)
        if "media-caption-input-container" in part:
            # Live DOM: the caption box of the fullscreen preview.
            return self.caption_field if self.preview_visible else None
        if 'data-icon="document"' in part:
            return FakeEl(self, "doc-icon") if self.menu_opened else None
        if "contenteditable" in part and ("caption" in part or "footer" in part):
            if self.preview_visible:
                return self.caption_field
            return FakeEl(self, "composer")
        if 'data-icon="send"' in part or 'aria-label="Send"' in part:
            return (FakeEl(self, "send")
                    if (self.preview_visible and self.has_send_icon) else None)
        if part == "#pane-side" or "role='grid'" in part:
            return FakeEl(self, "app") if self.logged_in else None
        if part.startswith("canvas") or "qrcode" in part or "data-ref" in part:
            return FakeEl(self, "qr") if not self.logged_in else None
        if part == "#main":
            return FakeEl(self, "main") if self.chat_open else None
        if "#main header" in part or "conversation-info-header" in part:
            return (FakeEl(self, "header", text=self.header, title=self.header)
                    if self.chat_open else None)
        if "#side" in part or "Search" in part:
            return FakeEl(self, "search") if self.search_box else None
        if "contenteditable" in part:
            return FakeEl(self, "composer")
        return None

    def receive_file(self, path):
        # The document picker only accepts a file once Document was clicked.
        self.files_set.append(str(path))
        self.attached_name = Path(path).name
        self.preview_visible = self.preview_enabled


def make_pdf(tmp_path, name="invoice.pdf", body=b"%PDF-1.4 test"):
    path = tmp_path / name
    path.write_bytes(body)
    return path


# ------------------------------------------------------------------ pdf checks
def test_validate_pdf_accepts_real_pdf(tmp_path):
    pdf = make_pdf(tmp_path)
    assert ww.validate_pdf(pdf) == pdf.resolve()


def test_validate_pdf_rejects_missing_empty_and_non_pdf(tmp_path):
    for bad in (tmp_path / "nope.pdf", make_pdf(tmp_path, "empty.pdf", b""),
                make_pdf(tmp_path, "fake.pdf", b"not a pdf")):
        try:
            ww.validate_pdf(bad)
        except ww.WebAttachmentFailed:
            continue
        raise AssertionError(f"{bad} should have been rejected")


def test_chat_url_targets_the_customer():
    url, e164 = ww.chat_url("098765 43210", "Hello there")
    assert e164 == "+919876543210"
    assert url.startswith("https://web.whatsapp.com/send?phone=919876543210")
    assert "text=Hello%20there" in url


def test_chat_url_rejects_bad_number():
    try:
        ww.chat_url("abc")
    except WhatsAppValidationError:
        return
    raise AssertionError("bad number must be rejected")


# -------------------------------------------------------------------- the flow
def _run(tmp_path, page, **kw):
    pdf = make_pdf(tmp_path)
    return ww.attach_via_page(page, pdf, "9876543210",
                              "Hello, please find your invoice attached.",
                              kw.pop("name", "Amit Kumar"), timeout=1, **kw)


def test_happy_path_attaches_and_never_sends(tmp_path):
    page = FakePage()
    result = _run(tmp_path, page)

    assert result["attached"] is True
    assert result["verified"] is True
    # The PDF travels through the real Attach -> Document picker, once.
    assert page.menu_opened is True, "the Attach menu must be opened"
    assert len(page.files_set) == 1, page.files_set
    assert page.attached_name == "invoice.pdf"
    assert result["caption"] == "caption"
    assert page.caption_field.typed == "Hello, please find your invoice attached."
    assert result["sent"] is False
    assert page.send_clicks == 0, "attach-only must never click Send"
    # The message must not be prefilled in the composer: if the attach failed,
    # a prefilled chat would leave a text-only message (the reported bug).
    assert "text=" not in page.url, page.url


def test_send_mode_delivers_and_confirms_the_bubble(tmp_path):
    page = FakePage()
    pdf = make_pdf(tmp_path)
    result = ww.attach_via_page(page, pdf, "9876543210", "Invoice attached.",
                                "Amit Kumar", timeout=3, send=True)
    assert result["sent"] is True
    assert result["delivered"] is True
    assert result["sent_at"]
    assert "invoice.pdf" in result["message"]
    assert page.send_clicks == 1, "Send must be clicked exactly once"
    assert "text=" not in page.url


def test_send_without_proof_is_flagged_as_maybe_sent(tmp_path):
    page = FakePage(delivery_proof=False)
    pdf = make_pdf(tmp_path)
    try:
        ww.attach_via_page(page, pdf, "9876543210", "Invoice attached.",
                           "Amit Kumar", timeout=1, send=True)
    except ww.WebDeliveryUnconfirmed as e:
        assert getattr(e, "maybe_sent", False) is True
        assert "check" in str(e).lower()
    else:
        raise AssertionError("a missing delivery proof must never report success")
    assert page.send_clicks == 1, "Send was pressed, so it must be reported"


def test_send_mode_aborts_before_send_on_a_wrong_chat(tmp_path):
    page = FakePage(header="+91 90000 00000", chat_phone="919000000000")
    pdf = make_pdf(tmp_path)
    try:
        ww.attach_via_page(page, pdf, "9876543210", "Invoice.",
                           "Amit Kumar", timeout=1, send=True)
    except ww.WebChatMismatch:
        pass
    else:
        raise AssertionError("a wrong chat must be refused")
    assert page.send_clicks == 0
    assert page.files_set == []


def test_attachment_fails_when_the_window_cannot_be_focused(tmp_path):
    # Regression: WhatsApp Web ignores the Attach click while the window is not
    # focused, so the old code reported "no preview" for a working layout.
    page = FakePage(allow_focus=False)
    try:
        _run(tmp_path, page)
    except ww.WebAttachmentFailed as e:
        assert "Attach menu" in str(e), str(e)
    else:
        raise AssertionError("an unfocused window must fail, not hang")
    assert page.files_set == [], "nothing may be uploaded without a menu"


def test_header_is_scoped_to_the_chat_pane():
    # Regression: a bare ``header`` selector matched the sidebar's
    # "Updates in Status" header and blamed it on the wrong chat.
    assert ww.SEL_HEADER == "#main header", ww.SEL_HEADER


def test_wrong_chat_aborts_before_uploading(tmp_path):
    page = FakePage(header="Someone Else", chat_phone="919000000001",
                    search_box=False)
    try:
        _run(tmp_path, page)
    except ww.WebChatMismatch as e:
        assert "Refusing to attach" in str(e)
        assert "Someone Else" in str(e), str(e)
    else:
        raise AssertionError("a mismatched chat must abort")
    assert page.files_set == [], "nothing may be uploaded to the wrong chat"


def test_no_open_chat_fails_before_upload(tmp_path):
    page = FakePage(chat_open=False, search_box=False)
    try:
        _run(tmp_path, page)
    except ww.WebChatMismatch as e:
        assert "no conversation open" in str(e).lower(), str(e)
    else:
        raise AssertionError("a chat-less page must abort")
    assert page.files_set == []


def test_search_fallback_opens_the_customer_chat(tmp_path):
    # Deep link left an unrelated chat open; the sidebar search must find the
    # customer's number and the flow must verify the NEW chat before uploading.
    page = FakePage(header="Office Group", search_box=True, chat_phone=None,
                    search_target=("919876543210", "aditya"))
    result = _run(tmp_path, page, name="Aditya")
    assert page.header == "aditya"
    assert result["chat"]["matched_by"] == "name"
    assert page.attached_name == "invoice.pdf"
    assert page.files_set, "the PDF must be attached after verification"


def test_subtitle_title_does_not_break_verification(tmp_path):
    # Live finding: the first span[title] is often a subtitle, e.g.
    # "click here for contact info"; the contact name is a later title.
    page = FakePage(header="aditya", chat_phone=None,
                    header_titles=["click here for contact info", "aditya"])
    result = _run(tmp_path, page, name="Aditya")
    assert result["chat"]["matched_by"] == "name"


def test_subtitle_only_header_is_refused(tmp_path):
    page = FakePage(header="click here for contact info",
                    header_titles=["click here for contact info"],
                    search_box=False, chat_phone="919000000001")
    try:
        _run(tmp_path, page, name="Aditya")
    except ww.WebChatMismatch as e:
        assert "Refusing to attach" in str(e)
    else:
        raise AssertionError("a header with no contact identity must be refused")
    assert page.files_set == []


def test_number_wins_over_a_similar_name(tmp_path):
    # The phone in Contact info wins over a display name that looks similar.
    page = FakePage(header="Amit Kumar")
    result = ww.attach_via_page(page, make_pdf(tmp_path), "9876543210", "",
                                None, timeout=1)
    assert result["chat"]["matched_by"] in ("phone", "number"), result["chat"]


def test_missing_attach_button_reports_attachment_failure(tmp_path):
    page = FakePage(attach=False)
    try:
        _run(tmp_path, page)
    except ww.WebAttachmentFailed as e:
        assert "Attach menu" in str(e), str(e)
    else:
        raise AssertionError("a page without Attach must fail")
    assert page.files_set == []
    assert page.send_clicks == 0


def test_preview_never_appearing_is_a_failure(tmp_path):
    page = FakePage(preview=False)
    try:
        _run(tmp_path, page)
    except ww.WebAttachmentFailed as e:
        assert "Nothing was sent" in str(e)
    else:
        raise AssertionError("no preview must not be reported as attached")


def test_missing_send_control_is_a_timeout(tmp_path):
    page = FakePage(send_icon=False)
    try:
        _run(tmp_path, page)
    except ww.WebTimeout as e:
        assert "never finished preparing" in str(e)
    else:
        raise AssertionError("unfinished upload must not be reported as ready")


def test_login_required_is_reported(tmp_path):
    page = FakePage(logged_in=False)
    os.environ["WHATSAPP_COUNTRY_CODE"] = "91"
    real_timeout = ww.LOGIN_TIMEOUT
    ww.LOGIN_TIMEOUT = 0.5
    try:
        _run(tmp_path, page)
    except ww.WebLoginRequired as e:
        assert "scan the QR" in str(e)
    else:
        raise AssertionError("logged-out page must ask for a QR scan")
    finally:
        ww.LOGIN_TIMEOUT = real_timeout


def test_unsaved_contact_matches_on_number_in_url(tmp_path):
    # No name given; the header shows a number, so the URL match is used.
    page = FakePage(header="+91 98765 43210")
    result = ww.attach_via_page(page, make_pdf(tmp_path), "9876543210", "",
                                None, timeout=1)
    assert result["attached"] is True
    assert result["chat"]["matched_by"] in ("phone", "number", "url")


def test_unexpected_browser_error_is_wrapped(tmp_path):
    class Boom:
        def run(self, fn):
            raise RuntimeError("browser crashed")

    real = ww._session
    ww._session = lambda: Boom()
    try:
        ww.attach_invoice("9876543210", make_pdf(tmp_path), "hi")
    except ww.WebFailed as e:
        assert "browser crashed" in str(e)
        assert "Nothing was sent" in str(e)
    else:
        raise AssertionError("a browser crash must be wrapped as WebFailed")
    finally:
        ww._session = real


def test_missing_playwright_message_is_actionable():
    import importlib.util
    if importlib.util.find_spec("playwright") is not None:
        return  # installed: the CLI self-check covers the real browser
    try:
        ww._ensure_playwright()
    except ww.WebNotInstalled as e:
        assert "pip install playwright" in str(e), str(e)
    else:
        raise AssertionError("missing Playwright must raise WebNotInstalled")


def _run_all():
    import inspect
    import tempfile
    tests = [v for k, v in sorted(globals().items())
             if k.startswith("test_") and callable(v)]
    for test in tests:
        if len(inspect.signature(test).parameters) == 1:
            with tempfile.TemporaryDirectory() as tmp:
                test(Path(tmp))
        else:
            test()
        print(f"  ok  {test.__name__}")
    print(f"\n{len(tests)} passed")


if __name__ == "__main__":
    _run_all()
