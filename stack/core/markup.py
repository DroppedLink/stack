"""Parse SSML-like markup tags into TTS segments.

Supported tags:
  [slow]...[/slow]       — speed 0.7
  [fast]...[/fast]       — speed 1.5
  [whisper]...[/whisper] — speed 0.9, cfg_strength 0.5
  [pause:Xs]            — insert X seconds of silence
  [break]               — insert 0.5s silence
"""

import re
from dataclasses import dataclass


@dataclass
class Segment:
    text: str
    speed: float = 1.0
    cfg_strength: float = 2.0
    silence_seconds: float = 0.0


TAG_RE = re.compile(
    r'\[(slow|fast|whisper)\](.*?)\[/\1\]'
    r'|\[pause:([0-9.]+)s\]'
    r'|\[break\]',
    re.DOTALL,
)

PRESETS = {
    "slow": {"speed": 0.7},
    "fast": {"speed": 1.5},
    "whisper": {"speed": 0.9, "cfg_strength": 0.5},
}


def parse_markup(text: str) -> list[Segment]:
    """Parse markup text into a list of Segments with parameter overrides."""
    segments: list[Segment] = []
    last_end = 0

    for m in TAG_RE.finditer(text):
        # Add any text before this match
        before = text[last_end:m.start()].strip()
        if before:
            segments.append(Segment(text=before))

        # Check which group matched
        tag_name = m.group(1)  # slow/fast/whisper
        tagged_text = m.group(2)  # text inside tags
        pause_dur = m.group(3)  # pause duration

        if tag_name and tagged_text:
            preset = PRESETS.get(tag_name, {})
            segments.append(Segment(
                text=tagged_text.strip(),
                speed=preset.get("speed", 1.0),
                cfg_strength=preset.get("cfg_strength", 2.0),
            ))
        elif pause_dur is not None:
            segments.append(Segment(text="", silence_seconds=float(pause_dur)))
        elif m.group(0) == "[break]":
            segments.append(Segment(text="", silence_seconds=0.5))

        last_end = m.end()

    # Remaining text after last tag
    remaining = text[last_end:].strip()
    if remaining:
        segments.append(Segment(text=remaining))

    return segments
