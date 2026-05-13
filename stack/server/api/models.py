from pydantic import BaseModel


class BatchRequest(BaseModel):
    texts: list[str]
    preset_id: str | None = None
    speed: float = 1.0
    cfg_strength: float = 2.0
    nfe_step: int = 32
    sway_sampling_coef: float = -1.0
    remove_silence: bool = False
    seed: str = ""
    cross_fade_duration: float = 0.15


class MarkupSynthesizeRequest(BaseModel):
    text: str
    preset_id: str = ""
    ref_text: str = ""
    nfe_step: int = 32
    sway_sampling_coef: float = -1.0
    remove_silence: bool = False
    seed: str = ""
    cross_fade_duration: float = 0.15


class DialogueRequest(BaseModel):
    script: str
    speaker_presets: dict[str, str] = {}
    nfe_step: int = 32
    sway_sampling_coef: float = -1.0
    remove_silence: bool = False
    seed: str = ""
    cross_fade_duration: float = 0.15


class CompareRequest(BaseModel):
    text: str
    preset_a: str
    preset_b: str
    speed: float = 1.0
    cfg_strength: float = 2.0
    nfe_step: int = 32
