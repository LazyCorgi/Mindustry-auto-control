# 赛普罗原生进攻训练

2026-12-25 开始。沿用 v160.8 校验、无界面引擎、固定步进、原生施工和战役补丁。新入口只依赖 Python 标准库和 game_bridge，不加载 trainer 或历史权重。旧实现保留在 Git 供复核。

## 条件和判据

独立临时存档直接加载指定关卡，跳过解锁关卡和从前一关支付发射费用。使用全科技、核心核子和预置货物。13 种物品各 6000 件，精炼方案另带 6500 沙，清单在 flight/mission.py。赛普罗单项上限为核子容量 13000 的一半。产线、原料消耗、搬运、战斗、损毁、敌军脚本和占领由游戏运行。仅 exercise 入口设置 RTS 与难度，其余采用游戏初始规则。普通、困难、毁灭三档应分别读到敌军生命和造兵倍率 (1,1)、(1.25,1.5)、(1.5,2)。训练简报省略敌方非核心建筑，完整开局观测仍有建筑清单。

只有 SectorCaptureEvent 计胜。直接开图成绩不代表连续战役通关。时间上限、部队耗尽和失守都算未通过。种子用于配对，引擎异步计算可能使相同种子出现不同结果。硅入库计数可能包含反复搬运，不能作为净产量。核心伤害为各目标最低血量相对初值的损失比例之和，摧毁建筑计数含连锁损毁。

## 实验 01

原版 planetaryTerminal，按离己方核心距离分别选择两个敌方核心。两条二级空军线生产 24 架 Horizon。每代用相同种子比较直飞、保留路线和新路线。新路线由极坐标采样、插入、删除和高斯扰动产生。评分优先占领、摧毁核心、核心伤害，随后考虑各机最近距离的均值和三分位数、建筑损失。到达距离由每 120 tick 采样及死亡坐标估算。单次出击结束就停止，不能完成多核心连续攻略。保留最后 10% 时间冻结路线，对照直飞。12 月 25 日 23:13:30 启动，计划 16 小时。首批八次手工试飞见 exports/flight/pilot.jsonl。

## 实验 02

四张进攻图共享一套建设和作战控制器。按核心偏移生成四个旋转布局，检查地形、占地和已有建筑，选择需拆除己方建筑最少的合法方向。核心机经原生拆建队列部署防空炮塔、发电机、仓库、硅坩埚、超速穹顶和三级产线。微型处理器运行可读的游戏逻辑程序为 Zenith 装货，释放后由 RTS 控制。按目标距离自动转攻下一个核心。硅由携带的沙、煤和硫化物加工，仍依赖有限发射库存。

每图搜索出击规模、额外气旋数量和航线侧向偏移。偏移按起终点距离归一化，四个候选共享每代的种子。32 轮轮换普通、困难、毁灭、毁灭。每图两个保留候选和基准各用 6 个种子验证，按平均得分冻结，每图另用 12 个毁灭种子与基准成对测试。测试分布只留出种子。每局最多 48000 tick。未能适配的地图应记录错误，不能当作胜局或静默剔除。

## 复现

```bash
bash scripts/bootstrap.sh
python3 -m flight.assault fungalPass --seed 2 --size 14
bash scripts/freeze-flight.sh trial
(cd runs/trial/code && python3 -m flight.search ../data --hours 16 --workers 8)
bash scripts/freeze-flight.sh trial2
(cd runs/trial2/code && python3 -m flight.curriculum ../data --rounds 32 --repeats 6)
python3 -m flight.report runs/trial2/data
```

使用空目录冻结代码。中断后在原 code 目录重跑同一命令。每代 JSON 文件原子替换。01 从 state.json 恢复并沿用原截止时间，02 读取已完成的代，重算父代。保留运行目录中的 sha256sum 用于核验。两组原始数据在 runs/flight01/data 和 runs/assault01/data。训练期间的 leaders 或 parents 只用于诊断。

## 12 月 26 日阶段结果

