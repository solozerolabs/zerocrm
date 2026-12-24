"""Cold-email copy: the 4-touch sequence + per-lead personalization.

Two layers, matching how Smartlead actually works:
  1. default_sequence() — the CAMPAIGN-level template: 4 touches with widening
     delays and merge tags. Set ONCE on the Smartlead campaign via
     smartlead.set_sequence.
  2. icebreaker_from_hook() — the PER-LEAD variable: one specific researched line
     that fills {{icebreaker}} in touch 1, so every send is un-templatable.

Rules encoded here come from .claude/skills/sid-voice/playbooks/cold-email.md
(the authority) + 2026 copy research: under-80-word touch 1, one claim/one proof/
soft reply-CTA, one small ask (not a sale), same-thread follow-ups that ADD
(never "just following up"), day-0/3/8/18 cadence, breakup last, no links in cold
touches, no open tracking, unsubscribe on every send (a campaign setting).
Anti-slop: no em dashes, no
"leverage/streamline/delve/seamless", no rule-of-three, contractions, lowercase,
short varied sentences. The voice-perfect 1:1 rewrite is the LLM copy step
(icebreaker_fn / the dogfood draft run) that reads the private voice profile.
"""

from __future__ import annotations

import re
from collections import Counter

# widening cadence: day 0, 3, 8, 18 (breakup clusters late per cold-email.md)
_DELAYS = [0, 3, 5, 10]


def default_sequence(config: dict | None = None) -> list[dict]:
    """The 4-touch campaign template. `sender_address` (config) is CAN-SPAM
    required; a missing one renders a loud placeholder so it can't ship unseen.
    No opt-out line in the bodies: Smartlead adds the link from the campaign's
    own unsubscribe text, and {{unsubscribe_link}} in a body renders empty."""
    config = config or {}
    foot = "\n\nSid\n\n" + config.get("sender_address", "[POSTAL ADDRESS REQUIRED]")
    # The wording is what placement tests settled on (2026-12): a sales pitch in
    # touch 1 went to Gmail Spam, this one small ask reached the Inbox.
    steps = [
        {  # touch 1: the opener + one small ask. subject is a per-lead custom field
            "subject": "{{subject_hook}}",
            "body": ("{{icebreaker}}\n\nI could take one small ticket and send back "
                     "the pull request. Want to pick one?"),
        },
        {  # touch 2: same thread, what counts as small
            "subject": "",
            "body": ("Something small is fine, like a broken form or a bug nobody gets "
                     "to. You'd look it over before anything goes live. Is there one on "
                     "your list?"),
        },
        {  # touch 3: same thread, no risk in saying yes
            "subject": "",
            "body": ("If you don't like what I send back, just close it and that's the "
                     "end of it. Would a small bug or a missing test be easier to start "
                     "with?"),
        },
        {  # touch 4: breakup, zero pressure, no link
            "subject": "",
            "body": ("I'll leave it here, {{first_name}}. If a small ticket ever gets "
                     "stuck, reply to this and I'll pick it up."),
        },
    ]
    for i, s in enumerate(steps):
        s["seq_number"] = i + 1
        s["delay_days"] = _DELAYS[i]
        s["body"] += foot
    return steps


_AI_TECH = ("anthropic", "claude", "openai", "vercel", "next.js", "langchain", "react")


def clean_company(name: str | None) -> str:
    """'Cappital - Custom App Development Firm' -> 'Cappital'. Trims the marketing
    suffix so icebreakers and merge tags read like a human wrote the name."""
    if not name:
        return ""
    for sep in (" | ", " – ", " — ", " - ", ", a ", ", A "):
        if sep in name:
            name = name.split(sep)[0]
    return name.strip()


def _usable_keyword(kw: str) -> bool:
    # skip Apollo industry-taxonomy strings ("technology, information & internet")
    return bool(kw) and "," not in kw and "&" not in kw and len(kw.split()) <= 3


_DEV_TERMS = ("develop", "software", "app", "engineering", "code", "devops",
              "modernization", "integration", "cloud", "api", "web design")


def _pick_keyword(ce: dict) -> str | None:
    """First DEV-flavored usable keyword, else first usable. 'inbound marketing'
    never headlines an email about shipping code."""
    kws = [str(k) for k in (ce.get("keywords") or []) if _usable_keyword(str(k))]
    for k in kws:
        if any(t in k.lower() for t in _DEV_TERMS):
            return k
    return kws[0] if kws else None


