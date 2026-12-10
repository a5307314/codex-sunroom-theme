"""Exercise first and subsequent startup replies through both launcher entry paths."""
import json
from pathlib import Path
import queue
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import launch
from engine import Rooms
from transport import Pipes


class StartupCheck(unittest.TestCase):
    def setUp(self):
        self.pipe = object.__new__(Pipes)
        self.pipe.n = 0
        self.pipe.w = 123
        self.pipe.q = Mock()
        self.pipe.proc = Mock()
        self.pipe.proc.poll.return_value = None
        self.pipe.endtest = Mock()
        self.pipe.close = Mock()
        self.pipe.profile = Path(__file__).parent
        self.room = Mock()
        self.room.chat_relay = None
        self.room.tick.return_value = [{'css': True}]
        self.requests = []

        def write(fd, raw):
            self.requests.append(json.loads(raw.rstrip(b'\0')))
            return len(raw)

        for p in (patch('transport.os.write', write),
                  patch.object(launch, 'Pipes', return_value=self.pipe),
                  patch.object(launch, 'Rooms', return_value=self.room),
                  patch.object(launch, 'log'), patch.object(launch, 'suspend'),
                  patch.object(launch.time, 'sleep')):
            p.start()
            self.addCleanup(p.stop)

    def test_delayed_reply_is_used_without_resending(self):
        # A 15-second startup misses the old 10-second wait.
        def delayed_reply(timeout):
            if timeout < 15:
                raise queue.Empty
            return {'id': 1, 'result': {'targetInfos': []}}

        self.pipe.q.get.side_effect = delayed_reply
        launch.theme('test', probe=True)
        self.assertEqual([r['method'] for r in self.requests], ['Target.getTargets'])
        self.room.tick.assert_called_once_with([])
        self.pipe.endtest.assert_called_once()

    def test_no_reply_is_bounded_in_both_modes(self):
        self.pipe.q.get.side_effect = queue.Empty
        for probe in (False, True):
            with self.subTest(probe=probe):
                with self.assertRaisesRegex(launch.StartupError, '30 秒.*仍在运行'):
                    launch.theme('test', probe)
                self.pipe.proc.wait.assert_not_called()
                self.pipe.proc.terminate.assert_not_called()
        self.assertEqual(len(self.requests), 2)
        self.assertEqual(self.pipe.close.call_count, 2)
        self.pipe.endtest.assert_called_once()

    def test_early_exit_and_pipe_closure(self):
        self.pipe.q.get.return_value = None
        for code, detail in ((0, '退出码 0'), (None, '管道已断开')):
            self.pipe.proc.poll.return_value = code
            with self.subTest(code=code), self.assertRaisesRegex(launch.StartupError, detail):
                launch.theme('test', probe=False)

    def test_later_missing_reply_names_the_stage_and_stops(self):
        page = dict(targetId='page', type='page', url='app://-/index.html')
        stages = [
            ('Target.getTargets', {'targetInfos': []}),
            ('Target.getTargets', {'targetInfos': [page]}),
            ('Target.attachToTarget', {'sessionId': 'session'}),
            ('Page.getFrameTree', {'frameTree': {'frame': {'id': 'frame', 'url': page['url']}}}),
            ('Page.createIsolatedWorld', {'executionContextId': 1}),
            ('Runtime.evaluate', {'result': {'value': 'load'}}),
            ('Runtime.evaluate', {'result': {'value': 'ready'}}),
            ('Runtime.evaluate', {'result': {'value': {'css': True}}}),
        ]
        labels = ['读取主题状态', '加载主题', '同步主题设置']
        for probe in (False, True):
            for index in range(1, len(stages)):
                method = stages[index][0]
                expected = labels[index-5] if index >= 5 else method
                with self.subTest(probe=probe, stage=expected):
                    self.requests.clear()
                    clock = [100.]
                    def reply(timeout):
                        pos = len(self.requests)-1
                        name, result = stages[pos]
                        self.assertEqual(self.requests[pos]['method'], name)
                        if pos == index:
                            self.assertAlmostEqual(timeout, 30.)
                            clock[0] += timeout
                            raise queue.Empty
                        return {'id': self.pipe.n, 'result': result}

                    self.pipe.q.get.side_effect = reply
                    with patch('engine.payload', return_value='test-theme'):
                        room = Rooms(self.pipe)
                    with patch.object(launch, 'Rooms', return_value=room), \
                         patch.object(room, 'start_chats'), \
                         patch.object(launch.time, 'monotonic', side_effect=lambda: clock[0]), \
                         self.assertRaisesRegex(launch.StartupError, expected) as error:
                        launch.theme('test', probe)
                    self.assertIn('30.0 秒', str(error.exception))
                    self.assertEqual(len(self.requests), index+1)
                    self.pipe.proc.wait.assert_not_called()

    def test_slow_page_can_become_ready(self):
        self.pipe.q.get.return_value = {'id': 1, 'result': {'targetInfos': []}}
        clock = [0.]
        self.room.tick.side_effect = lambda targets: [{'css': clock[0] >= 40}]
        def sleep(seconds):
            clock[0] += seconds
        with patch.object(launch.time, 'monotonic', side_effect=lambda: clock[0]), \
             patch.object(launch.time, 'sleep', side_effect=sleep):
            launch.theme('test', probe=True)
        self.assertGreaterEqual(clock[0], 40)
        self.assertEqual(self.pipe.reply_timeout, 10)

    def test_total_budget_caps_the_next_reply(self):
        clock = [0.]
        def reply(timeout):
            if len(self.requests) == 1:
                return {'id': self.pipe.n, 'result': {'targetInfos': []}}
            self.assertAlmostEqual(timeout, 2.)
            clock[0] += timeout
            raise queue.Empty
        def slow_tick(targets):
            clock[0] += 58
            self.pipe.call('Page.getFrameTree')
        self.room.tick.side_effect = slow_tick
        self.pipe.q.get.side_effect = reply
        with patch.object(launch.time, 'monotonic', side_effect=lambda: clock[0]), \
             self.assertRaisesRegex(launch.StartupError, 'Page.getFrameTree.*2.0 秒'):
            launch.theme('test', probe=True)


if __name__ == '__main__':
    unittest.main()
