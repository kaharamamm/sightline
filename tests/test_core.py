"""Unit tests that need no match data (the GRID data may not be shipped with the repo)."""
import os
from pathlib import Path

import numpy as np
import pytest

from sightline.analysis.abilities import category, name, unclassified
from sightline.analysis.operator import forwardness
from sightline.analysis.outlines import floor_mask, outline
from sightline.analysis.setups import cluster
from sightline.ingest.grid import round_clock


def test_cluster_separates_spots():
    rng = np.random.default_rng(1)
    a = rng.normal((0, 0), 120, (30, 2))
    b = rng.normal((3000, 0), 120, (10, 2))
    lab = cluster(np.vstack([a, b]), 650)
    assert len(set(lab[:30])) == 1 and len(set(lab[30:])) == 1
    assert lab[0] != lab[30]


def test_cluster_empty():
    assert len(cluster(np.zeros((0, 2)))) == 0


def test_round_clock_phases():
    rounds = [{"round": 3, "t_start": 100.0, "t_action": 130.0, "t_plant": 170.0}]
    t, phase = round_clock(rounds, np.array([3, 3, 3, 4]), np.array([120.0, 150.0, 175.0, 150.0]))
    assert t[:3].tolist() == [-10.0, 20.0, 45.0]
    assert phase[:3].tolist() == [0, 1, 2]
    assert np.isnan(t[3])            # a round we know nothing about stays unknown


def test_forwardness_projects_on_spawn_axis():
    own, enemy = (0, 0), (1000, 0)
    assert forwardness((0, 500), own, enemy) == 0.0      # sideways from own spawn is not forward
    assert abs(forwardness((500, 300), own, enemy) - 0.5) < 1e-9
    assert forwardness((2000, 0), own, enemy) == 1.0


def test_floor_mask_keeps_room_drops_noise():
    H = np.zeros((60, 60), np.float32)
    H[10:50, 10:50] = 5
    H[2, 2] = 1  # one stray sample
    m = floor_mask(H)
    assert m[30, 30] and not m[2, 2]
    o = outline(H, (0.0, 0.0, 60 * 40.0, 60 * 40.0))
    assert o["paths"] and o["paths"][0].startswith("M")


def test_ability_names():
    assert category("trapwire") == "placeable"
    assert category("storm-surge") == "flash"
    assert category("waveform") == "smoke"
    assert category("annihilation") == "other"
    assert name("arc-rose") == "Arc Rose"


def test_unknown_ability_is_other_not_a_crash():
    assert category("unknown-thing") == "other"
    assert unclassified(["trapwire", "unknown-thing", None]) == ["unknown-thing"]


INDEX = Path(os.environ.get("SIGHTLINE_INDEX", Path(__file__).parents[2] / "sightline-index"))


@pytest.mark.skipif(not (INDEX / "all" / "casts.parquet").exists(), reason="no local index (licensed data)")
def test_every_ability_in_the_index_is_classified():
    import duckdb
    src = (INDEX / "all" / "casts.parquet").as_posix()
    ids = [r[0] for r in duckdb.connect().execute(f"SELECT DISTINCT ability FROM read_parquet('{src}')").fetchall()]
    assert unclassified(ids) == []
