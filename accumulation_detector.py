"""Backward-compatible wrapper around structure_detector for Stage-1 accumulation bases."""

from structure_detector import (
    BaseStructure,
    DistributionBoxStructure,
    MultiStageStructures,
    ReaccumBoxStructure,
    RedistributionBoxStructure,
    detect_accumulation_base,
    detect_all_structures,
    detect_distribution_box,
    detect_reaccumulation_box,
    detect_redistribution_box,
)

__all__ = [
    "BaseStructure",
    "ReaccumBoxStructure",
    "DistributionBoxStructure",
    "RedistributionBoxStructure",
    "MultiStageStructures",
    "detect_accumulation_base",
    "detect_reaccumulation_box",
    "detect_distribution_box",
    "detect_redistribution_box",
    "detect_all_structures",
]
