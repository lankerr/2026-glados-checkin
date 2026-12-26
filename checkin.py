#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
2026 GLaDOS 自动签到 (积分增强版)

功能：
- 全自动签到
- 精准获取当前积分 (Points)
- 积分达标自动兑换会员天数（默认 500 分兑换 100 天，可配置/关闭）
- PushPlus / Server酱 微信推送（包含积分、剩余天数、签到结果、兑换结果）
- 智能多域名切换 (优先 glados.cloud)
- 支持 Cookie-Editor 导出格式
"""

import html
import hashlib
import json
import math
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

import requests

# Fix Windows Unicode Output
if sys.platform.startswith('win'):
    sys.stdout.reconfigure(encoding='utf-8')

# ================= 配置 =================

# 域名优先级：Cloud 第一
DOMAINS = [
    "https://glados.cloud",
    "https://glados.rocks",
    "https://glados.network",
    "https://glados.space",
    # 旧域名留作最后回退（2026-11-17 实测仍在线）
    "https://glados.one",
]

DEFAULT_USER_AGENT = (
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
    'AppleWebKit/537.36 (KHTML, like Gecko) '
    'Chrome/120.0.0.0 Safari/537.36'
)

HEADERS = {
    'Content-Type': 'application/json;charset=UTF-8',
    'Accept': 'application/json, text/plain, */*',
    'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
    'Sec-Fetch-Dest': 'empty',
    'Sec-Fetch-Mode': 'cors',
    'Sec-Fetch-Site': 'same-origin',
}

NORMAL_CHECKIN_MESSAGES = (
    "checkin! got",
    "checkin repeats! please try tomorrow",
    "today's observation logged",
)

# The current official console obtains a fresh challenge, waits at least 2.5 s,
# and sends SHA-256(nonce + ".glados-observe-v1") with the check-in request.
# Allow a small margin beyond that minimum, as in the reference script in #28.
CHECKIN_CHALLENGE_DELAY = 2.7

# 积分兑换计划 (#11)：消耗 points 积分兑换 days 天会员。
# 通过环境变量 EXCHANGE_PLAN 选择，默认 plan500（500 分兑换 100 天），
# 设为 off 关闭自动兑换。
EXCHANGE_PLANS = {
    "plan100": {"points": 100, "days": 10},
    "plan200": {"points": 200, "days": 30},
    "plan500": {"points": 500, "days": 100},
}

EXCHANGE_DISABLED_VALUES = ("", "off", "no", "none", "false", "0", "disabled")

CURRENT_SESSION_COOKIES = ('gld:sess', 'gld:sess.sig')
LEGACY_SESSION_COOKIES = ('koa:sess', 'koa:sess.sig')

# ================= 工具函数 =================

def beijing_now():
    return datetime.now(timezone(timedelta(hours=8)))


def beijing_time():
    return beijing_now().strftime("%Y-%m-%d %H:%M:%S")


def parse_finite_number(raw):
    """Parse finite int/float or numeric string; reject booleans and non-finite values."""
    if isinstance(raw, bool) or raw is None:
        return None
    if isinstance(raw, (int, float)):
        return float(raw) if math.isfinite(raw) else None
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return None
        try:
            num = float(text)
        except ValueError:
            return None
        return num if math.isfinite(num) else None
    return None


def format_points_number(raw, signed=False):
    """Format point amounts without truncating non-zero decimals (e.g. 14.0 -> 14, 1.5 -> 1.5)."""
    num = parse_finite_number(raw)
    if num is None:
        return None
    if abs(num - round(num)) < 1e-9:
        integer = int(round(num))
        if signed:
            return f"+{integer}" if integer >= 0 else str(integer)
        return str(integer)
    formatted = f"{num:.4f}".rstrip('0').rstrip('.')
    if signed and num >= 0 and not formatted.startswith('+'):
        return '+' + formatted
    return formatted


def format_beijing_timestamp_ms(timestamp):
    """Return (formatted_datetime, YYYY-MM-DD) in Beijing time for a ms epoch timestamp."""
    if isinstance(timestamp, bool) or not isinstance(timestamp, (int, float)) or not math.isfinite(timestamp):
        return None, None
    try:
        dt = datetime.fromtimestamp(timestamp / 1000, timezone(timedelta(hours=8)))
    except (ValueError, OverflowError, OSError):
        return None, None
    return dt.strftime('%Y-%m-%d %H:%M:%S 北京时间'), dt.strftime('%Y-%m-%d')


def log(msg):
    print(f"[{beijing_time()} 北京时间] {msg}", flush=True)

def extract_cookie(raw: str):
    """提取 Cookie，支持请求头及 Cookie-Editor JSON 导出格式。"""
    if not raw:
        return None
    raw = raw.strip()
    raw = re.sub(r'^cookie\s*:\s*', '', raw, flags=re.IGNORECASE)
    
    # GLaDOS 2026 新会话与旧 Koa 会话的 Cookie 请求头格式。
    if any(f'{name}=' in raw for name in CURRENT_SESSION_COOKIES + LEGACY_SESSION_COOKIES):
        return raw
        
    # Cookie-Editor 的 JSON 数组导出，或旧版 {"token": "..."} 格式。
    if raw.startswith(('{', '[')):
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                pairs = []
                for item in parsed:
                    if not isinstance(item, dict):
                        continue
                    name = item.get('name')
                    value = item.get('value')
                    if name and value is not None:
                        pairs.append(f'{name}={value}')
                cookie = '; '.join(pairs)
                return cookie if cookie and get_session_cookie_kind(cookie) else None

            token = parsed.get('token') if isinstance(parsed, dict) else None
            return f'koa:sess={token}' if token else None
        except (json.JSONDecodeError, AttributeError, TypeError):
            return None
        
    # JWT Token
    if raw.count('.') == 2 and '=' not in raw and len(raw) > 50:
        return 'koa:sess=' + raw
        
    # Standard
    return raw


def get_cookie_names(cookie_header):
    """Return Cookie names only; values are deliberately never logged."""
    names = set()
    for item in cookie_header.split(';'):
        name, separator, _ = item.strip().partition('=')
        if separator and name:
            names.add(name)
    return names


def get_session_cookie_kind(cookie_header):
    """Identify a complete current or legacy signed session Cookie pair."""
    names = get_cookie_names(cookie_header)
    if set(CURRENT_SESSION_COOKIES).issubset(names):
        return 'gld'
    if set(LEGACY_SESSION_COOKIES).issubset(names):
        return 'koa'
    return None

def get_cookies():
    raw = os.environ.get("GLADOS_COOKIE", "")
    if not raw:
        log("❌ 未配置 GLADOS_COOKIE")
        return []

    # A Cookie-Editor export is one JSON document. Its formatting newlines
    # and ampersands inside values are not account separators.
    if raw.lstrip().startswith(('{', '[')):
        cookie = extract_cookie(raw)
        return [cookie] if cookie else []
    
    # Split by enter or &
    sep = '\n' if '\n' in raw else '&'
    return [cookie for item in raw.split(sep) if (cookie := extract_cookie(item))]


class UserAgentConfigurationError(ValueError):
    """Invalid local User-Agent input; messages never contain the supplied value."""


def normalize_user_agent(raw):
    """Remove common copy/paste wrappers without altering the browser value."""
    if any((ord(char) < 32 and char not in '\t\r\n') or ord(char) == 127 for char in raw):
        raise UserAgentConfigurationError('含有无效控制字符，请重新复制浏览器的 User-Agent')
    value = raw.strip()
    if not value:
        return '', False
    if '\r' in value or '\n' in value:
        raise UserAgentConfigurationError('含有换行，请粘贴完整单行 User-Agent')
    try:
        value.encode('latin-1')
    except UnicodeEncodeError:
        raise UserAgentConfigurationError(
            '含有不支持的字符，请重新复制浏览器的 User-Agent，不要加入说明文字或中文引号'
        ) from None

    original = value
    prefix_removed = False
    if value.lower().startswith('user-agent:'):
        value = value[len('user-agent:'):].strip()
        prefix_removed = True
    if len(value) >= 2 and value[0] == value[-1]:
        inner = value[1:-1]
        # Apostrophes can be legal product-token characters. Preserve a quoted
        # single token; only unwrap full, space-containing browser strings or
        # an explicitly copied header name. Double quotes are not token chars.
        single_quote_wrapper = value[0] == "'" and (
            not inner or any(char in ' \t' for char in inner)
            or inner.lower().startswith('user-agent:')
        )
        if value[0] == '"' or single_quote_wrapper:
            value = inner.strip()
    if not prefix_removed and value.lower().startswith('user-agent:'):
        value = value[len('user-agent:'):].strip()
    if not value:
        raise UserAgentConfigurationError('只有请求头名称或引号，没有 User-Agent 值')
    if value[0] == '"' or value[-1] == '"':
        raise UserAgentConfigurationError('外层双引号不成对或重复，请只保留 User-Agent 值')
    if len(value) >= 2 and value[0] == value[-1] == "'" and any(char in ' \t' for char in value):
        raise UserAgentConfigurationError('包裹 User-Agent 的单引号重复，请只保留 User-Agent 值')
    if value.lower().startswith('user-agent:'):
        raise UserAgentConfigurationError('请求头名称重复，请只保留 User-Agent 值')
    return value, value != original


def get_browser_headers():
    """Build headers matching the browser that created the login session."""
    user_agent, _ = normalize_user_agent(os.environ.get("GLADOS_USER_AGENT", ""))
    user_agent = user_agent or DEFAULT_USER_AGENT
    headers = {'User-Agent': user_agent}

    chrome = re.search(r'(?:Chrome|Chromium)/(\d+)', user_agent)
    if chrome:
        major = chrome.group(1)
        if 'Macintosh' in user_agent:
            platform = 'macOS'
        elif 'Windows' in user_agent:
            platform = 'Windows'
        elif 'Android' in user_agent:
            platform = 'Android'
        elif 'Linux' in user_agent:
            platform = 'Linux'
        else:
            platform = 'Unknown'

        headers.update({
            'Sec-CH-UA': (
                f'"Chromium";v="{major}", '
                f'"Google Chrome";v="{major}", '
                '"Not_A Brand";v="99"'
            ),
            'Sec-CH-UA-Mobile': '?1' if 'Mobile' in user_agent else '?0',
            'Sec-CH-UA-Platform': f'"{platform}"',
        })

    return headers


def is_turnstile_checkin_result(result):
    """Return True when the server blocks automated check-in with Cloudflare Turnstile."""
    if not isinstance(result, dict):
        return False
    reason = str(result.get('reason', '')).strip().lower()
    message = str(result.get('message', '')).strip().lower()
    return reason == 'turnstile' or 'cloudflare verification failed' in message


def is_non_retryable_checkin_result(result):
    """Return True for authentication/device failures that waiting cannot fix."""
    if not isinstance(result, dict):
        return False
    code = result.get('code')
    reason = str(result.get('reason', '')).strip().lower()
    message = str(result.get('message', '')).strip().lower()
    return (
        code == -2
        or result.get('http_status') in (401, 403)
        or reason == 'device-mismatch'
        or '没有权限' in message
        or 'permission' in message
        or 'unauthorized' in message
        or 'automated check-in detected' in message
    )


def is_missing_api_response(result):
    return not isinstance(result, dict) or result.get('request_failed') is True


CHECKIN_LEDGER_LABELS = {'system:checkin', 'checkin', 'check-in', 'check_in'}


DEBIT_WARNING = '今日签到流水有扣分，请暂停重复提交并在官网核对，原因及来源未确认'


def checkin_days(entries):
    """Classify visible days once. A debit takes priority even if a credit is also visible."""
    days = {}
    for row in entries:
        day = row.get('date')
        if not day or row.get('business') not in CHECKIN_LEDGER_LABELS:
            continue
        amount = parse_finite_number(row.get('change'))
        if not amount:
            continue
        if amount < 0:
            days[day] = 'debited'
        else:
            days.setdefault(day, 'credited')
    return days


def scheduled_precheck(client):
    """Only a readable ledger with no check-in for today can proceed to submission."""
    day = beijing_now().date().isoformat()
    if not client.get_points() or not client.ledger_available:
        return 'unreadable', '未读到有效积分流水，暂停本轮，请在官网核对'
    if day != beijing_now().date().isoformat():
        return 'unreadable', '核对期间跨过北京时间午夜，暂停本轮'
    verdict = checkin_days(client.recent_entries).get(day)
    if verdict == 'debited':
        return verdict, DEBIT_WARNING
    if verdict == 'credited':
        return verdict, '官网今日已有签到入账，跳过重复提交'
    for row in client.recent_entries:
        if row['business'] in CHECKIN_LEDGER_LABELS and (
                not row['date'] or row['date'] < '2000-01-01' or row['date'] >= day):
            return 'uncertain', '签到流水日期或变动待核对，暂停本轮'
    return 'pending', ''


def ledger_counts_text(confirmed, pending, unread, debited=0):
    """Count each account once, independent of notification delivery or retries."""
    parts = [f'已确认签到入账 {confirmed}/{confirmed + pending + unread + debited}']
    if debited:
        parts.insert(0, f'⚠️ 签到扣分 {debited}')
    if pending:
        parts.append(f'待确认 {pending}')
    if unread:
        parts.append(f'读取失败 {unread}')
    return '；'.join(parts)


def reconcile_unknown_submission(client):
    if not client.get_points():
        return '积分流水读取失败，请在官网核对今日入账', False
    today = beijing_now().date().isoformat()
    verdict = checkin_days(client.recent_entries).get(today)
    if verdict == 'debited':
        return DEBIT_WARNING, True
    if verdict == 'credited':
        return '官网今日已有签到入账，本次请求结果仍待确认', False
    return '最近可见流水中未见今日签到入账，请在官网核对', False


def summarize_checkin_failure(result):
    """Describe failures using fixed labels and allowlisted, non-secret metadata."""
    if not isinstance(result, dict):
        return '未收到有效 API 响应；本次请求失败，今日签到状态未知'

    reason = str(result.get('reason', '')).strip().lower()
    message = str(result.get('message', '')).strip().lower()
    if reason == 'submission-unknown':
        label = '签到已尝试提交，结果待核对；本轮停止重复提交'
        if result.get('invalid_response'):
            label += '（响应格式异常）'
    elif reason == 'browser-outcome-unresolved':
        label = '此前浏览器提交待核对；请在官网确认该账号流水后处理本机标记'
    elif reason == 'browser-state-unavailable':
        label = '无法记录浏览器提交状态，已拦截提交；请检查本机状态目录'
    elif reason == 'browser-busy':
        label = '本机浏览器任务已锁定；请先确认是否有任务正在运行'
    elif reason in ('browser-cookie-ambiguous', 'browser-identity-unverified'):
        label = '无法确认浏览器账号，本次未提交；请在官网确认登录账号'
    elif reason in ('browser-manual-incomplete', 'browser-checkin-unavailable'):
        label = '未观察到人工签到，请在官网核对流水'
    elif reason == 'checkin-challenge-unavailable':
        label = '未获取有效签到验证，本次未提交签到，请稍后重试'
    elif reason == 'checkin-challenge-expired':
        label = '签到验证已过期，本次未提交签到，请稍后重试'
    elif result.get('request_failed') is True:
        if result.get('invalid_headers') is True:
            label = '请求头格式无效，请检查 Cookie 和 User-Agent 格式'
        elif result.get('invalid_response') is True:
            label = '服务响应格式异常，未收到有效 API 响应'
        else:
            label = '网络或服务暂时异常，未收到有效 API 响应'
        label += '；本次请求失败，今日签到状态未知'
    elif is_turnstile_checkin_result(result):
        label = '服务端要求 Cloudflare Turnstile 人机验证。请先核对官网流水，再按页面提示完成签到'
    elif reason == 'device-mismatch':
        label = '服务端拒绝设备校验；请核对会话和 User-Agent 配置'
    elif 'automated check-in detected' in message:
        label = '服务端拒绝自动签到；请核对会话配置，仍失败时联系服务方'
    elif is_non_retryable_checkin_result(result):
        label = '服务端拒绝会话认证或访问'
    else:
        label = '签到失败'

    details = []
    code = result.get('code')
    if type(code) is int and -999 <= code <= 999:
        details.append(f'code={code}')
    status = result.get('http_status')
    if type(status) is int and 100 <= status <= 599:
        details.append(f'http_status={status}')
    if result.get('request_failed') is True and result.get('timed_out') is True:
        details.append('timeout=true')
    if reason in ('device-mismatch', 'http-auth-rejected', 'turnstile'):
        details.append(f'reason={reason}')
    return label + (f" [{', '.join(details)}]" if details else '')


def log_user_agent_configuration():
    try:
        user_agent, normalized = normalize_user_agent(os.environ.get('GLADOS_USER_AGENT', ''))
    except UserAgentConfigurationError as error:
        log(f'❌ User-Agent 配置错误: {error}')
        return False
    status = '已配置' if user_agent else '未配置，使用默认值'
    if normalized:
        status += '（已自动去除外层引号或请求头名称）'
    log('浏览器 User-Agent: ' + status)
    return True


def is_normal_checkin_result(result):
    """Return True for a new check-in or a harmless already-checked-in response."""
    if is_missing_api_response(result):
        return False
    if is_non_retryable_checkin_result(result) or is_turnstile_checkin_result(result):
        return False

    message = str(result.get('message', '')).strip().lower()
    if message == 'checkin!' and str(result.get('code')) in ('0', '1'):
        return True
    if any(marker in message for marker in NORMAL_CHECKIN_MESSAGES):
        return True

    # GLaDOS has historically used code=0 for successful check-ins. Newer
    # duplicate/observation responses can use code=1 and are handled above.
    return result.get('code') == 0


REPEAT_CHECKIN_MESSAGES = (
    "checkin repeats! please try tomorrow",
    "today's observation logged",
)

BREAKDOWN_KEYS = ('base', 'level', 'streak', 'cable', 'lucky', 'site', 'exitIp')


def is_repeat_checkin_result(result):
    if not isinstance(result, dict):
        return False
    message = str(result.get('message', '')).strip().lower()
    return result.get('code') == 1 or any(marker in message for marker in REPEAT_CHECKIN_MESSAGES)


def extract_declared_checkin_points(result):
    """Extract server-declared gained points and optional raw breakdown sum from /api/user/checkin."""
    if not isinstance(result, dict):
        return None, None
    declared = parse_finite_number(result.get('points')) if 'points' in result else None
    if declared is None:
        message = str(result.get('message', ''))
        match = re.search(r'checkin!\s*got\s*([+-]?\d+(?:\.\d+)?)\s*point', message, flags=re.IGNORECASE)
        if match:
            declared = parse_finite_number(match.group(1))

    breakdown = result.get('breakdown') or result.get('settlement')
    breakdown_sum = None
    if isinstance(breakdown, dict):
        values = [parse_finite_number(breakdown.get(key)) for key in BREAKDOWN_KEYS]
        present = [v for v in values if v is not None]
        if present:
            breakdown_sum = sum(present)
    return declared, breakdown_sum


def summarize_current_run_gain(result, is_success, client):
    """Keep API claims and ledger observations separate: no transaction linkage exists.

    A same-day credit, even for the same amount, can be an earlier/manual or
    unrelated credit. A final refusal/repeat response cannot exclude a credit
    from an earlier request whose response was lost during this run.
    """
    if not is_success:
        return '未确认（最终请求未成功；本轮是否入账未知，请核对完整流水）'

    if is_repeat_checkin_result(result):
        claim = '接口返回今日已签到（不能据此确定本轮新增积分）'
    else:
        declared_num, breakdown_sum = extract_declared_checkin_points(result)
        if declared_num is None:
            claim = '接口返回成功（本次入账归属未确认）'
        else:
            amount = format_points_number(declared_num, signed=True)
            claim = f'接口声称 {amount} 分（本次入账归属未确认）'
        if breakdown_sum is not None:
            parts = format_points_number(breakdown_sum, signed=True)
            claim += f'；接口分项合计 {parts} 分（不据此推断封顶规则）'

    today_gain = getattr(client, 'today_positive_change', None)
    if isinstance(today_gain, str):
        return claim + f'；今日已读取流水中一笔正变动 {today_gain} 分（未关联本次请求，非今日合计）'
    return claim + '；已读取流水中未识别到今日正变动（不等于没有入账，记录可能缺失或延迟）'


def attempt_browser_checkin(client):
    """Explicit foreground handoff only; a scheduled task should use the ledger."""
    enabled = ('1', 'true', 'yes', 'on')
    if (os.environ.get('GLADOS_MANUAL_BROWSER', '').strip().lower() not in enabled
            or os.environ.get('GITHUB_ACTIONS', '').strip().lower() in enabled):
        return None
    try:
        from browser_checkin import browser_checkin
        if not client.get_status():
            return {'request_failed': True, 'reason': 'browser-identity-unverified'}
        return browser_checkin(client.cookie, client.email)
    except Exception:
        return {'request_failed': True, 'reason': 'browser-checkin-unavailable'}


def checkin_with_retry(client, attempts=3, delay_seconds=60):
    """Retry transient/unknown check-in failures without sending duplicate alerts."""
    attempts = max(1, attempts)
    last_result = None

    for attempt in range(1, attempts + 1):
        last_result = client.checkin()
        if isinstance(last_result, dict) and last_result.get('reason') == 'submission-unknown':
            log('签到提交结果待核对，本轮停止重发并改查积分流水')
            return last_result, False
        if is_normal_checkin_result(last_result):
            return last_result, True

        if is_non_retryable_checkin_result(last_result):
            log(f"❌ 签到认证失败，不再重试: {summarize_checkin_failure(last_result)}")
            return last_result, False

        if is_turnstile_checkin_result(last_result):
            # Stop here unless a person explicitly requested a foreground handoff.
            browser_result = attempt_browser_checkin(client)
            if browser_result is None:
                log(f"❌ 签到需要人机验证，停止自动重试: {summarize_checkin_failure(last_result)}")
                return last_result, False
            if is_normal_checkin_result(browser_result):
                return browser_result, True
            if is_non_retryable_checkin_result(browser_result):
                log(f"❌ 浏览器签到被拒绝，不再重试: {summarize_checkin_failure(browser_result)}")
                return browser_result, False
            log(f"❌ 浏览器兜底未通过人机验证: {summarize_checkin_failure(browser_result)}")
            return browser_result, False

        if attempt < attempts:
            log(f"⚠️ 签到第 {attempt}/{attempts} 次失败，{delay_seconds} 秒后重试")
            time.sleep(max(0, delay_seconds))

    return last_result, False

# ================= 核心逻辑 =================

def points_read_error(result):
    """Return only fixed categories and bounded numeric codes for a failed read."""
    if not isinstance(result, dict):
        return '响应格式异常，未读到积分数据'
    status = result.get('http_status')
    if type(status) is int and 400 <= status <= 599:
        if status == 401:
            return 'HTTP 401，会话未通过认证，请在官网确认登录状态'
        if status == 403:
            return 'HTTP 403，访问被拒绝，请在官网查看访问提示'
        return f'HTTP {status}，积分服务请求失败'
    if result.get('invalid_headers') is True:
        return '请求头格式无效，请检查 Cookie 和 User-Agent 的配置格式'
    if result.get('invalid_response') is True:
        return '响应格式异常，未读到有效 JSON'
    if result.get('timed_out') is True:
        return '积分服务请求超时'
    if result.get('request_failed') is True:
        return '网络或积分服务请求失败'
    code = result.get('code', 0)
    if not ((type(code) is int and code == 0) or code == '0'):
        if type(code) is int and -999 <= code <= 999:
            return f'积分接口返回错误（code={code}）'
        return '积分接口返回错误'
    if parse_finite_number(result.get('points')) is None:
        return '响应缺少有效的积分余额'
    return ''


class GLaDOS:
    def __init__(self, cookie):
        self.cookie = cookie
        self.domain = DOMAINS[0]
        self.email = "?"
        self.left_days = "?"
        self.points = "?"
        self.points_error = ''
        self.points_change = "?"
        self.points_change_time = "未知"
        self.today_positive_change = None
        self.today_rewards_total = None
        self.today_rewards_count = 0
        self.recent_entries = []
        self.ledger_available = False
        self.has_dated_history = False
        self.exchange_info = ""
        self.exchange_result = ""
        self.plan = "?"
        self.session_cookie_kind = get_session_cookie_kind(cookie)
        if self.session_cookie_kind != 'gld':
            log(
                "⚠️ Cookie 未包含完整的 gld:sess 与 gld:sess.sig；"
                "2026-09 新版接口可能返回“没有权限”"
            )

    def req(self, method, path, data=None, form=False, domains=None):
        """带自动域名切换的请求；form=True 时以表单提交（兑换接口要求）"""
        # Validate local configuration before the retry loop or any network request.
        browser_headers = get_browser_headers()
        # Keep only fixed, non-secret failure metadata after all domains fail.
        submission = method == 'POST' and path == '/api/user/checkin'
        failure = {'request_failed': True, 'reason': 'submission-unknown' if submission else 'request-failed'}
        targets = DOMAINS if domains is None else domains
        if submission:
            targets = tuple(targets)[:1]
        for d in targets:
            try:
                url = f"{d}{path}"
                h = HEADERS.copy()
                h.update(browser_headers)
                h['Cookie'] = self.cookie
                h['Origin'] = d
                h['Referer'] = f"{d}/console/checkin"

                if form:
                    # 表单提交交给 requests 自动设置 Content-Type，
                    # 手动预设 JSON 头会被兑换接口拒绝。
                    h.pop('Content-Type', None)
                    resp = requests.post(url, headers=h, data=data, timeout=10, allow_redirects=not submission)
                elif method == 'GET':
                    resp = requests.get(url, headers=h, timeout=10)
                else:
                    resp = requests.post(url, headers=h, json=data, timeout=10, allow_redirects=not submission)

                if resp.status_code == 200:
                    payload = resp.json()
                    if isinstance(payload, dict):
                        if submission and is_missing_api_response(payload):
                            return failure
                        if submission and not (is_turnstile_checkin_result(payload) or is_non_retryable_checkin_result(payload)):
                            code = payload.get('code')
                            message = str(payload.get('message', '')).strip().lower()
                            valid_code = type(code) in (int, str) and code in (0, 1, '0', '1')
                            known_message = message == 'checkin!' or message.startswith(NORMAL_CHECKIN_MESSAGES)
                            if not (valid_code and known_message):
                                return failure
                        self.domain = d # Remember working domain
                        return payload
                    failure['invalid_response'] = True
                    log(f"⚠️ {d} 响应格式异常")
                    continue
                if resp.status_code in (401, 403):
                    # A rejected request must not be replayed on alternate domains.
                    # The response can be HTML or contain private details; do not echo it.
                    return {
                        'http_status': resp.status_code,
                        'reason': 'http-auth-rejected',
                    }
                failure['http_status'] = resp.status_code
                log(f"⚠️ {d} 返回 HTTP {resp.status_code}")
            except (requests.RequestException, ValueError) as e:
                # InvalidHeader and other request errors may embed Cookie values.
                if isinstance(e, requests.Timeout):
                    failure['timed_out'] = True
                elif isinstance(e, requests.exceptions.InvalidHeader):
                    failure['invalid_headers'] = True
                elif isinstance(e, ValueError):
                    failure['invalid_response'] = True
                log(f"⚠️ {d} 请求失败: {type(e).__name__}")
                continue
        return failure

    def get_status(self):
        """获取状态：天数、邮箱"""
        res = self.req('GET', '/api/user/status')
        if isinstance(res, dict):
            code = res.get('code', 0)
            if not ((type(code) is int and code == 0) or code == '0'):
                return False
            d = res.get('data')
            if not isinstance(d, dict):
                return False
            self.email = d.get('email', 'Unknown')
            self.left_days = str(d.get('leftDays', '?')).split('.')[0]
            return True
        return False

    def get_points(self):
        """获取积分、变化历史、兑换计划"""
        res = self.req('GET', '/api/user/points')
        self.points_error = points_read_error(res)
        if not self.points_error:
            # 当前积分（保留非零小数，不因 split('.') 截断小数奖励）
            formatted_pts = format_points_number(res.get('points', '0'), signed=False)
            self.points = formatted_pts if formatted_pts is not None else '0'

            # This is the latest ledger entry, not a change caused by this run.
            self.points_change = '?'
            self.points_change_time = '未知'
            self.today_positive_change = None
            self.today_rewards_total = None
            self.today_rewards_count = 0
            self.recent_entries = []
            self.has_dated_history = False
            today_bj = beijing_now().strftime('%Y-%m-%d')
            today_reward_values = []

            history = res.get('history')
            if not isinstance(history, list):
                history = res.get('list')
            self.ledger_available = isinstance(history, list) and all(
                isinstance(item, dict) and 'time' in item and 'change' in item for item in history[:10]
            )
            if not isinstance(history, list):
                history = []

            if history:
                last = history[0] if isinstance(history[0], dict) else {}
                formatted_change = format_points_number(last.get('change', '0'), signed=True)
                self.points_change = formatted_change if formatted_change is not None else '+0'
                formatted_dt, _ = format_beijing_timestamp_ms(last.get('time'))
                if formatted_dt:
                    self.points_change_time = formatted_dt

                # Observation only: date/amount/business do not link a credit to this run.
                for item in history[:10]:
                    if not isinstance(item, dict):
                        continue
                    formatted_full, entry_date = format_beijing_timestamp_ms(item.get('time'))
                    if entry_date:
                        self.has_dated_history = True
                    entry_num = parse_finite_number(item.get('change'))
                    business = str(item.get('business', '')).strip().lower()
                    if len(self.recent_entries) < 10:
                        self.recent_entries.append({
                            'date': entry_date,
                            'time': (formatted_full or '').split(' ')[0],
                            'change': format_points_number(entry_num, signed=True) or '?',
                            'business': business,
                        })
                    if (
                        entry_date == today_bj
                        and entry_num is not None
                        and entry_num > 0
                        and 'exchange' not in business
                        and 'refund' not in business
                    ):
                        if self.today_positive_change is None:
                            self.today_positive_change = format_points_number(entry_num, signed=True)
                        today_reward_values.append(entry_num)

                if today_reward_values:
                    total = format_points_number(sum(today_reward_values), signed=True)
                    if total is not None:
                        self.today_rewards_total = total
                        self.today_rewards_count = len(today_reward_values)

            # 兑换计划
            plans = res.get('plans', {})
            pts = parse_finite_number(self.points)
            if pts is None:
                pts = 0.0
            exchange_lines = []
            if isinstance(plans, dict):
                for plan_data in plans.values():
                    if not isinstance(plan_data, dict):
                        continue
                    cost = parse_finite_number(plan_data.get('points'))
                    if cost is None or not cost.is_integer() or cost <= 0:
                        continue  # An invalid optional plan does not invalidate the ledger.
                    need = int(cost)
                    days = html.escape(str(plan_data.get('days', '?')))
                    if pts >= need:
                        exchange_lines.append(f"✅ {need}分→{days}天 (可兑换)")
                    else:
                        diff_label = format_points_number(need - pts, signed=False) or str(need)
                        exchange_lines.append(f"❌ {need}分→{days}天 (差{diff_label}分)")
            self.exchange_info = "<br>".join(exchange_lines)
            return True
        return False

    def checkin(self):
        """执行签到"""
        challenge = self.req('GET', '/api/user/checkin/challenge')
        if is_non_retryable_checkin_result(challenge) or is_missing_api_response(challenge):
            return challenge
        nonce = challenge.get('nonce')
        ttl = challenge.get('ttl', 300000)
        if (
            challenge.get('code') != 0
            or not isinstance(nonce, str) or not 0 < len(nonce) <= 4096
            or type(ttl) not in (int, float)
            or (type(ttl) is float and not math.isfinite(ttl))
            or ttl <= CHECKIN_CHALLENGE_DELAY * 1000
        ):
            return {'request_failed': True, 'reason': 'checkin-challenge-unavailable'}

        # A nonce belongs to the origin which issued it. Do not replay the POST
        # on another domain; the outer retry obtains a fresh challenge instead.
        domain = self.domain
        received_at = time.monotonic()
        proof = hashlib.sha256((nonce + '.glados-observe-v1').encode('utf-8')).hexdigest()
        time.sleep(CHECKIN_CHALLENGE_DELAY)
        if (time.monotonic() - received_at) * 1000 >= ttl:
            return {'request_failed': True, 'reason': 'checkin-challenge-expired'}
        return self.req('POST', '/api/user/checkin', {
            'token': urlsplit(domain).hostname,
            'nonce': nonce,
            'proof': proof,
        }, domains=(domain,))

    def exchange(self, plan):
        """兑换会员天数：表单提交 planType (plan100/plan200/plan500)"""
        return self.req('POST', '/api/user/exchange', {'planType': plan}, form=True)

# ================= 自动兑换 (#11) =================

def get_exchange_plan():
    """读取自动兑换配置，返回计划 ID；关闭或无效时返回 None"""
    raw = os.environ.get("EXCHANGE_PLAN", "plan500").strip().lower()
    if raw in EXCHANGE_DISABLED_VALUES:
        return None
    if raw in EXCHANGE_PLANS:
        return raw
    log(f"⚠️ EXCHANGE_PLAN 值 '{raw}' 无效 (可选: {'/'.join(EXCHANGE_PLANS)}/off)，本次跳过兑换")
    return None


def auto_exchange(g, plan_id):
    """积分达标时自动兑换会员天数，返回用于推送的兑换说明"""
    info = EXCHANGE_PLANS[plan_id]
    need, days = info["points"], info["days"]

    pts = parse_finite_number(getattr(g, 'points', None))
    if pts is None:
        log("⚠️ 积分查询失败，跳过兑换")
        return "⚠️ 兑换跳过(积分查询失败)"

    pts_label = format_points_number(pts, signed=False)
    if pts < need:
        return f"⏭️ 积分不足({pts_label}/{need})，攒够自动兑换{days}天"

    res = g.exchange(plan_id)
    if res and res.get('code') == 0:
        log(f"🎁 自动兑换成功: {need}分 → +{days}天")
        # 兑换消耗积分、增加天数，刷新后推送里才是最新数据
        g.get_status()
        g.get_points()
        return f"🎁 兑换成功 +{days}天 (消耗{need}分)"

    err = res.get('message', 'Failure') if res else "Network Error"
    log(f"⚠️ 自动兑换失败: {err}")
    return f"⚠️ 兑换失败({err})"

# ================= 主程序 =================

def pushplus(token, title, content):
    if not token:
        return False
    try:
        url = "https://www.pushplus.plus/send"
        response = requests.post(
            url,
            json={'token': token, 'title': title, 'content': content, 'template': 'html'},
            timeout=10,
        )
        response.raise_for_status()
        payload = response.json()
        if payload.get('code') not in (None, 0, 200):
            raise RuntimeError(payload.get('msg', f"PushPlus code={payload.get('code')}"))
        log("✅ PushPlus 推送成功")
        return True
    except (requests.RequestException, ValueError, RuntimeError) as e:
        log(f"❌ PushPlus 推送失败: {e}")
        return False

def serverchan_push(sendkey, title, content):
    """发送 Server酱通知，兼容 Turbo 与 Server酱³ SendKey。"""
    sendkey = (sendkey or "").strip()
    if not sendkey:
        return False

    # 与官方 SDK 保持相同的 SendKey 路由，无需增加依赖。
    # https://sct.ftqq.com/docs/integrations/python/
    if sendkey.startswith("sctp"):
        match = re.match(r"sctp([0-9]+)t", sendkey)
        if not match:
            log("❌ Server酱 推送失败: Server酱³ SendKey 格式无效")
            return False
        url = f"https://{match.group(1)}.push.ft07.com/send/{sendkey}.send"
    else:
        url = f"https://sctapi.ftqq.com/{sendkey}.send"

    # 复用完整的多账号报告；先去标签再解码，保留正文里的 HTML 转义字符。
    text = re.sub(r"<br\s*/?>", "\n", content, flags=re.IGNORECASE)
    text = re.sub(r"</(?:h[1-6]|p|div)\s*>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    lines = [line.strip() for line in html.unescape(text).splitlines()]
    desp = "  \n".join(line for line in lines if line)

    try:
        response = requests.post(url, json={'title': title, 'desp': desp}, timeout=10)
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict) or payload.get('code') != 0:
            code = payload.get('code') if isinstance(payload, dict) else None
            detail = f"code={code}" if type(code) is int else "接口返回无效响应"
            log(f"❌ Server酱 推送失败: {detail}")
            return False
        log("✅ Server酱 推送成功")
        return True
    except (requests.RequestException, ValueError) as e:
        # HTTP 异常可能包含带 SendKey 的请求 URL，不输出原始异常或响应正文。
        log(f"❌ Server酱 推送失败: {type(e).__name__}")
        return False


def telegram_push(token, chat_id, title, content):
    if not token or not chat_id: return
    try:
        import re
        url = f"https://api.telegram.org/bot{token}/sendMessage"
        # Convert HTML to be Telegram-compatible
        text = f"<b>{title}</b>\n\n{content}"
        
        # 1. Block elements replacements (handle tags with attributes)
        text = text.replace("<br>", "\n")
        # Handle H3 tags
        text = re.sub(r"<h3[^>]*>", "<b>", text)
        text = text.replace("</h3>", "</b>\n")
        
        # 2. Paragraph and Div tags
        text = re.sub(r"<(div|p)[^>]*>", "", text)
        text = re.sub(r"</(div|p)>", "\n", text)
        
        # 3. Span and small tags
        text = re.sub(r"<(span|small)[^>]*>", "", text)
        text = re.sub(r"</(span|small)>", "", text)
        
        # 4. Final cleaning: Strip all HTML tags EXCEPT the ones supported by Telegram: b, i, u, s, a, code, pre
        text = re.sub(r"<(?!\/?(b|i|u|s|a|code|pre)\b)[^>]+>", "", text)
        
        # 5. Dedent each line to fix alignment issues caused by HTML template indentation
        lines = [line.strip() for line in text.split('\n')]
        text = "\n".join(lines)
        
        # 6. Collapse multiple newlines
        text = re.sub(r"\n\s*\n", "\n\n", text).strip()
        
        data = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML"
        }
        resp = requests.post(url, json=data, timeout=10)
        if resp.status_code != 200:
            log(f"❌ Telegram 推送失败: HTTP {resp.status_code}")
            return False
        log("✅ Telegram 推送成功")
        return True
    except (requests.RequestException, ValueError) as e:
        log(f"❌ Telegram 推送失败: {e}")
        return False

def today_rewards_summary(client):
    """Describe the eligible subtotal within the first ten returned ledger entries."""
    total = getattr(client, 'today_rewards_total', None)
    count = getattr(client, 'today_rewards_count', 0) or 0
    if not isinstance(total, str):
        return ''
    return f'；今日符合条件的正变动小计 {total} 分（已返回前10条流水中 {count} 笔；排除 exchange/refund 及无效日期/金额，完整性未确认，非全天合计，未关联本次请求）'


def summarize_readonly_ledger(status_ok, points_ok, outcome):
    """Describe ledger observations in read-only mode without sending a check-in."""
    if not status_ok:
        return '未获取（登录状态读取未成功，本次未发起签到请求）'
    if not points_ok:
        return '未获取（积分流水读取未成功，本次未发起签到请求）'
    if outcome == 'debited':
        verdict = DEBIT_WARNING
    elif outcome == 'credited':
        verdict = '官网今日已有签到入账（来源不能归属到本次运行）'
    else:
        verdict = '今日签到待确认：最近 10 条流水未见当天带签到标签的正积分'
    return f'本次为只读核对（未发起签到请求）；{verdict}'


def render_account_card(
    index,
    client,
    gain_summary,
    status_message,
    exchange_line="",
    gain_heading="签到响应与流水观察",
    result_heading="签到结果",
):
    """Render per-account HTML card for PushPlus/ServerChan/Telegram notifications."""
    account_label = str(client.email) if client.email != '?' else f'账号 {index}'
    points_label = str(client.points) if client.points != '?' else '未获取'
    change_time = (
        client.points_change_time
        if isinstance(getattr(client, 'points_change_time', None), str) else '未知'
    )
    history_label = (
        f'{client.points_change}（{change_time}；历史记录，不代表本次新增）'
        if client.points_change != '?' else '未获取'
    )
    days_label = f'{client.left_days} 天' if client.left_days != '?' else '未获取'
    ledger_table = ''
    recent = getattr(client, 'recent_entries', None)
    if isinstance(recent, list) and recent:
        rows = ''.join(
            '<tr>'
            f'<td style="padding:2px 8px;color:#666;">{html.escape(e["time"] or e["date"] or "?")}</td>'
            f'<td style="padding:2px 8px;text-align:right;font-weight:bold;color:'
            f'{"#2e7d32" if str(e["change"]).startswith("+") else "#c62828"};">{html.escape(str(e["change"]))}</td>'
            f'<td style="padding:2px 8px;color:#999;">{html.escape(e["business"] or "-")}</td>'
            '</tr>'
            for e in recent[:6]
        )
        extra = f'<tr><td colspan="3" style="padding:2px 8px;color:#999;">… 共 {len(recent)} 笔（API 返回窗口）</td></tr>' if len(recent) > 6 else ''
        ledger_table = (
            '<div style="margin:8px 0; padding:8px; background:#fafafa; border-radius:8px;">'
            '<p style="margin:0 0 4px 0; color:#333; font-weight:bold; font-size:14px;">📅 近期积分流水</p>'
            f'<table style="border-collapse:collapse; font-size:13px;">{rows}{extra}</table></div>'
        )
    today_gain_line = ''
    if isinstance(getattr(client, 'today_rewards_total', None), str):
        today_gain_line = (
            '\n    <p style="margin:8px 0; color:#000; font-size:16px;">'
            f'<b>今日符合条件的正变动小计:</b> <span style="color:#2e7d32; font-size:20px; font-weight:bold;">'
            f'{html.escape(str(client.today_rewards_total))}</span>'
            f' 分（已返回前10条流水中 {client.today_rewards_count} 笔；排除 exchange/refund 及无效日期/金额，完整性未确认，非全天合计，未关联本次请求）</p>'
        )
    return f"""
