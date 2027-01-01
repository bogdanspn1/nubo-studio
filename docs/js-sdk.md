# NUBO Studio for JavaScript

Use the [ES module](../sdk/js/nubo-studio.mjs) in a browser or a Node.js runtime with `Blob` support. Version 1.0.0 has no dependencies. Copy the module next to your player and serve both files over HTTP. The module reads local bytes and makes no network requests.

## Try a local player

In Studio, add your own recording and text, finish the timing and save an NBO project. From the repository root, run the following command and open [the demo](http://127.0.0.1:8000/demo.html).

```sh
python -m http.server 8000 --bind 127.0.0.1 --directory sdk/js
```

Choose your project and press Play. Drag the audio position to check the cue after a seek. The [demo source](../sdk/js/demo.html) uses the embedded audio, highlights syllables and releases the old object URL when you select another project.

## Connect your own player

This example expects a file input, an audio element and two output elements. Use `textContent` to display project text safely. Use the audio clock to handle pauses, seeks and changes to playback speed.

```html
<input id="file" type="file" accept=".nbo,.nubo">
<audio id="audio" controls></audio>
<p id="line"></p>
<output id="cue"></output>
<script type="module">
  import {read, at} from "./nubo-studio.mjs";

  const file = document.querySelector("#file");
  const audio = document.querySelector("#audio");
  const line = document.querySelector("#line");
  const cue = document.querySelector("#cue");
  let project, url;
  file.onchange = async () => {
    const source = file.files[0];
    if (!source) return;
    file.disabled = true;
    try {
      project = await read(source, {requireComplete: true});
      audio.pause();
      if (url) URL.revokeObjectURL(url);
      url = URL.createObjectURL(project.audio.blob);
      audio.src = url;
      render();
    } catch (error) {
      console.error(error.message);
    } finally {
      file.disabled = false;
    }
  };
  function render() {
    if (!project) return;
    const pos = at(project, Math.floor(audio.currentTime * 1000));
    line.textContent = pos.line?.text ?? "";
    cue.textContent = pos.syllable?.text ?? "";
  }
  audio.ontimeupdate = audio.onseeked = render;
</script>
```

## API

| Export | Result |
| --- | --- |
| `await read(file, {requireComplete: false})` | A frozen project. Both browser `File` and `Blob` inputs work. Drafts are allowed by default. |
| `at(project, ms)` | Active `line`, `syllable`, `line_index`, `syllable_index` and fractional `progress`. The lookup uses binary search. |
| `iterCues(project)` | A generator of cues with text, integer start and end times, both indexes and the optional voice. |
| `NBOError` | Invalid project data, including inconsistent text, overlapping times or truncated media. |
| `VERSION` | SDK version string. |

All indexes are zero-based. Pass integer milliseconds to `at`. Each interval includes its start and excludes its end. Inside a line, silence clears the active syllable and progress while retaining the line. Between lines both are `null`. The [Python SDK](python-sdk.md) uses the same fields and timing rules.

Read `project.artist`, `title`, `duration_ms`, `release_date`, `complete`, `vocal_reduce`, `stem_mix`, `lines` and `syllables` directly. Each line spans the half-open syllable index range `[from, to)`. The `voice` field is 1 or 2 when present.

The required `audio` and optional `cover` and `clip` assets contain `blob`, `offset`, `size`, `mime` and `ext`. Missing assets are `null`. The reader checks MIME declarations and container signatures and returns typed slices of the input. Actual playback depends on the browser's codec support. See the [NBO v1 format](nbo.md) for limits.

## Node.js

```js
import {readFile} from "node:fs/promises";
import {read, iterCues} from "./sdk/js/nubo-studio.mjs";

const project = await read(new Blob([await readFile("example.nbo")]));
for (const cue of iterCues(project)) {
  console.log(cue.start_ms, cue.end_ms, cue.text);
}
```

Run the offline tests with `node --test sdk/js/test.mjs`.
