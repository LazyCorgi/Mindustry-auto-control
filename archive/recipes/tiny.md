# 练习课程训练配方

这些批次使用 Mindustry v160.8 固定步进练习环境。受控地图与物品源设定适用于课程验收。战役效果单独评估。

| 本机档案 | 批次及评估划分 | 训练入口 |
| --- | --- | --- |
| `../data/tiny/transport/` | 种子 17、23、47，各 1,200 局。训练地图 0–255，验证 1000–1031，测试 2000–2063 | `trainer.learn` |
| `../data/tiny/construction/v1/`、`v2/` | 两个模型格式，分别含种子 17、23、47，各 384 次采样。训练地图 3000–3511，验证 4000–4015，测试 5000–5031 | `trainer.construction` |
| `../data/tiny/dispatch/` | 种子 17，从 6000–6511 抽 64 张训练地图，验证 6600–6615，测试 7000–7063 | `trainer.dispatch` |
| `../data/tiny/squad/` | 种子 17，从 8100–8611 抽 96 张训练地图，验证 8700–8715，测试 9000–9063 | `trainer.tactics` |
| `../data/tiny/production/`、`joint/` | 生产、维修与联合课程的部署测试及开发运行 | `trainer.run`、`trainer.bench` |

单个种子对应模型 `*.json`、验证 `*.validation.jsonl`、测试 `*.test.jsonl`，历史批次另包含终端统计保存的 `*-summary.json`。开发日志与正式留出结论分开放置。模型格式与具体训练参数以各批模型头为准。当前训练程序输出建设 v2，建设 v1 需使用历史版本。

在项目根目录复跑当前版本，写入新的暂存目录。

```bash
bash scripts/build.sh
for seed in 17 23 47; do
  python3 -m trainer.learn --episodes 1200 --seed "$seed" --output "runs/replay-tiny/transport-$seed.json"
  python3 -m trainer.construction --rollouts 384 --seed "$seed" --output "runs/replay-tiny/construction-v2-$seed.json"
done
python3 -m trainer.dispatch --training-maps 64 --seed 17 --output runs/replay-tiny/dispatch-17.json
python3 -m trainer.tactics --training-maps 96 --seed 17 --output runs/replay-tiny/squad-17.json
python3 -m trainer.deploy
```

[课程验收](../../docs/acceptance.md) · [进阶课程与 CPU 部署验收](../../docs/advanced-acceptance.md) · [已发布 CPU 策略包](../../exports/cpu/manifest.json)
