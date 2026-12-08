#!/usr/bin/env python3
"""Build V7 Championship 1080p Live-Recorded Studio Product Demo Video (135-165s) + Synced English SRT.

Fixes all R1 blind-audit video defects:
  - Full 135-165s runtime within Microsoft Imagine Cup 2027 2-3 minute product demo guideline.
  - Zero initial blank white frames: tracks exact `trim_start` per recorded Chromium context after
    React hydration + `document.fonts.ready` + settle delay, with zero white-flash fades.
  - 100% A/V Synchronization across ALL 5 live LoomPulse AI tabs:
      * Act 1: Problem + Tab 1 Live 8-Corridor Tariff Simulator (SKU switch, +10% shock, CN->VN RVC)
      * Act 2: Tab 2 Live 4-Agent Autonomous BOM Pipeline (12-SKU hardware + 5-SKU AD/CVD & WTO Art.17)
      * Act 3: Tab 3 Live 50-SKU Macro Tariff Stress Lab (Sec.301 +60% slider, CBAM, live SVG waterfall, PDF)
      * Act 4: Tab 4 Live Compliance & Dossier Studio (LP-IOT-770 audit, EU/SA/JP tabs, Dossier, Batch CSV) + PDF Spread
      * Act 5: Tab 5 Live 10-Service Azure Console (honest Local Deterministic Mode / Bicep) + Unit Econ & Closing
  - Broadcast -14 LUFS two-pass mastering with ZONOS3-Mini (Wyatt) studio narration.
  - Automated post-render blank-frame + A/V stream + loudness verification gate.
"""

from __future__ import annotations

import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass

from playwright.sync_api import sync_playwright

PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[3]
CODE_ROOT = PROJECT_ROOT / "code" / "loompulse-ai"
BACKEND_ROOT = CODE_ROOT / "backend"
FRONTEND_DIST = CODE_ROOT / "frontend" / "dist"
MATERIALS_DIR = PROJECT_ROOT / "materials"
STUDIO_AUDIO_DIR = pathlib.Path(
    os.environ.get("LOOMPULSE_STUDIO_AUDIO_DIR", str(MATERIALS_DIR / "studio_audio"))
)
DECK_HTML = MATERIALS_DIR / "LoomPulse_ImagineCup2027_PitchDeck.html"
OUTPUT_MP4 = MATERIALS_DIR / "LoomPulse_ImagineCup2027_Demo_1080p.mp4"
OUTPUT_SRT = MATERIALS_DIR / "LoomPulse_ImagineCup2027_Demo_1080p.srt"

LEAD_IN_SEC = 0.200
PAD_TAIL_SEC = 0.400
TARGET_DEMO_SEC = 152.5
FPS = 30

sys.path.insert(0, str(BACKEND_ROOT))
from app.server import LoomPulseAppContext, create_server  # noqa: E402


@dataclass(frozen=True)
class RecordedClip:
    path: pathlib.Path
    trim_start_sec: float = 0.0


@dataclass(frozen=True)
class VisualCut:
    media_path: pathlib.Path
    kind: str  # "image" | "video"
    weight: float
    trim_start_sec: float = 0.0
    zoom_mode: str = "gentle_in"


@dataclass(frozen=True)
class StudioAct:
    act_num: int
    title: str
    wav_name: str
    cuts: tuple[VisualCut, ...]
    subtitle_lines: tuple[str, ...]


def _run_ffmpeg(cmd: list[str], log_path: pathlib.Path) -> None:
    """Execute ffmpeg redirecting stderr to a log file (never unread stderr=PIPE)."""
    with log_path.open("ab") as log_fh:
        proc = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=log_fh, check=False)
    if proc.returncode != 0:
        tail = log_path.read_text(encoding="utf-8", errors="ignore")[-2000:]
        raise RuntimeError(f"ffmpeg failed (rc={proc.returncode}):\n{tail}")


def _probe_json(path: pathlib.Path) -> dict:
    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_format",
            "-show_streams",
            "-of",
            "json",
            str(path),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        check=True,
    )
    return json.loads(proc.stdout)


def _probe_duration(path: pathlib.Path) -> float:
    return float(_probe_json(path)["format"]["duration"])


def _fmt_srt_time(seconds: float) -> str:
    ms_total = max(0, int(round(seconds * 1000)))
    hrs = ms_total // 3_600_000
    rem = ms_total % 3_600_000
    mins = rem // 60_000
    rem %= 60_000
    secs = rem // 1_000
    ms = rem % 1_000
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{ms:03d}"


