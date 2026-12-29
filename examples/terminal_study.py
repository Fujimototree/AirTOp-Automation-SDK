"""Offline demonstration with synthetic inputs. No project, configuration or GUI."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from airtop_sdk import airspace as geo, terminal


def example():
    origin = {"lat": -32, "lon": 115}
    ring = geo.arc(origin, 12, 0, 360, step_deg=5)
    polygons = [{"id": "TMA", "points": ring}, {"id": "BOX", "points": geo.rectangle(ring, margin_nm=6)}]
    blocks = [
        geo.block("CENTER", "TMA", 0, 2700, lateral_nm=4, vertical_ft=1000),
        geo.block("AREA", "BOX", 0, 5000, lateral_nm=4, vertical_ft=1000),
    ]
    sectors = [
        geo.sector("AP", include=["CENTER"], capacity=12, controller_id="C1"),
        geo.sector("AC", include=["AREA"], exclude=["CENTER"], capacity=18, controller_id="C2"),
    ]
    inputs = dict(polygons=polygons, blocks=blocks, sectors=sectors)
    for item in geo.vertical(origin, **inputs):
        print(item["low_m"], item["high_m"], item["owners"])
    # Preview on a managed copy with project.airspace(**inputs).
    changes = terminal.sid(
        "DEMO",
        "DEMO_18",
        "SOUTH1",
        [
            dict(fix="TURN", path="CF", theta_deg=180, min_m=550, fly_type="FlyOver"),
            dict(fix="EXIT", path="DF", turn="Left", max_kt=210, fly_type="FlyBy"),
        ],
        rnav=True,
    )
    print(changes[-1]["raw_fields"])
    return inputs, changes


if __name__ == "__main__":
    example()
