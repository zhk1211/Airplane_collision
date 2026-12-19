# Rivet 7.6d · 机库碰撞

**[下载 8 秒有声主片](https://github.com/zhk1211/Airplane_collision/releases/download/rivet7-v7.6d/Rivet7-impact76.mp4) · 49 MiB　/　[碎玻璃跟拍](https://github.com/zhk1211/Airplane_collision/releases/download/rivet7-v7.6d/Rivet7-follow76.mp4) · 48 MiB　/　[全部下载](https://github.com/zhk1211/Airplane_collision/releases/tag/rivet7-v7.6d)**

[![机鼻穿过玻璃幕墙，立柱局部断裂，碎块落地。点击下载高清主片](impact-preview.webp)](https://github.com/zhk1211/Airplane_collision/releases/download/rivet7-v7.6d/Rivet7-impact76.mp4)

上方是 12 fps 无声预览。成片为 **1920 × 1080、30 fps、双声道**。机体、机库、特效和声音均为项目生成，未使用电影素材或原声。

## 看片顺序

| 想看什么 | 单独下载 | 观察重点 |
| --- | --- | --- |
| 碰撞全过程 | [主片](https://github.com/zhk1211/Airplane_collision/releases/download/rivet7-v7.6d/Rivet7-impact76.mp4) · 49 MiB | 六段同侧剪辑，共用一条仿真时间线。 |
| 空中碎片 | [碎玻璃跟拍](https://github.com/zhk1211/Airplane_collision/releases/download/rivet7-v7.6d/Rivet7-follow76.mp4) · 48 MiB | 注意玻璃在白色机身和深色条纹前产生的暗边。 |
| 钢架局部垮塌 | [连续全景](https://github.com/zhk1211/Airplane_collision/releases/download/rivet7-v7.6d/Rivet7-wide76.mp4) · 34 MiB | 全程不切镜，区分梁端脱开和柱身断裂。 |
| 玻璃为何消失 | [同机位新旧对照](https://github.com/zhk1211/Airplane_collision/releases/download/rivet7-v7.6d/Rivet7-glass-final.mp4) · 59 MiB | 左为 7.5，右为体积修正后的 7.6。 |
| 体积与落地 | [第 26 号窗量测](https://github.com/zhk1211/Airplane_collision/releases/download/rivet7-v7.6d/Rivet7-pane26.mp4) · 41 MiB | 四类状态的体积、质心高度与画面同步。 |
| 折射的影响 | [原材质跟拍](https://github.com/zhk1211/Airplane_collision/releases/download/rivet7-v7.6d/Rivet7-rain76.mp4) · 33 MiB | 对照上面的碎玻璃跟拍，几何已修正，未插入新折射片段。 |
| 更多机位 | [六机位原剪](https://github.com/zhk1211/Airplane_collision/releases/download/rivet7-v7.6d/Rivet7-cascade76.mp4) · 34 MiB | 含屋檐俯视，与对照片的右半边同源。 |
| 端板和柱身 | [带读数慢动作](https://github.com/zhk1211/Airplane_collision/releases/download/rivet7-v7.6d/Rivet7-C05-solid.mp4) · 30 MiB | 基准解 C05 的 300 Hz 采样，非成片插帧。 |
| 观察断口 | [无标注慢动作](https://github.com/zhk1211/Airplane_collision/releases/download/rivet7-v7.6d/Rivet7-slow76.mp4) · 22 MiB | 同一基准窗口，十倍慢放。 |
| 三种连接方式 | [纯钢架三联](https://github.com/zhk1211/Airplane_collision/releases/download/rivet7-v7.6d/Rivet7-connections-ABC.mp4) · 16 MiB | 柱不断、接头脱开时切柱、材料损伤独立断柱。 |

**一次获取全部影片：** 下载 [Rivet7-films.zip](https://github.com/zhk1211/Airplane_collision/releases/download/rivet7-v7.6d/Rivet7-films.zip)（382 MiB），完整解压，双击 `Rivet7/Rivet7-Player.html`。片 01–07 可在同一帧切换；08–09 用独立的高速时钟。网页无需安装依赖；若浏览器限制本地播放，直接打开包内的 `movies/`。

**只看交互实验：** 下载 [Rivet7-Lab.html](https://github.com/zhk1211/Airplane_collision/releases/download/rivet7-v7.6d/Rivet7-Lab.html)（18.5 MiB），保留 .html 后缀并在浏览器本地打开。可查看四条钢架轨迹、单窗投影和同帧材质对照。不需 GPU、Python 或服务器。

## 一格玻璃破碎后去了哪里？

旧版把代表一簇玻璃的仿真载体画成一颗小粒。第 26 号窗在 F140（跟拍片约 1.67 秒）尚未落稳，旧几何却只剩 **3.14 L**。修正版按原区域细分实心碎块，仍为 **83.52 L**。同一机位下，几何投影占画幅的比例从 0.99% 恢复到 12.38%。投影不考虑遮挡和透射，不等于画面亮度。

[![第 26 号窗：跟拍、旧版和新版几何投影](evidence/window26.jpg)](Tempered.md)

- **钢结构**：[离散杆与 XPBD](Methods.md) · [端板、柱身和结构对照](Review.md) · [断面接触](Contact.md) · [高速时间窗](Chronograph.md) · [连接反例](Benchmark.md)
- **玻璃**：[起裂与脱框](Glazing.md) · [碎块体积、堆积与光学](Tempered.md) · [同帧材质对比图](evidence/interface.jpg)
- **数据**：[钢架对照](evidence/comparison.csv) · [全场实体积分](evidence/solid_precision.csv) · [单窗投影](evidence/coverage.csv) · [光学量测](evidence/interface.csv)

本版本使用 C++ 离散杆、XPBD 约束、方向性塑性弯曲、有限扭转和截面损伤，并非 MLS-MPM。玻璃读取飞机与钢架运动，不向主解回写冲量；103,040 个带面积权重的载体最多重建为 609,640 个闭合碎块，并非同等数量的独立刚体。结果用于图形学对比，不是工程安全评估。

## 复核结果

Git 中提供源代码、测量表与轻量预览。**只需 Python 3.9+ 标准库**，在本目录运行：

```sh
python3 -B check_results.py
# 可选：追加你实际下载的一个或多个文件路径，文件名需与 Release 一致
python3 -B check_results.py ~/Downloads/Rivet7-impact76.mp4
```

命令只读，不联网，不渲染。检查 240 帧实体体积与投影、8 组光学对照，并按 [SHA256SUMS.txt](SHA256SUMS.txt) 验证指定下载。全场实体体积峰值偏差约 1.49 mL。

**带缓存的复核**：另下 [Rivet7-source.zip](https://github.com/zhk1211/Airplane_collision/releases/download/rivet7-v7.6d/Rivet7-source.zip)（495 MiB），不要选 GitHub 自动生成的 Source code。它包含冻结的轨迹、玻璃与床层缓存、镜头清单及原制作说明。与影片包解压到不同目录，在源码包内的 `Rivet7/` 执行 `python3 -B offline.py`。该目录中另可运行 `python3 -B check_ops.py`（NumPy、Pillow、imageio-ffmpeg）和 `node check_lab.cjs`（Node 24）。这些完整复核命令依赖已封存数据，不在轻量 Git 检出中运行。

本分支独立于原项目。不要从封存数据启动或恢复共享机任务；复核不需要远程登录。
