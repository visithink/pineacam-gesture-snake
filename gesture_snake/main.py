"""手势贪吃蛇（gesture_snake）| 板端单文件应用（MaixCAM2 / MaixPy 4.12.6）

玩法：对着摄像头左右挥手控制贪吃蛇转向，吃到红色果实加分，撞墙或咬到自己结束。
- 端侧运行：本地 `hand_landmarks.mud` 检测手部框与关键点，不上传任何画面。
- 挥手判定：手部中心在短时间窗内产生足够大的横向位移才触发，带冷却与丢手重置，
  避免抖动和重新入镜误触发。
- 无手 1.2 秒自动暂停，手回到画面自动继续；始终保留屏幕「退出」按钮。

本文件不依赖网络与个人 Key。`SNAKE_PROBE=1` 为真机演示探针（脚本化挥手输入、
自动截图并退出），正常使用不要设置。
"""
import contextlib
import json
import os
import random
import time
import traceback
from collections import deque
from pathlib import Path

APP_ID = 'gesture_snake'
W, H = 640, 480
CELL = 24
COLS, ROWS = 20, 20
BOARD = CELL * COLS
PANEL_X = BOARD
MODEL = os.environ.get('SNAKE_MODEL', '/root/models/hand_landmarks.mud')
FONT = '/maixapp/share/font/SourceHanSansCN-Regular.otf'
BUSY = Path('/maixapp/modelbest/run/busy')
DEBUG_IMAGES = os.environ.get('MAIXPY_DEBUG_IMAGES') == '1'
PROBE = os.environ.get('SNAKE_PROBE') == '1'

INK = (8, 18, 16)
BOARD_BG = (12, 26, 22)
GRID = (22, 44, 38)
PANEL_BG = (18, 34, 30)
PAPER = (240, 248, 240)
MUTED = (150, 176, 166)
ACCENT = (231, 67, 40)
GREEN = (74, 200, 120)
GREEN_DARK = (40, 130, 84)
HEAD = (180, 255, 150)
AMBER = (245, 180, 70)
BUTTON = (44, 84, 70)
BUTTON_DARK = (34, 66, 56)

PREVIEW = (PANEL_X + 8, 176, 144, 108)
MIRROR_BOX = (PANEL_X + 8, 390, 144, 26)
EXIT_BOX = (PANEL_X + 8, 424, 144, 44)
START_BOX = (170, 312, 140, 52)
RESTART_BOX = (170, 316, 140, 52)
RESUME_BOX = (170, 316, 140, 52)

DIR_TEXT = {(1, 0): '右', (-1, 0): '左', (0, -1): '上', (0, 1): '下'}

CONFIG_DIR = Path('/root/.config/gesture_snake')
CONFIG_PATH = CONFIG_DIR / 'config.json'


def load_mirror():
    """默认按镜像（自拍视角）显示与识别，配置文件可覆盖。"""
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding='utf-8'))
        return bool(data.get('mirror', True))
    except Exception:
        return True


def save_mirror(on):
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        with contextlib.suppress(OSError):
            os.chmod(CONFIG_DIR, 0o700)
        tmp = CONFIG_PATH.with_name('config.json.tmp')
        tmp.write_text(json.dumps({'mirror': bool(on)}), encoding='utf-8')
        with contextlib.suppress(OSError):
            os.chmod(tmp, 0o600)
        os.replace(tmp, CONFIG_PATH)
    except Exception:
        pass


