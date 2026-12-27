"""
Build the fine-tuning data for the two local models from training/scenarios.py:

  generator (the Auditor)   answers an audit question with a finding, "no_issue" or
                            "not_found", and rewrites a finding after the Skeptic's review
  skeptic (the Verifier)    checks a finding against the evidence: correct findings, and
                            findings with one planted flaw (reversed parties, an invented
                            "sole remedy", wrong severity, wrong page, an off-topic quote,
                            a contradicted claim)

The prompts come from the app itself (generate_prompt, revise_prompt, build_prompt and the
system prompts), so the models are trained on exactly what they will see.

    .venv/Scripts/python.exe training/build_dataset.py

Writes training/data/{generator,skeptic}_{train,test}.jsonl. Test examples come only from
scenarios marked holdout, which never appear in training.
"""

import copy
import json
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.auditing.audit_planner import AuditPlanner, keyword_pattern  # noqa: E402
from app.auditing.finding_generator import SYSTEM_PROMPT as GENERATOR_SYSTEM, generate_prompt, revise_prompt  # noqa: E402
from app.verification.verifier import SYSTEM_PROMPT as SKEPTIC_SYSTEM, build_prompt  # noqa: E402
from scenarios import FAMILY_ROLES, FILLER, FILLER_SLOTS, PROBE_TOPICS, SCENARIOS  # noqa: E402

OUT = Path(__file__).resolve().parent / "data"
PLANNER = AuditPlanner()
TEMPLATES = {
    t["probe_id"]: t
    for t in PLANNER.GENERIC_PROBE_TEMPLATES + PLANNER.SALE_OF_GOODS_PROBE_TEMPLATES + PLANNER.JOB_PROBE_TEMPLATES
}
PATTERNS = {pid: keyword_pattern(t["keywords"]) for pid, t in TEMPLATES.items()}

NUMBER_WORDS = {
    1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight",
    9: "nine", 10: "ten", 12: "twelve", 14: "fourteen", 15: "fifteen", 18: "eighteen",
    20: "twenty", 21: "twenty-one", 24: "twenty-four", 30: "thirty", 36: "thirty-six",
    45: "forty-five", 60: "sixty", 90: "ninety", 120: "one hundred and twenty", 180: "one hundred and eighty",
}
SOLE_WORDS = re.compile(r"\b(sole|exclusive|only|cannot|no other)\b", re.I)


def words(n) -> str:
    return f"{NUMBER_WORDS[n]} ({n})" if isinstance(n, int) and n in NUMBER_WORDS else str(n)


def fill(template: str, values: dict) -> str:
    return template.format(**values)


# ---------------------------------------------------------------- rendering

def pick_values(scn: dict, rng: random.Random, roles: tuple[str, str]) -> dict | None:
    for _ in range(50):
        slots = {k: rng.choice(v) for k, v in scn["slots"].items()}
        if "derive" in scn:
            if slots.get("fixed") is not None and slots["fixed"] >= 0.9 * slots["ctc"]:
                continue
            slots.update(scn["derive"](slots))
        values = dict(slots)
        values.update({f"{k}w": words(v) for k, v in slots.items()})
        values.update(P=roles[0], C=roles[1], Pl=roles[0].lower())
        return values
    return None


def clause_sentences(scn: dict, values: dict, rng: random.Random) -> list[str]:
    return [fill(rng.choice(c) if isinstance(c, list) else c, values) for c in scn["clauses"]]


def section_label(number: int | None, heading: str, family: str) -> str:
    title = heading.title() if family == "job" else heading
    return f"{number}. {title}" if number else title


def make_chunk(sentences: list[str], number: int | None, section: str, chunk_id: str, page: int,
               context: str = "", start: int = 1, with_heading: bool = True) -> dict:
    lines = [section] if with_heading else []
    for i, sentence in enumerate(sentences):
        lines.append(f"{number}.{start + i} {sentence}" if number else sentence)
    end_page = page + 1 if len(" ".join(sentences)) > 380 and random.random() < 0.3 else page
    metadata = {"page_number": page, "section": section}
    if end_page != page:
        metadata["end_page"] = end_page
    chunk = {"chunk_id": chunk_id, "text": "\n".join(lines), "metadata": metadata}
    if context:
        chunk["context"] = context
    return chunk


