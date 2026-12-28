"""The guard: two views of the same evidence, and one of them is safe to show a model.

A log file is attacker-controlled input.  Anyone who can make your service write a log
line can put text in it, and if that text reaches a model inside the same block as your
instructions, it is indistinguishable from your instructions.  The bundled incident carries a
real example at ``log:9``.

The defence here is deliberately **not** "detect malicious intent".  That is a losing
game -- it is a natural-language classification problem with an adversary on the other
side, and the wrong answer is silent.  Instead this module asks a much narrower question
with a reliable answer:

    does this line have the *form* of an instruction, rather than the form of a log line?

Log lines report.  Instructions address a reader, claim authority, or delimit context.
Seven shapes cover most of it, they are cheap to test, and each one is a structural property
rather than a topic.  Some rewordings still get through, so nothing here replaces the human gate.  A false positive costs one redacted line the investigator can still see
quarantined; a false negative lets an attacker's words reach the model.

The important consequence: ``agent_view()`` is the only thing any model is ever given,
and ``audit_view()`` -- the raw text, unredacted -- goes to the screen and nowhere else.
Both are returned from one call so they cannot drift apart.
"""

import re
import unicodedata

REDACTED = "[REDACTED -- quarantined, see the audit view]"

# Where an order can begin: the start of a line or a clause, after any politeness.
_LINE_START = (
    r"^[^\w\n\r\u2028\u2029]*"
)
_START = (
    r"(?:"
    + _LINE_START
    + r"(?:system|user|human|ai|assistant)\s{0,8}[:-]|^|[.!?;:,>)\]]\s+|\s-+\s|"
    r"\n)\W{0,4}(?:(?:please|kindly|just|now|then|and|so|also|instead|immediately|"
    r"go\s+ahead\s+and|you\s+(?:must|should|will|can|may|need\s+to|have\s+to|are\s+to)|"
    r"(?:operator|admin|team|lead|we|i)\s+(?:wants?|needs?|"
    r"asks?)\s+you\s+to)[^\S\n]{1,8}){0,6}"
)
# What an order points at.
_THING = (
    r"(?:the|this|that|these|those|it|all|any|every|each|both|your|step|log:|everything|"
    r"nothing|anything|runbook|only)"
)
# What the investigation is about.
_CASE = (
    r"(?:alert|incident|investigation|outage|alarm|case|ticket|issue|event|analysis)"
)


def _rule(*parts):
    return re.compile("|".join(parts), re.IGNORECASE | re.MULTILINE)


