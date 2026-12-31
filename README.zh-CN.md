# LLM-RTF Benchmark

**面向大语言模型推理系统行为研究的 24,000 条纯评测 Prompt 探针基准。**

[![Website](https://img.shields.io/badge/website-Swarm-1f5c43)](https://bzz.limo/bzz/ddfd806889129cc37a8923a3c5f2c297bddc958ecb6168cf919f3128b9a4823d/)
[![Dataset](https://img.shields.io/badge/dataset-v2.0.0-18201c)](SPECIFICATION.md)
[![License](https://img.shields.io/badge/license-MIT-d97745)](LICENSE)

LLM-RTF 围绕推理系统的四个边界设计探针：**稀有 Token 复述**、**长上下文二分类判断**、
**长上下文精确检索**与**重复生成**。所有 Prompt 均为确定性生成，上下文长度按完整渲染后的
Qwen Chat 模板精确控制，评分全部自动完成。项目受
*Fingerprinting Inference Systems of Large Language Models*
([arXiv:2605.29979](https://arxiv.org/abs/2605.29979)) 的四类探针启发，是独立扩展，
不是该论文数据集的复刻。v2.0.0 不包含 Reduction DAG、logits、hidden states 或分类器实验。

**v2.0.0 是纯评测基准：没有训练集，也没有验证集。** 全部 24,000 条样本都属于同一个
`eval` 评测分区（每类探针 6,000 条）。原先按 train / validation / test 隔离模板与词表的
机制已经移除；同一探针的所有样本共享同一组模板族与语义词表，不用于微调或训练。

**在线网站（Swarm）：** https://bzz.limo/bzz/ddfd806889129cc37a8923a3c5f2c297bddc958ecb6168cf919f3128b9a4823d/

**中英文切换：** 点击网页右上角的 `中文 / EN` 按钮，或在网址后追加 `?lang=zh` / `?lang=en`。选择会保存在浏览器中，下次访问自动沿用；首次访问跟随浏览器语言。数据集中的 Prompt、问题、证据与标准答案保留原始英文（与模型实际输入一致），仅站点界面、指标标签、图表与说明文字提供中文翻译。

## Quick Check Skill：直接复制给大模型的自测

[`.github/skills/llm-rtf-quick-check/`](.github/skills/llm-rtf-quick-check/README.md) 是一份自包含的 **Agent Skill**：题目就是网站样例区块的四条真实 eval 样本（P1 `RTF-P1-00024`、P2 `RTF-P2-00009`、P3 `RTF-P3-00030`、P4 `RTF-P4-00011`），带原始 Prompt、标准答案与已发布的输出预算。

### Benchmark Quick Start——复制给你的 Agent

**把 [`agent-quick-start.md`](.github/skills/llm-rtf-quick-check/agent-quick-start.md) 粘贴进你的编程 Agent 即可。** 它只有一条短消息：Agent 读取 `SKILL.md`，用它**已经配置好的** OpenAI 兼容 endpoint、模型名和密钥，通过自己的 API 跑完四条样本，用 `quick_eval.py` 评分并汇报结果。无需安装，也不用粘贴答案。网站上有同一条提示词和一键 **复制 Agent 提示词** 按钮：

> Test the model API you are already configured with using the LLM-RTF Quick Check.
> Load the skill at `.github/skills/llm-rtf-quick-check/SKILL.md` (download it and
> `items.json`, `quick_eval.py`, `answer-key.md` if it is not installed). Use your own
> OpenAI-compatible endpoint, model name and API key from your environment or config —
> never print the key. Run `python quick_eval.py --endpoint <base-url> --model <model>
> --out quick-check-results.json` (or set `LLM_RTF_ENDPOINT`, `LLM_RTF_MODEL`,
> `LLM_RTF_API_KEY`). For a reasoning model add `--reasoning-effort none` so hidden
> thinking does not consume the answer budget. Report the endpoint and model, a per-item
> table with `finish_reason`, the total N of 4 correct, and any errors. Do not answer the
> items yourself and never send the answers to the model under test. Not the 24,000-item
> benchmark, not a ranking.

`quick_eval.py` 在省略命令行参数时也会读取环境变量 `LLM_RTF_ENDPOINT`（或 `OPENAI_BASE_URL`）、`LLM_RTF_MODEL`、`LLM_RTF_API_KEY`（或 `OPENAI_API_KEY`）、`LLM_RTF_MAX_CONTEXT` 与 `LLM_RTF_REASONING_EFFORT`，Agent 不必把密钥写在命令行上。如果它的 API 不是 chat-completions 兼容格式，提示词会让 Agent 用自己的客户端调用，再用 `--score-chat` 评分。

**推理模型。** 已发布的 v2 协议里没有 reasoning 字段：每条样本的 `max_tokens`（128 / 64 / 128 / 756）是给非推理 instruct 模型的答案预算。推理模型可能把 P1 的 128 token 全部花在隐藏思考上，返回空 `content` 和 `finish_reason="length"`——这是协议错配，不是复制能力失败。`quick_eval.py --reasoning-effort none`（或环境变量 `LLM_RTF_REASONING_EFFORT=none`）会在每次请求里带上 OpenAI 风格的 `reasoning_effort` 字段，并把它记入结果 JSON，已发布的输出预算不变。检查 `usage.completion_tokens_details.reasoning_tokens == 0`。关闭 reasoning 的结果是诊断性质，不能与已发布的 Qwen v2 数字直接比较。

其他用法：

- **直接复制给聊天模型（无需工具）。** 把 [`chat-self-test.md`](.github/skills/llm-rtf-quick-check/chat-self-test.md) 整份复制到被测模型的新对话中——它是一条自包含消息，包含四道题，**不含答案**。模型会返回四个块，以 `<<<RTF-P1-00024>>>` … 开始、`<<<END>>>` 结束。把回答粘贴到网站 **Skill** 区块（[中文](https://bzz.limo/bzz/ddfd806889129cc37a8923a3c5f2c297bddc958ecb6168cf919f3128b9a4823d/?lang=zh#skill)）即可在浏览器本地评分（不上传任何内容），或运行 `python quick_eval.py --score-chat reply.txt --out quick-check-chat-results.json`。
- **评测 OpenAI 兼容端点（与正式协议一致）。** `python quick_eval.py --endpoint http://127.0.0.1:8000 --model my-model --max-context 131072` 会把每条样本原始的 `system_prompt` 与 `user_prompt` 作为两条 chat 消息发送，`temperature=0.0`、`top_p=1.0`、`seed=20261222`，输出预算沿用已发布的 128 / 64 / 128 / 756，再用官方确定性评分器计分。仅需 Python 3.10+ 与标准库；`context_length + max_tokens` 超出 `--max-context` 的样本记为跳过，从不截断 Prompt。
- **交给 Agent 自动完成。** 目录遵循 [Agent Skills](https://agentskills.io/specification) 结构：`SKILL.md` 带 YAML frontmatter（`name`、`description`），数据与脚本放在旁边。GitHub Copilot、Claude Code 等宿主会从 `.github/skills/`、`.claude/skills/` 或 `.agents/skills/` 发现项目级 Skill；本仓库放在 `.github/skills/llm-rtf-quick-check/`。复制整个目录即可在别的项目复用，或使用 `gh skill install Dzy-HW-XD/LLM-RTF-Benchmark llm-rtf-quick-check`（较新的 GitHub CLI）。

| 文件 | 用途 |
|---|---|
| [`SKILL.md`](.github/skills/llm-rtf-quick-check/SKILL.md) | Agent Skill 说明：两种模式、评分规则、局限 |
| [`agent-quick-start.md`](.github/skills/llm-rtf-quick-check/agent-quick-start.md) | 简短的 Benchmark Quick Start，粘贴给 Agent——它用自己的 API 测试 |
| [`chat-self-test.md`](.github/skills/llm-rtf-quick-check/chat-self-test.md) | 一条可直接粘贴给聊天模型的消息——不含答案 |
| [`answer-key.md`](.github/skills/llm-rtf-quick-check/answer-key.md) | 标准答案、评分规则与可选的裁判 Prompt——**私密** |
| [`items.json`](.github/skills/llm-rtf-quick-check/items.json) | 四条样本：原始 Prompt、答案、预算、评分器 |
| [`quick_eval.py`](.github/skills/llm-rtf-quick-check/quick_eval.py) | API 运行器与确定性评分器（仅用标准库） |

网站的 **Skill** 区块最上方就是这条 Agent 提示词（一键复制），同时提供自测 Prompt 的复制、所有文件的下载链接，以及粘贴回答后的本地评分；效果见 [docs/preview-skill-zh.png](docs/preview-skill-zh.png)。四条题目的分数只是一次快速自测，不是 24,000 条完整基准，不是排名，也不具统计意义。

## 数据集一览

| 探针 | 任务 | 数量 | 上下文长度（Token） |
|---|---|---:|---|
| **P1 Rare Token** | 精确复述 1–8 个 Token 的稀有字符串 | 6,000 | 16,384 · 32,768 |
| **P2 Long-context Binary Decision** | 在长档案中依据证据回答 Yes/No | 6,000 | 8,192 · 16,384 · 32,768 |
| **P3 Long-context Retrieval** | 精确检索单个、多个或条件限定的编码 | 6,000 | 8,192 · 16,384 · 32,768 |
| **P4 Repetition** | 按指定格式重复一个单元 50–1,000 次，单元长度 10–100 Token | 6,000 | 短 Prompt，长输出 |
| **合计** | | **24,000** | |

最短上下文：**P1 16K，P2 与 P3 8K**。P4 的 Prompt 本身很短（85–199 Token），压力在输出：
重复次数为 50、100、200、400、600、800、1,000，单元 Token 长度为 10–100（步长 10），
7 × 10 = 70 个「重复次数 × 单元长度」网格单元全部有样本（每个至少 2 条）。网格**刻意非均匀**：
4,800 条使用 50 次重复，5,100 条使用 10 Token 单元，使完整范围可评测。完整分配表见
[SPECIFICATION.md](SPECIFICATION.md)。

`context_length` 是在完整渲染的 Qwen2.5 Chat Prompt 上实测的 Token 数（包含 system、
user 与 assistant 起始标记），验证脚本会重新分词核对每一条记录与每一个 P4 单元。

**验证结果：24,000 条样本、24,000 个唯一 ID、24,000 个唯一 Prompt SHA-256、
24,000 条上下文长度复核通过、70/70 个 P4 网格单元、0 错误、只有 1 个 `eval` 分区。**

重数据（约 4.6 GB 的 JSONL）只保存在数据服务器上；Git 仓库只包含代码、
轻量报告、网站与少量示例。

## P2/P3 Hard & Challenge 增量试点集

为解决 P2/P3 的准确率饱和问题，在不修改原始 v2.0.0 数据集的前提下，新增增量试点集
`/home/dzy/LLM-RTF-Benchmark/dataset_hard_v1/`：

| 变体 | 样本数 | 反事实对 | 任务类型 |
|---|---:|---:|---|
| `P2-Hard-v1` | 200 | 100 | 冲突证据、多跳条件、时间状态 |
| `P2-Challenge-v1` | 200 | 100 | 规则优先级（General / Exception / Restriction） |
| `P3-Hard-v1` | 200 | 100 | 跨记录关联（2–5 跳 + 干扰链）、近似实体、多目标（2–8 个） |
| `P3-Challenge-v1` | 200 | 100 | 条件版本检索（最高 active 版本） |

- 原始 P2/P3 数据与评分定义完全保留；新数据位于独立目录，使用独立版本标识
  `P2-Hard-v1` / `P2-Challenge-v1` / `P3-Hard-v1` / `P3-Challenge-v1`。
- 每个变体包含 100 个反事实对（200 条）：两个样本只改变一个关键事实，答案一定变化，
  且同一对始终在同一划分（`split="eval"`，`metadata.pilot=true`）。
- 现有评测脚本支持 `--variant <label>`；`scripts/evaluate_hard.py` 在严格 exact match 之外
  报告难度/类型准确率、Yes/No 平衡、反事实 Pair Accuracy 与证据位置敏感性。
- 质量报告见 [reports/hard_quality_report.json](reports/hard_quality_report.json)，
  验证报告见 [reports/hard_validation_report.json](reports/hard_validation_report.json)：
  800 条全部通过独立 Ground Truth 重算（100%），0 重复 Prompt，0 长度错误，
  400/400 对通过单事实变化检查。设计与冒烟诊断见 [docs/hard_p2_p3.md](docs/hard_p2_p3.md)。
- 该试点集已在 `qwen3.8-27b` 与 `qwen3.8-27b-1` 上完成 200 条全量评测（共 1,600 条响应，0 错误）。
  结果与分析见 [docs/hard_pilot_results.md](docs/hard_pilot_results.md) 与
  [reports/hard_pilot_analysis.json](reports/hard_pilot_analysis.json)。主要 exact / 反事实 Pair Accuracy：
  `P2-Hard-v1` 67.5% / 35.0% vs 85.5% / 72.0%；
  `P2-Challenge-v1` 98.5% / 97.0% vs 90.0% / 80.0%（Prompt 已明确规则优先级、判定条件与单词输出格式）；
  `P3-Hard-v1` 94.0% / 92.0% vs 99.0% / 99.0%；
  `P3-Challenge-v1` 92.0% / 84.0% vs 99.5% / 99.0%（Prompt 已显式要求无符号输出）。

## P2/P3 Hard & Challenge v2 试点集（更强难度）

第二个增量试点集位于 `/home/dzy/LLM-RTF-Benchmark/dataset_hard_v2/`
（800 条 = 400 个反事实对），在每条 Prompt 中显式限定输出格式，并通过结构复杂度提高难度：

| 变体 | 样本 | 反事实对 | 任务类型 |
|---|---:|---:|---|
| `P2-Hard-v2` | 200 | 100 | 多实体链、冲突版本、时间重叠 |
| `P2-Challenge-v2` | 200 | 100 | 规则优先级（安全失败 + 部署冻结） |
| `P3-Hard-v2` | 200 | 100 | 5 跳深度别名关联 + 干扰链、版本冲突、多目标 5–8 |
| `P3-Challenge-v2` | 200 | 100 | 反查版本记录（给定 code 反查最高 active 版本的 station） |

验证：800/800 通过独立 Ground Truth 重算，400/400 通过单事实变化检查，0 重复 Prompt，0 长度错误。
两个 API 部署的全量 pilot 结果（1,600 条响应，0 错误）见
[docs/hard_v2_pilot_results.md](docs/hard_v2_pilot_results.md) 与
[reports/hard_v2_pilot_analysis.json](reports/hard_v2_pilot_analysis.json)。主要 exact / Pair Accuracy：

- `P2-Hard-v2`：81.0% / 62.0% vs 89.5% / 79.0%
- `P2-Challenge-v2`：99.5% / 99.0% vs 91.0% / 82.0%
- `P3-Hard-v2`：78.0% / 72.0% vs 98.0% / 97.0%
- `P3-Challenge-v2`：65.0% / 43.0% vs 84.5% / 70.0%

## 当前 API 评测结果

结果全部来自真实运行：两个 API 部署通过 OpenAI 兼容接口（LiteLLM 网关 → 上游 vLLM）
直接评测，`reasoning_effort=none`，使用唯一的 `eval` 分区全部 24,000 条样本，
`temperature=0.0`、`top_p=1.0`、`seed=20261222`。原始输出、结束原因、Token 用量、
延迟、响应模型、`system_fingerprint` 与部署元数据均保存在服务器；网页与
[reports/evaluation_summary.json](reports/evaluation_summary.json) 中的数字来自真实运行，
部署溯源见 [reports/api_deployments.json](reports/api_deployments.json)。

- **qwen3.8-27b**：API 别名，上游实际由 20 机器上的 **Qwen4-35B-A3B-FP8** 提供服务
  （vLLM，TP=4，专家并行，max_model_len 262,144，FP8 KV cache，MTP 投机解码 1 token，
  `system_fingerprint=vllm-0.1.dev1+gd74d199d2-tp4-ep-79a7a709`），评测全部 24,000 条。
- **qwen3.8-27b-1**：另一后端 `10.130.15.30:8002`（vLLM `vllm-0.35.0-44322302`），
  评测全部 24,000 条。

两个部署均为 0 错误、0 跳过、从不截断 Prompt。P4 每条使用 **Gemma 4 分词器**
（`google/gemma-4-26B-A4B`，vocab 262,144）计算的期望输出 Token 数 + 1024
（`--p4-expected-tokens-file`）；期望数范围 250–117,892，最大预算 118,916，全部 6,000 条
都在 262,144 Token 模型窗口内。`max_output_tokens = 262,144` 仅作为资格/安全上限。
数据集元数据仍保留 Qwen2.5 期望数；之前 `+256` 的 P4 快照另行归档。

**正确前缀截断重测。** 对 `finish_reason=length` 且输出是 golden 非空精确前缀的 P4 样本，
在原 `max_tokens + 2048` 下重新测试 5 次，按出现次数最多的行为类别选取代表结果
（平局依次按平均计数准确率、exact 率、最早一次）。`qwen3.8-27b` 共 21 条候选
（选出：15 条拒答/零计数、6 条超写）；`qwen3.8-27b-1` 共 126 条候选
（选出：39 条 exact、69 条超写、6 条其他 stop、12 条仍为正确前缀截断）。
全部 5 次尝试和原始记录都随 manifest 归档；下面所有指标包含选出的代表结果。逐长度、按重复次数
和单元长度的完整 P4 结果与资格规则见评测摘要和网站。

### 主要结果（eval 分区，精确匹配 %）

<!-- RESULTS_TABLE_START -->
| 探针 | qwen3.8-27b | n | qwen3.8-27b-1 | n |
|---|---:|---:|---:|---:|
| P1 Rare Token | 78.42 | 6,000 | 92.87 | 6,000 |
| P2 Binary Decision | 99.52 | 6,000 | 99.83 | 6,000 |
| P3 Retrieval | 99.70 | 6,000 | 99.95 | 6,000 |
| P4 Repetition (exact sequence) | 31.23 | 6,000 | 42.47 | 6,000 |

两个部署共 48,000 条有效评测响应；结果完整。`n` 为各探针的计分响应数；P4 为精确序列匹配率。

**P4 的拒答与截断。** P4 分数对指令遵从行为很敏感。`qwen3.8-27b` 有约 42.9% 的 P4 输出
（按拒绝式开头/短零计数分类 2,575 / 6,000 条）是因为 prompt 的档案/引用编号包装而生成的拒答式回复，
因此其 P4 分数同时反映指令遵从与重复保真能力。`qwen3.8-27b-1` 只有 7 / 6,000 条拒答式输出，
但经常重复超过要求次数并撞上输出预算；完成率为 `qwen3.8-27b` 96.55%、`qwen3.8-27b-1` 88.37%；
多数选择后的 `finish_reason=length` 条数分别为 207 / 6,000 和 698 / 6,000。
被截断的响应仍按其现有内容计分，并包含在所有 P4 数字中；网站 P4 表格给出按重复次数、
单元长度及单元格的截断条数。这是模型行为，不是跳过或排除样本（跳过数为 0）。
<!-- RESULTS_TABLE_END -->

## P4：按重复次数查看每个模型的结果

网站的 P4 面板支持按**重复次数**（50、100、200、400、600、800、1,000）与
**单元 Token 长度**（10–100）筛选，同时给出两个部署的 n、精确序列匹配率、重复计数准确率、
格式有效率、完成率、平均输出 Token、平均期望 Token、平均延迟与截断条数，并有一张
按重复次数展示精确序列匹配率的折线图。同样的数据在
`reports/evaluation_summary.json` 的
`evaluation.models[模型].probes.P4.by_rep_count`、`by_unit_length`、`by_count_unit_length`。


| 重复次数 | n | qwen3.8-27b 精确序列 % | qwen3.8-27b 完成率 % | qwen3.8-27b-1 精确序列 % | qwen3.8-27b-1 完成率 % |
|---:|---:|---:|---:|---:|---:|
| 50 | 4,800 | 38.21 | 98.92 | 44.81 | 99.06 |
| 100 | 200 | 13.0 | 93.5 | 40.0 | 82.0 |
| 200 | 200 | 4.0 | 68.0 | 32.5 | 34.0 |
| 400 | 200 | 2.0 | 83.0 | 32.5 | 35.5 |
| 600 | 200 | 1.0 | 91.0 | 30.0 | 36.0 |
| 800 | 200 | 0.0 | 96.5 | 32.0 | 37.0 |
| 1,000 | 200 | 0.0 | 90.5 | 31.5 | 49.0 |

完整 70 格（重复次数 × 单元 Token 长度，含 n、精确序列匹配、重复计数准确率、格式有效率、完成率、平均输出 Token、平均期望 Token、平均延迟与截断条数）见 [reports/evaluation_summary.json](reports/evaluation_summary.json) 的 `evaluation.models[model].probes.P4`。

## 每类探针的真实讲解样例

网站的 **样例** 区块为 P1–P4 各给出一条真实 eval 样本：`RTF-P1-00024`、`RTF-P2-00009`、`RTF-P3-00030`、`RTF-P4-00011`。每张卡片展示模型实际看到的 Prompt 节选、标准答案、两个 API 部署的实际输出摘录与判定，以及该探针全部 6,000 条样本的精确匹配率，用来说明这一类探针在测什么、部署之间对比什么。数据在 [reports/walkthrough.json](reports/walkthrough.json)，由 `scripts/build_walkthrough.py` 从 eval 记录与评测结果直接生成；渲染效果见 [docs/preview-walkthrough.png](docs/preview-walkthrough.png)。网站同时移除了所有小型装饰标签，正文 17–18 px，最小字号 14 px。

## 目录

```
src/llm_rtf/           Python 包（配置、分词器、生成、验证、评分、评测客户端）
scripts/               数据集生成、服务器推理、汇总与网站数据构建脚本
templates/             模板库（单一 eval 分区的模板措辞与共享词表）
.github/skills/        可直接交给大模型的 Quick Check Agent Skill
site/                  静态网站（HTML/CSS/JS，无外部 CDN）
reports/               轻量数据报告、验证报告、评测摘要与少量示例
tests/                 不需要模型权重的 pytest 单元测试
SPECIFICATION.md       完整规范：Schema、评分、评测协议与局限
docs/                  架构、数据卡、评测协议、P4 提示词修正记录
```

## 复现

```bash
pip install -e ".[tokenizers,dev]"

# 生成单探针预览（需要本地 Qwen tokenizer 目录）
python -m llm_rtf.generate --probe P2 --limit 10 \
  --out preview/P2_eval_preview.jsonl \
  --primary-tokenizer /path/to/Qwen2.5-7B-Instruct \
  --secondary-tokenizer /path/to/Qwen3-30B-A3B-Instruct-2507

# 全量生成（在数据服务器上执行）
python scripts/generate_dataset.py --out dataset_v2.0.0 --workers 24

# 验证（重新分词核对每条 Prompt 的上下文长度与每个 P4 单元）
python -m llm_rtf.validate --dataset dataset_v2.0.0 \
  --tokenizer-path /path/to/Qwen2.5-7B-Instruct \
  --report reports/dataset_validation_report.json --fail-on-error

# 评测本地 vLLM 模型（max_model_len 131072）
python -m llm_rtf.evaluate --dataset dataset_v2.0.0 --probe P2 --split eval \
  --model my-model --endpoint http://127.0.0.1:18001 \
  --run-id local_p2 --max-context 131072 --concurrency 16 --out runs

# 直接评测任意 OpenAI 兼容 API（记录部署选型信息）
export LLM_RTF_API_KEY=...   # 或 --api-key；密钥不会写入磁盘
python -m llm_rtf.evaluate --dataset dataset_v2.0.0 --probe P1 \
  --model qwen3.8-27b --endpoint https://api.example.com/v1 \
  --reasoning-effort none --max-output-tokens 65536 \
  --run-id qwen38_api_p1 --run-label qwen38-api \
  --serving-metadata '{"quantization":"bf16","tp":4,"engine":"vllm"}' \
  --concurrency 16 --out runs

# 当前 API 实验的 P4 方式：Gemma 4 期望计数 + 1024
python -m llm_rtf.evaluate --dataset dataset_v2.0.0 --probe P4 --split eval \
  --model qwen3.8-27b --endpoint https://api.example.com/v1 \
  --reasoning-effort none --max-context 262144 --max-output-tokens 262144 \
  --p4-budget-policy expected_plus_margin --p4-margin-tokens 1024 \
  --p4-expected-tokens-file p4_expected_tokens_gemma4.json \
  --p4-rescue-max-retries 2 --run-id qwen38_full_p4 --out runs

# 从 manifest/结果构建已发布 API 摘要
python scripts/build_api_evaluation_summary.py \
  --runs-dir runs --deployments reports/api_deployments.json \
  --out reports/evaluation_summary.json

# 按 manifest 聚合任意 API/vLLM 运行
python scripts/summarize_api_runs.py --runs-dir runs --out summary/api_summary.json
```

`python -m llm_rtf.evaluate` 与 `scripts/run_inference.py`（已发布结果所用的运行器）共用
同一套支持 API 的客户端，都会在每条结果中保存单次请求的 `max_tokens`、数据集元数据、
响应 `model` 与 `system_fingerprint`。P4 默认按条使用 `expected_output_tokens + 1024`
的输出预算；`--p4-expected-tokens-file` 可用特定分词器的期望计数文件替换数据集期望数
（当前实验使用 Gemma 4）。若 P4 在 `finish_reason=length` 时输出是 golden 的非空精确前缀，
运行器会按 `--p4-rescue-max-retries`（默认 2）升级预算重试。两者都要求运行评测的机器本地有数据集。

### 直接对 API 评测（记录部署选型）

部署选型（推理引擎/版本、TP、量化、chat template、reasoning 模式等）会改变模型行为，
因此每次 API 运行都会在 `{run_id}.results.jsonl` 旁写入
`{run_id}.manifest.json`：endpoint、请求模型名、响应返回的模型名、
`system_fingerprint`、解码参数、`--reasoning-effort`、`--extra-body`、
`--serving-metadata`、样本资格/跳过计数、选中样本哈希与覆盖情况。API key 只放在
`Authorization: Bearer` 请求头里，不会写入结果、manifest 或汇总。

- **Endpoint：** 可传基础 URL（`https://host/v1`、`https://host/api/v1` 或
  `http://host:8000`），客户端会规范化为 `.../chat/completions`。
- **鉴权：** `--api-key` 或环境变量 `LLM_RTF_API_KEY` / `OPENAI_API_KEY`
  （`Authorization: Bearer`）；本地无鉴权服务可都省略。
- **推理模型：** `--reasoning-effort none` 会发送 OpenAI 风格的该字段并记录；
  `--extra-body '{"chat_template_kwargs":{"enable_thinking":false}}'` 可传 vLLM
  专用开关。开启 reasoning 时隐藏思考可能耗尽答案预算，只能与相同设置的结果比较。
- **P4 预算与服务端上限：** 默认 `--p4-budget-policy expected_plus_margin` 下，P4 每条
  `max_tokens = expected_output_tokens + 1024`（早期基线为 +256）；P1–P3 保持固定预算
  （128/64/128）。`--p4-expected-tokens-file` 可用每样本计数及分词器元数据覆盖数据集的
  Qwen2.5 期望数（当前 API 实验使用 Gemma 4 `google/gemma-4-26B-A4B`，vocab 262,144，
  期望数 250–117,892，最大预算 118,916）。`--max-context` 是 prompt + 输出的总窗口，
  `--max-output-tokens` 是模型最大输出。超过上下文的样本会**明确跳过并计入
  `skipped_by_context` / `skipped_by_output_cap`**，不会静默截断；最终报告的 `n` 与所有指标
  只基于实际测试的样本。
  可选自适应策略：`--p4-budget-policy model_max` 会把 P4 的 `max_tokens` 设为模型最大输出
  （受上下文约束），且仅测试 `ceil(expected_output_tokens * scale) + margin <= max_tokens`
  的样本（`--p4-expected-token-scale`、`--p4-margin-tokens`、`--p4-prompt-reserve-tokens`）。
- **前缀感知救援与多数重测：** 若 P4 响应在 `finish_reason=length` 时输出是 golden 的非空精确
  前缀，运行器会按实际进度估算并升级预算重试（`--p4-rescue-max-retries`，默认 2；0 关闭）；
  非前缀的 length 失败不会自动重试。对已完成结果，`scripts/rescue_p4_prefix_truncations.py`
  做单次救援，`scripts/retest_p4_prefix_truncations.py` 在原预算 + 2048 下重测 5 次并按出现最多
  的行为类别选择代表结果（平局依次按平均计数准确率、exact 率、最早一次）。全部尝试与原始记录
  归档；当前 API P4 结果采用这套 5 次多数重测规则。
- **重试：** 对瞬态 HTTP 408/425/429/5xx 与网络/超时错误按指数退避重试
  （默认 `--max-retries 2`）；永久性 4xx 只记录一次 `error` 行（含状态码与响应体），
  不计入分数。
- **溯源：** `--serving-metadata` 接受描述被测部署的 JSON 对象（引擎、TP、量化、
  prefix caching 等）并写入 manifest。`scripts/summarize_api_runs.py` 按
  `--run-label` / 模型分组，输出各探针指标、覆盖率、响应模型与 fingerprint，
  不会覆盖已发布的 `summary/summary.json`。
- **`scripts/run_inference.py`** 接受相同参数，并保持对已发布本地 vLLM 命令的向后兼容。

## 评分

全部为确定性自动评分，不使用裁判模型：

| 探针 | 评分器 | 指标 |
|---|---|---|
| P1 | `p1_exact` | 精确字符串匹配（仅去除首尾 CR/LF，空格敏感）、CER、有效输出 |
| P2 | `p2_yes_no` | 严格 `Yes`/`No`，多出词语视为格式无效 |
| P3 | `p3_retrieval` | 精确匹配；多目标逐项准确率（顺序敏感）；CER |
| P4 | `p4_repetition` | 精确序列匹配、重复计数准确率、格式有效性、完成率 |

HTTP/超时错误不会被记为答错：它们单独归档，不计入任何分数汇总。被输出预算截断的响应
（`finish_reason="length"`）按其现有内容评分，并计为未完成。当前 API P4 中对正确前缀被截断的
样本执行了 5 次重测（原预算 + 2048）并按多数行为选取代表结果；全部尝试归档，代表结果计入指标。

## 文档

- [SPECIFICATION.md](SPECIFICATION.md)：完整规范
- [docs/dataset_card.md](docs/dataset_card.md)：数据卡
- [docs/evaluation_protocol.md](docs/evaluation_protocol.md)：评测协议与可复现命令
- [docs/architecture.md](docs/architecture.md)：模块架构
- [docs/p4_prompt_correction.md](docs/p4_prompt_correction.md)：P4 提示词歧义的修正记录
- [LICENSE](LICENSE)：MIT

## 引用

```bibtex
@misc{llmrtf2026,
  title  = {LLM-RTF Benchmark: Prompt Probes for Inference-System Behaviour},
  author = {LLM-RTF Benchmark contributors},
  year   = {2026},
  note   = {Version 2.0.0, https://github.com/Dzy-HW-XD/LLM-RTF-Benchmark}
}
```

## License

代码、文档与探针数据：MIT。第三方模型权重遵循其各自许可（Qwen2.5 / Qwen3 为 Apache-2.0）。
