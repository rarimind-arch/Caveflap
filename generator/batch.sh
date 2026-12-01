#!/bin/bash
# 28 videos: 7 per mode, interleaved
cd /home/claude/gen
modes=(ring spikes hole race)
run() { i=$1; m=${modes[$((i % 4))]}; f=$(printf "out/lfs_%02d.mp4" $i); [ -f "$f.json" ] || python3 gen.py $m $((i + 11)) $f >> out/log.txt 2>&1; }
export -f run 2>/dev/null
for i in $(seq 0 27); do echo $i; done | xargs -P 2 -I{} bash -c "$(declare -f run); modes=(ring spikes hole race); run {}"
echo DONE >> out/log.txt
