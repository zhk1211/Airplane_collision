# Rivet 7｜入口

- 先读 README.md。Git 工作树中执行 `python3 -B check_results.py --help`，不带参数即可离线验证结果；可带一个或多个 Release 原名文件做 SHA256 校验。看片顺序和数据含义见 Tempered.md、Chronograph.md、Methods.md。离线实验室为 Rivet7-Lab.html。
- 以下制作命令不在轻量 Git 检出中直接运行。解压 Release 的 Rivet7-source.zip 后，在包内离线自检：`python3 -B check_ops.py`。解压的源码包另有 `python3 -B offline.py`，可加 `--movies 视频目录`。默认不联网，不执行三维渲染。
- 玻璃：`python3 -B check_solid.py --help`、`python3 -B check_floor.py --help`、`python3 -B pane_volume.py --help`、`python3 -B where.py --help`。26 号窗图表按 Tempered.md：`coverage.py` 计算投影并集，`lab.py` 嵌入交互页，`window_card.py` 取成片制作对照。原始轨迹和封存镜头只读。复算在副本上进行。
- 光学：`python3 -B interface_study.py` 从已收取的三联试片量测；`python3 -B lab.py` 重新封装 #optics，`python3 -B check_loupe.py` 检查双宽度页面。剪辑 `python3 -B conform.py --help`；影片包 `python3 -B screening.py --verify`，源码包 `python3 -B bundle.py --verify`。均不提交渲染。
- 镜头：`python3 -B pane_shots.py --help`，`python3 -B check_geometry.py --help`。调度：`./dispatch.py --help`（Windows）或 `./autodl.py --help`（独立 Linux 项目）。机器隔离，先查状态，不重放已经完成或结果未知的写入。
- 遵循上级 AGENTS、用户授权和本机共享机指南；后者不在源码包。未获授权不要连接或启动。不得占用桌面或写到项目外。禁止本地重型任务或分拆规避 20 分钟限制。