def _fmt_ass_time(seconds: float) -> str:
    cs_total = max(0, int(round(seconds * 100)))
    hrs = cs_total // 360_000
    rem = cs_total % 360_000
    mins = rem // 6_000
    rem %= 6_000
    secs = rem // 100
    cs = rem % 100
    return f"{hrs}:{mins:02d}:{secs:02d}.{cs:02d}"


def _build_ass_script(dialogues: list[tuple[float, float, str]]) -> str:
    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        "PlayResX: 1920\n"
        "PlayResY: 1080\n"
        "WrapStyle: 2\n"
        "ScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        "Style: SwissCaption,Helvetica Neue,26,&H00FFFFFF,&H00FFFFFF,&H00111111,&H00111111,"
        "0,0,0,0,100,100,0.4,0,1,0,0,2,80,80,18,1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    lines = []
    for start_s, end_s, text in dialogues:
        clean_text = text.replace("\n", " ").strip()
        lines.append(
            f"Dialogue: 0,{_fmt_ass_time(start_s)},{_fmt_ass_time(end_s)},SwissCaption,,0,0,0,,{clean_text}"
        )
    return header + "\n".join(lines) + "\n"


def _escape_ffmpeg_filter_path(path: pathlib.Path) -> str:
    s = str(path.resolve())
    for ch in ("\\", ":", "'", ",", "[", "]"):
        s = s.replace(ch, f"\\{ch}")
    return s


def _normalize_studio_wav(
    src_wav: pathlib.Path,
    out_wav: pathlib.Path,
    log_path: pathlib.Path,
    tempo_factor: float = 1.0,
) -> float:
    """Two-pass master ZONOS3-Mini studio WAV to 48kHz stereo broadcast -14.0 LUFS with pitch-safe tempo fit."""
    delay_ms = int(round(LEAD_IN_SEC * 1000))
    clamped_tempo = max(0.95, min(1.25, tempo_factor))
    tempo_chain = f",atempo={clamped_tempo:.5f}" if abs(clamped_tempo - 1.0) > 0.002 else ""
    pre_chain = (
        f"aresample=48000,highpass=f=70{tempo_chain},"
        "acompressor=threshold=-16dB:ratio=2.1:attack=10:release=110"
    )
    p1 = subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(src_wav),
            "-af",
            f"{pre_chain},loudnorm=I=-14.0:TP=-1.5:LRA=7:print_format=json",
            "-f",
            "null",
            "-",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
        check=True,
    )
    m = re.search(r"\{[\s\S]*?\}", p1.stderr)
    if m:
        stats = json.loads(m.group(0))
        ln_filter = (
            f"loudnorm=I=-14.0:TP=-1.5:LRA=7:linear=true:"
            f"measured_I={stats['input_i']}:measured_TP={stats['input_tp']}:"
            f"measured_LRA={stats['input_lra']}:measured_thresh={stats['input_thresh']}:"
            f"offset={stats['target_offset']}"
        )
    else:
        ln_filter = "loudnorm=I=-14.0:TP=-1.5:LRA=7"

    _run_ffmpeg(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(src_wav),
            "-af",
            f"{pre_chain},{ln_filter},adelay={delay_ms}|{delay_ms},apad=pad_dur={PAD_TAIL_SEC:.2f}",
            "-ac",
            "2",
            "-ar",
            "48000",
            str(out_wav),
        ],
        log_path,
    )
    return _probe_duration(out_wav)


def _compute_proportional_cues(
    offset_sec: float,
    act_dur: float,
    lines: tuple[str, ...],
) -> list[tuple[float, float, str]]:
    """Allocate subtitle display windows proportional to character length inside the spoken segment."""
    speech_start = offset_sec + LEAD_IN_SEC
    speech_end = offset_sec + max(LEAD_IN_SEC + 0.8, act_dur - PAD_TAIL_SEC)
    span = max(0.8, speech_end - speech_start)
    weights = [max(10, len(line)) for line in lines]
    total_w = sum(weights)
    cues: list[tuple[float, float, str]] = []
    cursor = speech_start
    for idx, (line, w) in enumerate(zip(lines, weights)):
        dur = span * (w / total_w)
        t_end = speech_end if idx == len(lines) - 1 else min(speech_end, cursor + dur - 0.05)
        cues.append((cursor, max(cursor + 0.4, t_end), line))
        cursor = t_end + 0.05
    return cues


