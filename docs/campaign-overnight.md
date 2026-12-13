# 赛普罗 14 小时训练

这轮使用 Mindustry v160.8 原版引擎搜索战役控制策略的参数。地图、敌军波次、设施耗料和占领条件来自原版存档。仿真和参数搜索在 CPU 上运行。工作站使用 12 个并行仿真进程，系统服务设置了 20 GB 内存上限。

| 阶段 | 预算 | 内容 |
| --- | ---: | --- |
| 初筛 | 7 小时 | 对照基础策略、供给反馈和既有策略，在 53 组初始参数中搜索 |
| 细化 | 4 小时 | 保留最多 8 组候选，围绕其矿线、供弹、电力和工事参数采样，再用独立随机流比较 |
| 留出 | 3 小时 | 冻结最多 3 组细化候选和 3 组对照，使用独立检查点与随机流比较 |

搜索范围包括铜入库目标、扩产批量、电力余量、战前铜储备、供弹炮塔线、维修发电容量、对空炮塔、海岸曲射火炮与大型墙体。每个检查点使用相同的随机流配对各方案，并分开记录标准科技和全科技。未凑齐配对的局保留在明细中。名次先按原版占领数，再按波次进度、入库、堵塞、缺弹、缺电和缺铜时间的综合回报。训练只产出候选及证据，运行中的游戏配置和仓库默认策略继续各自独立。

训练起点包括 Cratered Battleground、两份 Ruinous Shores 存档和 Windswept Islands。留出组包括 Biomass Facility、420 铜低物资起步的 Windswept Islands 和独立的 Ruinous Shores 存档。本轮覆盖有明确守波目标的关卡。后续攻占型关卡仍需对应的可玩检查点和单位生产、指挥策略。

## 运行与产物

运行目录包含冻结的训练代码、引擎、原生检查点和哈希。每局完成后追加 `episodes.jsonl`，约每分钟原子更新 `status.json`，阶段交接写出候选参数。完成后 `result.json` 保存配对总计和逐检查点、逐科技条件的汇总。意外退出后从同一目录、原截止时间继续，已记录的局不会重跑。训练到截止时间停止派发，至多等正在仿真的任务收尾。用户服务在桌面登录会话内运行，机器重启后可以从冻结的目录手动恢复。

本工作区运行目录为 `runs/serpulo-overnight-20261213`，服务为 `mindustry-serpulo-overnight-20261213`。

```bash
systemctl --user status mindustry-serpulo-overnight-20261213
cat runs/serpulo-overnight-20261213/status.json
tail -n 5 runs/serpulo-overnight-20261213/episodes.jsonl
```

用同一组原生检查点另建一轮实验时，可指定新的运行目录。使用冻结代码启动，避免后续编辑影响训练。

```bash
python3 -m trainer.campaign_overnight prepare --run runs/serpulo-overnight-next \
  --hours 14 --workers 12 --ticks 350000 --candidates 53 \
  --train crateredBattleground=runtime/serpulo-validation-a \
  --train ruinousShores=runtime/serpulo-heavy-study \
  --train ruinousShores=runtime/serpulo-coast-study \
  --train windsweptIslands=runtime/serpulo-windswept-study \
  --validate biomassFacility=runtime/serpulo-biomass-validation \
  --validate windsweptIslands=runtime/serpulo-windswept-lean \
  --validate ruinousShores=runtime/serpulo-naval-study
cd runs/serpulo-overnight-next/code
python3 -m trainer.campaign_overnight run --run ..
```
