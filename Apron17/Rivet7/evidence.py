"""Write the checked experiment log, class-review tables and local teaching data."""

import csv, math, json, os, base64, zlib
from pathlib import Path
import numpy as np
from experiments import TEST
from inspect_track import read
from kit import sha, load, atomic

os.chdir(Path(__file__).resolve().parent)
NAMES = {
    "hero": "选中组",
    "intact": "禁用柱身断裂及其软化",
    "notwist": "锁住独立扭转",
    "isotropic": "两轴都取强轴参数",
    "nocontact": "取消构件间接触",
    "nobearing": "不加接头轴向转阻",
    "noreturn": "不回传弯曲的轴向力矩",
    "slippery": "钢杆自接触无摩擦",
    "slow": "每秒 1200 子步",
    "double": "每步 56 轮",
    "coarse": "约 60 cm 一段",
}


def name(k):
    return "out/trials/" + k


def rows(k):
    with open(name(k) + ".csv", encoding="utf8") as f:
        return list(csv.DictReader(f))


def time_s(frame):
    return min((frame - 90) / 30.0, 0.2) + max(0.0, frame - 96) / 75.0


def table(k):
    d, m = read(name(k))
    values = load(name(k) + ".complete")
    assert sha(name(k) + ".bin") == values["sha"][".bin"]
    n = values["settings"]["div"]
    nr = round(n * 6.8 / 3)
    a = d["a"]
    opens = d["joins"][:, :80].reshape(-1, 40, 2).sum(axis=2)
    pos = a[:, : 54 * n, :3].reshape(-1, 9, 6 * n, 3)
    drift = np.linalg.norm(pos - pos[0], axis=3)
    shape = np.linalg.norm((pos[:, :, 1:, :] - pos[:, :, :-1, :]), axis=3)
    records = []
    for j in range(len(d)):
        records.append(
            dict(
                frame=j + 90,
                screen_s=round(j / 30.0, 6),
                physics_s=round(time_s(j + 90), 6),
                nose_m=round(d["y"][j], 7),
                speed_ms=round(d["v"][j], 7),
                impulse_Ns=round(d["J"][j], 4),
                failed_clips=int(opens[j].sum()),
                hanging=int((opens[j] == 1).sum()),
                free_beams=int((opens[j] == 2).sum()),
                released_bases=int(d["joins"][j, 87:].sum()),
                cuts=int(a[j, :, 10].sum()),
                roof_front_m=round(float(a[j, 94 * n + 3 * nr, 2]), 4),
                max_column_displacement_m=round(float(drift[j].max()), 5),
                max_spin_rad_s=round(float(abs(a[j, :, 11]).max()), 4),
            )
        )
    return values, records


