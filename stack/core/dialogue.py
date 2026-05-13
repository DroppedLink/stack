"""Parse multi-speaker dialogue scripts.

Format:
    [Speaker Name]: Their dialogue line here.
    [Another Speaker]: Their response here.

Lines not matching this pattern are ignored (treated as stage directions).
"""

import re
from dataclasses import dataclass


@dataclass
class DialogueLine:
    speaker: str
    text: str
    line_number: int


LINE_RE = re.compile(r"^\[([^\]]+)\]\s*:\s*(.+)$", re.MULTILINE)


def parse_dialogue(script: str) -> list[DialogueLine]:
    """Parse a dialogue script into lines with speaker names."""
    lines = []
    for i, m in enumerate(LINE_RE.finditer(script)):
        lines.append(DialogueLine(
            speaker=m.group(1).strip(),
            text=m.group(2).strip(),
            line_number=i,
        ))
    return lines


def detect_speakers(lines: list[DialogueLine]) -> list[str]:
    """Get unique speakers in order of first appearance."""
    seen: set[str] = set()
    speakers: list[str] = []
    for line in lines:
        if line.speaker not in seen:
            seen.add(line.speaker)
            speakers.append(line.speaker)
    return speakers
