"""Small helpers for produce.yml (keeps the workflow YAML free of inline Python quoting).

  python plan_tools.py matrix  PLAN          -> prints matrix=... and name=... (for $GITHUB_OUTPUT)
  python plan_tools.py lines   PLAN OUT.txt  -> narration text, one line per shot (highlight * removed)
  python plan_tools.py get     PLAN KEY      -> prints a top-level value (res, samples, fps, voice)
  python plan_tools.py ids     PLAN          -> shot ids, space separated
  python plan_tools.py display PLAN TIMINGS  -> adds the on-screen text (with *highlight*) to timings.json
"""
import json, sys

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
