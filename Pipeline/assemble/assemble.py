"""Final assembly (runs on a Linux runner): video + Hindi narration + timed captions + original ambient bed
-> vertical 1080x1920 H.264 / AAC, loudness-normalised to -14 LUFS (YouTube Shorts / Reels).

  python assemble.py --video shot.mp4 --narration narration.wav --timings timings.json --out final.mp4
Captions come straight from timings.json (written by hindi_tts.py) -> always in sync, no speech recognition.
The background bed is synthesised by FFmpeg (brown noise + low sine drones) -> original, no licence issues.
"""
import argparse, json, os, subprocess

LEAD = 0.4   # seconds of picture before the narration starts
TAIL = 1.2   # seconds after the narration ends


def chunks(text, max_chars=24):
    words, out, cur = text.split(), [], ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > max_chars:
            out.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        out.append(cur)
    return out


def ts(t):
    h, r = divmod(max(0.0, t), 3600)
    m, s = divmod(r, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def write_ass(timings, path, font, size):
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{font},{size},&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,1,0,0,0,100,100,0,0,1,6,2,2,80,80,560,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ev = []
    for t in timings:
        parts = chunks(t["text"])
        total = sum(len(p) for p in parts) or 1
        cur = t["start"] + LEAD
        span = t["end"] - t["start"]
        for p in parts:
            d = span * len(p) / total
            ev.append(f"Dialogue: 0,{ts(cur)},{ts(cur + d)},Cap,,0,0,0,,{{\fad(80,60)}}{p}")
            cur += d
    with open(path, "w", encoding="utf-8") as f:
        f.write(head + "\n".join(ev) + "\n")


WORD_HEAD = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Word,{font},{size},&H00FFFFFF,&H00FFFFFF,&H00000000,&H78000000,0,0,0,0,100,100,0,0,1,11,5,2,60,60,700,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def write_words_ass(timings, path, font, size):
    """One big word at a time (pop-in), timed by character share of each line. *word* = gold highlight."""
    ev = []
    for t in timings:
        if t.get("words"):  # real aligned word times (Pipeline/tts/align.py)
            items = [(x["w"], LEAD + x["start"], LEAD + x["end"]) for x in t["words"]]
        else:
            words = t.get("display", t["text"]).split()
            weights = [len(w.strip("*")) + 2 for w in words]
            total = sum(weights) or 1
            cur, span, items = t["start"] + LEAD, t["end"] - t["start"], []
            for w, wt in zip(words, weights):
                items.append((w, cur, cur + span * wt / total))
                cur += span * wt / total
        for w, cur, end in items:
            d = end - cur
            hi = "*" in w
            txt = w.replace("*", "")
            col = r"\c&H0000D7FF&" if hi else ""
            ev.append(f"Dialogue: 0,{ts(cur)},{ts(cur + d)},Word,,0,0,0,,"
                      + r"{\fscx72\fscy72\t(0,110,\fscx100\fscy100)" + col + "}" + txt)
    with open(path, "w", encoding="utf-8") as f:
        f.write(WORD_HEAD.format(font=font, size=size) + "\n".join(ev) + "\n")


def fit_shot(i, dur, slot):
    """Filter for input i: speed-fit (0.75x-1.25x) to the slot, then trim / hold the last frame."""
    r = max(0.75, min(1.25, slot / dur))
    return (f"[{i}:v]setpts=PTS*{r:.4f},trim=duration={slot:.3f},"
            f"tpad=stop_mode=clone:stop_duration={max(0.0, slot - dur * r) + 0.1:.3f},trim=duration={slot:.3f},"
            f"setpts=PTS-STARTPTS,fps=24,scale=1080:1920:flags=lanczos,setsar=1[s{i}]")


def probe_duration(path):
    out = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                   "-of", "default=nw=1:nk=1", path], text=True)
    return float(out.strip())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", help="single picture track")
    ap.add_argument("--shots", help="comma list of mp4s, one per narration line (multi-shot edit)")
    ap.add_argument("--words", action="store_true", help="one-word pop captions instead of phrases")
    ap.add_argument("--fontsdir", default=None)
    ap.add_argument("--narration", required=True)
    ap.add_argument("--timings", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--font", default="Noto Sans Devanagari")
    ap.add_argument("--size", type=int, default=74)
    ap.add_argument("--bed", type=float, default=0.10, help="ambient bed level (0 = off)")
    a = ap.parse_args()

    timings = json.load(open(a.timings, encoding="utf-8"))
    nar = probe_duration(a.narration)
    total = LEAD + nar + TAIL
    ass = os.path.splitext(a.out)[0] + ".ass"
    if a.words:
        write_words_ass(timings, ass, a.font, a.size)
    else:
        write_ass(timings, ass, a.font, a.size)
    ms = int(LEAD * 1000)
    sub = f"subtitles={ass}" + (f":fontsdir={a.fontsdir}" if a.fontsdir else "")

    if a.shots:
        shots = a.shots.split(",")
        assert len(shots) == len(timings), f"{len(shots)} shots but {len(timings)} narration lines"
        bounds = [0.0] + [LEAD + t["start"] for t in timings[1:]] + [total]
        parts = []
        for i, sh in enumerate(shots):
            slot, dur = bounds[i + 1] - bounds[i], probe_duration(sh)
            print(f"[assemble] shot {i}: {dur:.2f}s -> slot {slot:.2f}s")
            parts.append(fit_shot(i, dur, slot))
        n = len(shots)
        vgraph = ";".join(parts) + ";" + "".join(f"[s{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0,{sub}[v];"
        inputs = sum((["-i", sh] for sh in shots), []) + ["-i", a.narration]
        ai, vid = n, sum(bounds[i + 1] - bounds[i] for i in range(n))
    else:
        vid = probe_duration(a.video)
        hold = max(0.0, total - vid)
        vgraph = f"[0:v]tpad=stop_mode=clone:stop_duration={hold:.3f},scale=1080:1920:flags=lanczos,{sub}[v];"
        inputs, ai = ["-i", a.video, "-i", a.narration], 1

    fc = (
        vgraph +
        f"[{ai}:a]aresample=48000,adelay={ms}|{ms},apad,asplit[n1][n2];"
        f"anoisesrc=d={total:.2f}:c=brown:a=0.5,lowpass=f=350[nz];"
        f"sine=f=55:d={total:.2f},volume=0.35[s1];"
        f"sine=f=82.4:d={total:.2f},volume=0.22,tremolo=f=0.15:d=0.6[s2];"
        f"[nz][s1][s2]amix=inputs=3:normalize=0,aresample=48000,volume={a.bed},"
        f"afade=t=in:d=1.5,afade=t=out:st={total - 1.5:.2f}:d=1.5,pan=stereo|c0=c0|c1=c0[bed];"
        f"[bed][n1]sidechaincompress=threshold=0.02:ratio=8:attack=15:release=350[duck];"
        f"[duck][n2]amix=inputs=2:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[a]"
    )
    cmd = ["ffmpeg", "-y", "-loglevel", "error", *inputs,
           "-filter_complex", fc, "-map", "[v]", "-map", "[a]", "-t", f"{total:.3f}",
           "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-pix_fmt", "yuv420p", "-r", "24",
           "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", a.out]
    print("[assemble] picture %.2fs narration %.2fs -> %.2fs" % (vid, nar, total))
    subprocess.run(cmd, check=True)
    print("[assemble] wrote", a.out, "+", ass)


if __name__ == "__main__":
    main()