def icebreaker_from_hook(hook: dict | None, first: str, company: str,
                         candidate: dict | None = None) -> str:
    """The per-lead opener, best available evidence first:
      1. a cited research hook (Slice 2) -> the strongest, freshest line
      2. held enrichment (GitHub probe, tech stack, keywords) -> still specific,
         derived from data we already paid for
      3. a light company line (never a generic compliment) -> the floor
    The LLM copy step (icebreaker_fn) replaces all of this with voice-perfect
    per-lead copy; this deterministic ladder is the floor, not the ceiling."""
    if hook and hook.get("text"):
        line = f"Saw you're {str(hook['text']).strip().rstrip('.')}."
        if not third_person_hits(line, company):  # a hook naming them can't be spliced
            return line
    return _from_enrichment(candidate or {}) or "Been looking at what you ship."


def _from_enrichment(candidate: dict) -> str | None:
    ce = candidate.get("company_enrichment") or {}
    gh = ce.get("github") or {}
    if gh.get("found") and gh.get("top_languages"):
        return (f"Saw your GitHub, {gh.get('public_repos')} public repos, "
                f"mostly {gh['top_languages'][0]}.")
    techs = [t for t in (ce.get("technologies") or [])
             if any(k in str(t).lower() for k in _AI_TECH)]
    if techs:
        return f"Saw you build on {techs[0]}."
    kw = _pick_keyword(ce)
    if kw:
        return f"Saw you do {kw.lower()} for clients."
    return None


def subject_hook(candidate: dict, company: str) -> str:
    """Per-lead subject: a lowercase '[their-thing]' noun phrase (the 2026 winner),
    never empty (we fill the custom field at enroll, so no blank-subject risk)."""
    ce = (candidate or {}).get("company_enrichment") or {}
    techs = [t for t in (ce.get("technologies") or [])
             if any(k in str(t).lower() for k in _AI_TECH)]
    if techs:
        return f"your {str(techs[0]).lower()} builds"
    kw = _pick_keyword(ce)
    if kw:
        return f"your {kw.lower()} work"
    return f"{(clean_company(company) or 'your shop').lower()} + agents"


def warm_reply(first: str, config: dict | None = None, rules: list[str] | None = None) -> dict:
    """The apex (sid@syndai.ai) reply to an INTERESTED prospect. Sent same-thread
    from the human lane after a positive reply — so links are allowed here (unlike
    the cold sequence). Leads with the zero-friction path (send the receipt, no
    call), offers two plain-text windows + the booking link as the fallback. The
    `rules` (active learned rules) feed the LLM rewrite seam; the deterministic
    body below is the floor. booking_url unset -> loud placeholder."""
    config = config or {}
    booking = config.get("booking_url", "[BOOKING LINK REQUIRED]")
    site = config.get("site_url", "syndai.ai")
    body = (
        f"Thanks {first or 'there'}. Quickest path: point me at one repo and I'll "
        f"run it and send back the PR. No call needed, you'll see a real result.\n\n"
        f"If you'd rather talk it through first, I'm open Thursday or Friday "
        f"afternoon PT, or grab a time here: {booking}\n\n"
        f"More at {site} whenever you want it.\n\nSid"
    )
    return {"subject": "", "body": body}  # same-thread reply


# --- rendering --------------------------------------------------------------
def render_preview(step: dict, lead: dict) -> dict:
    """Fill merge tags + collapse spintax to the first option so the digest shows
    the ACTUAL first email the prospect would get. Preview only."""
    subj = _fill(step.get("subject") or "", lead)
    body = _fill(step.get("body") or "", lead)
    return {"subject": subj or "(same thread)", "body": body}


def _fill(text: str, lead: dict) -> str:
    out = _despin(text)
    for tag in ("first_name", "company_name", "icebreaker", "subject_hook"):
        out = out.replace("{{" + tag + "}}", str(lead.get(tag) or "").strip())
    return out


def _despin(text: str) -> str:
    """{a|b|c} -> a (first option). Non-nested; runs left to right."""
    return re.sub(r"\{([^{}|]+(?:\|[^{}|]+)+)\}", lambda m: m.group(1).split("|")[0], text)


# --- Smartlead API payload --------------------------------------------------
def to_smartlead(steps: list[dict]) -> dict:
    """Map to the /campaigns/{id}/sequences shape, VERIFIED live 2026-08-09:
    flat single-variant steps (seq_number + seq_delay_details + subject +
    email_body). The API rejects a `variants` array; per-send variation comes
    from inline spintax, not A/B variants (add seq_variants only when actually
    A/B testing). Blank subject on a follow-up = same-thread reply."""
    return {
        "sequences": [
            {
                "seq_number": s["seq_number"],
                "seq_delay_details": {"delay_in_days": s["delay_days"]},
                "subject": s.get("subject") or "",
                "email_body": s["body"],
            }
            for s in steps
        ]
    }


# --- anti-slop guard (used by tests; also handy at draft time) ---------------
_SLOP = ["—", "–", "leverage", "streamline", "delve", "seamless", "robust",
         "elevate", "unlock", "cutting-edge", "hope this finds you well",
         "just following up", "circling back", "i came across", "i noticed you"]


