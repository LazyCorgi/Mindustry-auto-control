# 原版赛普罗训练与复验配方

所有短批次与通宵任务使用原版波次和持久存档。训练方案依赖对应版本的代码和检查点。当前入口用于复跑同一设定。

| 批次 | 本机档案 | 用途与状态 |
| --- | --- | --- |
| Ruinous Shores 防守参数 | `../data/serpulo/evaluations/ruinous-defense/` | 早期单地形实验，模型及原始记录可供对照 |
| 供给反馈、燃料与电网 | `../data/serpulo/evaluations/service-feedback/` | 多地图开发批次，包含 eval、final、fuel、sustain、expanded、grid 等历史阶段 |
| 材料流堵塞与入库奖励 | `../data/serpulo/evaluations/material-flow/` | 72 局主实验、9 局关闭出料修复对照。[正式结果](../../exports/campaign/material-flow.json) |
| 14 小时参数搜索 | `../data/serpulo/overnight/serpulo-overnight-20261213/` | 16,267 局，另有 48 局新种子复验。候选仅供显式实验 |
| 通宵调度短程演练 | `../data/serpulo/overnight/smoke/` | 验证阶段切换与收尾，结果用于调度器检查 |

材料流批次的当前版本复跑命令见[战役记录](../../docs/serpulo-campaign.md#训练与实战指标)。较早开发批次的部分终端参数未完整记录，以模型和日志中留存字段为准。

供给反馈目录内的子批次可按文件名前缀查找。各批有独立的策略与留出组合。

| `campaign-service-*` 后缀 | 调参局数 | 留出局数 |
| --- | ---: | ---: |
| `eval` | 32 | 24 |
| `final` | 32 | 24 |
| `fuel` | 24 | 18 |
| `sustain` | 24 | 12 |
| `expanded` | 36 | 12 |
| `grid` | 36 | 18 |

材料流主批次含 45 局调参及 27 局留出，独立对照补充 9 局留出。早期 Ruinous Shores 记录含 32 局，无调参与留出标签。`service-craters-debug.jsonl` 是 22 条过程快照，用于现场排查。

## 通宵批次

正式目录中的 `plan.json` 固化七个起点的哈希、地图规模、起始库存、350,000 tick 单局上限、12 个并行仿真和阶段预算。训练组包括 Cratered Battleground、两份 Ruinous Shores 与 Windswept Islands。留出组包括 Biomass Facility、低物资 Windswept Islands 和另一份 Ruinous Shores。

同批归档保留 `code/` 和 `inputs/`，`search-policies.json`、`refine-policies.json`、`holdout-policies.json` 分别记录阶段参数，`episodes.jsonl` 保存所有已完成对局，`result.json` 保存配对汇总。原始调度用的 JDK 路径指向本机 `.cache/jdk`，跨机器可设置 `JDK_HOME`。

新批次使用[通宵方案中的准备与启动命令](../../docs/campaign-overnight.md#运行与产物)，指定一个新的输出目录。历史通宵阶段的数据、配置和代码整包保留。

## 验收与单局复跑

新种子复验使用 900000–900003、两种科技设定和全部三份留出起点，比较 `feedback` 与 `search-042`，共 48 局。两种策略各占领 5/24，候选未通过默认部署验收。[验收记录](../../docs/campaign-overnight.md#2026-年-12-月-14-日验收) · [复验逐局记录](../../exports/campaign/overnight-20261213-replays.jsonl)

单局操作前复制检查点。下面复跑标准科技 Ruinous Shores 的候选参数。引擎的同种子运行可能出现不同的占领结果。

```bash
mkdir -p runtime
cp -a archive/data/serpulo/checkpoints/holdout/serpulo-naval-study runtime/ruinous-candidate-review
python3 -m trainer.campaign --profile runtime/ruinous-candidate-review --sector ruinousShores \
  --seed 700003 --ticks 350000 --defense-model exports/campaign/overnight-20261213-search-042.json
```
