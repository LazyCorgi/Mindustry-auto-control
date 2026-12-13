# Mindustry 自动控制

在 Mindustry v160.8 的小型场景中自动规划和建设产线，恢复被破坏的物流，协调生产与炮塔供弹，并调度机动小队。游戏引擎负责原生施工、扣料、物资运输、加工、炮塔射击和单位武器。仓库中的 CPU 策略包可以直接加载。

## 运行和验收

项目以 Linux x86-64、Python 3.12 和 JDK 17 验证。引导脚本校验官方桌面端与服务端 JAR 的 SHA-256，并在缺少 JDK 17 时将 Zulu JDK 安装到项目的 `.cache/`。可通过 `JDK_HOME` 选择已有的 JDK 17。

```bash
bash scripts/bootstrap.sh
python3 -m trainer.desktop --scenario JointTiny --profile exports/cpu --seed 10007
```

桌面命令在图形桌面会话中运行。顶部面板显示交付、拦截波次和小队状态。出现 `TARGET REACHED` 后窗口会保持打开。每次演示的独立数据目录、`game.log` 与 `result.json` 位于 `runtime/desktop-*/`。

```bash
python3 -m trainer.deploy
python3 -m trainer.run --scenario RepairTiny --profile exports/cpu --seed 5000 --episodes 32
python3 -m trainer.run --scenario JointTiny --profile exports/cpu --seed 10000 --episodes 64
python3 -m unittest discover -s tests -v
```

## 场景

| 场景 | 控制任务 | 初始预算 |
| --- | --- | --- |
| `TransportTiny` | 绕过障碍，持续交付铜 | 18 铜 |
| `ProductionTiny` | 选址并布线，持续交付石墨 | 120 铜、35 铅 |
| `SiliconTiny` | 用独立煤线、沙线及原版电网给硅炉供料 | 72 铜、28 铅 |
| `RepairTiny` | 硅产线持续交付后，重建被破坏的在运传送带，再验证持续产能 | 72 铜、28 铅 |
| `DefenseTiny` | 共享预算建设石墨产线和炮塔供弹线，拦截两波袭击 | 132 铜、35 铅 |
| `TacticsTiny` | 独立小队拦截来犯单位，使用移动、攻击、保持和撤退指令 | 无施工预算 |
| `JointTiny` | 通过同一引擎同时验收石墨交付、炮塔拦截和小队防守 | 132 铜、35 铅 |

石墨和铜目标均为累计交付至少 10 件，并在连续两个 6 游戏秒窗口内各交付至少 3 件。硅目标提高到累计 18 件、每个窗口至少 6 件。维修考核要求用原朝向重建断点，重建后继续运行两个完整窗口，并有至少 18 件新增交付。固定物品源与容器属于场景设施。

## 学习与对照

```bash
python3 -m trainer.learn --episodes 1200 --seed 17
python3 -m trainer.construction --rollouts 384 --seed 17
python3 -m trainer.dispatch --training-maps 64 --seed 17
python3 -m trainer.tactics --training-maps 96 --seed 17
python3 -m trainer.bench --workers 1 2 4 --episodes 128
```

训练命令保存模型和留出集逐局数据到 `runs/`。运输策略用回合式蒙特卡洛控制估计前沿动作价值。硅产线与维修共用一个线性评分器，按在游戏中采样的回报，从搜索生成的厂址与物流方案中联合选择。防守调度使用学到的任务价值选择生产或防守优先，按共享库存检查两项需求的预算。小队策略按敌方位置和数量选择接敌方案，移动控制和武器瞄准在游戏内执行。

建设课程另提供可选的 Gymnasium 接口。基础运行与 CPU 策略包使用 Python 标准库。

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-gym.txt
.venv/bin/python -m unittest discover -s tests -v
```

`trainer.gym_env.MindustryConstructionEnv` 提供四个建设课程的固定离散动作编号、合法掩码，以及地图、设备库存、供电和进度张量。动作 0 为等待，动作 1 为取消。其余槽位以 `y * 21 + x` 排序，每格依次为四个传送带朝向、场景允许的加工建筑和拆除。 [Gymnasium Env 接口](https://gymnasium.farama.org/api/env/)

## 引擎接口

- `describe` 返回游戏和观测动作版本。 `reset` 接收场景和有符号 32 位种子。 `step` 接收回合 ID、1–360 个 tick 和动作。
- 建设动作包括 `WAIT`、`PLACE`、`REMOVE` 和 `CANCEL_PLAN`。施工由原版 Mega 队列执行，快照报告进行中、完成、取消或失败。场景固定设施受保护。
- 小队接受 `MOVE(x,y)`、`ATTACK(target)`、`HOLD` 和 `RETREAT`。攻击目标是快照中可见的本局单位编号。
- 地图原点在左下角，坐标向右、向上递增。传送带朝向 0–3 依次为东、北、西、南。2×2 工厂的施工锚点在其左下角。
- `grid[y][x]` 记录地形、建筑与施工占用。 `mask[y][x]` 的位 0–3 为传送带朝向，位 4 为场景工厂。拆除、取消、炮塔和小队目标有各自的权限字段。
- 每条请求带协议版本和递增的请求 ID。无界面 worker 通过 JSON 行与 Python 交换，等待请求期间冻结游戏时间。桌面客户端按正常速度更新，经独立目录中的原子文件进行交换。两端共用场景逻辑和执行校验。

## 实验边界

目前的课程覆盖固定规模的小地图，使用固定供料设施和受控袭击。部署包使用方案评分、任务价值表和游戏原生控制。大地图、独立采矿、任意配方、战役管理、更复杂的维修和长期调度需要单独验收。

上游基线为 `v160.8`，提交 `19a0f40d44514f4802a8b79770456e7e32e34da0`。 [Mindustry 官方发布](https://github.com/Anuken/Mindustry/releases/tag/v160.8)

[首轮验收记录](docs/acceptance.md) · [进阶验收记录](docs/advanced-acceptance.md) · [初始实施指南](Mindustry%20强化学习实施指南.md)
