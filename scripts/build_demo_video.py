#!/usr/bin/env python3
"""Build V6 Championship 1080p Live-Recorded Studio Product Demo Video + Synced English SRT.

Strict V6 rules:
  - Uses Playwright headless Chromium (with --use-mock-keychain --password-store=basic) at
    1920x1016 to record REAL LIVE interactive product walkthroughs of:
      * Swiss pure-white main Tariff Simulator desk
      * 4-Agent Autonomous BOM Pipeline on 12-SKU Hardware Packing List ($59,734 saved in ~3ms)
      * 5-SKU High-Tariff & Anti-Dumping Risk Manifest (5 Critical AD/CVD + WTO Art.17 alerts)
      * 50-SKU Macro Tariff Stress Lab with live Section 301 slider drag to +60% + live EBITDA waterfall
      * One-click Export Compliance Dossier (.PDF) + real rendered SHA-256 multi-page PDF spread
      * 10-Service Microsoft Azure Cloud Console & Bicep IaC topology
  - Uses ONLY the 4 pre-synthesized Colab L4 ZONOS3-Mini (Wyatt) studio English WAV tracks in
    /Volumes/Extra/datasets/wave2_studio_audio/S3_ImagineCup/ (act1_problem.wav through act4_outro.wav).
  - ZERO macOS say fallback; loudnorm calibrated to -14 LUFS broadcast loudness.
  - Reserves a dedicated 64px #111111 bottom subtitle tray (y=1016..1080) with burned-in single-line
    ASS captions and exports matching materials/LoomPulse_ImagineCup2027_Demo_1080p.srt.
  - NEVER uses unread stderr=PIPE with ffmpeg (always redirects stderr to a log file).
"""

from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import tempfile
import threading
from dataclasses import dataclass

from playwright.sync_api import sync_playwright

PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[3]
CODE_ROOT = PROJECT_ROOT / "code" / "loompulse-ai"
BACKEND_ROOT = CODE_ROOT / "backend"
FRONTEND_DIST = CODE_ROOT / "frontend" / "dist"
MATERIALS_DIR = PROJECT_ROOT / "materials"
STUDIO_AUDIO_DIR = pathlib.Path(
    os.environ.get("LOOMPULSE_STUDIO_AUDIO_DIR", "/Volumes/Extra/datasets/wave2_studio_audio/S3_ImagineCup")
)
DECK_HTML = MATERIALS_DIR / "LoomPulse_ImagineCup2027_PitchDeck.html"
OUTPUT_MP4 = MATERIALS_DIR / "LoomPulse_ImagineCup2027_Demo_1080p.mp4"
OUTPUT_SRT = MATERIALS_DIR / "LoomPulse_ImagineCup2027_Demo_1080p.srt"

LEAD_IN_SEC = 0.300
FPS = 30

sys.path.insert(0, str(BACKEND_ROOT))
from app.server import LoomPulseAppContext, create_server  # noqa: E402


@dataclass(frozen=True)
class VisualCut:
    media_path: pathlib.Path
    kind: str  # "image" | "video"
    weight: float
    zoom_mode: str = "gentle_in"  # used for image cuts


@dataclass(frozen=True)
class SubtitleCueSpec:
    rel_start_sec: float
    rel_end_sec: float
    text: str


@dataclass(frozen=True)
class StudioAct:
    act_num: int
    title: str
    wav_name: str
    cuts: tuple[VisualCut, ...]
    cues: tuple[SubtitleCueSpec, ...]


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
        "Style: SwissCaption,Helvetica Neue,28,&H00FFFFFF,&H00FFFFFF,&H00111111,&H00111111,"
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


def _normalize_studio_wav(src_wav: pathlib.Path, out_wav: pathlib.Path, log_path: pathlib.Path) -> float:
    """Master ZONOS3-Mini studio WAV to 48kHz stereo broadcast -14 LUFS."""
    delay_ms = int(round(LEAD_IN_SEC * 1000))
    _run_ffmpeg(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(src_wav),
            "-af",
            f"aresample=48000,highpass=f=70,acompressor=threshold=-16dB:ratio=2.2:attack=10:release=110,"
            f"loudnorm=I=-14:TP=-1.5:LRA=7,adelay={delay_ms}|{delay_ms},apad=pad_dur=0.70",
            "-ac",
            "2",
            "-ar",
            "48000",
            str(out_wav),
        ],
        log_path,
    )
    return _probe_duration(out_wav)


