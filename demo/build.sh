#!/usr/bin/env bash
# Join the recorded clips (build/clips) with the George narration (build/vo) -> docs/media/ClaimLens-demo.mp4
set -euo pipefail
cd "$(dirname "$0")"
OUT=../docs/media/ClaimLens-demo.mp4; mkdir -p ../docs/media build/seg
LEAD=0.3
for id in $(python3 -c "import json;print(' '.join(s['id'] for s in json.load(open('narration.json'))))"); do
  len=$(ffprobe -v error -show_entries format=duration -of csv=p=0 build/clips/$id.mp4)
  ffmpeg -v error -y -i build/clips/$id.mp4 -i build/vo/$id.mp3 \
    -filter_complex "[1:a]adelay=${LEAD/./}00|${LEAD/./}00,apad,atrim=0:$len,aresample=48000,loudnorm=I=-16:TP=-1.5:LRA=11[a]" \
    -map 0:v -map "[a]" -c:v copy -c:a aac -b:a 160k -ar 48000 -t $len build/seg/$id.mp4
  echo "file 'seg/$id.mp4'" 
done > build/list.txt
ffmpeg -v error -y -f concat -safe 0 -i build/list.txt -c copy build/joined.mp4
D=$(ffprobe -v error -show_entries format=duration -of csv=p=0 build/joined.mp4)
ffmpeg -v error -y -i build/joined.mp4 -vf "fade=in:0:15,fade=out:st=$(python3 -c "print($D-0.6)"):d=0.6" \
  -af "afade=in:st=0:d=0.3,afade=out:st=$(python3 -c "print($D-0.6)"):d=0.6" \
  -c:v libx264 -crf 20 -preset slow -pix_fmt yuv420p -movflags +faststart -c:a aac -b:a 160k "$OUT"
ffprobe -v error -show_entries format=duration,size -of compact "$OUT"