def slop_hits(text: str) -> list[str]:
    low = text.lower()
    return [w for w in _SLOP if w in low]


# --- draft-copy linter (the structural gate) --------------------------------
# One deterministic validator, enforced at THREE layers so a bad line can't ship:
#   1. write time  — copy_llm rejects/repairs LLM output that fails this
#   2. draft time  — build_enroll_payload falls back to the clean floor on a fail
#   3. a gate      — `zerocrm lint-drafts` + tests scan stored drafts / templates
# Tone (condescension) is primarily a PROMPT control; the tells below are the
# few high-precision ones worth a hard fail. Everything else lives in the prompt.
_CONDESCENSION = ["feels backwards", "duct tape", "in 2025", "in 2026",
                  "no cdn", "amateur", "sloppy", "you should", "obviously"]
_MAX_ICEBREAKER = 200


def strip_leading_name(text: str, first: str) -> str:
    """'edgar, saw acme...' -> 'saw acme...'. The icebreaker is not a greeting;
    the sequence handles the name. Repairs the common LLM name-leak in place."""
    if not (text and first):
        return text
    m = re.match(rf"\s*{re.escape(first)}\s*[,:\-]\s*", text, re.IGNORECASE)
    return text[m.end():] if m else text


def _links(text: str) -> bool:
    low = text.lower()
    return "http://" in low or "https://" in low or "www." in low


# The reader IS the company: an opener that names it or says "they" reads as a
# mail merge. `them` is left out, it usually means tickets or clients.
_THIRD_PERSON = re.compile(
    r"\b(?:they|they're|their(?! own\b)|someone there)\b"
    r"|^\s*(?:a|an|the|this)\s+(?:[\w-]+\s+){0,4}(?:shop|agency|company|firm|studio|team)\b",
    re.IGNORECASE)


def third_person_hits(text: str, company: str = "") -> list[str]:
    hits = [m.group(0).strip() for m in _THIRD_PERSON.finditer(text.replace("\u2019", "'"))]
    name = re.sub(r",?\s+(?:inc|llc|ltd|corp|gmbh)\.?$", "", clean_company(company), flags=re.IGNORECASE)
    if name and re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text, re.IGNORECASE):
        hits.append(name)
    return hits


def lint_copy(subject: str, icebreaker: str, first: str = "", company: str = "") -> list[str]:
    """COLD per-lead icebreaker+subject rules (strict): short, no greeting, no
    links. Empty list == clean. Shared by the write-time guard, the draft-time
    fallback, and the lint-drafts gate."""
    v: list[str] = []
    ice = (icebreaker or "").strip()
    subj = (subject or "").strip()
    if not ice:
        v.append("empty icebreaker")
    if not subj:
        v.append("empty subject")
    if len(ice) > _MAX_ICEBREAKER:
        v.append(f"icebreaker too long ({len(ice)} > {_MAX_ICEBREAKER})")
    for s in slop_hits(ice) + slop_hits(subj):
        v.append(f"slop: {s!r}")
    if first and re.match(rf"\s*{re.escape(first)}\s*[,:\-]", ice, re.IGNORECASE):
        v.append(f"opens with the lead's name ({first!r})")
    for hit in third_person_hits(ice, company):
        v.append(f"third person: {hit!r}")
    low = ice.lower()
    for tell in _CONDESCENSION:
        if tell in low:
            v.append(f"condescension tell: {tell!r}")
    if _links(ice):
        v.append("link in cold copy")  # links belong in the WARM reply only
    return v


_MIN_BATCH = 5  # in a smaller batch, a chance match between two lines is already "most"


def phrases(text: str) -> set[str]:
    """Every two-word phrase in the text, lowercased."""
    words = re.findall(r"[a-z0-9']+", (text or "").lower().replace("\u2019", "'"))
    return {" ".join(pair) for pair in zip(words, words[1:])}


def shared_phrases(icebreakers: list[str]) -> set[str]:
    """Two-word phrases found in more than half of a batch of openers. Each line
    can pass lint_copy alone and the batch still read as one template, which is
    what mail filters match on."""
    if len(icebreakers) < _MIN_BATCH:
        return set()
    seen: Counter[str] = Counter()
    for ice in icebreakers:
        seen.update(phrases(ice))
    return {p for p, n in seen.items() if n > len(icebreakers) / 2}


def lint_warm(body: str) -> list[str]:
    """WARM apex-reply rules (loose): links + a name greeting are ALLOWED here
    (unlike cold); only slop and emptiness fail. Placeholders that must be filled
    ([BOOKING LINK REQUIRED]) also fail so a template never sends unseen."""
    v: list[str] = []
    b = (body or "").strip()
    if not b:
        v.append("empty body")
    for s in slop_hits(b):
        v.append(f"slop: {s!r}")
    if "REQUIRED]" in b:
        v.append("unfilled placeholder")
    return v
