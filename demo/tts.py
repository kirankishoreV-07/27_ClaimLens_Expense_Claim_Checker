"""Narration in the ElevenLabs 'George' voice (same voice as the Bosch demo). Key from the gitignored .env."""
import json, os, pathlib, subprocess, sys, urllib.request

ROOT = pathlib.Path(__file__).resolve().parent
VOICE = "JBFqnCBsd6RMkjVDRZzb"  # George - warm, captivating storyteller
key = next((l.split("=", 1)[1].strip() for l in (ROOT.parent / ".env").read_text().splitlines()
            if l.startswith("ELEVENLABS_API_KEY=")), None) or sys.exit("ELEVENLABS_API_KEY missing in .env")
out = ROOT / "build" / "vo"; out.mkdir(parents=True, exist_ok=True)
for seg in json.loads((ROOT / "narration.json").read_text()):
    f = out / f"{seg['id']}.mp3"
    if f.exists() and f.with_suffix(".txt").exists() and f.with_suffix(".txt").read_text() == seg["text"]:
        continue
    req = urllib.request.Request(
        f"https://api.elevenlabs.io/v1/text-to-speech/{VOICE}?output_format=mp3_44100_128",
        data=json.dumps({"text": seg["text"], "model_id": "eleven_multilingual_v2",
                         "voice_settings": {"stability": 0.5, "similarity_boost": 0.75, "style": 0.0}}).encode(),
        headers={"xi-api-key": key, "Content-Type": "application/json"})
    f.write_bytes(urllib.request.urlopen(req, timeout=60).read())
    f.with_suffix(".txt").write_text(seg["text"])
durs = {}
for f in sorted(out.glob("*.mp3")):
    d = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(f)],
                       capture_output=True, text=True).stdout.strip()
    durs[f.stem] = round(float(d), 2)
(ROOT / "build" / "durations.json").write_text(json.dumps(durs, indent=1))
print(durs, "total", round(sum(durs.values()), 1))
