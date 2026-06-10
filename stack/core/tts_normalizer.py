"""Text normalization for TTS synthesis.

Expands abbreviations, numbers, ordinals, currency, percentages, and other
tokens that F5-TTS typically mispronounces. Applied before synthesis so the
model receives natural language input.
"""

import re

# ---------------------------------------------------------------------------
# Abbreviation expansion
# ---------------------------------------------------------------------------

# Title / honorific abbreviations (case-insensitive, require trailing period or word boundary)
_TITLES = {
    "mr": "mister",
    "mrs": "missus",
    "ms": "miss",
    "dr": "doctor",
    "prof": "professor",
    "rev": "reverend",
    "gen": "general",
    "gov": "governor",
    "sgt": "sergeant",
    "lt": "lieutenant",
    "capt": "captain",
    "col": "colonel",
    "adm": "admiral",
    "jr": "junior",
    "sr": "senior",
    "sr": "senior",
    "phd": "doctorate",
    "md": "doctor of medicine",
    "esq": "esquire",
}

# Common word abbreviations
_WORDS = {
    "etc": "etcetera",
    "vs": "versus",
    "approx": "approximately",
    "dept": "department",
    "est": "established",
    "govt": "government",
    "inc": "incorporated",
    "ltd": "limited",
    "corp": "corporation",
    "co": "company",
    "ave": "avenue",
    "blvd": "boulevard",
    "st": "street",
    "rd": "road",
    "dr": "drive",
    "ln": "lane",
    "hwy": "highway",
    "fy": "financial year",
    "q1": "first quarter",
    "q2": "second quarter",
    "q3": "third quarter",
    "q4": "fourth quarter",
    "jan": "january",
    "feb": "february",
    "mar": "march",
    "apr": "april",
    "jun": "june",
    "jul": "july",
    "aug": "august",
    "sep": "september",
    "sept": "september",
    "oct": "october",
    "nov": "november",
    "dec": "december",
    "mon": "monday",
    "tue": "tuesday",
    "tues": "tuesday",
    "wed": "wednesday",
    "thu": "thursday",
    "thur": "thursday",
    "thurs": "thursday",
    "fri": "friday",
    "sat": "saturday",
    "sun": "sunday",
    "asap": "as soon as possible",
    "attn": "attention",
    "re": "regarding",
    "tmp": "temporary",
    "info": "information",
    "admin": "administrator",
    "svc": "service",
    "mgr": "manager",
    "dir": "director",
    "vp": "vice president",
    "ceo": "chief executive officer",
    "cto": "chief technology officer",
    "cfo": "chief financial officer",
    "coo": "chief operating officer",
    "api": "application programming interface",
    "url": "uniform resource locator",
    "cpu": "central processing unit",
    "gpu": "graphics processing unit",
    "ram": "random access memory",
    "ssd": "solid state drive",
    "lan": "local area network",
    "wan": "wide area network",
    "vpn": "virtual private network",
    "dns": "domain name system",
    "ssl": "secure sockets layer",
    "tls": "transport layer security",
    "http": "hypertext transfer protocol",
    "ssh": "secure shell",
    "cli": "command line interface",
    "ui": "user interface",
    "sdk": "software development kit",
    "sso": "single sign on",
    "mfa": "multi factor authentication",
    "stt": "speech to text",
    "tts": "text to speech",
    "llm": "large language model",
    "ai": "artificial intelligence",
    "ml": "machine learning",
    "ops": "operations",
    "devops": "development operations",
    "sre": "site reliability engineering",
    "sl": "service level",
    "slo": "service level objective",
    "sla": "service level agreement",
}

# ---------------------------------------------------------------------------
# Number words
# ---------------------------------------------------------------------------

_ONES = [
    "", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
    "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen",
    "seventeen", "eighteen", "nineteen",
]
_TENS = [
    "", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety",
]
_ORDINALS = {
    1: "first", 2: "second", 3: "third", 4: "fourth", 5: "fifth",
    6: "sixth", 7: "seventh", 8: "eighth", 9: "ninth", 10: "tenth",
    11: "eleventh", 12: "twelfth", 13: "thirteenth", 14: "fourteenth",
    15: "fifteenth", 16: "sixteenth", 17: "seventeenth", 18: "eighteenth",
    19: "nineteenth", 20: "twentieth", 30: "thirtieth", 40: "fortieth",
    50: "fiftieth", 60: "sixtieth", 70: "seventieth", 80: "eightieth",
    90: "ninetieth", 100: "hundredth",
}

