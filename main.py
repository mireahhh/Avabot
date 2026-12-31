import os
import sys
import time
from pathlib import Path
from contextlib import contextmanager

import cv2
import numpy as np
from playwright.sync_api import sync_playwright, Error

ROOT = Path(sys.executable if getattr(sys, 'frozen', False) else __file__).resolve().parent
if sys.platform == "win32" and getattr(sys, "frozen", False):
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(Path(os.environ["LOCALAPPDATA"]) / "ms-playwright"))
URL = 'https://vk.ru/games/avatariya'
INTERVAL = 5
THRESHOLD = .90
GROUPS = 'places green yellow peak reconnect confirm arrival'.split()
cv2.setNumThreads(2)


def select_profile():
    base = ROOT / 'profiles'
    base.mkdir(exist_ok=True)
    profiles = sorted(p for p in base.iterdir() if p.is_dir())
    if not profiles:
        profiles = [base / 'default']
    for i, p in enumerate(profiles, 1):
        (p / 'home').mkdir(parents=True, exist_ok=True)
        print(i, p.name)
    while True:
        n = input('Номер профиля [1] > ').strip() or '1'
        if n.isdecimal() and 1 <= int(n) <= len(profiles):
            profile = profiles[int(n)-1]
            print('Профиль —', profile.name)
            return profile


def decode(data):
    return cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)


def load_templates(profile):
    folders = {key: ROOT / 'templates' / key for key in GROUPS}
    folders['home'] = profile / 'home'
    images = {}
    for key, folder in folders.items():
        folder.mkdir(parents=True, exist_ok=True)
        images[key] = []
        for f in folder.iterdir():
            if f.is_file() and f.suffix.lower() == '.png':
                data = f.read_bytes()
                img = decode(data) if data else None
                if img is None or min(img.shape[:2]) < 8 or cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).std() < 4:
                    raise ValueError(f'Нужен контрастный фрагмент PNG от 8×8 — {f}')
                images[key].append(img)
        if not images[key] and key != 'arrival':
            print('Нет PNG —', folder)
    return images


def find(frame, images, keys):
    best = None
    for key in keys:
        for img in images[key]:
            h, w = img.shape[:2]
            if h > frame.shape[0] or w > frame.shape[1]:
                continue
            result = cv2.matchTemplate(frame, img, cv2.TM_CCOEFF_NORMED)
            _, score, _, (x, y) = cv2.minMaxLoc(result)
            if score >= THRESHOLD:
                # Проверяем цвет отдельно, поскольку надписи на вкладках одинаковы.
                diff = cv2.absdiff(frame[y:y+h, x:x+w], img).mean()
                if diff <= 25:
                    hit = (score - diff / 255, key, x+w//2, y+h//2)
                    if best is None or hit > best:
                        best = hit
    return best


class Route:
    def __init__(self):
        self.state = 'Загрузка'
        self.misses = 0

    def step(self, frame, images):
        hit = find(frame, images, ['reconnect', 'confirm'])
        if hit:
            self.state = 'Перезаход'
            self.misses = 0
            return hit
        keys = {
            'Загрузка': ['home'], 'Перезаход': ['home'],
            'Дом': ['places'], 'Меню': ['yellow', 'green'],
            'Выбор пика': ['peak', 'green'],
            'Переход': ['arrival', 'peak'], 'Дежурство': [],
        }[self.state]
        hit = find(frame, images, keys)
        if not hit:
            self.misses += 1
            if self.state == 'Переход' and not images['arrival'] and self.misses >= 2:
                self.state = 'Дежурство'
            elif self.state in ('Дом', 'Меню', 'Выбор пика') and self.misses >= 4:
                recovered = find(frame, images, ['yellow', 'green', 'home'])
                if recovered:
                    self.state = 'Дом' if recovered[1] == 'home' else 'Меню'
                    self.misses = 0
            return None
        self.misses = 0
        key = hit[1]
        self.state = dict(home='Дом', places='Меню', green='Выбор пика',
                          yellow='Выбор пика', peak='Переход', arrival='Дежурство')[key]
        return hit if key in ('places', 'green', 'peak') else None


class Browser:
    def __init__(self, page, hidden):
        self.page = page
        self.hidden = hidden

    def screenshot(self):
        if self.hidden:
            self.page.bring_to_front()
        return self.page.screenshot(timeout=12000)

    def click(self, x, y):
        self.page.mouse.click(x, y, delay=80)
        self.page.mouse.move(2, 2)


@contextmanager
def chromium(profile, hidden):
    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            str(profile / 'browser'), headless=hidden, channel='chromium',
            viewport={'width': 1366, 'height': 768}, device_scale_factor=1,
            args=['--mute-audio', '--disable-background-timer-throttling',
                  '--disable-renderer-backgrounding'])
        try:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto(URL, wait_until='commit', timeout=60000)
            yield Browser(page, hidden)
        finally:
            ctx.close()


ENGINES = {'chromium': chromium}


def run(client, images, profile):
    route = Route()
    count = 0
    while True:
        start = time.monotonic()
        try:
            data = client.screenshot()
        except Error as exc:
            count += 1
            if count >= 3:
                raise
            print('Ошибка снимка', exc)
            time.sleep(INTERVAL)
            continue
        count = 0
        action = route.step(decode(data), images)
        print(time.strftime('%H:%M:%S'), profile.name, route.state, flush=True)
        if action:
            _, key, x, y = action
            print('Клик', key, x, y)
            client.click(x, y)
        if route.misses == 6:
            (profile / 'waiting.png').write_bytes(data)
            print('Снимок для проверки —', profile / 'waiting.png')
        time.sleep(max(.1, INTERVAL - (time.monotonic() - start)))


def main():
    profile = select_profile()
    config = profile / 'engine.txt'
    if not config.exists():
        config.write_text('chromium', encoding='utf8')
    engine = config.read_text(encoding='utf-8-sig').strip()
    if engine not in ENGINES:
        raise ValueError('Пока доступен только chromium')
    mode = input('1 — вход и снимки, 2 — бот в фоне, 3 — бот с окном [1] > ').strip() or '1'
    if mode not in ('1', '2', '3'):
        return
    images = load_templates(profile)
    if mode != '1' and any(not images[k] for k in ('home', 'places', 'green', 'yellow', 'peak')):
        print('Добавьте недостающие шаблоны маршрута.')
        return
    with ENGINES[engine](profile, mode == '2') as client:
        if mode == '1':
            folder = profile / 'shots'
            folder.mkdir(exist_ok=True)
            while input('Enter — снимок через 3 с, q — сохранить сеанс и выйти > ').strip().lower() != 'q':
                time.sleep(3)
                path = folder / f'{time.time_ns()}.png'
                path.write_bytes(client.screenshot())
                print(path)
        else:
            run(client, images, profile)


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print('Остановлено')
    except (Error, OSError, ValueError) as exc:
        print('Ошибка запуска или работы', exc)
        sys.exit(1)