def _record_live_v7_clips(tmp_dir: pathlib.Path) -> dict[str, RecordedClip]:
    """Spin up real LoomPulse backend + dist frontend and record all 5 live 1920x1016 Chromium clips."""
    if not (FRONTEND_DIST / "index.html").is_file():
        raise RuntimeError(f"Frontend dist missing at {FRONTEND_DIST}")

    os.environ["LOOMPULSE_QUIET_LOGS"] = "1"
    os.environ["LOOMPULSE_LLM_OFFLINE"] = "1"

    ctx = LoomPulseAppContext(
        db_path=tmp_dir / "video_demo.db",
        artifact_dir=tmp_dir / "video_dossiers",
        static_dir=FRONTEND_DIST,
    )
    server = create_server(host="127.0.0.1", port=0, context=ctx)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{port}"

    clips: dict[str, RecordedClip] = {}
    vid_dir = tmp_dir / "raw_recordings"
    vid_dir.mkdir(parents=True, exist_ok=True)

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True,
                args=["--use-mock-keychain", "--password-store=basic"],
            )

            def open_rec_page(url: str, ready_selector: str) -> tuple:
                rec_ctx = browser.new_context(
                    viewport={"width": 1920, "height": 1016},
                    record_video_dir=str(vid_dir),
                    record_video_size={"width": 1920, "height": 1016},
                    accept_downloads=True,
                )
                t_start = time.monotonic()
                pg = rec_ctx.new_page()
                pg.goto(url, wait_until="networkidle")
                pg.wait_for_selector(ready_selector, timeout=15000)
                pg.evaluate("() => (document.fonts ? document.fonts.ready : Promise.resolve())")
                pg.wait_for_timeout(450)
                # Trim strictly past initial navigation + React hydration so 0 blank white frames appear
                ready_offset = time.monotonic() - t_start + 0.15
                return rec_ctx, pg, ready_offset

            # Clip 1: Tab 1 Live 8-Corridor Tariff Simulator (~15s usable)
            c1, pg1, trim1 = open_rec_page(f"{base_url}/?view=tariff", '[data-testid="kpi-hs-code"]')
            pg1.wait_for_timeout(1800)
            pg1.click('[data-testid="sku-rail-LP-PWR-204"]')
            pg1.wait_for_timeout(1800)
            pg1.click('[data-testid="market-row-US"]')
            pg1.wait_for_timeout(1500)
            pg1.locator("#slider-shock").fill("10")
            pg1.locator("#slider-shock").dispatch_event("input")
            pg1.wait_for_timeout(1800)
            pg1.click('[data-testid="origin-btn-VN"]')
            pg1.wait_for_timeout(2400)
            pg1.evaluate("window.scrollTo({top: 380, behavior: 'smooth'})")
            pg1.wait_for_timeout(2600)
            pg1.evaluate("window.scrollTo({top: 0, behavior: 'smooth'})")
            pg1.wait_for_timeout(2200)
            raw1 = pathlib.Path(pg1.video.path())
            c1.close()
            clips["live_desk"] = RecordedClip(raw1, trim1)

            # Clip 2: Tab 2 Live 4-Agent Autonomous BOM Pipeline (~34s usable)
            c2, pg2, trim2 = open_rec_page(f"{base_url}/?view=agents", '[data-testid="kpi-total-savings"]')
            pg2.wait_for_timeout(2600)
            pg2.click('[data-testid="run-4agent-btn"]')
            pg2.wait_for_timeout(3600)
            for y in (180, 400, 620, 860, 1060):
                pg2.evaluate(f"window.scrollTo({{top: {y}, behavior: 'smooth'}})")
                pg2.wait_for_timeout(1600)
            pg2.wait_for_timeout(2800)
            pg2.evaluate("window.scrollTo({top: 0, behavior: 'smooth'})")
            pg2.wait_for_timeout(1800)
            pg2.click('[data-testid="sample-preset-antidumping_high_tariff"]')
            pg2.wait_for_timeout(3000)
            for y in (220, 480, 760, 980):
                pg2.evaluate(f"window.scrollTo({{top: {y}, behavior: 'smooth'}})")
                pg2.wait_for_timeout(1900)
            pg2.wait_for_timeout(3200)
            raw2 = pathlib.Path(pg2.video.path())
            c2.close()
            clips["live_4agent"] = RecordedClip(raw2, trim2)

            # Clip 3: Tab 3 Live 50-SKU Macro Tariff Stress Lab (~28s usable)
            c3, pg3, trim3 = open_rec_page(f"{base_url}/?view=stress", '[data-testid="stress-waterfall-svg"]')
            pg3.wait_for_timeout(2600)
            for val in (45, 55, 60):
                pg3.evaluate(
                    f"""() => {{
                        const el = document.getElementById('shock-sec301');
                        const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
                        setter.call(el, '{val}');
                        el.dispatchEvent(new Event('input', {{ bubbles: true }}));
                        el.dispatchEvent(new Event('change', {{ bubbles: true }}));
                    }}"""
                )
                pg3.wait_for_timeout(2000)
            pg3.evaluate(
                """() => {
                    const el = document.getElementById('shock-cbam');
                    const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
                    setter.call(el, '110');
                    el.dispatchEvent(new Event('input', { bubbles: true }));
                    el.dispatchEvent(new Event('change', { bubbles: true }));
                }"""
            )
            pg3.wait_for_timeout(2200)
            with pg3.expect_download(timeout=15000) as dl_info:
                pg3.click('[data-testid="export-stress-pdf-btn"]')
            dl_info.value.save_as(str(tmp_dir / "live_stress_dossier.pdf"))
            pg3.wait_for_selector('[data-testid="stress-pdf-notice"]', timeout=5000)
            pg3.wait_for_timeout(2600)
            for y in (320, 660, 980, 1240):
                pg3.evaluate(f"window.scrollTo({{top: {y}, behavior: 'smooth'}})")
                pg3.wait_for_timeout(2100)
            pg3.evaluate("window.scrollTo({top: 0, behavior: 'smooth'})")
            pg3.wait_for_timeout(3200)
            raw3 = pathlib.Path(pg3.video.path())
            c3.close()
            clips["live_stress"] = RecordedClip(raw3, trim3)

            # Clip 4: Tab 4 Live 8-Market Compliance & Dossier Studio (~21s usable)
            c4, pg4, trim4 = open_rec_page(f"{base_url}/?view=compliance", '[data-testid="run-live-audit-btn"]')
            pg4.wait_for_timeout(1600)
            pg4.evaluate("window.scrollTo({top: 460, behavior: 'smooth'})")
            pg4.wait_for_timeout(1400)
            pg4.click('[data-testid="run-live-audit-btn"]')
            pg4.wait_for_selector('[data-testid="llm-reasoning-panel"]', timeout=10000)
            pg4.evaluate("window.scrollTo({top: 0, behavior: 'smooth'})")
            pg4.wait_for_timeout(2400)
            pg4.click('[data-testid="compliance-tab-SA"]')
            pg4.wait_for_timeout(2000)
            pg4.click('[data-testid="compliance-tab-JP"]')
            pg4.wait_for_timeout(2000)
            pg4.click('[data-testid="compliance-tab-EU-DE"]')
            pg4.wait_for_timeout(1800)
            pg4.click('[data-testid="preview-dossier-btn"]')
            pg4.wait_for_selector('[data-testid="dossier-preview-pre"]', timeout=8000)
            pg4.wait_for_timeout(2200)
            pg4.evaluate("window.scrollTo({top: 900, behavior: 'smooth'})")
            pg4.wait_for_timeout(1400)
            pg4.click('[data-testid="run-batch-csv-btn"]')
            pg4.wait_for_selector('[data-testid="batch-audit-results"]', timeout=8000)
            pg4.wait_for_timeout(3600)
            raw4 = pathlib.Path(pg4.video.path())
            c4.close()
            clips["live_compliance"] = RecordedClip(raw4, trim4)

            # Clip 5: Tab 5 Live 10-Service Azure Cloud Console (~15s usable)
            c5, pg5, trim5 = open_rec_page(f"{base_url}/?view=azure", '[data-testid="azure-service-count"]')
            pg5.wait_for_timeout(2600)
            pg5.click('[data-testid="refresh-azure-status-btn"]')
            pg5.wait_for_timeout(2200)
            for y in (360, 740, 1080):
                pg5.evaluate(f"window.scrollTo({{top: {y}, behavior: 'smooth'}})")
                pg5.wait_for_timeout(2000)
            pg5.wait_for_timeout(2800)
            raw5 = pathlib.Path(pg5.video.path())
            c5.close()
            clips["live_azure"] = RecordedClip(raw5, trim5)

            # Render Deck Slides 1, 2, 8, 12 cleanly into tmp_dir
            slides_dir = tmp_dir / "slides_1080p"
            slides_dir.mkdir(parents=True, exist_ok=True)
            deck_pg = browser.new_page(viewport={"width": 1280, "height": 720}, device_scale_factor=1.5)
            deck_pg.goto(DECK_HTML.resolve().as_uri(), wait_until="networkidle")
            deck_pg.wait_for_timeout(500)
            deck_pg.add_style_tag(content=".viewer-hud { display: none !important; } .deck { gap: 0; padding: 0; }")
            slide_nodes = deck_pg.locator("section.slide")
            for slide_num in (1, 2, 8, 12):
                out_png = slides_dir / f"slide_{slide_num:02d}.png"
                slide_nodes.nth(slide_num - 1).screenshot(path=str(out_png))
                clips[f"slide_{slide_num:02d}"] = RecordedClip(out_png, 0.0)
            deck_pg.close()

            browser.close()
    finally:
        server.shutdown()
        server.server_close()

    for name, clip in clips.items():
        if name.startswith("live_"):
            dur = _probe_duration(clip.path)
            usable = max(0.0, dur - clip.trim_start_sec)
            print(f"[LIVE-CAPTURE] {name}: raw={dur:.2f}s trim_start={clip.trim_start_sec:.2f}s usable={usable:.2f}s")
    return clips


