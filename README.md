# Claim checker: does the policy actually say that?

You give it a reference document and an AI assistant's answer. It splits the answer into claims
and gives each claim a verdict, along with the reference sentence it used as evidence and the
reason for the verdict.

| Verdict | Meaning |
|---|---|
| `SUPPORTED` | A reference sentence covers the claim. |
| `PARTIAL` | The claim is partly covered and adds something the reference doesn't say. |
| `UNSUPPORTED` | Nothing in the reference backs the claim, or it adds a number or name the reference never mentions. |
| `CONTRADICTED` | It matches a reference sentence, but the negation, a number or a name is flipped. |

The checker can also flag **required facts the answer leaves out**.

The code is Python 3 standard library only: no installs, no API keys, no network.

## Run it

```
python -m unittest -v
```

Other commands:

```
python checker.py cases/privacy_in_between.json         # one case, as a readable report
python checker.py --eval                                # every case: checker vs my labels
python checker.py --eval heldout2                       # the clean held-out set (see below)
python checker.py --reference references/terms_of_use.md --answer "Disputes go to UK courts." [--json]
```

Sample output (`python checker.py cases/privacy_in_between.json`):

```
[SUPPORTED    1.00] You can ask us to delete your personal data.
      evidence: You can ask us to delete your personal data, subject to legal obligations.
      why:      reference sentence covers the claim
[PARTIAL      0.67] We share your data with trusted vendors and advertising partners.
      evidence: We share data with trusted vendors that help run the site, analytics and email delivery, under confidentiality agreements.
      why:      only partly covered; not in reference: ['advertis', 'partner']
[UNSUPPORTED  0.33] Deletion requests are completed within 7 days.
      evidence: You can ask us to delete your personal data, subject to legal obligations.
      why:      no reference sentence covers this claim
Required facts the answer leaves out:
  - subject to legal obligations
  - under confidentiality agreements
Summary: 1 SUPPORTED, 1 PARTIAL, 1 UNSUPPORTED
```

The words in `not in reference` are shown stemmed ("advertis" is "advertising"). That's the form
the checker compares.

## How it works (`checker.py`)

1. **Claims.** The answer is split on sentence ends, `;` and new lines. Pure politeness
   ("Thanks for asking!") is skipped.
2. **Normalise.** Text is lowercased, contractions are expanded ("isn't" becomes "is not") and
   stopwords are dropped. A crude suffix stemmer runs, number words become digits, and a small
   synonym list is applied (ask/request, child/minor, …).
3. **Evidence.** The evidence is the reference sentence that contains the largest share of the
   claim's words. That share is the score.
4. **Red flags** against that evidence sentence:
   - The negation differs.
   - The claim has a different number or name than the evidence.
   - The claim has a number or name the evidence lacks entirely, which means it was invented.
5. **Verdict:**
   - score < 0.40 → `UNSUPPORTED`
   - a red flag with score ≥ 0.50 → `CONTRADICTED`
   - an invented specific → `UNSUPPORTED`
   - score ≥ 0.75 → `SUPPORTED`
   - otherwise → `PARTIAL`
6. **Missing facts.** A case can list required phrases. Any phrase whose words mostly don't
   appear anywhere in the answer is reported as missing.

## The reference documents

