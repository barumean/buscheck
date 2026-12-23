"""실제 API 응답 형태를 흉내 낸 단위 테스트. 네트워크를 쓰지 않는다.

실행: python -m unittest discover -s tests
"""
import contextlib
import io
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import check_bus_arrival as cba  # noqa: E402
import lookup_station  # noqa: E402


def api(code=0, message="정상적으로 처리되었습니다.", **body):
    return {
        "response": {
            "comMsgHeader": "",
            "msgHeader": {"resultCode": code, "resultMessage": message},
            "msgBody": body,
        }
    }


def fake_get(payload, status=200):
    def get(url, params=None, timeout=None):
        resp = requests.Response()
        resp.status_code = status
        resp.url = requests.Request("GET", url, params=params).prepare().url
        resp.json = lambda: payload
        return resp

    return mock.patch.object(cba.requests, "get", side_effect=get)


class FormatArrivalTest(unittest.TestCase):
    def check(self, expected, **item):
        self.assertEqual(cba.format_arrival(item), expected)

    def test_formats(self):
        self.check("11분 후 도착예정", flag="RUN", predictTimeSec1=610, predictTimeSec2="")
        self.check("22분 후 도착예정 (다음 36분)", flag="PASS", predictTimeSec1=1273, predictTimeSec2=2142)
        self.check("7분 후 도착예정", flag="RUN", predictTimeSec1="", predictTime1=7)
        self.check("운행 종료", flag="STOP", predictTimeSec1="")
        self.check("회차지 대기 중", flag="WAIT", predictTimeSec1="")
        self.check("10분 후 도착예정 (회차지 대기 중)", flag="WAIT", predictTimeSec1=600)
        self.check("도착 정보 없음", flag="RUN", predictTimeSec1="")


class LookupTest(unittest.TestCase):
    def test_numeric_route_and_single_object(self):
        payload = api(busArrivalList={"routeName": 12, "flag": "RUN", "predictTimeSec1": 60})
        with fake_get(payload):
            self.assertEqual(cba.get_arrival_info("k", "1", "12"), "1분 후 도착예정")

    def test_no_result_is_not_failure(self):
        with fake_get(api(4, "결과가 존재하지 않습니다.")):
            text = cba.get_arrival_info("k", "1", "12")
        self.assertFalse(cba.has_failure([{"arrival": text}]))

    def test_error_is_failure_and_hides_key(self):
        err = io.StringIO()
        with fake_get({}, status=401), contextlib.redirect_stderr(err):
            text = cba.get_arrival_info("SECRETKEY", "1", "12")
        self.assertTrue(cba.has_failure([{"arrival": text}]))
        self.assertIn("HTTP 401", err.getvalue())
        self.assertNotIn("SECRETKEY", err.getvalue())

    def test_station_search(self):
        payload = api(busStationList=[{"stationId": 226000059, "mobileNo": " 27109", "stationName": "A"}])
        out = io.StringIO()
        with fake_get(payload), contextlib.redirect_stdout(out), \
                mock.patch.dict(os.environ, {"BUS_SERVICE_KEY": "k"}), \
                mock.patch.object(sys, "argv", ["x", "27109"]):
            self.assertEqual(cba.resolve_station_id("k", "27109", "A"), "226000059")
            lookup_station.main()
        self.assertIn("stationId=226000059", out.getvalue())


class MainTest(unittest.TestCase):
    env = {"BUS_SERVICE_KEY": "k", "TELEGRAM_BOT_TOKEN": "1:a", "TELEGRAM_CHAT_ID": "2"}

    def run_main(self, payload, telegram_status):
        reply = requests.Response()
        reply.status_code = telegram_status
        reply.url = "https://api.telegram.org/bot1:a/sendMessage"
        reply._content = b'{"ok": true}'
        err = io.StringIO()
        with fake_get(payload), mock.patch.dict(os.environ, self.env, clear=True), \
                mock.patch.object(cba.requests, "post", return_value=reply) as post, \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = cba.main()
        self.assertEqual(post.call_count, 1)  # 조회가 실패해도 알림은 보낸다
        self.assertNotIn("1:a", err.getvalue())
        return code

    def test_exit_codes(self):
        good = api(busArrivalList=[])
        self.assertEqual(self.run_main(good, 200), 0)
        self.assertEqual(self.run_main(good, 404), 1)
        self.assertEqual(self.run_main(api(1, "시스템 에러"), 200), 1)


if __name__ == "__main__":
    unittest.main()