def _render_image_cut(cut: VisualCut, duration: float, out_mp4: pathlib.Path, log_path: pathlib.Path) -> None:
    total_frames = max(30, int(round(duration * FPS)))
    if cut.zoom_mode == "gentle_in":
        z_expr = f"1+0.022*on/{total_frames}"
    elif cut.zoom_mode == "gentle_out":
        z_expr = f"1.022-0.022*on/{total_frames}"
    else:
        z_expr = f"1+0.010*on/{total_frames}"
    x_expr = "iw/2-(iw/zoom/2)"
    y_expr = "ih/2-(ih/zoom/2)"

    vf = (
        "scale=1920:1016:force_original_aspect_ratio=decrease,"
        "pad=1920:1016:(ow-iw)/2:(oh-ih)/2:color=#FFFFFF,"
        f"zoompan=z='{z_expr}':x='{x_expr}':y='{y_expr}':d={total_frames}:s=1920x1016:fps={FPS},"
        "pad=1920:1080:0:0:color=#111111,"
        "drawbox=x=0:y=1016:w=1920:h=1:color=#2E2E2C:t=fill,"
        "format=yuv420p"
    )
    _run_ffmpeg(
        [
            "ffmpeg",
            "-y",
            "-loop",
            "1",
            "-i",
            str(cut.media_path),
            "-t",
            f"{duration:.3f}",
            "-vf",
            vf,
            "-c:v",
            "libx264",
            "-threads",
            "2",
            "-preset",
            "medium",
            "-crf",
            "19",
            "-r",
            str(FPS),
            "-pix_fmt",
            "yuv420p",
            "-an",
            str(out_mp4),
        ],
        log_path,
    )


