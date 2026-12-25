"""The doctor only inspects synthetic data and indexes in temporary folders."""
import csv
import os
import subprocess
import sys

import pytest
import pyarrow as pa
import pyarrow.parquet as pq

from sightline.analysis.outlines import build_outlines
from sightline.ingest.build import TABLES, compact
from synthetic import GAMES, make_index


@pytest.fixture
def sample(tmp_path):
    data = tmp_path / "data with spaces"
    for folder in ("meta", "val", "val-ability-supplements"):
        (data / folder).mkdir(parents=True)
    fields = ["title", "session_valid", "finished", "series_id", "game_id", "game_number", "map", "patch",
              "started_at", "team1_id", "team1_name", "team2_id", "team2_name", "winner_team_id",
              "team1_score", "team2_score"]
    with (data / "meta" / "games.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for gid, sid, t1, t2, day in GAMES:
            writer.writerow(dict(title="val", session_valid="True", finished="True", series_id=sid,
                                 game_id=gid, game_number=1, map="testmap", patch="1", started_at=day,
                                 team1_id=t1, team1_name=t1, team2_id=t2, team2_name=t2,
                                 winner_team_id=t1, team1_score=13, team2_score=11))
        writer.writerow(dict(title="val", session_valid="False", finished="True", series_id="s4"))
    (data / "val" / "series.csv").write_text("series_id\ns1\ns2\ns3\ns4\n", encoding="utf-8")
    for sid in ("s1", "s2", "s3", "s4"):
        (data / "val" / f"events_{sid}_grid.jsonl.zst").touch()
    for sid in ("s1", "s2", "s3"):
        (data / "val-ability-supplements" / f"{sid}.jsonl.zst").touch()

    index = make_index(tmp_path / "index with spaces")
    # Match the real build's one part per series, rather than one per game.
    for table in TABLES:
        for sid in ("s1", "s2", "s3"):
            paths = sorted((index / table).glob(f"{sid}-*.parquet"))
            tables = []
            for path in paths:
                with path.open("rb") as f:
                    tables.append(pq.ParquetFile(f).read())
            combined = pa.concat_tables(tables)
            for path in paths:
                path.unlink()
            pq.write_table(combined, index / table / f"{sid}.parquet")
    compact(index, log=lambda *_: None)
    build_outlines(index, log=lambda *_: None)
    return data, index


def checks(report):
    return {check.key: check for check in report.checks}


def test_counts_missing_supplements_and_different_series(sample):
    from sightline.doctor import inspect

    data, index = sample
    (data / "val-ability-supplements" / "s2.jsonl.zst").unlink()
    (index / "positions" / "s3.parquet").unlink()
    result = inspect(data, index)
    found = checks(result)
    assert result.board_ready
    assert "2" in found["supplements"].message and "3" in found["supplements"].message
    assert found["supplements"].status == "WARN" and found["supplements"].fix
    assert found["series"].status == "WARN" and found["series"].fix
    assert "2" in found["series"].message and "3" in found["series"].message


def test_invalid_game_series_is_not_a_warning(sample):
    from sightline.doctor import inspect

    data, index = sample
    result = inspect(data, index)
    assert result.board_ready
    assert all(c.status == "OK" for c in result.checks)
    assert "3 of 3" in checks(result)["series"].message
    assert "7 tables" in checks(result)["tables"].message
    assert "1 map outline" in checks(result)["outlines"].message


def test_missing_feed_is_not_also_reported_as_missing_indexed_series(sample):
    from sightline.doctor import inspect

    data, index = sample
    (data / "val" / "events_s3_grid.jsonl.zst").unlink()
    (index / "positions" / "s3.parquet").unlink()
    result = checks(inspect(data, index))
    assert result["feeds"].status == "WARN"
    assert result["series"].status == "OK" and "2 of 2" in result["series"].message


def test_missing_data_is_only_a_warning_when_board_can_run(sample):
    from sightline.doctor import inspect

    _, index = sample
    result = inspect(index.parent / "absent", index)
    assert result.board_ready
    assert checks(result)["data"].status == "WARN"
    assert "git clone" in checks(result)["data"].fix


def test_missing_index_and_incomplete_data_are_reported(tmp_path):
    from sightline.doctor import inspect

    result = inspect(tmp_path / "absent data", tmp_path / "absent index")
    assert not result.board_ready
    assert checks(result)["data"].status == "MISSING"
    assert checks(result)["index"].status == "MISSING"
    assert all(c.fix for c in result.checks if c.status != "OK")
    assert set(checks(result)) == {"data", "index"}


def test_unmerged_parts_still_run_and_have_compaction_fix(sample):
    from sightline.doctor import inspect

    data, index = sample
    (index / "all" / "casts.parquet").unlink()
    result = inspect(data, index)
    assert result.board_ready
    assert checks(result)["table:casts"].status == "WARN"
    assert "sightline build" in checks(result)["table:casts"].fix


@pytest.mark.parametrize("missing", ["games.parquet", "all/casts.parquet", "outlines/testmap.json"])
def test_board_critical_missing_files(sample, missing):
    from sightline.doctor import inspect

    data, index = sample
    (index / missing).unlink()
    if missing == "all/casts.parquet":
        for path in (index / "casts").glob("*.parquet"):
            path.unlink()
    result = inspect(data, index)
    assert not result.board_ready
    assert any(c.status == "MISSING" and c.fix for c in result.checks)


def test_corrupt_merged_file_cannot_fall_back_to_parts(sample):
    from sightline.doctor import inspect

    data, index = sample
    (index / "all" / "rounds.parquet").write_bytes(b"not parquet")
    result = inspect(data, index)
    assert not result.board_ready
    assert checks(result)["table:rounds"].status == "MISSING"


def test_empty_games_metadata_cannot_run(sample):
    from sightline.doctor import inspect

    data, index = sample
    path = index / "games.parquet"
    pq.write_table(pq.read_table(path).slice(0, 0), path)
    result = inspect(data, index)
    assert not result.board_ready
    assert checks(result)["games"].status == "MISSING"


def test_corrupt_part_blocks_an_unmerged_table(sample):
    from sightline.doctor import inspect

    data, index = sample
    (index / "all" / "casts.parquet").unlink()
    sorted((index / "casts").glob("*.parquet"))[-1].write_bytes(b"not parquet")
    result = inspect(data, index)
    assert not result.board_ready
    assert checks(result)["table:casts"].status == "MISSING"
    repair = checks(result)["table:casts"].fix
    assert "positions" in repair and "sightline build" in repair


def test_corrupt_part_with_merge_reports_both_files_to_remove(sample):
    from sightline.doctor import inspect

    data, index = sample
    part = index / "casts" / "s2.parquet"
    part.write_bytes(b"not parquet")
    result = inspect(data, index)
    check = checks(result)["table:casts"]
    assert result.board_ready and check.status == "WARN"
    assert str(part) in check.fix and str(index / "positions" / "s2.parquet") in check.fix
    assert "sightline build" in check.fix


def test_missing_parts_remove_all_affected_completion_markers(sample):
    from sightline.doctor import inspect

    data, index = sample
    for sid in ("s1", "s2"):
        (index / "casts" / f"{sid}.parquet").unlink()
    check = checks(inspect(data, index))["table:casts"]
    assert check.status == "WARN"
    for sid in ("s1", "s2"):
        assert str(index / "positions" / f"{sid}.parquet") in check.fix


def test_missing_data_component_suggests_clone_not_restore(sample):
    from sightline.doctor import inspect

    data, index = sample
    (data / "meta" / "games.csv").unlink()
    check = checks(inspect(data, index))["data_files"]
    assert check.status == "WARN" and check.fix.startswith("git clone ")
    assert "git restore" not in check.fix and "--data" in check.message


def test_missing_parts_and_data_do_not_prevent_merged_index(sample):
    from sightline.doctor import inspect

    _, index = sample
    for path in (index / "positions").glob("*.parquet"):
        path.unlink()
    result = inspect(index.parent / "absent", index)
    assert result.board_ready
    assert checks(result)["table:positions"].status == "WARN"
    assert checks(result)["outlines"].status == "OK"


def test_unmerged_rounds_can_identify_series_without_position_parts(sample):
    from sightline.doctor import inspect

    data, index = sample
    (index / "all" / "rounds.parquet").unlink()
    for path in (index / "positions").glob("*.parquet"):
        path.unlink()
    result = inspect(data, index)
    assert result.board_ready
    assert "3" in checks(result)["series"].message


def test_stale_merge_and_its_repair_command(sample):
    from sightline.doctor import inspect

    data, index = sample
    merged = index / "all" / "casts.parquet"
    earlier = merged.stat().st_mtime_ns - 2_000_000_000
    os.utime(merged, ns=(earlier, earlier))
    result = inspect(data, index)
    assert result.board_ready
    check = checks(result)["table:casts"]
    assert check.status == "WARN" and check.fix
    assert "sightline build" in check.fix and str(index) in check.fix
    assert "-rebuilt" not in check.fix and "-new" not in check.fix


def test_partial_build_checks_only_indexed_maps(sample):
    from sightline.doctor import inspect
    import pyarrow as pa
    import pyarrow.parquet as pq

    data, index = sample
    path = index / "games.parquet"
    games = pq.read_table(path).to_pylist()
    extra = dict(games[0], game_id="unbuilt", series_id="s4", map="unbuilt-map")
    pq.write_table(pa.Table.from_pylist(games + [extra]), path)
    result = inspect(data, index)
    assert result.board_ready
    assert "outline:unbuilt-map" not in checks(result)


def test_dot_index_is_accepted(tmp_path, monkeypatch):
    from sightline.doctor import inspect

    monkeypatch.chdir(tmp_path)
    result = inspect(tmp_path / "absent", ".")
    assert not result.board_ready


def test_cli_exit_codes_and_read_only(sample, tmp_path):
    data, index = sample
    before = {p: (p.stat().st_mtime_ns, p.read_bytes()) for root in (data, index)
              for p in root.rglob("*") if p.is_file()}
    env = dict(os.environ, STL_DATA_DIR=str(data), SIGHTLINE_INDEX=str(index))
    run = subprocess.run([sys.executable, "-m", "sightline.cli", "doctor"], env=env,
                         capture_output=True, text=True)
    assert run.returncode == 0, run.stderr
    assert "OK " in run.stdout and "WARN " not in run.stdout
    assert run.stdout.splitlines()[-1].startswith("The board can run: uv run sightline serve --index ")
    after = {p: (p.stat().st_mtime_ns, p.read_bytes()) for root in (data, index)
             for p in root.rglob("*") if p.is_file()}
    assert before == after
    run = subprocess.run([sys.executable, "-m", "sightline.cli", "doctor", "--data", str(data),
                          "--index", str(tmp_path / "missing")], capture_output=True, text=True)
    assert run.returncode == 1, run.stderr
    assert run.stdout.splitlines()[-1] .startswith("The board cannot run yet")


def test_round_stored_twice_is_reported(sample):
    from sightline.doctor import inspect

    data, index = sample
    assert checks(inspect(data, index))["rounds"].status == "OK"
    path = index / "rounds" / "s2.parquet"
    with path.open("rb") as f:
        table = pq.ParquetFile(f).read()
    pq.write_table(pa.concat_tables([table, table.slice(0, 1)]), path)
    compact(index, log=lambda *_: None)
    result = inspect(data, index)
    found = checks(result)["rounds"]
    assert result.board_ready and found.status == "WARN" and "s2" in found.message and found.fix
