"""Compatibility import. New code should use airtop_sdk.deployment."""
import sys
from airtop_sdk import deployment as _impl
sys.modules[__name__] = _impl