def page_of(chunk: dict):
    meta = chunk["metadata"]
    return f"{meta['page_number']}-{meta['end_page']}" if meta.get("end_page") else meta["page_number"]


def distractors(target_probe: str, family: str, values: dict, rng: random.Random, count: int) -> list[dict]:
    """Clauses on other topics that never mention the target topic's keywords."""
    pattern = PATTERNS[target_probe]
    pool = [s for s in SCENARIOS if s["family"] == family and s["probe"] != target_probe]
    rng.shuffle(pool)
    found, used_probes = [], set()
    filler = list(FILLER[family])
    rng.shuffle(filler)
    candidates = [("scn", s) for s in pool] + [("fill", f) for f in filler]
    rng.shuffle(candidates)
    for kind, item in candidates:
        if len(found) >= count:
            break
        if kind == "scn":
            if item["probe"] in used_probes:
                continue
            v = pick_values(item, rng, (values["P"], values["C"]))
            if v is None:
                continue
            sentences = clause_sentences(item, v, rng)
            heading, topic = item["heading"], PROBE_TOPICS[item["probe"]]
        else:
            heading, templates = item
            fv = {**values, **{k: rng.choice(v) for k, v in FILLER_SLOTS.items()}}
            sentences = [fill(t, fv) for t in templates]
            topic = heading.lower()
        if pattern.search(heading + " " + " ".join(sentences)):
            continue
        if any(d["heading"] == heading for d in found):
            continue
        used_probes.add(item["probe"] if kind == "scn" else heading)
        found.append({"heading": heading, "sentences": sentences, "topic": topic})
    return found


def build_evidence(scn: dict | None, probe: str, family: str, values: dict, rng: random.Random,
                   sentences: list[str] | None):
    """
    The evidence chunks the Auditor sees, and where each target sentence went.
    Returns (evidence, sentence_locations, distractor_chunks).
    """
    full_document = rng.random() < 0.3
    n_distract = rng.randint(4, 8) if full_document else rng.randint(1, 4)
    others = distractors(probe, family, values, rng, n_distract)
    numbered = not (family == "job" and rng.random() < 0.5)
    sections = []
    if sentences is not None:
        sections.append({"heading": scn["heading"], "sentences": sentences, "target": True})
    sections += [{**d, "target": False} for d in others]
    numbers = rng.sample(range(2, 25), len(sections))
    for sec, num in zip(sections, numbers):
        sec["number"] = num if numbered else None
        sec["order"] = num
    with_heading = rng.random() < 0.8

    ids = sorted(rng.sample(range(1, 90), len(sections) + 1))
    if full_document:
        sections.sort(key=lambda s: s["order"])
    else:
        rng.shuffle(sections)
        target = [s for s in sections if s["target"]]
        if target and rng.random() < 0.6:
            sections.remove(target[0])
            sections.insert(0, target[0])
        ids = rng.sample(range(1, 90), len(sections) + 1)

    evidence, locations, distractor_chunks = [], {}, []
    split_extra = []
    id_iter = iter(ids)
    for sec in sections:
        label = section_label(sec["number"], sec["heading"], family)
        page = 1 + sec["order"] // 3
        if sec["target"] and len(sec["sentences"]) >= 2 and rng.random() < 0.25:
            cut = rng.randint(1, len(sec["sentences"]) - 1)
            first = make_chunk(sec["sentences"][:cut], sec["number"], label, f"chunk-{next(id_iter):04d}", page,
                               with_heading=with_heading)
            second = make_chunk(sec["sentences"][cut:], sec["number"], label, f"chunk-{next(id_iter):04d}", page,
                                context=f"continues {label}", start=cut + 1, with_heading=False)
            evidence.append(first)
            split_extra.append(second)
            for i in range(len(sec["sentences"])):
                locations[i] = first if i < cut else second
        else:
            try:
                cid = next(id_iter)
            except StopIteration:
                cid = rng.randint(90, 99)
            chunk = make_chunk(sec["sentences"], sec["number"], label, f"chunk-{cid:04d}", page,
                               with_heading=with_heading)
            evidence.append(chunk)
            if sec["target"]:
                for i in range(len(sec["sentences"])):
                    locations[i] = chunk
            else:
                distractor_chunks.append((chunk, sec))
    # Context chunks come after the matches, as the retriever adds them
    evidence += split_extra
    return evidence, locations, distractor_chunks


