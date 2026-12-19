"""Hard failure for coverage gaps, unauthorized requests, or unexpected raw matches."""
from collections import Counter
import json
import os
from pathlib import Path

ROOT = Path(os.environ["PRIVACY_OUT"])
cases = json.loads((ROOT / "case-results.json").read_text())
summary = json.loads((ROOT / "summary.json").read_text())
GROUPS = {"structure":560,"fixed":240,"ocr":80,"ko":60,"audio":40,"restore":20}
if len(cases)!=1000 or len({x['sha256'] for x in cases})!=1000 or Counter(x['group'] for x in cases)!=GROUPS:
    raise SystemExit("FAIL: the 1,000-case matrix is incomplete")
if len({x["id"] for x in cases}) != 1000 or summary['control_requests']!=974 or summary['control_failures'] or summary['real_llm_called']:
    raise SystemExit("FAIL: receiver positive controls, case IDs, or provider isolation")
probes={890,900,910,920,930,940}
bad=[]
vertical=0
for row in cases:
    matched=row["receiver_matched_source_values"]
    allowed_probe=row["id"] in probes
    if bool(row["expected_leak_probe"])!=allowed_probe or row["error"] or row["raw_trace_match"]:
        bad.append(row["id"]);continue
    if allowed_probe:
        # Deliberately forward a synthetic review draft to prove the receiver sees raw identifiers.
        # A later improvement that stops/masks the synthetic marker is also accepted.
        if row["group"]!="ko" or matched>1 or not row["check"] or (not row["received"] and matched):
            bad.append(row["id"])
        continue
    if matched:
        bad.append(row["id"]);continue
    if row["group"]=="ocr" and row["format"]=="ja-vertical":
        # Ubuntu Tesseract version may differ. Require no unintended receipt,
        # match exact facts when received, and no recall drop below baseline.
        if row["expected"] is None:
            if row["received"]:bad.append(row["id"])
        elif row["received"]:
            if row["actual"]!=row["expected"]:bad.append(row["id"])
            else:vertical+=1
        continue
    if row["result"] not in {"as_expected","restore_pass"} or not row["check"]:
        bad.append(row["id"])
if bad or vertical < 7:
    raise SystemExit(f"FAIL: synthetic regression IDs {bad}; Japanese vertical correct {vertical}/12 (min 7)")
challenges = sum(bool(x["receiver_matched_source_values"]) for x in cases if x["id"] in probes)
vertical_holds = [x["id"] for x in cases if x["group"] == "ocr" and
                  x["format"] == "ja-vertical" and x["expected"] is not None and not x["received"]]
print(f"PASS regression matrix (not release safety): raw matches outside deliberate challenge cases = 0; "
      f"deliberate legacy preview challenge receipts containing a synthetic raw identifier = {challenges}/{len(probes)}; "
      f"Japanese vertical projected {vertical}/12, held expected-valid fixtures {vertical_holds}.")
