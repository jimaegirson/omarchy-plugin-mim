#!/usr/bin/env python3
"""MIM — Make It Mine.

Turns a short phrase into an Omarchy-style wordmark using Omarchy's own
omarchy-ascii renderer (Delta Corps Priest 1, the FIGlet font the Omarchy
logo is drawn in). Optional bonus captions can go at the top/bottom left and
top/bottom right of the wordmark. Then it can:

  * preview the lockup as a transparent PNG for the popup,
  * apply it to ~/.config/omarchy/branding/screensaver.txt,
  * save a transparent white PNG (and the ASCII source) under ~/Pictures/mim/,
  * restore Omarchy's stock screensaver wordmark.

The helper only reads its text argument, writes the files named above, and
runs fixed local tools (omarchy-ascii and rsvg-convert, with magick as a
fallback). No shell is involved in handling user text.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

MAX_TEXT = 32
MAX_CAPTION = 36
MAX_LINES = 3
MAX_COLS = 128
PNG_SCALE = 8
PNG_PAD = 2  # transparent padding around the artwork, in subpixels

# Root helper installed once by the user (see README). The plugin checks that
# it is a regular root-owned, non-writable executable before enabling the
# login/boot buttons; root never runs anything from the plugin directory.
HELPER_BIN = Path("/usr/local/libexec/mim-helper")
HELPER_SHA256 = "017f9fcd1905dc196418c50d5fd5f4f6b6cf34de79b48f51fa1c739ca345ed5c"
HELPER_COMMIT = "5d9170f70e0a266f88a1467bb8edffbe0e6aafed"
HELPER_MAX_BYTES = 512 * 1024
LOGO_PAYLOAD_VERSION = 1

CELL_W = 2
CELL_H = 4

# JetBrains Mono's advance is 0.6em; this makes one caption cell 2 units wide,
# the same terminal column as a block character.
CAPTION_FONT_SIZE = round(CELL_W / 0.6, 4)
CAPTION_BASELINE = 3.2

# Letters NFKD does not decompose (or decomposes into non-ASCII forms). These
# fold to A–Z; Æ/æ are deliberately absent because MIM draws Æ as its own
# glyph instead of spelling it AE.
SPECIAL_FOLDS = {
    "Œ": "OE", "œ": "oe",
    "Ł": "L", "ł": "l", "ß": "SS", "ẞ": "SS", "Đ": "D", "đ": "d",
    "Ħ": "H", "ħ": "h", "Ŧ": "T", "ŧ": "t", "Ŋ": "NG", "ŋ": "ng",
    "Ĳ": "IJ", "ĳ": "ij", "İ": "I", "ı": "i", "ĸ": "K", "ŉ": "N", "ſ": "s",
}

# Æ is not in Delta Corps Priest 1 (the Omarchy logo FIGlet font), so MIM
# supplies it itself: the font's own A and E glyphs fused into one ligature,
# sharing A's right stroke with E's left stroke. Same 8-row cap height and
# 3-column strokes as its neighbours; laid out as a fixed block so following
# letters never shear.
AE_GLYPH = [
    "   ▄███████████████",
    "  ███    ███    ███",
    "  ███    ███    █▀",
    "  ███   ▄███▄▄▄",
    "▀███████████▀▀▀",
    "  ███    ███    █▄",
    "  ███    ███    ███",
    "  ███    ██████████",
]
AE_WIDTH = max(len(row) for row in AE_GLYPH)
AE_LETTER_GAP = 2   # blank columns between Æ and neighbouring glyph blocks
AE_SPACE_EXTRA = 5  # a space adds roughly one font space glyph's width

# Norwegian, Danish, Swedish and Icelandic letters. MIM preserves them instead of
# folding them away: captions keep their case and wordmarks draw custom glyphs
# built from the font's own glyph shapes.
REGIONAL_CHARS = set("ÆæØøÅåÄäÞþÐðÁáÉéÍíÓóÚúÝýÖö")
CUSTOM_LETTERS = "ÆØÅÄÞÐÁÉÍÓÚÝÖ"
ACCENTED_GLYPHS = {
    "Á": ("acute", "A"), "É": ("acute", "E"), "Í": ("acute", "I"),
    "Ó": ("acute", "O"), "Ú": ("acute", "U"), "Ý": ("acute", "Y"),
    "Ö": ("umlaut", "O"), "Ä": ("umlaut", "A"), "Å": ("ring", "A"),
}

# omarchy-ascii uses these five block characters, one cell each.
BLOCKS = {
    "█": ((0, 0), (1, 0), (0, 1), (1, 1), (0, 2), (1, 2), (0, 3), (1, 3)),
    "▀": ((0, 0), (1, 0), (0, 1), (1, 1)),
    "▄": ((0, 2), (1, 2), (0, 3), (1, 3)),
    "▌": ((0, 0), (0, 1), (0, 2), (0, 3)),
    "▐": ((1, 0), (1, 1), (1, 2), (1, 3)),
    " ": (),
}

class MimError(Exception):
    def __init__(self, code: str, message: str, **extra):
        super().__init__(message)
        self.code = code
        self.message = message
        self.extra = extra


def emit(payload: dict) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def fail(code: str, message: str, **extra) -> int:
    payload = {"ok": False, "error": code, "message": message}
    payload.update(extra)
    emit(payload)
    return 1


def home_dir() -> Path:
    return Path(os.environ.get("HOME") or str(Path.home())).expanduser()


def config_home() -> Path:
    raw = os.environ.get("XDG_CONFIG_HOME")
    if raw:
        p = Path(raw).expanduser()
        if p.is_absolute():
            return p
    return home_dir() / ".config"


def screensaver_path() -> Path:
    return config_home() / "omarchy" / "branding" / "screensaver.txt"


def stock_logo_path() -> Path:
    backup = Path("/var/lib/omarchy/mim/logo.stock.txt")
    if backup.is_file():
        try:
            backup.read_bytes()
            return backup
        except OSError:
            pass
    omarchy_path = os.environ.get("OMARCHY_PATH") or "/usr/share/omarchy"
    return Path(omarchy_path) / "logo.txt"


def find_ascii_tool() -> str:
    override = os.environ.get("OMARCHY_ASCII")
    candidates = [override] if override else []
    found = shutil.which("omarchy-ascii")
    if found:
        candidates.append(found)
    omarchy_path = os.environ.get("OMARCHY_PATH") or "/usr/share/omarchy"
    candidates.extend([
        str(Path(omarchy_path) / "bin" / "omarchy-ascii"),
        "/usr/share/omarchy/bin/omarchy-ascii",
        "/usr/bin/omarchy-ascii",
    ])
    for candidate in candidates:
        if candidate and os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    raise MimError("font_missing", "omarchy-ascii was not found")


def add_skipped(skipped: list[str], ch: str) -> None:
    if ch in skipped:
        return
    if ch.isprintable():
        shown = ch
    elif ord(ch) < 0x100:
        shown = f"\\x{ord(ch):02x}"
    else:
        shown = f"\\u{{{ord(ch):04x}}}"
    if shown not in skipped:
        skipped.append(shown)


def fold_ascii_chars(raw: str) -> str:
    """Fold ligatures and accents to plain ASCII characters, dropping marks."""
    out: list[str] = []
    for ch in str(raw or ""):
        folded = SPECIAL_FOLDS.get(ch, ch)
        for part in folded:
            for piece in unicodedata.normalize("NFKD", part):
                if not unicodedata.combining(piece):
                    out.append(piece)
    return "".join(out)


def normalize_text(raw: str) -> tuple[str, list[str]]:
    raw = str(raw or "")
    if len(raw) > 256:
        raise MimError("too_long", "That text is too long.", limit=MAX_TEXT)

    # Preserve Norwegian/Danish/Icelandic letters as themselves; fold other
    # accents (Café -> CAFE), keep A-Z and single spaces.
    chars: list[str] = []
    skipped: list[str] = []
    for original in raw:
        if original.isspace():
            chars.append(" ")
            continue
        upper = original.upper()
        if upper in REGIONAL_CHARS:
            chars.append(upper)
            continue
        for ch in fold_ascii_chars(original):
            if ch.isspace():
                chars.append(" ")
            elif ch.isascii() and ch.isalpha():
                chars.append(ch.upper())
            else:
                add_skipped(skipped, ch)

    normalized = " ".join("".join(chars).split())
    if not normalized:
        if raw.strip() == "":
            raise MimError("empty", "Type a name or phrase first.")
        raise MimError("no_letters", "Omarchy's logo font draws letters only.", limit=MAX_TEXT)
    if len(normalized) > MAX_TEXT:
        raise MimError("too_long", "That text is too long.", limit=MAX_TEXT)
    return normalized, skipped


def normalize_caption(raw: str, skipped: list[str]) -> str:
    """Keep printable ASCII and regional letters for a caption."""
    if raw is None:
        return ""
    raw = str(raw)
    if len(raw) > 128:
        raise MimError("caption_too_long", "That bonus text is too long.", limit=MAX_CAPTION)
    chars: list[str] = []
    for original in raw:
        if original.isspace():
            chars.append(" ")
        elif original in REGIONAL_CHARS:
            chars.append(original)
        elif " " <= original <= "~":
            chars.append(original)
        else:
            for ch in fold_ascii_chars(original):
                if ch.isspace():
                    chars.append(" ")
                elif " " <= ch <= "~" or ch in REGIONAL_CHARS:
                    chars.append(ch)
                else:
                    add_skipped(skipped, ch)
    caption = " ".join("".join(chars).split())
    if len(caption) > MAX_CAPTION:
        raise MimError("caption_too_long", "That bonus text is too long.", limit=MAX_CAPTION)
    return caption


def normalize_captions(args: argparse.Namespace, skipped: list[str]) -> dict[str, str]:
    return {
        "topLeft": normalize_caption(getattr(args, "top_left", ""), skipped),
        "topRight": normalize_caption(getattr(args, "top_right", ""), skipped),
        "bottomLeft": normalize_caption(getattr(args, "bottom_left", ""), skipped),
        "bottomRight": normalize_caption(getattr(args, "bottom_right", ""), skipped),
    }


def _valid_ascii(stdout: str) -> list[str]:
    rows = [line.rstrip() for line in stdout.splitlines()]
    while rows and rows[-1] == "":
        rows.pop()
    if not rows:
        raise MimError("render_failed", "omarchy-ascii returned no art")
    for row in rows:
        for ch in row:
            if ch not in BLOCKS:
                raise MimError("render_failed", "omarchy-ascii returned unexpected output")
    return rows


def _render_plain(tool: str, text: str) -> tuple[list[str], int]:
    try:
        proc = subprocess.run(
            [tool, "--", text],
            capture_output=True,
            text=True,
            timeout=10,
            env={**os.environ, "LC_ALL": "C.UTF-8"},
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise MimError("render_failed", f"omarchy-ascii could not run: {exc}") from exc
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        raise MimError("render_failed", detail or "omarchy-ascii failed")
    rows = _valid_ascii(proc.stdout)
    width = max((len(row) for row in rows), default=0)
    return rows, width


_CUSTOM_GLYPH_CACHE: dict[tuple[str, str], tuple[list[str], int]] = {}


def _pixels_to_rows(width: int, pixels: list[bytearray]) -> list[str]:
    """Quantize a pixel grid back to the five Omarchy block characters."""
    patterns = [(ch, set(offsets)) for ch, offsets in BLOCKS.items()]
    rows: list[str] = []
    for y0 in range(0, len(pixels), CELL_H):
        row: list[str] = []
        for x0 in range(0, width, CELL_W):
            cell = set()
            for dy in range(CELL_H):
                for dx in range(CELL_W):
                    y, x = y0 + dy, x0 + dx
                    if y < len(pixels) and x < width and pixels[y][x]:
                        cell.add((dx, dy))
            best = " "
            best_score = -99
            for ch, offsets in patterns:
                score = len(cell & offsets) - len(cell - offsets) - len(offsets - cell)
                if score > best_score:
                    best, best_score = ch, score
            row.append(best)
        rows.append("".join(row).rstrip())
    while rows and rows[-1] == "":
        rows.pop()
    return rows


def _center_fragment(fragment: str, width: int, shift: int = 0) -> str:
    pad = max(0, (width - len(fragment)) // 2 + shift)
    return " " * pad + fragment


def _custom_glyph(tool: str, ch: str) -> tuple[list[str], int]:
    key = (tool, ch)
    if key in _CUSTOM_GLYPH_CACHE:
        return _CUSTOM_GLYPH_CACHE[key]
    if ch == "Æ":
        result = (AE_GLYPH, AE_WIDTH)
    else:
        accent = None
        base = ch
        if ch in ACCENTED_GLYPHS:
            accent, base = ACCENTED_GLYPHS[ch]
        elif ch == "Ø":
            base = "O"
        elif ch == "Ð":
            base = "D"
        elif ch == "Þ":
            base = "P"
        rows, width = _render_plain(tool, base)
        if ch == "Ø":
            w, _h, pixels = ascii_to_pixels("\n".join(rows))
            height = len(pixels)
            for y in range(height):
                x = round((height - 1 - y) * (w - 3) / max(1, height - 1))
                for k in (0, 1):
                    if 0 <= x + k < w:
                        pixels[y][x + k] = 1
            rows = _pixels_to_rows(w, pixels)
            width = max((len(r) for r in rows), default=0)
        elif ch == "Ð":
            w, _h, pixels = ascii_to_pixels("\n".join(rows))
            mid = len(pixels) // 2
            for y in range(max(0, mid - 2), min(len(pixels), mid + 4)):
                for x in range(0, min(w, w // 2 + 2)):
                    pixels[y][x] = 1
            rows = _pixels_to_rows(w, pixels)
            width = max((len(r) for r in rows), default=0)
        if accent == "acute":
            rows = [_center_fragment("▄██", width, 1)] + rows
        elif accent == "umlaut":
            rows = [_center_fragment("██ ██", width)] + rows
        elif accent == "ring":
            rows = [
                _center_fragment("▄██▄", width),
                _center_fragment("█  █", width),
                _center_fragment("▀██▀", width),
            ] + rows
        result = (rows, width)
    _CUSTOM_GLYPH_CACHE[key] = result
    return result


def _render_with_custom(tool: str, text: str) -> tuple[list[str], int]:
    """Render text with custom glyphs for regional letters alongside the font."""
    blocks: list[tuple[list[str], int]] = []
    spaces_before: list[int] = []
    pending_spaces = 0
    i = 0
    length = len(text)
    while i < length:
        ch = text[i]
        if ch == " ":
            pending_spaces += 1
            i += 1
            continue
        if ch in CUSTOM_LETTERS:
            rows, width = _custom_glyph(tool, ch)
            blocks.append((rows, width))
            spaces_before.append(pending_spaces)
            pending_spaces = 0
            i += 1
            continue
        end = i
        while end < length and text[end] not in (" ",) and text[end] not in CUSTOM_LETTERS:
            end += 1
        run = text[i:end]
        rows, width = _render_plain(tool, run)
        blocks.append((rows, width))
        spaces_before.append(pending_spaces)
        pending_spaces = 0
        i = end

    if not blocks:
        raise MimError("empty", "Type a name or phrase first.")

    height = max(len(rows) for rows, _width in blocks)
    leading = spaces_before[0] * AE_SPACE_EXTRA if spaces_before else 0
    out: list[str] = []
    for y in range(height):
        line: list[str] = [" " * leading] if leading else []
        for index, (rows, width) in enumerate(blocks):
            if index > 0:
                gap = AE_LETTER_GAP + spaces_before[index] * AE_SPACE_EXTRA
                line.append(" " * gap)
            pad_top = height - len(rows)
            text_row = rows[y - pad_top] if y >= pad_top else ""
            line.append(text_row.ljust(width))
        out.append("".join(line).rstrip())

    while out and out[-1] == "":
        out.pop()
    return out, max((len(row) for row in out), default=0)


def render_raw(tool: str, text: str) -> tuple[list[str], int]:
    if any(ch in CUSTOM_LETTERS for ch in text):
        return _render_with_custom(tool, text)
    return _render_plain(tool, text)


def layout_wordmark(tool: str, normalized: str) -> tuple[str, int, int, int]:
    """Return (ascii, cols, rows, line_count) fitting width and line limits."""
    cache: dict[str, tuple[list[str], int]] = {}

    def measured(text: str) -> tuple[list[str], int]:
        if text not in cache:
            cache[text] = render_raw(tool, text)
        return cache[text]

    def split_word(word: str) -> tuple[str, str]:
        take = 1
        for i in range(2, len(word) + 1):
            if measured(word[:i])[1] <= MAX_COLS:
                take = i
            else:
                break
        return word[:take], word[take:]

    lines: list[str] = []
    current = ""
    for word in normalized.split(" "):
        if not word:
            continue
        candidate = word if not current else current + " " + word
        if measured(candidate)[1] <= MAX_COLS:
            current = candidate
            continue
        if current:
            lines.append(current)
            current = ""
        while measured(word)[1] > MAX_COLS:
            prefix, rest = split_word(word)
            lines.append(prefix)
            word = rest
        current = word
    if current:
        lines.append(current)

    if not lines:
        raise MimError("empty", "Type a name or phrase first.")
    if len(lines) > MAX_LINES:
        raise MimError("too_long", "That phrase needs too many lines for the screensaver.", limit=MAX_TEXT)

    blocks = [(line, *measured(line)) for line in lines]
    overall_width = max(width for _, _, width in blocks)
    out: list[str] = []
    for index, (_line, rows, width) in enumerate(blocks):
        pad = " " * max(0, (overall_width - width) // 2)
        for row in rows:
            out.append((pad + row).rstrip())
        if index < len(blocks) - 1:
            out.append("")

    final_width = max((len(row) for row in out), default=0)
    return "\n".join(out), final_width, len(out), len(lines)


def compose_ascii(art_text: str, art_cols: int, captions: dict[str, str]) -> tuple[str, int, int, list[dict]]:
    """Place optional bonus captions at the four corners of the wordmark.

    A caption sits on the art's first/last row when that row has room for it
    (the compact look of a hand-composed lockup); otherwise a caption row is
    added above or below. Returns the composed ASCII, its size, and the
    caption placements needed to draw the same captions in the PNG.
    """
    tl = captions.get("topLeft", "")
    tr = captions.get("topRight", "")
    bl = captions.get("bottomLeft", "")
    br = captions.get("bottomRight", "")

    def pair_width(left: str, right: str) -> int:
        return len(left) + (2 if left and right else 0) + len(right)

    canvas = max(art_cols, pair_width(tl, tr), pair_width(bl, br))
    rows = [list(line.ljust(art_cols)) + [" "] * (canvas - art_cols) for line in art_text.splitlines()]
    if not rows:
        rows = [[" "] * canvas]
    placements: list[dict] = []

    def segment_is_free(row: list[str], start: int, length: int) -> bool:
        return length <= 0 or (start >= 0 and start + length <= len(row) and all(row[i] == " " for i in range(start, start + length)))

    def put_text(row: list[str], text: str, col: int) -> None:
        for offset, ch in enumerate(text):
            row[col + offset] = ch

    def add_caption(row: list[str], name: str, text: str, col: int, row_index: int) -> None:
        if not text:
            return
        put_text(row, text, col)
        placements.append({
            "name": name,
            "text": text,
            "col": col,
            "row": row_index,
            "anchor": "end" if name in ("topRight", "bottomRight") else "start",
        })

    if tl or tr:
        left_col = 0
        right_col = canvas - len(tr)
        fits = True
        if tl and not segment_is_free(rows[0], left_col, len(tl)):
            fits = False
        if tr and not segment_is_free(rows[0], right_col, len(tr)):
            fits = False
        if tl and tr and len(tl) + 1 > right_col:
            fits = False
        if fits:
            add_caption(rows[0], "topLeft", tl, left_col, 0)
            add_caption(rows[0], "topRight", tr, right_col, 0)
        else:
            caption_row = [" "] * canvas
            add_caption(caption_row, "topLeft", tl, left_col, 0)
            add_caption(caption_row, "topRight", tr, right_col, 0)
            rows.insert(0, caption_row)

    if bl or br:
        last = len(rows) - 1
        left_col = 0
        right_col = canvas - len(br)
        fits = True
        if bl and not segment_is_free(rows[last], left_col, len(bl)):
            fits = False
        if br and not segment_is_free(rows[last], right_col, len(br)):
            fits = False
        if bl and br and len(bl) + 1 > right_col:
            fits = False
        if fits:
            add_caption(rows[last], "bottomLeft", bl, left_col, last)
            add_caption(rows[last], "bottomRight", br, right_col, last)
        else:
            caption_row = [" "] * canvas
            add_caption(caption_row, "bottomLeft", bl, left_col, len(rows))
            add_caption(caption_row, "bottomRight", br, right_col, len(rows))
            rows.append(caption_row)

    lines = ["".join(row).rstrip() for row in rows]
    final_width = max((len(line) for line in lines), default=0)
    return "\n".join(lines), final_width, len(lines), placements


def validate_color(value: str) -> str:
    value = str(value or "").strip()
    if not re.fullmatch(r"#[0-9A-Fa-f]{6}", value):
        raise MimError("render_failed", "PNG color must look like #RRGGBB")
    return value.upper()


def ascii_to_pixels(ascii_text: str) -> tuple[int, int, list[bytearray]]:
    lines = ascii_text.splitlines()
    cols = max((len(line) for line in lines), default=0)
    width = cols * CELL_W
    height = len(lines) * CELL_H
    pixels = [bytearray(width) for _ in range(height)]
    for line_index, line in enumerate(lines):
        base_y = line_index * CELL_H
        for col_index, ch in enumerate(line):
            if ch == " ":
                continue
            offsets = BLOCKS.get(ch)
            if offsets is None:
                # Caption characters are drawn as SVG text over the pixel
                # art; printable ASCII and Æ/æ are permitted here for that
                # reason.
                if " " <= ch <= "~" or ch in ("Æ", "æ"):
                    continue
                raise MimError("render_failed", f"Unsupported art character: {ch!r}")
            base_x = col_index * CELL_W
            for dx, dy in offsets:
                pixels[base_y + dy][base_x + dx] = 1
    return width, height, pixels


def make_svg(width: int, height: int, pixels: list[bytearray], color: str, placements: list[dict] | None = None) -> str:
    total_w = width + 2 * PNG_PAD
    total_h = height + 2 * PNG_PAD
    parts: list[str] = []
    for y, row in enumerate(pixels):
        x = 0
        while x < width:
            if not row[x]:
                x += 1
                continue
            start = x
            while x < width and row[x]:
                x += 1
            run = x - start
            parts.append(f"M{start + PNG_PAD} {y + PNG_PAD}h{run}v1h-{run}z")

    captions: list[str] = []
    font_stack = "JetBrainsMono Nerd Font, JetBrainsMono NF, monospace"
    for placement in placements or []:
        text = str(placement.get("text", ""))
        if not text:
            continue
        col = int(placement.get("col", 0))
        row = int(placement.get("row", 0))
        anchor = "end" if placement.get("anchor") == "end" else "start"
        if anchor == "end":
            x = PNG_PAD + (col + len(text)) * CELL_W
        else:
            x = PNG_PAD + col * CELL_W
        y = PNG_PAD + row * CELL_H + CAPTION_BASELINE
        captions.append(
            f'<text x="{x}" y="{y}" text-anchor="{anchor}" '
            f'font-family="{font_stack}" font-size="{CAPTION_FONT_SIZE}" '
            f'fill="{color}">{xml_escape(text)}</text>'
        )

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'width="{total_w * PNG_SCALE}" height="{total_h * PNG_SCALE}" '
        f'viewBox="0 0 {total_w} {total_h}">'
        f'<path fill="{color}" d="{"".join(parts)}"/>'
        f'{"".join(captions)}</svg>\n'
    )


def render_png(ascii_text: str, color: str, out_path: Path, placements: list[dict] | None = None) -> None:
    color = validate_color(color)
    width, height, pixels = ascii_to_pixels(ascii_text)
    svg = make_svg(width, height, pixels, color, placements)
    out_path = out_path.expanduser()
    if not out_path.is_absolute():
        out_path = Path.cwd() / out_path
    out_path.parent.mkdir(parents=True, exist_ok=True)

    tmp_dir = Path(tempfile.mkdtemp(prefix=".mim-", dir=str(out_path.parent)))
    try:
        svg_path = tmp_dir / "art.svg"
        png_path = tmp_dir / "art.png"
        svg_path.write_text(svg, encoding="utf-8")

        renderer = None
        if shutil.which("rsvg-convert"):
            renderer = "rsvg"
        elif shutil.which("magick"):
            renderer = "magick"
        if renderer is None:
            raise MimError("render_failed", "Neither rsvg-convert nor magick is installed")

        if renderer == "rsvg":
            cmd = ["rsvg-convert", "-f", "png", "-o", str(png_path), str(svg_path)]
        else:
            cmd = ["magick", "-background", "none", str(svg_path), "PNG32:" + str(png_path)]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise MimError("render_failed", f"PNG renderer could not run: {exc}") from exc
        if proc.returncode != 0 or not png_path.is_file() or png_path.stat().st_size == 0:
            detail = (proc.stderr or proc.stdout or "").strip()
            raise MimError("render_failed", detail or "PNG rendering failed")

        os.chmod(png_path, 0o644)
        os.replace(png_path, out_path)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def atomic_write(path: Path, data: bytes, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".mim-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.chmod(tmp_name, mode)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def runtime_dir() -> Path:
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if runtime:
        root = Path(runtime).expanduser() / "mim"
    else:
        root = Path(tempfile.gettempdir()) / f"mim-{os.getuid()}"
    root.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(root, 0o700)
    except OSError:
        pass
    return root


def preview_path() -> Path:
    return runtime_dir() / "preview.png"


def draft_path() -> Path:
    return runtime_dir() / "draft.txt"


def pictures_dir() -> Path:
    override = os.environ.get("MIM_PNG_DIR")
    if override:
        p = Path(override).expanduser()
        return p if p.is_absolute() else home_dir() / p

    user_dirs = home_dir() / ".config" / "user-dirs.dirs"
    try:
        for line in user_dirs.read_text(encoding="utf-8", errors="replace").splitlines():
            match = re.match(r'^\s*XDG_PICTURES_DIR="(.*)"\s*$', line)
            if match:
                value = match.group(1).replace("$HOME", str(home_dir()))
                if value.startswith("/"):
                    return Path(value)
    except OSError:
        pass

    env_dir = os.environ.get("XDG_PICTURES_DIR")
    if env_dir:
        p = Path(env_dir).expanduser()
        if p.is_absolute():
            return p
    return home_dir() / "Pictures"


def slug_for(normalized: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", normalized.lower()).strip("-")
    slug = slug[:40].strip("-")
    return slug or "mim"


def build_composition(args: argparse.Namespace, tool: str):
    normalized, skipped = normalize_text(args.text)
    captions = normalize_captions(args, skipped)
    art_text, art_cols, _art_rows, line_count = layout_wordmark(tool, normalized)
    ascii_text, cols, rows, placements = compose_ascii(art_text, art_cols, captions)
    if cols > MAX_COLS:
        raise MimError("caption_too_long", "That lockup is wider than the screensaver canvas.", limit=MAX_CAPTION)
    return normalized, skipped, captions, ascii_text, cols, rows, line_count, placements


def add_caption_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--top-left", default="")
    parser.add_argument("--top-right", default="")
    parser.add_argument("--bottom-left", default="")
    parser.add_argument("--bottom-right", default="")


def output_slug(normalized: str, captions: dict[str, str], ascii_text: str) -> str:
    base = slug_for(normalized)
    if not any(captions.values()):
        return base
    digest = hashlib.sha1(ascii_text.encode("utf-8")).hexdigest()[:8]
    return f"{base}-{digest}"


def command_preview(args: argparse.Namespace) -> int:
    try:
        tool = find_ascii_tool()
        normalized, skipped, captions, ascii_text, cols, rows, line_count, placements = build_composition(args, tool)
        color = validate_color(args.color)
        out = Path(args.out).expanduser() if args.out else preview_path()
        if not out.is_absolute():
            out = Path.cwd() / out
        render_png(ascii_text, color, out, placements)
        emit({
            "ok": True,
            "ascii": ascii_text,
            "text": normalized,
            "captions": captions,
            "skipped": skipped,
            "cols": cols,
            "rows": rows,
            "lines": line_count,
            "preview": str(out),
            "color": color,
        })
        return 0
    except MimError as exc:
        return fail(exc.code, exc.message, **exc.extra)
    except Exception as exc:  # keep IPC output machine-readable
        return fail("write_failed", f"Preview failed: {exc}")


def command_apply(args: argparse.Namespace) -> int:
    try:
        tool = find_ascii_tool()
        normalized, skipped, captions, ascii_text, cols, rows, line_count, placements = build_composition(args, tool)
        color = validate_color(args.color)

        mim_dir = pictures_dir() / "mim"
        mim_dir.mkdir(parents=True, exist_ok=True)
        slug = output_slug(normalized, captions, ascii_text)
        png_path = mim_dir / f"{slug}.png"
        ascii_copy = mim_dir / f"{slug}.txt"

        # Render the PNG first so a broken renderer never overwrites the
        # user's current screensaver branding.
        render_png(ascii_text, color, png_path, placements)

        target = screensaver_path()
        try:
            atomic_write(target, (ascii_text + "\n").encode("utf-8"))
            atomic_write(ascii_copy, (ascii_text + "\n").encode("utf-8"))
        except OSError as exc:
            raise MimError("write_failed", f"Could not write branding: {exc}") from exc

        emit({
            "ok": True,
            "ascii": ascii_text,
            "text": normalized,
            "captions": captions,
            "skipped": skipped,
            "cols": cols,
            "rows": rows,
            "lines": line_count,
            "png": str(png_path),
            "asciiPath": str(ascii_copy),
            "screensaver": str(target),
            "color": color,
        })
        return 0
    except MimError as exc:
        return fail(exc.code, exc.message, **exc.extra)
    except Exception as exc:
        return fail("write_failed", f"Apply failed: {exc}")


def command_stage(args: argparse.Namespace) -> int:
    """Write the current draft ASCII for Preview without applying it."""
    try:
        tool = find_ascii_tool()
        normalized, skipped, captions, ascii_text, cols, rows, line_count, _placements = build_composition(args, tool)
        draft = draft_path()
        atomic_write(draft, (ascii_text + "\n").encode("utf-8"))
        emit({
            "ok": True,
            "ascii": ascii_text,
            "text": normalized,
            "captions": captions,
            "skipped": skipped,
            "cols": cols,
            "rows": rows,
            "lines": line_count,
            "draft": str(draft),
        })
        return 0
    except MimError as exc:
        return fail(exc.code, exc.message, **exc.extra)
    except Exception as exc:
        return fail("write_failed", f"Staging the preview failed: {exc}")


def helper_is_installed(path: Path | None = None) -> bool:
    """True only when the installed helper is root-owned, non-writable,
    executable, and its SHA-256 matches the reviewed helper source."""
    target = Path(path) if path is not None else HELPER_BIN
    try:
        st = os.lstat(target)
    except OSError:
        return False
    if not stat.S_ISREG(st.st_mode):
        return False
    if st.st_uid != 0 or (st.st_mode & 0o022) != 0:
        return False
    if not (st.st_mode & 0o111):
        return False
    try:
        data = target.read_bytes()
    except OSError:
        return False
    if len(data) > HELPER_MAX_BYTES:
        return False
    return hashlib.sha256(data).hexdigest() == HELPER_SHA256


def encode_logo_payload(ascii_text: str, placements: list[dict]) -> str:
    """Encode the composed layout as base64url JSON for the root helper."""
    data = {
        "v": LOGO_PAYLOAD_VERSION,
        "ascii": ascii_text,
        "placements": [
            {
                "text": str(p.get("text", "")),
                "col": int(p.get("col", 0)),
                "row": int(p.get("row", 0)),
                "anchor": "end" if p.get("anchor") == "end" else "start",
            }
            for p in placements
            if str(p.get("text", ""))
        ],
    }
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def command_helper_status(_args: argparse.Namespace) -> int:
    emit({"ok": True, "installed": helper_is_installed(), "path": str(HELPER_BIN)})
    return 0


def command_prepare_logo(args: argparse.Namespace) -> int:
    """Return the validated layout payload for the root-owned helper."""
    try:
        tool = find_ascii_tool()
        normalized, skipped, captions, ascii_text, cols, rows, line_count, placements = build_composition(args, tool)
        payload = encode_logo_payload(ascii_text, placements)
        emit({
            "ok": True,
            "ascii": ascii_text,
            "text": normalized,
            "captions": captions,
            "skipped": skipped,
            "cols": cols,
            "rows": rows,
            "lines": line_count,
            "payload": payload,
        })
        return 0
    except MimError as exc:
        return fail(exc.code, exc.message, **exc.extra)
    except Exception as exc:
        return fail("write_failed", f"Preparing the login logo failed: {exc}")


def command_reset(_args: argparse.Namespace) -> int:
    try:
        stock = stock_logo_path()
        try:
            data = stock.read_bytes()
        except OSError as exc:
            raise MimError("font_missing", f"Stock logo not found: {exc}") from exc
        target = screensaver_path()
        try:
            atomic_write(target, data)
        except OSError as exc:
            raise MimError("write_failed", f"Could not restore the screensaver: {exc}") from exc
        emit({"ok": True, "screensaver": str(target)})
        return 0
    except MimError as exc:
        return fail(exc.code, exc.message, **exc.extra)
    except Exception as exc:
        return fail("write_failed", f"Reset failed: {exc}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="mim.py")
    sub = parser.add_subparsers(dest="command", required=True)

    preview = sub.add_parser("preview")
    preview.add_argument("--color", default="#FFFFFF")
    preview.add_argument("--out", default="")
    add_caption_options(preview)
    preview.add_argument("text")
    preview.set_defaults(func=command_preview)

    apply = sub.add_parser("apply")
    apply.add_argument("--color", default="#FFFFFF")
    add_caption_options(apply)
    apply.add_argument("text")
    apply.set_defaults(func=command_apply)

    stage = sub.add_parser("stage")
    add_caption_options(stage)
    stage.add_argument("text")
    stage.set_defaults(func=command_stage)

    helper_status = sub.add_parser("helper-status")
    helper_status.set_defaults(func=command_helper_status)

    prepare_logo = sub.add_parser("prepare-logo")
    add_caption_options(prepare_logo)
    prepare_logo.add_argument("text")
    prepare_logo.set_defaults(func=command_prepare_logo)

    reset = sub.add_parser("reset")
    reset.set_defaults(func=command_reset)
    return parser


def main(argv: list[str]) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code or 0)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
