# Mindustry 自动控制

在原版 v160.8 赛普罗战役地图上，用 CPU 训练可读的建造、物流和作战策略。当前以**空载单关**为验收条件。毁灭难度独立复验中，真菌通道占领 **24/24**，冰冻森林占领 **21/24**。关闭外圈扩建后分别为 19/24 和 12/24。行星发射终端能自产空军并出击，仍未攻破敌方核心。

[空载训练设计、配对结果和失败记录](docs/empty-launch.md) · [部署参数](exports/settle/policy.json) · [验收轨迹](exports/settle/traces/)

## 运行和观看

Linux、JDK 17、Python 3.12。首次构建校验游戏 JAR 并按需下载 JDK。控制器仅用 Python 标准库。

```bash
bash scripts/bootstrap.sh
python3 -m flight.replay --sector fungalPass --seed 1 --trace runs/empty-pass.jsonl
python3 -m flight.replay --sector fungalPass --seed 1 --after 40000
python3 -m flight.replay --sector frozenForest --seed 7
python3 -m flight.replay --sector planetaryTerminal --seed 1 --limit 90000
python3 -m flight.replay --sector fungalPass --seed 1 --after 40000 --desktop runs/desktop-pass
python3 -m unittest discover -s tests -v
```

每局使用新存档、核心核子、全科技、RTS 进攻 AI 和默认毁灭难度。可用 `--difficulty normal` 或 `--difficulty hard` 切换难度。跳过前置关和发射费用，核心开局库存必须全零，禁止建造 Landing Pad。保留原图设施、原生任务和波次触发条件。仅游戏占领事件算通关。

桌面验收需指定新目录，保存独立存档、`trace.jsonl` 和 `game.log`。策略结束后窗口保留至手动关闭。实时步进与无界面固定步进可能产生不同结果。`--trace` 要求新文件，记录开局、行动、回执、累计入库、队伍与战果。

可用 `--after 40000` 在占领后再发展 40000 tick，重新扫描已解禁的矿区并用物品桥连接远端阵列。占领时间单列为 capture_tick，最终时间为 tick。波次关中 RTS 设置已打开，但引擎仅在进攻图实际激活 RTS AI。

桌面集成测试可在安装 Xvfb 的 Linux 机器上用 `MINDUSTRY_DESKTOP_TEST=1 xvfb-run -a python3 -m unittest discover -s tests -p test_desktop.py` 运行。测试约一分钟，自动关闭临时窗口。

## 训练与复验

```bash
python3 -m flight.evolve runs/pass-training --sector fungalPass --workers 6 --hours 2 --seed 2900000 --limit 220000
python3 -m flight.evolve runs/terminal-training --siege --workers 3 --hours 3.4 --seed 3800000
python3 -m flight.replay --verify runs/paired-check --seed 3900000 --repeats 12
```

- `flight/grid.py` 从矿格、障碍、建筑占地和敌方核心禁区规划钻头、加工厂和有向传送带。合流时为下游整段保留输送能力。
- `flight/settle.py` 按游戏回读造价补采、施工、供弹和修复。`flight/army.py` 负责真菌通道的工厂、升级和编队，部分布局依赖该图的既有电网与矿区。
- `flight/evolve.py` 用每代相同游戏种子比较候选，按占领、敌方核心、存活、有效产能和距离选择父代。重复原命令从已完成代继续，截止时间保存在 state.json。复验对照关闭外圈扩建，单独保留开局矿线。
- `exports/settle/policy.json` 是当前策略。未收录地图使用通用采集、加工和防守程序。终端使用钛矿物品桥、空军工厂和卸载器，可用 `--trace` 检查出击与核心损伤。
- [游戏接口](game_bridge/README.md) · [历史实验](docs/flight.md)。`exports/flight` 和提交 `f08f1c0` 使用旧版高载荷条件，历史成绩不能用于空载验收。更早的训练器见 [归档](archive/README.md)。
