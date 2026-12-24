"""測試影片合成:把 record.js 錄下的場景(無損 mkv + 事件時間軸)合成 1920×1080 30 fps MP4。

  python promo/test_video/compose.py <工作資料夾> --out test_video.mp4 [--no-audio] [--preview 2]

畫面 = 上方 1920×960 操作畫面(由 2880×1440 縮小,放大特寫時直接裁切原生像素)+ 下方 1920×120 字幕帶。
字幕帶、片頭 / 片尾卡片由 cards.js 先算成 PNG(<工作資料夾>/cards/)。事件:
  tc 測試案例編號與名稱 · cap 中 / 英字幕 · check 通過的檢查(右側 ✔)· zoom 放大特寫 · fast / fastend 等待區段壓縮
音訊:安靜的合成和弦墊底(numpy 產生,沒有外部音源),約 -26 LUFS;--no-audio 輸出無聲版。
"""
import argparse
import json
import os
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H, APP_H, FPS = 1920, 1080, 960, 30
SW, SH, SCALE = 2880, 1440, 2          # 擷取解析度;CSS px → 擷取像素 ×2
XF = 0.30                              # 場景之間的淡接(秒)


def ease(t):
    return 4 * t ** 3 if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2


def sync_index(path):
    """最後一格洋紅色(同步畫面)的下一格 = 事件時間 0。只解碼前 4 秒、縮到 16×8。"""
    p = subprocess.run(["ffmpeg", "-loglevel", "error", "-t", "4", "-i", path, "-vf", "scale=16:8:flags=area", "-f", "rawvideo",
                        "-pix_fmt", "rgb24", "-"], capture_output=True, check=True)
    a = np.frombuffer(p.stdout, np.uint8).reshape(-1, 8, 16, 3).astype(int)
    mag = ((a[..., 0] > 200) & (a[..., 1] < 70) & (a[..., 2] > 200)).mean(axis=(1, 2)) > 0.9
    idx = np.nonzero(mag)[0]
    if not len(idx):
        sys.exit(f"{path}:找不到同步畫面")
    return int(idx[-1]) + 1


def time_map(events):
    """來源時間 → 成片時間的分段 [(src0, src1, speed, label, real)](fast 區段加速到 max 秒內)。"""
    end = events[-1]["t"]
    segs, t, open_ = [], 0.0, None
    for e in events:
        if e["type"] == "fast":
            segs.append((t, e["t"], 1.0, None, None))
            open_, t = e, e["t"]
        elif e["type"] == "fastend":
            real = e["t"] - t
            segs.append((t, e["t"], max(1.0, real / open_["max"]), open_["label"], e["real"]))
            open_, t = None, e["t"]
    segs.append((t, end, 1.0, None, None))
    return [s for s in segs if s[1] > s[0]]


class Scene:
    def __init__(self, d, work):
        self.d, self.ev = d, d["events"]
        self.path = os.path.join(work, d["file"])
        self.s0 = sync_index(self.path)
        self.segs = time_map(self.ev)
        self.dur = sum((b - a) / sp for a, b, sp, _, _ in self.segs)

    def src(self, t):
        """成片時間 → (來源時間, 加速標籤)。"""
        for a, b, sp, label, real in self.segs:
            n = (b - a) / sp
            if t < n:
                return a + t * sp, (f"{label} · 實際 {real:.0f} 秒" if label else None)
            t -= n
        return self.segs[-1][1], None

    def zoom(self, ts):
        cur, tgt, t0, ms = (0, 0, 1440, 720), (0, 0, 1440, 720), -1, 1
        for e in self.ev:
            if e["type"] != "zoom" or e["t"] > ts:
                continue
            k = ease(min(1, (e["t"] - t0) / ms)) if t0 >= 0 else 1
            cur = tuple(c + (g - c) * k for c, g in zip(cur, tgt))
            tgt, t0, ms = tuple(e["rect"] or (0, 0, 1440, 720)), e["t"], e["ms"] / 1000
        if t0 < 0:
            return cur
        k = ease(min(1, (ts - t0) / ms))
        return tuple(c + (g - c) * k for c, g in zip(cur, tgt))

    def band(self, ts):
        """目前的字幕帶狀態 key(cards.js 以相同規則產生 PNG)。"""
        tc, cap, checks, cap_t = None, None, [], 0.0
        for e in self.ev:
            if e["t"] > ts:
                break
            if e["type"] == "tc":
                tc, checks = e, []
            elif e["type"] == "cap":
                cap, cap_t = e, e["t"]
            elif e["type"] == "check":
                checks.append(e["label"])
        return band_key(self.d["id"], tc, cap, checks), cap_t


