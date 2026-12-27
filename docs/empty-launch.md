# 空载战役训练记录

## 验收边界

Mindustry v160.8，赛普罗，临时单关，全科技，初始核心核子。省略前置关和发射费用。游戏桥在 exercise 拒绝非零载荷和 Landing Pad 建造，控制器检查首帧所有库存均为零，并拒绝带己方 Landing Pad 的地图。普通战役 open 仍遵循原游戏规则。初始地图设施保留，统计新增设施时按初始位置和类型排除。

启用 RTS 进攻 AI，回读行星开关和敌队实际规则。引擎只在进攻图激活该 AI。保留关卡自带教程和触发器，真菌通道的空军路线在本轮始终处于第 1 波，原图硅厂和蒸汽电网提供基础产能。冰冻森林从单核心起步，需建成电网并触发原生教学任务。仅 SectorCaptureEvent 计作胜利。超时、打掉部分核心或进入最后一波均不计。

## 从矿点到策略

1. 用地面可建性、浅水、静态障碍、现有建筑占地和核心禁区建立网格。按覆盖矿格数和接入距离挑选钻头。核心机先从裸矿采铜。施工前按原版造价检查库存，铜铅不足时补采，等待石墨或硅时限满则记录缺料并跳过项目。
2. 对每个产地，从输出边界广度优先搜索到核心或已有输送树。合流时预留整段下游的预计带宽。机械钻直接向石墨压缩机供煤，硅厂需同时接触砂矿、煤矿和发电机。远端区通过轴向跨度不超过 4 格的普通物品桥接入。规划并不保证实际无堵塞，尤其在战损、缺料跳过和多种物资混带时。
3. 真菌通道依靠原有电网和新建石墨厂、硅厂、空军工厂与增材重构厂生产轰炸机。调度器按库存搬运，按编队数量、航点和敌方剩余核心发令。终端另有钛矿桥、卸载器和空军工厂方案。波次图依据地面寻路入口和出生点估计防线方向，按库存补弹、修复和布置防空。
4. 每代用同一游戏种子比较父代及其参数变体，保留约前三分之一。变异包括钻头数、外圈轮次、编队、路径、防线、修复与弹药。评分先奖励原生占领，再考虑拆除核心、存活或波次、生产和覆盖距离。终端出击实验另给出击和伤害奖励。重启时从完整代的 state.json 继续。不同实验代码以各自冻结快照为准。
5. 训练候选默认要求完整参数至少重复 8 次。按训练占领率、成功局耗时和产能排序，零占领时看平均存活时间。罕见成功和终端出击另做探索性复验，单列在 checks。训练同种子不保证完全确定，保留所有未占领局。

迁移到新地图时，先固定参数评估，再搜索易失效的环节。通用部分是观测、资源核算、布线、动作队列、参数搜索和配对复验。真菌通道工厂坐标和终端岸防依赖地图。更换星球或模组还须修改桥的星球筛选、科技范围、矿物硬度、建筑名与工艺配方，重新验证单位采矿能力、运输范围和敌方禁区。

## 独立复验

每张图各 24 个新种子。对照只将 outer 设为零，保留基础矿线、工厂与同一套战术。距离是每局观测到的最远活跃新生产设施距核心的欧氏距离，再跨局平均。占领时间中位数只含成功局。

| 地图 | 难度 | 外圈 | 占领 | 占领 tick 中位数 | 平均最远距离 | 平均同时生产峰值 |
|---|---|---|---:|---:|---:|---:|
| 真菌通道 | 毁灭 | 关闭 | 19/24 | 150760 | 38.0 | 19.00 |
| 真菌通道 | 毁灭 | 开启 | 24/24 | 82382 | 64.6 | 38.92 |
| 冰冻森林 | 毁灭 | 关闭 | 12/24 | 92500 | 35.0 | 19.96 |
| 冰冻森林 | 毁灭 | 开启 | 21/24 | 91903 | 128.6 | 35.71 |

真菌通道种子从 4100000 开始，限 220000 tick。冰冻森林从 4200000 开始，限 155000 tick。数据见 [comparison.json](../exports/settle/comparison.json) 与 [逐对记录](../exports/settle/pairs/)。这些关卡与参数经过筛选，不能据此推断任意地图的胜率。

### 占领后继续扩建

真菌通道另用 4600000 起的 12 对种子，双方各从自己的占领时刻起再模拟 40000 tick。双侧都占领，仅 3 对的占领时刻完全相同。对照保留生产和维护，实验组重新扫描解禁区并建设跨区物品桥。每步按间隔累计非堵塞且有钻速的钻头、有效率的加工厂所在位置。至少半数延长时间在生产的点计入持续生产。入库速率按末段约 7200 至 10800 tick 的引擎累计入库差计算，包含原图设施供货。它不等于净库存增长。

| 方案 | 持续生产点均数 | 持续生产最远距离均值 | 铜/秒 | 铅/秒 | 石墨/秒 | 硅/秒 |
|---|---:|---:|---:|---:|---:|---:|
| 维持现状 | 34.0 | 64.6 | 3.97 | 2.96 | 0.95 | 1.36 |
| 占领后扩建 | 47.8 | 195.9 | 4.77 | 3.94 | 1.54 | 1.71 |

