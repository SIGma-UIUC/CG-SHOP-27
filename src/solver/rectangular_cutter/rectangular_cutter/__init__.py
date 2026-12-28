"""Shared closed-tour and fixed-endpoint exact coverage solver from PR #21."""

from .solver import CoveragePath, ExactCoverageError, solve, solve_coverage
from .routing import ExactConfig, RectangleRouter, RoutingPlan

__all__ = ["CoveragePath", "ExactCoverageError", "solve", "solve_coverage",
           "ExactConfig", "RectangleRouter", "RoutingPlan"]