<div style="border:2px solid #333; padding:15px; margin-bottom:15px; border-radius:10px; background:#fff;">
    <h3 style="margin:0 0 15px 0; color:#333; border-bottom:2px solid #333; padding-bottom:8px;">👤 {html.escape(account_label)}</h3>
    <p style="margin:8px 0; color:#000; font-size:16px;"><b>当前积分:</b> <span style="color:#e74c3c; font-size:22px; font-weight:bold;">{html.escape(points_label)}</span></p>{today_gain_line}{ledger_table}
    <p style="margin:8px 0; color:#000; font-size:15px;"><b>{html.escape(gain_heading)}:</b> {html.escape(gain_summary)}</p>
    <p style="margin:8px 0; color:#666; font-size:14px;"><b>最近一笔积分变动:</b> {html.escape(history_label)}</p>
    <p style="margin:8px 0; color:#000; font-size:16px;"><b>剩余天数:</b> <span style="font-weight:bold;">{html.escape(days_label)}</span></p>
    <p style="margin:8px 0; color:#000; font-size:16px;"><b>{html.escape(result_heading)}:</b> {html.escape(str(status_message))}</p>{exchange_line}
    <div style="margin-top:15px; padding:12px; background:#f0f0f0; border-radius:8px; border:1px solid #ccc;">
        <p style="margin:0 0 8px 0; color:#333; font-weight:bold; font-size:15px;">🎁 兑换选项:</p>
        <p style="margin:0; color:#000; font-size:14px; line-height:1.8;">
{client.exchange_info}</p>
    </div>
