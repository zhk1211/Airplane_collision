"""One reviewed policy for the Mac dispatcher and the isolated Windows job."""

from math import isfinite, ceil

FORMAT=dict(width=1920, height=1080, samples=24, fps=30,
            engine="CYCLES", device="OPTIX", denoiser="OPTIX")
POLICY = dict(version="R7.4", max_temp=82, readings=3, period_s=2, hidden=True, output=FORMAT)
FIELDS = "utilization.gpu,temperature.gpu,memory.used,memory.total,memory.free"


def needed(plan):
    """Conservative *remaining* budget for this scene. No fixed occupancy limit.
    5 GiB driver/geometry/RT working set + ~580 bytes/pixel of temporary
    render/denoise storage, rounded up to GiB; allocate extra if specified.
    """
    w = plan["width"]
    s = plan["samples"]
    if type(w) != int or type(s) != int or w <= 0 or w % 32 or s <= 0:
        raise ValueError(
            "Need positive spp and exact 16:9 dimensions with even H.264 frame size"
        )
    reserve = 5120 + 1024 * ceil(w * (w * 9 // 16) * 580 / (1024**3))
    custom = plan.get("reserve_mib", 0)
    if type(custom) != int or custom < 0:
        raise ValueError("Invalid VRAM reserve")
    return max(reserve, custom)


def check_format(plan):
    # Old completed movies may be downloaded, not submitted. Applies to proofs too.
    if any(type(plan.get(k))!=int or plan[k]!=FORMAT[k] for k in ("width","samples","fps")):
        raise ValueError("New shots: 1920x1080, 24 spp, 30 fps only")
    for k in ("height","engine","device","denoiser"):
        if k in plan and plan[k]!=FORMAT[k]:
            raise ValueError("New shots require the reviewed Cycles OptiX format")


def approved(plan):
    check_format(plan)
    if plan.get("policy") != POLICY or plan.get("required_mib") != needed(plan):
        raise ValueError("Obsolete or mismatched GPU policy; seal with a new label")
    return plan["required_mib"]


def assess(raw, reserve):
    try:
        util, temp, used, total, free = map(float, raw.strip().split(","))
    except (ValueError, TypeError):
        return False, "Unknown GPU state"
    if any(not isfinite(v) for v in (util, temp, used, total, free)) or not (
        0 <= util <= 100
        and 0 < temp
        and 0 <= used <= total
        and 0 <= free <= total
        and used + free <= total + 2
    ):
        return False, "Unknown GPU or missing telemetry"
    if temp > POLICY["max_temp"]:
        return False, f'GPU {temp:g} C exceeds the {POLICY["max_temp"]} C start limit'
    if free < reserve:
        return False, f"actual free {free:g} MiB < reservation {reserve}"
    return True, f"{free:g} MiB free, {reserve} MiB reserved"


def admit(raw,reserve,marker):
    """Latch an observed over-temperature across attempts. No retry loop.
    The equality boundary is OK only if no prior excess is awaiting a cool sample.
    A non-numeric/contradictory status must never clear a cooling hold.
    """
    from pathlib import Path
    ok,reason=assess(raw,reserve)
    flag=Path(marker)
    try:
        temp=float(raw.split(",")[1])
    except (ValueError,TypeError,IndexError):
        return False,reason
    if not isfinite(temp):
        return False,reason
    if temp>POLICY["max_temp"]:
        flag.parent.mkdir(parents=True,exist_ok=True)
        flag.touch(exist_ok=True)
        return False,reason
    if flag.exists():
        if temp>=POLICY["max_temp"]:
            return False,"Cooling hold: wait for a new measurement below 82 C"
        if ok:flag.unlink()
    return ok,reason
