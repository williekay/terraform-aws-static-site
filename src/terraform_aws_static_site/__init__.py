"""Terraform for a private S3 + CloudFront static site, plus its validator."""

from .validator import Block, Report, extract_blocks, load_blocks, validate, validate_directory

__all__ = ["Block", "Report", "extract_blocks", "load_blocks", "validate", "validate_directory"]
__version__ = "0.2.0"
