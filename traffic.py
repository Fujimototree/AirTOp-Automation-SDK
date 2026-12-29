"""Compatibility import. New code should use airtop_sdk.traffic."""
import sys
from airtop_sdk import traffic as _impl
sys.modules[__name__] = _impl
