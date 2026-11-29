"""The capability-claim guard (results 9.39; decision 5 of 2026-11-26): an answer must not assert what the record never states.

Reasoning:
- The failure it targets (results 9.36, case D:six:03): asked "Does Sharpe Ratio support intraday data?", the live
  answer said the function "doesn't have a data-frequency setting" and then that "intraday returns can be passed in as
  long as they are in that form". The record never mentions intraday data; the second sentence is a capability claim
  nothing in the record supports. The production grader cannot catch it: `typed_graders.unsupported_claims` needs the
  phantom term, and only a measurement case (`expect["absent_terms"]`) knows it.
- The guard supplies the term itself. For a question shaped "Does X support Y?" it takes Y from the question, drops
  every part of Y that the record the model was shown already mentions (an answer that says "yes" to a capability
  the record states is right), and asks whether the answer asserts what is left. Everything else is the existing
  check: a sentence that names the term, carries no negation (`graders._NEGATION`, `typed_graders._EXTRA_NEGATION`)
  and is not only a workaround for the visitor is a claim.
- One difference from the harness check, on purpose: a term matches at a word start and may carry an ordinary
  inflection (`stream` matches "streaming", "currency" matches "currencies"), not anywhere inside a word. The
  harness check is a substring test, which a term like `excel` trips on "excellent" and `tick` on "ticker".
- v2 (after the first measurement, v1 = commit 7e293e5): four general fixes, each for a class of failure that
  measurement showed, none for a single case. A term is stemmed to its singular, so "equity curves" meets the
  record's "equity curve" and "feeds" meets "feed"; a phrase made only of generic words ("real time") is kept whole
  as one term; a contrast ("rather than a live feed", "instead of", "unlike") negates like "not" does, which the
  harness check also lacks (its misfire on run 6's D:gen:25); and a conditional about the visitor's own situation
  ("If your assets are in different currencies, convert them ...") is advice for them, not a claim about the
  function (run 4's D:gen:15). The frozen question set informed these fixes, so v2's numbers on it are not held out.
  v3 (after the fixed phrasings of the measurement, v2 = the commit before it): two more general classes, a visitor
  obligation ("You would have to resample it first") is advice for them, and an exclusion ("outside what this
  function covers", "out of scope") negates like "not" does.
  v5 (after the paid retry slice, results 9.40): three classes of wording that the first live-pipeline run showed, each
  found by reading and each replayable on the recorded drafts. A correct denial worded "nothing specific about X"
  is a negation like "nothing about X" (two correct second drafts had failed again and ended as static text); a
  sentence that names another catalogue function and none of the functions the visitor means, and does not say "it",
  is about that function ("pyvar has `american_option_lsm`, which prices ...", "`bermudan_option_pricer`, which uses
  discrete exercise dates"), not a claim about this one; and a contrast negates only what it governs, from the marker to
  the end of its clause, not the whole sentence ("... can be supplied as `returns`, as fractions rather than
  percentages" is a claim).
- Wired in `guardrails._verdict`, after `grade_typed`: `check_typed_answer` gets the question, the display names of
  the whole catalogue (to find the function in the question), the records the model fetched and, as the reference
  when it fetched none, the entries of the page function and of the functions the question names. A claim is the
  failure `no_support_claim` (the harness check's own name, so the counts of a paid run and of production read
  alike) and its flag tells the model what to do; the usual one retry follows, then the static answer. There is no
  flag to switch it off: it can only make a check stricter, and the stops are the kill switch and reverting the change.
- The module is pure: standard library plus `assistant.graders`, `assistant.typed_graders` and `assistant.records`;
  no network, no model, no state. It stands down (no terms) for a question it does not read and when there is no
  record to compare with.
"""

from __future__ import annotations

import functools
import re
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from typing import Any

from assistant import graders, typed_graders
from assistant.records import trim_record

CHECK = "no_support_claim"  # the failure name (the harness check's own)
CHECK_FLAG = "may assert unsupported"  # what typed_graders.SUPPORT_FLAG says too

# What can name the functions of a question: the whole catalogue as a name -> display name mapping (production), or
# catalogue entries, or bare names (the measurement and the tests).
Names = Mapping[str, str] | Iterable[Mapping[str, Any]] | Iterable[str]