def band_key(scene, tc, cap, checks):
    return json.dumps([scene, tc and [tc["id"], tc["zh"], tc["en"]], cap and [cap["zh"], cap["en"]], checks[-2:], len(checks)], ensure_ascii=False)


def band_states(d):
    """場景中會出現的全部字幕帶狀態(給 cards.js)。"""
    tc, cap, checks, out = None, None, [], []
    out.append(band_key(d["id"], None, None, []))
    for e in d["events"]:
        if e["type"] == "tc":
            tc, checks = e, []
        elif e["type"] == "cap":
            cap = e
        elif e["type"] == "check":
            checks.append(e["label"])
        else:
            continue
        out.append(band_key(d["id"], tc, cap, checks))
    return out


def reader(path, skip):
    p = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-i", path, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE,
                         bufsize=SW * SH * 3)
    n = SW * SH * 3
    for _ in range(skip):
        p.stdout.read(n)
    return p, n


def audio(total, path):
    """安靜的和弦墊底 + 稀疏撥音;不含噪聲層。"""
    sr = 48000
    t = np.arange(int(total * sr)) / sr
    out = np.zeros_like(t)
    chords = [(110.0, 164.81, 220.0, 261.63), (87.31, 130.81, 174.61, 220.0), (130.81, 196.0, 261.63, 329.63), (98.0, 146.83, 196.0, 246.94)]
    bar = 8.0
    for i in range(int(total / bar) + 2):
        a, c = i * bar - 1.0, chords[i % 4]
        s, e = max(0, int(a * sr)), min(len(t), int((a + bar + 2.0) * sr))
        if s >= e:
            continue
        x = t[s:e] - a
        env = np.clip(x / 2.0, 0, 1) * np.clip((bar + 2.0 - x) / 2.0, 0, 1)
        env = env * env * (3 - 2 * env)
        for k, f in enumerate(c):
            out[s:e] += env * (0.055 / (1 + 0.5 * k)) * (np.sin(2 * np.pi * f * x) + 0.25 * np.sin(2 * np.pi * 2 * f * x + 0.7))
        for j, step in enumerate((0, 3, 5)):          # 每小節三顆撥音
            p0 = a + 1.0 + step
            f = c[(j + 1) % 4] * 2
            s2, e2 = int(p0 * sr), min(len(t), int((p0 + 2.6) * sr))
            if s2 < 0 or s2 >= e2:
                continue
            y = t[s2:e2] - p0
            out[s2:e2] += 0.045 * np.exp(-2.6 * y) * np.clip(y / 0.012, 0, 1) * (np.sin(2 * np.pi * f * y) + 0.3 * np.exp(-3 * y) * np.sin(2 * np.pi * 2 * f * y))
    fade = np.clip(t / 2.0, 0, 1) * np.clip((total - t) / 3.5, 0, 1)
    out *= fade
    d = int(0.017 * sr)                                 # 左右聲道些微延遲 → 空間感
    st = np.stack([out, np.concatenate([np.zeros(d), out[:-d]])], 1)
    st = (np.clip(st, -1, 1) * 32767).astype("<i2")
    raw = path + ".raw"
    st.tofile(raw)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "s16le", "-ar", str(sr), "-ac", "2", "-i", raw, "-af",
                    "lowpass=f=2600,aecho=0.7:0.35:180|260:0.16|0.1,loudnorm=I=-26:TP=-3:LRA=9", "-ar", str(sr), "-c:a", "aac", "-b:a", "160k", path], check=True)
    os.remove(raw)


