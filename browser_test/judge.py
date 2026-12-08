"""Does each card answer what the reader asked? A separate, strong model scores the cards of a T2 run.

    cd server
    uv run --env-file .env python ../browser_test/judge.py runs/<run>/walk.json          # score a run
    uv run --env-file .env python ../browser_test/judge.py --gold ../browser_test/journeys/gold.jsonl   # check the judge
    uv run python ../browser_test/judge.py --todo runs/<run>/walk.json                   # cards for Morgan to mark

The judge reads a short rubric for each card (quote cards only; AHA's own words
are not judged) and answers three questions: does the quote address the
highlight or question; is the source named; is the one-line pointer faithful to
the quote. A card passes when the first is "yes" and the other two hold.
The pass rate is tracked from run to run; it is a score, not a gate, because a
judge is noisy. It must first agree with Morgan: --todo writes the run's cards
to gold-todo.jsonl with "good": null; Morgan sets true or false on 20 to 30 of
them and saves the file as journeys/gold.jsonl; --gold then reports how often
the judge agrees with him. Change the rubric only with Morgan's yes, and re-run
--gold after any change of rubric or model.

AHA_EVAL_MODEL picks the judge (default claude-opus-5-5: the strongest model is
used here because leniency is the failure). Each call is logged in the usage log.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "server"))

from aha import usage  # noqa: E402

MODEL = os.environ.get("AHA_EVAL_MODEL", "claude-opus-5-5")
RUBRIC = """You grade one card from a reading tool. A reader highlighted words on a page (and may have typed a question).
The tool showed a quote from a source and a one-line pointer explaining why it showed it.

Answer three questions strictly. Leniency is the failure here: if unsure, answer "no".
1. addresses: does reading this quote tell the reader what the highlighted words mean as used on their page, or answer their question? "yes", "partly" or "no".
2. named: does the card name its source (a site and a title)? "yes" or "no".
3. faithful: is the pointer a fair description of what the quote says, with nothing the quote does not support? "yes" or "no".

Reply with one JSON object and nothing else: {"addresses": "...", "named": "...", "faithful": "...", "why": "one short sentence"}"""


def quote_cards(report: dict) -> list[dict]:
    out = []
    for find in report.get("finds", []):
        for card in find["cards"]:
            if card["group"] in ("page", "elsewhere") and card["quote"]:
                out.append(
                    {"journey": find.get("journey", ""), "page": find["page"], "highlight": find["highlight"], "question": find.get("question", ""), **card}
                )
    return out


def ask(card: dict) -> dict:
    import anthropic

    usage.check_budget()
    prompt = (
        f"Page the reader is on: {card['page']}\nHighlighted words: {card['highlight']!r}\n"
        + (f"Reader's question: {card['question']!r}\n" if card.get("question") else "")
        + f"\nCard\nQuote: {card['quote']!r}\nPointer: {card['pointer']!r}\nSource: {card.get('source', '')!r} ({card.get('url', '')})"
    )
    response = anthropic.Anthropic().beta.messages.create(
        model=MODEL,
        max_tokens=2000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config={"effort": "medium"},
        system=RUBRIC,
        messages=[{"role": "user", "content": prompt}],
    )
    usage.record("eval-judge", response)
    text = "".join(b.text for b in response.content if getattr(b, "type", None) == "text")
    try:
        verdict = json.loads(text[text.index("{") : text.rindex("}") + 1])
    except ValueError:
        verdict = {"addresses": "no", "named": "no", "faithful": "no", "why": f"unreadable reply: {text[:80]!r}"}
    verdict["pass"] = verdict.get("addresses") == "yes" and verdict.get("named") == "yes" and verdict.get("faithful") == "yes"
    return verdict


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("report", type=Path, nargs="?", help="a walk.json from journey.py or walk.py")
    ap.add_argument("--gold", type=Path, help="Morgan's marked cards (JSON lines with good: true/false)")
    ap.add_argument("--todo", action="store_true", help="write the report's cards to gold-todo.jsonl for Morgan to mark")
    args = ap.parse_args()

    if args.gold:
        marked = [json.loads(x) for x in args.gold.read_text().splitlines() if x.strip()]
        marked = [m for m in marked if isinstance(m.get("good"), bool)]
        if not marked:
            sys.exit(f"No marked cards in {args.gold}: set good to true or false on some first.")
        agree = 0
        for m in marked:
            verdict = ask(m)
            agree += verdict["pass"] == m["good"]
            print(
                f"{'agree   ' if verdict['pass'] == m['good'] else 'DISAGREE'} Morgan={m['good']!s:5} judge={verdict['pass']!s:5} {m['highlight'][:30]!r}: {verdict.get('why', '')}"
            )
        print(f"\nThe judge agrees with Morgan on {agree} of {len(marked)} cards ({agree / len(marked):.0%}).")
        return

    if not args.report:
        sys.exit("Give a walk.json report, or --gold.")
    cards = quote_cards(json.loads(args.report.read_text()))
    if args.todo:
        todo = args.report.parent / "gold-todo.jsonl"
        todo.write_text("".join(json.dumps({**c, "good": None}) + "\n" for c in cards))
        print(f"Wrote {len(cards)} cards to {todo}. Set good to true or false, then save as browser_test/journeys/gold.jsonl.")
        return
    results = []
    for card in cards:
        verdict = ask(card)
        results.append({**card, "verdict": verdict})
        print(f"{'PASS' if verdict['pass'] else 'FAIL'}  {card['journey']}: {card['highlight'][:30]!r} -> {card['quote'][:50]!r}  ({verdict.get('why', '')})")
    passed = sum(r["verdict"]["pass"] for r in results)
    out = args.report.parent / "judge.json"
    out.write_text(json.dumps({"model": MODEL, "passed": passed, "cards": len(results), "results": results}, indent=1))
    print(f"\n{passed} of {len(results)} cards answer the highlight ({passed / max(len(results), 1):.0%}). Saved {out}")


if __name__ == "__main__":
    main()
