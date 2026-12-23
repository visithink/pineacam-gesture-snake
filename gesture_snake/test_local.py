"""gesture_snake 电脑端离线测试（不连设备、不联网）。

用法: python -B gesture_snake/test_local.py -v
"""
import importlib.util
import os
import random
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load_main():
    spec = importlib.util.spec_from_file_location('snake_main', HERE / 'main.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


m = load_main()


class SnakeTests(unittest.TestCase):
    def test_initial_state(self):
        g = m.SnakeGame(rng=random.Random(1))
        self.assertEqual(len(g.body), 3)
        self.assertEqual(g.dir, (1, 0))
        self.assertEqual(g.score, 0)
        self.assertTrue(g.alive)
        self.assertNotIn(g.food, g.body)

    def test_step_moves_forward(self):
        g = m.SnakeGame(rng=random.Random(2))
        g.food = (0, 0)
        head = g.body[0]
        self.assertEqual(g.step(), 'ok')
        self.assertEqual(g.body[0], (head[0] + 1, head[1]))
        self.assertEqual(len(g.body), 3)

    def test_turn_left_right(self):
        g = m.SnakeGame(rng=random.Random(3))
        g.dir = (1, 0)
        g.turn(-1)
        self.assertEqual(g.dir, (0, -1))   # 向右前进时左转 = 向上
        g.dir = (1, 0)
        g.turn(1)
        self.assertEqual(g.dir, (0, 1))    # 右转 = 向下
        g.dir = (0, -1)
        g.turn(-1)
        self.assertEqual(g.dir, (-1, 0))
        g.dir = (0, -1)
        g.turn(1)
        self.assertEqual(g.dir, (1, 0))

    def test_turn_never_reverses(self):
        g = m.SnakeGame(rng=random.Random(4))
        for delta in (-1, 1, -1, 1, -1):
            old = g.dir
            g.turn(delta)
            self.assertNotEqual(g.dir, (-old[0], -old[1]))

    def test_eat_grows_and_scores(self):
        g = m.SnakeGame(rng=random.Random(5))
        hx, hy = g.body[0]
        g.food = (hx + 1, hy)
        base_tick = g.tick_ms
        self.assertEqual(g.step(), 'eat')
        self.assertEqual(g.score, 10)
        self.assertEqual(len(g.body), 4)
        self.assertLess(g.tick_ms, base_tick)
        self.assertNotIn(g.food, g.body)

    def test_wall_death(self):
        g = m.SnakeGame(rng=random.Random(6))
        g.dir = (1, 0)
        g.body = [(g.COLS - 1, 5), (g.COLS - 2, 5), (g.COLS - 3, 5)]
        self.assertEqual(g.step(), 'dead')
        self.assertFalse(g.alive)

    def test_self_death(self):
        g = m.SnakeGame(rng=random.Random(7))
        g.body = [(5, 5), (5, 6), (6, 6), (6, 5), (6, 4)]
        g.dir = (0, 1)  # 向下咬到 (5,6)
        self.assertEqual(g.step(), 'dead')

    def test_tail_cell_is_free(self):
        g = m.SnakeGame(rng=random.Random(8))
        g.body = [(5, 5), (5, 6), (6, 6), (6, 5)]
        g.dir = (0, 1)  # 走到尾巴 (6,5) 之外
        g.body = [(5, 5), (5, 6), (6, 6), (6, 5)]
        g.dir = (1, 0)
        g.body = [(5, 5), (6, 5), (6, 6), (5, 6)]
        g.dir = (0, 1)  # 目标 (5,6) 是尾巴，允许通过
        self.assertEqual(g.step(), 'ok')

    def test_food_never_on_body(self):
        for seed in range(60):
            g = m.SnakeGame(rng=random.Random(seed))
            for _ in range(30):
                g.step()
                if not g.alive or g.won:
                    break
                self.assertNotIn(g.food, g.body)

    def test_dead_game_ignores_input(self):
        g = m.SnakeGame(rng=random.Random(9))
        g.alive = False
        self.assertEqual(g.step(), 'idle')
        self.assertFalse(g.turn(-1))


class WaveTests(unittest.TestCase):
    def feed_path(self, path, dt=1 / 30, start=0.0):
        w = m.WaveDetector()
        out = []
        t = start
        for nx in path:
            action = w.feed(t, nx)
            if action:
                out.append(action)
            t += dt
        return out

    def test_wave_left(self):
        path = [0.60 - i * 0.03 for i in range(11)]   # 0.2 秒内左移 0.30
        self.assertEqual(self.feed_path(path), ['left'])

    def test_wave_right(self):
        path = [0.30 + i * 0.03 for i in range(11)]
        self.assertEqual(self.feed_path(path), ['right'])

    def test_slow_drift_ignored(self):
        path = [0.50 + i * 0.002 for i in range(40)]  # 1.3 秒缓慢右移
        self.assertEqual(self.feed_path(path), [])

    def test_oscillation_ignored(self):
        path = [0.50, 0.53, 0.50, 0.53, 0.50, 0.53, 0.50, 0.53, 0.50, 0.53]
        self.assertEqual(self.feed_path(path), [])

    def test_no_double_fire_on_same_motion(self):
        # 一次挥动后手停在远处，残余位移不应再触发第二次
        path = [0.18 + i * 0.03 for i in range(11)] + [0.48] * 12
        self.assertEqual(self.feed_path(path), ['right'])

    def test_rearm_after_settle(self):
        w = m.WaveDetector()
        t = 0.0
        for i in range(11):
            w.feed(t, 0.60 - i * 0.03)
            t += 1 / 30
        for _ in range(8):
            w.feed(t, 0.27)
            t += 1 / 30
        out = None
        for i in range(11):
            out = w.feed(t, 0.27 + i * 0.03) or out
            t += 1 / 30
        self.assertEqual(out, 'right')

    def test_gap_resets_samples(self):
        w = m.WaveDetector()
        t = 0.0
        for i in range(11):
            w.feed(t, 0.60 - i * 0.03)
            t += 1 / 30
        t += 0.5  # 丢手 0.5 秒
        # 重新出现在远处，不应立即触发
        out = None
        for _ in range(5):
            out = w.feed(t, 0.95) or out
            t += 1 / 30
        self.assertIsNone(out)

    def test_too_few_samples(self):
        w = m.WaveDetector()
        self.assertIsNone(w.feed(0.0, 0.9))
        self.assertIsNone(w.feed(0.01, 0.1))

    def test_fast_rearm_after_reverse(self):
        # 左挥触发后手立即回移，应能马上接一次右挥（跟手）
        w = m.WaveDetector()
        t = 0.0
        first = None
        for i in range(6):
            first = w.feed(t, 0.60 - i * 0.03) or first
            t += 1 / 30
        self.assertEqual(first, 'left')
        second = None
        for nx in (0.55, 0.58, 0.61, 0.64, 0.67):
            second = w.feed(t, nx) or second
            t += 1 / 30
        self.assertEqual(second, 'right')


class HandPickTests(unittest.TestCase):
    class Obj:
        def __init__(self, x, y, w, h, score):
            self.x, self.y, self.w, self.h, self.score = x, y, w, h, score

    def test_pick_highest_score(self):
        objs = [self.Obj(10, 20, 100, 80, 0.6), self.Obj(300, 20, 100, 80, 0.9)]
        hand = m.pick_hand(objs)
        self.assertAlmostEqual(hand['nx'], 350 / 640)
        self.assertEqual(hand['box'], (300, 20, 100, 80))

    def test_pick_none(self):
        self.assertIsNone(m.pick_hand([]))


class AppLogicTests(unittest.TestCase):
    def test_pause_and_resume(self):
        app = m.GameApp()
        app.state = 'play'
        now = 10.0
        app.hand = {'nx': 0.5, 'ny': 0.5, 'box': None, 'score': 1.0}
        app.hand_seen_at = now
        app.last_step = now
        app.advance(now)
        self.assertEqual(app.state, 'play')
        app.hand = None
        app.advance(now + 1.0)
        self.assertEqual(app.state, 'play')
        app.advance(now + 2.3)
        self.assertEqual(app.state, 'paused')
        app.hand = {'nx': 0.5, 'ny': 0.5, 'box': None, 'score': 1.0}
        app.hand_seen_at = now + 1.4
        app.advance(now + 1.4)
        self.assertEqual(app.state, 'play')

    def test_wave_turns_snake(self):
        app = m.GameApp()
        app.state = 'play'
        app.last_step = 0.0
        t = 0.0
        app.game = m.SnakeGame(rng=random.Random(11))
        app.game.dir = (1, 0)
        for i in range(11):
            app.hand = {'nx': 0.60 - i * 0.03, 'ny': 0.5, 'box': None, 'score': 1.0}
            app.hand_seen_at = t
            app.advance(t)
            t += 1 / 30
        self.assertEqual(app.game.dir, (0, -1))

    def test_death_enters_over(self):
        app = m.GameApp()
        app.state = 'play'
        app.game = m.SnakeGame(rng=random.Random(12))
        app.game.dir = (1, 0)
        app.game.body = [(app.game.COLS - 1, 5), (app.game.COLS - 2, 5), (app.game.COLS - 3, 5)]
        app.hand = {'nx': 0.5, 'ny': 0.5, 'box': None, 'score': 1.0}
        app.hand_seen_at = 1.0
        app.last_step = 0.0
        app.advance(1.0)
        self.assertEqual(app.state, 'over')

    def test_hit_boxes(self):
        self.assertTrue(m.hit(500, 440, m.EXIT_BOX))
        self.assertFalse(m.hit(10, 10, m.EXIT_BOX))

    def test_touch_start_and_exit(self):
        class FakeTouch:
            def __init__(self, seq):
                self.seq = list(seq)

            def read(self):
                return self.seq.pop(0) if self.seq else (0, 0, False)

        app = m.GameApp()
        app.touch = FakeTouch([(10, 10, False), (200, 330, True)])
        app.poll_touch()
        app.poll_touch()
        self.assertEqual(app.state, 'play')
        app.touch = FakeTouch([(0, 0, False), (500, 440, True)])
        app.poll_touch()
        app.poll_touch()
        self.assertTrue(app.quit)
        app2 = m.GameApp()
        app2.touch = FakeTouch([(10, 10, False), (10, 10, True)])
        app2.poll_touch()
        app2.poll_touch()
        self.assertEqual(app2.state, 'ready')

    def test_probe_timeline(self):
        p = m.ProbeHand()
        self.assertIsNone(p.at(0.0))
        self.assertAlmostEqual(p.at(1.5), 0.50)
        self.assertLess(p.at(2.7), 0.30)
        self.assertGreater(p.at(4.7), 0.60)


class MirrorConfigTests(unittest.TestCase):
    def setUp(self):
        self.old_dir = m.CONFIG_DIR
        self.old_path = m.CONFIG_PATH
        self.tmp = tempfile.TemporaryDirectory()
        m.CONFIG_DIR = Path(self.tmp.name) / 'gesture_snake'
        m.CONFIG_PATH = m.CONFIG_DIR / 'config.json'

    def tearDown(self):
        m.CONFIG_DIR = self.old_dir
        m.CONFIG_PATH = self.old_path
        self.tmp.cleanup()

    def test_default_on_and_roundtrip(self):
        self.assertTrue(m.load_mirror())
        m.save_mirror(False)
        self.assertFalse(m.load_mirror())
        m.save_mirror(True)
        self.assertTrue(m.load_mirror())

    def test_malformed_defaults_on(self):
        m.CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        m.CONFIG_PATH.write_text('not json', encoding='utf-8')
        self.assertTrue(m.load_mirror())

    def test_toggle_button(self):
        class FakeTouch:
            def __init__(self, seq):
                self.seq = list(seq)

            def read(self):
                return self.seq.pop(0) if self.seq else (0, 0, False)

        app = m.GameApp()
        self.assertTrue(app.mirror)
        app.touch = FakeTouch([(0, 0, False), (500, 400, True)])
        app.poll_touch()
        app.poll_touch()
        self.assertFalse(app.mirror)
        self.assertFalse(m.load_mirror())


class BusyMarkerTests(unittest.TestCase):
    def setUp(self):
        self.old_busy = m.BUSY
        self.old_alive = m.pid_alive
        self.tmp = tempfile.TemporaryDirectory()
        m.BUSY = Path(self.tmp.name) / 'run' / 'busy'
        m.BUSY.parent.mkdir(parents=True)

    def tearDown(self):
        m.BUSY = self.old_busy
        m.pid_alive = self.old_alive
        self.tmp.cleanup()

    def test_stale_marker_taken_over(self):
        m.BUSY.write_text('999999')
        m.pid_alive = lambda pid: False
        with m.in_use():
            self.assertEqual(m.BUSY.read_text().strip(), str(os.getpid()))
        self.assertFalse(m.BUSY.exists())

    def test_live_marker_blocks(self):
        m.BUSY.write_text('999999')
        m.pid_alive = lambda pid: True
        with self.assertRaises(RuntimeError):
            with m.in_use():
                pass
        self.assertTrue(m.BUSY.exists())

    def test_non_numeric_marker_blocks(self):
        m.BUSY.write_text('not-a-pid')
        m.pid_alive = lambda pid: False
        with self.assertRaises(RuntimeError):
            with m.in_use():
                pass


if __name__ == '__main__':
    unittest.main()
