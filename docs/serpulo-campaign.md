# 原版赛普罗战役记录

基于 Mindustry v160.8 自带地图和原生战役存档。控制器读取地图、原料、核心库存、科技状态与敌军，提交实际原版建筑计划。核心机负责移动、手采、运货和近核心迎击。矿机、输送带、压缩机、窑炉、发电机和炮塔按原版规则运行。

## 已验证的推进

| 地图 | 原版目标 | 实测 |
| --- | ---: | --- |
| Ground Zero | 10 波 | 占领，完成从空库存开始的采矿、研究、供弹与教程 |
| Frozen Forest | 15 波 | 占领，完成煤、石墨、火力发电、电网、电池和电弧教程 |
| Cratered Battleground | 20 波 | 占领，科研与物资准备完成后保存原生存档 |
| Ruinous Shores | 30 波 | 已占领并保存原生存档，另一次从相同检查点重跑在第 30 波失守 |
| Windswept Islands | 30 波 | 已从前一关用原版库存和科技发射，低物资留出开局有复跑到达第 30 波，尚无占领记录 |
| Biomass Facility | 20 波 | 通过原版战役分支发射，留出测试最远到达第 18 波 |

图形客户端使用实时仿真，同一战役配置由单个进程持有。独立配置上的无界面实例可用于加速排查，无需干扰桌面窗口。失败记录保留波次、核心血量、敌军位置和被拒绝的作业。

## 训练与实战指标

训练使用原版地形和原生检查点。每个进程复制存档及科技配置，以同一检查点和随机流比较各组策略。搜索铜目标流量、每轮矿线建设规模、电力余量和储备阈值，并按占领、波次进度、铜流量、缺弹、缺电与低库存综合评分。留出关卡和随机流用于验证。

- 以近 40 游戏秒进核心的铜量估计产能，根据近期铜消耗和库存缺口算目标。缺口持续时成批勘探矿位、铺独立通路，偏远矿点可用核心机临时补货。
- 需要实弹的炮塔绑定供弹线路或随建筑排入首批补弹，同波次按库存补充铜、铅或石墨。缺弹率按炮塔数量及空弹持续时间累计。
- 每张电网分别统计发电、负载、储能和实际满足程度。新负载按持续发电容量放行，储能用于应对短时负载变化。修复先检查燃料和连通情况，再接入有剩余发电量的电网或扩建。缺电率按有负载的电网时长计算，实际满足程度低于 85% 计为不足。
- 矿机缓存已满，或工厂的输出缓存装不下下一批产品时，累计堵塞时长。堵塞值按整局游戏时间计算，表示平均同时堵塞的设施数。评分同时奖励实际进核心的铜、铅、石墨、硅、钛和钢化玻璃，并惩罚库存低且铜流量跟不上需求的时间。库存缺口存在时，控制器优先给失去下游的生产设施恢复出料路径。

训练入口接受一个或多个未占领的原生关卡检查点。通过 `--train` 与 `--validate` 指定关卡名及其配置目录。一局记录包含起点存档哈希、随机种子、最终波次、占领结果和服务指标。选出的参数用于无界面及图形入口的 `--defense-model`。

以下命令使用本工作区的原生检查点复跑材料流训练。至少一张留出地图与训练地图不同，Windswept Islands 留出的是单独按原版规则发射的低物资开局。

```bash
python3 -m trainer.campaign_eval \
  --train crateredBattleground=archive/data/serpulo/checkpoints/train/serpulo-validation-a \
  --train ruinousShores=archive/data/serpulo/checkpoints/train/serpulo-heavy-study \
  --train windsweptIslands=archive/data/serpulo/checkpoints/train/serpulo-windswept-study \
  --validate biomassFacility=archive/data/serpulo/checkpoints/holdout/serpulo-biomass-validation \
  --validate windsweptIslands=archive/data/serpulo/checkpoints/holdout/serpulo-windswept-lean \
  --validate ruinousShores=archive/data/serpulo/checkpoints/holdout/serpulo-naval-study \
  --seeds 3 --workers 8 --output runs/campaign-material-flow.json
```

### 材料流实验

主实验共 72 局，另做了 9 局关闭出料修复的留出对照。标准科技进度下，45 局用于选参，36 局用于留出比较。下表每组包含同一批 9 局留出起点。到达目标波次之后仍须存活并触发原版占领事件。

| 策略 | 占领 | 铜入库/秒 | 平均堵塞矿机 | 平均堵塞工厂 | 缺弹时间 | 带载缺电时间 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 无供给反馈 | 0/9 | 2.73 | 6.94 | 0.110 | 10.4% | 69.0% |
| 供给反馈，关闭出料修复 | 0/9 | 4.11 | 4.89 | 0.101 | 2.2% | 3.6% |
| 默认策略，开启出料修复 | 1/9 | 4.18 | 4.83 | 0.057 | 2.3% | 4.2% |
| 训练评分最高，批量扩产 | 0/9 | 4.02 | 5.09 | 0.072 | 1.1% | 4.6% |

默认策略占领了一个 Ruinous Shores 留出起点。Biomass Facility 和低物资 Windswept Islands 在留出测试中均未占领。批量扩产的参数继续用于对照实验，默认策略沿用原参数。逐局回放摘要包含原生起点哈希、种子和占领状态。[逐局记录](../exports/campaign/material-flow-trials.jsonl) · [评分和训练选参](../exports/campaign/material-flow.json)

原有课程和部署包继续使用 `trainer.run` 和 `trainer.deploy`。原版战役回归测试包括原地图识别、锁定关卡、真实手采、研究扣料、矿线交付、炮塔建造后的首批装弹与跨进程还原存档。

## 全科技配置

在原版赛普罗科技树内，`--all-tech` 解锁建筑、单位、物品和液体的科技节点并写入当前配置。科研开销在该模式下跳过。关卡依旧检查原版战役目标及已占领的发射来源，设施和部队仍由实际物资和原版设施建造。对照训练数据来自标准科技进度；全科技复跑单独记录。

两个独立复跑配置分别新增 164 项科技，包含火炮 Salvo、蓝瑟 Lancer、旋风 Cyclone 和匕首 Dagger。全科技风吹群岛复跑于第 27 波失守，生物质合成设施复跑于第 16 波失守。全科技生物质合成设施的桌面启动也已验证。

```bash
mkdir -p runtime
cp -a archive/data/serpulo/checkpoints/train/serpulo-windswept-study runtime/windswept-tech-review
cp -a archive/data/serpulo/checkpoints/holdout/serpulo-biomass-validation runtime/biomass-tech-review
python3 -m trainer.campaign --all-tech --profile runtime/windswept-tech-review --sector windsweptIslands
python3 -m trainer.campaign_view --all-tech --profile runtime/biomass-tech-review \
  --origin ruinousShores --sector biomassFacility
```
