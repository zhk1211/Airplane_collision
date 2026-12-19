#!/usr/bin/env python3
"""Explicit, fail-closed deployment. Only transfers verified MP4s and status text back."""
import argparse, sys, os, re, subprocess as sp, shutil, time
from pathlib import Path

os.chdir(Path(__file__).resolve().parent)
from kit import sha, load, atomic
from policy import POLICY, FIELDS, admit, needed, approved, check_format

REMOTE = "gpu5080"
ROOT = "C:/workspace/Airplane_collision/Apron17_Rivet7"
FLAGS = ["-o", "ConnectTimeout=8", "-o", "BatchMode=yes"]
TEST = f"nvidia-smi --query-gpu={FIELDS} --format=csv,noheader,nounits"
SCRIPTS = "kit.py policy.py job.py register.ps1 render.py pack.py measure.py witness.py angles.py sweep.py sound.py inspect_track.py".split()


def scripts(plan):
    """Keep earlier sealed camera tests on their exact, smaller dependency set."""
    names = list(SCRIPTS)
    target=plan.get('target','gpu5080')
    require(target in ('gpu5080','linux5090'), 'Unknown render target')
    if target=='linux5090':
        names=[n for n in names if n not in ('job.py','register.ps1')]+['linux_job.py']
    chrono = plan.get("chronograph", False)
    precise = plan.get("fine_shutter", False)
    if precise:
        require(plan.get("fps")==30 and plan.get("skin") and list(plan["tracks"])==["precision"],
                "A subframe plate requires the measured precision cache")
        names.append("macro.py")
    require(bool(chrono) == ("c05" in plan.get("tracks",{})), "Wrong C05 clock")
    if chrono:
        require(chrono is True and plan.get("skin") and plan.get("fps") == 30
                and list(plan["tracks"]) == ["c05"] and not plan.get("vibration")
                and not plan.get("dust"),
                "C05 is the dedicated 300 Hz sampling of the first collision")
        names.append("macro.py")
    if plan.get("dust", 0):
        require(plan.get("effects"), "Dust requires secondary effects")
        names.append("motes.py")
    if plan.get("skin"):
        require(plan.get("effects") and list(plan["tracks"]) == (["c05"] if chrono else ["precision"] if precise else ["hero"]),
                "The skin replay is specific to the corresponding contact cache")
        names.append("skin.py")
    if plan.get("glass"):
        require(plan.get("effects") and plan.get("skin") and plan.get("fps")==30 and
                len(plan["tracks"])==1,"Glazing needs one 30 fps contact-ledger shot")
        require(plan.get("reserve_mib",0)>=needed(dict(plan,reserve_mib=0))+1536,
                "Allow headroom for the glazing BVH")
        names.append("facade.py")
        style=plan.get('glass_style',{})
        if 'interface' in style:
            trial=style['interface']
            require(trial in ('triplet','prism') and style.get('facets') is True
                    and precise and plan['glass']=='dice_precision',
                    'Dielectric comparison needs the surveyed 7.6c precision track')
            if trial=='triplet':
                require(plan.get('audio') is False and plan.get('vibration') is False,
                        'Calibrating a single pane requires a silent locked test')
            names.append('transmit.py')
        if style.get('facets'):
            require(style.get('rings')==2 and plan.get('reserve_mib',0)>=12800,
                    'Optical subfacets require the paired export and tangent storage')
            names.append('grainlight.py')
        if style.get('rings'):
            require(style['rings']==2 and style.get('volume')=='split' and style.get('packing'),
                    'Paired rings require a complete progressive bed')
            names.append('slab.py')
        if style.get('packing'):
            require(style.get('volume')=='split' and style.get('deposit') is True,
                    'Packed bed requires a complete split take')
        if style.get('crest') or style.get('deposit') or style.get('volume'):
            require(style.get('interlock') and style.get('volume') in ('block','split'),
                    'Solid reconstruction needs the dicing stream')
            require(style.get('size',1)==1,'Do not shrink or inflate physical glass')
            require(plan.get('reserve_mib',0)>=(10240 if style['volume']=='block' else 12288),
                    'Unreserved volume reconstruction')
            names.extend(('fallout.py','solid.py'))
        if style.get('interlock'):
            require(plan.get('reserve_mib',0)>=9728,'VRAM reserve for the 103k-packet stream')
            names.append('crystal.py')
    elif plan.get("glass_style"):
        require(False,"No glazing layer to style")
    if plan.get("abrasion"):
        require(plan.get("glass") and plan.get("skin") and plan.get("effects")
            and 0<plan["abrasion"]<=3, "Measured abrasion requires glazing and skin")
        names.append("brush.py")
    return names