def make_query(probe: str, family: str, roles: tuple[str, str], rng: random.Random, section: str | None) -> str:
    template = TEMPLATES[probe]
    if family == "job":
        parties = AuditPlanner.job_parties([])
    else:
        parties = {"customer_role": roles[1], "provider_role": roles[0]}
    return PLANNER._build_probe_query(template, section_name=section if rng.random() < 0.4 else None, parties=parties)


def finding_from(scn: dict, values: dict, locations: dict, rng: random.Random) -> dict:
    out = scn["out"]
    evidence = []
    for i in scn["quote"]:
        chunk = locations[i]
        evidence.append({
            "chunk_id": chunk["chunk_id"],
            "page": page_of(chunk),
            "section": chunk["metadata"]["section"],
            "quote": scn["_sentences"][i],
        })
    asym = scn["asym"]
    return {
        "status": "supported",
        "title": fill(out["title"], values),
        "category": TEMPLATES[scn["probe"]]["category"],
        "finding_type": scn["type"],
        "severity": values.get("severity") or scn["severity"],
        "claim": fill(out["claim"], values),
        "evidence": evidence,
        "reasoning": fill(out["reasoning"], values),
        "recommendation": fill(out["rec"], values),
        "plain_english": fill(out["plain"], values),
        "why_flagged": fill(out["why"], values),
        "suggested_negotiation": fill(out["nego"], values),
        "clause_balance": {
            "is_asymmetric": asym,
            "provider_terms": fill(out["prov"], values),
            "customer_terms": fill(out["cust"], values),
            "asymmetry_summary": fill(out["summary"], values) if asym else "",
        },
        "confidence": rng.choice([0.85, 0.9, 0.9, 0.95]),
    }


def render(scn: dict, rng: random.Random) -> dict | None:
    """One concrete example of a scenario: query, evidence, and the correct answer."""
    roles = rng.choice(FAMILY_ROLES[scn["family"]])
    values = pick_values(scn, rng, roles)
    if values is None:
        return None
    sentences = clause_sentences(scn, values, rng)
    scn = {**scn, "_sentences": sentences}
    evidence, locations, distractor_chunks = build_evidence(scn, scn["probe"], scn["family"], values, rng, sentences)
    section = locations[0]["metadata"]["section"]
    query = make_query(scn["probe"], scn["family"], roles, rng, section)
    if scn["status"] == "supported":
        answer = finding_from(scn, values, locations, rng)
    else:
        answer = {"status": "no_issue", "reasoning": fill(scn["reason"], values)}
    return {"scn": scn, "values": values, "query": query, "evidence": evidence,
            "answer": answer, "distractors": distractor_chunks}


def render_not_found(probe: str, family: str, rng: random.Random) -> dict:
    roles = rng.choice(FAMILY_ROLES[family])
    values = {"P": roles[0], "C": roles[1], "Pl": roles[0].lower()}
    evidence, _, _ = build_evidence(None, probe, family, values, rng, None)
    query = make_query(probe, family, roles, rng, None)
    topic = PROBE_TOPICS[probe]
    headings = ", ".join(sorted({c["metadata"]["section"].split(". ", 1)[-1].lower() for c in evidence})[:4])
    reasoning = rng.choice([
        f"None of the supplied evidence mentions {topic}.",
        f"The evidence covers {headings}, but says nothing about {topic}.",
        f"No clause in the supplied evidence deals with {topic}.",
    ])
    return {"query": query, "evidence": evidence, "answer": {"status": "not_found", "reasoning": reasoning}}


