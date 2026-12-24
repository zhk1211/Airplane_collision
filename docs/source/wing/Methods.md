# Rivet 11 / 技术附录

这是一份**阅读和复算用的附录**，不含 MP4。放映用同名版本的独立成片包。这里可以不装 Blender、不用显卡，直接核对讲稿里的数字。

## 两分钟复核

进入解压后的目录，用 Python 3.9 或以上版本运行：

    python3 -B inspect_study.py --numbers-only

Windows 也可以运行 `py -3 -B inspect_study.py --numbers-only`。只读本目录内的 CSV 和 JSON，不安装依赖、不联网、不写文件。如果把脚本和成片包的文件放在同一新目录，去掉选项还能核对五个 MP4 的 SHA-256。不要改动旧作业包。

脚本从 Study.csv 重新计算起火后九帧间隔的重心升幅、后 25 帧的上下错位、近面发光与暗带判据、F290–329 的发光波动，并核对 Wing-motion.csv、Frame-source.csv 和 Checks.json。它校验导出数据上的算术和时序，不能从摘要复原原始三维场。要核对整个附录，使用解压目录内的 SHA256SUMS。

## 建议阅读顺序

| 文件 | 入口 | 要点 |
|---|---|---|
| Oral.txt、Experiments.md | 先看镜头和对照 | 演示顺序、指标定义、实验控制和局限 |
| wing.py | ticks、physical、age、surface | 放映和物理时间、机翼两个局部点、相机 |
| wing.cu | predict → advect → curl / vort → divergence → pressure → project | 世界网格上的输运、移动边界和近似投影；翼根走 seam，主火走 pilot |
| wing.cu | detail_back、details、pack | 两层交错刷新的随流纹理，体元外观压缩 |
| flow.py | main、imprint | 四个子步，传输给主机后在两个错开的小块分区内做重分配 |
| volume.py | scatter、grids、Jet.update、flecks | 体积材料、低阶补光、表面反射、火星；沿用原片运动 |
| field_summary.py | summarize | 从稀疏体元直接算重心、宽高、暗带和四分位中心 |
| floor_summary.py | profile | 比较靠地面 1.5 m 内消光分布随时间的变化 |
| grade.py、boom.py | lutfile、voice、mix | 固定三维调色表、按发光积分驱动的立体声合成 |

四份核心源文件 wing.py、wing.cu、flow.py 和 volume.py 和选中任务逐字节一致。field_summary.py 只截取实际测量函数，不带远程读取逻辑。完整集成还需要已封存的结构运动缓存、工程内的场景生成器与依赖、合成底声、GPU 运行库和受控作业环境；这些不在附录里。除 inspect_study.py 外，其余是实际集成代码的选摘，不是独立的渲染入口。不要直接运行 flow.py 或尝试重放旧任务。

参考视频只用来观察节奏。附录不含电影素材、用户路径、登录凭据、部署命令、原始缓存或第三方二进制库。
