"""Compatibility import. New code should use airtop_sdk.evaluation."""
import sys
from airtop_sdk import evaluation as _impl
sys.modules[__name__] = _impl
