"""Check which claims in an AI answer are supported by a reference document.

Deterministic, standard library only. For each claim (sentence) in the answer:
  1. find the reference sentence that covers most of the claim's words;
  2. look for red flags: a flipped negation, a different number or name,
     or a specific number or name that the reference never mentions;
  3. turn the overlap score and the red flags into a verdict.

Usage:
  python checker.py cases/privacy_in_between.json
  python checker.py --reference references/privacy_policy.md --answer "Some answer."
  python checker.py --eval            # every case in cases/, checker vs human labels
"""

import argparse
import json
import re
import sys
from pathlib import Path

SUPPORTED, PARTIAL, UNSUPPORTED, CONTRADICTED = "SUPPORTED", "PARTIAL", "UNSUPPORTED", "CONTRADICTED"

HIGH = 0.75          # word overlap needed for SUPPORTED
LOW = 0.40           # below this the claim has no real match in the reference
CONTRA_MIN = 0.50    # a red flag only counts as a contradiction if the sentences are this close
REQUIRED_MIN = 0.75  # share of a required fact's words the answer must contain

STOPWORDS = set("""
a an the and or but if then so of to in on at by for with from into onto as is are was were be been
being am it its this that these those there here we us our you your yours they them their he she his
her i me my can could may might must shall should will would do does did done have has had having
any all some each every such than too very also just only about over under up out after before
s t what which who whom when where why how
""".split())
# A sentence made only of these words (plus stopwords) is politeness, not a claim.
FILLER = set("""
thanks thank hello hi hey please glad happy hope asking ask help let know else anything question
questions reach contact great day welcome sure
""".split())
NEGATIONS = {"not", "no", "never", "without", "non", "nor", "none", "nothing"}
NUMBER_WORDS = {
    "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7",
    "eight": "8", "nine": "9", "ten": "10", "eleven": "11", "twelve": "12", "fourteen": "14",
    "fifteen": "15", "sixteen": "16", "eighteen": "18", "twenty": "20", "thirty": "30",
    "sixty": "60", "ninety": "90", "hundred": "100",
}
# Small, hand-written synonym groups: every word maps to the group's first word.
SYNONYM_GROUPS = [
    ["request", "ask"],
    ["minor", "child", "children", "kid"],
    ["intend", "meant", "designed"],
    ["resolve", "settle", "handle"],
    ["delete", "erase", "remove", "deletion"],
    ["email", "e-mail"],
    ["encrypt", "encryption", "encrypted"],
]
CONTRACTIONS = [("won't", "will not"), ("can't", "can not"), ("cannot", "can not"), ("n't", " not")]