# Patterns (compiled once)
_RE_ORDINAL = re.compile(r"\b(\d+)(st|nd|rd|th)\b", re.IGNORECASE)
_RE_CURRENCY_DOLLAR = re.compile(r"\$(\d+(?:,\d{3})*(?:\.\d+)?)(?:\s+(million|billion|trillion))?\b", re.IGNORECASE)
_RE_CURRENCY_EURO = re.compile(r"€(\d+(?:,\d{3})*(?:\.\d+)?)(?:\s+(million|billion|trillion))?\b", re.IGNORECASE)
_RE_CURRENCY_POUND = re.compile(r"£(\d+(?:,\d{3})*(?:\.\d+)?)(?:\s+(million|billion|trillion))?\b", re.IGNORECASE)
_RE_PERCENT = re.compile(r"(\d+(?:\.\d+)?)\s*%")
_RE_DECIMAL = re.compile(r"\b(\d+)\.(\d+)\b")
_RE_YEAR = re.compile(r"\b((?:1[5-9]|20)\d{2})\b")
_RE_BARE_NUMBER = re.compile(r"\b(\d{1,3}(?:,\d{3})+)\b")  # numbers with commas: 1,000
_RE_SMALL_NUMBER = re.compile(r"\b(\d+)\b")


def _number_to_words(n: int) -> str:
    """Convert an integer to English words."""
    if n < 0:
        return "minus " + _number_to_words(-n)
    if n < 20:
        return _ONES[n]
    if n < 100:
        tens, remainder = divmod(n, 10)
        return _TENS[tens] + (" " + _ONES[remainder] if remainder else "")
    if n < 1_000:
        hundreds, remainder = divmod(n, 100)
        rest = _number_to_words(remainder)
        return _ONES[hundreds] + " hundred" + (" and " + rest if rest else "")
    if n < 1_000_000:
        thousands, remainder = divmod(n, 1_000)
        main = _number_to_words(thousands) + " thousand"
        rest = _number_to_words(remainder)
        return main + (" " + rest if rest else "")
    if n < 1_000_000_000:
        millions, remainder = divmod(n, 1_000_000)
        main = _number_to_words(millions) + " million"
        rest = _number_to_words(remainder)
        return main + (" " + rest if rest else "")
    if n < 1_000_000_000_000:
        billions, remainder = divmod(n, 1_000_000_000)
        main = _number_to_words(billions) + " billion"
        rest = _number_to_words(remainder)
        return main + (" " + rest if rest else "")
    return str(n)  # give up on very large numbers


def _ordinal_to_words(n: int) -> str:
    """Convert an integer to an ordinal word."""
    if n in _ORDINALS:
        return _ORDINALS[n]
    if n < 100:
        tens, remainder = divmod(n, 10)
        return _TENS[tens] + (" " + _ORDINALS.get(remainder, _ONES[remainder] + "th") if remainder else "ieth")
    # For larger ordinals, generate "Nth" form
    return _number_to_words(n) + "th"


def _expand_decimal(whole: str, frac: str) -> str:
    """Expand a decimal number: 3.14 → 'three point one four'."""
    whole_words = _number_to_words(int(whole))
    frac_digits = " ".join(_ONES[int(d)] for d in frac)
    return f"{whole_words} point {frac_digits}"


def _expand_number_with_commas(num_str: str) -> str:
    """Expand a number with commas: 1,000,000 → 'one million'."""
    return _number_to_words(int(num_str.replace(",", "")))


# ---------------------------------------------------------------------------
# Main normalizer
# ---------------------------------------------------------------------------

