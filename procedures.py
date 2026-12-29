"""Compatibility import. New code should use airtop_sdk.procedures."""
import sys
from airtop_sdk import procedures as _impl
sys.modules[__name__] = _impl
