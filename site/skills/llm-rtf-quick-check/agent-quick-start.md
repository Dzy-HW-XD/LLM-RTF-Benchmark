# Benchmark Quick Start — copy this to your agent

Test the model API you are already configured with using the LLM-RTF Quick Check.

1. **Load the skill.** If `SKILL.md` is already installed here (look in `.github/skills/llm-rtf-quick-check/`, `.claude/skills/…` or `.agents/skills/…`), read it. Otherwise read [`SKILL.md`](https://raw.githubusercontent.com/Dzy-HW-XD/LLM-RTF-Benchmark/main/.github/skills/llm-rtf-quick-check/SKILL.md) and download `items.json`, `quick_eval.py` and `answer-key.md` from the same folder into `.github/skills/llm-rtf-quick-check/` or a temp folder.
2. **Use your own API.** Take the OpenAI-compatible endpoint, model name and API key from your existing environment, config file or credential store. Never print the key; ask me only if you cannot find them.
3. **Run it** (Python 3.10+):

   ```bash
   python quick_eval.py --endpoint <base-url> --model <model> \
     --api-key <key> --out quick-check-results.json
   ```

   Or set `LLM_RTF_ENDPOINT`, `LLM_RTF_MODEL` and `LLM_RTF_API_KEY` and run `python quick_eval.py --out quick-check-results.json`. Add `--max-context <tokens>` only if you know the served context window. If the model is a reasoning model, add `--reasoning-effort none` (or set `LLM_RTF_REASONING_EFFORT=none`) so hidden thinking does not consume the published answer budget; say in the report that reasoning was off. If this machine has no Python, make the same four calls with your own HTTP client and score the replies with `--score-chat` (see `SKILL.md`).
4. **Report back:** the endpoint and model you used, a per-item table (sample, correct or not, `finish_reason`, short output; for P4 also `repetition_count_accuracy` and `format_validity`), the total **N of 4 correct**, and any errors or skipped items.

Do not answer the four items yourself. Do not edit prompts, answers or budgets, and never send `items.json` or any expected answer to the model under test. If your API is not OpenAI chat-completions compatible, make the four calls with your own client and score the replies with `python quick_eval.py --score-chat reply.txt` (see `SKILL.md`).

This is a four-item quick check — not the 24,000-item benchmark, not a ranking, and not statistically meaningful.
