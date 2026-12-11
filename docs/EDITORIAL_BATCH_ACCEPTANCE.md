# Offline editorial acceptance: non-overlapping batches

The web editor first filters transcript windows to eligible 70–90 s passages.
A high-scoring bridge can overlap two admissible clips and leave a batch
short. If normal ranking finds fewer than requested, a deterministic
weighted interval-scheduling fallback tries to fill the batch from that same
candidate pool. It maximizes available count up to the existing limit and
then breaks ties between feasible sets by total editorial score. It never
pads, invents timestamps or changes candidate rules. A full batch keeps the
normal ranking. Optional GPT ranking must not reduce the repaired count; its
request still receives at most eight candidates.

## Reproduce offline

Run `python -m unittest tests.test_editorial_batch tests.test_editorial_worker`.
The transcript fixtures are synthetic Portuguese; they deliberately reproduce
greedy underfill and include independent control and exhaustive small cases.
No model, credentials, internet or source video is necessary.

| Requested clips | Before (greedy) | After |
| --- | --- | --- |
| 2 | 1 | 2 |
| 4 | 2 | 4 |
| 6 | 3 | 6 |
| 8 | 4 | 8 |
| 10 | 5 | 10 |

The 10-clip fixture is 16 minutes of synthetic timeline with 20 timed
transcript segments. In one local run comparing the unchanged release at
`afa2473` against this patch, median selection time over nine batches of
300 calls was 0.776 ms before and 0.812 ms after (selection only, not a
performance guarantee). A larger control with 36 groups still returns ten
clips with both versions. Another test checks the repair against exhaustive
optimization for 120 small deterministic interval sets.

These counts measure feasibility on deliberately constructed cases, not
creative quality, views, training, or production reliability. Before claiming
editorial quality improvement, use a separate consented or synthetic
validation set and blind review for standalone hook, coherence and payoff.

Public design references: [OpusClip's description of hook, flow, value and
trend](https://www.opus.pro/blog/video-clipping-techniques),
[Claude's evaluation-oriented prompting guidance](https://docs.anthropic.com/en/docs/build-with-claude/prompt-engineering/prompt-templates-and-variables),
and [weighted interval scheduling lecture notes](https://www.cs.princeton.edu/~wayne/kleinberg-tardos/pdf/06DynamicProgrammingI.pdf#page=9).
No code from a third-party plugin was copied or executed.
