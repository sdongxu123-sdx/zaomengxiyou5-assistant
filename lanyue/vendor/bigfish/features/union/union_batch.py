"""多账号并行执行联盟贡献 / 九灵元圣 / 联盟药园；每个账号一条独立连接。"""
import json
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ACTION_NAMES = {"boss": "九灵元圣", "devote": "联盟贡献", "garden": "联盟药园",
                "roster": "名单读取"}

# 失败原因只回传固定文案：第三方登录响应可能带认证数据，不能进界面。
FAILURE_HINTS = {"RuntimeError": "连接或服务器操作异常（详见运行日志）",
                 "TimeoutError": "连接或进档超时"}


def report(account, slot, phase, detail="", extra=None):
    """向界面回传一行结构化状态；标记行不进日志文件，只驱动名单表格。"""
    row = {"uid": str(account["uid"]), "name": account.get("username", str(account["uid"])),
           "slot": int(slot), "phase": phase, "detail": detail}
    row.update(extra or {})
    print("__UNION_BATCH__" + json.dumps(row, ensure_ascii=False), flush=True)


def load_jobs(path):
    rows = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(rows, list) or not rows:
        raise ValueError("请至少添加一个账号")
    jobs, seen = [], set()
    for row in rows:
        slot = int(row["slot"])
        if not 0 <= slot <= 7:
            raise ValueError("存档须为0～7")
        account = json.loads(Path(row["path"]).read_text(encoding="utf-8"))
        uid = str(account["uid"])
        if uid in seen:
            raise ValueError("同一账号只能选择一个存档，避免互相挤下线")
        seen.add(uid)
        # 二级密码优先取环境变量：界面那侧绝不把它写进本轮清单文件
        account['_garden_password'] = (os.environ.get("ZM5_GARDEN_PASSWORD")
                                       or row.get('garden_password', ''))
        jobs.append((account, slot))
    return jobs


def run_batch(options):
    from teacher_trial import connect, enter
    from union_boss import run
    jobs = load_jobs(options.batch_file)

    def worker(account, slot):
        label = "%s / 槽%s" % (account.get("username", account["uid"]), slot)
        report(account, slot, "running")
        try:
            if options.action == "roster":
                row = read_roster(account, slot, label)
                report(account, slot, "ok", row.get("leagueName") or "未加入联盟", row)
                return True
            if options.action == "garden":
                import copy
                from union_garden import run_garden
                garden_options = copy.copy(options)
                garden_options.garden_password = account.get('_garden_password', '')
                result = run_garden(account, slot, label, garden_options)
                detail = "药园处理完成" if result else "药园未处理成功"
            elif options.action == "devote":
                result = run_devote(account, slot, label)
                detail = "灵魂贡献成功" if result else "贡献未执行，点券不变"
            else:
                result = run(options.level, options.percent_per_minute,
                             options.max_seconds, options.expected_dps,
                             options.target_percent, options.idle_only,
                             not options.no_target, options.idle_mode,
                             connector=lambda: connect(account, slot)[0],
                             entry=lambda flow: enter(flow, slot), label=label)
                detail = "服务器结算成功，奖励在邮件领取" if result else "未取得成功结算"
                print("[%s] %s；奖励请在邮件中领取" %
                      (label, "服务器结算成功" if result else "未取得成功结算"), flush=True)
            report(account, slot, "ok" if result else "fail", detail)
            return result
        except ValueError as exc:
            # 自家校验的 ValueError 只有中文提示（未加入联盟、贡献不足、缺二级密码等），
            # 可以直接上界面；第三方响应一律从 connect/enter 的 RuntimeError 抛出。
            print("[%s] 执行失败：%s，其他账号继续" % (label, exc), flush=True)
            report(account, slot, "fail", str(exc))
            return False
        except Exception as exc:
            # 不输出登录异常详情，防止第三方响应包含认证数据。
            print("[%s] 执行失败（%s），其他账号继续" %
                  (label, type(exc).__name__), flush=True)
            report(account, slot, "fail", FAILURE_HINTS.get(type(exc).__name__, "执行异常"))
            return False

    with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
        futures = [pool.submit(worker, account, slot) for account, slot in jobs]
        results = [future.result() for future in as_completed(futures)]
    print("[多账号%s] 成功 %s / %s" %
          (ACTION_NAMES[options.action], sum(results), len(results)), flush=True)
    return all(results)


