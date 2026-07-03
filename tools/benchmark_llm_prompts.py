from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import desktop
import main


def normalized(text: str) -> str:
    return re.sub(r"[\s，。；：、“”‘’（）()\-—]", "", text).lower()


def constraint_score(
    output: str,
    required: list[str],
    forbidden: list[str],
) -> tuple[int, int, list[str], list[str]]:
    compact = normalized(output)
    missing = [item for item in required if normalized(item) not in compact]
    present_forbidden = [
        item for item in forbidden if normalized(item) in compact
    ]
    total = len(required) + len(forbidden)
    passed = total - len(missing) - len(present_forbidden)
    return passed, total, missing, present_forbidden


def run() -> int:
    config = main.load_config(desktop.USER_CONFIG)
    client = main.create_openai_client(config["llm"], desktop.load_api_key())
    prompts = {
        "current_v4": main.load_runtime_prompt(),
        "universal_candidate": (
            ROOT / "prompts" / "runtime_prompt_universal_candidate.md"
        ).read_text(encoding="utf-8"),
        "universal_candidate_v2": (
            ROOT / "prompts" / "runtime_prompt_universal_candidate_v2.md"
        ).read_text(encoding="utf-8"),
    }
    selected = os.environ.get("VP_BENCH_PROMPTS", "").strip()
    if selected:
        names = {name.strip() for name in selected.split(",")}
        prompts = {
            name: prompt for name, prompt in prompts.items() if name in names
        }
    cases = yaml.safe_load(
        (ROOT / "tests" / "llm_benchmark_cases.yaml").read_text(
            encoding="utf-8"
        )
    )
    results = []

    for case in cases:
        for prompt_name, system_prompt in prompts.items():
            started = time.perf_counter()
            response = client.chat.completions.create(
                model=config["llm"]["model"],
                messages=main.build_llm_messages(
                    system_prompt,
                    case["dirty"],
                ),
                temperature=0,
                max_tokens=config["llm"]["max_tokens"],
                stream=False,
                extra_body={"thinking": {"type": "disabled"}},
            )
            elapsed = time.perf_counter() - started
            output = (response.choices[0].message.content or "").strip()
            passed, total, missing, forbidden = constraint_score(
                output,
                case["required"],
                case["forbidden"],
            )
            result = {
                "id": case["id"],
                "scene": case["scene"],
                "prompt": prompt_name,
                "seconds": round(elapsed, 3),
                "passed": passed,
                "total": total,
                "missing": missing,
                "forbidden_present": forbidden,
                "output": output,
            }
            results.append(result)
            print(
                f"{case['id']} {prompt_name}: "
                f"{passed}/{total} {elapsed:.3f}s",
                flush=True,
            )

    suffix = selected.replace(",", "_") if selected else "all"
    output_path = ROOT / "temp" / f"llm_prompt_benchmark_{suffix}.json"
    output_path.write_text(
        json.dumps(results, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"RESULTS={output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
