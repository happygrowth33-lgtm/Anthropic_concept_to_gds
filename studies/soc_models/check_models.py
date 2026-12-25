"""Compare what the descriptions add up to with the published totals."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import modelfile as mf
for f in sorted((Path(__file__).parent / "models").glob("*.toml")):
    m = mf.load(f)
    t, p = mf.totals(m), m.get("published", {})
    print(f"{m['model']['name']:30s} layers {t['layers']:3d} moe {t['moe_layers']:3d}  total {t['total_b']:7.1f} B (published {p.get('total_b', '-')})  active {t['active_b']:6.1f} ({p.get('active_b', '-')})  KV {t['kv']:8.0f} B/token ({p.get('kv', '-')})  state {t['state'] / 1e6:6.1f} MB  once {t['once'] / 1e6:5.1f} MB")
