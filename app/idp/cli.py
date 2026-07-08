"""CLI: run a case end-to-end and print the verdict + per-rule breakdown + provenance.

    python -m idp.cli --config sample_data/process_hipotecario.json --case sample_data/case_good.json
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date

from .pipeline import run_case
from .store import LocalStore

GREEN, RED, YEL, DIM, BOLD, RST = "\033[32m", "\033[31m", "\033[33m", "\033[2m", "\033[1m", "\033[0m"


def _load(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Run an IDP eligibility case locally.")
    ap.add_argument("--config", required=True, help="process rule-set JSON")
    ap.add_argument("--case", required=True, help="case input JSON")
    ap.add_argument("--today", help="evaluation date YYYY-MM-DD (default: today)")
    ap.add_argument("--store", default=".idp_runs", help="output dir for runs + audit log")
    args = ap.parse_args(argv)

    config = _load(args.config)
    case = _load(args.case)
    today = date.fromisoformat(args.today) if args.today else date.today()

    verdict, record = run_case(case, config, store=LocalStore(args.store), today=today)

    head = f"{GREEN}CUMPLE{RST}" if verdict.cumple else f"{RED}NO CUMPLE{RST}"
    print(f"\n{BOLD}Caso {verdict.run_id}{RST}  ({verdict.process_type} / {verdict.rule_set_version})")
    print(f"Veredicto: {BOLD}{head}{RST}\n")

    print(f"{BOLD}Reglas:{RST}")
    for r in verdict.results:
        if r.unverified:
            mark, color = "⚠ UNVERIFIED", YEL
        elif r.passed:
            mark, color = "✓", GREEN
        else:
            mark, color = "✗", RED
        prov = f"  {DIM}[{r.rule_type}, conf={r.confidence}, model={r.model_version}]{RST}" if r.model_version else f"  {DIM}[{r.rule_type}, conf={r.confidence}]{RST}"
        print(f"  {color}{mark}{RST} {r.reason}{prov}")

    if verdict.unverified:
        print(f"\n{YEL}Requieren revisión del banquero (fail-closed):{RST} {', '.join(verdict.unverified)}")
    if verdict.warnings:
        print(f"\n{DIM}Avisos (baja confianza, no decisivos — auditoría):{RST}")
        for w in verdict.warnings:
            print(f"  {DIM}- {w}{RST}")

    print(f"\n{DIM}Provenance -> {args.store}/{verdict.run_id}.json  (+ audit.log.jsonl){RST}")
    return 0 if verdict.cumple else 2


if __name__ == "__main__":
    sys.exit(main())