def normalize_for_tts(text: str) -> str:
    """Normalize text for TTS synthesis.

    Expands abbreviations, numbers, ordinals, currency, percentages, and
    other tokens that TTS models typically mispronounce. Preserves overall
    sentence structure and punctuation.
    """
    if not text:
        return text

    # Track positions we've already replaced to avoid double-processing
    replaced_spans = []

    def _overlaps(start, end):
        for rs, re_ in replaced_spans:
            if start < re_ and end > rs:
                return True
        return False

    # 1. Expand currency: $50 → fifty dollars, $50 million → fifty million dollars
    def _replace_currency(match):
        if _overlaps(match.start(), match.end()):
            return match.group(0)
        num_str = match.group(1).replace(",", "")
        scale = match.group(2) or ""  # million/billion/trillion
        val = float(num_str)
        words = _number_to_words(int(val)) if val == int(val) else _expand_decimal(
            num_str.split(".")[0], num_str.split(".")[1]
        )
        prefix = match.group(0)[0]
        suffix = {"$": "dollars", "€": "euros", "£": "pounds"}[prefix]
        if val == 1 and not scale:
            suffix = suffix[:-1]  # dollar, euro, pound
        replaced_spans.append((match.start(), match.end()))
        if scale:
            return f"{words} {scale} {suffix}"
        return f"{words} {suffix}"

    text = _RE_CURRENCY_DOLLAR.sub(_replace_currency, text)
    text = _RE_CURRENCY_EURO.sub(_replace_currency, text)
    text = _RE_CURRENCY_POUND.sub(_replace_currency, text)

    # 2. Expand percentages: 50% → fifty percent
    def _replace_percent(match):
        if _overlaps(match.start(), match.end()):
            return match.group(0)
        num_str = match.group(1)
        val = float(num_str)
        words = _number_to_words(int(val)) if val == int(val) else _expand_decimal(
            num_str.split(".")[0], num_str.split(".")[1]
        )
        replaced_spans.append((match.start(), match.end()))
        return f"{words} percent"

    text = _RE_PERCENT.sub(_replace_percent, text)

    # 3. Expand ordinals: 1st → first, 22nd → twenty second
    def _replace_ordinal(match):
        if _overlaps(match.start(), match.end()):
            return match.group(0)
        n = int(match.group(1))
        replaced_spans.append((match.start(), match.end()))
        return _ordinal_to_words(n)

    text = _RE_ORDINAL.sub(_replace_ordinal, text)

    # 4. Expand numbers with commas: 1,000,000 → one million
    def _replace_comma_number(match):
        if _overlaps(match.start(), match.end()):
            return match.group(0)
        replaced_spans.append((match.start(), match.end()))
        return _expand_number_with_commas(match.group(1))

    text = _RE_BARE_NUMBER.sub(_replace_comma_number, text)

    # 5. Expand decimals: 3.14 → three point one four
    def _replace_decimal(match):
        if _overlaps(match.start(), match.end()):
            return match.group(0)
        replaced_spans.append((match.start(), match.end()))
        return _expand_decimal(match.group(1), match.group(2))

    text = _RE_DECIMAL.sub(_replace_decimal, text)

    # 6. Expand years: 2026 → twenty twenty six (only 1500-2099)
    def _replace_year(match):
        if _overlaps(match.start(), match.end()):
            return match.group(0)
        year = match.group(1)
        century = year[:2]
        rest = year[2:]
        if rest[0] == "0":
            # e.g. 2005 → "two thousand five"
            result = _number_to_words(int(year))
        else:
            # e.g. 2026 → "twenty twenty six"
            result = _number_to_words(int(century)) + " " + _number_to_words(int(rest))
        replaced_spans.append((match.start(), match.end()))
        return result

    text = _RE_YEAR.sub(_replace_year, text)

    # 7. Expand remaining small numbers: 42 → forty two
    def _replace_number(match):
        if _overlaps(match.start(), match.end()):
            return match.group(0)
        n = int(match.group(1))
        if n >= 1500:  # likely a year or ID, skip
            return match.group(0)
        replaced_spans.append((match.start(), match.end()))
        return _number_to_words(n)

    text = _RE_SMALL_NUMBER.sub(_replace_number, text)

    # 8. Expand abbreviations (title-case aware)
    def _expand_abbreviations(text: str) -> str:
        # Titles: "Mr." or "Mr " (with or without period)
        for abbr, expansion in _TITLES.items():
            # Match with optional period, case-insensitive
            pattern = re.compile(
                r"\b" + re.escape(abbr) + r"\.?[\s,]",
                re.IGNORECASE,
            )
            text = pattern.sub(expansion + " ", text)

        # Word abbreviations: only when standalone with optional period
        for abbr, expansion in _WORDS.items():
            # "St." is ambiguous — "St. Mary" = Saint, "Main St." = street
            if abbr == "st":
                # Saint when followed by a capitalized word
                text = re.sub(r"\bSt\.\s+(?=[A-Z])", "saint ", text)
                # Street otherwise (before comma, period, end of line, or lowercase)
                text = re.sub(r"\bSt\.\s*(?=[,.\n]|$)", "street ", text)
                text = re.sub(r"\bSt\.\s+(?=[a-z])", "street ", text)
                continue

            # Skip short abbreviations that are common words (co, etc.)
            # Only match when followed by period or used as standalone token
            if len(abbr) <= 2:
                # Require period or uppercase to disambiguate
                pattern = re.compile(
                    r"\b" + re.escape(abbr) + r"\.(?:\s|$|/)",
                    re.IGNORECASE,
                )
            else:
                pattern = re.compile(
                    r"\b" + re.escape(abbr) + r"\.?(?:\s|$|/)",
                    re.IGNORECASE,
                )
            text = pattern.sub(expansion + " ", text)

        return text

    text = _expand_abbreviations(text)

    # 9. Normalize em/en dashes for predictable phrasing
    # En dash between words/numbers (range): Monday–Friday → Monday to Friday
    text = re.sub(r"(\w)[–—](\w)", r"\1 to \2", text)
    text = re.sub(r"(\d)[–—](\d)", r"\1 to \2", text)
    # Em dashes (—) surrounded by spaces → comma
    text = re.sub(r"\s+[—–]\s+", ", ", text)

    # 10. Clean up double spaces/punctuation from replacements
    text = re.sub(r"  +", " ", text)
    text = re.sub(r"\.\s+\.", ".", text)  # leftover double periods
    text = re.sub(r",\s*,", ",", text)    # double commas

    return text.strip()