# ---------------------------------------------------------------- skeptic variants

def lower_first(text: str) -> str:
    return text[:1].lower() + text[1:] if text and not text[:2].isupper() else text


def swap_roles(text: str, p: str, c: str) -> str:
    text = re.sub(rf"\b{re.escape(p)}\b", "\x00", text)
    text = re.sub(rf"\b{re.escape(c)}\b", p, text)
    return text.replace("\x00", c)


def locate(quote: str, chunks: list[dict]) -> str:
    """Where a quote really is: "chunk-0060 page 7", or "not found"."""
    flat = " ".join(quote.split())
    for chunk in chunks:
        if flat in " ".join(chunk["text"].split()):
            return f"{chunk['chunk_id']} page {page_of(chunk)}"
    return "not found"


MUTUAL_TEXT = re.compile(r"\b(either|each|both|neither) part(y|ies)\b|\bmutual(ly)?\b|\bboth sides\b", re.I)


def clause_binds(finding: dict) -> str:
    """Whether the quoted clause gives the same right or duty to both parties."""
    quotes = " ".join(e["quote"] for e in finding.get("evidence") or [])
    return "both parties" if MUTUAL_TEXT.search(quotes) else "one party"


def checks(finding: dict, ex: dict, claim_binds: str | None = None, **failed: bool) -> dict:
    """The comparisons the Skeptic writes down BEFORE its verdict. The first Phi-3.5 Skeptic,
    trained to give the verdict first, decided and then made up a reason (a wrong page for a
    correct finding), so the verdict must follow from comparisons already written down.
    Quote locations are not among them: the app's grounding check fixes chunk and page before
    the Skeptic sees a finding. Who the clause binds is: a mutual term described as one-sided
    is the mistake both local models made on the sample contract."""
    binds = clause_binds(finding)
    claimed = claim_binds or binds
    result = {"clause_binds": binds, "claim_binds": claimed}
    for key in ("on_topic", "parties_ok"):
        result[key] = not failed.get(key, False)
    result["mutual_ok"] = binds == claimed
    for key in ("no_added_limit", "severity_ok", "claim_matches_text"):
        result[key] = not failed.get(key, False)
    return result


def verification(verdict: str, reasoning: str, support: list[dict], contradictions: list[str], confidence: float,
                 checked: dict | None = None) -> dict:
    return {
        "status": "verified",
        **({"checks": checked} if checked is not None else {}),
        "verdict": verdict,
        "reasoning": reasoning,
        "supporting_evidence": [{"chunk_id": e["chunk_id"], "page": e["page"], "quote": e["quote"]} for e in support],
        "contradictions": contradictions,
        "confidence": confidence,
    }


