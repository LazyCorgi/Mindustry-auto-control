# 实验归档

仓库主入口保留[游戏桥接脚手架](../game_bridge/README.md)。`archive/legacy/trainer/` 保存旧版策略和训练程序，`exports/` 保存小型部署包及经过验收的结果，`archive/` 保存历史批次索引与复跑配方。

本机原始资料从 `runs/` 和 `runtime/` 分批移到 `archive/data/`。迁移逐项校验了内容，收录 155 个顶层条目，涵盖 1,127 个文件或符号链接。游戏存档、完整逐局数据、冻结 JAR 和桌面会话仅保存在本机，Git 跟踪配方、目录索引、验收文档和小型导出。原始文件中的历史路径和失败记录均保留。

| 本机数据路径 | 档案与标注 |
| --- | --- |
| `data/tiny/{transport,construction,production,dispatch,squad,joint}/` | 练习课程的模型、验证集、测试集、对照及开发日志 |
| `data/serpulo/evaluations/` | Ruinous Shores 防守、供给反馈、材料流三类短批次，结果与逐局记录成组保存 |
| `data/serpulo/checkpoints/{train,holdout,progress,experimental}/` | 原版起点、独立留出、战役进度与试验存档，保存完整配置目录 |
| `data/serpulo/replays/{development,progression,later-sectors}/` | 调试、关卡推进、后续关卡及全科技复跑记录，含失败 |
| `data/serpulo/overnight/` | 14 小时正式批次、单独演练、冻结环境、输入、日志、结果与复验 |
| `data/desktop/2026-12-13/` | 图形验收窗口、存档、桌面运行日志和截图 |
| `data/bridge/diagnostics/` | 初期桥接探针和旧构建产物 |

[目录索引](catalog.tsv)提供原路径、现路径、归档时的文件数、字节数与 SHA-256。文件直接记录其哈希。目录取相对路径排序，对每个普通文件内容或符号链接目标计算哈希，再对逐行的 `类型\t相对路径\t哈希\n` 计算 SHA-256，类型为 `file` 或 `link`，空目录不参与。保留的旧入口在 `legacy_link` 列标为 `yes`，包括通宵批次和常用战役起点。只读检查可沿链接访问。重新训练或改变存档时，使用新的输出目录或先将配置复制到 `runtime/`。

新实验先写到 `runs/`，可变游戏会话写到 `runtime/`。归档时带上启动参数、版本、起点、随机种子、模型、逐局记录和结论，可与对应目录中的里程碑说明交叉查询。

- [练习课程复跑配方](recipes/tiny.md)
- [赛普罗批次及复跑配方](recipes/serpulo.md)
- [训练成果与验收记录](../docs/advanced-acceptance.md)
