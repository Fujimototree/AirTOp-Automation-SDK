"""Compatibility import. New code should use airtop_sdk.approach_encoding."""
import sys
from airtop_sdk import approach_encoding as _impl
sys.modules[__name__] = _impl
