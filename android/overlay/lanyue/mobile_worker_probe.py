import sys,time
v=sys.stdin.read()
if v=="LANYUE_STOP_PROBE":
 print("STOP_READY",flush=True);time.sleep(20);raise SystemExit(9)
if v!="LANYUE_ANDROID_PROBE":raise SystemExit(2)
print(v+":OK",flush=True)
print("LANYUE_WORKER_STDERR:OK",file=sys.stderr,flush=True)