def _record_live_v6_clips(tmp_dir: pathlib.Path) -> dict[str, pathlib.Path]:
    """Spin up real LoomPulse backend + dist frontend and record live 1920x1016 Chromium clips."""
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

    clips: dict[str, pathlib.Path] = {}
    vid_dir = tmp_dir / "raw_recordings"
    vid_dir.mkdir(parents=True, exist_ok=True)

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True,
                args=["--use-mock-keychain", "--password-store=basic"],
            )

            def open_rec_page(url: str) -> tuple:
                rec_ctx = browser.new_context(
                    viewport={"width": 1920, "height": 1016},
                    record_video_dir=str(vid_dir),
                    record_video_size={"width": 1920, "height": 1016},
                    accept_downloads=True,
                )
                pg = rec_ctx.new_page()
                pg.goto(url, wait_until="networkidle")
                return rec_ctx, pg

            # Clip 1: Live Swiss Pure-White Main Desk (Tariff Simulator + Origin Shift)
            c1, pg1 = open_rec_page(f"{base_url}/?view=tariff")
            pg1.wait_for_selector('[data-testid="kpi-hs-code"]', timeout=10000)
            pg1.wait_for_timeout(1200)
            pg1.click('[data-testid="sku-rail-LP-PWR-204"]')
            pg1.wait_for_timeout(1000)
            pg1.click('[data-testid="market-row-US"]')
            pg1.wait_for_timeout(900)
            pg1.click('[data-testid="origin-btn-VN"]')
            pg1.wait_for_timeout(2000)
            raw1 = pathlib.Path(pg1.video.path())
            c1.close()
            clips["live_desk"] = raw1

            # Clip 2: Live 4-Agent Autonomous BOM Pipeline (12-SKU Hardware -> 5-SKU Anti-Dumping Alerts)
            c2, pg2 = open_rec_page(f"{base_url}/?view=agents")
            pg2.wait_for_selector('[data-testid="kpi-total-savings"]', timeout=10000)
            pg2.wait_for_timeout(1400)
            # Re-trigger 4-Agent orchestration visibly for the camera
            pg2.click('[data-testid="run-4agent-btn"]')
            pg2.wait_for_timeout(2600)
            # Smoothly scroll down to reveal WCO GRI KPI strip & 12-SKU ledger
            for y in (140, 290, 460, 620, 760):
                pg2.evaluate(f"window.scrollTo({{top: {y}, behavior: 'smooth'}})")
                pg2.wait_for_timeout(550)
            pg2.wait_for_timeout(1500)
            # Scroll back up and click 5-SKU Anti-Dumping & WTO Art.17 Risk Manifest
            pg2.evaluate("window.scrollTo({top: 0, behavior: 'smooth'})")
            pg2.wait_for_timeout(900)
            pg2.click('[data-testid="sample-preset-antidumping_high_tariff"]')
            pg2.wait_for_timeout(1800)
            for y in (220, 440, 640):
                pg2.evaluate(f"window.scrollTo({{top: {y}, behavior: 'smooth'}})")
                pg2.wait_for_timeout(700)
            pg2.wait_for_timeout(2800)
            raw2 = pathlib.Path(pg2.video.path())
            c2.close()
            clips["live_4agent"] = raw2

            # Clip 3: Live 50-SKU Macro Tariff Stress Lab -> Sec.301 +60% Live Slider -> Export Signed PDF
            c3, pg3 = open_rec_page(f"{base_url}/?view=stress")
            pg3.wait_for_selector('[data-testid="stress-waterfall-svg"]', timeout=10000)
            pg3.wait_for_timeout(1800)
            # Live drag Section 301 slider: 35 -> 45 -> 55 -> 60%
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
                pg3.wait_for_timeout(1100)
            pg3.wait_for_timeout(1200)
            # Click real Export Compliance Dossier (.PDF) button live on camera
            with pg3.expect_download(timeout=15000) as dl_info:
                pg3.click('[data-testid="export-stress-pdf-btn"]')
            dl_info.value.save_as(str(tmp_dir / "live_recorded_dossier.pdf"))
            pg3.wait_for_selector('[data-testid="stress-pdf-notice"]', timeout=5000)
            pg3.wait_for_timeout(2000)
            # Smoothly show 5-Vertical Risk Matrix & Top Urgent SKUs
            for y in (320, 620):
                pg3.evaluate(f"window.scrollTo({{top: {y}, behavior: 'smooth'}})")
                pg3.wait_for_timeout(900)
            pg3.wait_for_timeout(1600)
            raw3 = pathlib.Path(pg3.video.path())
            c3.close()
            clips["live_stress"] = raw3

            # Clip 4: Live 10-Service Azure Cloud Console & OpenTelemetry Spans
            c4, pg4 = open_rec_page(f"{base_url}/?view=azure")
            pg4.wait_for_selector('[data-testid="azure-service-count"]', timeout=10000)
            pg4.wait_for_timeout(2000)
            pg4.evaluate("window.scrollTo({top: 380, behavior: 'smooth'})")
            pg4.wait_for_timeout(2200)
            raw4 = pathlib.Path(pg4.video.path())
            c4.close()
            clips["live_azure"] = raw4

            # Render required V6 deck slides on the fly into tmp_dir (100% portable, zero hardcoded scratch path)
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
                clips[f"slide_{slide_num:02d}"] = out_png
            deck_pg.close()

            browser.close()
    finally:
        server.shutdown()
        server.server_close()

    for name, path in clips.items():
        if name.startswith("live_"):
            dur = _probe_duration(path)
            print(f"[LIVE-CAPTURE] {name}: {path.name} ({dur:.2f}s)")
    return clips


