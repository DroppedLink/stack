"""Lyrics/text preprocessing for music models.

Normalizes lyrics text for consistent music model input.
Handles smart quotes, section headers, whitespace, and annotations.
"""
import logging
import re

logger = logging.getLogger("stack.music")

# Section header patterns - normalize to consistent casing
_SECTION_PATTERNS = [
    (r"\[verse\s*\d*\]", "[Verse]"),
    (r"\[chorus\s*\]", "[Chorus]"),
    (r"\[bridge\s*\]", "[Bridge]"),
    (r"\[intro\s*\]", "[Intro]"),
    (r"\[outro\s*\]", "[Outro]"),
    (r"\[hook\s*\]", "[Hook]"),
    (r"\[pre-?chorus\s*\]", "[Pre-Chorus]"),
    (r"\[post-?chorus\s*\]", "[Post-Chorus]"),
    (r"\[break\s*\]", "[Break]"),
    (r"\[solo\s*\]", "[Solo]"),
    (r"\[drop\s*\]", "[Drop]"),
    (r"\[refrain\s*\]", "[Refrain]"),
    (r"\[instrumental\s*\]", "[Instrumental]"),
]

# Patterns for non-musical annotations to remove
_ANNOTATION_PATTERNS = [
    r"\(director:?[^)]*\)",  # Director notes
    r"\(note:?[^)]*\)",  # General notes
    r"\(n\.b\.\s*[^)]*\)",  # NB annotations
    r"\[director:?[^]]*\]",  # Director notes in brackets
    r"\[note:?[^]]*\]",  # Notes in brackets
]

# Compile regex patterns for efficiency
_COMPILED_SECTION_PATTERNS = [(re.compile(p, re.IGNORECASE), repl) for p, repl in _SECTION_PATTERNS]
_COMPILED_ANNOTATION_PATTERNS = [re.compile(p, re.IGNORECASE) for p in _ANNOTATION_PATTERNS]


def normalize_lyrics(text: str) -> str:
    """Normalize lyrics/text for music generation.

    Performs the following normalizations:
    - Converts smart quotes to straight quotes
    - Standardizes section headers ([Verse], [Chorus], etc.) to consistent casing
    - Removes non-musical annotations (director notes, etc.)
    - Collapses excessive whitespace
    - Normalizes unicode dashes/hyphens
    - Trims trailing whitespace per line

    Args:
        text: Raw lyrics text

    Returns:
        Normalized lyrics text
    """
    if not text:
        return text

    original = text
    lines = text.splitlines()
    normalized_lines = []

    for line in lines:
        # 1. Normalize smart quotes to straight quotes
        line = _normalize_quotes(line)

        # 2. Normalize unicode dashes/em dashes to regular hyphens
        line = _normalize_dashes(line)

        # 3. Standardize section headers
        line = _normalize_sections(line)

        # 4. Remove non-musical annotations
        line = _remove_annotations(line)

        # 5. Trim trailing whitespace
        line = line.rstrip()

        # Skip empty lines that result from annotation removal
        if line or not normalized_lines or normalized_lines[-1]:
            normalized_lines.append(line)

    # Join and collapse excessive blank lines
    result = "\n".join(normalized_lines)

    # Collapse multiple consecutive blank lines to a single blank line
    result = re.sub(r"\n\s*\n\s*\n+", "\n\n", result)

    # Final trim
    result = result.strip()

    if result != original:
        logger.debug("Lyrics normalized: %d chars -> %d chars", len(original), len(result))

    return result


def _normalize_quotes(text: str) -> str:
    """Convert smart quotes to straight quotes."""
    # Smart double quotes
    text = text.replace("“", '"')  # Left double quote
    text = text.replace("”", '"')  # Right double quote
    # Smart single quotes
    text = text.replace("‘", "'")  # Left single quote
    text = text.replace("’", "'")  # Right single quote
    return text


def _normalize_dashes(text: str) -> str:
    """Normalize unicode dashes to regular hyphens."""
    # Em dash (—) -> hyphen
    text = text.replace("—", "-")
    # En dash (–) -> hyphen
    text = text.replace("–", "-")
    # Figure dash (‒) -> hyphen
    text = text.replace("‒", "-")
    # Horizontal bar (―) -> hyphen
    text = text.replace("―", "-")
    return text


def _normalize_sections(text: str) -> str:
    """Standardize section headers to consistent casing."""
    for pattern, replacement in _COMPILED_SECTION_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def _remove_annotations(text: str) -> str:
    """Remove non-musical annotations like director notes."""
    for pattern in _COMPILED_ANNOTATION_PATTERNS:
        text = pattern.sub("", text)
    return text


def extract_sections(text: str) -> dict[str, list[str]]:
    """Extract lyrics by section header.

    Parses lyrics and groups by section (Verse, Chorus, etc.).

    Args:
        text: Normalized lyrics text

    Returns:
        Dict mapping section names to lists of lines
    """
    sections: dict[str, list[str]] = {}
    current_section = "Intro"  # Default section
    sections[current_section] = []

    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue

        # Check if this is a section header
        match = re.match(r"\[([^\]]+)\]", line)
        if match:
            current_section = match.group(1)
            if current_section not in sections:
                sections[current_section] = []
        else:
            sections.setdefault(current_section, []).append(line)

    return sections


def merge_sections(sections: dict[str, list[str]], section_order: list[str] | None = None) -> str:
    """Merge sections back into lyrics text.

    Args:
        sections: Dict of section names to lines
        section_order: Optional list specifying section order

    Returns:
        Merged lyrics text
    """
    if section_order is None:
        # Use insertion order (Python 3.7+)
        section_order = list(sections.keys())

    lines = []
    for section in section_order:
        if section not in sections or not sections[section]:
            continue
        lines.append(f"[{section}]")
        lines.extend(sections[section])
        lines.append("")  # Blank line between sections

    return "\n".join(lines).strip()
