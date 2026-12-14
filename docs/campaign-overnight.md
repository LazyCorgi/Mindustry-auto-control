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

本工作区运行目录为 `archive/data/serpulo/overnight/serpulo-overnight-20261213`，服务为 `mindustry-serpulo-overnight-20261213`。

```bash
systemctl --user status mindustry-serpulo-overnight-20261213
cat archive/data/serpulo/overnight/serpulo-overnight-20261213/status.json
tail -n 5 archive/data/serpulo/overnight/serpulo-overnight-20261213/episodes.jsonl
```

用同一组原生检查点另建一轮实验时，可指定新的运行目录。使用冻结代码启动，避免后续编辑影响训练。

```bash
python3 -m trainer.campaign_overnight prepare --run runs/serpulo-overnight-next \
  --hours 14 --workers 12 --ticks 350000 --candidates 53 \
  --train crateredBattleground=archive/data/serpulo/checkpoints/train/serpulo-validation-a \
  --train ruinousShores=archive/data/serpulo/checkpoints/train/serpulo-heavy-study \
  --train ruinousShores=archive/data/serpulo/checkpoints/train/serpulo-coast-study \
  --train windsweptIslands=archive/data/serpulo/checkpoints/train/serpulo-windswept-study \
  --validate biomassFacility=archive/data/serpulo/checkpoints/holdout/serpulo-biomass-validation \
  --validate windsweptIslands=archive/data/serpulo/checkpoints/holdout/serpulo-windswept-lean \
  --validate ruinousShores=archive/data/serpulo/checkpoints/holdout/serpulo-naval-study
cd runs/serpulo-overnight-next/code
python3 -m trainer.campaign_overnight run --run ..
```

## 2026 年 12 月 14 日验收

正式任务于北京时间 12 月 13 日 18:56:45 开始，12 月 14 日 08:56:45 停止派发，08:57:22 完成收尾。服务正常退出，重启 0 次。逐局日志共有 16,267 条唯一记录，各条记录的存档哈希与冻结清单一致。共有 4 局触及 350,000 tick 仿真上限，均按未占领计入；运行错误为 0。

| 阶段 | 方案数 | 记录局数 | 完整配对条件数 |
| --- | ---: | ---: | ---: |
| 初筛 | 53 | 8,314 | 156 |
| 细化 | 34 | 4,605 | 135 |
| 留出 | 6 | 3,348 | 558 |

初筛的 46 局和细化的 15 局来自未凑齐的配对，保留在逐局日志中。全部留出对局均成功配对，每种方案各有 558 局。

| 留出检查点 | 科技条件 | 默认策略 | 候选 `search-042` |
| --- | --- | ---: | ---: |
| Ruinous Shores | 标准 | 24/93 | 60/93 |
| Ruinous Shores | 全科技 | 74/93 | 58/93 |
| Windswept Islands，420 铜开局 | 标准 / 全科技 | 各 0/93 | 各 0/93 |
| Biomass Facility | 标准 / 全科技 | 各 0/93 | 各 0/93 |
| 合计 | 两种科技 | 98/558 | 118/558 |

标准科技 Ruinous Shores 的配对中，候选独胜 44 局，默认独胜 8 局。全科技中，候选独胜 10 局，默认独胜 26 局。留出合计提高 3.6 个百分点，收益来自一个标准科技检查点。训练产物的 `promoted` 字段依据留出总占领数，部署验收还需考虑科技与关卡。候选跨关卡通关验收未通过，仓库默认策略保留。

候选在低物资 Windswept Islands 的 186 局中有 162 局达到第 30 波，在 Biomass Facility 的 186 局中有 12 局达到第 20 波。这些对局均在最终占领前失守。

在全部留出局中，候选的平均铜入库由 4.24 提高到 4.48 铜/秒，带载缺电时间由 4.1% 降到 1.2%，平均堵塞工厂由 0.052 降到 0.024。平均堵塞矿机由 5.55 升到 5.78，缺铜且流量不足的时间由 5.5% 升到 6.8%。

使用候选参数在原生战役入口复跑 Ruinous Shores 标准科技种子 `700003`，游戏正常推进至第 30 波后失守。通宵留出记录中的同存档、同种子对局触发了占领。因此验收采用多局结果，会将种子视作配对条件。

用同三份留出存档、同两种科技条件和 4 个新种子 `900000–900003` 共复验 48 局。默认和候选均占领 5/24 局。全部占领发生在 Ruinous Shores，其标准科技结果为默认 2/4、候选 1/4，全科技为默认 3/4、候选 4/4。标准科技的留出优势在这批新种子中未复现。复验未增加地图，不能据此推断其他战役关卡。 [复验逐局记录](../exports/campaign/overnight-20261213-replays.jsonl)

候选参数已导出，可用无界面或图形战役入口的 `--defense-model` 在独立配置中实验。[候选参数和配对统计](../exports/campaign/overnight-20261213-search-042.json)
