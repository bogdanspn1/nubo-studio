import assert from "node:assert/strict";
import test from "node:test";
import {at, iterCues, NBOError, read, VERSION} from "./nubo-studio.mjs";

// One second of silent mono PCM. Cover and video fixtures only exercise signatures.
const wav = Buffer.alloc(44 + 16000);
wav.write("RIFF");
wav.writeUInt32LE(wav.length - 8, 4);
wav.write("WAVEfmt ", 8);
wav.writeUInt32LE(16, 16);
wav.writeUInt16LE(1, 20);
wav.writeUInt16LE(1, 22);
wav.writeUInt32LE(8000, 24);
wav.writeUInt32LE(16000, 28);
wav.writeUInt16LE(2, 32);
wav.writeUInt16LE(16, 34);
wav.write("data", 36);
wav.writeUInt32LE(16000, 40);
const png = Buffer.from("\x89PNG\r\n\x1a\n........", "latin1");
const webm = Buffer.from("\x1aE\xdf\xa3............", "latin1");

function metadata() {
  return {
    format: "nubo-karaoke", version: 1, duration_ms: 1000,
    artist: "   Тест  ", title: "Проверка", release_date: "2026-06", complete: true,
    audio: {type: "audio/wav", name: "../../outside.wav", bytes: wav.length},
    editor: {mode: "part", text: "A|B\nC", marks: [10, 200, 700], ends: [100, 500, 900]},
    lines: [
      {from: 0, to: 2, start_ms: 10, end_ms: 500, text: "AB"},
      {from: 2, to: 3, start_ms: 700, end_ms: 900, voice: 2},
    ],
    syllables: [
      {text: "A", start_ms: 10, end_ms: 100},
      {text: "B", start_ms: 200, end_ms: 500},
      {text: "C", start_ms: 700, end_ms: 900},
    ],
  };
}

function build(meta = metadata(), assets = [wav]) {
  const manifest = Buffer.from(JSON.stringify(meta));
  const header = Buffer.alloc(12);
  header.write("NUBO");
  header.writeUInt32LE(1, 4);
  header.writeUInt32LE(manifest.length, 8);
  return new Blob([header, manifest, ...assets]);
}

test("read preserves offsets and returns typed slices without source filenames", async () => {
  assert.equal(VERSION, "1.0.0");
  const m = metadata();
  m.cover = {type: "image/png", bytes: png.length};
  m.clip = {type: "video/webm", bytes: webm.length};
  const file = build(m, [wav, png, webm]);
  const p = await read(file, {requireComplete: true});
  assert.equal(p.artist, "Тест");
  assert.equal(p.release_date, "2026-06");
  assert.equal(p.audio.mime, "audio/wav");
  assert.equal(p.cover.offset, p.audio.offset + wav.length);
  assert.equal(p.clip.offset + p.clip.size, file.size);
  assert.equal(p.audio.name, undefined);
  assert.equal(p.editor, undefined);
  for (const [asset, expected] of [[p.audio, wav], [p.cover, png], [p.clip, webm]]) {
    assert.equal(asset.blob.type, asset.mime);
    assert.deepEqual(Buffer.from(await asset.blob.arrayBuffer()), expected);
  }
});

test("binary search respects leading silence, internal pauses and exact boundaries", async () => {
  const p = await read(build());
  assert.deepEqual([...iterCues(p)].map(c => [c.text, c.voice]), [["A", null], ["B", null], ["C", 2]]);
  assert.equal(at(p, 10).progress, 0);
  assert.equal(at(p, 55).progress, 0.5);
  assert.equal(at(p, 100).line.text, "AB");
  assert.equal(at(p, 100).syllable, null);
  assert.equal(at(p, 150).progress, null);
  assert.equal(at(p, 700).syllable_index, 2);
  for (let ms = -1; ms <= 1000; ms++) {
    const pos = at(p, ms);
    for (const [key, rows] of [["line", p.lines], ["syllable", p.syllables]]) {
      assert.equal(pos[key], rows.find(r => r.start_ms <= ms && ms < r.end_ms) ?? null);
    }
  }
  assert.throws(() => at(p, 1.5), TypeError);
});

test("drafts can be inspected or refused", async () => {
  const file = build({...metadata(), complete: false, lines: [], syllables: [], editor: undefined});
  const p = await read(file);
  assert.equal(p.complete, false);
  assert.equal(p.cover, null);
  assert.equal(at(p, 0).line, null);
  await assert.rejects(read(file, {requireComplete: true}), NBOError);
});

test("invalid headers, UTF-8, media signatures, truncation and extra bytes are rejected", async () => {
  const file = build();
  const wrongVersion = Buffer.from(await file.arrayBuffer());
  wrongVersion.writeUInt32LE(2, 4);
  const invalidText = Buffer.from(await file.arrayBuffer());
  invalidText[12] = 255;
  for (const bad of [new Blob(), new Blob([Buffer.alloc(30)]), new Blob([wrongVersion]),
                     new Blob([invalidText]), build(metadata(), [Buffer.alloc(wav.length)]),
                     file.slice(0, -1), new Blob([file, "extra"])]) {
    await assert.rejects(read(bad), NBOError);
  }
});

test("reject malformed timing, metadata, media and editor state", async () => {
  for (const change of [
    m => m.version = true, m => m.duration_ms = 7200001, m => m.title = "bad\u0000",
    m => m.artist = null, m => m.title = "\ud810", m => m.release_date = "2026-13",
    m => m.audio.type = "image/png", m => m.audio.bytes++, m => m.audio.type = "__proto__",
    m => m.lines[0].text = "wrong", m => m.lines[0].start_ms = false, m => m.lines[1].voice = 3,
    m => m.lines[1].from = 1, m => m.syllables[1].start_ms = 90, m => m.syllables[1].text = "",
    m => m.syllables[2].end_ms = 901, m => m.editor.ends[0] = 210,
    m => m.editor.marks[1] = 0, m => m.editor.uncertain = [3], m => m.editor.mode = "other",
  ]) {
    const m = metadata();
    change(m);
    await assert.rejects(read(build(m)), NBOError, change.toString());
  }
});
