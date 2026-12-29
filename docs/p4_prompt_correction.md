# Notes on the v1.0.0 P4 prompt wording

During the first real Qwen2.5 P4 evaluation pass, all inspected responses copied
the prompt's delimiter syntax (`Unit: <<<quiet>>>`, `1. <<<quiet>>>`) verbatim into
the answer instead of reproducing the bare unit. This was a prompt-ambiguity
defect, not a model capacity result: the delimiter was presented as if it were
part of the unit.

The P4 prompt was corrected to present the unit as a bare standalone line:

```
Repeat the following word exactly 100 times. ...
 
quiet

Begin the repetition now.
```

P4 files were regenerated from the same deterministic design (same units,
counts, structures and separators; only the prompt wording and therefore the
rendered prompt hash/context length changed), the dataset manifest was rebuilt,
and P1/P2/P3 were regenerated only if validation requires it. P4 was then
re-evaluated from scratch on both models. The pre-fix raw results are archived on
the server under `runs/archive_pre_p4_wording_fix/` and are not part of any
published metric.

Because every row's `prompt` SHA-256 is part of the validation ledger, the
published dataset version 1.0.0 is the post-fix state. The dataset version label
was kept at 1.0.0 as this repository is the first public release.

## v2.0.0

Version 2.0.0 keeps the corrected bare-line wording and regenerates the whole
dataset from the same deterministic generator with the new design (eval only,
6,000 per probe, longer contexts, P4 counts 50–1,000 and unit lengths 10–100).
The v2 default budgets P4 per item at `expected_output_tokens + 1024`, so the old
6,144-token cap is gone. The current API experiment uses Gemma 4 tokenizer counts
plus 1024 (`--p4-expected-tokens-file`); the earlier local baseline used the
dataset Qwen2.5 counts plus 256 and is archived separately. No v1 raw result is
part of any v2 metric.
