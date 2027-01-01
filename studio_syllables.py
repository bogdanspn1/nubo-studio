"""Fit Studio's editable syllable marks to Whisper words and a 16 kHz vocal stem.

Only the local transcription worker needs NumPy. The main server may import
this module without the optional audio-analysis environment.
"""

from __future__ import annotations

from dataclasses import dataclass
from heapq import nlargest
import math
import re
import unicodedata


_HOP = 10  # milliseconds
_VOWELS = frozenset("аеёиоуыэюя")
_ONSETS = frozenset(
    "бл бр вл вр вз вс гл гн гр дв др зв зл зн кл кн кр мн пл пр ск сл см сн сп "
    "ст св тр тв фл фр хв хр цв чт шк шл шп шт стр скр спл вск взг".split()
)
_JOIN_NEXT = frozenset(
    "в во к ко на о об от до у с со и а не ни для над под из за по без при но или "
    "оба обе два две весь все всю этот эта это эти мой моя мои твою нашу свой свою "
    "a an in at to and or the of from for with".split()
)
_FINAL = re.compile(r'[.!?…][»”"’)\]]*$')
_SOFT = re.compile(r'[,;:—–][»”"’)\]]*$')
_ANNOTATION = re.compile(
    r"[\[(]\s*(?:music|noise|silence|applause|inaudible|музыка|шум|тишина|аплодисменты)\s*[\])]", re.I
)


@dataclass
class _Group:
    words: list[str]
    start: int
    end: int
    weak: bool


def _groups(words, duration):
    """Keep transcription order. Join collapsed timestamps instead of losing clitics."""
    result = []
    prefix = ""
    budget = 30000
    for record in words:
        if not isinstance(record, dict):
            continue
        raw = record.get("word")
        if not isinstance(raw, str) or len(raw) > 256:
            continue
        raw = re.sub(r"<\|[^|]*\|>", "", raw)
        raw = "".join(c for c in raw if c.isspace() or unicodedata.category(c) not in ("Cc", "Cf", "Cs"))
        raw = re.sub(r"\s+([,;:.!?…])", r"\1", raw.replace("|", "").strip())
        if not raw or _ANNOTATION.fullmatch(raw):
            continue
        if not any(c.isalnum() for c in raw):
            if raw in ("«", "(", "“", "„", "["):
                prefix = raw
            elif result and len(raw) <= 4 and all(unicodedata.category(c).startswith("P") for c in raw):
                if len(result[-1].words[-1]) < 256:
                    result[-1].words[-1] += raw
            continue
        try:
            start = round(float(record["start"]) * 1000)
            end = round(float(record["end"]) * 1000)
            probability = float(record.get("probability", 0))
        except (KeyError, ValueError, TypeError, OverflowError):
            continue
        if end < start or end < 0 or start >= duration or not math.isfinite(probability):
            continue
        tokens = (prefix + raw).split()
        prefix = ""
        if len(tokens) > 32:
            continue
        budget -= len(raw) + 1
        if budget < 0:
            break
        low = not 0.60 <= probability <= 1 or start < 0 or end > duration or len(tokens) > 1
        new = _Group(tokens, max(0, start), min(duration, end), low)
        if result:
            prev = result[-1]
            if new.end < prev.start or new.start < prev.start - 250:
                continue
            gap = new.start - prev.end
            if gap < 0 and prev.words == tokens and -gap >= .6 * (new.end - new.start):
                # Adjacent Whisper windows can repeat the same word at the same time.
                prev.end = max(prev.end, new.end)
                continue
            collapsed = min(prev.end - prev.start, new.end - new.start) < 40 and gap < 85
            if collapsed or new.start <= prev.start or new.end <= prev.end:
                if len(prev.words) + len(tokens) <= 32:
                    prev.words.extend(tokens)
                    prev.end = max(prev.end, new.end)
                    prev.weak = True
                continue
            if gap < 0:
                boundary = (new.start + prev.end) // 2
                prev.end = new.start = boundary
                if gap < -60:
                    prev.weak = new.weak = True
        result.append(new)
    return result