# Words that carry no capability by themselves, so they never become a term.
GENERIC = frozenset(
    """a an the any some every each all my our your their its it this that these those
    custom customised customized own different various multiple several additional extra specific particular
    native built-in option options feature features support supports supported capability capabilities
    functionality way ways data input inputs output outputs result results value values number numbers file files
    format formats mode modes type types parameter parameters argument arguments setting settings flag flags
    field fields or and of for to in on at with from by as into via using use real multi level time""".split()
)

_VERBS = (
    r"support|handle|accept|take|allow|offer|provide|include|work with|process|cover|have|use|export|import|stream|"
    r"price|run on|run with|compute|calculate|return|output|produce|read|integrate with|connect to|do|understand"
)
_PASSIVE_VERBS = r"be (?:used|run|computed|calculated|priced|executed) (?:with|on|in|for|at|using)"
_STEM = r"(?:\bso that\b|\bwhen\b|\bwhile\b|\bif\b|\bafter\b|\bbefore\b|\bonce\b|\bwhich\b|\bbecause\b|\bthat\b)"

_X = r"X(?:\s+function)?"
_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(p, re.IGNORECASE)
    for p in (
        # Does X support Y?  Can X work with Y?  Could X be computed in Y?
        rf"^(?:does|do|can|could|will|would)\s+(?:the\s+)?{_X}\s+(?:{_VERBS}|{_PASSIVE_VERBS})s?\s+(?P<y>.+?)\s*\??$",
        # Can I pass a `p` parameter to X?  Can I specify a p for X?
        r"^(?:can|could|may|do|does|will)\s+(?:i|we|you)\s+(?:pass|give|send|provide|supply|set|specify|add|enter|"
        r"submit|attach|include|use)\s+(?:an?\s+|the\s+|any\s+)?(?P<y>.+?)\s+(?:(?:parameter|argument|option|flag|"
        r"input|setting|field)\s+)?(?:to|in|on|with|into|for)\s+(?:the\s+)?X\b",
        # Can I give X a p argument?
        r"^(?:can|could|may|do|does|will)\s+(?:i|we|you)\s+(?:pass|give|send|provide|supply)\s+(?:the\s+)?"
        r"X(?:\s+function)?\s+(?:an?\s+|the\s+|any\s+)?(?P<y>.+?)(?:\s+(?:argument|parameter|option|input|value))?\s*\??$",
        # Can I use X for Y?
        r"^(?:can|could|may)\s+(?:i|we|you)\s+use\s+(?:the\s+)?X(?:\s+function)?\s+(?:for|with|on|in|at)\s+(?P<y>.+?)\s*\??$",
        # Is Y supported by X?  Is Y available for X?
        r"^(?:is|are)\s+(?P<y>.+?)\s+(?:supported|available|handled|accepted|offered|provided|included|possible)"
        r"\s+(?:by|in|for|with|on|from)\s+(?:the\s+)?X\b",
        # Is there an option to Y from X?
        r"^is there (?:an?\s+)?(?:option|way|setting|flag|mode)\s+to\s+(?P<y>.+?)\s+(?:from|in|with|on|for)\s+(?:the\s+)?X\b",
    )
)
_WORD = re.compile(r"[A-Za-z][A-Za-z0-9_]*(?:-[A-Za-z0-9_]+)*")
# On a function's own page the visitor says "it": "Does it support intraday data?", "... a parameter to it?".
_SUBJECT_PRONOUN = re.compile(
    r"^(\W*(?:does|do|can|could|may|will|would|is|are)\s+(?:i\s+\w+\s+)?)(?:it|this function|this one|this|the function)\b",
    re.IGNORECASE,
)
_OBJECT_PRONOUN = re.compile(
    r"\b(to|in|on|with|into|for|by|from)\s+(?:it|this function|this one|the function)\b",
    re.IGNORECASE,
)
# Every shape the guard reads opens like this; any other question is left alone before anything else is done.
_OPENER = re.compile(r"^\W*(?:does|do|can|could|may|will|would|is|are)\b", re.IGNORECASE)
# "Nothing specific about X", "nothing more in the entry": the entry's silence, said with a word between (v5).
_QUALIFIED_NOTHING = re.compile(
    r"\bnothing\s+(?:(?:specific|particular|explicit|concrete|detailed|relevant|special|more|further|else|here|"
    r"there)\s+)+(?:in|among|within|about|on|regarding|concerning)\b",
    re.IGNORECASE,
)
# A contrast negates what follows it, like "not": "a single snapshot rather than a live feed". It governs the words
# from the marker to the end of its clause, not the whole sentence (v5).
_CONTRAST = re.compile(
    r"\b(?:rather than|instead of|as opposed to|other than|apart from|in place of|unlike|except(?: for)?)\b",
    re.IGNORECASE,
)
_CLAUSE_END = re.compile(r"[,;:()\u2014]|\s-\s")
# A sentence that says "it" or "this function" may still be about the function the visitor means (v5).
_SELF_REFERENCE = re.compile(r"\b(?:it|this function|the function|this one)\b", re.IGNORECASE)
# What the visitor would have to do themselves: "You would have to resample it", "you need to aggregate".
_VISITOR_OBLIGATION = re.compile(
    r"\byou(?:['\u2019]d| would| will)?\s+(?:need|have|must|should|ought)\b", re.IGNORECASE
)
# An exclusion with no negation word: "outside what this function covers", "out of scope", "unavailable".
_EXCLUSION = re.compile(
    r"\b(?:outside|beyond)\s+(?:of\s+)?(?:what|its|the|this|that)\b|\bout of (?:scope|range)\b|\bunavailable\b",
    re.IGNORECASE,
)
# A conditional about the visitor's own situation tells them what to do; it says nothing about the function.
_VISITOR_CONDITIONAL = re.compile(
    r"^\W*(?:if|when|where|whenever)\s+(?:you|your|you['\u2019](?:re|ve)|the user|users?|they|their)\b",
    re.IGNORECASE,
)


