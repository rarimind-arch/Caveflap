#!/bin/bash
cd /home/claude/gen
python3 series3.py out3/brazil_day06.mp4 --day 6 --place 2 --rival-place 1 --best 3 --cta "WAS BRAZIL ROBBED?" --winline "ARGENTINA WINS AGAIN" --tries 40 > out3/d6.log 2>&1 &
python3 series3.py out3/brazil_day07.mp4 --day 7 --place 3 --rival-place 2 --best 2 --cta "COMMENT {br} FOR LUCK" --tries 40 > out3/d7.log 2>&1
wait
python3 series3.py out3/brazil_day08.mp4 --day 8 --place 2 --rival-place 5 --winner de --best 2 --cta "7-1 FLASHBACKS?" --winline "GERMANY WINS" --tries 40 > out3/d8.log 2>&1
echo ALLDONE >> out3/d8.log