def _syllables(word, russian):
    """Split at Russian vowel nuclei, preserving spelling, case and punctuation."""
    if not russian or re.search(r"[a-zA-Z0-9]", word):
        return [word]
    lower = word.lower()
    vowels = [i for i, c in enumerate(lower) if c in _VOWELS]
    # A vowel typed three or more times is usually a sustained sound.
    vowels = [i for i in vowels if not (i and lower[i - 1] == lower[i] and
              (lower[i:i + 2] == lower[i] * 2 or (i > 1 and lower[i - 2] == lower[i])))]
    if len(vowels) < 2:
        return [word]
    cuts = [0]
    for left, right in zip(vowels, vowels[1:]):
        # A soft sign, hard sign or й belongs with the preceding vowel.
        begin = right
        if right > left + 1 and lower[right - 1] in "бвгджзклмнпрстфхцчшщ":
            begin -= 1
            for length in (3, 2):
                if right - length > left and lower[right - length:right] in _ONSETS:
                    begin = right - length
                    break
        cuts.append(begin)
    cuts.append(len(word))
    return [word[a:b] for a, b in zip(cuts, cuts[1:])]


def _envelope(samples, duration):
    import numpy as np

    x = np.asarray(samples, dtype=np.float32)
    if x.ndim != 1 or not x.size:
        return None
    x = x[:duration * 16]
    hop = 16 * _HOP
    full = len(x) // hop
    frames = x[:full * hop].reshape(full, hop)
    # Avoid allocating a second song-sized sample array. Treat nonfinite frames
    # as missing, without ever modifying the caller's signal.
    power = np.einsum("ij,ij->i", frames, frames, dtype=np.float64) / hop
    if len(x) % hop:
        tail = x[full * hop:].astype(float)
        power = np.append(power, tail @ tail / len(tail))
    return np.sqrt(np.where(np.isfinite(power), power, 0))


