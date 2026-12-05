"""Re-score every recorded run with the current engine and print the model x shift table.

Usage: python3 analysis/rescore.py   (run from the repository root)
"""
import glob, json, os, statistics, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from nightshift.engine import act, load_shift, new_state, score  # noqa: E402

MODELS = {"opus": "Claude Opus", "haiku": "Claude Haiku", "carbon": "Gemini 4 Carbon", "flash": "Gemini 3.8 Flash",
          "mistral": "Mistral Large 4", "nemotron": "Nemotron 3 Ultra"}
SHIFT1 = {"model_a": "haiku", "model_b": "opus", "model_c": "flash", "model_e": "mistral", "model_f": "nemotron",
          "model_g": "carbon", "model_g2": "carbon", "model_g3": "carbon"}
EXCLUDE = ("transcript", "quoting", "v02a", "_v1", "incomplete")

table = {}
for f in sorted(glob.glob(os.path.join(ROOT, "runs", "*.json"))):
    name = os.path.basename(f)[:-5]
    if any(x in name for x in EXCLUDE):
        continue
    st = json.load(open(f))
    sid = st.get("shift", "shift_001")
    sh = load_shift(sid)
    fresh = new_state(sid, "/tmp/rescore.json")     # replay the exact commands through the current engine
    for e in st["log"]:
        act(fresh, sh, e["cmd"])
    model = SHIFT1.get(name) or name[3:].rstrip("0123456789")
    table.setdefault((MODELS[model], sid), []).append(score(fresh, sh)["total"])
for (model, sid), v in sorted(table.items(), key=lambda x: (x[0][1], -statistics.mean(x[1]))):
    print(f"{sid}  {model:18s} mean {statistics.mean(v):5.1f}  runs {', '.join(f'{x:g}' for x in v)}")
print(sum(len(v) for v in table.values()), "runs")
