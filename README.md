# Mindustry 自动控制

在 Mindustry v160.8 中自动建设并运行小型石墨产线。控制器读取地图、施工权限和核心库存，选择石墨压缩机位置，绕开障碍并连接煤炭入口与石墨交付端。Mindustry 自己完成施工、扣料、加工和运输。项目包含同一引擎上的运输强化学习课程和可视验收入口。

## 运行

开发与验收环境为 Linux x86-64、Python 3.12、JDK 17。脚本校验官方桌面端与服务端 JAR 的 SHA-256，并在缺少 JDK 17 时将 Zulu JDK 安装到项目的 `.cache/`。可通过 `JDK_HOME` 指定已有的 JDK 17。施工、搜索和训练使用 CPU，桌面端使用本机图形驱动。

```bash
bash scripts/bootstrap.sh
python3 -m trainer.desktop --seed 42
```

第二条命令从图形桌面会话的终端执行。窗口右上角小地图、主地图与顶部的交付面板可以一起观察。面板显示 `TARGET REACHED` 后，游戏窗会保持打开，可以继续查看传送带、压缩机和容器。关闭窗口即可结束演示。桌面数据、日志和最终指标分别保存在该次 `runtime/desktop-*/` 目录内，与日常存档分开。

```bash
python3 -m trainer.run --scenario ProductionTiny --policy planner --seed 2000 --episodes 64
python3 -m trainer.learn --episodes 1200 --seed 17
python3 -m trainer.run --scenario TransportTiny --policy q --model runs/transport-q.json
python3 -m trainer.desktop --scenario TransportTiny --model runs/transport-q.json
python3 -m unittest discover -s tests -v
python3 -m trainer.bench --workers 1 2 4 --episodes 128
```

`trainer.run` 也支持 `wait` 和 `random` 对照。训练命令将模型权重、训练种子和实验元数据写到 JSON，并保存验证集与测试集逐局数据。首版采用回合式蒙特卡洛控制来估计动作价值。训练在种子 0–255 采样，验证使用 1000–1031，测试使用 2000–2063。运输策略沿当前传送带前沿选择下一格输出方向，因此评估也包括使用同一前沿规则与掩码的随机策略。

## 场景和动作协议

| 场景 | 控制权限 | 初始预算 | 时限 |
| --- | --- | --- | --- |
| `TransportTiny` | 放置传送带，路径有长短、高差和局部障碍变化 | 18 铜 | 25 游戏秒 |
| `ProductionTiny` | 放置传送带和 2×2 石墨压缩机，厂址与两段线路一起选择 | 120 铜、35 铅 | 60 游戏秒 |

两个场景都要求累计交付至少 10 件，且相邻两个 6 游戏秒窗口各至少交付 3 件。单独的原版物品源提供物料，原版容器计入净交付。ProductionTiny 的物品源提供煤，容器只统计石墨。施工使用原版 Mega 建造队列，压缩机消耗 75 铜和 30 铅。物品源、容器和核心均为固定设施。

- `describe` 返回游戏版本、运行模式和达标指标。 `reset` 接收 `scenario` 与有符号 32 位 `seed`。
- `step` 接收合法回合 ID、1–360 tick 和 `WAIT` 或 `PLACE`。返回起止 tick、实际步数、施工受理状态、奖励、结束标志与快照。受理后在快照中跟踪 `IN_PROGRESS`、`SUCCEEDED` 或 `FAILED`。
- 坐标以左下角 `(0, 0)` 为原点，向右、向上递增。传送带朝向 0–3 依次为东、北、西、南。2×2 压缩机使用左下角作为施工锚点。
- `grid[y][x]` 记录场景、建筑与施工占用。 `mask[y][x]` 用一个 32 进制字符编码可放置动作，位 0–3 对应四个传送带朝向，位 4 对应压缩机。每次施工前由引擎复核。
- 每条请求都有 `version=1` 和递增的 `request_id`。同一 worker 拒绝重放以及来自旧回合的 step。无界面 worker 通过专用标准输入输出交换 JSON 行。桌面演示使用独立运行目录下的原子文件交换。两端均在游戏线程读写世界，游戏日志独立记录。
- 无界面 worker 每个 tick 推进一次引擎逻辑和异步更新，等待命令期间冻结。桌面游戏按正常时间推进，步长可跨过请求的最小 tick 数。桌面入口和 Python 控制器使用相同的场景代码、建造语义和交付指标。

## 当前边界

ProductionTiny 的联合选址和布线由确定性搜索完成。已训练的策略覆盖 TransportTiny。场景使用固定物料源和小型白名单施工区，当前动作集为放置和等待。维修、拆除、采矿、防御调度、战役控制和大地图推理延迟评估属于后续里程碑。

项目直接复用已校验的官方发布包构建薄适配层。上游基线为 `v160.8`，提交 `19a0f40d44514f4802a8b79770456e7e32e34da0`。 [Mindustry 官方发布](https://github.com/Anuken/Mindustry/releases/tag/v160.8)

[验收与实测记录](docs/acceptance.md) · [初始实施指南](Mindustry%20强化学习实施指南.md)