def _render_image_cut(cut: VisualCut, duration: float, out_mp4: pathlib.Path, log_path: pathlib.Path) -> None:
    total_frames = max(30, int(round(duration * FPS)))
    if cut.zoom_mode == "gentle_in":
        z_expr = f"1+0.025*on/{total_frames}"
        x_expr = "iw/2-(iw/zoom/2)"
        y_expr = "ih/2-(ih/zoom/2)"
    elif cut.zoom_mode == "gentle_out":
        z_expr = f"1.025-0.025*on/{total_frames}"
        x_expr = "iw/2-(iw/zoom/2)"
        y_expr = "ih/2-(ih/zoom/2)"
    else:
        z_expr = f"1+0.012*on/{total_frames}"
        x_expr = "iw/2-(iw/zoom/2)"
        y_expr = "ih/2-(ih/zoom/2)"

    vf = (
        "scale=1920:1016:force_original_aspect_ratio=decrease,"
        "pad=1920:1016:(ow-iw)/2:(oh-ih)/2:color=#FFFFFF,"
        f"zoompan=z='{z_expr}':x='{x_expr}':y='{y_expr}':d={total_frames}:s=1920x1016:fps={FPS},"
        "fade=t=in:st=0:d=0.30:color=#FFFFFF,"
        f"fade=t=out:st={max(0.35, duration - 0.30):.2f}:d=0.30:color=#FFFFFF,"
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
    """Conform a real 1920x1016 Playwright recording to exact target_duration with 64px subtitle tray."""
    src_dur = max(0.5, _probe_duration(cut.media_path))
    # Skip initial ~0.35s page paint settle frame when source has plenty of margin
    trim_start = 0.35 if src_dur > 2.5 else 0.0
    usable_src = max(0.5, src_dur - trim_start)
    # Time-stretch gently (within 0.65x..1.55x) or clone-pad tail so motion stays crisp and natural
    pts_factor = target_duration / usable_src
    pts_factor = max(0.65, min(1.45, pts_factor))
    scaled_dur = usable_src * pts_factor
    extra_pad = max(0.0, target_duration - scaled_dur + 0.5)

    vf = (
        f"setpts={pts_factor:.4f}*PTS,"
        f"fps={FPS},"
        "scale=1920:1016:force_original_aspect_ratio=decrease,"
        "pad=1920:1016:(ow-iw)/2:(oh-ih)/2:color=#FFFFFF,"
        f"tpad=stop_mode=clone:stop_duration={extra_pad:.2f},"
        f"trim=duration={target_duration:.3f},setpts=PTS-STARTPTS,"
        "fade=t=in:st=0:d=0.25:color=#FFFFFF,"
        f"fade=t=out:st={max(0.35, target_duration - 0.25):.2f}:d=0.25:color=#FFFFFF,"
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


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="loompulse_v6_studio_vid_") as tmp_dir:
        tmp = pathlib.Path(tmp_dir)
        log_path = tmp / "ffmpeg.log"

        live_clips = _record_live_v6_clips(tmp)

        acts = (
            StudioAct(
                act_num=1,
                title="Act 1 · Global Trade Margin Crisis & LoomPulse AI V6",
                wav_name="act1_problem.wav",
                cuts=(
                    VisualCut(live_clips["slide_01"], "image", 0.36, "gentle_in"),
                    VisualCut(live_clips["slide_02"], "image", 0.32, "gentle_out"),
                    VisualCut(live_clips["live_desk"], "video", 0.32),
                ),
                cues=(
                    SubtitleCueSpec(0.55, 4.45, "Cross-border merchants lose up to 22% of gross margin every year"),
                    SubtitleCueSpec(4.50, 7.35, "to HS code misclassification,"),
                    SubtitleCueSpec(7.90, 12.55, "sudden tariff shocks, and fragmented global customs rules."),
                    SubtitleCueSpec(13.05, 19.15, "Meet LoomPulse AI — built by Elidot on 10 Microsoft Azure services."),
                ),
            ),
            StudioAct(
                act_num=2,
                title="Act 2 · Live 4-Agent BOM Orchestration & Anti-Dumping Risk Shield",
                wav_name="act2_simulator.wav",
                cuts=(
                    VisualCut(live_clips["live_4agent"], "video", 1.00),
                ),
                cues=(
                    SubtitleCueSpec(0.60, 4.85, "Drop in a product specification or supplier quote."),
                    SubtitleCueSpec(5.55, 10.05, "Powered by Azure AI Foundry and Azure AI Search,"),
                    SubtitleCueSpec(10.35, 14.55, "LoomPulse instantly classifies 10-digit HS codes,"),
                    SubtitleCueSpec(14.78, 19.18, "stress-tests landed margins across 8 global corridors,"),
                    SubtitleCueSpec(19.40, 23.02, "and quantifies origin-shift savings in seconds."),
                ),
            ),
            StudioAct(
                act_num=3,
                title="Act 3 · Live 50-SKU Tariff Stress Lab, Signed PDF & 10-Service Azure Cloud",
                wav_name="act3_compliance_azure.wav",
                cuts=(
                    VisualCut(live_clips["live_stress"], "video", 0.56),
                    VisualCut(MATERIALS_DIR / "ui_v6_pdf_dossier_preview.png", "image", 0.22, "gentle_in"),
                    VisualCut(live_clips["live_azure"], "video", 0.22),
                ),
                cues=(
                    SubtitleCueSpec(0.65, 7.05, "Our autonomous regulatory engine audits EU GPSR, US CPSIA,"),
                    SubtitleCueSpec(7.30, 14.20, "UKCA, GCC G-Mark, and Japan PSE rules simultaneously,"),
                    SubtitleCueSpec(14.55, 17.50, "generating audit-ready customs dossiers"),
                    SubtitleCueSpec(17.75, 24.22, "backed by Azure Cosmos DB, Service Bus, Key Vault, and Container Apps."),
                ),
            ),
            StudioAct(
                act_num=4,
                title="Act 4 · Unit Economics, Path to $10.8M ARR & Microsoft Co-Sell",
                wav_name="act4_outro.wav",
                cuts=(
                    VisualCut(live_clips["slide_08"], "image", 0.44, "static_subtle"),
                    VisualCut(live_clips["slide_12"], "image", 0.56, "gentle_in"),
                ),
                cues=(
                    SubtitleCueSpec(0.50, 4.40, "LoomPulse AI turns days of costly customs brokerage"),
                    SubtitleCueSpec(4.45, 8.05, "into sub-second margin intelligence"),
                    SubtitleCueSpec(8.25, 10.70, "for millions of global commerce teams."),
                    SubtitleCueSpec(11.65, 14.55, "Thank you to the Microsoft Imagine Cup judges."),
                ),
            ),
        )

        for act in acts:
            wav_path = STUDIO_AUDIO_DIR / act.wav_name
            if not wav_path.is_file():
                raise FileNotFoundError(f"Missing ZONOS3-Mini studio audio track: {wav_path}")
            for cut in act.cuts:
                if not cut.media_path.is_file():
                    raise FileNotFoundError(f"Missing V6 video visual asset: {cut.media_path}")

        seg_videos: list[pathlib.Path] = []
        seg_audios: list[pathlib.Path] = []
        srt_blocks: list[str] = []
        ass_dialogues: list[tuple[float, float, str]] = []
        cue_index = 1
        offset_sec = 0.0

        for act in acts:
            src_wav = STUDIO_AUDIO_DIR / act.wav_name
            norm_wav = tmp / f"act_{act.act_num:02d}.wav"
            act_dur = _normalize_studio_wav(src_wav, norm_wav, log_path)
            seg_audios.append(norm_wav)

            for cue in act.cues:
                t_start = offset_sec + LEAD_IN_SEC + cue.rel_start_sec
                t_end = min(offset_sec + act_dur - 0.12, offset_sec + LEAD_IN_SEC + cue.rel_end_sec)
                srt_blocks.append(
                    f"{cue_index}\n{_fmt_srt_time(t_start)} --> {_fmt_srt_time(t_end)}\n{cue.text}\n"
                )
                ass_dialogues.append((t_start, t_end, cue.text))
                cue_index += 1

            print(f"[V6-STUDIO-VIDEO] {act.title} ({act.wav_name}) -> {act_dur:.2f}s across {len(act.cuts)} cuts")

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

        _run_ffmpeg(
            ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(v_list), "-c", "copy", str(concat_video)],
            log_path,
        )
        _run_ffmpeg(
            ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(a_list), "-c", "copy", str(concat_voice)],
            log_path,
        )

        # Restrained Swiss institutional ambient pad beneath Wyatt -14 LUFS narration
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
                    "0.014*sin(2*PI*130.81*t)+0.010*sin(2*PI*196.00*t)+"
                    "0.007*sin(2*PI*246.94*t)+0.005*sin(2*PI*293.66*t)"
                    ":s=48000:c=stereo"
                ),
                "-t",
                f"{total_dur + 1.0:.2f}",
                "-af",
                f"lowpass=f=620,afade=t=in:st=0:d=1.2,afade=t=out:st={max(1.0, total_dur - 1.8):.2f}:d=1.8",
                str(ambient_wav),
            ],
            log_path,
        )

        # Burn crisp single-line ASS captions into the dedicated 64px #111111 bottom tray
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
                str(concat_voice),
                "-i",
                str(ambient_wav),
                "-vf",
                sub_filter,
                "-filter_complex",
                "[1:a]volume=1.0[vo];[2:a]volume=0.12[bg];[vo][bg]amix=inputs=2:duration=first:dropout_transition=2:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=7[aout]",
                "-map",
                "0:v:0",
                "-map",
                "[aout]",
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

    probe = _probe_json(OUTPUT_MP4)
    v_stream = next(s for s in probe["streams"] if s["codec_type"] == "video")
    a_stream = next(s for s in probe["streams"] if s["codec_type"] == "audio")
    final_dur = float(probe["format"]["duration"])

    print(
        f"[V6-STUDIO-VIDEO-OK] {OUTPUT_MP4.name} | {v_stream['width']}x{v_stream['height']} {v_stream['codec_name']} | "
        f"audio={a_stream['codec_name']} {a_stream['sample_rate']}Hz | duration={final_dur:.2f}s | "
        f"size={OUTPUT_MP4.stat().st_size:,}B | {' | '.join(vol_lines)}"
    )
    assert int(v_stream["width"]) == 1920 and int(v_stream["height"]) == 1080
    assert final_dur >= 75.0, f"Video unexpectedly short: {final_dur:.2f}s"


if __name__ == "__main__":
    main()