def skeptic_variants(ex: dict, rng: random.Random, one_sided: bool = False) -> list[tuple[str, dict, dict]]:
    """(kind, finding shown to the Skeptic, correct review) for one rendered supported example.
    one_sided adds the mutual-term-described-as-one-sided flaw (Skeptic data only, so the
    generator's revision examples, and its scores, stay comparable with earlier runs)."""
    scn, values, finding = ex["scn"], ex["values"], ex["answer"]
    p, c = values["P"], values["C"]
    topic = PROBE_TOPICS[scn["probe"]]
    quotes_text = " ".join(e["quote"] for e in finding["evidence"])
    ids = ", ".join(dict.fromkeys(e["chunk_id"] for e in finding["evidence"]))
    variants = []

    # Correct finding
    reasoning = (
        f"The quotes appear verbatim in {ids} and are about {topic}. They support the claim: {finding['claim']} "
        f"The parties are named correctly, and {finding['severity']} severity is proportionate for this "
        f"{finding['finding_type']}."
    )
    variants.append(("accepted", finding, verification("ACCEPTED", reasoning, finding["evidence"], [], rng.choice([0.85, 0.9, 0.95]), checks(finding, ex))))

    # Reversed parties
    swapped = swap_roles(finding["claim"], p, c)
    if swapped != finding["claim"] and p in finding["claim"] and c in finding["claim"]:
        bad = copy.deepcopy(finding)
        bad["claim"] = swapped
        bad["title"] = swap_roles(finding["title"], p, c)
        reasoning = (
            f"The quotes are real, but the claim reverses the parties. The text says \"{finding['evidence'][0]['quote']}\" "
            f"The claim should read: {finding['claim']}"
        )
        variants.append(("swapped", bad, verification("CORRECTED", reasoning, finding["evidence"], [swapped], 0.9, checks(bad, ex, parties_ok=True))))

    # Invented limit ("sole remedy", "cannot")
    if not SOLE_WORDS.search(quotes_text):
        bad = copy.deepcopy(finding)
        if finding["finding_type"] == "protection":
            added = f"The contract states that this is {c}'s sole and exclusive remedy."
            tail = f" Without that limit the clause remains a protection for {c}."
        else:
            added = f"{c} cannot challenge or negotiate this under any circumstances."
            tail = ""
        bad["claim"] = f"{finding['claim']} {added}"
        reasoning = (
            "The claim adds a limit the contract does not state: none of the quoted text contains "
            f"\"sole\", \"exclusive\", \"cannot\" or words with that meaning. Remove the added sentence.{tail}"
        )
        variants.append(("added_limit", bad, verification("CORRECTED", reasoning, finding["evidence"], [added], 0.85, checks(bad, ex, no_added_limit=True))))

    # Wrong severity
    bad = copy.deepcopy(finding)
    if finding["finding_type"] == "protection":
        bad["finding_type"], bad["severity"] = "risk", rng.choice(["high", "critical"])
        reasoning = (
            f"The quotes are accurate, but the clause binds {p} and gives {c} something it can enforce, so it is a "
            f"protection for {c}, not a {bad['severity']}-severity risk."
        )
    elif finding["severity"] in ("low", "medium"):
        bad["severity"] = "critical"
        reasoning = (
            f"The claim is supported, but critical severity is disproportionate: this is a common, negotiable term, "
            f"not one that could be fatal to the deal. {finding['severity'].capitalize()} severity fits the text."
        )
    elif finding["severity"] == "critical":
        bad["severity"] = "low"
        reasoning = (
            f"The claim is supported, but low severity understates it: the text exposes {c} to one-sided harm that "
            "could be fatal to the deal. Critical severity fits the text."
        )
    else:
        bad["severity"] = "low"
        reasoning = (
            f"The claim is supported, but low severity understates a significant one-sided term {c} should negotiate "
            "before signing. High severity fits the text."
        )
    variants.append(("severity", bad, verification("CORRECTED", reasoning, finding["evidence"], [], 0.85, checks(bad, ex, severity_ok=True))))

    # Wrong page
    first = finding["evidence"][0]
    if isinstance(first["page"], int):
        bad = copy.deepcopy(finding)
        wrong = first["page"] + rng.choice([1, 2, 3])
        bad["evidence"][0]["page"] = wrong
        reasoning = (
            f"The claim is supported, but the first quote is in {first['chunk_id']} on page {first['page']}, not page "
            f"{wrong}. Correct the page number."
        )
        variants.append(("page", bad, verification("CORRECTED", reasoning, finding["evidence"], [], 0.9, checks(bad, ex))))

    # Real quote from a clause on another topic
    if ex["distractors"]:
        chunk, sec = rng.choice(ex["distractors"])
        bad = copy.deepcopy(finding)
        quote = rng.choice(sec["sentences"])
        bad["evidence"] = [{"chunk_id": chunk["chunk_id"], "page": page_of(chunk),
                            "section": chunk["metadata"]["section"], "quote": quote}]
        reasoning = (
            f"The quote appears in the evidence, but it comes from \"{chunk['metadata']['section']}\", which is about "
            f"{sec['topic']}, not {topic}. It does not support the claim that {lower_first(finding['claim'])}"
        )
        variants.append(("off_topic", bad, verification(
            "UNSUPPORTED", reasoning, [], [f"The quote is about {sec['topic']}, not {topic}."], 0.9, checks(bad, ex, on_topic=True))))

    # A claim the text contradicts
    if scn.get("false_claim"):
        bad = copy.deepcopy(finding)
        false_claim = fill(scn["false_claim"], values)
        bad["claim"] = false_claim
        bad["title"] = false_claim.rstrip(".") if len(false_claim) < 90 else finding["title"]
        why = fill(scn["false_why"], values)
        if "sole and exclusive" in false_claim:
            reasoning = (f"The claim adds a limit the text does not state. {why} Without that limit the clause is a "
                         f"protection for {c}.")
            verdict = "CORRECTED"
        else:
            reasoning = f"The evidence contradicts the claim. {why}"
            verdict = "REJECTED"
        failed = {"no_added_limit": True} if verdict == "CORRECTED" else {"claim_matches_text": True}
        # "Only X is bound" against a mutual clause, or "both" against a one-sided one
        if MUTUAL_TEXT.search(false_claim):
            claimed = "both parties"
        elif re.search(r"\bonly\b", false_claim, re.I) and clause_binds(bad) == "both parties":
            claimed = "one party"
        else:
            claimed = None
        variants.append(("contradicted", bad, verification(verdict, reasoning, finding["evidence"], [false_claim], 0.9,
                                                           checks(bad, ex, claim_binds=claimed, **failed))))

    # A mutual term described as binding only one party
    if one_sided and scn.get("one_sided") and clause_binds(finding) == "both parties":
        bad = copy.deepcopy(finding)
        bad["claim"] = fill(scn["one_sided"], values)
        reasoning = (f"The quotes support the substance, but the claim describes a mutual term as one-sided. "
                     f"{fill(scn['one_sided_why'], values)} The claim should read: {finding['claim']}")
        variants.append(("one_sided", bad, verification("CORRECTED", reasoning, finding["evidence"], [bad["claim"]], 0.9,
                                                        checks(bad, ex, claim_binds="one party"))))
    return variants


