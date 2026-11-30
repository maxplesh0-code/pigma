"""Test fixture builder. The generator itself lives in the application package
so the frozen executable can run the same self test."""
from rawconverter.selftest import write_dng

__all__ = ["write_dng"]
