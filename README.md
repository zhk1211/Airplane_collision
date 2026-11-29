# Airplane Collision

高等计算机图形学 2026 课程项目，选择 **Topic 3 · Physical Simulation**。

## 快速打开

使用 Blender 4.5 打开场景文件。灰模场景打开后可播放时间线，灯光样张文件打开时停在第 73 帧，可按 `F12` 渲染。

| 文件 | 内容 |
| --- | --- |
| [项目实施与验收计划](docs/project-plan.pdf) | 共用排期、各阶段操作和通过标准 |
| [灰模 Blender 场景](blender/graybox.blend) · [7 秒灰模视频](docs/preview/graybox.mp4) | 24 fps、169 帧，核对开场、接触与落定的节奏 |
| [灯光样张场景](blender/light_study.blend) · [样张 PNG](docs/lookdev/light-study.png) | 贴地机位、暖色体积光、湿地倒影，可独立打开编辑 |

**当前进度**　自研刚体已接入机库镜头。可生成整块板件散落的基础版，也可生成带 40 块不规则碎片、暖光和湿地倒影的夜景版。

![低机位灯光样张，暖光照亮机身与湿地面](docs/lookdev/light-study.png)

## 运行机库刚体镜头

在仓库根目录执行。需要 Python 3.9 或更新版本，以及 Blender 4.5。Blender 若在其他位置，可设置 `BLENDER_BIN`。

```sh
./scripts/run_hangar_shot.sh
```

| 产物 | 位置 |
| --- | --- |
| 可播放预览 | [机库刚体镜头 MP4](docs/preview/hangar_rigid_shot.mp4)，145 帧，24 fps |
| 可编辑动画 | `cache/hangar_rigid_shot.blend` |
| 模拟运动缓存 | `cache/hangar_rigid_shot.json` |

[机库场景配置](scenes/hangar_rigid_shot.json)使用原创道具代理。飞机模型的平移取自载体刚体，机库门口的三块装饰板从模拟缓存读取位置和旋转。静态机库使用舞台挡面，装饰网格另有贴地和背板间隙处理。当前镜头用于验证碰撞、减速和散落，成片的动态火光和烟雾仍是后续渲染工作。

## 运行破碎夜景

```sh
./scripts/run_hangar_shot.sh --fracture
```

三个装饰板按各自的首次受力运动时刻释放。自写的二维 Voronoi 切分为板件生成 40 个有厚度的碎片。碎片继承板件的运动，并交给刚体求解器处理再次碰撞、翻滚和落地。Blender 在同一帧切换完整板件和碎片。夜景用接触事件触发暖色闪光，地面材质提供湿地反射。

| 产物 | 位置 |
| --- | --- |
| 夜景破碎预览 | [机库破碎 MP4](docs/preview/hangar_fracture.mp4) |
| 可编辑的动画 | `cache/hangar_fracture.blend` |
| 碎片几何和运动缓存 | `cache/hangar_fracture.json` |

`--fracture` 保留了普通刚体镜头的运行方式，便于比较板件的完整运动与局部破碎。影片后续的动态火焰和烟雾可以使用同一接触帧对齐。

## 运行自研刚体演示

在仓库根目录运行。求解器只需要 Python 3.9 或更新版本的标准库，导入和渲染使用 Blender 4.5。

```sh
python3 -m sim.run scenes/rigid_body_demo.json
blender --background --python-exit-code 1 --python blender/import_rigid_cache.py -- \
  cache/rigid_body_demo.json --preview cache/rigid_body_demo.mp4
```

第一条命令生成 `cache/rigid_body_demo.json`。第二条生成 `cache/rigid_body_demo.blend` 和 MP4。打开 `.blend` 播放时间线，可以观察左侧球体带动其他球体、上方球体落地回弹、表面条纹随摩擦转动。只需要 Blender 文件时省略 `--preview`。

### 模型和验收

- [示例场景](scenes/rigid_body_demo.json) 设置质量、半径、位置、速度、恢复系数、摩擦和步长。默认按 120 Hz 求解并按 24 fps 输出。缓存帧 0 对应 Blender 第 1 帧，旋转使用 `w, x, y, z` 四元数。
- [求解器](sim/rigid_body.py) 采用固定步长、迭代冲量和位置修正。支持实心球对球及球对静态平面，水平地面是其特例。法向冲量决定碰撞响应，切向摩擦冲量改变线速度和角速度。
- 当前用离散接触检测。若可动物体在一个子步内发生明显穿透，检查速度与半径的量级并提高 `substeps`。复杂碰撞几何留到后续阶段。
- 执行 `python3 -m unittest discover -s tests -v` 验证自由落体、双向碰撞与守恒、落地稳定性、摩擦转动、重叠修正和缓存复现。

## 项目范围

制作一支 6–8 秒、24 fps 的单镜头动画。镜头设在虚构的夜间机库外，依次交代飞机和场地、局部道具接触、道具落定。采用固定机位，先用灰模确认空间与节奏，再逐轮提升灯光、材质和画面细节。

| 基础模块 | 计划实现 |
| --- | --- |
| 自研刚体模拟 | 在简化几何测试场中实现时间推进、重力、接触检测和响应。用落地、双向碰撞与多物体场景验证结果。 |
| 模拟数据与渲染 | 导出帧号、物体 ID、位置和姿态。Blender 绑定道具模型并渲染。 |
| 镜头与成片 | 交付完整视频、可现场运行的模拟示例、场景配置和复现说明。 |

## 第 1.1 步 · 项目范围与分镜

当前灰模包含一架原创简模飞机、机库立面、地面、可动道具和一台固定相机。下列三张图取自同一个 Blender 文件，飞机与道具的姿态使用分镜占位关键帧。

### 开场 · 第 1 帧

画面重点在左侧的飞机轮廓与右侧的机库。地面线条给出可读的空间关系，右侧近处能看到立着的道具组。

![开场灰模，飞机在画面左侧，机库和道具在右侧](docs/storyboard/01-opening.png)

### 接触 · 第 73 帧

画面重点移到画面中间偏右的道具组。机头与前景道具在同一视野内，倾斜的道具标明变化发生的位置。

![接触灰模，飞机与向前景倾斜的道具同框](docs/storyboard/02-contact.png)

### 落定 · 第 169 帧

画面重点在右侧前景。几个道具摊开在地面，观众可以在相同机位比较它们接触前后的状态。

![落定灰模，右侧前景看得到散开的道具](docs/storyboard/03-settling.png)

## 重新生成

在仓库根目录执行下面的命令。三条命令依次重建灰模场景与分镜、全段预览和独立灯光样张。

```sh
blender --background --python-exit-code 1 --python blender/build_graybox.py
blender --background blender/graybox.blend --python-exit-code 1 --python blender/render_graybox_preview.py
blender --background blender/graybox.blend --python-exit-code 1 --python blender/build_light_study.py
```

预览和灯光输出路径见上表。时间线的 `Opening`、`Contact` 和 `Settling` 标记对应三张灰模分镜。命令参数可查阅 [Blender 命令行文档](https://docs.blender.org/manual/en/4.5/advanced/command_line/arguments.html)。