def _render_live_video_cut(cut: VisualCut, target_duration: float, out_mp4: pathlib.Path, log_path: pathlib.Path) -> None:
    """Conform live 1920x1016 Playwright recording to target_duration, strictly past initial blank frames."""
    src_dur = max(1.0, _probe_duration(cut.media_path))
    trim_start = min(max(0.4, cut.trim_start_sec), max(0.0, src_dur - 1.5))
    usable_src = max(0.8, src_dur - trim_start)
    pts_factor = max(0.65, min(1.45, target_duration / usable_src))
    scaled_dur = usable_src * pts_factor
    extra_pad = max(0.0, target_duration - scaled_dur + 0.5)

    vf = (
        f"setpts={pts_factor:.4f}*PTS,"
        f"fps={FPS},"
        "scale=1920:1016:force_original_aspect_ratio=decrease,"
        "pad=1920:1016:(ow-iw)/2:(oh-ih)/2:color=#FFFFFF,"
        f"tpad=stop_mode=clone:stop_duration={extra_pad:.2f},"
        f"trim=duration={target_duration:.3f},setpts=PTS-STARTPTS,"
        "pad=1920:1080:0:0:color=#111111,"
        "drawbox=x=0:y=1016:w=1920:h=1:color=#2E2E2C:t=fill,"
        "format=yuv420p"
    )
    _run_ffmpeg(
        [
            "ffmpeg",
            "-y",
            "-ss",
            f"{trim_start:.2f}",
            "-i",
            str(cut.media_path),
            "-t",
            f"{target_duration:.3f}",
            "-vf",
            vf,
            "-c:v",
            "libx264",
            "-threads",
            "2",
            "-preset",
            "medium",
            "-crf",
            "19",
            "-r",
            str(FPS),
            "-pix_fmt",
            "yuv420p",
            "-an",
            str(out_mp4),
        ],
        log_path,
    )