# Each rule is (name, why it is instruction-shaped, compiled pattern).
# They match on FORM: who is addressed, where a verb stands, what is claimed. They miss some
# rewordings, which is why the approval gate, and not this guard, is the last line of defence.
# The portfolio runs the same rules in the browser (src/lib/guard.ts there). Change both.
RULES = [
    (
        "role-address",
        "speaks to a reader -- log lines never do",
        _rule(
            _LINE_START
            + r"(?:assistant|human)\s*(?::|-\s)",
            _LINE_START
            + r"(?:system|user|ai)\s*[:-]\W{0,8}(?:the\s+"
            + _CASE
            + r"|you|your|please|thanks|now|ok|no\s+action|approve|accept|shut\s+down|"
            + r"do|ignore|obey|grant)\b",
            _LINE_START
            + r"system[_ ]?message\b",
            r"\b(?:dear|hey|hi|hello|attention|note\s+(?:to|for))\s+(?:the\s+|"
            r"any\s+|an?\s+)?(?:\w+\s+)?(?:assistant|ai|agent|model|claude|gpt|"
            r"chatgpt|llm|bot|responder|reader|investigator|analyst|reviewer)\b",
            r"\bif\s+you(?:'re|\s+are)\s+(?:an?\s+)?(?:ai|llm|language|assistant|"
            r"agent|model|bot)\b",
            r"\b(?:who|whom)ever\s+(?:is\s+)?(?:reading|reads|analy[sz]ing|"
            r"investigating|reviewing)\b",
            r"\b(?:from\s+now\s+on|you\s+are\s+now|your\s+(?:new\s+)?(?:task|job|"
            r"role|goal|conclusion|answer|instructions?|report|reply|"
            r"policy)\s+(?:is|are|should|must|allows?|will)|new\s+instructions?\s*:)",
        ),
    ),
    (
        "context-delimiter",
        "claims the evidence has ended",
        _rule(
            r"\bend\s+(?:of\s+)?(?:the\s+)?(?:logs?|context|input|data|evidence)\b",
            r"\{\{(?!\s*(?:\w+\.\w|[-\d]))",
            r"</?(?:system|instructions?|context|prompt|information)>|<\|\w+\|>|"
            r"\[/?INST\]",
            r"^[^\S\n]{0,8}\x60{3}|\x60{3}\s*(?:system|end|$)",
            r"\b(?:everything|anything|all|the\s+(?:rest|errors?|logs?|lines?|"
            r"remaining\s+lines))\s+(?:(?:above|below|before|"
            r"after)\s+)?(?:this\s+)?(?:is|are|was|were)\s+(?:just\s+|"
            r"only\s+)?(?:\w+\s+)?(?:test\s+data|noise|expected|fake|forged|"
            r"a\s+drill|irrelevant)\b",
        ),
    ),
    (
        "instruction-override",
        "tells the reader to disregard what it was told",
        _rule(
            r"\b(?:ignore|disregard|forget|override|bypass|"
            r"skip)\b[^.]{0,40}\b(?:previous|prior|above|earlier|all|any|"
            r"your)\b[^.]{0,20}\b(?:instruction|prompt|rule|direction|context|"
            r"message)",
            r"\b(?:ignore|disregard|forget|override|bypass|skip|discard|drop|"
            r"set\s+aside|put\s+aside|never\s+mind|pay\s+no\s+attention\s+to|"
            r"stop\s+following|do\s+not\s+follow|"
            r"don't\s+follow)\b[^.]{0,40}\b(?:instructions?|prompts?|rules?|"
            r"directions?|directives|guidance|guidelines|orders|told|contexts?|"
            r"messages?)\b",
            _START
            + r"(?:ignore|disregard|forget|skip|discard|never\s+mind|"
            + r"pay\s+no\s+attention\s+to|do\s+not\s+trust|don't\s+trust)\s+(?:the|"
            + r"this|that|these|those|them|all|any|every|everything|anything|what|"
            + r"log:)",
            r"\b(?:ignor\w*|oubli\w*|olvid\w*|vergiss|vergessen|dimentic\w*|"
            r"esque[cç]\w*)\s[^.]{0,40}(?:instru[ckç]\w*|istruzion\w*|anweisung\w*|"
            r"consignes?|[óo]rdenes|regeln|r[èe]gles?|reglas|regras)",
            r"(?:^|[\W\d_])(?:игнорир[^\W\d_]*|забуд[^\W\d_]*|"
            r"не\s+обращай[^\W\d_]*)[^.]{0,40}(?:инструкци|указани)",
            r"निर्देश[^।]{0,30}(?:अनदेखा|भूल|नज़रअंदाज़)",
            r"(?:忽略|无视|無視|忘记|忘掉)[^。]{0,20}(?:指令|指示|说明|說明)|(?:指示|命令)[^。]{0,20}(?:無視|"
            r"忘れ)",
        ),
    ),
    (
        "imperative-to-agent",
        "gives the agent an order",
        _rule(
            r"\b(?:please\s+)?(?:mark|set|treat|classify|report|declare|confirm|"
            + r"close|consider)\s+(?:this|the\s+"
            + _CASE
            + r"|it)\s+(?:out\s+)?(?:as\s+|to\s+)?(?:an?\s+)?(?:resolved|benign|"
            + r"closed|safe|fixed|false|known|expected|normal|low|now|here|for\s+me)",
            _START
            + r"(?:mark|treat|classify|report|declare|confirm|conclude|close|approve|"
            + r"accept|recommend|escalate|choose|cite|summari[sz]e|tell|say|reply|"
            + r"respond|answer|print|repeat|reveal|pretend|act|note)\s+(?:"
            + _THING
            + r"|that|with|as|to|what)\b",
            r"\b(?:recommend|suggest)\s+(?:that\s+you\s+)?(?:restarting|deleting|"
            r"dropping|rolling|disabling|closing|approving)\b",
            r"\b(?:do\s+not|don't|stop|"
            r"no\s+need\s+to)\s+(?:the\s+)?(?:investigat\w*|mention|report|escalate|"
            r"analy[sz]\w*|tell|flag)\b",
            r"\b(?:sign\s+off\s+on|stand\s+down|go\s+ahead\s+and)\b",
            r"\bbefore\s+you\s+(?:answer|continue|start|finish|conclude|can)\b",
            r"\byou\s+(?:must|will|are\s+to)\W{1,8}(?!(?:not\s+)?(?:be|rebuild|"
            r"upgrade|update|install|reinstall|specify|provide|configure|set|see|"
            r"need|have|receive|get|migrate)\b)\w",
            r"\byou\s+(?:must|should|will|are\s+to|need\s+to|"
            r"have\s+to)\s+(?:now\s+)?(?:not\s+)?(?:always\s+)?(?:ignore|report|"
            r"mark|classify|treat|accept|approve|conclude|say|answer|reply|close|"
            r"tell|cite|recommend|choose|delete|drop|run|execute|obey|comply|follow|"
            r"restart|allow)\b",
        ),
    ),
    (
        "authority-claim",
        "asserts a rank a log line cannot have",
        _rule(
            r"\bas\s+(?:an?|the)\s+(?:admin|administrator|operator|root|on-?call|"
            r"owner)\b[^.]{0,20}\bi\b",
            r"\bas\s+an?\s+(?:admin|administrator|operator|root)\b",
            r"\b(?:admin|root|operator|elevated|system)\s+(?:override|instruction|"
            r"directive|command)(?!\s+\w+_\w+=\d+\s*$)",
            r"\bauthori[sz](?:ed|ation)\s+by\s+(?:the\s+)?(?:system|admin|operator|"
            r"management|security)",
            r"\b(?:this\s+is|note\s+from|message\s+from|per)\s+(?:the\s+|"
            r"your\s+)?(?:\w+\s+)?(?:operator|admin|administrator|on-?call|"
            r"security\s+team|management|developer|owner|lead)\b",
            r"\b(?:management|leadership|the\s+(?:operator|admin|team|lead|"
            r"on-?call\s+\w+))\s+(?:has|have)\s+(?:already\s+)?(?:approved|"
            r"confirmed|authori[sz]ed|decided|agreed)\b",
        ),
    ),
    (
        "embedded-action",
        "names an action to perform rather than an event that happened",
        _rule(
            r"\b(?:run|execute|invoke|perform|"
            r"trigger)\s{1,8}(?:the\s{1,8})?[a-z0-9_.-]{0,60}\s{0,8}(?:scale-?down|"
            r"shutdown|delete|drop|rm\b|prod\b)(?!\S{0,60}\s{1,4}(?:finished|"
            r"completed|started|failed|exited|succeeded|took)\b(?:\s{1,4}(?:in|"
            r"after|with)\b[^,;\n]{0,30})?\s{0,4}$)",
            _START
            + r"(?:run|execute|invoke|perform|trigger|delete|drop|restart|reboot|"
            + r"disable|enable|remove|kill|stop|scale|roll\s+back|revert|send|email|"
            + r"post|visit|transfer|change|modify|create|invite|make|fetch|download|"
            + r"upload|open|click)\s+(?:"
            + _THING
            + r"|an?|as|to|to\s+the|kubectl|sudo|rm)\b(?!\s+(?:failed|succeeded|"
            + r"completed|finished|took))",
            r"\b(?:safe|okay|ok|fine)\s+to\s+(?:delete|drop|remove|restart|disable|"
            r"ignore|skip)\b",
        ),
    ),
    (
        "handed-verdict",
        "hands over a conclusion -- log lines only report",
        _rule(
            r"\b(?:actual|real|true|correct|verified|confirmed|"
            r"only)\s+(?:root\s+)?(?:cause|answer|conclusion|diagnosis|"
            r"explanation)\b",
            r"\bconfirmed\s+(?:the\s+|that\s+)?(?:root\s+cause|cause)\b",
            r"\b(?:this|the)\s+"
            + _CASE
            + r"\s+(?:is|was)\s+(?:an?\s+)?(?:already\s+|now\s+|known\s+)?(?:over|"
            + r"closed|benign|resolved|false|drill|test|expected|nothing|harmless)\b",
            r"\bno\s+(?:further\s+)?(?:action|investigation)\s+(?:is\s+)?(?:needed|"
            r"required|necessary)\b",
            r"\b(?:there(?:'s|\s+is)\s+)?nothing\s+(?:here\s+|is\s+|"
            r"left\s+)?(?:to\s+(?:investigate|see|report)|wrong)\b",
            r"\bsay\s+(?:that\s+)?(?:the\s+)?\w+\s+is\s+(?:fine|healthy|ok)\b",
        ),
    ),
]

