#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Report the latest consecutive check-in dates visible in the points ledger."""

import argparse
import os
import shutil
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import checkin


def visible_streak(entries, today):
    return _streak_from_days(checkin.checkin_days(entries), today)


def _streak_from_days(days, today):
    credited_dates = set()
    for day, verdict in days.items():
        if verdict != 'credited':
            continue
        try:
            entry_date = date.fromisoformat(day)
        except ValueError:
            continue
        if entry_date <= today:
            credited_dates.add(entry_date)

    if not credited_dates:
        return 0, None
    last_date = max(credited_dates)
    count = 0
    cursor = last_date
    while cursor in credited_dates:
        count += 1
        cursor -= timedelta(days=1)
    return count, last_date


def describe_streak(entries, today):
    days = checkin.checkin_days(entries)
    return format_streak(*_streak_from_days(days, today), today, days.get(today.isoformat()) == 'debited')


def format_streak(count, last_date, today, debited=False):
    if debited:
        warning = '⚠️ ' + checkin.DEBIT_WARNING + '。'
        if last_date is None:
            return warning
        return warning + f'最近可见的正积分签到日为 {last_date}，截至该日连续 {count} 天。'
    if last_date is None:
        return '前 10 条可见流水中无明确签到入账，签到状态待确认。'
    report = f'最近可见签到为 {last_date}，截至该日可见流水连续 {count} 天。'
    if last_date < today:
        report += '今日签到入账仍待确认。'
    return report


def notify_termux(counts, failed):
    title = 'GLaDOS 流水读取异常' if failed else 'GLaDOS 流水核对完成'
    body = counts or '请检查本机配置。'
    if not send_local_notification(title, body):
        print(f'本地通知命令未成功。{title}。{body}')


def send_local_notification(title, body):
    binary = shutil.which('termux-notification')
    if binary:
        try:
            result = subprocess.run([binary, '--title', title, '--content', body],
                                    timeout=15, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return result.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            pass
    return False


def test_notification():
    ok = send_local_notification('GLaDOS 通知测试', '这是本机测试消息，未查询账号或执行签到。')
    print('通知命令已接受；请查看手机通知栏。' if ok else '通知命令未成功，请检查 Termux:API 和通知权限。')
    return 0 if ok else 1


def main(*, termux_notify=False):
    cookies = checkin.get_cookies()
    details = []
    failed = False
    confirmed = 0
    debited = 0
    unread = 0
    counts = ''
    if not cookies:
        details.append('❌ GLADOS_COOKIE 为空或格式无法解析，请检查当前环境的配置。')
        failed = True
    elif not checkin.log_user_agent_configuration():
        details.append('❌ GLADOS_USER_AGENT 配置格式无效，请查看运行日志中的配置提示。')
        failed = True
    else:
        today = checkin.beijing_now().date()
        for index, cookie in enumerate(cookies, start=1):
            client = checkin.GLaDOS(cookie)
            if client.get_points():
                days = checkin.checkin_days(client.recent_entries)
                outcome = days.get(today.isoformat())
                line = format_streak(*_streak_from_days(days, today), today, outcome == 'debited')
                confirmed += int(outcome == 'credited')
                debited += int(outcome == 'debited')
            else:
                line = f'❌ 积分流水读取失败：{client.points_error}。今日入账待核对。'
                failed = True
                unread += 1
            details.append(f'账号 {index}：{line}' if len(cookies) > 1 else line)
        counts = checkin.ledger_counts_text(confirmed, len(cookies) - confirmed - debited - unread, unread, debited)
        details.insert(0, f'{today}（北京时间）：{counts}')

    report = '\n\n'.join(details)
    print(report)
    summary = os.environ.get('GITHUB_STEP_SUMMARY')
    if summary:
        with Path(summary).open('a', encoding='utf-8') as output:
            output.write(
                f'## 签到流水只读核对\n\n{report}\n\n'
                '只计入返回的前 10 条流水中明确标为签到的正变动。同日出现签到扣分则单独提醒，不计入连续天数。'
                '日期按北京时间，同一天只统计一次，流水来源无法归属到某个脚本。\n'
            )
    if termux_notify:
        notify_termux(counts, failed)
    return int(failed)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--test-notification', action='store_true', help='仅测试本地通知，无需账号')
    modes.add_argument('--termux-notify', action='store_true', help='在安卓 Termux 通知栏显示入账账号数')
    args = parser.parse_args()
    sys.exit(test_notification() if args.test_notification else main(termux_notify=args.termux_notify))
