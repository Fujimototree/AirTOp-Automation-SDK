"""Compatibility import. New code should use airtop_sdk.experiment_worker."""
import sys
if __name__ == "__main__":
    import runpy
    runpy.run_module("airtop_sdk.experiment_worker", run_name="__main__")
else:
    from airtop_sdk import experiment_worker as _impl
    sys.modules[__name__] = _impl
