"""Pure tests for the FX affordability signal. Run: python test_signal_fx.py"""
import itertools
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from signal_fx import build_fx_object  # noqa: E402


def _row(i, v):
    return {"id": f"fx-{i}", "value_numeric": v, "observed_at": f"2026-07-{i:02d}T12:00:00+00:00"}


def _at(rid, v, ts):
    return {"id": rid, "value_numeric": v, "observed_at": ts}


def _ids(o):
    return o["evidence"][0]["observation_ids"]


# Output of the pre-hardening implementation for the clean "stable" input (criterion 8).
GOLDEN_STABLE = {
    "altitude_level": "country", "entity_type": "market", "entity_id": None,
    "property_id": "9c382e4f-fcad-4590-83ff-1fcce5a2223c", "signal_type": "fx_affordability_shift",
    "severity": "info", "confidence": 0.891,
    "evidence": [{"source_id": "e95ad04c-541a-4a27-9384-0719563d7eb8",
                  "observation_ids": ["fx-4", "fx-3", "fx-2"],
                  "observed_at": "2026-07-04T12:00:00+00:00", "coverage": 3}],
    "causal_hypothesis": ("EUR/RON 5.2460 vs media pe 2 zile 5.2390 (+0.13%). Curs in crestere - "
                          "sejururile devin mai ieftine pentru turistii din zona euro."),
    "forecast_impact": None, "recommended_actions": [],
    "visual_anchor": {"kind": "country", "label": "Romania",
                      "property_id": "9c382e4f-fcad-4590-83ff-1fcce5a2223c"},
    "status": "active", "observed_at": "N", "expires_at": "E",
    "dedupe_key": "fx_affordability_shift:current", "engine_version": "signal_fx_v1",
    "raw_jsonb": {"latest": 5.246, "baseline_mean": 5.239, "baseline_days": 2,
                  "shift_pct": 0.13, "pair": "EUR/RON"},
}
GOLDEN_SHARP_CAUSAL = ("EUR/RON 5.3600 vs media pe 2 zile 5.2500 (+2.1%). Curs in crestere - "
                       "sejururile devin mai ieftine pentru turistii din zona euro.")
GOLDEN_SHARP_RAW = {"latest": 5.36, "baseline_mean": 5.25, "baseline_days": 2,
                    "shift_pct": 2.1, "pair": "EUR/RON"}