# --------------------------------------------------------------------------- 纯逻辑
class SnakeGame:
    """网格贪吃蛇：转向、前进、吃食、撞墙/咬到自己。"""

    COLS = COLS
    ROWS = ROWS
    BASE_TICK_MS = 280
    MIN_TICK_MS = 150
    STEP_MS = 5
    SCORE_PER_FOOD = 10

    def __init__(self, rng=None):
        self.rng = rng or random.Random()
        cx, cy = self.COLS // 2, self.ROWS // 2
        self.body = [(cx, cy), (cx - 1, cy), (cx - 2, cy)]
        self.dir = (1, 0)
        self.food = None
        self.score = 0
        self.eaten = 0
        self.alive = True
        self.won = False
        self.tick_ms = self.BASE_TICK_MS
        self.place_food()

    def place_food(self):
        free = [(x, y) for y in range(self.ROWS) for x in range(self.COLS)
                if (x, y) not in self.body]
        if not free:
            self.food = None
            self.won = True
            return
        self.food = self.rng.choice(free)

    def turn(self, delta):
        """delta=-1 左转（逆时针），+1 右转（顺时针）；转向永远垂直于当前方向。"""
        if not self.alive or self.won:
            return False
        dx, dy = self.dir
        self.dir = (dy, -dx) if delta < 0 else (-dy, dx)
        return True

    def step(self):
        """前进一步，返回 ok / eat / dead / idle。"""
        if not self.alive or self.won:
            return 'idle'
        hx, hy = self.body[0]
        dx, dy = self.dir
        head = (hx + dx, hy + dy)
        if not (0 <= head[0] < self.COLS and 0 <= head[1] < self.ROWS):
            self.alive = False
            return 'dead'
        if head in self.body[:-1]:
            self.alive = False
            return 'dead'
        self.body.insert(0, head)
        if self.food is not None and head == self.food:
            self.score += self.SCORE_PER_FOOD
            self.eaten += 1
            self.tick_ms = max(self.MIN_TICK_MS, self.tick_ms - self.STEP_MS)
            self.place_food()
            return 'eat'
        self.body.pop()
        return 'ok'


class WaveDetector:
    """把手部中心横向位置序列判定为「左挥 / 右挥」。

    window 秒内净位移达到 min_dx（归一化屏宽）就触发，追求跟手。
    触发后进入「等待复位」：手回移 reset_dx 或短暂停住（最近 3 帧跨度 ≤ settle）
    就重新武装，既避免同一次挥动的残余位移连触发，也不需要长时间停顿。
    丢手超过 gap 秒清空样本，避免手重新入镜被误判为挥手。
    """

    def __init__(self, window=0.30, min_dx=0.10, cooldown=0.18, gap=0.25,
                 reset_dx=0.06, settle=0.035):
        self.window = window
        self.min_dx = min_dx
        self.cooldown = cooldown
        self.gap = gap
        self.reset_dx = reset_dx
        self.settle = settle
        self.samples = deque()
        self.last_fire = -1e9
        self.last_seen = None
        self.needs_reset = False
        self.fire_x = 0.0
        self.fire_dir = 0

    def reset(self):
        self.samples.clear()
        self.last_seen = None
        self.needs_reset = False

    def feed(self, t, nx):
        if self.last_seen is not None and t - self.last_seen > self.gap:
            self.samples.clear()
            self.needs_reset = False
        self.last_seen = t
        self.samples.append((t, nx))
        while self.samples and t - self.samples[0][0] > self.window:
            self.samples.popleft()
        if self.needs_reset:
            moved_back = (nx - self.fire_x) * self.fire_dir <= -self.reset_dx
            recent = [item[1] for item in list(self.samples)[-3:]]
            stable = len(recent) >= 3 and max(recent) - min(recent) <= self.settle
            if moved_back or stable:
                self.needs_reset = False
                self.samples.clear()
                self.samples.append((t, nx))
            return None
        if len(self.samples) < 3 or t - self.last_fire < self.cooldown:
            return None
        xs = [item[1] for item in self.samples]
        dx = xs[-1] - xs[0]
        if dx <= -self.min_dx:
            return self._fire(t, nx, -1, 'left')
        if dx >= self.min_dx:
            return self._fire(t, nx, 1, 'right')
        return None

    def _fire(self, t, nx, direction, name):
        self.last_fire = t
        self.needs_reset = True
        self.fire_x = nx
        self.fire_dir = direction
        self.samples.clear()
        return name


def pick_hand(objs):
    """多只手时取置信度最高的一只，返回归一化中心与像素框。"""
    best = None
    for obj in objs:
        if best is None or obj.score > best.score:
            best = obj
    if best is None:
        return None
    return {
        'nx': (best.x + best.w / 2.0) / W,
        'ny': (best.y + best.h / 2.0) / H,
        'box': (best.x, best.y, best.w, best.h),
        'score': float(best.score),
    }


class ProbeHand:
    """真机演示探针：按时间线给出脚本化手部横向位置。"""

    def __init__(self):
        self.start = None

    def elapsed(self, t):
        if self.start is None:
            self.start = t
        return t - self.start

    def at(self, t):
        e = self.elapsed(t)
        if e < 1.0:
            return None
        if e < 2.2:
            return 0.50
        if e < 2.45:
            return 0.50 - (e - 2.2) / 0.25 * 0.32
        if e < 3.1:
            return 0.18
        if e < 3.35:
            return 0.18 + (e - 3.1) / 0.25 * 0.62
        return 0.80


