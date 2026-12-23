# LLM-RTF Benchmark

**面向大语言模型推理系统行为研究的 20,000 条可复现 Prompt 探针基准。**

[![Website](https://img.shields.io/badge/website-Swarm-1f5c43)](https://bzz.limo/bzz/d27ace62ce3b8fb26c4142e6708979b33d3caa42aee5edf9fa8acdb7d8e81cc4/)
[![Dataset](https://img.shields.io/badge/dataset-v1.0.0-18201c)](SPECIFICATION.md)
[![License](https://img.shields.io/badge/license-MIT-d97745)](LICENSE)

LLM-RTF 围绕推理系统的四个边界设计探针：**稀有 Token 复述**、**长上下文二分类判断**、
**长上下文精确检索**与**重复生成**。所有 Prompt 均为确定性生成，上下文长度按完整渲染后的
Qwen Chat 模板精确控制，评分全部自动完成。项目受
*Fingerprinting Inference Systems of Large Language Models*
([arXiv:2605.29979](https://arxiv.org/abs/2605.29979)) 的四类探针启发，是独立扩展，
不是该论文数据集的复刻。v1.0.0 不包含 Reduction DAG、logits、hidden states 或分类器实验。

**在线网站（Swarm）：** https://bzz.limo/bzz/d27ace62ce3b8fb26c4142e6708979b33d3caa42aee5edf9fa8acdb7d8e81cc4/

**中英文切换：** 点击网页右上角的 `中文 / EN` 按钮，或在网址后追加 `?lang=zh` / `?lang=en`。选择会保存在浏览器中，下次访问自动沿用；首次访问跟随浏览器语言。数据集中的 Prompt、问题、证据与标准答案保留原始英文（与模型实际输入一致），仅站点界面、指标标签、图表与说明文字提供中文翻译。

## 数据集一览

| 探针 | 任务 | 数量 | 上下文长度（Token） |
|---|---|---:|---|
| **P1 Rare Token** | 精确复述 1–8 个 Token 的稀有字符串 | 5,000 | 128 · 512 · 2,048 · 8,192 |
| **P2 Long-context Binary Decision** | 在长档案中依据证据回答 Yes/No | 8,000 | 2,048 → 65,536 |
| **P3 Long-context Retrieval** | 精确检索单个、多个或条件限定的编码 | 4,000 | 2,048 → 65,536 |
| **P4 Repetition** | 按指定格式重复一个单元 10–200 次 | 3,000 | 短 Prompt，长输出 |
| **合计** | | **20,000** | |

划分：**Train 14,000 / Validation 3,000 / Test 3,000**。三个划分在模板措辞、
语义词表（站点名、协议名、扇区、批次范围、重复词）与模板族 ID 上完全隔离。
`context_length` 是在完整渲染的 Qwen2.5 Chat Prompt 上实测的 Token 数（包含 system、
user 与 assistant 起始标记），验证脚本会重新分词核对每一条记录。

**验证结果：20,000 条样本、20,000 个唯一 ID、20,000 个唯一 Prompt SHA-256、
20,000 条上下文长度复核通过，0 错误，0 跨划分模板族泄漏。**

重数据（约 4.2 GB 的 JSONL）只保存在数据服务器上；Git 仓库只包含代码、
轻量报告、网站与少量示例。

## 真实评测结果

两个模型均通过本机 vLLM 0.29.0 以 BF16 实际运行，仅使用 test 划分，
`temperature=0.0`、`top_p=1.0`、`seed=20261222`，原始输出、结束原因、Token 用量
与延迟均保存在服务器，网页与 [reports/evaluation_summary.json](reports/evaluation_summary.json)
中的数字全部来自真实运行。

- **Qwen2.5-7B-Instruct**：原生 32,768 Token 窗口。P1/P4 全量测试集；P2/P3 仅评测
  `context_length + max_tokens ≤ 32768` 的层（2K/8K/16K），32K/64K 层标记为跳过，
  不截断 Prompt。
- **Qwen3-30B-A3B-Instruct-2507**：以 81,920 Token 窗口、TP=2 提供服务，覆盖包括
  65,536 Token 在内的完整 P1–P4 测试集。

具体分数、分层结果与准入规则见网站与评测摘要。

### 主要结果（test 划分，精确匹配 %）

| 探针 | Qwen2.5-7B-Instruct | n | Qwen3-30B-A3B-Instruct-2507 | n |
|---|---:|---:|---:|---:|
| P1 Rare Token | 29.47 | 750 | 77.60 | 750 |
| P2 Binary Decision | 89.67 | 600 | 92.75 | 1,200 |
| P3 Retrieval | 98.06 | 360 | 99.67 | 600 |
| P4 Repetition（精确序列） | 37.33 | 450 | 51.33 | 450 |

Qwen2.5 的 P2/P3 仅覆盖 2K/8K/16K；Qwen3 覆盖 2K–64K。P4 的 6,144 Token 输出预算
与提示词措辞修正记录见 [docs/evaluation_protocol.md](docs/evaluation_protocol.md) 与
[docs/p4_prompt_correction.md](docs/p4_prompt_correction.md)。

## 目录

```
src/llm_rtf/           Python 包（配置、分词器、生成、验证、评分、评测客户端）
scripts/               数据集生成、服务器推理、汇总与网站数据构建脚本
templates/             模板库（模板措辞与语义词表按划分隔离）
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
python -m llm_rtf.generate --probe P2 --split test --limit 10 \
  --out preview/P2_test_preview.jsonl \
  --primary-tokenizer /path/to/Qwen2.5-7B-Instruct \
  --secondary-tokenizer /path/to/Qwen3-30B-A3B-Instruct-2507

# 全量生成（在数据服务器上执行）
python scripts/generate_dataset.py --out dataset_v1.0.0 --workers 24

# 验证（重新分词核对每条 Prompt 的上下文长度）
python -m llm_rtf.validate --dataset dataset_v1.0.0 \
  --tokenizer-path /path/to/Qwen2.5-7B-Instruct \
  --report reports/dataset_validation_report.json --fail-on-error

# 评测一个 OpenAI 兼容端点
python -m llm_rtf.evaluate --dataset dataset_v1.0.0 --probe P2 --split test \
  --model Qwen2.5-7B-Instruct --endpoint http://127.0.0.1:18001 \
  --run-id qwen25_p2_test --max-context 32768 --out runs

# 聚合
python scripts/summarize_runs.py
```

## 评分

全部为确定性自动评分，不使用裁判模型：

| 探针 | 评分器 | 指标 |
|---|---|---|
| P1 | `p1_exact` | 精确字符串匹配（仅去除首尾 CR/LF，空格敏感）、CER、有效输出 |
| P2 | `p2_yes_no` | 严格 `Yes`/`No`，多出词语视为格式无效 |
| P3 | `p3_retrieval` | 精确匹配；多目标逐项准确率（顺序敏感）；CER |
| P4 | `p4_repetition` | 精确序列匹配、重复计数准确率、格式有效性、完成率 |

HTTP/超时错误不会被记为答错：它们单独归档，不计入任何分数汇总。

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
  note   = {Version 1.0.0, https://github.com/Dzy-HW-XD/LLM-RTF-Benchmark}
}
```

## License

代码、文档与探针数据：MIT。第三方模型权重遵循其各自许可（Qwen2.5 / Qwen3 为 Apache-2.0）。
