# Mindustry 底层操作脚手架

`game_bridge/` 包含可独立运行的 Python 客户端和 Java Mod 源码，基线是 Mindustry v160.8。Python 仅使用标准库。工程根目录的 `scripts/bootstrap.sh` 固定下载并校验游戏依赖，`scripts/build.sh` 用 JDK 17 编译 Mod。

复制到独立工作区时，保留 `game_bridge/` 与 `scripts/` 的相对目录结构。在新根目录运行以下命令即可使用，无需复制训练器、模型或历史战役存档。

```bash
bash scripts/bootstrap.sh
python3 -m game_bridge tiny --scenario TransportTiny --seed 42 --ticks 30
python3 -m game_bridge campaign --ticks 120 --action '{"kind":"WAIT"}'
```

两个命令默认使用临时游戏数据目录。战役入口允许多次传入 `--action`，按顺序提交一批指令。显式指定 `--profile` 时，原版开图和 `--save` 可以写入该配置的战役存档。

## 文件与职责

| 路径 | 职责 |
| --- | --- |
| `transport.py` | 启动固定步进 Worker、启动实时桌面端、通过标准流或 IPC 目录交换 JSON |
| `tiny.py` | 练习回合协议、单步结果和行动掩码 |
| `campaign.py` | 原版赛普罗请求客户端、观测、行动提交、存档 |
| `java/src/autocontrol/` | 游戏侧 Mod、动作校验、原版模拟推进和观测、练习场景 |
| `../trainer/` | 回合策略、产线规划、战役编排、训练与评估 |

旧的 `trainer.env` 和 `trainer.campaign.CampaignClient` 导入仍可使用，同一份底层实现也供桌面策略入口调用。

## 协议与调试

- 两类请求均携带 `version: 1`、严格递增的 `request_id` 和 `op`。无界面端等待请求期间冻结模拟时间。桌面端正常运行，通过交换目录中的 `request.json` 和 `response.json` 通信，每条请求结束后再发送下一条。
- 练习协议使用 `describe`、`reset`、`step`、`close`。`step` 提交一个动作、当前回合 ID 和 1–360 tick，返回观测、奖励、结束原因及动作结果。
- 战役协议使用 `describe`、`open`、`observe`、`step`、`save`、`close`。`step` 接收 1–600 tick 与最多 96 条指令，提供每条指令的即时提交结果。后续观测可检查队列、最近事件、库存、电网和单位。`queued` 表示接受到队列。需要科技或矿物详情时读取 `open` 或 `observe` 返回的地图和目录。
- 战役支持 `GATHER` 手采、`BUILD` 原版施工、`HAUL` 搬运、`LOAD` 炮塔补弹、`RESEARCH` 科研、`WAIT` 等待和 `CANCEL` 取消当前行动与队列。游戏侧校验物资、位置与科技。显式调用 `unlock_tech` 会修改所用配置的科技状态。

```python
from game_bridge.campaign import CampaignClient
from game_bridge.transport import LocalWorker

with LocalWorker(campaign=True) as worker:
    client = CampaignClient(worker)
    initial = client.request("open", sector="groundZero")
    reply = client.request("step", ticks=120, actions=[{"kind": "WAIT"}])
    print(initial["observation"]["core"], reply["observation"]["tick"])
```

要连接图形客户端，可用 `start_desktop(data, ipc, log_path, campaign=True)` 启动游戏，将返回的进程和 `ipc` 交给 `FileTransport(ipc, process)`，再把该传输传给同一个 `CampaignClient`。练习模式使用 `campaign=False` 和 `Environment`。调用方负责关闭游戏进程。每个桌面实例使用单独的 IPC 目录。战役持久配置应由单个控制器持有。