见 [等时长实验](../exports/settle/industry/)。最远距离只反映扩张跨度，无法证明全图资源覆盖率或所有矿线都流畅。

### 反例和终端

- 将冰冻森林参数直接用于另外六张波次图，三个难度各四个种子，共 72 局。普通难度下 crateredBattleground 占领 4/4，biomassFacility 占领 3/4。facility32m、taintedWoods、windsweptIslands、ruinousShores 未占领。困难和毁灭均无占领。[逐局记录](../exports/settle/transfer.jsonl.gz)
- crateredBattleground 后置防空曾在训练中通过毁灭难度，独立 24 对复验两组都为 0/24。biomassFacility 困难难度最初关闭外圈为 11/24，开启为 6/24。另一批独立种子关闭为 7/24，开启为 6/24，增加库存、敌距和波次计时门槛为 3/24。延迟扩建没有带来稳定改善，保留为实验选项。
- 终端毁灭难度对照从 5500000 开始，共 12 对，每局至多 90000 tick。基础防御平均存活 42128 tick。当前方案平均存活 44376 tick，全部派出空军，平均每局派出 8.5 架，钛和硅平均累计入库约 208 和 251 件。两组均全部失守，观测到的敌方核心最大伤害为零。两个方案同时改变了工业布局、防线与部队调度，不能把差异归因于某一建筑。当前未实现终端占领或连续战役通关。
- [补充复验](../exports/settle/checks/) 的 crater、bio、terminal 是早期候选的外圈对照。adaptive01 比较三种扩建时机。siegecheck 比较基础方案和自动化空军方案。所有策略、难度和种子都保存在对应的 episodes.jsonl.gz。

## 复盘

```bash
python3 -m flight.evidence exports/settle/pairs --pairs
python3 -m flight.evidence exports/settle/valley01/episodes.jsonl.gz
python3 -m flight.industry runs/recheck-industry
python3 -m flight.study exports/settle/checks/siegecheck runs/recheck-siege
python3 -m flight.transfer runs/recheck-transfer biomassFacility crateredBattleground facility32m taintedWoods windsweptIslands ruinousShores
```

每个训练目录的 manifest.json 保存配置、UTC 开始时间、实际持续秒数、完成代数、摘要、候选和文件摘要值。source.tar.gz 为该轮冻结的 Python 与 Java 源码。复跑历史版本时在空目录解压，复制本仓库 scripts 下的 bootstrap.sh 和 build.sh 至同名子目录，执行 bash scripts/bootstrap.sh，再按 manifest 中的参数启动 flight.evolve。游戏二进制不纳入源码包。历史版本与当前主线可能有差异。终端中 empty01 是初版，coast01 使用 --advanced，siege01 使用 --siege。

## 训练总账

2026-12-26 16:28 至 2026-12-27 08:29（北京时间）并行运行的九组 CPU 搜索共完成 19626 局，训练记录中 error 为零。下表不含独立复验、迁移试验和开发期间的单局探测。局数含探索失败，不能当作部署策略的胜率。每组点击实验名可查看参数和校验值。

| 实验 | 关卡 | 难度 | 局数 | 占领 | 最高波次 |
|---|---|---|---:|---:|---:|
| [valley01](../exports/settle/valley01/manifest.json) | fungalPass | 毁灭 | 1908 | 1656 | 1 |
| [tundra01](../exports/settle/tundra01/manifest.json) | frozenForest | 毁灭 | 1768 | 1302 | 15 |
| [alpine01](../exports/settle/alpine01/manifest.json) | stainedMountains | 毁灭 | 2960 | 0 | 14 |
| [crater01](../exports/settle/crater01/manifest.json) | crateredBattleground | 毁灭 | 2937 | 0 | 20 |
| [crater02](../exports/settle/crater02/manifest.json) | crateredBattleground | 毁灭 | 5556 | 2 | 20 |
| [biomass01](../exports/settle/biomass01/manifest.json) | biomassFacility | 困难 | 1218 | 4 | 20 |
| [empty01](../exports/settle/empty01/manifest.json) | planetaryTerminal | 毁灭 | 2064 | 0 | 10 |
| [coast01](../exports/settle/coast01/manifest.json) | planetaryTerminal | 毁灭 | 984 | 0 | 11 |
| [siege01](../exports/settle/siege01/manifest.json) | planetaryTerminal | 毁灭 | 231 | 0 | 10 |

终端三轮合计 3279 局。coast01 只有 14 局发出部队。siege01 将空军工厂、卸载器和供电点的空间预先保留，满足成本后优先施工，159 局派出部队，单局最多 24 架。该轮新增了敌方核心最低血量观测，所有局记录的伤害均为零。部署版选择了搜索中反复出击的参数，用于复盘进攻失败。最高波次来自另一组防线。现有证据尚不能说明更多轻型飞机能穿过防空网。

[三局验收轨迹](../exports/settle/traces/) 由当前部署参数生成。读取 .jsonl.gz 可逐步检查建造坐标、动作回执、库存、派兵与战果。真菌通道种子 1 于 81094 tick 占领，扩建至 121094 tick。冰冻森林种子 7 于 91284 tick 占领。终端种子 5500000 派出 6 架飞机后失守。三局均为无界面固定步进。另在 Xvfb 中执行桌面版 3600 tick 冒烟测试，覆盖零库存、采矿、施工和日志读写，未做完整桌面战役验收。