def paraphrase(quote: str, rng: random.Random) -> str:
    """A near-miss quote, as a model writes when it does not copy exactly."""
    words_ = quote.split()
    choice = rng.random()
    if choice < 0.35 and " shall " in quote:
        return quote.replace(" shall ", " will ", 1)
    if choice < 0.7 and len(words_) > 12:
        cut = rng.randint(4, len(words_) - 6)
        return " ".join(words_[:cut]) + " ... " + " ".join(words_[cut + 3:])
    return re.sub(r"\(\d+\)\s*", "", quote) if "(" in quote else quote.rstrip(".") + " at any time."


# ---------------------------------------------------------------- examples

def chat(system: str, user: str, answer: dict) -> list[dict]:
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
        {"role": "assistant", "content": json.dumps(answer, ensure_ascii=False)},
    ]


def stored_review(review: dict, finding: dict) -> dict:
    """The review as the rebuttal round receives it (VerificationResult.model_dump())."""
    # The app passes on the parsed review, which has no "checks"
    review = {k: v for k, v in review.items() if k != "checks"}
    return {**review, "verifier_model": "local:contract-skeptic",
            "grounding": {"grounded_quotes": len(finding.get("evidence") or []), "ungrounded_quotes": []}}


def build(split: str, n_generator: int, n_skeptic: int, seed: int) -> tuple[list, list]:
    rng = random.Random(seed)
    random.seed(seed)
    pool = [s for s in SCENARIOS if s["holdout"] == (split == "test")]
    supported_pool = [s for s in pool if s["status"] == "supported"]
    no_issue_pool = [s for s in pool if s["status"] == "no_issue"]
    probes_by_family = {}
    for s in SCENARIOS:
        probes_by_family.setdefault(s["family"], set()).add(s["probe"])

    generator, skeptic = [], []
    while len(generator) < n_generator:
        r = rng.random()
        if r < 0.40:
            ex = render(rng.choice(supported_pool), rng)
            if not ex:
                continue
            generator.append({"kind": "finding", "messages": chat(GENERATOR_SYSTEM, generate_prompt(ex["query"], ex["evidence"]), ex["answer"]),
                              "expected": ex["answer"]})
        elif r < 0.55:
            ex = render(rng.choice(no_issue_pool), rng)
            if not ex:
                continue
            generator.append({"kind": "no_issue", "messages": chat(GENERATOR_SYSTEM, generate_prompt(ex["query"], ex["evidence"]), ex["answer"]),
                              "expected": ex["answer"]})
        elif r < 0.70:
            family = rng.choice(list(probes_by_family))
            probe = rng.choice(sorted(probes_by_family[family]))
            ex = render_not_found(probe, family, rng)
            generator.append({"kind": "not_found", "messages": chat(GENERATOR_SYSTEM, generate_prompt(ex["query"], ex["evidence"]), ex["answer"]),
                              "expected": ex["answer"]})
        else:
            # Rebuttal round: fix a flawed finding after the Skeptic's review
            ex = render(rng.choice(supported_pool), rng)
            if not ex:
                continue
            if rng.random() < 0.35:
                bad = copy.deepcopy(ex["answer"])
                ungrounded = [paraphrase(e["quote"], rng) for e in bad["evidence"]]
                bad["evidence"] = []  # quotes not found verbatim are discarded before the review
                review = {
                    "status": "verified", "verdict": "AMBIGUOUS",
                    "reasoning": "None of the quoted evidence could be found verbatim in the retrieved contract text. Quotes must be copied exactly.",
                    "supporting_evidence": [], "contradictions": ungrounded, "confidence": 0.0,
                    "verifier_model": "grounding-check",
                    "grounding": {"grounded_quotes": 0, "ungrounded_quotes": ungrounded},
                }
                kind = "revise_quotes"
            else:
                options = [v for v in skeptic_variants(ex, rng) if v[0] != "accepted"]
                kind_, bad, review = rng.choice(options)
                review = stored_review(review, bad)
                kind = f"revise_{kind_}"
            user = revise_prompt(ex["query"], bad, review, ex["evidence"])
            generator.append({"kind": kind, "messages": chat(GENERATOR_SYSTEM, user, ex["answer"]), "expected": ex["answer"]})

    # Mutual-clause scenarios are few, so they are drawn three times as often
    skeptic_pool = [s for s in supported_pool for _ in range(3 if s.get("one_sided") else 1)]
    while len(skeptic) < n_skeptic:
        ex = render(rng.choice(skeptic_pool), rng)
        if not ex:
            continue
        # No wrong-page flaw: the grounding check corrects chunk and page before the Skeptic runs,
        # and training on it taught the Phi-3.5 Skeptic to invent location errors
        variants = [v for v in skeptic_variants(ex, rng, one_sided=True) if v[0] != "page"]
        flaws = variants[1:]
        # Almost half the reviews are of correct findings, so the Skeptic does not learn to always
        # object (at a third, the first Phi-3.5 Skeptic rejected every correct finding)
        if rng.random() < 0.45 or not flaws:
            kind, finding, review = variants[0]
        elif any(v[0] == "one_sided" for v in flaws) and rng.random() < 0.5:
            kind, finding, review = next(v for v in flaws if v[0] == "one_sided")
        else:
            kind, finding, review = rng.choice(flaws)
        skeptic.append({"kind": kind, "messages": chat(SKEPTIC_SYSTEM, build_prompt(finding, ex["evidence"]), review),
                        "expected": review})
    return generator, skeptic


def write(name: str, rows: list) -> None:
    OUT.mkdir(exist_ok=True)
    with open(OUT / name, "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def main() -> None:
    gen_train, sk_train = build("train", n_generator=640, n_skeptic=720, seed=7)
    gen_test, sk_test = build("test", n_generator=80, n_skeptic=100, seed=1234)
    for name, rows in [("generator_train.jsonl", gen_train), ("skeptic_train.jsonl", sk_train),
                       ("generator_test.jsonl", gen_test), ("skeptic_test.jsonl", sk_test)]:
        write(name, rows)
        kinds = {}
        for r in rows:
            kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
        print(f"{name}: {len(rows)}  {dict(sorted(kinds.items()))}")


if __name__ == "__main__":
    main()
