"""Colour correction parameters."""
from __future__ import annotations

from dataclasses import dataclass, asdict, fields

#: name -> (label, minimum, maximum, default, tooltip)
CONTROLS = [
    ("exposure", "Exposure", -5.0, 5.0, 0.0, "Overall exposure in stops"),
    ("brightness", "Brightness", -100.0, 100.0, 0.0, "Lifts or lowers midtones"),
    ("contrast", "Contrast", -100.0, 100.0, 0.0, "Tonal separation around midtone"),
    ("highlights", "Highlights", -100.0, 100.0, 0.0, "Recovers or brightens bright tones"),
    ("shadows", "Shadows", -100.0, 100.0, 0.0, "Opens or deepens dark tones"),
    ("whites", "Whites", -100.0, 100.0, 0.0, "White clipping point"),
    ("blacks", "Blacks", -100.0, 100.0, 0.0, "Black clipping point"),
    ("temperature", "Temperature", -100.0, 100.0, 0.0, "Cool to warm colour balance"),
    ("tint", "Tint", -100.0, 100.0, 0.0, "Green to magenta colour balance"),
    ("saturation", "Saturation", -100.0, 100.0, 0.0, "Colour intensity"),
    ("vibrance", "Vibrance", -100.0, 100.0, 0.0, "Saturation weighted to muted colours"),
    ("clarity", "Clarity", -100.0, 100.0, 0.0, "Local contrast"),
    ("sharpness", "Sharpness", 0.0, 100.0, 0.0, "Edge sharpening"),
    ("gamma", "Gamma", 0.2, 3.0, 1.0, "Tone response curve"),
    ("hue", "Hue", -180.0, 180.0, 0.0, "Rotates all colours"),
]

CONTROL_INFO = {name: (label, lo, hi, default, tip) for name, label, lo, hi, default, tip in CONTROLS}


@dataclass
class Adjustments:
    """Non-destructive edit values. All neutral by default."""

    exposure: float = 0.0
    brightness: float = 0.0
    contrast: float = 0.0
    highlights: float = 0.0
    shadows: float = 0.0
    whites: float = 0.0
    blacks: float = 0.0
    temperature: float = 0.0
    tint: float = 0.0
    saturation: float = 0.0
    vibrance: float = 0.0
    clarity: float = 0.0
    sharpness: float = 0.0
    gamma: float = 1.0
    hue: float = 0.0

    def is_neutral(self) -> bool:
        for name, (_l, _lo, _hi, default, _t) in CONTROL_INFO.items():
            if abs(float(getattr(self, name)) - float(default)) > 1e-6:
                return False
        return True

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict | None) -> "Adjustments":
        if not data:
            return cls()
        known = {f.name for f in fields(cls)}
        return cls(**{k: float(v) for k, v in data.items() if k in known})

    def copy(self) -> "Adjustments":
        return Adjustments(**self.to_dict())

    def reset(self) -> None:
        for name, (_l, _lo, _hi, default, _t) in CONTROL_INFO.items():
            setattr(self, name, float(default))
