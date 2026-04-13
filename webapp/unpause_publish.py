import os, time, datetime, zoneinfo
MADRID = zoneinfo.ZoneInfo("Europe/Madrid")
flag = os.path.join(os.path.dirname(os.path.abspath(__file__)), "publish_paused.flag")
target = datetime.datetime.now(MADRID).replace(hour=10, minute=0, second=0) + datetime.timedelta(days=1)
wait = (target - datetime.datetime.now(MADRID)).total_seconds()
if wait > 0:
    print(f"Will unpause publishing at {target.strftime('%Y-%m-%d %H:%M')} Madrid ({wait/3600:.1f}h)")
    time.sleep(wait)
if os.path.exists(flag):
    os.remove(flag)
    print("Publishing unpaused!")