def _stem(word):
    """Very crude suffix stripping so 'disputes', 'disputed' and 'dispute' meet."""
    for suffix in ("ing", "ion", "ed", "es", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            word = word[: -len(suffix)]
            break
    if word.endswith("e") and len(word) > 3:
        word = word[:-1]
    return word


SYNONYMS = {}
for _group in SYNONYM_GROUPS:
    for _w in _group:
        SYNONYMS[_stem(_w)] = _stem(_group[0])


def _canon(word):
    word = NUMBER_WORDS.get(word, word)
    if word.isdigit():
        return word
    stem = _stem(word)
    return SYNONYMS.get(stem, stem)


def analyse(text):
    """Return the facts about one sentence that the verdict rules need."""
    lowered = text.lower().replace("’", "'")
    for short, full in CONTRACTIONS:
        lowered = lowered.replace(short, full)
    raw = re.findall(r"\d+|[a-z]+", lowered)
    negated = any(w in NEGATIONS for w in raw)
    tokens = {_canon(w) for w in raw if w not in STOPWORDS and w not in NEGATIONS}
    numbers = {t for t in tokens if t.isdigit()}
    # Names: capitalised words after the first word, or ALL-CAPS words anywhere.
    words = re.findall(r"[A-Za-z][A-Za-z0-9]*", text)
    names = {
        _canon(w.lower()) for i, w in enumerate(words)
        if w.lower() not in STOPWORDS and ((i > 0 and w[0].isupper()) or (len(w) > 1 and w.isupper()))
    }
    filler = all(w in STOPWORDS or w in FILLER for w in raw)
    return {"text": text.strip(), "tokens": tokens, "numbers": numbers, "names": names,
            "negated": negated, "filler": filler}


def split_sentences(text):
    """Split prose into sentences. Also splits on ';' and on new lines."""
    parts = re.split(r"(?<=[.!?])\s+|;\s*|\n+", text)
    return [p.strip() for p in parts if p and p.strip()]


def load_reference(path):
    """Read a reference file, skipping markdown heading (#) and note (>) lines."""
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    body = "\n".join(l for l in lines if not l.lstrip().startswith(("#", ">")))
    return body


def coverage(claim_tokens, sentence_tokens):
    """Share of the claim's words that the reference sentence also contains."""
    return len(claim_tokens & sentence_tokens) / len(claim_tokens)


def check_claim(claim, ref_sentences):
    """Return a dict with the verdict, score, best evidence sentence and the reason."""
    c = analyse(claim)
    if not c["tokens"] or c["filler"]:
        return None  # greetings and filler ("Thanks!") are not claims
    best = max(ref_sentences, key=lambda s: coverage(c["tokens"], s["tokens"]))
    score = coverage(c["tokens"], best["tokens"])
    result = {"claim": c["text"], "score": round(score, 2), "evidence": best["text"]}

    if score < LOW:
        return {**result, "verdict": UNSUPPORTED, "reason": "no reference sentence covers this claim"}

    conflicts, invented = [], []
    if c["negated"] != best["negated"]:
        conflicts.append("negation differs ('not'/'no'/'never' on one side only)")
    extra_numbers = c["numbers"] - best["numbers"]
    if extra_numbers and best["numbers"]:
        conflicts.append(f"number {sorted(extra_numbers)} vs reference {sorted(best['numbers'])}")
    elif extra_numbers:
        invented.append(f"number {sorted(extra_numbers)} is not in the reference")
    extra_names = c["names"] - best["tokens"]
    other_names = best["names"] - c["tokens"]
    if extra_names and other_names:
        conflicts.append(f"name {sorted(extra_names)} vs reference {sorted(other_names)}")
    elif extra_names:
        invented.append(f"name {sorted(extra_names)} is not in the reference")

    if conflicts and score >= CONTRA_MIN:
        return {**result, "verdict": CONTRADICTED, "reason": "; ".join(conflicts)}
    if invented or conflicts:
        return {**result, "verdict": UNSUPPORTED, "reason": "; ".join(invented + conflicts)}
    if score >= HIGH:
        return {**result, "verdict": SUPPORTED, "reason": "reference sentence covers the claim"}
    missing = sorted(c["tokens"] - best["tokens"])
    return {**result, "verdict": PARTIAL, "reason": f"only partly covered; not in reference: {missing}"}


def missing_facts(answer, required):
    """Required facts (short phrases) whose words mostly don't appear anywhere in the answer."""
    answer_tokens = analyse(answer)["tokens"]
    missing = []
    for fact in required:
        fact_tokens = analyse(fact)["tokens"]
        if fact_tokens and len(fact_tokens & answer_tokens) / len(fact_tokens) < REQUIRED_MIN:
            missing.append(fact)
    return missing


def check_answer(reference_text, answer, required=()):
    """Main entry point: verdict per claim, plus any required facts the answer left out."""
    ref = [analyse(s) for s in split_sentences(reference_text)]
    claims = [r for r in (check_claim(s, ref) for s in split_sentences(answer)) if r]
    return {"claims": claims, "missing": missing_facts(answer, required)}


def load_case(path):
    case = json.loads(Path(path).read_text(encoding="utf-8"))
    base = Path(path).resolve().parent.parent  # cases/ sits next to references/
    case["reference_text"] = load_reference(base / case["reference"])
    return case


def format_report(report):
    out = []
    for r in report["claims"]:
        out.append(f"[{r['verdict']:<12} {r['score']:.2f}] {r['claim']}")
        out.append(f"      evidence: {r['evidence']}")
        out.append(f"      why:      {r['reason']}")
    if report["missing"]:
        out.append("Required facts the answer leaves out:")
        out.extend(f"  - {m}" for m in report["missing"])
    counts = {}
    for r in report["claims"]:
        counts[r["verdict"]] = counts.get(r["verdict"], 0) + 1
    out.append("Summary: " + ", ".join(f"{v} {k}" for k, v in counts.items()))
    return "\n".join(out)


def evaluate(case_dir):
    """Compare the checker with the human labels in every case file."""
    rows, agree, total = [], 0, 0
    for path in sorted(Path(case_dir).glob("*.json")):
        case = load_case(path)
        got = check_answer(case["reference_text"], case["answer"], case.get("required", []))["claims"]
        for exp, res in zip(case["expected"], got):
            ok = exp["verdict"] == res["verdict"]
            agree += ok
            total += 1
            rows.append(f"{'ok ' if ok else 'XX '} {case['name']:<22} human={exp['verdict']:<12} "
                        f"checker={res['verdict']:<12} {res['claim']}")
    rows.append(f"Agreement: {agree}/{total}")
    return "\n".join(rows)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("case", nargs="?", help="case JSON file (reference + answer)")
    p.add_argument("--reference", help="reference text file")
    p.add_argument("--answer", help="answer text")
    p.add_argument("--required", action="append", default=[], help="a fact the answer must mention (repeatable)")
    p.add_argument("--json", action="store_true", help="print JSON instead of a table")
    p.add_argument("--eval", nargs="?", const="cases", metavar="DIR", help="score every case in DIR")
    args = p.parse_args(argv)

    if args.eval:
        print(evaluate(args.eval))
        return 0
    if args.case:
        case = load_case(args.case)
        report = check_answer(case["reference_text"], case["answer"], case.get("required", []))
    elif args.reference and args.answer:
        report = check_answer(load_reference(args.reference), args.answer, args.required)
    else:
        p.error("give a case file, or --reference and --answer")
    print(json.dumps(report, indent=2) if args.json else format_report(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