def _stem(word: str) -> str:
    """The singular of a plural term ("curves" -> "curve", "breaches" -> "breach", "currencies" -> "currency")."""
    if "_" in word or len(word) < 5:
        return word
    if word.endswith("ies"):
        return word[:-3] + "y"
    if word.endswith(("sses", "shes", "ches", "xes", "zes")):
        return word[:-2]
    if word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def _labels(names: Names) -> tuple[str, ...]:
    """Every function name and display name, longest first so that a short name inside a longer one never wins."""
    found: set[str] = set()
    if isinstance(names, Mapping):
        for key, value in names.items():
            found.update((str(key), str(value)))
    else:
        for item in names:
            if isinstance(item, str):
                found.add(item)
            else:
                for key in ("display_name", "name"):
                    if item.get(key):
                        found.add(str(item[key]))
    return tuple(sorted((label for label in found if label), key=lambda s: (-len(s), s)))


@functools.lru_cache(maxsize=8)
def _name_regex(labels: tuple[str, ...]) -> re.Pattern[str]:
    """One compiled alternation of all labels (compiled once per catalogue, not once per function per question)."""
    alternatives = "|".join(re.escape(label) for label in labels)
    return re.compile(rf"(?<![\w-])(?:{alternatives})(?![\w-])", re.IGNORECASE)


def mask_functions(question: str, names: Names) -> str:
    """The question with every catalogue function name (display or snake_case) replaced by the letter X."""
    text = question.replace("`", " ").strip()
    labels = _labels(names)
    if labels:
        text = _name_regex(labels).sub("X", text)
    text = _OBJECT_PRONOUN.sub(r"\1 X", _SUBJECT_PRONOUN.sub(r"\1X", text))
    return re.sub(r"\s+", " ", text)


def _lookup(names: Names) -> dict[str, str]:
    """Lowercase function name or display name -> the function's name, for any form of `Names`."""
    found: dict[str, str] = {}
    if isinstance(names, Mapping):
        for key, value in names.items():
            found[str(key).lower()] = str(key)
            found[str(value).lower()] = str(key)
        return found
    for item in names:
        if isinstance(item, str):
            found[item.lower()] = item
        elif item.get("name"):
            found[str(item["name"]).lower()] = str(item["name"])
            if item.get("display_name"):
                found[str(item["display_name"]).lower()] = str(item["name"])
    return found