实验 02 用提交 63cb97e 对应的控制器完成 512 局训练、72 局验证、96 局测试。每个测试种子 930000–930011 都对照同一精炼基线（14 架直飞，无额外炮塔）。下表中每格为 12 局中的占领数。每个模型只在对应地图部署。

| 地图 | 基准 | 选定 | 出击阈值 | 额外气旋 | 侧向偏移 |
|---|---:|---:|---:|---:|---:|
| extractionOutpost | 0 | 9 | 12 | 1 | 0.1 |
| perilousHarbor | 0 | 6 | 12 | 3 | -0.7 |
| overgrowth | 3 | 9 | 22 | 1 | 0.6 |
| fungalPass | 12 | 12 | 5 | 0 | 0.3 |
| 合计 | 15 | 36 | | | |

[参数](../exports/flight/assault01/policy.json) · [汇总](../exports/flight/assault01/report.json) · [全部代与对局](../exports/flight/assault01.jsonl)。在 Overgrowth，旧版选择第二座气旋的位置会堵住重构厂，已在后续版本修复。种子 1、12 架、3 座气旋的定点测试中，24500 tick 内出击数由 0 变为 12。此修复未回填到上表。

```bash
python3 -m flight.replay --sector extractionOutpost --seed 950000
python3 -m flight.replay --verify runs/recheck --seed 950000 --repeats 12
python3 -m flight.report runs/recheck
```

[终端路线迁移试验](../exports/flight/transfer01.jsonl) 用 16 和 22 两种出击阈值，比较直飞、实验 01 第 47 代南线、早期有建筑摧毁记录的北线及远西侧迂回。普通和毁灭各一个种子，单局上限 62000 tick。16 局均未伤到核心。毁灭 22 架时，南线摧毁 77 座建筑，直飞 0 座，北线最近约 25 格。路线只用于初始化后续搜索。

实验 03 在终端增加紧贴坩埚的沙矿爆破钻头，将钛装载量从 6000 提高到 6500，低产时派出剩余部队。每代六个候选，单局最多 72000 tick。南北两线初始化，变异航点、出击阈值和防御数量。只有靠近的第一座核心有专门路线，第二座暂用直接进攻。最后 15% 时间固定参数，在毁灭难度按新种子与同等物资、相同经济设施、22 架直飞的策略配对。运行命令为 `python3 -m flight.terminal runs/new-terminal --workers 6 --hours 13.5`。

## 复验与后续试验

修复重构厂出口后，使用 950000–950011 复验实验 02 两种策略，参数保持冻结。按上表顺序，基准为 0、0、8、12，选定策略为 10、1、7、12，合计 20/48 对 30/48。Perilous Harbor 的改善幅度显著缩小，Overgrowth 的胜率优势没有复现。新种子和实现变更同时存在，不能单独归因为其中某一个因素。[明细](../exports/flight/replay01.jsonl) · [汇总](../exports/flight/assault01/replay.json)

终端远程矿区使用相对起降点的固定偏移，依赖当前关卡矿脉和地形。两部质量驱动器和相织传送带输送钛，核心附近补充煤、沙和电力。普通难度可以派出超过 120 架 Zenith，毁灭难度两局分别派出 65、71 架后失守。四级试验加入 8 台冷冻液混合器和配套抽水机，核心机按库存往返补料。在毁灭难度两局分别派出 4 架 Antumbra，均未伤到敌方核心。这里每档每种出击阈值只有一个种子，不能据此选择部署策略。[采矿试跑](../exports/flight/outpost-pilot.jsonl) · [四级空军试跑](../exports/flight/antumbra-pilot.jsonl)

实验 04 只对三张未稳定通关的地图学习目标顺序、逐目标出击规模、绕行偏移和全局炮塔数。原有部队可转攻下一座核心，刚生产的单位在基地等到够数再出发。每轮每图四个候选共享两个种子，32 轮后以 10 个独立验证种子选参，再用 20 个新种子与实验 02 的部署版本配对。只用毁灭难度。Fungal Pass 沿用原参数，不计入这组对照。

## 分图选择与独立复验

