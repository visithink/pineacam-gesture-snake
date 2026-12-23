# 手势贪吃蛇（gesture_snake）

PineaCAM（松果派，MaixCAM2，MaixPy 4.12.6）上的单文件游戏：**对着摄像头左右挥手**控制贪吃蛇转向，吃到红色果实加分，撞墙或咬到自己结束。全部在端侧运行，不使用网络、不需要个人 Key。

| 开始 | 游戏中 | 左挥转向 | 右挥转向 | 结束 |
| --- | --- | --- | --- | --- |
| <img src="docs/ready.jpg" width="160"> | <img src="docs/play.jpg" width="160"> | <img src="docs/turn_left.jpg" width="160"> | <img src="docs/turn_right.jpg" width="160"> | <img src="docs/over.jpg" width="160"> |

> 截图为板端 640×480 界面，均由脚本化探针（`SNAKE_PROBE=1`，右侧预览标注「模拟输入」）生成，用于稳定复现界面与转向；真实摄像头预览与帧率另在板端验证，未把实拍画面放入仓库。

## 玩法

1. 首页点「手势贪吃蛇」→ 点「开始游戏」，或直接挥一下手开始。
2. 手伸进摄像头画面，**向左挥 = 左转，向右挥 = 右转**（相对当前前进方向）。摄像头默认按镜像（自拍）视角显示，你向左挥、画面里的手也向左；若发现方向相反，点右侧「镜像：开/关」切换，选择会保存。
3. 吃到红色果实 +10 分，长度 +1，速度略微加快；撞墙或咬到自己结束。
4. 手离开画面 1.2 秒自动暂停，手回来自动继续；右上角「退出」随时返回桌面。

## 挥手判定

`WaveDetector` 把手部框中心的横向位置当作信号：

- 0.30 秒窗口内净位移 ≥ 屏宽 10% 就算一次挥手，缓慢移动和来回小幅抖动不触发；
- 触发后手**回移 6%** 或**短暂停住**（最近 3 帧跨度 ≤ 3.5%）就重新武装，既避免同一次挥动的残余位移连续触发两次，也不需要长时间停顿；
- 丢手超过 0.25 秒清空样本，手重新入镜不会被误判为挥手；
- 多只手时取置信度最高的一只。
- 摄像头默认开启 `hmirror` 水平镜像：正对镜头时身体向左挥，画面里的手也向左移动，识别方向与动作一致。

参数集中在 `WaveDetector.__init__`，手感不合适可调 `min_dx` / `window`。

## 文件

| 文件 | 说明 |
| --- | --- |
| `main.py` | 应用本体：蛇逻辑、挥手判定、UI、摄像头与模型调用（单文件自包含） |
| `app.yaml` / `icon.png` | 应用清单与 160×160 图标 |
| `install.py` | 电脑端 `check / selftest / install` |
| `test_local.py` | 离线测试（蛇移动/吃食/死亡、挥手判定、暂停恢复、触摸按钮、镜像配置、忙碌标记、探针时间线等 33 项） |
| `docs/` | 板端界面截图 |

## 电脑端

```powershell
python -B gesture_snake/install.py check      # 只读核对三件套与语法
python -B gesture_snake/install.py selftest   # 跑 test_local.py（33 项）
python -B gesture_snake/install.py install    # 确认 yes 后写入 /maixapp/apps/gesture_snake 并刷新首页
python -B gesture_snake/install.py update     # 已安装时更新三件套并刷新首页（会校验目录归属）
```

临时试跑（不改首页）：

```powershell
python -B skills/maixpy/scripts/maixpy_skill/cli.py run gesture_snake/main.py --timeout 120
python -B skills/maixpy/scripts/maixpy_skill/cli.py mode exit
```

## 实现要点

- 摄像头与手部模型：`nn.HandLandmarks(model='/root/models/hand_landmarks.mud')`，640×480 取景，`detect(conf_th=0.6)`；只用最高分手部框的中心 x。
- 镜像：创建相机后调用 `cam.hmirror(1)`（自拍视角，预览与识别坐标一起翻转）；可用右侧「镜像」按钮或 `/root/.config/gesture_snake/config.json` 的 `{"mirror": true/false}` 覆盖。
- 忙碌标记：启动时若 `/maixapp/modelbest/run/busy` 的属主进程已不存在会自动接管；属主仍存活则提示设备忙，错误页可点屏幕退出。
- 渲染：`display.Display()` 640×480，左侧 20×20 棋盘（每格 24 px），右侧 HUD 含分数、长度、速度、手部状态、实时预览与退出按钮。
- 设备独占：运行期间写 `/maixapp/modelbest/run/busy`，退出删除；摄像头先 `close()` 再释放屏幕。
- 游戏节奏：起始 280 ms/格，每吃一个果实减 5 ms，最快 150 ms/格。
- 转向即时提示：挥手被识别时在蛇头上方短暂显示「← 左转 / 右转 →」，确认手势已生效。

## 验证状态

- ✅ 电脑离线：`python -B gesture_snake/test_local.py` → **33 项通过**（含"一次挥动不重复触发""回移后快速重新武装""丢手重置""镜像配置""忙碌标记接管"等回归用例）。
- ✅ 板端（2026-12-23，MaixCAM2 `10.145.25.1`）：
  - 镜像接口实测：`cam.hmirror(1)` 返回旧值 0，随后 `cam.hmirror()` 读到 1；启动日志 `SNAKE_MIRROR 0` 表示设置前值为 0、已切换为镜像；
  - 残留忙碌标记（PID 已不存在）被自动接管：日志 `SNAKE_STALE_BUSY 153319`，应用正常启动；
  - 探针模式渲染 **38–40 fps**，`probe_ready / play / turn_left / turn_right / over` 五张界面截图目检：面板无重叠、蛇朝向与「当前 上/右」一致、结束页完整；
  - 脚本化挥手验证转向链路：`右 → 上（左挥）→ 右（右挥）`，计分 10、长度 4；
  - 真实摄像头模式 **18.3–18.4 fps**（640×480 取景 + 手部检测 + 预览），预览为实时画面、无花屏，无 traceback，`exit_code 0`；
  - 已安装到 `/maixapp/apps/gesture_snake`，`app.info` 出现 `[gesture_snake]` 条目，安装后 `mode exit` 恢复首页（`daemon=running launcher=running autostart=none`），`/maixapp/modelbest/run/busy` 已释放。
- ⏳ 未验证：**真人手**的检测率与挥手手感（需要你对着板子实际玩）。当前只验证了模型加载、推理帧率、界面与转向逻辑。

## 已知限制

- 手离镜头太远、画面过暗、背景杂乱时 `hand_landmarks` 可能漏检；漏检只会暂停游戏，不会误计分。
- 一次挥动后把手回移一点或短暂停住即可再次触发；连续同向快挥需要约 0.15 秒停顿（防连触设计）。
- 若仍觉得钝：把 `min_dx` 调到 0.08、`window` 调到 0.26；若误触太多则反向调整。
- 若左右仍然相反：点一次右侧「镜像」按钮即可翻转（配置会保存到 `/root/.config/gesture_snake/config.json`）。
- 2.4 寸屏幕，HUD 已按大字少元素设计；若想更快节奏可调 `SnakeGame.BASE_TICK_MS`。
- 纯本地运行，不采集、不上传画面。

## 隐私

摄像头画面只在板端用于手部检测与右侧小窗预览，不写入文件、不联网。`SNAKE_PROBE=1` 为演示探针，仅用于截图与自测，正常使用不要设置。