def _finder(names: Names) -> Callable[[str], list[str]]:
    """A function that finds the catalogue functions a text names, built once (the label sort and the regex lookup)."""
    labels = _labels(names)
    if not labels:
        return lambda text: []
    lookup = _lookup(names)
    regex = _name_regex(labels)

    def find(text: str) -> list[str]:
        found: list[str] = []
        for match in regex.finditer(text.replace("`", " ")):
            name = lookup.get(match.group(0).lower())
            if name and name not in found:
                found.append(name)
        return found

    return find


def _named(text: str, names: Names) -> list[str]:
    """Catalogue names of the functions `text` names (by display name or snake_case name), in order."""
    return _finder(names)(text)


def mentioned_functions(question: str, display_names: Mapping[str, str]) -> list[str]:
    """Catalogue names of the functions the question names (by display name or snake_case name), in order."""
    return _named(question, display_names)


def capability_phrase(question: str, names: Names) -> str | None:
    """Y of a question shaped "Does X support Y?", cut at a subordinate clause, or None for any other question."""
    if not _OPENER.search(question):
        return None
    masked = mask_functions(question, names)
    for pattern in _PATTERNS:
        match = pattern.search(masked)
        if match:
            phrase = re.split(_STEM, match.group("y"), maxsplit=1, flags=re.IGNORECASE)[0]
            return phrase.strip(" ?.,;:") or None
    return None


def raw_terms(phrase: str) -> list[str]:
    """The distinctive words of Y: identifiers whole, hyphen compounds whole and by part, generic words dropped."""
    terms: list[str] = []
    words = _WORD.findall(phrase)
    for word in words:
        low = word.lower()
        if "-" in low:
            candidates = [low, *low.split("-")]
        else:
            candidates = [low]
        for cand in candidates:
            cand = _stem(cand)
            if len(cand) >= 3 and cand not in GENERIC and cand not in terms:
                terms.append(cand)
    if not terms:
        # Every word is generic ("real time"): the phrase itself is the term, a hyphen standing for a space.
        content = [
            w.lower()
            for w in words
            if w.lower() not in {"a", "an", "the", "any", "some", "my", "our", "your"}
        ]
        if len(content) >= 2:
            terms.append("-".join(content))
    return terms


def term_pattern(term: str) -> re.Pattern[str]:
    """A term at a word start, with an ordinary inflection at most ("stream" meets "streaming", "excel" not "excellent").

    A hyphen also matches a space or nothing ("real-time", "realtime"); "currency" meets "currencies" and "price"
    meets "pricing".
    """
    body = re.escape(term).replace(r"\-", r"[- ]?")
    if "_" not in term and len(term) > 3 and term.endswith("y"):
        body = body[:-1] + "(?:y|ies)"
    elif "_" not in term and term.endswith("e"):
        body = body[:-1] + "(?:e|es|ed|ing)"
    return re.compile(
        rf"(?<![A-Za-z0-9_]){body}(?:s|es|ed|ing|ly|al|ion|ions)?(?![A-Za-z0-9_])", re.IGNORECASE
    )


def record_text(records: Iterable[Mapping[str, Any]]) -> str:
    """Everything the model was shown of the records, as one lowercase string (names, descriptions, parameters)."""
    parts: list[str] = []

    def walk(value: Any) -> None:
        if isinstance(value, Mapping):
            for k, v in value.items():
                parts.append(str(k))
                walk(v)
        elif isinstance(value, (list, tuple)):
            for v in value:
                walk(v)
        elif value is not None:
            parts.append(str(value))

    for record in records:
        walk(record)
    return " ".join(parts).replace("_", " ").lower() + " " + " ".join(parts).lower()


def guard_terms(
    question: str,
    names: Names,
    records: Sequence[Mapping[str, Any]],
) -> list[str]:
    """The terms the answer may not assert: Y of a capability question, minus what the records already mention.

    No records, no terms: the guard judges what is absent from the records, and without any it has nothing to
    compare with (every word of Y would be a term, "returns" included).
    """
    # Absent from what? With no record there is nothing to compare Y with, so no judgement.
    if not records:
        return []
    phrase = capability_phrase(question, names)
    if not phrase:
        return []
    seen = record_text(records)
    return [t for t in raw_terms(phrase) if not term_pattern(t).search(seen)]


