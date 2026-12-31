import unittest
from main import Route, GROUPS, np


class TestRoute(unittest.TestCase):
    def test_cycle(self):
        rng = np.random.default_rng(42)
        images = {k: [rng.integers(0, 256, (16, 26, 3), dtype=np.uint8)]
                  for k in GROUPS + ['home']}
        route = Route()

        def show(key, click=False):
            frame = np.zeros((90, 160, 3), np.uint8)
            if key:
                frame[20:36, 50:76] = images[key][0]
            action = route.step(frame, images)
            self.assertEqual(action and action[1:], (key, 63, 28) if click else None)

        show('places')
        show('home')
        show('places', True)
        show('green', True)
        show('peak', True)
        show('arrival')
        self.assertEqual(route.state, 'Дежурство')
        show('reconnect', True)
        show('confirm', True)
        show('places')
        show('home')
        show('places', True)
        show('yellow')
        show('peak', True)
        images['arrival'] = []
        show(None)
        show(None)
        self.assertEqual(route.state, 'Дежурство')


if __name__ == '__main__':
    unittest.main()