def spans(a, parts, nframes, out):
    """依場景開始的格數切成大致等長的段,各用一個子程序算圖,再無損接起來。"""
    starts, cuts = [int(round(s * FPS)) for s, _, _ in parts], [0]
    for k in range(1, a.jobs):
        c = min(starts, key=lambda x: abs(x - nframes * k / a.jobs))
        if c > cuts[-1]:
            cuts.append(c)
    cuts.append(nframes)
    files = [f"{a.out}.{i}.mp4" for i in range(len(cuts) - 1)]
    ps = [subprocess.Popen([sys.executable, os.path.abspath(__file__), a.work, "--out", f, "--span", f"{x}:{y}"], stdout=subprocess.DEVNULL)
          for f, x, y in zip(files, cuts, cuts[1:])]
    if any([p.wait() for p in ps]):
        sys.exit("分段算圖失敗")
    lst = a.out + ".txt"
    with open(lst, "w", encoding="utf-8") as f:
        f.writelines(f"file '{os.path.abspath(x)}'\n" for x in files)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", out], check=True)
    for x in [*files, lst]:
        os.remove(x)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("work")
    ap.add_argument("--out", required=True)
    ap.add_argument("--no-audio", action="store_true")
    ap.add_argument("--preview", type=int, default=1, help="只輸出每 N 格(快速預覽)")
    ap.add_argument("--jobs", type=int, default=1, help="平行程序數:依場景邊界切段算圖後接起來")
    ap.add_argument("--span", help=argparse.SUPPRESS)          # 子程序:只算 [a, b) 格的無聲畫面
    ap.add_argument("--states", action="store_true", help="只輸出 cards/bands.json(給 cards.js)")
    a = ap.parse_args(argv)
    work = os.path.abspath(a.work)
    order = json.load(open(os.path.join(work, "order.json"), encoding="utf-8"))      # [{"card": "title", "sec": 6} | {"scene": "s01"}]
    items = []
    for it in order:
        if "scene" in it:
            items.append(json.load(open(os.path.join(work, it["scene"] + ".json"), encoding="utf-8")))
        else:
            items.append(it)
    cards = os.path.join(work, "cards")
    os.makedirs(cards, exist_ok=True)
    states = []
    for d in items:
        if "events" in d:
            states += [s for s in band_states(d) if s not in states]
    with open(os.path.join(cards, "bands.json"), "w", encoding="utf-8") as f:
        json.dump(states, f, ensure_ascii=False, indent=0)
    if a.states:
        print(f"{len(states)} 種字幕帶狀態 → cards/bands.json")
        return 0
    idx = {s: i for i, s in enumerate(states)}
    bands = {}

    def band_img(key):
        if key not in bands:
            bands[key] = Image.open(os.path.join(cards, f"band_{idx[key]:03d}.png")).convert("RGB")
        return bands[key]

    parts, t = [], 0.0
    for d in items:
        o = Scene(d, work) if "events" in d else d
        dur = o.dur if isinstance(o, Scene) else d["sec"]
        parts.append((t, dur, o))
        t += dur - XF
    total = t + XF
    nframes = int(round(total * FPS))
    print(f"總長 {total:.1f} 秒,{len(items)} 段,{nframes} 格")
    for s, dur, o in parts:
        print(f"  {s:6.1f}s +{dur:5.1f}s  {o.d['id'] + ' ' + o.d['title'] if isinstance(o, Scene) else '[' + o['card'] + ']'}")
    font = ImageFont.truetype("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", 26)
    silent = a.out + ".v.mp4"
    enc = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS / a.preview), "-i", "-",
                            "-c:v", "libx264", "-preset", "slow", "-crf", "20", "-tune", "animation", "-pix_fmt", "yuv420p", "-movflags", "+faststart", silent],
                           stdin=subprocess.PIPE)
    state = {}

    def render(o, start, tout):
        """某一段在成片時間 tout 的畫面。"""
        loc = tout - start
        if not isinstance(o, Scene):
            seq = o["card"]
            n = len(os.listdir(os.path.join(cards, seq))) if os.path.isdir(os.path.join(cards, seq)) else 0
            p = os.path.join(cards, f"{seq}.png") if not n else os.path.join(cards, seq, f"{min(n - 1, int(loc * FPS)):04d}.png")
            if state.get("card") != p:
                state["card"], state["cimg"] = p, Image.open(p).convert("RGB")
            return state["cimg"]
        st = state.setdefault(id(o), {"p": None, "n": -1, "buf": None})
        ts, badge = o.src(max(0.0, min(loc, o.dur)))
        want = int(ts * FPS)
        if st["p"] is None:
            st["p"], st["size"] = reader(o.path, o.s0)
        while st["n"] < want:
            b = st["p"].stdout.read(st["size"])
            if len(b) < st["size"]:
                break
            st["buf"], st["n"] = b, st["n"] + 1
            st["im"] = None
        z = tuple(round(v, 2) for v in o.zoom(ts))
        if st.get("im") is None or st.get("z") != z:
            src = Image.frombuffer("RGB", (SW, SH), st["buf"], "raw", "RGB", 0, 1)
            x, y, w, h = (v * SCALE for v in z)
            st["im"] = src.resize((W, APP_H), Image.LANCZOS, box=(x, y, x + w, y + h))
            st["z"] = z
        fr = Image.new("RGB", (W, H))
        fr.paste(st["im"], (0, 0))
        key, cap_t = o.band(ts)
        img = band_img(key)
        if st.get("key") != key:
            st["prev"], st["key"], st["kt"] = st.get("key"), key, loc
        k = min(1.0, (loc - st["kt"]) / 0.18)
        if st.get("prev") and k < 1:
            img = Image.blend(band_img(st["prev"]), img, k)
        fr.paste(img, (0, APP_H))
        if badge:
            dr = ImageDraw.Draw(fr, "RGBA")
            tw = dr.textlength("加速播放:" + badge, font=font)
            dr.rounded_rectangle((W - tw - 76, 22, W - 24, 74), 26, fill=(14, 26, 43, 225))
            dr.text((W - tw - 50, 33), "加速播放:" + badge, font=font, fill=(255, 196, 84, 255))
        return fr

    lo, hi = (int(x) for x in a.span.split(":")) if a.span else (0, nframes)
    if a.jobs > 1 and not a.span and a.preview == 1:
        enc.stdin.close()
        enc.wait()
        spans(a, parts, nframes, silent)
        lo = hi = 0
    for i in range(lo, hi, a.preview):
        tout = i / FPS
        act = [(s, d, o) for s, d, o in parts if s <= tout < s + d] or [parts[-1]]
        img = render(act[0][2], act[0][0], tout)
        if len(act) > 1:
            k = (tout - act[1][0]) / XF
            img = Image.blend(img, render(act[1][2], act[1][0], tout), min(1, max(0, k)))
        dr = ImageDraw.Draw(img) if img.size == (W, H) else None
        if dr:                                             # 整片進度(字幕帶上緣)
            img = img.copy()
            dr = ImageDraw.Draw(img)
            dr.rectangle((0, APP_H, W, APP_H + 3), fill=(38, 56, 84))
            dr.rectangle((0, APP_H, int(W * tout / total), APP_H + 3), fill=(79, 142, 247))
        enc.stdin.write(img.tobytes())
        if i % (FPS * 10) == 0:
            print(f"\r  合成 {tout:5.1f} / {total:.1f} s", end="", flush=True)
    if not enc.stdin.closed:
        enc.stdin.close()
        if enc.wait():
            sys.exit("編碼失敗")
    print()
    if a.span or a.no_audio or a.preview > 1:
        os.replace(silent, a.out)
    else:
        aud = a.out + ".m4a"
        audio(total, aud)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", silent, "-i", aud, "-c", "copy", "-shortest", "-movflags", "+faststart", a.out], check=True)
        os.remove(silent)
        os.remove(aud)
    print(f"完成 {a.out}({os.path.getsize(a.out) / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
