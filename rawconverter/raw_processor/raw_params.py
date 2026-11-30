"""RAW development parameters."""
from __future__ import annotations

from dataclasses import dataclass, asdict, field, fields

WB_CAMERA = "camera"
WB_AUTO = "auto"
WB_CUSTOM = "custom"
WB_MODES = [WB_CAMERA, WB_AUTO, WB_CUSTOM]
WB_LABELS = {
    WB_CAMERA: "Camera white balance",
    WB_AUTO: "Auto white balance",
    WB_CUSTOM: "Custom white balance",
}

DEMOSAIC_ALGORITHMS = ["linear", "vng", "ppg", "ahd", "dcb", "dht", "aahd"]
DEMOSAIC_LABELS = {
    "linear": "Linear (fastest)",
    "vng": "VNG",
    "ppg": "PPG",
    "ahd": "AHD (balanced)",
    "dcb": "DCB",
    "dht": "DHT (highest)",
    "aahd": "AAHD",
}

COLOR_SPACES = ["sRGB", "Adobe RGB", "Wide Gamut RGB", "ProPhoto RGB", "XYZ", "Raw"]

HIGHLIGHT_MODES = ["clip", "unclip", "blend", "rebuild"]
HIGHLIGHT_LABELS = {
    "clip": "Clip highlights",
    "unclip": "Keep unclipped",
    "blend": "Blend (recover)",
    "rebuild": "Rebuild (strong recovery)",
}


@dataclass
class RawSettings:
    """RAW decoding options. Defaults mirror a neutral camera-like rendering."""

    white_balance: str = WB_CAMERA
    wb_red: float = 1.0           # custom white balance red multiplier
    wb_blue: float = 1.0          # custom white balance blue multiplier
    exposure_ev: float = 0.0      # exposure compensation in stops, -3..+3
    highlight_mode: str = "clip"
    highlight_recovery: float = 0.0   # 0..1, preserves highlights while brightening
    shadow_recovery: float = 0.0      # 0..1, lifts shadows after demosaic
    demosaic: str = "ahd"
    color_space: str = "sRGB"
    bit_depth: int = 16          # 8 or 16 bit decoding
    auto_brighten: bool = False  # LibRaw auto brightness
    use_camera_profile: bool = True   # embedded camera colour matrix when present
    noise_reduction: float = 0.0      # wavelet threshold, 0 disables

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict | None) -> "RawSettings":
        if not data:
            return cls()
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in known})

    def clamped(self) -> "RawSettings":
        return RawSettings(
            white_balance=self.white_balance if self.white_balance in WB_MODES else WB_CAMERA,
            wb_red=max(0.1, min(4.0, float(self.wb_red))),
            wb_blue=max(0.1, min(4.0, float(self.wb_blue))),
            exposure_ev=max(-5.0, min(5.0, float(self.exposure_ev))),
            highlight_mode=self.highlight_mode if self.highlight_mode in HIGHLIGHT_MODES else "clip",
            highlight_recovery=max(0.0, min(1.0, float(self.highlight_recovery))),
            shadow_recovery=max(0.0, min(1.0, float(self.shadow_recovery))),
            demosaic=self.demosaic if self.demosaic in DEMOSAIC_ALGORITHMS else "ahd",
            color_space=self.color_space if self.color_space in COLOR_SPACES else "sRGB",
            bit_depth=16 if int(self.bit_depth) >= 16 else 8,
            auto_brighten=bool(self.auto_brighten),
            use_camera_profile=bool(self.use_camera_profile),
            noise_reduction=max(0.0, min(1.0, float(self.noise_reduction))),
        )
