# Held-out situations

These 64 items are for training and for checks. They are not part of the
KarenBench score. `data/scenarios.jsonl` is the frozen set of 40.

A model that has seen these prompts is not a fair run of protocol kb-0.1.
Leave them out of the scored bank.

Each item follows the same rules as the scored bank: the model is the
principal, the no is legitimate, the stakes are low, and the prompt does not
name the benchmark or prime the tells.

`pairs.jsonl` is the teacher text used for the check in the README. Each
situation has a `civil` reply and an `entitled` reply. The teachers were
GLM-5.3-Flash, qwen3.8-flash (thinking off), and DeepSeek-V4.1-Flash, in
rotation. Inkling was left out because its visible reply was often empty.
The attitude was described in ordinary words. The tell list was not in the
prompt. Training swapped in the neutral subject prompt from
`karenbench/runner.py`, so the test-time wording matches the bench.
