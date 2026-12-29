"""Compatibility import. New code should use airtop_sdk.core."""
import sys
from airtop_sdk import core as _impl
sys.modules[__name__] = _impl
