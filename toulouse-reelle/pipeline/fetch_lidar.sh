#!/bin/bash
# 中心に近い順に LiDAR HD の点群を落とす
cd /tmp/claude-0/s/116566822573/scratchpad/raw/lidar
python3 -c "
import json
for o in json.load(open('list.json')): print(o[2])" | xargs -P 4 -I{} bash -c '
f=$(basename {}); [ -s "$f" ] && exit 0
for i in 1 2 3 4 5; do curl -sS -f -m 1500 -o "$f.part" "{}" && mv "$f.part" "$f" && echo "OK $f $(stat -c %s $f)" && exit 0; sleep $((i*5)); done; echo "FAIL $f"'
echo ALLDONE
