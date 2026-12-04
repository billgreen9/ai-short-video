#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MuseTalk-MLX 常驻口型渲染进程（必须用 conda 环境 musetalk-mlx 的解释器运行）

由 app/musetalk_api.py 以 conda python 拉起，两种用法：

  1) 常驻模式（默认）：从 stdin 逐行读 JSON 任务，渲染完向 stdout 写一行 JSON。
     模型权重只在第一条任务时加载，之后所有任务复用同一份 pipe（省掉每次约 40s 的加载）。
  2) 一次性模式 `--once --video V --audio A --out O`：等价原来 tool 目录的 run_job.py，
     供 HTTP 服务不可用时的回退路径使用。

为什么单独进程：
  - 主程序是项目 venv（没有 mlx / musetalk_mlx），重模型只能在 conda 环境里跑；
  - MuseTalk 的 MLX 线程在收尾时可能触发 C++ 层 abort，隔离在子进程里不会拖垮 Web 服务。

任务协议（每行一个 JSON）：
  {"cmd": "render", "video": 底片, "audio": 配音wav, "out": 输出mp4,
   "fps": 0, "mlx_dir": 权重目录, "bbox": [x1,y1,x2,y2] 或 null}
  {"cmd": "status"}  → {"ok": true, "loaded": 模型是否已加载}
  {"cmd": "exit"}
