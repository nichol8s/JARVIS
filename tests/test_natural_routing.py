"""Regression tests for natural-language compound routing and visual file discovery."""

from __future__ import annotations

import os
import time
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from config.settings import load
from core.assistant import Assistant
from core.autonomous_loop import classify_autonomous_intent
from core.computer_use import VisualCursorCoordinator
from core.skills import _normalize_spoken_numbers, interpret
from tools.visual_workflows import find_and_open_file_visually


def _dummy_agent():
    return SimpleNamespace(selected=None, browser=None, monitor=None, fs=SimpleNamespace(history=[]))


@pytest.mark.parametrize(
    "text, expected_tool, expected_args",
    [
        (
            "Jarvis, open Downloads, find the latest PDF and open it.",
            "visual_find_file",
            {"folder": "downloads", "kind": "pdf", "open_file": True},
        ),
        (
            "Open Downloads and show me the newest image.",
            "visual_find_file",
            {"folder": "downloads", "kind": "image", "open_file": False},
        ),
        (
            "Open Documents and find a Word file.",
            "visual_find_file",
            {"folder": "documents", "kind": "word", "open_file": False},
        ),
        (
            "Find the latest PDF in Documents.",
            "visual_find_file",
            {"folder": "documents", "kind": "pdf", "open_file": False},
        ),
        (
            "Go to Desktop and open my project folder.",
            "fs_open_folder",
            {"folder": "Desktop/project"},
        ),
        (
            "Open Calculator and multiply seventeen by twenty-three.",
            "calculator",
            {"expression": "17 * 23"},
        ),
        (
            "Open Brave and search for Python tutorials.",
            "visual_browser_search",
            {"browser": "brave", "query": "Python tutorials"},
        ),
        (
            "Open Settings and navigate to Sound.",
            "visual_settings",
            {"topic": "sound", "highlight": ""},
        ),
        (
            "Calculate 17 times 23 and write the result in Notepad.",
            "calc_to_notepad",
            {"expression": "17 times 23"},
        ),
        (
            "Open Notepad and write a paragraph.",
            "notepad_type",
            {"text": "a paragraph"},
        ),
    ],
)
def test_natural_compound_commands_route_without_prefixes(text, expected_tool, expected_args):
    plan = interpret(_dummy_agent(), text)
    assert plan is not None, f"Failed to interpret: {text}"
    assert plan[0]["tool"] == expected_tool
    assert plan[0]["arguments"] == expected_args


def test_spoken_numbers_normalization():
    assert _normalize_spoken_numbers("multiply seventeen by twenty-three") == "multiply 17 by 23"
    assert _normalize_spoken_numbers("forty two plus eight") == "42 plus 8"


def test_paint_brushes_routes_to_autonomous_agent():
    goal = classify_autonomous_intent("Open Paint and show me the Brushes menu.")
    assert goal is not None
    assert "Brushes" in goal


def test_exact_failed_sentence_never_triggers_unapproved_app_error(monkeypatch):
    provider = Mock()
    assistant = Assistant(load(), provider)
    called = {}

    def _fake_find(folder, kind, *, open_file=True, cursor=None, stop=None, own_hwnds=()):
        called.update(folder=folder, kind=kind, open_file=open_file)
        from core.computer_use import VisualActionResult

        return VisualActionResult(True, "Opened newest_report.pdf from Downloads.")

    monkeypatch.setattr("tools.visual_workflows.find_and_open_file_visually", _fake_find)
    out = "".join(assistant.reply("Jarvis, open Downloads, find the latest PDF and open it."))
    assert "approved app" not in out.lower()
    assert "newest_report.pdf" in out
    assert called == {"folder": "downloads", "kind": "pdf", "open_file": True}
    provider.stream.assert_not_called()


def test_security_denials_preserved_for_unsafe_single_targets():
    provider = Mock()
    assistant = Assistant(load(), provider)
    for bad in ("open notepad & calc", "open file:///c:/windows/system32/cmd.exe", "open powershell", "open cmd"):
        reply = "".join(assistant.reply(bad))
        assert "approved" in reply.lower(), f"Expected security denial for {bad}, got: {reply}"
    provider.stream.assert_not_called()