def savecsv(file, records):
    with Path(file).open("w", encoding="utf8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=records[0].keys())
        writer.writeheader()
        writer.writerows(records)


def evidence():
    root = Path("evidence")
    root.mkdir(exist_ok=True)
    env = load("out/trials/environment.json")
    for f, h in env["files"].items():
        assert sha(f) == h
    atomic(root / "environment.json", env)
    bench = load("out/trials/bench.json")
    atomic(root / "bench.json", bench)
    tbl = {}
    stats = {}
    experiments = {}
    summary = []
    for k in TEST:
        trials, tbl[k] = table(k)
        stats[k] = m = trials["metrics"]
        experiments[k] = trials
        summary.append(
            dict(
                case=k,
                title=NAMES[k],
                **{
                    key: m[key]
                    for key in [
                        "seconds",
                        "mass",
                        "segments",
                        "speed",
                        "impulse",
                        "cuts",
                        "first_cut",
                        "not_joint",
                        "clip",
                        "clip_first",
                        "feet",
                        "eaves",
                        "rear",
                        "one_end",
                        "free",
                        "maxStretch",
                        "maxArc",
                        "maxPen",
                        "maxFloor",
                        "maxV",
                        "maxW",
                        "maxPhi",
                        "residual",
                        "Merr",
                        "Perr",
                        "impulse_error",
                        "sha256",
                    ]
                },
            )
        )
    savecsv(root / "comparison.csv", summary)
    savecsv(root / "timeseries.csv", [dict(case=k, **r) for k in tbl for r in tbl[k]])
    savecsv(root / "events.csv", [dict(case=k, **r) for k in tbl for r in rows(k)])
    atomic(root / "cases.json", experiments)
    hero = stats["hero"]
    intact = stats["intact"]
    slow = stats["slow"]
    double = stats["double"]
    coarse = stats["coarse"]
    checks = load(name("hero") + ".surface.json")
    atomic(
        root / "surface.json",
        {k: load(name(k) + ".surface.json") for k in ("hero", "intact")},
    )
    s = [
        "# Rivet 7｜结构与接触实验",
        "",
        "本次只看钢架。飞机沿一个自由度前进，中央区域先承受机头撞击，随后轮到发动机与机翼。横梁端板可以单独失效，柱身没有预置的分离点。发生严重塑性弯曲后才拆分材料点。玻璃与火焰都不参加本轮计算。",
        "",
        "## 1　同一条轨迹发生了什么",
        "",
        f"F{hero['contact']} 开始出现非零接触冲量。F{hero['clip_first']} 首只横梁端接头失效。F{hero['first_cut']} 第一处柱身分离，晚于接头 {hero['first_cut']-hero['clip_first']} 个输出帧。F{hero['first_foot']} 中央柱脚脱开。F177 中间屋盖失去后支承，F279 和 F287 相邻两块跟进。最终中央檐口高度 {hero['roof']:.2f} m，非整座屋顶同时消失。",
        "",
        f"40 根横梁的最终状态：两端都在 {40-hero['one_end']-hero['free']} 根，单端挂住 {hero['one_end']} 根，两端都脱开 {hero['free']} 根。{hero['cuts']} 个柱身断口中 {hero['not_joint']} 个不在横梁安装高度。另 {hero['cuts']-hero['not_joint']} 个即使与横梁在同一材料节点，也由独立的材料判据触发，并非端板一掉就把立柱切开。",
        "",
        "|事件帧|片中时间 s|物理时间 s¹|柱号|初始截面标高 m|断开时世界坐标 m|与梁同标高|",
        "|---:|---:|---:|---:|---:|---|---|",
    ]
    for e in rows("hero"):
        if e["kind"] != "section":
            continue
        f = int(e["frame"])
        idx = int(e["index"])
        col, j = divmod(idx, 60)
        s.append(
            f"|{f}|{(f-90)/30:.3f}|{float(e['time'])+1/2400:.4f}|C{col+1:02d}|{.2+17.8*j/60:.2f}|"
            + ", ".join(f"{float(e[c]):.2f}" for c in "xyz")
            + f"|{'是' if j%12==0 else '否'}|"
        )
    s += [
        "",
        "¹ 事件 CSV 记录触发子步的起始时间，表取该步末端。F90–96 每秒采 30 帧，之后每个物理秒记录 75 帧，统一按 30 fps 放映，总时长 8 s，覆盖的真实物理演进约 3.307 s。两种时间不能混用。",
        "",
        "## 2　关闭一项机制会怎样",
        "",
        "每行从同一初值推进到 F329。除表注外只切换对应机制。冲量取飞机纵向净反作用量的大小，末速由冲量决定。钢杆重叠列为求解后既有接触对在原法向的最大残余，不是精确网格布尔相交。禁用接触时仍扫描候选杆对作测量。",
        "",
        "|变化|柱断口|首次帧|脱落端 / 80|单挂 / 40|后座释放|冲量 kN·s|末速 m/s|机体探针内侵 mm|钢杆重叠 mm|求解 s|",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for k, m in stats.items():
        s.append(
            f"|{NAMES[k]}|{m['cuts']}|{m['first_cut'] or '—'}|{m['clip']}|{m['one_end']}|{m['rear']}|{m['impulse']/1000:.2f}|{m['speed']:.4f}|{1000*m['maxPen']:.2f}|{1000*m['residual']:.2f}|{m['seconds']:.2f}|"
        )
    s += [
        "",
        f"- **不断柱并非更真实。** 在本组初值中，关掉材料断裂和损伤软化后，飞机纵向冲量多 {(intact['impulse']/hero['impulse']-1)*100:.1f}%，末速低 {hero['speed']-intact['speed']:.3f} m/s。两组都允许横梁端脱开；不断柱组仍会屈服和永久弯折。",
        f"- **抗扭不是锁死转向。** 相比无独立扭转组，完整模型用时多 {(hero['seconds']/stats['notwist']['seconds']-1)*100:.1f}%；这是单次顺序运行，不是普遍性能结论。钢杆截面在相邻输出帧间相对平行传递的最大轴向滚转为 {math.degrees(checks['max_roll_per_output_frame']):.1f}°，柱段最大 {math.degrees(checks['max_roll_column']):.1f}°，没有超过 90° 的相邻帧滚转。个别自由横梁仍转得较快，不能把整杆共同旋转误当成扭转应变。",
        f"- **自接触影响很大。** 关掉钢杆相互作用及钢杆–屋盖、屋盖–屋盖止穿后，钢杆胶囊的最大残余重叠从 {1000*hero['residual']:.1f} mm 增至 {1000*stats['nocontact']['residual']:.1f} mm，直接删除这层碰撞会改变失效顺序。",
        f"- **局部结果未证明收敛。** 把迭代由 28 增至 56，冲量变化 {(double['impulse']/hero['impulse']-1)*100:+.2f}%，断口数相同，端接头失效数仍不同。段长加倍则冲量变化 {(coarse['impulse']/hero['impulse']-1)*100:+.2f}%，粗网格局部瞬时速度高达 {coarse['maxV']:.1f} m/s，不能拿来做成片。降低时间分辨率会把首次断裂推迟 {slow['first_cut']-hero['first_cut']} 帧。",
        "- **钢材参数不是实测值。** 两轴相同对照把抗弯刚度和屈服曲率都设成强轴值；不开独立扭转会一起取消轴向自转惯量、偏心滚转和夹板滚转阻力。不能把这些对照解释为对单个材料常数的因果估计。",
        "",
        "### 在相同机头位置比较（而非只按放映帧）",
        "",
        "下面选最靠近目标距离的输出帧，分离数量不作插值。",
        "",
        "|机头 Y m|完整组帧 / 实际 Y|不断柱组帧 / 实际 Y|完整组 / 对照的掉端数|完整组 / 对照的末段速度 m/s|",
        "|---:|---:|---:|---:|---:|",
    ]
    for y in [4, 8, 14, 21, 26, 30, 32]:
        a, b = [
            min(tbl[k], key=lambda q: abs(q["nose_m"] - y)) for k in ("hero", "intact")
        ]
        s.append(
            f"|{y}|{a['frame']} / {a['nose_m']:.2f}|{b['frame']} / {b['nose_m']:.2f}|{a['failed_clips']} / {b['failed_clips']}|{a['speed_ms']:.3f} / {b['speed_ms']:.3f}|"
        )
    s += [
        "",
        "## 3　小试件校验",
        "",
        "取 3 m 等效简支柱段，均布载荷 3000 N/m，使用较大阻尼让测试杆趋稳，跨中位移与小挠度公式 5qL⁴/(384 EI) 比较。两端位置固定、弯角自由。将材料截面转 90°，原弱轴载荷应得到强轴响应。",
        "",
        "|段数|物理 Hz|轮数|弱轴 mm|强轴 mm|强轴误差|旋转后 mm|挠度比|",
        "|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in bench[2:]:
        s.append(
            f"|{r['n']}|{r['hz']}|{r['iterations']}|{r['weak']*1e3:.4f}|{r['strong']*1e3:.4f}|{(r['strong']/r['strong_ref']-1)*100:+.2f}%|{r['swapped']*1e3:.4f}|{r['ratio']:.3f}|"
        )
    s += [
        "",
        f"弱、强轴理论挠度分别为 {bench[2]['weak_ref']*1e3:.4f}、{bench[2]['strong_ref']*1e3:.4f} mm，理论比为 4.2。单纯加密空间但不给足时间精度，强轴会显得过软。最终选择约 30 cm、2400 Hz、28 轮，而非最大段数。",
        "",
        f"扭转静载：固定首段轴向转角，末段施加 2700 N·m，首末段中心相距 2.7 m。预测 TL/GJ = {bench[1]['target']:.8f} rad，实测 {bench[1]['static_twist']:.8f} rad。所有段共同以 1.5 rad/s 转动时，相邻扭转阻尼不会无故消除共同自转。强制加载后将折角卸到塑性残余值，保持 800 次损伤值不变；继续加载至断开，校验两侧不再通过断口传递轴力和扭矩。",
        "",
        "## 4　数值检查及边界",
        "",
        f"- 初始总质量 {hero['mass']:,} kg，机体质量 320,000 kg，初速 11 m/s。分裂前后局部质量差 {hero['Merr']:.2g} kg，线动量矢量差上界 {hero['Perr']:.2g} N·s。240 帧逐帧对账 max |ΣJ−M(v₀−v)| = {hero['impulse_error']:.3g} N·s。支座、重力和摩擦存在，不能把这项对账说成全系统守恒。",
        f"- 单段最大轴向相对变化 {100*hero['maxStretch']:.4f}%，整条材料线各段弧长之和最大偏差 {1000*hero['maxArc']:.3f} mm（断开后的空间间隙不计入）。分离时原共享点拆成两点，各得原端质量，不用删除整根梁隐藏穿透。",
        f"- 对 {checks['vertex_checks']:,} 个工字形轮廓采样顶点与机身解析放样截面作复核，检测到 {checks['inside']} 个内侵点。模型有 45 mm 的钢材接触预留，紧贴镜头可能看到小间隙。此项不含发动机细节、屋面桁架、夹板、三角面内部或两帧间的扫掠，不能承诺任意视角零穿模。",
        f"- 轮廓网格每次拓扑变化均检查有向边配对。49 根初始连续件对应 98 块封帽，最后 {checks['topology'][-1][1]} 块；未断处相邻段共用同一截面环，断口各自封闭。",
        "- 飞机沿纵向平移，未模拟机身压溃、偏航、燃油与发动机内部。屋盖按七块刚性等效桁架处理，各有独立姿态和惯量；后座设转角行程，中部三块可脱落，外部有支撑。不能用作真实机库的承载、破坏位置或人员安全预测。",
        "- 对照记录为单台 Mac 的 C++ 单线程求解和写缓存耗时，不含编译、几何构建、Cycles 渲染与封装。不可逆分叉对浮点和接触顺序敏感，交付视频必须用同一条轨迹及指纹核对。",
        "",
        "数据：[汇总](evidence/comparison.csv) · [逐帧](evidence/timeseries.csv) · [逐事件](evidence/events.csv) · [参数与哈希](evidence/cases.json) · [截面复核](evidence/surface.json) · [试件](evidence/bench.json) · [环境](evidence/environment.json)",
    ]
    Path("Review.md").write_text("\n".join(s) + "\n", encoding="utf8")
    return tbl, experiments


if __name__ == "__main__":
    evidence()
