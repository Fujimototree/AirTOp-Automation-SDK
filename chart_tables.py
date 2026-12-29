"""Compatibility import. New code should use airtop_sdk.chart_tables."""
import sys
from airtop_sdk import chart_tables as _impl
sys.modules[__name__] = _impl