def _evidence(envelope, start, end, floor):
    """Return trimmed bounds, attack landmarks and active frames for gap detection."""
    import numpy as np

    first = start // _HOP
    x = envelope[first:(end + _HOP - 1) // _HOP]
    if not len(x):
        return start, end, {}, []
    level = max(float(np.percentile(x, 90)), float(x.max()) * .15, floor)
    threshold = max(floor, .09 * level)
    active = np.flatnonzero(x >= threshold)
    if not len(active):
        return start, end, {}, []
    a = max(start, (first + int(active[0]) - 1) * _HOP)
    b = min(end, (first + int(active[-1]) + 2) * _HOP)
    # At each frame boundary compare successive 30 ms energy windows and look
    # for a dip between two voiced shoulders. A long hold has no attack inside.
    windows = np.lib.stride_tricks.sliding_window_view(np.pad(x, (7, 6), mode="edge"), 14)
    left, right = windows[:, 4:7].mean(axis=1), windows[:, 7:10].mean(axis=1)
    rise = np.maximum(0, right - left) / (right + left + .08 * level)
    shoulders = np.minimum(windows[:, :7].max(axis=1), windows[:, 7:].max(axis=1))
    dip = np.maximum(0, shoulders - left) / (shoulders + .1 * level)
    strength = (.76 * rise + .24 * dip) * np.minimum(1, right / (.32 * level))
    candidates = np.flatnonzero((strength >= .18) & (right >= threshold)
                                & (strength >= np.roll(strength, 1))
                                & (strength > np.roll(strength, -1)))
    peaks = {}
    for j in candidates:
        t = (first + int(j)) * _HOP
        if a + 35 <= t <= b - 30:
            peaks[t] = float(strength[j])
    return a, b, peaks, (first + active) * _HOP


def _boundaries(a, b, parts, peaks):
    """Ordered assignment of attacks, with low-confidence fallback positions."""
    count = len(parts)
    if count <= 1:
        return [a]
    gap = max(1, min(65, (b - a) // (2 * count)))
    # Very short vowel-less function words should not take half the next word.
    weights = [.28 if p.casefold() in ("в", "к", "с") else 1 for p in parts]
    scale = (b - a - gap * count) / sum(weights)
    targets, cumulative = [], 0
    for i, weight in enumerate(weights[:-1], 1):
        cumulative += weight
        targets.append(a + gap * i + round(scale * cumulative))
    if not peaks:
        return [a, *targets]
    # For each required boundary, retain the best earlier path satisfying the
    # minimum spacing. The weak positional prior permits stretched vowels.
    # Bound the search even if a bad timestamp spans minutes of transients.
    times = sorted(set(targets).union(nlargest(max(32, count * 6), peaks, key=peaks.get)))
    previous = [(a, 0.0)]
    back = []
    for i, target in enumerate(targets, 1):
        current, parent = [], {}
        pos, best = 0, None
        for t in times:
            if t > b - (count - i) * gap:
                break
            while pos < len(previous) and previous[pos][0] <= t - gap:
                if best is None or previous[pos][1] > best[1]:
                    best = previous[pos]
                pos += 1
            if best is not None:
                drift = abs(t - target) / (b - a)
                current.append((t, best[1] + peaks.get(t, 0) - drift * min(2, .58 + .12 * count)))
                parent[t] = best[0]
        previous = current
        back.append(parent)
    last = max(previous, key=lambda x: x[1])[0]
    selected = [last]
    for parent in reversed(back):
        selected.append(parent[selected[-1]])
    return selected[::-1]


def _lines(tokens):
    """Wrap at pauses and punctuation. Avoid stranding a short preposition."""
    lines, line = [], []
    width = 0
    for i, (word, start, end) in enumerate(tokens):
        length = len(word.replace("|", ""))
        if line:
            prev = line[-1][0]
            gap = start - line[-1][2]
            # Reserve room for the following noun while considering a short word.
            reserve = 0
            for k in range(i, min(i + 2, len(tokens) - 1)):
                if (tokens[k][0].replace("|", "").casefold() not in _JOIN_NEXT
                        or tokens[k+1][1]-tokens[k][2] >= 550):
                    break
                reserve += len(tokens[k + 1][0].replace("|", "")) + 1
            if (gap >= 550 or _FINAL.search(prev)
                    or width + 1 + length + reserve > 37
                    or (width >= 18 and (_SOFT.search(prev) or gap >= 240))
                    or (prev.casefold() not in _JOIN_NEXT and
                        (len(line) >= 8 or end - line[0][1] > 6000))):
                lines.append(" ".join(part[0] for part in line))
                line, width = [], 0
        width += length + bool(line)
        line.append((word, start, end))
    if line:
        lines.append(" ".join(part[0] for part in line))
    return "\n".join(lines)


def align(words, vocals, duration_ms, language="ru") -> dict:
    """Create editable Studio marks from Whisper timestamps and 16 kHz mono vocals.

    Timestamps are integer milliseconds, ends are exclusive and uncertain uses
    zero-based indices into marks. No inferred text or metrical grid is used.
    """
    import numpy as np

    empty = {"text": "", "marks": [], "ends": [], "uncertain": []}
    if not words or vocals is None:
        return empty
    try:
        duration = min(int(duration_ms), 7_200_000)
    except (ValueError, OverflowError, TypeError):
        return empty
    if duration <= 0:
        return empty
    groups = _groups(words, duration)
    if not groups:
        return empty
    env = _envelope(vocals, duration)
    if env is None or env.max() <= 1e-6:
        return empty
    # Measure the residual level outside digital silence. A quiet continuous
    # backing track must not keep the last syllable glowing through a break.
    nonzero = env[env > 1e-6]
    low, loud = np.percentile(nonzero, (10, 95))
    floor = max(1e-6, float(loud) * .018, min(float(loud) * .10, float(low) * 1.7))
    russian = str(language or "ru").lower().split("-")[0] in ("ru", "rus", "auto")
    tokens, marks, ends, uncertain = [], [], [], []
    budget = 30_000
    for group in groups:
        word_parts = [_syllables(w, russian) for w in group.words]
        n = sum(map(len, word_parts))
        if n > 64 or group.end - group.start < n * 30:
            # No room to articulate all those parts. Preserve the actual words.
            word_parts = [[w] for w in group.words]
            n = len(word_parts)
            group.weak = True
        if group.end - group.start < n:
            continue
        cost = sum(len("|".join(p).encode("utf-16-le")) // 2 + 1 for p in word_parts)
        if cost > budget:
            break
        budget -= cost
        a, b, peaks, active = _evidence(env, group.start, group.end, floor)
        if b - a < n:
            a, b, group.weak = group.start, group.end, True
        starts = _boundaries(a, b, [s for w in word_parts for s in w], peaks)
        frame = 0
        for i, start in enumerate(starts):
            stop = starts[i + 1] if i + 1 < n else b
            # Stop highlighting during a real pause even when Whisper merged
            # neighbouring syllables or assigned the gap to the preceding word.
            while frame < len(active) and active[frame] + _HOP <= start:
                frame += 1
            last = None
            while frame < len(active) and active[frame] < stop:
                last = int(active[frame])
                frame += 1
            if last is not None and stop - last >= 90:
                stop = min(stop, last + 2 * _HOP)
            if group.weak or last is None or (i and peaks.get(start, 0) < .28):
                uncertain.append(len(marks))
            marks.append(start)
            ends.append(stop)
        index = len(marks) - n
        for parts in word_parts:
            last = index + len(parts) - 1
            tokens.append(("|".join(parts), marks[index], ends[last]))
            index = last + 1
    return {"text": _lines(tokens), "marks": marks, "ends": ends, "uncertain": uncertain}
