"""Lightweight Markdown-to-dark-glass-RichText HTML formatter for Qt Quick TextEdit."""

from __future__ import annotations

from html import escape
import re

_LATEX_MAP = (
    (r"\\text\{([^}]*)\}", r"\1"),
    (r"\\mathbf\{([^}]*)\}", r"\1"),
    (r"\\frac\{([^}]*)\}\{([^}]*)\}", r"(\1) / (\2)"),
    (r"\\sqrt\{([^}]*)\}", r"√(\1)"),
    (r"\\cdot", "·"),
    (r"\\times", "×"),
    (r"\\quad", "  "),
    (r"\\left\(", "("),
    (r"\\right\)", ")"),
    (r"\\rightarrow", "→"),
    (r"\\le", "≤"),
    (r"\\ge", "≥"),
    (r"\\approx", "≈"),
    (r"\\sum", "∑"),
)


def _clean_latex(expr: str) -> str:
    out = expr
    for pattern, repl in _LATEX_MAP:
        out = re.sub(pattern, repl, out)
    return re.sub(r"\\([A-Za-z]+)", r"\1", out).strip()


def extract_code_blocks(text: str) -> list[tuple[str, str]]:
    """Return list of (language, code) tuples from fenced code blocks."""
    blocks: list[tuple[str, str]] = []
    for m in re.finditer(r"```([A-Za-z0-9_+-]*)\n([\s\S]*?)```", text or ""):
        blocks.append((m.group(1) or "code", m.group(2).rstrip()))
    return blocks


def compact_preview(text: str) -> str:
    """Clean Markdown punctuation for compact 1-3 line companion preview."""
    if not text:
        return ""
    lines = []
    for line in text.splitlines():
        s = re.sub(r"^\s{0,3}#{1,6}\s+", "", line)
        s = re.sub(r"\*\*(.+?)\*\*", r"\1", s)
        s = re.sub(r"`([^`]+)`", r"\1", s)
        lines.append(s)
    return "\n".join(lines).strip()


def _inline_html(text: str, accent: str, search: str = "") -> str:
    # Convert inline $...$ latex first before escaping
    text = re.sub(r"\$([^$\n]{1,160}?)\$", lambda m: f"`{_clean_latex(m.group(1))}`", text)
    parts: list[str] = []
    pos = 0
    token_re = re.compile(r"(`[^`]+`|\[[^\]]+\]\([^)]+\)|\*\*[^*]+\*\*|\*[^*]+\*)")
    for m in token_re.finditer(text):
        if m.start() > pos:
            parts.append(_highlight(escape(text[pos:m.start()]), search))
        tok = m.group(0)
        if tok.startswith("`") and tok.endswith("`"):
            inner = _highlight(escape(tok[1:-1]), search)
            parts.append(f'<span style="font-family:Consolas,monospace;background-color:#1c2536;color:#bde9f5;">&nbsp;{inner}&nbsp;</span>')
        elif tok.startswith("["):
            lm = re.fullmatch(r"\[([^\]]+)\]\(([^)]+)\)", tok)
            if lm and lm.group(2).startswith(("http://", "https://", "file:///")):
                parts.append(f'<a href="{escape(lm.group(2), quote=True)}" style="color:{escape(accent)};text-decoration:underline;">{escape(lm.group(1))}</a>')
            else:
                parts.append(escape(tok))
        elif tok.startswith("**"):
            parts.append(f"<b>{_highlight(escape(tok[2:-2]), search)}</b>")
        else:
            parts.append(f"<i>{_highlight(escape(tok[1:-1]), search)}</i>")
        pos = m.end()
    if pos < len(text):
        parts.append(_highlight(escape(text[pos:]), search))
    return "".join(parts)


def _highlight(escaped_text: str, search: str) -> str:
    q = (search or "").strip()
    if len(q) < 2:
        return escaped_text
    pattern = re.compile(re.escape(escape(q)), re.IGNORECASE)
    return pattern.sub(lambda m: f'<span style="background-color:#265b6e;color:#ffffff;"><b>{m.group(0)}</b></span>', escaped_text)


