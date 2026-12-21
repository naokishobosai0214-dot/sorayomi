#!/bin/bash
# そら読み 天気図アーカイブ: 気象庁の図を /sorayomi/a/ にためる(cron 30分ごと)
cd /home/nnaoo0214/sorayomi-bin || exit 1
exec 9>/home/nnaoo0214/sorayomi-bin/.lock
flock -n 9 || exit 0
/usr/bin/python3 collect.py --local /home/nnaoo0214/nnaoo0214.xsrv.jp/public_html/sorayomi/a > last.log 2>&1
rc=$?
echo "$(date "+%F %T") rc=$rc $(tail -1 last.log)" >> runs.log
tail -n 2000 runs.log > runs.tmp && mv runs.tmp runs.log
