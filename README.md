# Mindustry 自动控制

在 Mindustry v160.8 原版赛普罗进攻关卡中，用 CPU 搜索可以阅读和复验的建设、调度和突袭参数。当前版本可以从一个独立关卡开局自动建设、生产、供弹和指挥空军。**尚未占领行星发射终端，也未从新战役连续推进到终端。**

在已选的五张地图上，用全新种子做了 100 对毁灭难度复验。部署策略占领 **76/100**，直飞基准占领 **38/100**。每局限 48000 tick。该统计只覆盖独立开局的五张图，未计入尚未攻克的终端与 Naval Fortress。[分图成绩与失败记录](docs/flight.md)

## 运行

Linux、JDK 17、Python 3.12。首次构建校验游戏 JAR 并在需要时下载 JDK。训练和复验只需要 Python 标准库。

```bash
bash scripts/bootstrap.sh
python3 -m flight.replay --sector fungalPass --seed 950000
python3 -m flight.replay --sector infestedCanyons --seed 18000000 --trace runs/infested.jsonl
python3 -m unittest discover -s tests -v
```

可将关卡换成 `extractionOutpost`、`perilousHarbor`、`overgrowth` 或 `infestedCanyons`。每次创建临时无界面存档。可选的 `--trace` 需要新文件名，避免覆盖已有复盘。默认使用毁灭难度、RTS 进攻 AI、全科技和预设发射物资，省略前置关卡与发射费用。只将游戏原生占领事件记作通关。程序输出逐局 JSON，包括出击时间、目标、派遣数量、核心损伤、占领和失守状态。

在桌面上实时观看同一策略，使用一个新的运行目录：

```bash
python3 -m flight.replay --sector fungalPass --seed 950000 --desktop runs/desktop-fungal-pass
```

运行目录保存独立存档、`trace.jsonl` 和 `game.log`。策略结束后窗口会保留，关闭窗口即可结束进程。桌面版使用实时步进，同种子的过程可能与固定步进复验不同。

## 训练与复验

[实验设计、逐局记录与结果](docs/flight.md) · [底层操作接口](game_bridge/README.md)

```bash
python3 -m flight.curriculum runs/my-training --rounds 32 --repeats 6
python3 -m flight.report runs/my-training
python3 -m flight.replay --policy runs/my-training/policy.json --verify runs/my-check --seed 960000
```

- `game_bridge/` 负责游戏规则、观测、核心机施工与原生 RTS 命令。
- `flight/` 负责布局、产线、调度、路线搜索和对照评估。五张部署地图共用控制器，终端的远程采矿和四级产线试验使用专用布置。
- `exports/flight/` 保存训练产物和可复核的数据。较大的冻结环境写入本地 `runs/`。
- 先前的训练器与测试放在 `archive/legacy/`。新训练无须加载旧模型。见[旧版说明](LEGACY.md)与[归档索引](archive/README.md)。