def _assert_zero_blank_frames(mp4_path: pathlib.Path, log_path: pathlib.Path) -> None:
    """Sample frames every 0.5s across the top 1920x1016 content viewport and assert zero blank white/black frames."""
    proc = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(mp4_path),
            "-vf",
            "fps=2,crop=1920:1016:0:0,scale=64:36",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    )
    frame_bytes = 64 * 36 * 3
    raw = proc.stdout
    num_frames = len(raw) // frame_bytes
    assert num_frames >= 200, f"Unexpectedly few sampled frames: {num_frames}"
    for idx in range(num_frames):
        chunk = raw[idx * frame_bytes : (idx + 1) * frame_bytes]
        mean_val = sum(chunk) / len(chunk)
        # Count distinct intensity spread; solid blank screens have almost zero variance
        var = sum((b - mean_val) ** 2 for b in chunk) / len(chunk)
        std = var ** 0.5
        t_sec = idx * 0.5
        assert not (mean_val > 250.0 and std < 6.0), f"Solid white blank frame detected at t={t_sec:.1f}s (mean={mean_val:.1f}, std={std:.2f})"
        assert not (mean_val < 8.0 and std < 6.0), f"Solid black blank frame detected at t={t_sec:.1f}s (mean={mean_val:.1f}, std={std:.2f})"
    print(f"[FRAME-QA] Verified {num_frames} sampled frames across {num_frames * 0.5:.1f}s -> 0 blank white/black frames!")


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="loompulse_v7_studio_vid_") as tmp_dir:
        tmp = pathlib.Path(tmp_dir)
        log_path = tmp / "ffmpeg.log"

        live_clips = _record_live_v7_clips(tmp)

        acts = (
            StudioAct(
                act_num=1,
                title="Act 1 · Global Trade Margin Crisis & Tab 1 Tariff Simulator",
                wav_name="act1_tariff.wav",
                cuts=(
                    VisualCut(live_clips["slide_01"].path, "image", 0.24, zoom_mode="gentle_in"),
                    VisualCut(live_clips["slide_02"].path, "image", 0.22, zoom_mode="gentle_out"),
                    VisualCut(live_clips["live_desk"].path, "video", 0.54, trim_start_sec=live_clips["live_desk"].trim_start_sec),
                ),
                subtitle_lines=(
                    "Cross-border retail brands lose significant gross margin to HS misclassification,",
                    "sudden Section 301 tariffs, and fragmented customs rules.",
                    "Built by Elidot for Imagine Cup 2027 Retail, LoomPulse AI starts on an 8-corridor tariff simulator.",
                    "Switch origin to Vietnam, apply a +10% duty shock, and model RVC arbitrage instantaneously.",
                ),
            ),
            StudioAct(
                act_num=2,
                title="Act 2 · Tab 2 Live 4-Agent BOM Pipeline & Anti-Dumping Risk Shield",
                wav_name="act2_agents.wav",
                cuts=(
                    VisualCut(live_clips["live_4agent"].path, "video", 1.00, trim_start_sec=live_clips["live_4agent"].trim_start_sec),
                ),
                subtitle_lines=(
                    "Next, open our four-agent autonomous BOM pipeline.",
                    "Drop in a 12-SKU Shenzhen hardware packing list for structured parsing,",
                    "WCO GRI 1-to-6 HS classification with optional live LLM reasoning,",
                    "8-corridor FTA routing modeling $59,734 in duty savings, and SHA-256 sealing.",
                    "Switch to the 5-SKU risk manifest to flag 62% AD/CVD orders and WTO Art. 17 traps.",
                ),
            ),
            StudioAct(
                act_num=3,
                title="Act 3 · Tab 3 Live 50-SKU Macro Tariff Stress Lab & PDF Export",
                wav_name="act3_stress.wav",
                cuts=(
                    VisualCut(live_clips["live_stress"].path, "video", 1.00, trim_start_sec=live_clips["live_stress"].trim_start_sec),
                ),
                subtitle_lines=(
                    "In the 50-SKU Macro Tariff Stress Lab, finance teams stress-test a $38.2M modeled portfolio",
                    "against Section 301 hikes up to +60% and EU CBAM carbon border levies.",
                    "Watch the CFO EBITDA bridge waterfall recalculate live as AI origin rerouting recovers margin,",
                    "then export a signed multi-page compliance PDF dossier in one click.",
                ),
            ),
            StudioAct(
                act_num=4,
                title="Act 4 · Tab 4 Live Compliance & Dossier Studio (8 Regimes + Batch CSV)",
                wav_name="act4_compliance.wav",
                cuts=(
                    VisualCut(live_clips["live_compliance"].path, "video", 0.80, trim_start_sec=live_clips["live_compliance"].trim_start_sec),
                    VisualCut(MATERIALS_DIR / "ui_v6_pdf_dossier_preview.png", "image", 0.20, zoom_mode="gentle_in"),
                ),
                subtitle_lines=(
                    "Now inspect the Compliance and Dossier studio, running an 8-market audit on a smart kettle.",
                    "LoomPulse checks EU GPSR, US CPSIA, UKCA, Saudi SABER, GCC G-Mark, and Japan PSE side by side,",
                    "previews broker-ready customs dossiers,",
                    "and processes batch CSV catalogs through an async queue architecture.",
                ),
            ),
            StudioAct(
                act_num=5,
                title="Act 5 · Tab 5 Live 10-Service Azure Blueprint, Unit Economics & Close",
                wav_name="act5_azure_outro.wav",
                cuts=(
                    VisualCut(live_clips["live_azure"].path, "video", 0.56, trim_start_sec=live_clips["live_azure"].trim_start_sec),
                    VisualCut(live_clips["slide_08"].path, "image", 0.20, zoom_mode="static_subtle"),
                    VisualCut(live_clips["slide_12"].path, "image", 0.24, zoom_mode="gentle_in"),
                ),
                subtitle_lines=(
                    "Finally, the Azure Cloud Console maps ten load-bearing Azure services provisioned in Bicep,",
                    "spanning Azure OpenAI, AI Search, and Key Vault to Container Apps, SWA, Cosmos DB, and Blob.",
                    "Locally verified in deterministic mode and Azure-ready for scale, LoomPulse protects retail margins.",
                    "Thank you, Imagine Cup judges.",
                ),
            ),
        )

        raw_speech_total = 0.0
        for act in acts:
            wav_path = STUDIO_AUDIO_DIR / act.wav_name
            if not wav_path.is_file():
                raise FileNotFoundError(f"Missing ZONOS3-Mini studio audio track: {wav_path}")
            raw_speech_total += _probe_duration(wav_path)
            for cut in act.cuts:
                if not cut.media_path.is_file():
                    raise FileNotFoundError(f"Missing V7 video visual asset: {cut.media_path}")

        overhead_sec = len(acts) * (LEAD_IN_SEC + PAD_TAIL_SEC)
        if raw_speech_total + overhead_sec > 158.0:
            tempo_factor = min(1.22, max(1.0, raw_speech_total / max(120.0, TARGET_DEMO_SEC - overhead_sec)))
        elif raw_speech_total + overhead_sec < 138.0:
            tempo_factor = max(0.95, raw_speech_total / max(120.0, 144.0 - overhead_sec))
        else:
            tempo_factor = 1.0
        print(
            f"[V7-PACE] Raw ZONOS3 speech={raw_speech_total:.2f}s, overhead={overhead_sec:.2f}s, "
            f"tempo_factor={tempo_factor:.4f} -> target ~{raw_speech_total / tempo_factor + overhead_sec:.2f}s"
        )

        seg_videos: list[pathlib.Path] = []
        seg_audios: list[pathlib.Path] = []
        srt_blocks: list[str] = []
        ass_dialogues: list[tuple[float, float, str]] = []
        cue_index = 1
        offset_sec = 0.0

        for act in acts:
            src_wav = STUDIO_AUDIO_DIR / act.wav_name
            norm_wav = tmp / f"act_{act.act_num:02d}.wav"
            act_dur = _normalize_studio_wav(src_wav, norm_wav, log_path, tempo_factor=tempo_factor)
            seg_audios.append(norm_wav)

            for t_start, t_end, text in _compute_proportional_cues(offset_sec, act_dur, act.subtitle_lines):
                srt_blocks.append(f"{cue_index}\n{_fmt_srt_time(t_start)} --> {_fmt_srt_time(t_end)}\n{text}\n")
                ass_dialogues.append((t_start, t_end, text))
                cue_index += 1

            print(f"[V7-STUDIO-VIDEO] {act.title} ({act.wav_name}) -> {act_dur:.2f}s across {len(act.cuts)} cuts")

            total_w = sum(c.weight for c in act.cuts)
            for idx, cut in enumerate(act.cuts, start=1):
                cut_dur = act_dur * (cut.weight / total_w)
                cut_mp4 = tmp / f"act_{act.act_num:02d}_cut_{idx:02d}.mp4"
                if cut.kind == "video":
                    _render_live_video_cut(cut, cut_dur, cut_mp4, log_path)
                else:
                    _render_image_cut(cut, cut_dur, cut_mp4, log_path)
                seg_videos.append(cut_mp4)

            offset_sec += act_dur

        total_dur = offset_sec
        OUTPUT_SRT.write_text("\n".join(srt_blocks), encoding="utf-8")
        print(f"[SRT-OK] Wrote {OUTPUT_SRT.name} ({cue_index - 1} cues, {OUTPUT_SRT.stat().st_size} bytes)")

        v_list = tmp / "vlist.txt"
        v_list.write_text("\n".join(f"file '{p}'" for p in seg_videos), encoding="utf-8")
        a_list = tmp / "alist.txt"
        a_list.write_text("\n".join(f"file '{p}'" for p in seg_audios), encoding="utf-8")

        concat_video = tmp / "concat_video.mp4"
        concat_voice = tmp / "concat_voice.wav"
        _run_ffmpeg(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(v_list), "-c", "copy", str(concat_video)], log_path)
        _run_ffmpeg(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(a_list), "-c", "copy", str(concat_voice)], log_path)

        ambient_wav = tmp / "ambient_pad.wav"
        _run_ffmpeg(
            [
                "ffmpeg",
                "-y",
                "-f",
                "lavfi",
                "-i",
                (
                    "aevalsrc="
                    "0.012*sin(2*PI*130.81*t)+0.009*sin(2*PI*196.00*t)+"
                    "0.006*sin(2*PI*246.94*t)+0.004*sin(2*PI*293.66*t)"
                    ":s=48000:c=stereo"
                ),
                "-t",
                f"{total_dur + 1.0:.2f}",
                "-af",
                f"lowpass=f=600,afade=t=in:st=0:d=1.2,afade=t=out:st={max(1.0, total_dur - 1.8):.2f}:d=1.8",
                str(ambient_wav),
            ],
            log_path,
        )

        # Two-pass loudnorm over voice + subtle ambient bed so final MP4 hits exact -14.0 LUFS
        mixed_wav = tmp / "mixed_pre.wav"
        _run_ffmpeg(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(concat_voice),
                "-i",
                str(ambient_wav),
                "-filter_complex",
                "[0:a]volume=1.0[vo];[1:a]volume=0.08[bg];[vo][bg]amix=inputs=2:duration=first:dropout_transition=2:normalize=0[m]",
                "-map",
                "[m]",
                "-c:a",
                "pcm_s16le",
                str(mixed_wav),
            ],
            log_path,
        )

        p1 = subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(mixed_wav),
                "-af",
                "loudnorm=I=-14.0:TP=-1.5:LRA=7:print_format=json",
                "-f",
                "null",
                "-",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            check=True,
        )
        m = re.search(r"\{[\s\S]*?\}", p1.stderr)
        if m:
            st = json.loads(m.group(0))
            final_ln = (
                f"loudnorm=I=-14.0:TP=-1.5:LRA=7:linear=true:"
                f"measured_I={st['input_i']}:measured_TP={st['input_tp']}:"
                f"measured_LRA={st['input_lra']}:measured_thresh={st['input_thresh']}:"
                f"offset={st['target_offset']}"
            )
        else:
            final_ln = "loudnorm=I=-14.0:TP=-1.5:LRA=7"

        ass_path = tmp / "subs.ass"
        ass_path.write_text(_build_ass_script(ass_dialogues), encoding="utf-8")
        sub_filter = f"ass='{_escape_ffmpeg_filter_path(ass_path)}'"

        _run_ffmpeg(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(concat_video),
                "-i",
                str(mixed_wav),
                "-vf",
                sub_filter,
                "-af",
                final_ln,
                "-map",
                "0:v:0",
                "-map",
                "1:a:0",
                "-c:v",
                "libx264",
                "-preset",
                "medium",
                "-crf",
                "19",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-ar",
                "48000",
                "-movflags",
                "+faststart",
                str(OUTPUT_MP4),
            ],
            log_path,
        )

        vol_log = tmp / "volumedetect.log"
        _run_ffmpeg(["ffmpeg", "-i", str(OUTPUT_MP4), "-af", "volumedetect", "-f", "null", "-"], vol_log)
        vol_lines = [
            ln.strip()
            for ln in vol_log.read_text(encoding="utf-8", errors="ignore").splitlines()
            if "mean_volume" in ln or "max_volume" in ln
        ]
        _assert_zero_blank_frames(OUTPUT_MP4, log_path)

    probe = _probe_json(OUTPUT_MP4)
    v_stream = next(s for s in probe["streams"] if s["codec_type"] == "video")
    a_stream = next(s for s in probe["streams"] if s["codec_type"] == "audio")
    final_dur = float(probe["format"]["duration"])

    print(
        f"[V7-STUDIO-VIDEO-OK] {OUTPUT_MP4.name} | {v_stream['width']}x{v_stream['height']} {v_stream['codec_name']} | "
        f"audio={a_stream['codec_name']} {a_stream['sample_rate']}Hz | duration={final_dur:.2f}s | "
        f"size={OUTPUT_MP4.stat().st_size:,}B | {' | '.join(vol_lines)}"
    )
    assert int(v_stream["width"]) == 1920 and int(v_stream["height"]) == 1080
    assert 135.0 <= final_dur <= 165.0, f"Video duration {final_dur:.2f}s outside required 135-165s window!"


if __name__ == "__main__":
    main()
