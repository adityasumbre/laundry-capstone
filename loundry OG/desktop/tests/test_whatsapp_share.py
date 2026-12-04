"""Tests for the free (no-account) WhatsApp share path.

Runnable with or without pytest:

    cd desktop && python tests/test_whatsapp_share.py
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import whatsapp_share as ws  # noqa: E402
from whatsapp_service import WhatsAppValidationError  # noqa: E402

os.environ["WHATSAPP_COUNTRY_CODE"] = "91"


def test_link_encodes_text_and_strips_plus():
    url = ws.wa_deep_link("9876543210", "Bill REG-1\nTotal: Rs.100")
    assert url.startswith("https://wa.me/919876543210?text="), url
    assert "+" not in url.split("?")[0], "wa.me links must not contain '+'"
    assert "REG-1%0ATotal" in url, url
    assert " " not in url, "spaces must be percent-encoded"
    assert "%20" in url


def test_link_rejects_unusable_numbers():
    for bad in ("", None, "abc", "123"):
        try:
            ws.wa_deep_link(bad, "x")
        except WhatsAppValidationError:
            continue
        raise AssertionError(f"{bad!r} should have been rejected")


def test_local_number_gets_country_code():
    assert ws.wa_deep_link("098765 43210", "hi").startswith(
        "https://wa.me/919876543210?")
    assert ws.wa_deep_link("+91 98765 43210", "hi").startswith(
        "https://wa.me/919876543210?")


def test_build_share_carries_recipient_message_and_pdf():
    link = ws.build_share(
        "9876543210",
        "invoices/REG-2026-0001.pdf",
        "*Shop*\nBill No: REG-2026-0001\nGrand Total: Rs.100.00",
    )
    assert link.to == "+919876543210"
    assert link.to.lstrip("+") in link.url
    assert "REG-2026-0001" in link.message
    assert "REG-2026-0001" in link.url
    assert Path(link.pdf).is_absolute(), link.pdf
    assert link.pdf.endswith("REG-2026-0001.pdf")
    # Click-to-chat can never attach the file; the UI must say so.
    assert link.manual_attach is True


def test_link_message_drops_the_attached_claim():
    caption = "*Shop*\nBill No: REG-1\nYour invoice PDF is attached."
    assert ws.for_link(caption) == "*Shop*\nBill No: REG-1"
    link = ws.build_share("9876543210", "invoices/REG-1.pdf", caption)
    assert "attached" not in link.message.lower(), link.message
    assert "attached" not in link.url.lower(), "link must not promise an attachment"


def test_build_share_rejects_unusable_number():
    try:
        ws.build_share("not-a-number", "invoices/x.pdf", "hi")
    except WhatsAppValidationError:
        return
    raise AssertionError("build_share must validate the recipient")


def test_reveal_file_is_safe_for_missing_paths():
    assert ws.reveal_file("invoices/definitely-not-here.pdf") is False


def test_protocol_link_opens_the_desktop_app():
    link = ws.protocol_link("098765 43210", "Hello there")
    assert link.startswith("whatsapp://send?phone=919876543210"), link
    assert "text=Hello%20there" in link


def test_open_chat_falls_back_to_the_browser():
    real_platform, real_open = ws.sys.platform, ws.webbrowser.open
    opened = []
    ws.sys.platform = "linux"          # skip the Windows/macOS app branch
    ws.webbrowser.open = lambda url, new=0: (opened.append(url), True)[1]
    try:
        assert ws.open_chat("https://wa.me/91987?text=x", "9876543210", "hi") is True
        assert opened and opened[-1].startswith("https://wa.me/")
    finally:
        ws.sys.platform, ws.webbrowser.open = real_platform, real_open


def test_open_chat_reports_failure_when_nothing_launches():
    real_platform, real_open = ws.sys.platform, ws.webbrowser.open
    ws.sys.platform = "linux"
    ws.webbrowser.open = lambda url, new=0: False
    try:
        assert ws.open_chat("https://wa.me/1?text=x", "9876543210", "hi") is False
    finally:
        ws.sys.platform, ws.webbrowser.open = real_platform, real_open


def test_attach_hint_names_the_file():
    hint = ws.attach_hint("C:/tmp/REG-2026-0001.pdf")
    assert "REG-2026-0001.pdf" in hint
    assert "cannot attach" in hint


def test_share_mode_prefers_explicit_setting():
    real_load = ws.whatsapp_service.load_env_file
    real_env = os.environ.pop("WHATSAPP_MODE", None)
    ws.whatsapp_service.load_env_file = lambda *a, **k: {}
    try:
        assert ws.share_mode() == ws.MODE_LINK, "unset must open WhatsApp"

        for value in ("web", "link"):
            os.environ["WHATSAPP_MODE"] = value
            assert ws.share_mode() == value, "explicit setting must win"

        os.environ["WHATSAPP_MODE"] = "nonsense"
        assert ws.share_mode() == ws.MODE_LINK, "invalid value falls back to link"

        os.environ["WHATSAPP_MODE"] = " web "
        assert ws.share_mode() == ws.MODE_WEB

        os.environ["WHATSAPP_MODE"] = "cloud"
        assert ws.share_mode() == ws.MODE_LINK, "cloud mode was removed"
    finally:
        ws.whatsapp_service.load_env_file = real_load
        os.environ.pop("WHATSAPP_MODE", None)
        if real_env is not None:
            os.environ["WHATSAPP_MODE"] = real_env


def _run_all():
    tests = [v for k, v in sorted(globals().items())
             if k.startswith("test_") and callable(v)]
    for test in tests:
        test()
        print(f"  ok  {test.__name__}")
    print(f"\n{len(tests)} passed")


if __name__ == "__main__":
    _run_all()