def pid_alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except Exception:
        return True


def clear_stale_busy():
    """只有标记属主进程确实不存在时才清理，避免误删正在运行的应用。"""
    try:
        owner = int(BUSY.read_text().strip())
    except Exception:
        return False
    if pid_alive(owner):
        return False
    try:
        BUSY.unlink()
    except OSError:
        return False
    print('SNAKE_STALE_BUSY', owner, flush=True)
    return True


@contextlib.contextmanager
def in_use():
    pid = str(os.getpid())
    claimed = False
    if BUSY.parent.parent.is_dir():
        BUSY.parent.mkdir(exist_ok=True)
        for attempt in (0, 1):
            try:
                with BUSY.open('x') as file:
                    file.write(pid)
                claimed = True
                break
            except FileExistsError:
                if attempt == 0 and clear_stale_busy():
                    continue
                raise RuntimeError('设备忙，请退出其他应用再开')
    try:
        yield
    finally:
        if claimed:
            try:
                if BUSY.read_text().strip() == pid:
                    BUSY.unlink()
            except OSError:
                pass


def save_debug(img, name):
    if not DEBUG_IMAGES:
        return
    try:
        folder = os.environ.get('MAIXPY_SKILL_RUN_DIR', '/tmp/maixpy_skill/manual') + '/artifacts'
        os.makedirs(folder, exist_ok=True)
        path = folder + '/' + name
        img.save(path)
        print('MAIXPY_SKILL_IMAGE', path, flush=True)
    except Exception:
        pass


