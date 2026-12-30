"""Bounded, read-only subprocess for the four station pages."""
import contextlib
import io
import json
import sys

from lanyue_station_data import KINDS, MARK, read


def main(args):
    if len(args)!=1 or args[0] not in KINDS:
        return 2
    try:
        with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
            from lanyue_game_status import profile
            from teacher_trial import connect
            account,slot,scope=profile()
            flow,info=connect(account,slot)
            try:
                data=read(flow,info,scope,args[0],accept_secondary=True).data
            finally:
                flow.disconnect()
        print(MARK+json.dumps(data,ensure_ascii=True,allow_nan=False,separators=(",",":")))
        return 0
    except Exception:
        return 1


if __name__=="__main__":
    raise SystemExit(main(sys.argv[1:]))
