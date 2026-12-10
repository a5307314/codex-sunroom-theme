"""Exercise the first window-list reply through both launcher entry paths."""
import json
from pathlib import Path
import queue
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import launch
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


if __name__ == '__main__':
    unittest.main()
