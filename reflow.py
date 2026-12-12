"""Reflows captured tab lines into full-width rows.

A video shows a fixed number of bars per frame however busy they are, so a
bar of whole notes takes as much paper as a bar of sixteenths. This shrinks the
blank stretches between notes, keeps busy passages at their original spacing,
and lays the bars of consecutive captures end to end, breaking rows at bar
lines. The captured pixels are only cut and joined, never redrawn, so nothing
can be misread; glyphs keep the size they would have had without reflowing.

Everything here works on lines already scaled to the page content width.
"""
import cv2
import numpy as np
from PIL import Image

from clean_tab import _stretched, notation

INK_LEVEL = 30           # notation() response that counts as a drawn stroke
STAFF_COVER = 0.5        # share of a row a staff line must span
BAR_COVER = 0.95         # share of a staff a bar line must span
MAX_BAR_WIDTH = 0.012    # wider "bar lines" are something else (a highlight)
MAX_LINE_THICKNESS = 14  # px; taller horizontal bands are text, not staff lines
FAINT_SHARE = 0.6        # strokes weaker than this share of a line's strongest are faint
MAX_FAINT_EDGE = 0.25    # trim at most this share of a line from each end
MIN_FILL = 0.6           # rows filled less than this are not stretched
MIN_BREAK_FILL = 0.6     # a row may end at a bar line only past this share