</div>
"""


def notify_status_accounts(cookies):
    """Read account status and points ledger, then push a read-only summary card."""
    log('📬 只读状态与积分核对推送：仅读取登录状态与积分流水并发送通知，不发起签到请求、不自动兑换')
    if not log_user_agent_configuration():
        return 1
    exchange_plan = get_exchange_plan()
    results = []
    confirmed_cnt = pending_cnt = unread_cnt = debited_cnt = 0
    day = beijing_now().date().isoformat()

    for i, cookie in enumerate(cookies, 1):
        g = GLaDOS(cookie)
        status_ok = g.get_status()
        points_ok = g.get_points() if status_ok else False
        query_ok = bool(status_ok and points_ok)
        outcome = checkin_days(g.recent_entries).get(day) if query_ok else None
        if query_ok:
            if outcome == 'debited':
                debited_cnt += 1
            elif outcome == 'credited':
                confirmed_cnt += 1
            else:
                pending_cnt += 1
            msg = '只读状态与积分核对（未发起签到请求，不触发人机验证）'
        else:
            unread_cnt += 1
            msg = ('登录状态正常，但积分流水读取未成功（未发起签到请求）' if status_ok else
                   '登录状态读取未成功，请检查会话配置或网络（未发起签到请求）')

        gain_summary = summarize_readonly_ledger(status_ok, points_ok, outcome)
        gain_summary += today_rewards_summary(g)
        icon = '⚠️' if outcome == 'debited' else ('✅' if query_ok else '❌')
        log(
            f"{icon} 账号 {i} | 积分: {g.points} | 流水观察: {gain_summary} | "
            f"天数: {g.left_days} | 模式: {msg}"
        )
        exchange_line = ""
        if exchange_plan:
            g.exchange_result = '⏭️ 只读核对模式，本次跳过自动兑换'
            exchange_line = f"""
    <p style="margin:8px 0; color:#000; font-size:16px;"><b>自动兑换:</b> {html.escape(g.exchange_result)}</p>"""
        results.append(render_account_card(
            i,
            g,
            gain_summary,
            msg,
            exchange_line=exchange_line,
            gain_heading="流水观察",
            result_heading="运行模式",
        ))

    ptoken = os.environ.get("PUSHPLUS_TOKEN")
    serverchan_sendkey = os.environ.get("SERVERCHAN_SENDKEY", "").strip()
    tg_token = os.environ.get("TELEGRAM_BOT_TOKEN")
    tg_chat_id = os.environ.get("TELEGRAM_CHAT_ID")

    if not (ptoken or serverchan_sendkey or (tg_token and tg_chat_id)):
        log("⚠️ 未配置任何通知渠道（PUSHPLUS_TOKEN / SERVERCHAN_SENDKEY / TELEGRAM），无法发送状态推送")
        return 1

    title = f'GLaDOS只读核对：{ledger_counts_text(confirmed_cnt, pending_cnt, unread_cnt, debited_cnt)}'
    content = "".join(results)
    content += f'<p>核对日期：{day}（北京时间）。核对最近 10 条流水，同日有签到扣分时优先警示。本次未发起签到或兑换。</p>'
    content += f"<br><small>时间（北京时间 UTC+8）: {beijing_time()}</small>"

    push_ok = True
    if ptoken:
        push_ok = pushplus(ptoken, title, content) and push_ok
    if serverchan_sendkey:
        push_ok = serverchan_push(serverchan_sendkey, title, content) and push_ok
    if tg_token and tg_chat_id:
        push_ok = bool(telegram_push(tg_token, tg_chat_id, title, content)) and push_ok

    return 0 if (unread_cnt == 0 and push_ok) else 1


def diagnose_accounts(cookies):
    """Read authentication status without check-in, redemption or notifications."""
    success_cnt = 0
    log('🔎 只读诊断：仅查询登录状态，不签到、不兑换、不推送')
    if not log_user_agent_configuration():
        return 1
    for i, cookie in enumerate(cookies, 1):
        client = GLaDOS(cookie)
        result = client.req('GET', '/api/user/status')
        authenticated = (
            isinstance(result, dict)
            and result.get('code') == 0
            and isinstance(result.get('data'), dict)
            and bool(result['data'])
        )
        # Never print response bodies: they may contain email or account data.
        if authenticated:
            success_cnt += 1
            log(f'✅ 账号 {i}: 登录状态查询成功')
        elif is_non_retryable_checkin_result(result):
            log(f'❌ 账号 {i}: 会话认证被拒绝；{summarize_checkin_failure(result)}')
        elif is_missing_api_response(result):
            log(f'❌ 账号 {i}: 登录状态查询失败；{summarize_checkin_failure(result)}')
        else:
            log(f'❌ 账号 {i}: 登录状态查询失败，请检查 API 返回分类和会话配置')
    log('只读查询通过不代表签到设备校验通过；实际签到仍需匹配浏览器 User-Agent')
    return 0 if success_cnt == len(cookies) else 1


def main():
    log("🚀 2026 GLaDOS Checkin Starting...")
    cookies = get_cookies()
    if not cookies:
        return 1

    if os.environ.get('CHECKIN_DIAGNOSTIC_ONLY', '').strip().lower() in ('1', 'true', 'yes'):
        return diagnose_accounts(cookies)

    if os.environ.get('CHECKIN_NOTIFY_STATUS_ONLY', '').strip().lower() in ('1', 'true', 'yes'):
        return notify_status_accounts(cookies)

    if not log_user_agent_configuration():
        return 1
    exchange_plan = get_exchange_plan()
    if exchange_plan:
        plan = EXCHANGE_PLANS[exchange_plan]
        log(f"🎁 自动兑换已启用: {plan['points']}分 → {plan['days']}天 (EXCHANGE_PLAN={exchange_plan})")
    else:
        log("⏭️ 自动兑换未启用")

    results = []
    success_cnt = 0
    exchange_events = 0
    debited_cnt = 0
    skipped = already_credited = 0
    precheck = os.environ.get('CHECKIN_SKIP_RECORDED', '').strip().lower() in ('1', 'true', 'yes')

    for i, cookie in enumerate(cookies, 1):
        if precheck:
            probe = GLaDOS(cookie)
            state, note = scheduled_precheck(probe)
            if state != 'pending':
                skipped += 1
                already_credited += int(state == 'credited')
                debited_cnt += int(state == 'debited')
                mode = '提交前只读核对，未发起签到或兑换'
                log(f'账号 {i} | {mode} | {note}')
                results.append(render_account_card(i, probe, note, mode,
                                                   gain_heading='流水观察', result_heading='运行模式'))
                continue
        # Never reuse a preflight balance for a later exchange.
        g = GLaDOS(cookie)
        debited = False

        # 1. Checkin
        attempts = int(os.environ.get("CHECKIN_MAX_ATTEMPTS", "3"))
        delay_seconds = int(os.environ.get("CHECKIN_RETRY_DELAY_SECONDS", "60"))
        res, is_success = checkin_with_retry(g, attempts, delay_seconds)
        msg = res.get('message', 'Success') if is_success else summarize_checkin_failure(res)

        gain_summary = '未确认（最终请求未成功；本轮是否入账未知，请核对完整流水）'
        if is_non_retryable_checkin_result(res):
            # Stop all follow-up requests for this account after an explicit denial.
            gain_summary = '未获取（认证被拒绝，今日签到状态未知）'
            g.exchange_result = '⏭️ 认证被拒绝，跳过兑换'
        elif isinstance(res, dict) and res.get('reason') == 'submission-unknown':
            gain_summary, debited = reconcile_unknown_submission(g)
            g.exchange_result = '⏭️ 提交结果待核对，跳过兑换'
        elif is_missing_api_response(res):
            # Do not add more reads or attempt redemption during a transport outage.
            g.exchange_result = '⏭️ 本次请求失败，跳过积分查询和兑换'
            gain_summary = '未获取（本次请求失败，今日签到状态未知）'
        else:
            # 2. Get Info (Refresh data)
            g.get_status()
            g.get_points()
            day = beijing_now().date().isoformat()
            debited = checkin_days(g.recent_entries).get(day) == 'debited'
            gain_summary = DEBIT_WARNING if debited else summarize_current_run_gain(res, is_success, g)
            gain_summary += today_rewards_summary(g)

            # 2.5 Auto exchange (issue #11): runs only after a normal check-in
            # so failed check-ins do not trigger unexpected redemptions.
            if exchange_plan:
                if debited:
                    g.exchange_result = '⏭️ 今日签到流水有扣分，跳过兑换'
                elif is_success:
                    g.exchange_result = auto_exchange(g, exchange_plan)
                    if not g.exchange_result.startswith("⏭️"):
                        exchange_events += 1
                else:
                    g.exchange_result = '⏭️ 本次签到未成功，跳过兑换'

        # 3. Log
        debited_cnt += int(debited)
        status_icon = "⚠️" if debited else ("✅" if is_success else "❌")
        # Actions logs are public in a public repository. Keep account details
        # inside the private notification instead of exposing the email here.
        log(
            f"{status_icon} 账号 {i} | 积分: {g.points} | 入账核验: {gain_summary} | "
            f"天数: {g.left_days} | 结果: {msg}"
        )

        if is_success:
            success_cnt += 1

        # 4. Result Formatting
        exchange_line = ""
        if exchange_plan:
            exchange_line = f"""
    <p style="margin:8px 0; color:#000; font-size:16px;"><b>自动兑换:</b> {html.escape(g.exchange_result)}</p>"""
        results.append(render_account_card(i, g, gain_summary, msg, exchange_line=exchange_line))

    # Push
    push_level = os.environ.get("PUSH_LEVEL", "fail_only").lower()

    # Exchange outcomes (success or failure) are worth notifying even when
    # PUSH_LEVEL=fail_only, otherwise an always-failing exchange stays silent.
    complete = success_cnt + already_credited == len(cookies)
    if push_level == "fail_only" and complete and not exchange_events and not debited_cnt:
        log("⏭️ 根据 PUSH_LEVEL=fail_only 设置，无异常或兑换事件，跳过推送")
        return 0

    ptoken = os.environ.get("PUSHPLUS_TOKEN")
    serverchan_sendkey = os.environ.get("SERVERCHAN_SENDKEY", "").strip()
    tg_token = os.environ.get("TELEGRAM_BOT_TOKEN")
    tg_chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    
    if ptoken or serverchan_sendkey or (tg_token and tg_chat_id):
        outcome = '本次运行成功' if success_cnt == len(cookies) else '本次运行失败'
        title = f"GLaDOS签到: {outcome} {success_cnt}/{len(cookies)}"
        if debited_cnt:
            title = f"GLaDOS ⚠️ 签到扣分 {debited_cnt}，请核对流水（请求正常 {success_cnt}/{len(cookies)}）"
        if skipped:
            title = f'GLaDOS 核对：已入账跳过 {already_credited}，暂停 {skipped - already_credited}'
            if skipped < len(cookies):
                title += f'，请求正常 {success_cnt}/{len(cookies) - skipped}'
            if debited_cnt:
                title = f'⚠️ 签到扣分 {debited_cnt} · {title}'
        content = "".join(results)
        if not complete:
            content += '<p>成功数只统计本次提交结果。请查看各账号的入账核验，或在官网签到日历核对今天的记录。</p>'
        content += f"<br><small>时间（北京时间 UTC+8）: {beijing_time()}</small>"
        
        if ptoken:
            pushplus(ptoken, title, content)
        if serverchan_sendkey:
            serverchan_push(serverchan_sendkey, title, content)
        if tg_token and tg_chat_id:
            telegram_push(tg_token, tg_chat_id, title, content)

    return 0 if complete else 1

if __name__ == '__main__':
    sys.exit(main())

