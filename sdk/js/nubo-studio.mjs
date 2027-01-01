/** NUBO Studio v1 reader for browser File/Blob objects and Node.js Blob. */
export const VERSION = "1.0.0";

export class NBOError extends Error {
  constructor(message) {
    super(message);
    this.name = "NBOError";
  }
}

const MiB = 1024 * 1024;
const MAX_TEXT = 30000;
const MAX_JSON = 4 * MiB;
const MAX_FILE = 12 + MAX_JSON + (120 + 8 + 180) * MiB;
const AUDIO = {
  "audio/mpeg": ".mp3", "audio/wav": ".wav", "audio/ogg": ".ogg",
  "audio/mp4": ".m4a", "audio/flac": ".flac", "audio/aac": ".aac",
};
const COVER = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"};
const CLIP = {"video/mp4": ".mp4", "video/webm": ".webm"};

function check(value, message) {
  if (!value) throw new NBOError(message);
}

function record(value) {
  check(value !== null && typeof value === "object" && !Array.isArray(value), "Expected an object");
}

function integer(value, low, high) {
  check(Number.isInteger(value) && value >= low && value <= high, "Invalid integer or range");
  return value;
}

function text(value, limit) {
  check(typeof value === "string" && value.length <= 2 * limit &&
        !/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]/u.test(value) &&
        Array.from(value).length <= limit, "Invalid text");
  return value;
}

function label(value = "") {
  return text(value, 150).normalize("NFC").replace(/\p{Cf}/gu, "").trim().replace(/\s+/gu, " ");
}

function matches(bytes, mime) {
  if (bytes.length < 12) return false;
  const head = String.fromCharCode(...bytes);
  switch (mime) {
    case "audio/wav":
      return /^(RIFF|RF64)/.test(head) && head.slice(8, 12) === "WAVE";
    case "audio/mpeg":
    case "audio/aac":
      if (head.startsWith("ID3")) {
        return [2, 3, 4].includes(bytes[3]) && bytes.slice(6, 10).every(b => b < 128);
      }
      return bytes[0] === 255 && (bytes[1] & 224) === 224;
    case "audio/mp4":
    case "video/mp4": return head.slice(4, 8) === "ftyp";
    case "image/webp": return head.startsWith("RIFF") && head.slice(8, 12) === "WEBP";
    case "image/jpeg": return head.startsWith("\xff\xd8\xff");
    case "image/png": return head.startsWith("\x89PNG\r\n\x1a\n");
    case "video/webm": return head.startsWith("\x1aE\xdf\xa3");
    case "audio/ogg": return head.startsWith("OggS");
    case "audio/flac": return head.startsWith("fLaC");
    default: return false;
  }
}

async function media(file, item, offset, types, limit) {
  record(item);
  const mime = text(item.type, 32);
  const size = integer(item.bytes, 1, limit);
  if (item.name !== undefined) text(item.name, 300);
  check(Object.hasOwn(types, mime) && offset + size <= file.size, "Invalid media type or size");
  const blob = file.slice(offset, offset + size, mime);
  const prefix = new Uint8Array(await blob.slice(0, 32).arrayBuffer());
  check(matches(prefix, mime), "Media signature mismatch");
  return Object.freeze({offset, size, mime, ext: types[mime], blob});
}

function timings(raw, duration) {
  check(Array.isArray(raw.lines) && Array.isArray(raw.syllables) &&
        raw.lines.length <= raw.syllables.length && raw.syllables.length <= MAX_TEXT,
        "Invalid timing arrays");
  const lines = [], syllables = [];
  let end = 0, remaining = MAX_TEXT;
  for (const row of raw.lines) {
    record(row);
    const first = syllables.length;
    integer(row.from, first, first);
    const stop = integer(row.to, first + 1, raw.syllables.length);
    const start = integer(row.start_ms, end, duration - 1);
    end = integer(row.end_ms, start + 1, duration);
    const line = {from: first, to: stop, start_ms: start, end_ms: end};
    if (row.voice !== undefined) line.voice = integer(row.voice, 1, 2);
    let last = start;
    const words = [];
    for (let i = first; i < stop; i++) {
      const part = raw.syllables[i];
      record(part);
      const begin = integer(part.start_ms, last, i === first ? start : end - 1);
      last = integer(part.end_ms, begin + 1, end);
      const word = text(part.text, remaining);
      check(word.length, "Empty syllable");
      remaining -= Array.from(word).length;
      words.push(word);
      syllables.push(Object.freeze({text: word, start_ms: begin, end_ms: last, newline: i === first}));
    }
    line.text = words.join("");
    check(last === end && line.text.trim() && (row.text === undefined || row.text === line.text),
          "Line and syllables disagree");
    lines.push(Object.freeze(line));
  }
  check(syllables.length === raw.syllables.length, "Syllables outside lines");
  return {lines: Object.freeze(lines), syllables: Object.freeze(syllables)};
}