def _staff_groups(lines_mask):
    """[(top, bottom)] row spans of each staff (a run of evenly spaced lines).

    Also returns the typical gap between neighbouring lines, or None.
    """
    rows = np.flatnonzero(lines_mask.mean(axis=1) >= STAFF_COVER)
    if rows.size == 0:
        return [], None
    centers, start = [], rows[0]
    for a, b in zip(rows[:-1], rows[1:]):
        if b != a + 1:
            centers.append((start + a) // 2)
            start = b
    centers.append((start + rows[-1]) // 2)
    if len(centers) < 2:
        return [(centers[0], centers[0])], None
    gaps = np.diff(centers)
    spacing = float(np.median(gaps))
    groups, top = [], centers[0]
    for prev, cur, gap in zip(centers[:-1], centers[1:], gaps):
        if gap > 2 * spacing:            # a lyric or chord row between staffs
            groups.append((top, prev))
            top = cur
    groups.append((top, centers[-1]))
    return groups, spacing


def analyse(image):
    """Column flags for one line: which columns are blank, which are bar lines.

    Returns ``(blank, bar, top_line, spacing, strong)``. A blank column holds
    nothing but staff lines; a bar line spans every staff from top to bottom
    line; a strong column holds a stroke drawn at full contrast, unlike the
    faded preview of the next bar some videos show at the edge.
    ``top_line`` is the row of the first staff line (None if no staff is found)
    and ``spacing`` the gap between staff lines, used to size what stays blank.
    """
    gray = cv2.cvtColor(np.asarray(image.convert("RGB")), cv2.COLOR_RGB2GRAY)
    response = notation(_stretched(gray))
    ink = (response > INK_LEVEL).astype(np.uint8)
    width = ink.shape[1]

    # Staff lines: long horizontal runs, bridging the gaps digits and the dashes
    # of a text tab leave in them.
    closed = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (61, 1)))
    lines = cv2.morphologyEx(closed, cv2.MORPH_OPEN,
                             cv2.getStructuringElement(cv2.MORPH_RECT, (max(61, width // 4), 1)))
    # Bridging also turns a row of text (counts, lyrics) into a long band, but
    # that band is as tall as the text; a staff line is a few pixels thick.
    thick = cv2.morphologyEx(lines, cv2.MORPH_OPEN,
                             cv2.getStructuringElement(cv2.MORPH_RECT, (1, MAX_LINE_THICKNESS + 1)))
    lines = lines & (1 - cv2.dilate(thick, np.ones((3, 1), np.uint8)))
    groups, spacing = _staff_groups(lines)

    # Everything that is not a staff line, minus specks of noise.
    glyphs = ink & (1 - cv2.dilate(lines, np.ones((3, 1), np.uint8)))
    glyphs = cv2.morphologyEx(glyphs, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    blank = glyphs.sum(axis=0) < 2
    contrast = (response * glyphs).max(axis=0).astype(np.float32)
    strong = contrast >= FAINT_SHARE * max(1.0, float(np.percentile(contrast, 95)))

    bar = np.zeros(width, bool)
    if groups and spacing:
        bar[:] = True
        for top, bottom in groups:
            if bottom - top < spacing:   # a single line is no staff to span
                bar[:] = False
                break
            bar &= ink[top:bottom + 1].mean(axis=0) >= BAR_COVER
        # A bar line stops at the staff; the edge of a highlight box or a
        # video panel runs on above and below it.
        reach = int(round(0.8 * spacing))
        above = ink[max(0, groups[0][0] - reach - 2):max(1, groups[0][0] - reach + 3)].any(axis=0)
        below = ink[groups[-1][1] + reach - 2:groups[-1][1] + reach + 3].any(axis=0)
        if below.size == width:
            bar &= ~(above & below)
        # A real bar line is a thin stroke; drop wide runs (highlight boxes).
        bar = _drop_wide_runs(bar, int(MAX_BAR_WIDTH * width))
    top_line = groups[0][0] if groups else None
    return blank, bar, top_line, spacing, strong


def _runs(flags):
    """[(start, end)] of every run of True in `flags`, end exclusive."""
    padded = np.concatenate([[False], flags, [False]])
    edges = np.flatnonzero(padded[1:] != padded[:-1])
    return list(zip(edges[::2], edges[1::2]))


def _drop_wide_runs(flags, max_width):
    out = flags.copy()
    for start, end in _runs(flags):
        if end - start > max_width:
            out[start:end] = False
    return out


def _shift_rows(array, dy, fill):
    """`array` moved down by `dy` rows (up if negative), padded with `fill`."""
    if dy == 0:
        return array
    out = np.empty_like(array)
    out[...] = fill
    if dy > 0:
        out[dy:] = array[:-dy]
    else:
        out[:dy] = array[-dy:]
    return out


class _Strip:
    """All lines joined end to end, with per-column blank / bar-line flags."""

    def __init__(self, images):
        info = [analyse(img) for img in images]
        spacings = [i[3] for i in info if i[3]]
        self.spacing = float(np.median(spacings)) if spacings else None
        tops = [i[2] for i in info if i[2] is not None]
        target_top = int(np.median(tops)) if tops else None
        height = max(img.height for img in images)

        pixels, blank, bar = [], [], []
        for img, (b, r, top, _s, strong) in zip(images, info):
            a = np.asarray(img.convert("RGB"))
            a, b, r = self._trim_faint_edges(a, b, r, strong)
            fill = np.median(np.concatenate([a[0], a[-1]]), axis=0).astype(np.uint8)
            if a.shape[0] < height:
                pad = np.empty((height - a.shape[0], a.shape[1], 3), np.uint8)
                pad[...] = fill
                a = np.vstack([a, pad])
            # Line up the staffs so joined captures read as one staff.
            if target_top is not None and top is not None:
                a = _shift_rows(a, target_top - top, fill)
            a, b, r = self._squeeze(a, b, r)
            closed = bool(bar) and bar[-1][int(0.8 * bar[-1].size):].any()
            a, b, r = self._trim_join(a, b, r, closed)
            pixels.append(a)
            blank.append(b)
            bar.append(r)
        self.pixels = np.hstack(pixels)
        self.blank = np.concatenate(blank)
        self.bar = np.concatenate(bar)

    def _trim_faint_edges(self, pixels, blank, bar, strong):
        """Cuts faint ends off a capture: a greyed preview of the next bar on
        the right, a greyed bar number on the left. The next capture shows
        that bar again at full contrast, so keeping it would print it twice."""
        cols = np.flatnonzero(strong)
        if cols.size == 0:
            return pixels, blank, bar
        margin = int(round(0.6 * self.spacing)) if self.spacing else 12
        width = strong.size
        start = max(0, int(cols[0]) - margin)
        end = min(width, int(cols[-1]) + 1 + margin)
        # Keep a bar line that closes the last bar just past the margin.
        closing = np.flatnonzero(bar[end:min(width, end + 2 * margin)])
        if closing.size:
            end += int(closing[-1]) + 1
        if start > MAX_FAINT_EDGE * width:
            start = 0
        if end < (1 - MAX_FAINT_EDGE) * width:
            end = width
        return pixels[:, start:end], blank[start:end], bar[start:end]

    def _squeeze(self, pixels, blank, bar):
        """Shortens every blank stretch longer than one staff-line gap."""
        keep_width = int(round(self.spacing)) if self.spacing else 0
        if keep_width < 4:
            return pixels, blank, bar
        keep = np.ones(blank.size, bool)
        for start, end in _runs(blank):
            if end - start > keep_width:
                drop = np.ones(end - start, bool)
                drop[np.linspace(0, end - start - 1, keep_width).astype(int)] = False
                keep[start:end][drop] = False
        return pixels[:, keep], blank[keep], bar[keep]

    @staticmethod
    def _trim_join(pixels, blank, bar, previous_closed):
        """Drops what comes before a capture's first bar line when joining it.

        The previous capture already closed with a bar line, and the clef or
        string names in front of the first one would only repeat mid-row.
        """
        if not previous_closed or not bar.any():
            return pixels, blank, bar
        first = int(np.argmax(bar))
        if first > 0.2 * bar.size:       # no early bar: keep the capture whole
            return pixels, blank, bar
        while first < bar.size and bar[first]:
            first += 1                   # the previous line's bar line stands in
        return pixels[:, first:], blank[first:], bar[first:]


def _justify(pixels, blank, width):
    """Widens a row to `width` by repeating blank columns, spread evenly."""
    extra = width - pixels.shape[1]
    spots = np.flatnonzero(blank)
    if extra <= 0 or spots.size == 0:
        return None
    repeats = np.ones(pixels.shape[1], int)
    chosen = spots[np.linspace(0, spots.size - 1, extra).astype(int)]
    np.add.at(repeats, chosen, 1)
    return np.repeat(pixels, repeats, axis=1)


def common_scale(images, line_spacing):
    """Factor that brings the song's staff-line gap down to `line_spacing` px.

    Videos draw tab at very different sizes, so a fixed page width turns some
    into huge print. Never enlarges, and one factor serves the whole song so
    every row is the same height.
    """
    sample = images[::max(1, len(images) // 12)]
    spacings = [sp for sp in (analyse(img)[3] for img in sample) if sp]
    if not spacings:
        return 1.0
    return min(1.0, line_spacing / float(np.median(spacings)))


def reflow_lines(images, width, line_spacing=None):
    """Rows exactly `width` px wide holding the bars of `images`, in order.

    With `line_spacing`, captures drawn larger than that staff-line gap are
    first scaled down to it (see `common_scale`).
    """
    if not images:
        return []
    if line_spacing:
        factor = common_scale(images, line_spacing)
        if factor < 0.97:
            images = [img.resize((max(1, round(img.width * factor)), max(1, round(img.height * factor))),
                                 Image.LANCZOS) for img in images]
    strip = _Strip(images)
    pixels, blank, bar = strip.pixels, strip.blank, strip.bar
    fill = np.median(np.concatenate([pixels[0], pixels[-1]]), axis=0).astype(np.uint8)
    total = pixels.shape[1]
    bars = _runs(bar)

    rows, start = [], 0
    while start < total:
        end = min(start + width, total)
        if end < total:
            # Prefer ending on a bar line, then in a blank gap, then anywhere.
            low = start + int(MIN_BREAK_FILL * width)
            fitting = [b for b in bars if low <= b[0] and b[1] <= end]
            if fitting:
                end = fitting[-1][1]
            else:
                gaps = np.flatnonzero(blank[low:end])
                if gaps.size:
                    end = low + int(gaps[-1]) + 1
        row, row_blank = pixels[:, start:end], blank[start:end]
        if row.shape[1] >= MIN_FILL * width:
            justified = _justify(row, row_blank, width)
            if justified is not None:
                row = justified
        if row.shape[1] < width:
            pad = np.empty((row.shape[0], width - row.shape[1], 3), np.uint8)
            pad[...] = fill
            row = np.hstack([row, pad])
        rows.append(Image.fromarray(np.ascontiguousarray(row[:, :width])))
        # A row that ended on a bar line opens the next with it, like a new system.
        if end < total and bar[end - 1]:
            back = end - 1
            while back > start and bar[back - 1]:
                back -= 1
            start = back if back > start else end
        else:
            start = end
    return rows
