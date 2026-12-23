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