def markdown_to_html(text: str, accent: str = "#64dce6", search: str = "") -> str:
    """Render Markdown safely into dark-glass RichText HTML (no opaque light backgrounds)."""
    if not text:
        return ""
    norm = text.replace("\r\n", "\n")
    norm = re.sub(
        r"\$\$([\s\S]*?)\$\$",
        lambda m: "\n> `" + _clean_latex(m.group(1)).replace("\n", " ") + "`\n",
        norm,
    )
    lines = norm.split("\n")
    out: list[str] = ['<div style="color:#edf2fa;font-family:\'Segoe UI Variable\',sans-serif;line-height:142%;">']
    i = 0
    in_list = False

    def close_list():
        nonlocal in_list
        if in_list:
            out.append("</ul>")
            in_list = False

    while i < len(lines):
        stripped = lines[i].strip()
        if not stripped:
            close_list()
            i += 1
            continue
        if stripped.startswith("```"):
            close_list()
            lang = escape(stripped[3:].strip() or "code")
            code_lines = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            i += 1
            body = escape("\n".join(code_lines))
            out.append(
                f'<table width="98%" cellspacing="0" cellpadding="8" style="background-color:#0d1320;margin-top:6px;margin-bottom:8px;">'
                f'<tr><td style="color:#8ea4c4;font-size:11px;font-family:Consolas,monospace;background-color:#131b2c;">{lang}</td></tr>'
                f'<tr><td style="color:#d9ecff;font-size:13px;font-family:Consolas,monospace;"><pre style="margin:0;white-space:pre-wrap;">{body}</pre></td></tr>'
                f"</table>"
            )
            continue
        if stripped in ("---", "***", "___"):
            close_list()
            out.append('<hr style="border:none;border-top:1px solid #2b354a;margin:8px 0;"/>')
            i += 1
            continue
        if stripped.startswith("|") and i + 1 < len(lines) and re.match(r"^\s*\|?[\s:|-]+\|", lines[i + 1]):
            close_list()
            rows = []
            while i < len(lines) and "|" in lines[i]:
                row_txt = lines[i].strip().strip("|")
                if not re.fullmatch(r"[\s:|-]+", row_txt):
                    rows.append([c.strip() for c in row_txt.split("|")])
                i += 1
            if rows:
                out.append('<table width="100%" cellspacing="1" cellpadding="5" style="background-color:#263042;margin:6px 0;">')
                for r_idx, row in enumerate(rows):
                    bg = "#162134" if r_idx == 0 else ("#111722" if r_idx % 2 else "#141b28")
                    tag = "th" if r_idx == 0 else "td"
                    weight = "font-weight:bold;color:#ffffff;" if r_idx == 0 else "color:#e5ecf7;"
                    out.append("<tr>" + "".join(f'<{tag} style="background-color:{bg};{weight}text-align:left;">{_inline_html(c, accent, search)}</{tag}>' for c in row) + "</tr>")
                out.append("</table>")
            continue
        if m := re.match(r"^(#{1,4})\s+(.+)$", stripped):
            close_list()
            lvl = len(m.group(1))
            sizes = {1: "18px", 2: "16px", 3: "15px", 4: "14px"}[lvl]
            out.append(f'<p style="font-size:{sizes};font-weight:600;color:#ffffff;margin-top:8px;margin-bottom:4px;">{_inline_html(m.group(2), accent, search)}</p>')
            i += 1
            continue
        if m := re.match(r"^(?:[-*+•]|\d+[.)])\s+(.+)$", stripped):
            if not in_list:
                out.append('<ul style="margin-top:3px;margin-bottom:6px;margin-left:16px;">')
                in_list = True
            out.append(f'<li style="margin-bottom:3px;">{_inline_html(m.group(1), accent, search)}</li>')
            i += 1
            continue
        if stripped.startswith(">"):
            close_list()
            out.append(f'<p style="margin:4px 0 6px 10px;color:#cde4f7;">{_inline_html(stripped[1:].strip(), accent, search)}</p>')
            i += 1
            continue
        close_list()
        para = [stripped]
        i += 1
        while i < len(lines):
            nxt = lines[i].strip()
            if not nxt or nxt.startswith(("#", "```", "|", ">", "---")) or re.match(r"^(?:[-*+•]|\d+[.)])\s+", nxt):
                break
            para.append(nxt)
            i += 1
        out.append(f'<p style="margin-top:3px;margin-bottom:6px;">{_inline_html(" ".join(para), accent, search)}</p>')
    close_list()
    out.append("</div>")
    return "".join(out)
