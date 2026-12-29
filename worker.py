"""Compatibility import. New code should use airtop_sdk.worker."""
import sys
if __name__ == "__main__":
    import runpy
    runpy.run_module("airtop_sdk.worker", run_name="__main__")
else:
    from airtop_sdk import worker as _impl
    sys.modules[__name__] = _impl
