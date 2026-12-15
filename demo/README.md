# Demo video

`docs/media/ClaimLens-demo.mp4` is recorded from the real console, not mocked: the scenes drive a running
ClaimLens server with Playwright, and the narration uses the ElevenLabs "George" voice.

```bash
uv run claimlens serve &                          # local server (Ollama optional: sample bills are cached)
python3 demo/tts.py                               # narration -> demo/build/vo (needs ELEVENLABS_API_KEY in .env)
uv run --with playwright python demo/record.py http://127.0.0.1:8000 [demo_url]   # one clip per line
demo/build.sh                                     # clips + narration -> docs/media/ClaimLens-demo.mp4
```

The script is in `narration.json`. Timing in the video is real except for scene cuts. The figures quoted
come from `predictions/metrics_test.json`.
