"""Development-half sweep. Every variant tried is listed here; none of this touches the test half."""
import sys; sys.path[:0] = [".", "research"]
from compare import *
# Round 1 (11 variants, see git history): levels 3-12, widths .9/1.3, no regrid, wings/funded, fixed-rule forecasts.
V = {"frozen": {}, "lv8": dict(levels=[8]), "wings lv5": dict(structures=["wings"]), "rule trail24": dict(rule="trail24"), "rule trail7d": dict(rule="trail7d")}
a = sys.argv[1]; D = load(a)
for n, o in V.items():
    d = run(a, "dev", o, D); z = (d.move / d.sigma).abs(); q = d.keel - d.basic
    print(f"{a:4s} {n:13s} n={len(d)} keel {d.keel.mean():6.1f} ±{d.keel.std()/len(d)**.5:4.1f} (basic {d.basic.mean():6.1f} smart {d.smart.mean():6.1f}) worst {d.keel.min():5.0f} breakout {d.keel[z>1.5].mean():6.1f} calm {d.keel[z<.5].mean():5.1f} fills {d.k_fill.mean():4.1f} funded {np.mean(d.structure=='funded'):4.0%} t_vs_basic {q.mean()/q.std()*len(q)**.5:5.2f}", flush=True)
