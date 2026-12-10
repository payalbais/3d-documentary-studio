"""Hindi narration with AI4Bharat Indic Parler-TTS (Apache-2.0), CPU-friendly.

Input : UTF-8 text file, one sentence per line (blank lines ignored).
Output: narration.wav (all lines joined with short pauses) + timings.json
        [{"i", "text", "start", "end"}] in seconds -> used for subtitles + shot timing.

  python hindi_tts.py --text samples/stepwell_test.txt --out out/
Needs env HF_TOKEN (model is gated: accept terms on its Hugging Face page once).
"""
import argparse, json, os, time

import numpy as np
import soundfile as sf
import torch
from parler_tts import ParlerTTSForConditionalGeneration
from transformers import AutoTokenizer

MODEL = "ai4bharat/indic-parler-tts"
DEFAULT_VOICE = ("Rohit speaks with a confident, engaging and slightly dramatic tone at a moderate pace, "
                 "like a documentary narrator. The recording is very clear and close-up, with no background noise.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--text", required=True)
    ap.add_argument("--out", default="out")
    ap.add_argument("--voice", default=DEFAULT_VOICE)
    ap.add_argument("--pause", type=float, default=0.35, help="silence between lines (s)")
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    lines = [l.strip() for l in open(a.text, encoding="utf-8") if l.strip()]
    torch.manual_seed(a.seed)
    torch.set_num_threads(os.cpu_count() or 4)

    t0 = time.time()
    tok = os.environ.get("HF_TOKEN")
    model = ParlerTTSForConditionalGeneration.from_pretrained(MODEL, token=tok).eval()
    tokenizer = AutoTokenizer.from_pretrained(MODEL, token=tok)
    desc_tok = AutoTokenizer.from_pretrained(model.config.text_encoder._name_or_path)
    sr = model.config.sampling_rate
    print(f"[tts] model loaded in {time.time() - t0:.1f}s  sr={sr}  lines={len(lines)}")

    desc = desc_tok(a.voice, return_tensors="pt")
    pause = np.zeros(int(a.pause * sr), dtype=np.float32)
    chunks, timings, cur = [], [], 0.0
    for i, line in enumerate(lines):
        t = time.time()
        p = tokenizer(line, return_tensors="pt")
        with torch.inference_mode():
            gen = model.generate(input_ids=desc.input_ids, attention_mask=desc.attention_mask,
                                 prompt_input_ids=p.input_ids, prompt_attention_mask=p.attention_mask)
        audio = gen.cpu().numpy().squeeze().astype(np.float32)
        nz = np.where(np.abs(audio) > 0.01)[0]  # trim leading/trailing silence
        if len(nz):
            audio = audio[max(0, nz[0] - int(0.05 * sr)): nz[-1] + int(0.1 * sr)]
        dur = len(audio) / sr
        timings.append({"i": i, "text": line, "start": round(cur, 3), "end": round(cur + dur, 3)})
        chunks += [audio, pause]
        cur += dur + a.pause
        print(f"[tts] line {i + 1}/{len(lines)} {dur:.2f}s audio in {time.time() - t:.1f}s")

    wav = np.concatenate(chunks[:-1]) if chunks else np.zeros(1, dtype=np.float32)
    peak = float(np.max(np.abs(wav))) or 1.0
    wav = wav / peak * 0.89  # normalise to about -1 dBFS
    sf.write(os.path.join(a.out, "narration.wav"), wav, sr)
    json.dump(timings, open(os.path.join(a.out, "timings.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"[tts] done: {len(wav) / sr:.2f}s narration, total {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
