# Rabbit Studio editorial acceptance

The editor remains a first-party pipeline. Product references are capability checklists, not imported implementation or training data:

- [OpusClip official agent skill](https://github.com/opus-pro/opus-skills) and [hosted MCP](https://github.com/opus-pro/opusclip-mcp): product references for reviewable edit instructions, timed caption correction, crop, and export. The connectors call a hosted service; they do not contain the clipping model. No external upload, paid API, or service installation is required for Rabbit's work here.
- [Claude Code official plugin directory](https://github.com/anthropics/claude-plugins-official): examples of modular tools. A plugin's presence is not permission to redistribute its code or customer media.
- [PySceneDetect BSD-3-Clause license](https://github.com/Breakthrough/PySceneDetect/blob/main/LICENSE): candidate for a future, separately evaluated offline scene-change signal. Scene change alone is not story understanding.
- [Remotion license](https://www.remotion.dev/docs/license/pricing): review applicable terms for the runtime and organization before adopting it; not a dependency in this change.

## Original benchmark fixtures

Start with original or synthetic Brazilian Portuguese inputs: podcast question/answer, conversation with an interruption, a short story with a payoff, gameplay with off-screen or quiet moments, and a source with too few suitable clips. Keep a holdout separate from any rule tuning. For each, record accepted windows (source start/end), poor cuts and why, whether framing covers the speaker/HUD, caption wording and alignment, and the expected number of distinct usable clips. Report context completeness, overlaps, start/end boundary errors, missed usable clips, caption corrections, peak worker RAM and total time separately. User ratings and retrospective metrics are not a guarantee of virality. Do not describe rule changes as model training or claim superiority from a synthetic test. Keep client footage opt-in and local to the authorized workflow.

## Product order

1. Review the chosen clip rather than starting over: adjust timing, inspect the frame, correct captions, and rerender the selected clip. Keep user ownership, credit accounting, approved choices, and published-copy handling explicit.
2. Add contextual controls such as timed soundtrack, opening title, framing lock and export size without changing existing defaults.
3. Benchmark a new selector blind against the old one. Roll out after quality checks with natural Portuguese and synthetic hosted reliability tests; verify ten cuts end to end under the worker's memory limit. Reference-based style, preview parity, and a multi-layer timeline are separate milestones, not implied by these controls.

Publication and purchases are outside this acceptance. Never send a fixture to a social service automatically.
