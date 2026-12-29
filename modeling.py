"""Compatibility import. New code should use airtop_sdk.modeling."""
import sys
from airtop_sdk import modeling as _impl
sys.modules[__name__] = _impl