def glass_file(job,track):
    key=ident(job['glass'])
    doc=load(Path("evidence",key+".json"))
    require((doc.get('format')=='interlock1')==bool(job.get('glass_style',{}).get('interlock')),
            'Wrong renderer for the glazing representation')
    require(track in doc["files"],"No glass on this clock")
    f=Path("out/glazing",key,ident(track)+".glass")
    require(sha(f)==doc["files"][track]['sha'] and
            job['tracks'][track]['sha256']==doc["inputs"]["out/trials/"+track+".bin"],
            "Mismatched glazing and structure")
    if track=="precision":
        require(sha("out/trials/precision.detail")==doc["inputs"]["out/trials/precision.detail"],
                "Glazing and frame samples do not agree")
    return f


def require(ok, reason):
    if not ok:
        raise SystemExit(reason)


def bed_file(job,track,glass):
    family='hero' if track=='c05' else track
    doc=load('evidence/landing_'+family+'.json')
    require(job['glass']=='dice_'+family and doc['sources'].get(str(glass))==sha(glass)
            and doc['sources']['solid.py']==sha('solid.py')
            and doc['sources']['crystal.py']==sha('crystal.py')
            and doc['support_checks'] and doc['collision_checks'],'Mismatched resting pass')
    path=glass.with_suffix('.bed')
    require(sha(path)==doc['files'][track],'Wrong chip support data')
    return path


def ident(name):
    require(re.fullmatch("[a-z][a-z0-9_]{0,20}", name), "Bad tag or track identifier")
    return name


def stage(tag):
    return Path("out/deploy", ident(tag))


def path(tag):
    return ROOT + "/" + ident(tag)


def task(tag):
    return "Apron17_R7_" + ident(tag)


def connected():
    import json

    host = sp.check_output(["ssh", "-G", REMOTE], text=True, stderr=sp.DEVNULL)
    peer = next(l.split()[1] for l in host.splitlines() if l.startswith("hostname "))
    result = sp.check_output(
        ["/Applications/Tailscale.app/Contents/MacOS/Tailscale", "status", "--json"]
    )
    data = json.loads(result)
    require(
        data["BackendState"] == "Running" and data["Self"]["Online"],
        "Tailscale not Connected",
    )
    require(
        any(
            p["Online"] and peer in (p.get("TailscaleIPs") or [])
            for p in data["Peer"].values()
        ),
        "Peer offline or unknown",
    )


def ssh(s):
    buf=sp.check_output(["ssh", *FLAGS, REMOTE, s])
    try:return buf.decode("utf8").strip()
    except UnicodeDecodeError:return buf.decode("gb18030",errors="replace").strip()


COOL=Path("out/.r7_cool")
def idle(count, reserve=6144):
    for j in range(count):
        raw = ssh(TEST)
        print("GPU [% / C / MiB used / MiB total / MiB free]:", raw, flush=True)
        ok, explanation = admit(raw, reserve, COOL)
        require(ok, "Held, no start: " + explanation)
        print(explanation, flush=True)
        if j + 1 < count:
            time.sleep(POLICY["period_s"])


