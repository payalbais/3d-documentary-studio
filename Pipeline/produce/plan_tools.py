"""Small helpers for produce.yml (keeps the workflow YAML free of inline Python quoting).

  python plan_tools.py matrix  PLAN          -> prints matrix=... and name=... (for $GITHUB_OUTPUT)
  python plan_tools.py lines   PLAN OUT.txt  -> narration text, one line per shot (highlight * removed)
  python plan_tools.py get     PLAN KEY      -> prints a top-level value (res, samples, fps, voice)
  python plan_tools.py ids     PLAN          -> shot ids, space separated
  python plan_tools.py display PLAN TIMINGS  -> adds the on-screen text (with *highlight*) to timings.json
  python plan_tools.py schedule PLAN TIMINGS WAV -> matrix where every shot is exactly its narration slot
                                                  (+ --cues name=frame from the aligned word times)
"""
import json, re, sys, wave

LEAD, TAIL = 0.4, 1.2   # must match Pipeline/assemble/assemble.py

MAX_RENDER_JOBS = 19  # + 1 TTS job = GitHub's 20 concurrent jobs


def load(p):
    return json.load(open(p, encoding="utf-8"))


def main():
    cmd, plan = sys.argv[1], load(sys.argv[2])
    shots = plan["shots"]
    if cmd == "matrix":
        inc = []
        for s in shots:
            n = max(1, int(s.get("chunks", plan.get("chunks_per_shot", 6))))
            size = -(-s["frames"] // n)
            for i, a in enumerate(range(1, s["frames"] + 1, size)):
                inc.append({"shot": s["id"], "i": i, "script": s["script"], "args": s["args"],
                            "range": f"{a}-{min(s['frames'], a + size - 1)}"})
        assert len(inc) <= MAX_RENDER_JOBS, f"{len(inc)} render jobs > {MAX_RENDER_JOBS}"
        print("matrix=" + json.dumps({"include": inc}))
        print("name=" + plan["name"])
    elif cmd == "schedule":
        T = load(sys.argv[3])
        with wave.open(sys.argv[4]) as w:
            nar = w.getnframes() / w.getframerate()
        fps = plan.get("fps", 24)
        bounds = [0.0] + [LEAD + t["start"] for t in T[1:]] + [LEAD + nar + TAIL]
        norm = lambda x: re.sub(r"[\s\.,!?;:।॥*\"'-]", "", x)
        inc, info = [], []
        for i, (s, t) in enumerate(zip(shots, T)):
            n = max(24, round((bounds[i + 1] - bounds[i]) * fps))
            cues = []
            for name, word in s.get("cues", {}).items():
                w = next((w for w in t.get("words", []) if norm(w["w"]).startswith(norm(word))), None)
                if w:
                    cues.append(f"{name}={max(1, round((LEAD + w['start'] - bounds[i]) * fps) + 1)}")
            args = s["args"] + f" --length {n}" + (f" --cues {','.join(cues)}" if cues else "")
            info.append(f"{s['id']}:{n}f {','.join(cues)}")
            k = max(1, int(s.get("chunks", plan.get("chunks_per_shot", 6))))
            size = -(-n // k)
            for j, a in enumerate(range(1, n + 1, size)):
                inc.append({"shot": s["id"], "i": j, "script": s["script"], "args": args,
                            "range": f"{a}-{min(n, a + size - 1)}"})
        assert len(inc) <= MAX_RENDER_JOBS + 1, f"{len(inc)} render jobs"
        print("matrix=" + json.dumps({"include": inc}))
        print("name=" + plan["name"])
        print("info=" + " | ".join(info))
    elif cmd == "lines":
        with open(sys.argv[3], "w", encoding="utf-8") as f:
            f.write("\n".join(s["line"].replace("*", "") for s in shots) + "\n")
    elif cmd == "get":
        print(plan.get(sys.argv[3], ""))
    elif cmd == "ids":
        print(" ".join(s["id"] for s in shots))
    elif cmd == "display":
        T = load(sys.argv[3])
        assert len(T) == len(shots), f"{len(T)} narration lines vs {len(shots)} shots"
        for t, s in zip(T, shots):
            t["display"] = s["line"]
        json.dump(T, open(sys.argv[3], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    else:
        sys.exit(f"unknown command {cmd}")


if __name__ == "__main__":
    main()