"""
import argparse
import json
import logging
import os
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

MT_DIR = Path("/Users/liuquan/tools/musetalk-mlx")
DEFAULT_MLX_DIR = MT_DIR / "weights-mlx"

logging.basicConfig(stream=sys.stderr, level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("mt-runner")

_PIPE = None          # 模型权重只加载一次，所有任务共用
_BACKEND = None       # DWPose 后端（detect 命令复用，不加载 3GB 唇同步权重）
_YN = None            # YuNet 人脸检测器（多人脸候选框）
_YUNET_PATH = os.environ.get(
    "YUNET_MODEL", str(Path.home() / "tools/yunet/face_detection_yunet_2023mar.onnx")
)
_SR = 16000


def _get_backend():
    """懒加载 DWPose 后端（detect 专用，不触碰 3GB 唇同步 pipe）。"""
    global _BACKEND
    if _BACKEND is None:
        from musetalk_mlx.face.dwpose import load_dwpose_backend

        _BACKEND = load_dwpose_backend()
    return _BACKEND


def _get_yunet(w: int, h: int):
    """懒加载 YuNet 多人脸检测器；权重缺失返回 None（退回 DWPose 单脸）。"""
    global _YN
    import cv2

    if not Path(_YUNET_PATH).exists():
        return None
    if _YN is None:
        _YN = cv2.FaceDetectorYN_create(_YUNET_PATH, "", (320, 320), 0.6, 0.3, 5000)
    _YN.setInputSize((w, h))
    return _YN


def _pad_box(x1, y1, x2, y2, w, h, pad=0.08):
    bw, bh = x2 - x1, y2 - y1
    px, py = int(bw * pad), int(bh * pad)
    return [max(0, x1 - px), max(0, y1 - py), min(w, x2 + px), min(h, y2 + py)]


def detect(image, overlay=None, crop=None):
    """静态图人脸检测：YuNet 出多人脸候选框，DWPose 标定主说话脸；返回候选列表 + 选中框。

    供人工卡点环节：页面列出各候选脸供人工重选，或人工改框，再进唇同步。
    只加载 DWPose / YuNet，不构建 MuseTalk pipe。
    """
    import cv2
    from musetalk_mlx.face.dwpose import derive_face_bbox
    from musetalk_mlx.face.landmarks import LandmarkTracker

    img = cv2.imread(str(image))
    if img is None:
        return {"ok": False, "error": f"读不到图像: {image}"}
    h, w = img.shape[:2]

    faces: list[dict] = []

    # ① YuNet 多人脸候选（过滤过小误检）
    yn = _get_yunet(w, h)
    if yn is not None:
        _, raw = yn.detect(img)
        if raw is not None:
            for f in raw:
                x, y, ww, hh = [int(v) for v in f[:4]]
                # 该 YuNet 构建最后一列才是置信度（0..1），第 5 列不是分数。
                score = float(f[14]) if len(f) >= 15 else float(f[4])
                if ww < 40 or hh < 40:
                    continue
                faces.append({
                    "bbox": _pad_box(x, y, x + ww, y + hh, w, h),
                    "score": round(score, 3),
                    "primary": False,
                })

    # ② DWPose 关键点标定主脸
    tracker = LandmarkTracker(pose_backend=_get_backend())
    lm = tracker.update(img)
    primary_bbox: list[int] | None = None
    if lm is not None:
        b = derive_face_bbox(lm)
        if b is not None:
            primary_bbox = [int(v) for v in b]

    selected = 0
    if primary_bbox:
        cx = (primary_bbox[0] + primary_bbox[2]) / 2
        cy = (primary_bbox[1] + primary_bbox[3]) / 2
        best, bestd = -1, 1e18
        for i, fc in enumerate(faces):
            bx = fc["bbox"]
            mx, my = (bx[0] + bx[2]) / 2, (bx[1] + bx[3]) / 2
            d = ((mx - cx) ** 2 + (my - cy) ** 2) ** 0.5
            if d < bestd:
                best, bestd = i, d
        radius = 0.5 * max(primary_bbox[2] - primary_bbox[0], primary_bbox[3] - primary_bbox[1])
        if best >= 0 and bestd < radius:
            faces[best]["primary"] = True
            selected = best
        else:
            faces.append({"bbox": primary_bbox, "score": None, "primary": True})
            selected = len(faces) - 1
    elif faces:
        selected = 0

    bbox = faces[selected]["bbox"] if faces else None

    out = img.copy()
    for i, fc in enumerate(faces):
        x1, y1, x2, y2 = fc["bbox"]
        color = (0, 255, 0) if i == selected else (255, 128, 0)
        cv2.rectangle(out, (x1, y1), (x2, y2), color, 2 if i == selected else 1)
        cv2.putText(out, str(i), (x1, max(12, y1 - 4)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1)
    if lm is not None and primary_bbox:
        for px, py in lm[:, :2]:
            cv2.circle(out, (int(px), int(py)), 1, (255, 128, 0), -1)

    if crop and bbox:
        x1, y1, x2, y2 = bbox
        cv2.imwrite(str(crop), img[y1:y2, x1:x2])
    if overlay:
        cv2.imwrite(str(overlay), out)

    return {"ok": True, "width": w, "height": h, "faces": faces,
            "selected": selected, "bbox": bbox, "loaded": _PIPE is not None}


def crop_face(image, crop, bbox):
    """按人工确认框从源图裁出脸/头肩预览图（在 conda 环境内用 cv2 完成）。"""
    import cv2

    img = cv2.imread(str(image))
    if img is None:
        return {"ok": False, "error": f"读不到图像: {image}"}
    h, w = img.shape[:2]
    x1, y1, x2, y2 = [int(round(v)) for v in bbox]
    x1, y1 = max(0, x1), max(0, y1)
    x2, y2 = min(w, x2), min(h, y2)
    if x2 <= x1 or y2 <= y1:
        return {"ok": False, "error": "裁切框为空"}
    Path(crop).parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(crop), img[y1:y2, x1:x2])
    return {"ok": True, "crop": str(crop), "bbox": [x1, y1, x2, y2]}


def _install_pipe_cache():
    """把 MuseTalkSession._build_pipe 换成带缓存的版本：后续任务不再 from_pretrained。"""
    from musetalk_mlx.pipeline.session import MuseTalkSession

    orig = MuseTalkSession._build_pipe

    def cached(weights_dir, mlx_dir):
        global _PIPE
        if _PIPE is None:
            t0 = time.time()
            _PIPE = orig(weights_dir, mlx_dir)
            log.info("模型首次加载完成 %.1fs（后续任务直接复用）", time.time() - t0)
        else:
            log.info("复用已加载模型，跳过权重加载")
        return _PIPE

    MuseTalkSession._build_pipe = staticmethod(cached)


@contextmanager
def _fixed_bbox(bbox):
    """把上游 FaceCropper 换成人工确认框，避免 DWPose 每帧重检导致嘴唇贴歪"""
    import musetalk_mlx.pipeline.session as sess_mod

    if not bbox:
        yield
        return
    import cv2

    base = sess_mod.FaceCropper
    x1, y1, x2, y2 = [int(round(v)) for v in bbox]

    class FixedFaceCropper(base):
        def crop(self, frame_bgr, landmarks=None):
            h, w = frame_bgr.shape[:2]
            a, b = max(0, x1), max(0, y1)
            c, d = min(w, x2), min(h, y2)
            if c - a < self.MIN_CROP or d - b < self.MIN_CROP:
                return self._center_crop(frame_bgr)
            patch = cv2.resize(frame_bgr[b:d, a:c], (self.size, self.size),
                               interpolation=cv2.INTER_AREA)
            return patch, (a, b, c - a, d - b)

    sess_mod.FaceCropper = lambda *a, **k: FixedFaceCropper(*a, **k)
    log.info("使用人工确认裁切框 %d,%d,%d,%d", x1, y1, x2, y2)
    try:
        yield
    finally:
        sess_mod.FaceCropper = base


def _probe_fps(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=r_frame_rate", "-of", "csv=p=0", path],
        capture_output=True, text=True,
    ).stdout.strip()
    try:
        num, den = out.split("/")
        return max(1, round(int(num) / int(den)))
    except Exception:
        return 30


def _valid_mp4(path):
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(path)],
        capture_output=True, text=True,
    )
    try:
        return r.returncode == 0 and float(r.stdout.strip()) > 0
    except ValueError:
        return False


def render(video, audio, out, fps=0, mlx_dir=None, bbox=None, crf=None, preset=None):
    """渲染一条任务，返回结果字典。models 复用，session 每条任务独立。

    crf / preset 可按任务覆盖（用于编码质量 A/B 对比），为 None 时回退到环境变量默认。
    """
    import librosa
    import mlx.core as mx

    mx.set_default_device(mx.gpu)
    from musetalk_mlx import MuseTalkSession, config

    _install_pipe_cache()

    video, audio, out_path = str(video), str(audio), Path(out)
    fps = fps or _probe_fps(video)
    wav, _ = librosa.load(audio, sr=_SR)
    audio_sec = len(wav) / _SR
    log.info("音频 %.1fs, fps=%d, 窗口 %.0fs", audio_sec, fps, config.WINDOW_S)
    if audio_sec < 0.5:
        return {"ok": False, "error": f"音频太短：{audio_sec:.1f}s（至少 0.5s）"}

    # 流式窗口推理只产出「满窗」的帧，结尾不足一窗的尾巴默认不渲染。
    # 这里按音频全长算目标帧数，并在音频推完后调 end_of_stream() 把尾巴补零
    # 到满窗，因此成片长度 = 音频长度（不再少 5s，也无需上游补静音）。
    expected_frames = int(audio_sec * fps)
    session = None
    writer = None
    ffmpeg_err = None
    n = 0
    started = time.time()
    try:
        with _fixed_bbox(bbox):
            session = MuseTalkSession(None, video, fps=fps, mlx_dir=str(mlx_dir or DEFAULT_MLX_DIR))

        def open_writer(frame):
            nonlocal ffmpeg_err
            h, w = frame.shape[:2]
            ffmpeg_err = tempfile.NamedTemporaryFile(suffix="_ffmpeg_err.log", delete=False, mode="w")
            use_preset = preset or os.environ.get("MUSETALK_PRESET", "fast")
            use_crf = crf if crf is not None else os.environ.get("MUSETALK_CRF", "14")
            return subprocess.Popen(
                ["ffmpeg", "-loglevel", "warning", "-nostdin", "-y",
                 "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}",
                 "-r", str(fps), "-i", "-",
                 "-c:v", "libx264",
                 "-preset", str(use_preset),
                 "-crf", str(use_crf),
                 "-pix_fmt", "yuv420p", str(out_path)],
                stdin=subprocess.PIPE, stderr=open(ffmpeg_err.name, "w"),
            )

        pushed = 0
        chunk = int(4.0 * _SR)
        stall = 0
        flushed = False
        while n < expected_frames:
            want_samples = min(len(wav), int((n + 8 * fps) / fps * _SR))
            if pushed < want_samples:
                end = min(len(wav), max(want_samples, pushed + chunk))
                session.push_audio(wav[pushed:end])
                pushed = end
            # 音频推完后持续请求 end_of_stream：它只在「缓冲区不足一窗」时补零，
            # 缓冲区还够一窗时是 no-op。短音频（≤8s 预推提前量）会在第一帧之前就
            # 推完全部音频，此时 flush 是 no-op；必须等第一窗被消费、剩余不足一个
            # hop 之后再调一次才会真正补零，否则只出第一个 5s 窗口就停滞。
            if pushed >= len(wav) and n < expected_frames:
                try:
                    session.end_of_stream()
                    if not flushed:
                        log.info("音频推完 %.2fs，开始请求 flush 尾窗", audio_sec)
                    flushed = True
                except Exception as e:               # noqa: BLE001
                    log.warning("end_of_stream 失败（尾部可能少帧）: %s", e)
            got = session.get_output_frame()
            if got is None:
                stall += 1
                limit = 900 if flushed else 150          # flush 后要等补零窗口编完
                if stall > limit:
                    log.warning("渲染停滞 %d 次轮询，提前结束（%d/%d 帧）",
                                stall, n, expected_frames)
                    break
                time.sleep(0.033)
                continue
            stall = 0
            frame, pts = got
            if writer is None:
                writer = open_writer(frame)
            writer.stdin.write(frame.tobytes())      # frame 已是 BGR
            n += 1
            if n % 100 == 0:
                log.info("已渲染 %d 帧 pts=%.2fs", n, pts)
    finally:
        if writer is not None:
            try:
                writer.stdin.close()
                writer.wait(timeout=60)
            except Exception:
                pass
            for _ in range(50):                      # 等 ffmpeg 写完 moov
                if out_path.exists() and _valid_mp4(out_path):
                    break
                time.sleep(0.2)

    elapsed = round(time.time() - started, 1)
    if not out_path.exists() or n == 0:
        err = ""
        try:
            if ffmpeg_err is not None:
                err = Path(ffmpeg_err.name).read_text(errors="ignore")[-300:]
        except Exception:
            pass
        result = {"ok": False, "error": f"渲染失败（{n} 帧）{err}"}
    else:
        log.info("渲染完成 %d 帧 (%.1fs) -> %s，用时 %.1fs", n, n / fps, out_path, elapsed)
        result = {"ok": True, "output": str(out_path), "frames": n,
                  "seconds": round(n / fps, 2), "elapsed": elapsed}
    result["loaded"] = _PIPE is not None

    # 收尾放在回复之后：MuseTalk 的 MLX 线程在 close() 时可能触发 C++ abort，
    # 即便本进程被带走，调用方也已经拿到结果（下次调用会自动重启进程）。
    return result, session


def _close_session(session):
    try:
        if session is not None:
            session.close()
    except Exception as e:                            # noqa: BLE001
        log.warning("session 关闭异常: %s", e)


def serve_resident(mlx_dir):
    """常驻循环：逐行读任务，结果写一行 JSON 到 stdout"""
    log.info("常驻渲染进程已就绪（模型将在第一次任务时加载）")
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except Exception:
            print(json.dumps({"ok": False, "error": "任务 JSON 解析失败"}), flush=True)
            continue
        cmd = req.get("cmd", "render")
        if cmd == "exit":
            break
        if cmd == "status":
            print(json.dumps({"ok": True, "loaded": _PIPE is not None}), flush=True)
            continue
        if cmd == "detect":
            try:
                result = detect(req.get("image"), req.get("overlay"), req.get("crop"))
            except Exception as e:  # noqa: BLE001
                log.exception("人脸检测异常")
                result = {"ok": False, "error": f"检测异常: {e}"}
            print(json.dumps(result, ensure_ascii=False), flush=True)
            continue
        if cmd == "crop":
            try:
                result = crop_face(req.get("image"), req.get("crop"), req.get("bbox"))
            except Exception as e:  # noqa: BLE001
                log.exception("裁脸异常")
                result = {"ok": False, "error": f"裁脸异常: {e}"}
            print(json.dumps(result, ensure_ascii=False), flush=True)
            continue
        try:
            out = render(req["video"], req["audio"], req["out"],
                         fps=int(req.get("fps") or 0),
                         mlx_dir=req.get("mlx_dir") or mlx_dir,
                         bbox=req.get("bbox"),
                         crf=req.get("crf"),
                         preset=req.get("preset"))
        except Exception as e:                        # noqa: BLE001
            log.exception("渲染异常")
            print(json.dumps({"ok": False, "error": f"渲染异常: {e}"}, ensure_ascii=False), flush=True)
            continue
        result, session = out
        print(json.dumps(result, ensure_ascii=False), flush=True)
        _close_session(session)
    log.info("常驻渲染进程退出")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--mlx-dir", default=str(DEFAULT_MLX_DIR))
    p.add_argument("--once", action="store_true", help="一次性模式（回退路径）")
    p.add_argument("--video")
    p.add_argument("--audio")
    p.add_argument("--out")
    p.add_argument("--fps", type=int, default=0)
    p.add_argument("--bbox", help="x1,y1,x2,y2")
    p.add_argument("--crf", default=None, help="x264 crf（默认走环境变量 MUSETALK_CRF）")
    p.add_argument("--preset", default=None, help="x264 preset（默认走环境变量 MUSETALK_PRESET）")
    a = p.parse_args()

    if a.once:
        bbox = None
        if a.bbox:
            bbox = [int(round(float(v))) for v in a.bbox.split(",")]
        result, session = render(a.video, a.audio, a.out, fps=a.fps,
                                 mlx_dir=a.mlx_dir, bbox=bbox,
                                 crf=a.crf, preset=a.preset)
        print(json.dumps(result, ensure_ascii=False), flush=True)
        _close_session(session)
        return 0 if result.get("ok") else 1

    serve_resident(a.mlx_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
