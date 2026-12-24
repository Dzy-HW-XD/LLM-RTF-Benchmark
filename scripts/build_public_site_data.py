"""Compute publication bundle: dataset summary + evaluation summary into site/data."""
from __future__ import annotations
import json, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
reports = ROOT / "reports"
data = ROOT / "site" / "data"
data.mkdir(parents=True, exist_ok=True)
validation = json.loads((reports / "dataset_validation_report.json").read_text(encoding="utf-8"))
manifest = json.loads((reports / "dataset_manifest.json").read_text(encoding="utf-8"))
tok = json.loads((reports / "tokenizer_metadata.json").read_text(encoding="utf-8"))
# The site builder payload (produced on the server) already contains
# context_length_distribution, validation and tokenizer. We build the same fields
# here from committed reports for a reproducible local build.
site_data = {
    "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    "dataset_version": manifest["dataset_version"],
    "total_samples": manifest["total_samples"],
    "probe_counts": manifest["probe_counts"],
    "partitions": manifest.get("partitions", ["eval"]),
    "partition_counts": manifest.get("partition_counts", {"eval": manifest["total_samples"]}),
    "validation": validation["checks"],
    "context_length_distribution": validation["context_length_distribution"],
    "p2_answer_counts_by_eval": validation.get("p2_answer_counts_by_eval", validation.get("p2_answer_counts_by_split", {})),
    "p4_grid": validation.get("p4_grid", {}),
    "tokenizer": {name: {k: v for k, v in meta.items() if k in ("model_name", "tokenizer_name", "tokenizer_revision", "vocab_size", "role", "tokenizer_json_sha256")}
                  for name, meta in tok["tokenizers"].items()},
}
# evaluation summary produced on the server from raw results
summary_path = reports / "evaluation_summary.json"
if summary_path.exists():
    ev = json.loads(summary_path.read_text(encoding="utf-8"))
    site_data["evaluation"] = ev["evaluation"]
    site_data["run_checks"] = ev.get("run_checks", {})
    site_data["evaluation_generated_utc"] = ev.get("generated_utc")
(data / "summary.json").write_text(json.dumps(site_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
ex_path = reports / "examples.json"
if ex_path.exists():
    (data / "examples.json").write_text(ex_path.read_text(encoding="utf-8"), encoding="utf-8")
walk_path = reports / "walkthrough.json"
if walk_path.exists():
    (data / "walkthrough.json").write_text(walk_path.read_text(encoding="utf-8"), encoding="utf-8")

# Skill: copy the Agent Skill folder into the static site and write the small
# payload the Skill section needs for its prompt preview and in-browser scorer.
import shutil
skill_src = ROOT / ".github" / "skills" / "llm-rtf-quick-check"
skill_dst = ROOT / "site" / "skills" / "llm-rtf-quick-check"
if skill_src.exists():
    if skill_dst.exists():
        shutil.rmtree(skill_dst)
    shutil.copytree(skill_src, skill_dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store"))
    items = json.loads((skill_src / "items.json").read_text(encoding="utf-8"))
    chat_prompt = (skill_src / "chat-self-test.md").read_text(encoding="utf-8")
    agent_prompt = (skill_src / "agent-quick-start.md").read_text(encoding="utf-8")
    skill_site = {
        "name": items["name"],
        "version": items["version"],
        "dataset_version": items["dataset_version"],
        "chat_prompt_chars": len(chat_prompt),
        "preview": "\n".join(chat_prompt.splitlines()[:16]) + "\n…",
        "agent_prompt_chars": len(agent_prompt),
        "agent_prompt_preview": agent_prompt,
        "items": [{"sample_id": it["sample_id"], "probe": it["probe"]} for it in items["items"]],
        "files": ["SKILL.md", "agent-quick-start.md", "chat-self-test.md", "answer-key.md", "items.json", "quick_eval.py", "README.md"],
    }
    (data / "skill.json").write_text(json.dumps(skill_site, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("wrote", skill_dst, "and", data / "skill.json")
print("wrote", data / "summary.json", "evaluation" in site_data)