实验 04 共 768 局训练、90 局验证、120 局配对测试，运行错误 0。下面的“旧参数”是实验 02 的选定策略。只有 Extraction Outpost 换用实验 04 的分目标控制器。其余关卡保留实验 02 的参数。固定选择后，在独立的 8800000–8800031 种子上与 14 架直飞基准复验。两个实验的对照不同。

| 地图 | 实验 04 旧参数 | 实验 04 新参数 | 复验直飞 | 复验组合 |
|---|---:|---:|---:|---:|
| extractionOutpost | 14/20 | 19/20 | 0/32 | 30/32 |
| perilousHarbor | 14/20 | 8/20 | 0/32 | 4/32 |
| overgrowth | 18/20 | 13/20 | 10/32 | 22/32 |
| fungalPass | 未参与 | 未参与 | 32/32 | 32/32 |
| 合计 | 46/60 | 40/60 | 42/128 | 88/128 |

[实验 04 逐代记录](../exports/flight/sequence01.jsonl) · [组合策略](../exports/flight/candidate.json) · [复验明细](../exports/flight/verification01/episodes.jsonl.gz)。复核压缩归档用 `python3 -m flight.report exports/flight/verification01/episodes.jsonl.gz`。同一批复验中组合独胜 49 局，基准独胜 3 局。上述比例不外推至其他关卡。

## 终端与迁移试验入口

```bash
python3 -m flight.assault planetaryTerminal --mine --guns 3 --size 23 --seed 112
python3 -m flight.upgrade --threshold 5 --seed 115
python3 -m flight.terminal runs/trial-combined --combined --workers 4 --hours 8.5
python3 -m flight.assault infestedCanyons --portable --reserve 6 --size 10 --seed 234
python3 -m flight.benchmark runs/trial-portable --seed 9200000 --repeats 12
```

混合机群训练允许关闭护航。搜索项是首批路线、后续路线、出击规模、护航开关和初始气旋数。初始机群可以混编 Flare、Horizon 和 Zenith。候选与直飞对照都建远程矿区，单局 93000 tick。首批试跑发现低硅阈值会让刚出厂的单机连续出击，正式矿区版改为等待编队或产量停滞。因此上面第一条命令复跑的是修订版。

海岸工厂试验使用固定布局在四个方向和半径 17 格内搜索空地。主机群从独立供电的产线出厂，核心机依据库存送原料。核心旁另选最多两座可把硅直接送进核心的坩埚。产线启动后才建设六座额外气旋。统一用 10 架阈值、直接航线，六图均不单独调参。Infested Canyons 和 Naval Fortress 未参与四图搜索，开发时用这两张图检查过地形并试跑过，不能算盲测。

## 加固与跨地图复验

单独对 Perilous Harbor 训练 40 轮。每轮 4 个候选各跑两局，再通过 10 个种子验证。把额外炮塔放到主产线开工后建设，重新学习分目标顺序、阈值和路线。最终方案先打最远核心，再打最近核心，最后攻击中间距离的核心，出击阈值依次为 15、12、16，追加 5 座气旋。20 个配对测试种子中，实验 02 参数占领 2 局，修订版占领 12 局。多个变量同时变化，不能把收益单独归因于炮塔数。[加固试验归档](../exports/flight/fortify01/report.json)

| 固定海岸工厂方案 | 毁灭难度占领 | 至少伤到一座核心 |
|---|---:|---:|
| Infested Canyons | 12/12 | 12/12 |
| Fungal Pass | 12/12 | 12/12 |
| Extraction Outpost | 7/12 | 12/12 |
| Overgrowth | 6/12 | 12/12 |
| Perilous Harbor | 2/12 | 12/12 |
| Naval Fortress | 0/12 | 0/12 |

[统一配置跨图复验](../exports/flight/portable01/report.json)共 72 局，运行错误 0。部署时只给 Infested Canyons 加用这一方案。示例[逐步日志](../exports/flight/infested-18000000.jsonl.gz)从独立开局执行到第 36645 tick 的占领事件。日志按 launch、step、dispatch、result 记录。step 的 actions 和 results 按顺序对应，tick 是执行后时刻。dispatch 是下一步准备下达的编队命令，实际提交还需核对后续 step。