def build(tag,match=None):
    job = load(Path("jobs", ident(tag) + ".json"))
    job.update(policy=POLICY, required_mib=needed(job))
    approved(job)
    require(0 <= job.get("shutter", 0) <= 0.65, "Excess shutter")
    require(job.get("fps") in [10, 12, 15, 24, 30, 60], "Unsupported FPS")
    timeline = []
    for track, view, indices in job["shots"]:
        require(
            track in job["tracks"] and view.isalpha() and len(view) <= 3,
            "Bad camera or trajectory name",
        )
        if isinstance(indices, dict):
            indices = list(range(*indices["range"]))
        require(all(90 <= i <= 329 for i in indices), "Frame outside the track")
        timeline.extend([[track, view, i] for i in indices])
    require(len(timeline) > 0, "Bad duration")
    if job["audio"]:
        require(
            len(job["tracks"]) == 1
            and [i[2] for i in timeline] == list(range(90, 330, 30 // job["fps"])),
            "Audio timing mismatch",
        )
    files = {name: Path(name) for name in scripts(job)}
    if match:
        # For a matched mechanistic control, recover *only* the imaging code
        # of an already verified take. Never use old wrappers or task policy.
        original=stage(ident(match))
        template=load(original/'manifest.json')
        receipt=load(original/'receipt.json')
        require(receipt['remote']['signature']==sha(original/'manifest.json') and
                receipt['remote']['mp4']==sha(Path('movies',f'Rivet7-{match}.mp4')),
                "Base take not verified")
        check_format(template)  # historical images only, never their admission policy
        require([r[1:] for r in timeline]==[r[1:] for r in template['timeline']],
                'Mismatched edit')
        for k in set(job)|set(template):
            if k not in ('tracks','shots','files','timeline','tag','policy'):
                require(job.get(k)==template.get(k),"Mismatched parameter "+k)
        for name in files:
            image_src=original/name
            require(sha(image_src)==template['files'][name],"Damaged archived source")
            if name not in ('policy.py','job.py','register.ps1'):
                files[name]=image_src
    if job.get("skin"):
        track=next(iter(job["tracks"]))
        loads=Path(f"out/trials/{track}.loads")
        if job.get("fine_shutter"):
            stamp=load("evidence/precision.json")
            ledger_hash, motion_hash = stamp["sha"][".loads"], stamp["sha"][".bin"]
            require(all(sha("out/trials/precision"+e) == stamp["sha"][e]
                        for e in (".csv",".bin",".loads",".json",".detail")),
                    "Changed contact-refined export")
            files["precision.detail"]=Path("out/trials/precision.detail")
        elif job.get("chronograph"):
            stamp=load("evidence/chrono.json")
            ledger_hash, motion_hash = stamp["sha"][".loads"], stamp["sha"][".bin"]
            require(stamp["parent"][".bin"] == load("evidence/pressure.json")["track_hash"],
                    "C05 does not come from the accepted trajectory")
            require(all(sha("out/trials/c05"+e) == stamp["sha"][e]
                        for e in (".csv",".bin",".loads",".json")),
                    "Changed high-speed export")
        else:
            stamp=load("evidence/pressure.json")
            ledger_hash, motion_hash = stamp["sha256"],stamp["track_hash"]
        require(sha(loads)==ledger_hash and job["tracks"][track]["sha256"]==motion_hash,
                "Mismatched contact replay")
        files[loads.name]=loads
    for track, data in job["tracks"].items():
        for ext in [".bin", ".csv", ".json"]:
            files[ident(track) + ext] = Path(
                "out", "trials", ident(data["cache"]) + ext
            )
        require(
            sha(files[track + ".bin"]) == data["sha256"], "Track hash changed: " + track
        )
    if job.get('glass'):
        track=next(iter(job['tracks']))
        f=glass_file(job,track)
        files[f.name]=f
        if job.get('glass_style',{}).get('packing'):
            support=bed_file(job,track,f)
            files[support.name]=support
    digests = {k: sha(p) for k, p in files.items()}
    job.update(files=digests, tag=tag, timeline=timeline)
    local = stage(tag)
    if local.exists():
        require(
            load(local / "manifest.json") == job
            and all(sha(local / k) == v for k, v in digests.items()),
            "Tag immutable: use a different label",
        )
    else:
        local.mkdir(parents=True)
        for k, src in files.items():
            shutil.copyfile(src, local / k)
        atomic(local / "manifest.json", job)
    print(tag, sha(local / "manifest.json"), len(timeline), "frames")
    return local


def win(tag):
    return path(tag).replace("/", chr(92))


def command(tag, cmd):
    return ssh(f"cd /d {win(tag)} && " + cmd)


def ps(tag, cmd):
    return command(
        tag,
        'powershell -NoLogo -NoProfile -NonInteractive -WindowStyle Hidden -Command "'
        + cmd
        + '"',
    )


def remote_state(tag):
    return ps(
        tag,
        "$t=Get-ScheduledTask -TaskName '"
        + task(tag)
        + "' -ErrorAction SilentlyContinue; if (!$t) {'Missing'} elseif ((-not $t.Settings.Hidden) -or $t.Settings.ExecutionTimeLimit -ne 'PT0S' -or $t.Settings.MultipleInstances -ne 'IgnoreNew' -or $t.Actions.WorkingDirectory -ne (Get-Location).Path -or $t.Actions.Arguments -ne 'job.py' -or $t.Actions.Execute -ne 'C:\\workspace\\Airplane_collision\\.venv\\Scripts\\pythonw.exe') {'Mismatch'} else { $t.State.ToString() }",
    )


def info(tag):
    import json

    s = command(tag, "if exist status.json (type status.json) else (echo {})")
    data = json.loads(s)
    if data:
        require(
            data["signature"] == sha(stage(tag) / "manifest.json"),
            "Task fingerprint mismatch",
        )
    return data


def upload(tag):
    local = stage(tag)
    if not local.exists():
        local = build(tag)
    job = load(local / "manifest.json")
    require(job.get('target','gpu5080')=='gpu5080', 'Use autodl.py for Linux jobs')
    require(
        job["tag"] == tag
        and set(job["files"])
        == set(scripts(job))
        | ({ident(t)+".glass" for t in job["tracks"]} if job.get("glass") else set())
        | ({ident(t)+".bed" for t in job["tracks"]} if job.get('glass_style',{}).get('packing') else set())
        | ({"precision.detail"} if job.get("fine_shutter") else set())
        | ({ident(t)+".loads" for t in job["tracks"]} if job.get("skin") else set())
        | {ident(t) + f for t in job["tracks"] for f in (".csv", ".bin", ".json")},
        "Unexpected deployment file list",
    )
    require(
        all(sha(local / k) == v for k, v in job["files"].items()),
        "Local sealed payload changed",
    )
    require(all(job["files"].get(k)==sha(k) for k in ("job.py","policy.py","register.ps1")),
            "Retired launch guard; use a different label")
    print("Sealed payload", tag, sha(local / "manifest.json"), flush=True)
    idle(1, approved(job))
    # Never overwrite an existing deployment. Query before making a directory.
    remote = path(tag)
    require(
        ssh("if exist " + win(tag) + " (echo existing) else (echo free)") == "free",
        "Remote deployment exists; check first",
    )
    ssh("mkdir " + win(tag))
    files = [local / k for k in load(local / "manifest.json")["files"]] + [
        local / "manifest.json"
    ]
    sp.run(["scp", *FLAGS, *map(str, files), REMOTE + ":" + remote + "/"], check=True)
    require(
        command(
            tag,
            r'''..\..\.venv\Scripts\python.exe -c "import kit; kit.verify_payload(); print(kit.sha('manifest.json'))"''',
        )
        == sha(local / "manifest.json"),
        "Upload failed verification",
    )
    print(
        command(
            tag,
            "powershell -NoLogo -NoProfile -NonInteractive -WindowStyle Hidden -File register.ps1 -Label "
            + tag,
        )
    )


def check(tag):
    print(tag, remote_state(tag), info(tag))
    print(
        ps(
            tag,
            "Get-Content render_progress.json -ErrorAction SilentlyContinue; if (Test-Path job.log) { Get-Content job.log -Tail 8 }; exit 0",
        )
    )


def start(tag, resume):
    require(remote_state(tag) == "Ready", "Not Ready or unrecognized task")
    stat = info(tag)
    if stat.get('stage')=='held' and stat.get('gpu'):
        admit(stat['gpu'],0,COOL)
    if resume:
        require(
            stat.get("stage") in ("failed", "rendering", "encoding", "held", "foley"),
            "Not resumable",
        )
    else:
        require(not stat, "Not a fresh job")
    # Check even on resumption; do not copy any new code into the cache.
    digest = ps(tag, "(Get-FileHash -Algorithm SHA256 manifest.json).Hash.ToLower()")
    require(digest == sha(stage(tag) / "manifest.json"), "Mismatched manifest")
    plan = load(stage(tag) / "manifest.json")
    require(plan.get('target','gpu5080')=='gpu5080', 'Wrong render host')
    reserve = approved(plan)
    require(plan["files"].get("policy.py") == sha("policy.py"), "Old on-device policy")
    require(
        plan["files"].get("job.py") == sha("job.py")
        and plan["files"].get("register.ps1") == sha("register.ps1"),
        "Old task wrapper; use new label",
    )
    others = ps(
        tag,
        "$ErrorActionPreference='Stop'; @(Get-ScheduledTask -TaskName 'Apron17_R7_*' | Where-Object { $_.State -in 'Running','Queued' }).Count",
    )
    require(others == "0", "Another Rivet7 job is active or unknown")
    # Only aggregate hardware-engine counters, no process identities, owner
    # files, session information, or desktop inspection. If there is actual
    # compute activity, wait for a human review rather than contest the device.
    activity = ps(
        tag,
        "$ErrorActionPreference='Stop'; $s=Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUEngine | Where-Object { $_.Name -match 'engtype_(Cuda|Compute)' }; if (-not $s) { 'unknown' } else { ($s | Measure-Object -Property UtilizationPercentage -Sum).Sum }",
    )
    print("Current GPU compute engine activity:", activity, flush=True)
    require(
        activity == "0",
        "Concurrent compute or unknown telemetry; inspect before starting",
    )
    idle(POLICY["readings"], reserve)
    print(ssh("schtasks /Run /TN " + task(tag)))


def fetch(tag):
    data = info(tag)
    def download(tmp):
        sp.run(["scp", *FLAGS, REMOTE + ":" + path(tag) + "/movie.mp4", str(tmp)], check=True)
    verify_download(tag,data,download)


def verify_download(tag,data,download):
    """Both hosts must pass the same receipt, movie hash and complete decode checks."""
    import json

    sys.path.insert(0, str(Path("../.deps").resolve()))
    import imageio_ffmpeg as ff

    require(data.get("stage") == "complete", "Still running or incomplete")
    plan = load(stage(tag) / "manifest.json")
    require(data.get('signature')==sha(stage(tag)/'manifest.json') and plan['tag']==tag,
            'Different render signature')
    target = Path("movies", "Rivet7-" + tag + ".mp4")
    target.parent.mkdir(exist_ok=True)
    if target.exists():
        tmp = target
    else:
        tmp = target.with_suffix(".partial.mp4")
        download(tmp)
    require(sha(tmp) == data["mp4"], "MP4 checksum mismatch")
    r = ff.read_frames(str(tmp))
    meta = next(r)
    r.close()
    n = len(plan["timeline"])
    fps = plan["fps"]
    require(
        meta["size"] == (plan["width"], plan["width"] * 9 // 16)
        and abs(meta["fps"] - fps) < 0.01
        and abs(meta["duration"] - n / fps) < 0.055,
        "MP4 probe failed",
    )
    require(not plan["audio"] or meta.get("audio_codec") == "aac", "Missing AAC stream")
    progress = sp.check_output(
        [
            ff.get_ffmpeg_exe(),
            "-v",
            "error",
            "-xerror",
            "-i",
            str(tmp),
            "-map",
            "0:v:0",
            "-map",
            "0:a:0?",
            "-f",
            "null",
            "-",
            "-progress",
            "pipe:1",
        ],
        text=True,
    )
    require(
        "progress=end" in progress
        and int(re.findall(r"^frame=(\d+)", progress, re.M)[-1]) == n,
        "Incomplete decode",
    )
    if tmp != target:
        tmp.rename(target)
    atomic(
        stage(tag) / "receipt.json", dict(remote=data, local=meta, verified_frames=n)
    )
    print(target, n, meta, data)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "action",
        choices=["probe", "build", "push", "start", "check", "resume", "fetch"],
    )
    p.add_argument("tag", nargs="?")
    p.add_argument("--match",help="Build a control shot from the verified image code of another label")
    opt = p.parse_args()
    if opt.action == "build":
        build(opt.tag,opt.match)
    else:
        require(not opt.match,"--match is only valid for an offline build")
        connected()
        if opt.action == "probe":
            raw=ssh(TEST)
            print(raw)
            print(admit(raw,0,COOL))
        else:
            require(opt.tag, "Missing tag")
            dict(
                push=upload,
                start=lambda t: start(t, False),
                resume=lambda t: start(t, True),
                check=check,
                fetch=fetch,
            )[opt.action](opt.tag)
