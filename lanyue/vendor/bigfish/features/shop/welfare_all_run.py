"""活动福利多账号一键领取/购买：遍历账号下有角色的存档，逐个领取免费礼包、用灵魂购买本期商品。

只对「商品日期在期内」的商品执行；每个存档每个商品最多发送一次真实请求，失败不自动重试。
"""
import argparse
import json
import sys
import time
import traceback
from concurrent.futures import ThreadPoolExecutor

import os
_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _root not in sys.path:
    sys.path.insert(0, _root)
import bootstrap_paths  # noqa: E402,F401  功能域子目录进 sys.path

import activity_welfare_data as data
import weekly_shop_run as shop

ACCOUNT_GAP_SECONDS = 5
MAX_WORKERS = 8
# 服务器按业务规则挡下（已领/已买/余额不足）时按跳过处理，不当成脚本异常抛栈
SKIP_HINTS = tuple(shop.REJECT_HINTS) + ('不足',)


def product_label(product):
    price = '免费' if product['free'] else shop.readable_costs(product['costs'])
    return '%s（%s/%s，%s）' % (product['name'], product['source'], product['id'], price)


def run_account(job, products):
    """单个账号：登录一次，遍历有角色存档和所有在期商品。"""
    from black_market_run import connect_account, records_map, has_role
    name = str(job.get('name') or os.path.basename(job['path']))
    counts = {'ok': 0, 'warn': 0, 'skipped': 0, 'failed': 0}
    with open(job['path'], encoding='utf-8') as stream:
        account = json.load(stream)
    flow = None
    try:
        flow, user = connect_account(account)
        slots = sorted(index for index, rec in records_map(user).items() if has_role(rec))
        if not slots:
            raise RuntimeError('没有有角色的存档槽')
        print('[活动福利][%s] 有角色存档：%s'
              % (name, '、'.join(str(slot) for slot in slots)), flush=True)
        for position, slot in enumerate(slots):
            if position:
                time.sleep(shop.SLOT_GAP_SECONDS)
            print('[活动福利][%s] 槽位 %d 开始' % (name, slot), flush=True)
            for product in products:
                print('[活动福利][%s] 槽位 %d：%s'
                      % (name, slot, product_label(product)), flush=True)
                try:
                    result = shop.buy_one_slot(flow, slot, product)
                except Exception as exc:
                    text = str(exc)
                    if any(hint in text for hint in SKIP_HINTS):
                        counts['skipped'] += 1
                        print('[活动福利][%s] 槽位 %d 跳过：%s' % (name, slot, text), flush=True)
                    else:
                        counts['failed'] += 1
                        print('[活动福利][%s] 槽位 %d 失败：%s' % (name, slot, text), flush=True)
                    continue
                counts[result['status']] += 1
        return counts
    finally:
        if flow is not None:
            try:
                flow.disconnect()
            except Exception:
                pass


def _merge(total, counts):
    for key in total:
        total[key] += counts[key]


def _finish_account(name, counts):
    print('[活动福利][%s] 完成：成功 %d、核对异常 %d、跳过 %d、失败 %d'
          % (name, counts['ok'], counts['warn'], counts['skipped'], counts['failed']),
          flush=True)


def run(options):
    try:
        with open(options.batch_file, encoding='utf-8') as stream:
            jobs = json.load(stream)
    except (OSError, ValueError) as exc:
        print('[活动福利] 账号清单读取失败：%s' % exc, flush=True)
        return 1
    jobs = [job for job in jobs if isinstance(job, dict) and job.get('path')]
    if not jobs:
        print('[活动福利] 账号清单为空', flush=True)
        return 1
    try:
        products = data.weekly_products()
    except Exception as exc:
        print('[活动福利] 读取活动配置失败：%s' % exc, flush=True)
        return 1
    if not products:
        print('[活动福利] 当前配置没有在期商品，未执行', flush=True)
        return 1

    print('[活动福利] 多账号一键领取/购买：%d 个账号、%d 个在期商品'
          % (len(jobs), len(products)), flush=True)
    for product in products:
        print('[活动福利] 商品：' + product_label(product), flush=True)

    total = {'ok': 0, 'warn': 0, 'skipped': 0, 'failed': 0}
    failed_accounts = 0
    workers = max(1, min(MAX_WORKERS, int(options.workers or 1)))

    def job_run(job):
        name = str(job.get('name') or os.path.basename(job['path']))
        try:
            counts = run_account(job, products)
        except Exception as exc:
            print('[活动福利][%s] 失败：%s: %s' % (name, type(exc).__name__, exc), flush=True)
            print(traceback.format_exc().strip(), flush=True)
            return None
        _finish_account(name, counts)
        return counts

    if workers == 1:
        for position, job in enumerate(jobs):
            if position:
                time.sleep(ACCOUNT_GAP_SECONDS)
            counts = job_run(job)
            if counts is None:
                failed_accounts += 1
            else:
                _merge(total, counts)
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for counts in pool.map(job_run, jobs):
                if counts is None:
                    failed_accounts += 1
                else:
                    _merge(total, counts)

    ok_accounts = len(jobs) - failed_accounts
    print('[活动福利] 全部完成：账号 %d/%d，成功 %d、核对异常 %d、跳过 %d、失败 %d'
          % (ok_accounts, len(jobs), total['ok'], total['warn'], total['skipped'],
             total['failed']), flush=True)
    return 0 if not failed_accounts else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--batch-file', required=True,
                        help='批量清单 JSON：[{name, path}]')
    parser.add_argument('--workers', type=int, default=1,
                        help='账号级并发（1–%d，默认 1，串行更安全）' % MAX_WORKERS)
    args = parser.parse_args()
    return run(args)


if __name__ == '__main__':
    sys.exit(main())
