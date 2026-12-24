"""
Domain layer for G502 Profile Manager.
"""

from __future__ import annotations

from .application import Action, Application
from .device import (
    Button,
    Device,
    DeviceCapabilities,
    DeviceVariant,
    G502_VARIANTS,
    DEFAULT_VARIANT,
    get_variant_by_key,
)
from .profile import Assignment, DpiConfiguration, Profile, nearest_supported_dpi

__all__ = [
    "Action",
    "Application",
    "Assignment",
    "Button",
    "Device",
    "DeviceCapabilities",
    "DeviceVariant",
    "G502_VARIANTS",
    "DEFAULT_VARIANT",
    "get_variant_by_key",
    "DpiConfiguration",
    "Profile",
    "nearest_supported_dpi",
]
