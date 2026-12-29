"""Compatibility import. New code should use airtop_sdk.project_lock."""
import sys
from airtop_sdk import project_lock as _impl
sys.modules[__name__] = _impl
