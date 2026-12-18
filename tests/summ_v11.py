"""Print a compact summary of tests/out/v11_acceptance.json."""
import json
import os
import sys

sys.stdout.reconfigure(encoding="utf-8")
R = json.load(open(os.path.join(os.path.dirname(__file__), "out", "v11_acceptance.json"), encoding="utf-8"))
for n in ("aac", "opus"):
    r = R[n]
    print(n, r["cutoff_hz"], r["crossover_hz"], r["airmatch"]["slope_db_oct"], r["airmatch"]["slope_raw_db_oct"], r["airmatch"]["text"])
    for b in r["bands_new"]:
        print("  new", b["band"], "ref", b["ref"], "dry", b["dry"], "out", b["out"], "o-r", b["out_minus_ref"], "pass", b["pass"])
    for k in ("bands_airmatch_off", "bands_deharsh0", "bands_v10_same_cache"):
        print("  " + k, [(b["band"], b["out"], b["out_minus_ref"], b["pass"]) for b in r[k]])
    print("  strict", [(b["band"], b["out_minus_dry"], b["strict_not_worse"]) for b in r["bands_new"]])
    print("  null", r["null_test"]["rel_db"], "off", r["null_test_airmatch_off"]["rel_db"])
    print("  v1eq", r["off_equals_v1"])
    print("  rerender", r["rerender"], r["render_vs_mix_max_abs_diff"])
    print("  gainbands", [(b["hz"], b["target_db"], b["actual_db"], b["gain_db"]) for b in r["airmatch"]["bands"]])
t = R["2_tilt"]
print("tilt", t["cutoff_hz"], t["crossover_hz"], t["airmatch"]["slope_db_oct"], t["airmatch"]["slope_raw_db_oct"], t["airmatch"]["text"], t["null_test"]["rel_db"], t["ai_cached"])
for b in t["bands"]:
    print("  ", b)
print("  gainbands", [(b["hz"], b["target_db"], b["actual_db"], b["gain_db"]) for b in t["airmatch"]["bands"]])
print(R["4_fullband"])