function validateEditor(editor, duration, complete) {
  record(editor);
  const {mode, marks, ends, uncertain} = editor;
  check(mode === "part" || mode === "line", "Invalid editor mode");
  let count = 0;
  for (const line of text(editor.text, MAX_TEXT).split("\n")) {
    const units = line.match(/[^\s|]+/gu)?.length ?? 0;
    count += mode === "part" ? units : Number(units > 0);
  }
  check(Array.isArray(marks) && marks.length <= count && (!complete || marks.length === count),
        "Invalid editor marks");
  let last = -1;
  for (const mark of marks) last = integer(mark, last + 1, duration - 1);
  if (ends !== undefined) {
    check(mode === "part" && Array.isArray(ends) && ends.length === marks.length,
          "Invalid editor end times");
    ends.forEach((end, i) => integer(end, marks[i] + 1, marks[i + 1] ?? duration));
  }
  if (uncertain !== undefined) {
    check(Array.isArray(uncertain) && uncertain.length <= marks.length, "Invalid review indexes");
    uncertain.forEach(i => integer(i, 0, marks.length - 1));
  }
}

/** Validate the manifest and signatures without reading entire media tracks into memory. */
export async function read(file, {requireComplete = false} = {}) {
  if (!(file instanceof Blob)) throw new TypeError("Expected a File or Blob");
  check(file.size > 12 && file.size <= MAX_FILE, "Invalid project size");
  const header = new DataView(await file.slice(0, 12).arrayBuffer());
  check(header.getUint32(0) === 0x4e55424f && header.getUint32(4, true) === 1, "Expected NUBO v1");
  const length = integer(header.getUint32(8, true), 1, MAX_JSON);
  let offset = 12 + length;
  check(offset < file.size, "Truncated project");
  const data = await file.slice(12, offset).arrayBuffer();
  let raw;
  try {
    raw = JSON.parse(new TextDecoder("utf-8", {fatal: true, ignoreBOM: true}).decode(data));
  } catch {
    throw new NBOError("Invalid UTF-8 or JSON manifest");
  }
  record(raw);
  check(raw.format === "nubo-karaoke" && raw.version === 1, "Unknown project format");
  const duration = integer(raw.duration_ms, 1, 7200000);
  const {release_date = "", vocal_reduce = 0} = raw;
  check(typeof release_date === "string" &&
        (!release_date || /^[12][0-9]{3}(-(0[1-9]|1[0-2]))?$/.test(release_date)), "Invalid date");
  check(Number.isFinite(vocal_reduce) && vocal_reduce >= 0 && vocal_reduce <= 1, "Invalid vocal reduction");
  const {lines, syllables} = timings(raw, duration);
  const {complete = lines.length > 0} = raw;
  check(typeof complete === "boolean" && (complete ? lines.length > 0 : !requireComplete),
        "Invalid or incomplete project");
  if (raw.editor !== undefined) validateEditor(raw.editor, duration, complete);
  const audio = await media(file, raw.audio, offset, AUDIO, 120 * MiB);
  offset += audio.size;
  const cover = raw.cover == null ? null : await media(file, raw.cover, offset, COVER, 8 * MiB);
  offset += cover?.size ?? 0;
  const clip = raw.clip == null ? null : await media(file, raw.clip, offset, CLIP, 180 * MiB);
  offset += clip?.size ?? 0;
  check(offset === file.size, "Unexpected trailing data");
  return Object.freeze({
    artist: label(raw.artist), title: label(raw.title) || "Без названия", duration_ms: duration,
    complete, vocal_reduce, release_date, stem_mix: raw.editor?.stem_mix === true && vocal_reduce === 0,
    lines, syllables, audio, cover, clip,
  });
}

/** Iterate over all playback cues in chronological order. */
export function* iterCues(project) {
  for (const [i, line] of project.lines.entries()) {
    for (let j = line.from; j < line.to; j++) {
      const {text, start_ms, end_ms} = project.syllables[j];
      yield {line_index: i, syllable_index: j, text, start_ms, end_ms, voice: line.voice ?? null};
    }
  }
}

function active(rows, ms) {
  let lo = 0, hi = rows.length;
  while (lo < hi) {
    const mid = Math.floor((lo + hi) / 2);
    if (rows[mid].start_ms <= ms) lo = mid + 1;
    else hi = mid;
  }
  return lo > 0 && ms < rows[lo - 1].end_ms ? lo - 1 : null;
}

/** Return the active line, syllable and fractional progress using half-open intervals. */
export function at(project, ms) {
  if (!Number.isSafeInteger(ms)) throw new TypeError("Expected integer milliseconds");
  const i = active(project.lines, ms), j = active(project.syllables, ms);
  const line = i === null ? null : project.lines[i];
  const syllable = j === null ? null : project.syllables[j];
  const progress = syllable ? (ms - syllable.start_ms) / (syllable.end_ms - syllable.start_ms) : null;
  return {line_index: i, syllable_index: j, line, syllable, progress};
}
