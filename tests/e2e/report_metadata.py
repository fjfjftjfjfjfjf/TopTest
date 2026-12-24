"""Метаданные и сводка реального запуска; результаты не подменяются."""

import json
import os
from collections import Counter
from pathlib import Path

results = Path("allure-results")
items = [json.loads(p.read_text(encoding="utf-8")) for p in results.glob("*-result.json")]
counts = Counter(x.get("status", "unknown") for x in items)
sha = os.environ.get("GITHUB_SHA", "local")
repo = os.environ.get("GITHUB_REPOSITORY", "TopTest")
run_id = os.environ.get("GITHUB_RUN_ID", "local")
base = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
run_url = f"{base}/{repo}/actions/runs/{run_id}" if run_id != "local" else "local"
results.joinpath("environment.properties").write_text(
    f"Project=TopTest\nBrowser=Chromium\nDatabase=SQLite (temporary)\nCommit={sha}\n",
    encoding="utf-8",
)
results.joinpath("executor.json").write_text(
    json.dumps({
        "name": "GitHub Actions",
        "type": "github",
        "buildName": f"TopTest E2E #{run_id}",
        "buildUrl": run_url,
    }, ensure_ascii=False),
    encoding="utf-8",
)
lines = [
    "TopTest — E2E / Allure",
    f"Commit: {sha}",
    f"Run: {run_url}",
    f"Tests: {len(items)}",
    *[f"{status}: {count}" for status, count in sorted(counts.items())],
]
Path("run.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
summary = [
    "## TopTest · Результаты E2E",
    "",
    f"Проверено тестов: **{len(items)}**",
    "",
    "| Статус Allure | Количество |",
    "|---|---:|",
    *[f"| {status} | {counts[status]} |" for status in ("passed", "failed", "broken", "skipped", "unknown")],
    "",
    f"Коммит: `{sha}`",
    "",
    "HTML-отчёт и снимки находятся в артефакте **TopTest-allure**.",
    "",
]
if os.environ.get("GITHUB_STEP_SUMMARY"):
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as target:
        target.write("\n".join(summary) + "\n")
print("\n".join(lines))
if len(items) < 5:
    print("::warning::В Allure меньше пяти результатов; проверьте запуск pytest.")
