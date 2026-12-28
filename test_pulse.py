import unittest
from unittest.mock import Mock, patch

import numpy as np

import demo
from market import candles
from model import features, outcomes
from session import Session, decide, plan

P = {
    "asset": "BTCUSD",
    "mode": "Replay",
    "direction": "Both",
    "style": "Adaptive",
    "capital": 100,
    "loss": 3,
    "goal": 4,
    "leverage": 1,
    "trades": 4,
    "minutes": 120,
    "wrong": 0,
    "streak": "Break",
    "block": 785,
}


def bars():
    return [
        {
            "time": i * 60,
            "open": 100,
            "high": 100,
            "low": 100,
            "close": 100,
            "volume": 1,
        }
        for i in range(200)
    ]


class Research(unittest.TestCase):
    def test_no_future_features(self):
        a = bars()
        x, r = features(a)
        a[151]["close"] = 200
        xx, rr = features(a)
        np.testing.assert_equal(x[:151], xx[:151])
        np.testing.assert_equal(r[:151], rr[:151])

    def test_both_hit_stop_first(self):
        a = bars()
        a[2].update(high=101, low=99)
        y, t = outcomes(a, np.full(200, 20.0))
        np.testing.assert_equal(y[0], [-20, -20])
        np.testing.assert_equal(t[0], [1, 1])

    def test_delay_and_gap(self):
        a = bars()
        a[1].update(high=200, low=1)
        a[3].update(open=99, low=99)
        y, t = outcomes(a, np.full(200, 20.0))
        self.assertAlmostEqual(y[0, 0], -100)
        self.assertEqual(t[0, 0], 2)

    @patch("market.read", return_value=[{"time": 0}, {"time": 0}])
    def test_duplicate(self, _):
        with self.assertRaises(ValueError):
            candles("BTCUSD", 0, 120)


class Risk(unittest.TestCase):
    def test_bad_limits(self):
        for p in [
            {"loss": 101},
            {"leverage": 10},
            {"capital": float("nan")},
            {"mode": "Live"},
        ]:
            with self.assertRaises(ValueError):
                plan(P | p)

    def test_direction(self):
        self.assertEqual(
            decide(P | {"direction": "Short"}, np.ones(21), [200, 10], 20, {})[1], -1
        )

    def test_stop_after_loss(self):
        s = Session(P | {"streak": "End"})
        for _ in range(3):
            s.record(-0.6, 0.1, 0.03, "Bounce", "Stop")
        self.assertTrue(s.done())
        self.assertAlmostEqual(s.budget(), 0.9)
        self.assertAlmostEqual(s.state["net"], -2.1)
        self.assertAlmostEqual(s.state["saved"], 0.09)

    def test_failure_exit(self):
        s = Session(P)
        s.broker = Mock()
        s.replay = Mock(side_effect=RuntimeError("no response"))
        s.run()
        s.broker.flatten.assert_called_once()
        self.assertEqual(s.state["status"], "Review")

    @patch(
        "demo.read",
        return_value={"quotes": {"best_ask": 12, "best_bid": 11}, "timestamp": 0},
    )
    def test_stale(self, _):
        with self.assertRaises(ValueError):
            demo.quote("BTCUSD")

    def test_bracket(self):
        b = demo.Broker.__new__(demo.Broker)
        b.send = Mock()
        b.tick = 0.5
        b.enter("buy", 100, 98.9, 102.1)
        params = b.send.call_args.kwargs
        self.assertEqual(params["bracket_stop_loss_price"], "99.0")
        self.assertEqual(params["bracket_take_profit_price"], "102.0")
        self.assertEqual(params["time_in_force"], "ioc")

    @patch("demo.time.sleep")
    def test_residual(self, _):
        b = demo.Broker.__new__(demo.Broker)
        b.send = Mock()
        b.position = Mock(return_value=-1)
        with self.assertRaises(RuntimeError):
            b.flatten()
        self.assertTrue(b.send.call_args.kwargs["reduce_only"])
        self.assertEqual(b.send.call_args.args, ("buy", 1))

    @patch.dict("os.environ", DELTA_DEMO_KEY="dummy", DELTA_DEMO_SECRET="dummy")
    @patch("demo.requests.request")
    def test_testnet_only(self, request):
        request.return_value.json.return_value = {"success": True, "result": []}
        demo.private("GET", "orders", product_ids=84)
        self.assertEqual(
            request.call_args.args[1],
            "https://cdn-ind.testnet.deltaex.org/v2/orders?product_ids=84",
        )
        self.assertFalse(request.call_args.kwargs["allow_redirects"])

    @patch("session.bundle")
    def test_mocked_demo_roundtrip(self, bundle):
        bundle.return_value = (None, None)
        b = Mock(unit=0.001, tick=0.1)
        b.enter.return_value = {"id": 1}
        b.position.side_effect = [1, 0]
        b.protected.return_value = True
        b.fills.return_value = [
            {"price": 50000, "size": 1, "side": "buy", "commission": 0.03},
            {"price": 50100, "size": 1, "side": "sell", "commission": 0.03},
        ]
        data = bars()
        for bar in data:
            bar["close"] = 50000
        with (
            patch("session.ready", return_value=True),
            patch("session.candles", return_value=data),
            patch("session.time.time", return_value=3605),
            patch("session.time.sleep"),
            patch("session.predict", return_value=np.array([[30.0, -30.0]])),
            patch("session.quote", return_value=(49999, 50000)),
            patch("session.Broker", return_value=b),
        ):
            s = Session(P | {"mode": "Demo", "trades": 1})
            s.stop.wait = Mock()
            s.run()
        self.assertEqual(s.state["status"], "Complete")
        self.assertAlmostEqual(s.state["net"], 0.04)
        b.flatten.assert_called_once()
        self.assertEqual(s.state["position"], "Flat")
