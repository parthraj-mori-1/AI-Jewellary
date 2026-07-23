"""Enumeration types for the AI Jewelry Design Assistant."""

from enum import Enum


class MaterialType(str, Enum):
    """Supported jewelry material types."""

    YELLOW_GOLD = "yellow_gold"
    WHITE_GOLD = "white_gold"
    ROSE_GOLD = "rose_gold"
    SILVER = "silver"
    PLATINUM = "platinum"


class AccessoryType(str, Enum):
    """Supported accessory/jewelry categories."""

    RING = "ring"
    NOSE_RING = "nose_ring"
    EAR_BALI = "ear_bali"
    BANGLE = "bangle"
    NECKLACE = "necklace"
    PENDANT = "pendant"
    EARRING = "earring"


class ResourceType(str, Enum):
    """Types of resources identified in jewelry designs."""

    METAL = "metal"
    GEMSTONE = "gemstone"
    DIAMOND = "diamond"


class Currency(str, Enum):
    """Supported currencies for cost estimation."""

    INR = "INR"
    USD = "USD"
