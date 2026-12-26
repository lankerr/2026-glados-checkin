import os
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import checkin


NOW = datetime(2026, 11, 21, 0, 0, tzinfo=timezone(timedelta(hours=8)))
MS = int(NOW.timestamp() * 1000)
COOKIE = 'gld:sess=test; gld:sess.sig=fake'


def row(change, business='system:checkin', time=MS):
    return dict(change=change, business=business, time=time)


class ScheduledGuardTests(unittest.TestCase):
    def setUp(self):
        def start(p):
            self.addCleanup(p.stop)
            return p.start()
        start(patch.dict(os.environ, {'GLADOS_COOKIE': COOKIE, 'CHECKIN_SKIP_RECORDED': 'true',
                                      'EXCHANGE_PLAN': 'plan500', 'PUSHPLUS_TOKEN': 'fixture'}, clear=True))
        self.clock = start(patch('checkin.beijing_now', return_value=NOW))
        self.request = start(patch.object(checkin.GLaDOS, 'req'))
        self.submit = start(patch('checkin.checkin_with_retry', return_value=({'code': 0}, True)))
        self.exchange = start(patch('checkin.auto_exchange', return_value='done'))
        self.push = start(patch('checkin.pushplus', return_value=True))
        start(patch('checkin.log'))
        start(patch('requests.sessions.Session.request', side_effect=AssertionError('offline only')))

    def test_credit_skips_even_when_balance_would_allow_redemption(self):
        self.request.return_value = {'points': 600, 'list': [row(9, ' Check_IN ')]}
        self.assertEqual(checkin.main(), 0)
        self.request.assert_called_once_with('GET', '/api/user/points')
        self.submit.assert_not_called()
        self.exchange.assert_not_called()
        self.push.assert_not_called()

    def test_debit_zero_and_unreadable_do_not_submit_or_trigger_exchange(self):
        for payload in [
            {'points': 600, 'history': [row(2), row(-1)]},
            {'points': 600, 'history': [row(0)]},
            {'points': 600, 'history': [row(1, time=None)]},
            {'points': 600, 'history': [row('bad')]},
            {'points': 600, 'history': [{}]}, {'points': 600},
            {'request_failed': True}, {'http_status': 403}, {'code': -2},
        ]:
            with self.subTest(payload=payload):
                self.request.return_value = payload
                self.push.reset_mock()
                self.assertEqual(checkin.main(), 1)
                self.submit.assert_not_called()
                self.exchange.assert_not_called()
                self.push.assert_called_once()
                _, title, content = self.push.call_args.args
                self.assertIn('暂停 1', title)
                self.assertNotIn('0/0', title)
                self.assertIn('未发起签到或兑换', content)
                if payload.get('history') == [row(2), row(-1)]:
                    self.assertIn('签到扣分 1', title)

    def test_crossing_midnight_stops_this_run(self):
        self.clock.side_effect = [NOW, NOW, NOW + timedelta(days=1), NOW + timedelta(days=1)]
        self.request.return_value = {'points': 0, 'history': []}
        self.assertEqual(checkin.main(), 1)
        self.submit.assert_not_called()
        self.assertIn('跨过北京时间午夜', self.push.call_args.args[2])

    def test_independent_accounts_and_fresh_balance_after_probe(self):
        os.environ['GLADOS_COOKIE'] = COOKIE + '\n' + COOKIE.replace('test', 'second')
        self.request.side_effect = [
            {'points': 601, 'history': [row(1)]},
            {'points': 602, 'history': [row(-500, 'exchange'), row(2, time=MS - 1)]},
            {'data': {}, 'code': 0}, {'points': 3, 'history': [row(3)]},
        ]
        self.assertEqual(checkin.main(), 0)
        self.submit.assert_called_once()
        self.assertIn('second', self.submit.call_args.args[0].cookie)
        self.assertEqual(self.exchange.call_args.args[0].points, '3')
        self.assertIn('已入账跳过 1，暂停 0，请求正常 1/1', self.push.call_args.args[1])

    def test_diagnostics_are_not_promoted_to_ledger_reads(self):
        os.environ['CHECKIN_DIAGNOSTIC_ONLY'] = '1'
        self.request.return_value = {'code': 0, 'data': {'leftDays': 1}}
        self.assertEqual(checkin.main(), 0)
        self.request.assert_called_once_with('GET', '/api/user/status')
        self.submit.assert_not_called()
        self.push.assert_not_called()
