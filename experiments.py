"""Compatibility import. New code should use airtop_sdk.experiments."""
import sys
from airtop_sdk import experiments as _impl
sys.modules[__name__] = _impl
