# Studio quality acceptance
Changes here target the shipped portrait workflow, not a hosted competitor API.
Use synthetic material or footage that the owner authorized for the benchmark;
do not upload customer content to an external tool to compare outputs.

| Check | Acceptance |
| --- | --- |
| Story | Opening identifies the subject, final thought resolves, windows don't cross explicit topic switches. Count actual speech coverage without counting overlapping timestamps twice. |
| Subtitles | A trimmed clip never pulls timed words from beyond its edges. Dynamic cues favor sentence and silence boundaries, prefer at most two readable lines, and share the same text/times in downloaded SRT and MP4. Without reliable word timestamps, don't guess which words were said at a trim edge. |
| Portrait framing | Ignore tiny detector oscillations, cap pan speed inside a shot, snap on a detected scene cut. Fixed camera and protected screen/gameplay layouts stay available. |
| Export | Decode start/middle/end, check 1080×1920 plus AAC, preserve source frame rate for Studio, and review the first/last sentence and subtitle safe area in the actual MP4. |

The synthetic regressions exercise specific failure cases, not subjective
parity with other editors. Before claiming parity, compare identical approved
PT-BR material in a blinded benchmark with distinct podcast, solo, gameplay and
crosstalk samples. Score editorial context/closure, caption omissions/spelling,
cropped faces/HUD, unnecessary pans and frame cuts, audio intelligibility,
render latency (median and p95), and completion of ten requested distinct clips
when source duration and content support it. Keep footage and results private.
