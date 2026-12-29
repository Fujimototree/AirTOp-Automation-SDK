"""Compatibility import. New code should use airtop_sdk.route_audit."""
import sys
from airtop_sdk import route_audit as _impl
sys.modules[__name__] = _impl