def run_devote(account, slot, label):
    from teacher_trial import connect, enter
    flow, info = connect(account, slot)
    try:
        if not (info.get("league") or {}).get("leagueId"):
            raise ValueError("未加入联盟")
        before = flow.request("connector.roleHandler.getUserInfo", {}).get("user") or {}
        if "ticket" not in before:
            raise ValueError("无法核对点券")
        # 配置第1档消耗1000灵魂，每日1次；第2档消耗500点券，不提供。
        reply = flow.request("scene.leagueHandler.leagueDevote", {"devoteId": 1})
        after = flow.request("connector.roleHandler.getUserInfo", {}).get("user") or {}
        if after.get("ticket") != before["ticket"]:
            raise RuntimeError("点券余额发生变化")
        if reply.get("code") != 200 or reply.get("error"):
            print("[%s] 贡献未执行：%s；点券不变" %
                  (label, reply.get("error") or reply.get("code")), flush=True)
            return False
        print("[%s] 灵魂贡献成功；奖励 %s；点券 %s→%s" %
              (label, reply.get("give"), before["ticket"], after["ticket"]), flush=True)
        return True
    finally:
        flow.disconnect()


def read_roster(account, slot, label):
    """只读一遍联盟归属、主角色与药园概况；不做任何写操作，供界面标注执行名单。"""
    from teacher_trial import connect
    from union_garden import catalog, soil_at, summary
    from weekly_unlock import char_powers, format_power
    flow, info = connect(account, slot)
    try:
        league = info.get("league") or {}
        p1 = info.get("p1") if isinstance(info.get("p1"), dict) else {}
        chars = char_powers(info)
        row = {"roleName": info.get("name") or "",
               "p1Name": str(p1.get("name") or ""),
               "p1Level": chars["p1Level"],
               "p1Power": chars["p1Power"],
               "leagueName": league.get("leagueName") or "",
               "leagueId": league.get("leagueId") or 0,
               "contribution": league.get("unionMoney"),
               "soils": {}}
        garden = flow.request("scene.gardenHandler.getGardenInfo", {}).get("garden")
        if isinstance(garden, dict) and str(garden.get("uid")) == str(account["uid"]):
            row["soils"] = summary(garden, catalog())
        else:
            print("[%s] 药园概况未读到：%s" % (label, "服务器未返回本号药园"), flush=True)
        level = "-" if row["p1Level"] is None else "Lv%s" % row["p1Level"]
        print("[%s] 联盟：%s；贡献 %s；主角色 %s %s %s；地块 %s" %
              (label, row["leagueName"] or "未加入", row["contribution"],
               row["p1Name"] or "-", level, format_power(row["p1Power"]),
               "、".join("%s%s" % (k, v) for k, v in sorted(row["soils"].items())) or "无"),
              flush=True)
        return row
    finally:
        flow.disconnect()


if __name__ == "__main__":
    import argparse
    import sys
    parser = argparse.ArgumentParser(description="多账号联盟贡献 / 联盟Boss")
    parser.add_argument("--batch-file", required=True)
    parser.add_argument("--action", choices=["boss", "devote", "garden", "roster"], required=True)
    parser.add_argument("--garden-pick", action="store_true")
    parser.add_argument("--garden-uproot", action="store_true")
    parser.add_argument("--garden-plant", type=int, default=0)
    parser.add_argument("--garden-mode", choices=['direct','buy'], default='direct')
    parser.add_argument("--garden-count", type=int, default=1)
    parser.add_argument("--level", type=int, default=0)
    parser.add_argument("--percent-per-minute", type=float, default=0.2)
    parser.add_argument("--max-seconds", type=int, default=0)
    parser.add_argument("--expected-dps", type=float)
    parser.add_argument("--target-percent", type=float, default=5)
    parser.add_argument("--idle-only", action="store_true")
    parser.add_argument("--no-target", action="store_true")
    parser.add_argument("--idle-mode", action="store_true")
    parser.add_argument("--idle-after-02", action="store_true",
                        help="服务器累计伤害达到最大血量0.2%%后挂机")
    options = parser.parse_args()
    if options.idle_after_02:
        options.target_percent = 0.2
        options.idle_mode = True
        options.no_target = False
        options.idle_only = False
    sys.exit(0 if run_batch(options) else 1)
