# Airplane Collision

高等计算机图形学 2026 课程项目，选择 **Topic 3 · Physical Simulation**。

## 项目范围

制作一支 6–8 秒、24 fps 的单镜头动画。镜头设在虚构的夜间机库外，依次交代飞机和场地、局部道具接触、道具落定。采用固定机位，先用灰模确认空间与节奏，再逐轮提升灯光、材质和画面细节。

| 基础模块 | 计划实现 |
| --- | --- |
| 自研刚体模拟 | 在简化几何测试场中实现时间推进、重力、接触检测和响应。用落地、双向碰撞与多物体场景验证结果。 |
| 模拟数据与渲染 | 导出帧号、物体 ID、位置和姿态。Blender 绑定道具模型并渲染。 |
| 镜头与成片 | 交付完整视频、可现场运行的模拟示例、场景配置和复现说明。 |

## 第 1.1 步 · 项目范围与分镜

当前灰模包含一架原创简模飞机、机库立面、地面、可动道具和一台固定相机。下列三张图取自同一个 Blender 文件，飞机与道具的姿态使用分镜占位关键帧。自研求解器及缓存导入将在后续阶段接入。

### 开场 · 第 1 帧

画面重点在左侧的飞机轮廓与右侧的机库。地面线条给出可读的空间关系，右侧近处能看到立着的道具组。

![开场灰模，飞机在画面左侧，机库和道具在右侧](docs/storyboard/01-opening.png)

### 接触 · 第 73 帧

画面重点移到画面中间偏右的道具组。机头与前景道具在同一视野内，倾斜的道具标明变化发生的位置。

![接触灰模，飞机与向前景倾斜的道具同框](docs/storyboard/02-contact.png)

### 落定 · 第 169 帧

画面重点在右侧前景。几个道具摊开在地面，观众可以在相同机位比较它们接触前后的状态。

![落定灰模，右侧前景看得到散开的道具](docs/storyboard/03-settling.png)

## 打开或重建

用 Blender 4.5 打开 [`blender/graybox.blend`](blender/graybox.blend)。时间线的 `Opening`、`Contact` 和 `Settling` 标记对应上述三个分镜。

在仓库根目录运行以下命令，可以重建 `.blend` 与三张分镜图。

```sh
blender --background --python-exit-code 1 --python blender/build_graybox.py
```

命令参数可查阅 [Blender 命令行文档](https://docs.blender.org/manual/en/4.5/advanced/command_line/arguments.html)。