# --------------------------------------------------------------------------- 界面
class GameApp:
    def __init__(self):
        self.app = self.camera = self.display = self.image = self.nn = self.touchscreen = None
        self.cam = self.screen = self.touch = self.detector = None
        self.game = SnakeGame()
        self.wave = WaveDetector()
        self.state = 'ready'
        self.quit = False
        self.hand = None
        self.hand_seen_at = -1e9
        self.hand_lost_at = None
        self.last_step = 0.0
        self.touch_down = False
        self.probe = ProbeHand() if PROBE else None
        self.saved = set()
        self.last_draw = 0.0
        self.flash_text = ''
        self.flash_until = 0.0
        self.preview_img = None
        self.frame_no = 0
        self.mirror = load_mirror()

    # ----- 绘制辅助 -----
    def col(self, rgb):
        return self.image.Color.from_rgb(*rgb)

    def rect(self, c, x, y, w, h, rgb):
        c.draw_rect(int(x), int(y), int(w), int(h), self.col(rgb), thickness=-1)

    def text(self, c, x, y, s, rgb=PAPER, scale=1.0):
        c.draw_string(int(x), int(y), s, self.col(rgb), scale=scale)

    def text_center(self, c, cx, y, s, rgb=PAPER, scale=1.0):
        w = self.image.string_size(s).width() * scale
        self.text(c, cx - w / 2, y, s, rgb, scale)

    def button(self, c, box, label, bg=BUTTON, fg=PAPER):
        x, y, w, h = box
        self.rect(c, x, y, w, h, bg)
        self.text_center(c, x + w / 2, y + (h - 22) / 2, label, fg, 1.0)

    def canvas(self):
        return self.image.Image(W, H, self.image.Format.FMT_RGB888, bg=self.col(INK))

    # ----- 生命周期 -----
    def run(self):
        from maix import app, camera, display, image, nn, touchscreen
        self.app, self.camera, self.display = app, camera, display
        self.image, self.nn, self.touchscreen = image, nn, touchscreen
        try:
            with in_use():
                try:
                    image.load_font('cn', FONT, size=22)
                    image.set_default_font('cn')
                except Exception:
                    pass
                if not PROBE:
                    self.detector = self.nn.HandLandmarks(model=MODEL)
                    self.cam = camera.Camera(W, H, self.detector.input_format())
                    if self.mirror:
                        try:
                            print('SNAKE_MIRROR', self.cam.hmirror(1), flush=True)
                        except Exception as exc:
                            print('SNAKE_MIRROR_FAIL', exc, flush=True)
                self.screen = display.Display()
                if (self.screen.width(), self.screen.height()) != (W, H):
                    raise RuntimeError('应用需要 640×480 横屏')
                self.touch = touchscreen.TouchScreen()
                self.loop()
        finally:
            self.close_all()

    def loop(self):
        self.last_step = time.monotonic()
        fps_t = self.last_step
        fps_n = 0
        last_state = None
        while not self.app.need_exit() and not self.quit:
            now = time.monotonic()
            self.read_hand(now)
            self.advance(now)
            self.poll_touch()
            canvas = self.draw(now)
            if canvas is not None:
                self.screen.show(canvas)
                self.save_probe(canvas, now)
                if self.state != last_state:
                    last_state = self.state
                    save_debug(canvas, 'state_%s.jpg' % self.state)
                fps_n += 1
                if now - fps_t >= 3.0:
                    print('SNAKE_FPS %.1f state=%s' % (fps_n / (now - fps_t), self.state), flush=True)
                    fps_t, fps_n = now, 0
            if self.probe is not None and self.probe.elapsed(now) >= 8.0:
                print('SNAKE_PROBE_DONE state=%s score=%d len=%d dir=%s'
                      % (self.state, self.game.score, len(self.game.body), DIR_TEXT.get(self.game.dir)), flush=True)
                self.quit = True


    def close_all(self):
        if self.cam is not None:
            with contextlib.suppress(Exception):
                self.cam.close()
            self.cam = None
        self.detector = None
        for obj in (self.touch, self.screen):
            if obj is not None:
                with contextlib.suppress(Exception):
                    obj.close()

    # ----- 输入 -----
    def read_hand(self, now):
        if self.probe is not None:
            nx = self.probe.at(now)
            if nx is None:
                self.hand = None
            else:
                self.hand = {'nx': nx, 'ny': 0.5, 'box': None, 'score': 1.0}
            return
        try:
            frame = self.cam.read()
            objs = self.detector.detect(frame, conf_th=0.6, iou_th=0.45, conf_th2=0.7,
                                        landmarks_rel=False)
            self.hand = pick_hand(objs)
            self.frame_no += 1
            if self.frame_no % 2 == 1:
                with contextlib.suppress(Exception):
                    self.preview_img = frame.resize(PREVIEW[2], PREVIEW[3])
        except Exception:
            self.hand = None

    def hand_live(self, now):
        return now - self.hand_seen_at < 0.35

    # ----- 状态机 -----
    def start_game(self):
        self.game = SnakeGame(rng=random.Random(7) if self.probe is not None else None)
        if self.probe is not None:
            hx, hy = self.game.body[0]
            self.game.food = (hx + 2, hy)
        self.state = 'play'
        self.flash_text = ''
        self.wave.reset()
        self.last_step = time.monotonic()

    def advance(self, now):
        hand = self.hand
        if hand is not None:
            if self.hand_lost_at is not None:
                self.hand_lost_at = None
                self.wave.reset()
                if self.state == 'paused':
                    self.state = 'play'
                    self.last_step = now
            self.hand_seen_at = now
            action = self.wave.feed(now, hand['nx'])
            if action is not None:
                if self.state == 'ready':
                    self.start_game()
                elif self.state == 'play':
                    self.game.turn(-1 if action == 'left' else 1)
                    self.flash_text = '← 左转' if action == 'left' else '右转 →'
                    self.flash_until = now + 0.8
        if self.state == 'ready' and self.probe is not None and self.probe.elapsed(now) >= 1.0:
            self.start_game()
        if self.state == 'play':
            if not self.hand_live(now):
                if self.hand_lost_at is None:
                    self.hand_lost_at = now
                elif now - self.hand_lost_at > 1.2:
                    self.state = 'paused'
            else:
                self.hand_lost_at = None
            if now - self.last_step >= self.game.tick_ms / 1000.0:
                self.last_step = now
                result = self.game.step()
                if result == 'dead':
                    self.state = 'over'

    def poll_touch(self):
        x, y, pressed = self.touch.read()
        tap = pressed and not self.touch_down
        self.touch_down = pressed
        if not tap:
            return
        if hit(x, y, EXIT_BOX):
            self.quit = True
            return
        if hit(x, y, MIRROR_BOX):
            self.mirror = not self.mirror
            save_mirror(self.mirror)
            if self.cam is not None:
                try:
                    print('SNAKE_MIRROR', self.cam.hmirror(1 if self.mirror else 0), flush=True)
                except Exception as exc:
                    print('SNAKE_MIRROR_FAIL', exc, flush=True)
            return
        if self.state == 'ready' and hit(x, y, START_BOX):
            self.start_game()
        elif self.state == 'paused' and hit(x, y, RESUME_BOX):
            self.state = 'play'
            self.last_step = time.monotonic()
            self.wave.reset()
        elif self.state == 'over' and hit(x, y, RESTART_BOX):
            self.start_game()

    # ----- 绘制 -----
    def draw(self, now):
        c = self.canvas()
        self.draw_board(c)
        self.draw_panel(c, now)
        if self.state == 'ready':
            self.draw_ready(c)
        elif self.state == 'paused':
            self.draw_paused(c)
        elif self.state == 'over':
            self.draw_over(c)
        return c

    def draw_board(self, c):
        self.rect(c, 0, 0, BOARD, H, BOARD_BG)
        for i in range(1, COLS):
            c.draw_line(i * CELL, 0, i * CELL, BOARD, self.col(GRID), 1)
        for j in range(1, ROWS):
            c.draw_line(0, j * CELL, BOARD, j * CELL, self.col(GRID), 1)
        if self.game.food is not None:
            fx, fy = self.game.food
            self.rect(c, fx * CELL + 4, fy * CELL + 4, CELL - 8, CELL - 8, ACCENT)
            self.rect(c, fx * CELL + 8, fy * CELL + 8, 5, 5, (255, 190, 150))
        total = max(1, len(self.game.body))
        for idx, (x, y) in enumerate(self.game.body):
            color = HEAD if idx == 0 else mix(GREEN, GREEN_DARK, idx / total)
            self.rect(c, x * CELL + 1, y * CELL + 1, CELL - 2, CELL - 2, color)
        hx, hy = self.game.body[0]
        self.rect(c, hx * CELL + 7, hy * CELL + 7, 4, 4, INK)
        if self.flash_text and time.monotonic() < self.flash_until:
            tx = min(max(hx * CELL - 12, 4), BOARD - 96)
            ty = max(hy * CELL - 32, 4)
            self.text(c, tx, ty, self.flash_text, AMBER, 1.0)
        c.draw_rect(BOARD - 2, 0, 2, H, self.col(GRID), thickness=-1)

    def draw_panel(self, c, now):
        self.rect(c, PANEL_X, 0, W - PANEL_X, H, PANEL_BG)
        self.text(c, PANEL_X + 10, 10, '手势贪吃蛇', PAPER, 1.0)
        self.text(c, PANEL_X + 10, 44, '分数', MUTED, 0.9)
        self.text(c, PANEL_X + 10, 66, str(self.game.score), HEAD, 2.0)
        self.text(c, PANEL_X + 10, 116, '长度 %d' % len(self.game.body), PAPER, 0.9)
        self.text(c, PANEL_X + 10, 140, '速度 %d' % int(1000 / self.game.tick_ms), MUTED, 0.9)

        px, py, pw, ph = PREVIEW
        self.rect(c, px - 2, py - 2, pw + 4, ph + 4, GRID)
        if PROBE:
            self.rect(c, px, py, pw, ph, (16, 30, 28))
            self.text(c, px + 4, py + 4, '模拟输入', MUTED, 0.7)
            if self.hand is not None:
                hx = px + int(self.hand['nx'] * pw)
                c.draw_circle(hx, py + ph // 2, 8, self.col(AMBER), thickness=-1)
        elif getattr(self, 'preview_img', None) is not None:
            with contextlib.suppress(Exception):
                c.draw_image(px, py, self.preview_img)
                if self.hand is not None and self.hand['box'] is not None:
                    bx, by, bw, bh = self.hand['box']
                    sx, sy = pw / W, ph / H
                    c.draw_rect(px + int(bx * sx), py + int(by * sy), int(bw * sx), int(bh * sy),
                                self.col(AMBER), 1)
        else:
            self.rect(c, px, py, pw, ph, (16, 30, 28))

        live = self.hand_live(now)
        self.text(c, PANEL_X + 10, 292, '手部：%s' % ('已识别' if live else '未识别'),
                  HEAD if live else MUTED, 0.9)
        self.text(c, PANEL_X + 10, 318, '挥手 左 / 右', PAPER, 0.9)
        self.text(c, PANEL_X + 10, 342, '控制转向', PAPER, 0.9)
        self.text(c, PANEL_X + 10, 366, '当前 %s' % DIR_TEXT.get(self.game.dir, '?'), AMBER, 1.0)
        self.button(c, MIRROR_BOX, '镜像：%s' % ('开' if self.mirror else '关'), BUTTON_DARK)
        self.button(c, EXIT_BOX, '退出', BUTTON_DARK)

    def overlay(self, c, alpha_color=(6, 16, 14)):
        self.rect(c, 0, 0, BOARD, H, alpha_color)

    def draw_ready(self, c):
        self.overlay(c)
        self.text_center(c, BOARD / 2, 96, '手势贪吃蛇', HEAD, 2.0)
        self.text_center(c, BOARD / 2, 160, '对着摄像头左右挥手，控制蛇转向', PAPER, 0.9)
        self.text_center(c, BOARD / 2, 190, '吃到红色果实 +10 分，别撞墙或咬到自己', MUTED, 0.8)
        self.button(c, START_BOX, '开始游戏')
        self.text_center(c, BOARD / 2, 380, '也可以直接挥一下手开始', MUTED, 0.8)

    def draw_paused(self, c):
        self.overlay(c, (10, 26, 22))
        self.text_center(c, BOARD / 2, 130, '已暂停', AMBER, 1.8)
        self.text_center(c, BOARD / 2, 180, '把手放回摄像头画面即可继续', PAPER, 0.9)
        self.text_center(c, BOARD / 2, 210, '当前分数 %d' % self.game.score, MUTED, 0.9)
        self.button(c, RESUME_BOX, '继续')

    def draw_over(self, c):
        self.overlay(c, (24, 12, 12))
        self.text_center(c, BOARD / 2, 110, '游戏结束', ACCENT, 2.0)
        self.text_center(c, BOARD / 2, 170, '得分 %d' % self.game.score, PAPER, 1.4)
        self.text_center(c, BOARD / 2, 215, '长度 %d' % len(self.game.body), MUTED, 0.9)
        self.button(c, RESTART_BOX, '重新开始')
        self.text_center(c, BOARD / 2, 390, '右上角「退出」返回桌面', MUTED, 0.8)

    def save_probe(self, canvas, now):
        if self.probe is None:
            return
        e = self.probe.elapsed(now)
        marks = [(0.6, 'probe_ready'), (1.8, 'probe_play'), (2.9, 'probe_turn_left'),
                 (3.9, 'probe_turn_right'), (5.5, 'probe_over')]
        for at, name in marks:
            if e >= at and name not in self.saved:
                self.saved.add(name)
                save_debug(canvas, name + '.jpg')
                print('SNAKE_PROBE_FRAME %s state=%s score=%d dir=%s'
                      % (name, self.state, self.game.score, DIR_TEXT.get(self.game.dir)), flush=True)


def hit(x, y, box):
    bx, by, bw, bh = box
    return bx <= x <= bx + bw and by <= y <= by + bh


def mix(a, b, t):
    t = max(0.0, min(1.0, t))
    return (int(a[0] + (b[0] - a[0]) * t),
            int(a[1] + (b[1] - a[1]) * t),
            int(a[2] + (b[2] - a[2]) * t))


def main():
    try:
        GameApp().run()
    except Exception as exc:
        msg = str(exc) if isinstance(exc, RuntimeError) else traceback.format_exc()
        print(traceback.format_exc(), flush=True)
        try:
            from maix import app, display, image, time as mtime, touchscreen
            screen = display.Display()
            ts = touchscreen.TouchScreen()
            img = image.Image(W, H, image.Format.FMT_RGB888, bg=image.Color.from_rgb(*INK))
            image.load_font('cn', FONT, size=20)
            image.set_default_font('cn')
            img.draw_string(12, 12, msg[:1100], image.Color.from_rgb(*PAPER), scale=1.0)
            img.draw_string(12, H - 36, '点击屏幕退出', image.Color.from_rgb(*AMBER), scale=1.0)
            screen.show(img)
            while not app.need_exit():
                x, y, pressed = ts.read()
                if pressed:
                    break
                mtime.sleep(0.05)
        except Exception:
            pass


if __name__ == '__main__':
    main()
