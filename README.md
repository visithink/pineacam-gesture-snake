# 手势贪吃蛇 · PineCAM Gesture Snake

在 **松果派 PineaCAM（MaixCAM2 + MaixPy 4.12.6）** 上运行的纯端侧小游戏：对着摄像头**左右挥手**控制贪吃蛇转向，吃到红色果实加分，撞墙或咬到自己结束。**不联网、不需要个人 Key、画面不外传。**

| 开始 | 游戏中 | 左挥转向 | 右挥转向 | 结束 |
| --- | --- | --- | --- | --- |
| <img src="gesture_snake/docs/ready.jpg" width="150"> | <img src="gesture_snake/docs/play.jpg" width="150"> | <img src="gesture_snake/docs/turn_left.jpg" width="150"> | <img src="gesture_snake/docs/turn_right.jpg" width="150"> | <img src="gesture_snake/docs/over.jpg" width="150"> |

演示视频：[`docs/demo.mp4`](docs/demo.mp4)

## 玩法

1. 首页打开「手势贪吃蛇」→ 点「开始游戏」，或直接挥一下手开始。
2. 手伸进摄像头画面：**向左挥 = 左转，向右挥 = 右转**（相对当前前进方向）。
3. 吃到果实 +10 分、长度 +1、速度略加快；撞墙或咬到自己结束。
4. 手离开画面 1.2 秒自动暂停，手回来自动继续；右上角「退出」随时返回桌面。

摄像头默认按**镜像（自拍）视角**显示与识别：你向左挥，画面里的手也向左。若方向不符，点右侧「镜像：开/关」即可翻转并保存。

## 硬件与环境

- 松果派 PineaCAM / MaixCAM2（AX630C，640×480 触摸屏，摄像头）
- MaixPy 4.12.6
- 板端本地模型：`/root/models/hand_landmarks.mud`（MaixPy 预装）
- 不依赖网络、不依赖云端模型

## 技术要点

- **手部检测**：`nn.HandLandmarks`，640×480 取景，`detect(conf_th=0.6)`，多手取最高分；只用边框中心 x。
- **挥手判定**：0.30 秒窗口内横向净位移 ≥ 屏宽 10% 触发；最少 3 帧；触发后手回移 6% 或最近 3 帧停稳（跨度 ≤ 3.5%）重新武装，冷却 0.18 秒。丢手 0.25 秒清空样本。
- **镜像**：创建相机后 `cam.hmirror(1)`，预览与识别坐标一起翻转；可用「镜像」按钮或 `/root/.config/gesture_snake/config.json` 的 `{"mirror": true/false}` 覆盖。
- **游戏节奏**：起始 280 ms/格，每吃一个果实减 5 ms，最快 150 ms/格。
- **设备独占**：运行期写 `/maixapp/modelbest/run/busy`，退出删除；属主进程已死的残留标记会自动接管。
- **界面**：`display.Display()` 640×480，左侧 20×20 棋盘，右侧 HUD（分数、长度、速度、手部状态、实时预览、镜像/退出按钮）。

## 安装

### 方式一：手动（不依赖开发包）

```sh
scp gesture_snake/main.py gesture_snake/app.yaml gesture_snake/icon.png \
    root@<板子IP>:/maixapp/apps/gesture_snake/
ssh root@<板子IP> "python3 /maixapp/apps/gen_app_info.py"
```

（目录需先创建；`/maixapp/apps` 需要 root。完成后在首页找到「手势贪吃蛇」。）

### 方式二：松果派开发包

把 `gesture_snake/` 放回开发包根目录，保持目录名，然后：

```powershell
python -B gesture_snake/install.py check
python -B gesture_snake/install.py selftest   # 33 项离线测试
python -B gesture_snake/install.py install    # 确认 yes 后写入并刷新首页
python -B gesture_snake/install.py update     # 已安装时更新
```

开发包的 `skills/maixpy` 提供设备连接、`mode enter/exit` 与 `run` 调试能力。

## 测试与验证

- 电脑离线：`python -B gesture_snake/test_local.py` → **33 项通过**（蛇移动/吃食/死亡、挥手判定、暂停恢复、触摸按钮、镜像配置、忙碌标记、探针时间线）。
- 板端（2026-12-23，MaixCAM2）：
  - 探针模式渲染 38–41 fps；左挥→上、右挥→右；转向提示与朝向一致；
  - 真实摄像头模式 18–19 fps（640×480 取景 + 手部检测 + 预览），无 traceback；
  - 镜像接口实测 `hmirror()` 0 → 1；残留 busy 标记自动接管；
  - 已安装到 `/maixapp/apps/gesture_snake` 并从首页启动验证。

## 目录

```
gesture_snake/
  main.py        # 应用本体（单文件）
  app.yaml       # 清单
  icon.png       # 图标
  install.py     # 电脑端 check/selftest/install/update
  test_local.py  # 33 项离线测试
  README.md      # 应用详细说明
  docs/          # 板端界面截图
docs/demo.mp4    # 演示视频
```

## 说明

本项目为纯端侧实现，未调用云端模型；属于松果派 PineaCAM 应用生态，可作为 MiniCPM 硬件应用的外设/交互补充。

## 许可

MIT License，见 [LICENSE](LICENSE)。作者：刘平（独立开发者）。
