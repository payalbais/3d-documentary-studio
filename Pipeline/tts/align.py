"""Word-level timings for the narration we generated ourselves.

We already know each line's exact start/end (hindi_tts.py renders line by line), so each line's audio is
cut out and transcribed with faster-whisper (MIT) using word timestamps; the recognised characters are
aligned to OUR script text (difflib), so every script word gets a real start time even when Whisper
spells a word differently. Falls back to character-share timing if recognition fails.

  python align.py --wav narration.wav --timings timings.json [--model small]
Adds "words": [{"w", "start", "end"}] (absolute seconds) to every line in timings.json.
"""
import argparse, difflib, json, re
import numpy as np
import soundfile as sf

PUNCT = re.compile(r"[\s\.,!?;:।॥\"'“”‘’\-–—*()]")


def norm(s):
    return PUNCT.sub("", s)


def proportional(words, t0, t1):
    wts = [len(norm(w)) + 2 for w in words]
    tot = sum(wts) or 1
    out, cur = [], t0
    for w, k in zip(words, wts):
        d = (t1 - t0) * k / tot
        out.append({"w": w, "start": round(cur, 3), "end": round(cur + d, 3)})
        cur += d
    return out


def align_line(model, audio, sr, line):
    words = line.get("display", line["text"]).split()
    t0, t1 = line["start"], line["end"]
    seg = audio[int(t0 * sr):int(t1 * sr)]
    try:
        segs, _ = model.transcribe(seg.astype(np.float32), language="hi", word_timestamps=True,
                                   initial_prompt=line["text"], beam_size=5, vad_filter=False)
        rec = [w for s in segs for w in (s.words or [])]
    except Exception as e:  # noqa: BLE001
        print("[align] whisper failed:", e)
        rec = []
    if not rec:
        return proportional(words, t0, t1), 0.0
    # character -> time map of the recognised text
    rchars, rtimes = [], []
    for w in rec:
        cs = norm(w.word)
        for i, ch in enumerate(cs):
            rchars.append(ch)
            rtimes.append(w.start + (w.end - w.start) * i / max(1, len(cs)))
    schars, owner = [], []
    for wi, w in enumerate(words):
        for ch in norm(w):
            schars.append(ch)
            owner.append(wi)
    sm = difflib.SequenceMatcher(None, schars, rchars, autojunk=False)
    t_of = [None] * len(schars)
    for a, b, n in sm.get_matching_blocks():
        for k in range(n):
            t_of[a + k] = rtimes[b + k]
    starts = [None] * len(words)
    for i, wi in enumerate(owner):
        if starts[wi] is None and t_of[i] is not None:
            starts[wi] = t_of[i]
    ratio = sm.ratio()
    # fill gaps by interpolation, keep monotonic
    prop = proportional(words, 0.0, t1 - t0)
    for i in range(len(words)):
        if starts[i] is None:
            prev = next((starts[j] for j in range(i - 1, -1, -1) if starts[j] is not None), None)
            starts[i] = prop[i]["start"] if prev is None else max(prev + 0.05, prop[i]["start"])
    for i in range(1, len(starts)):
        starts[i] = max(starts[i], starts[i - 1] + 0.06)
    out = []
    for i, w in enumerate(words):
        s = t0 + starts[i]
        e = t0 + starts[i + 1] if i + 1 < len(words) else t1
        out.append({"w": w, "start": round(min(s, t1 - 0.05), 3), "end": round(min(e, t1), 3)})
    return out, ratio


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--wav", required=True)
    ap.add_argument("--timings", required=True)
    ap.add_argument("--model", default="small")
    a = ap.parse_args()
    from faster_whisper import WhisperModel
    model = WhisperModel(a.model, device="cpu", compute_type="int8")
    audio, sr = sf.read(a.wav)
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    if sr != 16000:  # whisper wants 16 kHz
        n = int(len(audio) * 16000 / sr)
        audio = np.interp(np.linspace(0, len(audio) - 1, n), np.arange(len(audio)), audio)
        sr = 16000
    T = json.load(open(a.timings, encoding="utf-8"))
    for line in T:
        line["words"], r = align_line(model, audio, sr, line)
        print(f"[align] match {r:.2f}: " + " | ".join(f"{w['w']}@{w['start']:.2f}" for w in line["words"]))
    json.dump(T, open(a.timings, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