def test_find_and_open_picks_newest_pdf_ignoring_newer_non_pdf_and_nested(tmp_path, monkeypatch):
    old_pdf = tmp_path / "report_old.pdf"
    new_pdf = tmp_path / "report_final.pdf"
    newer_txt = tmp_path / "notes_very_new.txt"
    nested = tmp_path / "nested"
    nested.mkdir()
    nested_pdf = nested / "nested_future.pdf"

    now = time.time()
    old_pdf.write_bytes(b"%PDF-1.4\n%%EOF\n")
    new_pdf.write_bytes(b"%PDF-1.4\n%%EOF\n")
    newer_txt.write_text("newer than pdfs", encoding="utf-8")
    nested_pdf.write_bytes(b"%PDF-1.4\n%%EOF\n")

    os.utime(old_pdf, (now - 3600, now - 3600))
    os.utime(new_pdf, (now - 600, now - 600))
    os.utime(newer_txt, (now - 10, now - 10))
    os.utime(nested_pdf, (now, now))

    monkeypatch.setattr("tools.visual_workflows._explorer_windows", lambda own=(): [])
    monkeypatch.setattr("os.startfile", lambda p: None)

    cursor = VisualCursorCoordinator("Fast")
    res = find_and_open_file_visually(tmp_path, "pdf", open_file=False, cursor=cursor, stop=Event())
    assert res.ok is True
    assert "report_final.pdf" in res.summary
    assert "report_old.pdf" not in res.summary
    assert "notes_very_new.txt" not in res.summary
    assert "nested_future.pdf" not in res.summary
    assert res.traces and res.traces[0].cursor_start_ts <= res.traces[0].cursor_arrived_ts <= res.traces[0].action_ts


def test_find_and_open_empty_folder_and_unsafe_extension(tmp_path, monkeypatch):
    monkeypatch.setattr("tools.visual_workflows._explorer_windows", lambda own=(): [])
    monkeypatch.setattr("os.startfile", lambda p: None)

    res_empty = find_and_open_file_visually(tmp_path, "pdf", open_file=True, cursor=VisualCursorCoordinator("Fast"))
    assert res_empty.ok is False
    assert "No PDF files found" in res_empty.summary

    res_unsafe = find_and_open_file_visually(tmp_path, "exe", open_file=True, cursor=VisualCursorCoordinator("Fast"))
    assert res_unsafe.ok is False
    assert "unsafe" in res_unsafe.summary.lower() or "unsupported" in res_unsafe.summary.lower()


def test_find_and_open_verifies_opened_viewer_and_cursor_order(tmp_path, monkeypatch):
    pdf = tmp_path / "verify_doc.pdf"
    pdf.write_bytes(b"%PDF-1.4\n%%EOF\n")
    opened = []
    calls = {"n": 0}

    def _fake_startfile(p):
        opened.append(str(p))

    def _fake_list_windows(own=()):
        calls["n"] += 1
        if opened:
            return [{"hwnd": 777, "app": "msedge", "title": "verify_doc.pdf - Edge", "pid": 1, "bounds": (0, 0, 800, 600)}]
        return []

    monkeypatch.setattr("tools.visual_workflows._explorer_windows", lambda own=(): [])
    monkeypatch.setattr("os.startfile", _fake_startfile)
    monkeypatch.setattr("core.computer_use.DesktopObserver.list_windows", _fake_list_windows)

    cursor = VisualCursorCoordinator("Fast")
    res = find_and_open_file_visually(tmp_path, "pdf", open_file=True, cursor=cursor, stop=Event())
    assert res.ok is True
    assert "Opened verify_doc.pdf" in res.summary
    assert opened and opened[-1].endswith("verify_doc.pdf")
    tr = res.traces[-1]
    assert tr.cursor_start_ts <= tr.cursor_arrived_ts <= tr.action_ts <= tr.verified_ts
    assert tr.ok is True
