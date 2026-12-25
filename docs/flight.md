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
