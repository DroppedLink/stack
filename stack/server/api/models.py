from pydantic import BaseModel, Field


class BatchRequest(BaseModel):
    texts: list[str] = Field(
        ..., min_length=1, description="List of texts to synthesize",
    )
    preset_id: str | None = Field(default=None, description="Voice preset ID")
    speed: float = Field(default=1.0, ge=0.5, le=3.0, description="Speech speed (0.5-3.0)")
    cfg_strength: float = Field(default=2.0, ge=0.0, le=10.0, description="How closely to match reference voice")
    nfe_step: int = Field(default=32, ge=1, le=128, description="Quality steps (higher = better but slower)")
    sway_sampling_coef: float = Field(default=-1.0, ge=-2.0, le=2.0, description="Sampling variation coefficient")
    remove_silence: bool = Field(default=False, description="Remove silence from output")
    seed: str = Field(default="", description="Random seed for reproducibility")
    cross_fade_duration: float = Field(default=0.15, ge=0.0, le=1.0, description="Cross-fade duration in seconds")


class MarkupSynthesizeRequest(BaseModel):
    text: str = Field(..., min_length=1, description="Text with markup tags")
    preset_id: str = Field(default="", description="Voice preset ID")
    ref_text: str = Field(default="", description="Reference text matching voice sample")
    nfe_step: int = Field(default=32, ge=1, le=128, description="Quality steps")
    sway_sampling_coef: float = Field(default=-1.0, ge=-2.0, le=2.0, description="Sampling variation coefficient")
    remove_silence: bool = Field(default=False, description="Remove silence from output")
    seed: str = Field(default="", description="Random seed for reproducibility")
    cross_fade_duration: float = Field(default=0.15, ge=0.0, le=1.0, description="Cross-fade duration in seconds")


class DialogueRequest(BaseModel):
    script: str = Field(..., min_length=1, description="Dialogue script. Format: [Speaker]: Their line")
    speaker_presets: dict[str, str] = Field(
        default_factory=dict,
        description="Map of speaker name to voice preset ID",
    )
    nfe_step: int = Field(default=32, ge=1, le=128, description="Quality steps")
    sway_sampling_coef: float = Field(default=-1.0, ge=-2.0, le=2.0, description="Sampling variation coefficient")
    remove_silence: bool = Field(default=False, description="Remove silence from output")
    seed: str = Field(default="", description="Random seed for reproducibility")
    cross_fade_duration: float = Field(default=0.15, ge=0.0, le=1.0, description="Cross-fade duration in seconds")


class CompareRequest(BaseModel):
    text: str = Field(..., min_length=1, description="Text to synthesize for comparison")
    preset_a: str = Field(..., description="First preset ID")
    preset_b: str = Field(..., description="Second preset ID")
    speed: float = Field(default=1.0, ge=0.5, le=3.0, description="Speech speed")
    cfg_strength: float = Field(default=2.0, ge=0.0, le=10.0, description="Voice match strength")
    nfe_step: int = Field(default=32, ge=1, le=128, description="Quality steps")
