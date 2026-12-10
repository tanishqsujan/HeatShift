import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from heatshift.graph import new_case, submit_message
from heatshift.presenter import plan_rows
from run_scenarios import FULL

st = submit_message(new_case(), FULL)

print("\n=== WORKERS (what Intake understood) ===")
for w in st["workers"]:
    print(w)

print("\n=== TASKS ===")
for t in st["tasks"]:
    print(t)

print("\n=== HOURLY HEAT RISK ===")
for r in st["hourly_risk"]:
    print(r)

print("\n=== CONSTRAINTS sent by Compliance ===")
for c in st["constraints"]:
    print(c)

print("\n=== COMPLIANCE ===")
print(st["compliance"])

print("\n=== FINAL PLAN ROWS ===")
for row in plan_rows(st):
    print({k: v for k, v in row.items() if k != "_start"})
print("UNSCHEDULED:", st["plan"]["unscheduled"] if st["plan"] else None)
print("STATUS:", st["status"])