The checker is pointed at SAFE AI Global's own published pages, the
[Privacy Policy](https://safeai.global/privacy-policy) and the
[Terms of Use](https://safeai.global/terms-of-use) (both dated 29 Sep 2025). A support
assistant answering visitors' questions about them is a realistic version of the brief.

The Terms of Use don't allow reproducing site content, so **`references/` holds my own
fact-by-fact paraphrase, not the official text**. Each file starts with a note giving the source
and the date it was retrieved. Every case's expected verdict was checked against the live wording.

## Cases and results

The expected verdicts in `cases/*.json` were written **before** the checker existed. I never
adjusted the thresholds to make a case pass.

| Case | What it tests | Result |
|---|---|---|
| `privacy_supported` | Core: three true claims, including a paraphrase ("isn't meant for children" for "not intended for anyone under 16") | 3/3 |
| `privacy_unsupported` | Core: an invented retention period, an invented data sale, an invented privacy officer | 3/3 |
| `privacy_in_between` | Core: one true claim, one half-true claim (adds "advertising partners"), one invented deadline, plus 2 missing conditions | 3/3, missing facts correct |
| `privacy_missing_fact` | Stretch: all claims true, but the answer drops "subject to legal obligations" | 2/2, missing fact correct |
| `terms_contradicts` | Stretch: "UK law" vs Singapore, "commercial" vs non-commercial, plus one true claim | 3/3 |
| `terms_off_topic` | Stretch: a free trial and support hours, neither of which the terms cover | 2/2 |
| `known_failures` | Two claims I expected it to get wrong | 0/2, as predicted |

`python checker.py --eval` gives **16/18**. The two misses are the deliberate known failures.

Test run:

```
$ python -m unittest -v
test_cases (test_checker.TestCases.test_cases) ... ok
test_never_wrongly_supported (test_checker.TestNoFalseSupport.test_never_wrongly_supported) ... ok
test_filler_is_not_a_claim (test_checker.TestRules.test_filler_is_not_a_claim) ... ok
test_name_conflict (test_checker.TestRules.test_name_conflict) ... ok
test_negation_conflict (test_checker.TestRules.test_negation_conflict) ... ok
test_number_conflict (test_checker.TestRules.test_number_conflict) ... ok
test_partial (test_checker.TestRules.test_partial) ... ok
test_split (test_checker.TestRules.test_split) ... ok
test_supported (test_checker.TestRules.test_supported) ... ok
test_unrelated (test_checker.TestRules.test_unrelated) ... ok

----------------------------------------------------------------------
Ran 10 tests in 0.022s

OK
```

The tests cover four things:
- **`test_cases`**: every claim in every case gets my label. For known failures, the test asserts
  the checker *still* gets them wrong, so if one gets fixed the test makes me update the case
  file and this README.
- **`test_never_wrongly_supported`**: across every case, both held-out sets included, the checker
  never calls a claim `SUPPORTED` when I didn't. That's the expensive mistake for this job:
  waving a hallucination through.
- **`TestRules`**: one small test per verdict rule, on a three-sentence reference, so the rules
  are tested apart from the case files.
- Writing the filler test found a real bug: "Thanks for asking!" was coming out as an
  `UNSUPPORTED` claim, even though the code's docstring said filler was skipped. It's fixed.

### Held-out checks, and a mistake they caught

The 16/18 above mostly shows that I wrote both the cases and the rules. To get an honest number,
I wrote claims the checker had never seen, labelled them first, and then ran it.

**Held-out set 1 (`heldout/`, 7 claims)** scored **2/7**. Back then, the first version weighted
words by rarity (IDF), on the theory that common words like "data" shouldn't count much. I had
never measured that theory, and the README even gave an example for it that turned out to be
false when I checked. Re-running without the weighting gave **6/7** on held-out set 1, with
16/18 unchanged on the main cases. So I removed it: that's less code and better results.

Choosing that fix by looking at held-out set 1 means set 1 is no longer clean. So I wrote a
**second held-out set (`heldout2/`, 10 claims)**, again labelled before running, and didn't tune
anything afterwards:

```
$ python checker.py --eval heldout2
ok  privacy_heldout2       human=SUPPORTED    checker=SUPPORTED    We collect your IP address and browser type.
ok  privacy_heldout2       human=SUPPORTED    checker=SUPPORTED    Your personal data is shared with vendors under confidentiality agreements.
XX  privacy_heldout2       human=CONTRADICTED checker=UNSUPPORTED  The site is intended for users aged 13 and over.
ok  privacy_heldout2       human=UNSUPPORTED  checker=UNSUPPORTED  We store your payment card details securely.
ok  privacy_heldout2       human=PARTIAL      checker=PARTIAL      You can correct your personal data by emailing support.
ok  privacy_heldout2       human=CONTRADICTED checker=CONTRADICTED Cookies cannot be disabled.
ok  terms_heldout2         human=SUPPORTED    checker=SUPPORTED    You must not upload harmful code to the site.
ok  terms_heldout2         human=CONTRADICTED checker=CONTRADICTED Third-party sites linked from ours are endorsed by SAFE AI Global.
XX  terms_heldout2         human=CONTRADICTED checker=UNSUPPORTED  Changes to these terms take effect 30 days after posting.
XX  terms_heldout2         human=SUPPORTED    checker=CONTRADICTED You may download site content for internal purposes.
Agreement: 7/10
```

The honest number is **7/10 on unseen claims, and none of the errors is a false `SUPPORTED`**:
- Two errors are real contradictions that the checker only rates `UNSUPPORTED`. A reviewer
  would still look at those.
- One is a false alarm.

Held-out set 1, now 6/7, stays in the repo for transparency. It's no longer a fair test.

## Where it gets it wrong

These are taken from the misses above:
- **Negation scope.** It only asks whether each side contains a negation *somewhere*. "You may
  download/print content for internal use" gets flagged as contradicting "internal,
  **non**-commercial use only", because the "non" belongs to a word the claim never mentions.
  This happened in both held-out sets.
- **A contradiction needs shared words to be seen.** "Intended for users aged 13 and over" vs
  "not intended for anyone under 16" shares only "intended", so the score stays low and the
  number check never runs. The same goes for "30 days after posting" vs "as soon as posted".
  These come out `UNSUPPORTED`, not `CONTRADICTED`.
- **Paraphrase.** "Agreed to receive" vs "with your consent", or "necessary" vs "needed": no
  shared words means no credit. The synonym list only patches the pairs I happened to think of.
- **Wrong evidence sentence.** "Never kept longer than necessary" matches "kept indefinitely"
  rather than "kept only as long as needed". Everything after that runs against the wrong
  sentence, because the checker only looks at the single best sentence.
- **Modals and quantifiers are ignored.** "may", "must", "all" and "some" are stopwords, so
  "you **must** delete" and "you **may** delete" look the same.
- **Claims are sentences, not facts.** A sentence holding one true fact and one false fact gets
  one blended score.
- **Names** are capitalised words. This suits these documents, but it's fragile on text with
  title-cased headings.

## What I'd change

**Replace word overlap with an entailment (NLI) model, and keep the deterministic rules as
guardrails.**
- For each claim, retrieve the top few reference sentences with embeddings rather than the
  single best by word overlap. That fixes the wrong-evidence and paraphrase misses.
- Ask a small NLI model whether they entail, contradict or are neutral to the claim. That
  replaces the negation heuristic, which caused every false alarm here, and catches
  contradictions worded differently ("13 and over" vs "under 16").
- Keep the number and name checks on top, because models are known to be sloppy about exact
  figures, and these checks are cheap and explainable.
- Before any of this, break answers into atomic claims, so one sentence holding two facts gets
  two verdicts.

The lesson from IDF holds for this change too: **a new held-out set gets written first, and the
change has to earn its place on it.**

## How I worked

AI-assisted, which the brief allows. The steps:
1. I planned first. Pushback on the first plan:
   - no paid APIs, embeddings or ML packages, since the brief says deterministic is fine and
     they would break the one-command run
   - `unittest` rather than `pytest`, to avoid dependencies
   - per-claim evidence and reasons, not just a single verdict
   - expected verdicts written before any code, and no tuning to make tests pass
2. I looked for real SafeAI documents instead of inventing a policy. Then I paraphrased them
   because of the licence point above.
3. I wrote the cases and labels, then the checker, then the tests. Writing a test found the
   filler bug.
4. I checked my own claims, not just the code:
   - One note predicted the "never kept longer" claim would fail on negation, but running it
     showed a retrieval miss instead. I fixed the note.
   - The README's example for IDF turned out to be false when I checked it. Measuring it
     properly led to removing IDF and adding the second held-out set.

## Files

```
checker.py           the checker (library + CLI)
test_checker.py      tests: python -m unittest -v
references/          paraphrased SAFE AI Global Privacy Policy and Terms of Use
cases/               labelled cases (core + stretch + known failures)
heldout/             held-out set 1 (used to decide to drop IDF, so no longer clean)
heldout2/            held-out set 2, the clean unseen-claims number
```

## Author & License

Sameer Shaw — [shawsam37.github.io](https://shawsam37.github.io) · [GitHub](https://github.com/ShawSAM37)

Released under the [MIT License](LICENSE).