def _new_checks():
    """Hardening checks (brief criteria 2-8). Yields (name, ok, detail)."""
    clean = build_fx_object([_row(9, 5.36), _row(2, 5.25), _row(1, 5.25)], "N", "E")[0]

    # 2 + 6: bad values are skipped (not raised), numeric strings accepted, evidence = rows used
    bad = [_row(10, None), _row(9, "5.36"), _row(8, "abc"), _row(7, float("nan")),
           _row(6, float("inf")), _row(5, float("-inf")), _row(4, 0), _row(3, -5.2),
           _row(11, True), _at("bad-ts", 5.0, "not-a-date"), _at("no-ts", 5.0, None),
           _row(2, 5.25), _row(1, " 5.25 ")]
    o = build_fx_object(bad, "N", "E")[0]  # a raise here fails the whole run (exit 1)
    ok = (o["raw_jsonb"] == clean["raw_jsonb"]
          and o["causal_hypothesis"] == clean["causal_hypothesis"]
          and _ids(o) == ["fx-9", "fx-2", "fx-1"] and o["evidence"][0]["coverage"] == 3
          and o["evidence"][0]["observed_at"] == "2026-07-09T12:00:00+00:00")
    yield "bad values skipped, numeric strings kept", ok, _ids(o)

    # 3: fewer than 2 valid rows -> []
    cases = {
        "empty": [],
        "one valid + bad": [_row(2, None), _row(1, 5.24)],
        "all bad": [_row(2, "x"), _row(1, 0)],
        "one date only": [_at("a", 5.3, "2026-07-04T18:00:00+00:00"),
                          _at("b", 5.2, "2026-07-04T06:00:00+00:00")],
    }
    got = {k: build_fx_object(v, "N", "E") for k, v in cases.items()}
    yield "<2 valid dates -> []", all(g == [] for g in got.values()), \
        [k for k, g in got.items() if g != []]

    # 4: input order does not matter (every permutation gives the newest-first result)
    rows = [_row(5, 5.30), _row(4, 5.21), _row(3, 5.27), _row(2, 5.19)]
    want = build_fx_object(rows, "N", "E")
    perms = [build_fx_object(list(p), "N", "E") for p in itertools.permutations(rows)]
    ok = all(p == want for p in perms) and _ids(want[0]) == ["fx-5", "fx-4", "fx-3", "fx-2"]
    yield "order-independent", ok, f"{len(perms)} permutations, latest={want[0]['raw_jsonb']['latest']}"

    # 5 + 6 + 7: same UTC date counts once (newest wins); evidence + baseline_days follow the dates
    dup = [
        _at("d4-old", 5.00, "2026-07-04T08:00:00+00:00"),
        _at("d4-new", 5.36, "2026-07-04T12:00:00Z"),
        _at("d3-old", 9.99, "2026-07-03T01:00:00+00:00"),
        _at("d3-new", 5.25, "2026-07-04T01:00:00+03:00"),  # 2026-07-03T22:00Z: still July 3 in UTC
        _at("d2", 5.25, "2026-07-02T12:00:00+00:00"),
        _at("d2-dup", 5.25, "2026-07-02T09:00:00+00:00"),
    ]
    o = build_fx_object(dup, "N", "E")[0]
    raw = o["raw_jsonb"]
    ok = (_ids(o) == ["d4-new", "d3-new", "d2"] and o["evidence"][0]["coverage"] == 3
          and raw["latest"] == 5.36 and raw["baseline_mean"] == 5.25 and raw["baseline_days"] == 2
          and "media pe 2 zile" in o["causal_hypothesis"]
          and o["evidence"][0]["observed_at"] == "2026-07-04T12:00:00Z")
    yield "same-day rows count once (newest), days = distinct dates", ok, \
        f"ids={_ids(o)} days={raw['baseline_days']}"

    # 8: clean inputs are byte-identical to the pre-hardening output
    stable = build_fx_object([_row(4, 5.246), _row(3, 5.24), _row(2, 5.238)], "N", "E")
    sharp = build_fx_object([_row(4, 5.36), _row(3, 5.25), _row(2, 5.25)], "N", "E")[0]
    ok = (stable == [GOLDEN_STABLE] and sharp["causal_hypothesis"] == GOLDEN_SHARP_CAUSAL
          and sharp["raw_jsonb"] == GOLDEN_SHARP_RAW)
    yield "clean input identical to pre-hardening output", ok, ""


def run():
    failed = 0
    # stable: latest 5.246 vs mean(5.24, 5.238) -> tiny shift -> info, no recs
    o = build_fx_object([_row(4, 5.246), _row(3, 5.24), _row(2, 5.238)], "N", "E")[0]
    ok1 = o["severity"] == "info" and o["recommended_actions"] == [] and abs(o["raw_jsonb"]["shift_pct"]) < 0.5
    print(("  ok" if ok1 else "  FAIL") + f" stable: shift={o['raw_jsonb']['shift_pct']}% sev={o['severity']}")
    failed += 0 if ok1 else 1
    # sharp weakening of RON (EUR up 2%) -> medium
    o2 = build_fx_object([_row(4, 5.36), _row(3, 5.25), _row(2, 5.25)], "N", "E")[0]
    ok2 = o2["severity"] == "medium" and "ieftine" in o2["causal_hypothesis"]
    print(("  ok" if ok2 else "  FAIL") + f" sharp: shift={o2['raw_jsonb']['shift_pct']}% sev={o2['severity']}")
    failed += 0 if ok2 else 1
    # insufficient history -> honest empty
    ok3 = build_fx_object([_row(1, 5.24)], "N", "E") == []
    print(("  ok" if ok3 else "  FAIL") + " single point -> no object")
    failed += 0 if ok3 else 1
    total = 3
    for name, ok, detail in _new_checks():
        total += 1
        print(("  ok" if ok else "  FAIL") + f" {name}" + (f": {detail}" if detail else ""))
        failed += 0 if ok else 1
    print(f"  {total - failed}/{total} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(run())