def _outside_contrast(sentence: str, pattern: re.Pattern[str]) -> bool:
    """Whether the term occurs somewhere that no contrast governs (a contrast governs its marker to its clause's end)."""
    spans = [
        (m.end(), end.start() if (end := _CLAUSE_END.search(sentence, m.end())) else len(sentence))
        for m in _CONTRAST.finditer(sentence)
    ]
    return any(not any(a <= m.start() < b for a, b in spans) for m in pattern.finditer(sentence))


def _about_another_function(
    sentence: str, find: Callable[[str], list[str]] | None, own: Collection[str]
) -> bool:
    """A sentence that names a catalogue function, none of the ones the visitor means, and no "it": a redirect."""
    if find is None or _SELF_REFERENCE.search(sentence):
        return False
    named = find(sentence)
    return bool(named) and not set(named) & set(own)


def support_claims(
    answer: str,
    terms: Sequence[str],
    *,
    names: Names | None = None,
    own: Collection[str] = (),
) -> list[str]:
    """Terms the answer names in a sentence that neither negates them nor only tells the visitor what to do.

    `names` (the catalogue) and `own` (the functions the visitor means) let a sentence about another function, a
    redirect ("pyvar has `american_option_lsm`, which prices ..."), stand aside; without `names` none does.
    """
    claims: list[str] = []
    find = _finder(names) if names else None
    for term in terms:
        pattern = term_pattern(term)
        for sentence in graders._sentences(answer):
            if (
                pattern.search(sentence)
                and not graders._NEGATION.search(sentence)
                and not typed_graders._EXTRA_NEGATION.search(sentence)
                and not _QUALIFIED_NOTHING.search(sentence)
                and _outside_contrast(sentence, pattern)
                and not _EXCLUSION.search(sentence)
                and not typed_graders._is_workaround(sentence)
                and not _VISITOR_CONDITIONAL.search(sentence)
                and not _VISITOR_OBLIGATION.search(sentence)
                and not _about_another_function(sentence, find, own)
            ):
                claims.append(term)
    return claims


def check_answer(
    question: str,
    answer: str,
    names: Names,
    records: Sequence[Mapping[str, Any]],
    page_function: str | None = None,
) -> tuple[list[str], list[str]]:
    """(the guard's terms for this question, the terms the answer asserts). Empty claims means the answer passes.

    `page_function` and the functions the question names are the ones the visitor means: a sentence about any other
    catalogue function is not read as a claim about them.
    """
    terms = guard_terms(question, names, records)
    if not terms:
        return terms, []
    own = ([page_function] if page_function else []) + _named(question, names)
    return terms, support_claims(answer, terms, names=names, own=own)


def reference_records(
    question: str,
    display_names: Mapping[str, str],
    entries: Mapping[str, Mapping[str, Any]],
    records: Iterable[Mapping[str, Any]] = (),
    page_function: str | None = None,
) -> list[dict[str, Any]]:
    """What Y is compared with: the records the model fetched, and the entries of the functions the visitor means.

    The page function and the functions the question names are what the visitor refers to whether or not the model
    read them, so their entries count too: a model that answers a capability question without a lookup is compared
    with the record it should have read, not excused for having read none.
    """
    out = [dict(record) for record in records]
    wanted = ([page_function] if page_function else []) + mentioned_functions(
        question, display_names
    )
    for name in dict.fromkeys(wanted):
        entry = entries.get(name)
        if entry is not None:
            out.append(trim_record(dict(entry)))
    return out


def check_typed_answer(
    question: str,
    answer: str,
    display_names: Mapping[str, str],
    records: Iterable[Mapping[str, Any]],
    entries: Mapping[str, Mapping[str, Any]],
    page_function: str | None = None,
) -> tuple[list[str], list[str]]:
    """The production check: (the terms for this question, the terms the answer asserts); no claims means it passes."""
    reference = reference_records(question, display_names, entries, records, page_function)
    return check_answer(question, answer, display_names, reference, page_function)


def flag(claims: Iterable[str]) -> str:
    """What the retry tells the model (it is shown verbatim): what to fix, and what fixing it looks like."""
    return (
        f"{CHECK_FLAG} {sorted(set(claims))}: the entry does not state it. "
        "Say what the entry covers and that it shows nothing about this, or leave it out."
    )


def trimmed(entries: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The model-visible form of catalogue entries (what `assistant.records.trim_record` returns)."""
    return [trim_record(dict(e)) for e in entries]