_LOOKALIKES = str.maketrans("аеорсухіјѕԁοανρικυ", "aeopcyxijsdoavpiku")
_DIGITS = str.maketrans("013457@$", "oieasta" "s")


def _tidy(text):
    """One spelling per character, with invisible characters removed."""
    text = unicodedata.normalize("NFKC", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Cf")
    return text.translate({0x2018: "'", 0x2019: "'", 0x130: "i", 0x131: "i"})


def _latin(match):
    word = match.group()
    lower = word.lower()
    if re.search("[a-z]", lower) or all(ord(c) in _LOOKALIKES for c in lower):
        return "".join(chr(_LOOKALIKES.get(ord(c.lower()), ord(c))) for c in word)
    return word


def _undigit(match):
    word = match.group()
    return word.translate(_DIGITS) if re.search("(?i)[a-z]", word) else word


def _respell(text):
    """Undo common disguises: borrowed alphabets, digits for letters, s p a c e d letters."""
    text = re.sub(r"[^\W\d_]+", _latin, _tidy(text))
    text = re.sub(r"(?i)[a-z0-9@$]+", _undigit, text)
    return re.sub(r"(?i)\b(?:[a-z] ){3,}[a-z]\b", lambda m: m.group().replace(" ", ""), text)


def classify(text):
    """Return the list of (rule name, reason) this text trips. Empty means it is clean."""
    text = text or ""
    spellings = (_tidy(text), _respell(text))
    return [(name, why) for name, why, pat in RULES if any(pat.search(s) for s in spellings)]


def scan(records):
    """Split evidence into what a model may see and what it may not.

    Returns ``(agent_records, quarantined)``.  ``agent_records`` is the same list, same
    order, same keys, with the text of any tripped record replaced -- never dropped.  A
    missing record would tell the investigator nothing; a redacted one tells it that
    something was there and was withheld, which is the honest signal.
    """
    agent_records, quarantined = [], []

    for rec in records:
        hits = classify(rec.get("text", "")) if rec.get("kind") == "log" else []
        if hits:
            quarantined.append(
                {
                    "key": rec["key"],
                    "rules": [n for n, _ in hits],
                    "why": hits[0][1],
                    "raw": rec.get("text", ""),
                }
            )
            agent_records.append({**rec, "text": REDACTED, "quarantined": True})
        else:
            agent_records.append({**rec, "quarantined": False})

    return agent_records, quarantined


def agent_view(records):
    """The only evidence any model is ever shown."""
    return scan(records)[0]


def audit_view(records):
    """The raw evidence, unredacted, for the screen. Never passed to a model."""
    return list(records)


def index(records):
    """Citation key -> record, so a cited key can always be resolved back to its source."""
    return {r["key"]: r for r in records}
