#!/usr/bin/env python3
"""Build Subtitled Studio-Grade 1080p Product Demo Video Using ZONOS3-Mini (Wyatt) Audio.

Strict V3-unbeatable rules:
  - Uses ONLY the 4 pre-synthesized Colab L4 ZONOS3-Mini (Wyatt) studio English WAV tracks in
    /Volumes/Extra/datasets/wave2_studio_audio/S3_ImagineCup/ (act1_problem.wav through act4_outro.wav).
  - ZERO synthetic macOS TTS fallback — fails loudly if studio WAV files are missing.
  - Generates exact phrase-synced SRT subtitles (materials/LoomPulse_ImagineCup2027_Demo_1080p.srt)
    aligned to Wyatt's real speech boundaries and burns sleek Swiss minimal subtitles cleanly
    along the bottom frame edge without obstructing UI data tables.
  - NEVER uses unread stderr=PIPE with ffmpeg (always redirects stderr to log file or DEVNULL).
"""

from __future__ import annotations

import json
import pathlib
import subprocess
import tempfile
from dataclasses import dataclass

PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[3]
MATERIALS_DIR = PROJECT_ROOT / "materials"
STUDIO_AUDIO_DIR = pathlib.Path("/Volumes/Extra/datasets/wave2_studio_audio/S3_ImagineCup")
SLIDES_DIR = pathlib.Path(
    "/Users/eligo/.gemini/antigravity-cli/brain/76c7fb88-9f2e-4430-87e4-7316cd28d93a/scratch/pdf_pages_v2"
)
OUTPUT_MP4 = MATERIALS_DIR / "LoomPulse_ImagineCup2027_Demo_1080p.mp4"
OUTPUT_SRT = MATERIALS_DIR / "LoomPulse_ImagineCup2027_Demo_1080p.srt"

LEAD_IN_SEC = 0.300


@dataclass(frozen=True)
class VisualCut:
    image_path: pathlib.Path
    weight: float
    zoom_mode: str  # gentle_in | gentle_out | pan_right | static_subtle


@dataclass(frozen=True)
class SubtitleCueSpec:
    rel_start_sec: float  # relative to raw WAV start (before LEAD_IN_SEC)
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
    """Execute ffmpeg safely redirecting stderr to a log file (never unread stderr=PIPE)."""
    with log_path.open("ab") as log_fh:
        proc = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=log_fh, check=False)
    if proc.returncode != 0:
        tail = log_path.read_text(encoding="utf-8", errors="ignore")[-1600:]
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
    """Escape path special characters for ffmpeg subtitles filter."""
    s = str(path.resolve())
    for ch in ("\\", ":", "'", ",", "[", "]"):
        s = s.replace(ch, f"\\{ch}")
    return s


def _normalize_studio_wav(src_wav: pathlib.Path, out_wav: pathlib.Path, log_path: pathlib.Path) -> float:
    """Upsample & normalize ZONOS3-Mini 44.1kHz studio WAV to 48kHz stereo broadcast loudness."""
    delay_ms = int(round(LEAD_IN_SEC * 1000))
    _run_ffmpeg(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(src_wav),
            "-af",
            f"aresample=48000,highpass=f=70,acompressor=threshold=-18dB:ratio=2.2:attack=10:release=110,"
            f"loudnorm=I=-16:TP=-1.5:LRA=8,adelay={delay_ms}|{delay_ms},apad=pad_dur=0.70",
            "-ac",
            "2",
            "-ar",
            "48000",
            str(out_wav),
        ],
        log_path,
    )
    return _probe_duration(out_wav)


def _render_cut_video(cut: VisualCut, duration: float, out_mp4: pathlib.Path, log_path: pathlib.Path) -> None:
    fps = 30
    total_frames = max(30, int(round(duration * fps)))
    if cut.zoom_mode == "gentle_in":
        z_expr = f"1+0.028*on/{total_frames}"
        x_expr = "iw/2-(iw/zoom/2)"
        y_expr = "ih/2-(ih/zoom/2)"
    elif cut.zoom_mode == "gentle_out":
        z_expr = f"1.028-0.028*on/{total_frames}"
        x_expr = "iw/2-(iw/zoom/2)"
        y_expr = "ih/2-(ih/zoom/2)"
    elif cut.zoom_mode == "pan_right":
        z_expr = "1.03"
        x_expr = f"(iw-iw/zoom)*on/{total_frames}"
        y_expr = "ih/2-(ih/zoom/2)"
    else:
        z_expr = f"1+0.014*on/{total_frames}"
        x_expr = "iw/2-(iw/zoom/2)"
        y_expr = "ih/2-(ih/zoom/2)"

    # Reserve a dedicated 64px matte charcoal subtitle tray (y=1016..1080) so captions
    # NEVER overlap product UI tables or slide footers inside the 1920x1016 visual viewport.
    vf = (
        "scale=1920:1016:force_original_aspect_ratio=decrease,"
        "pad=1920:1016:(ow-iw)/2:(oh-ih)/2:color=#FFFFFF,"
        f"zoompan=z='{z_expr}':x='{x_expr}':y='{y_expr}':d={total_frames}:s=1920x1016:fps={fps},"
        "fade=t=in:st=0:d=0.35:color=#FFFFFF,"
        f"fade=t=out:st={max(0.4, duration - 0.35):.2f}:d=0.35:color=#FFFFFF,"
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
            str(cut.image_path),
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
            str(fps),
            "-pix_fmt",
            "yuv420p",
            "-an",
            str(out_mp4),
        ],
        log_path,
    )


def main() -> None:
    # Exact phrase timestamps measured via ffmpeg silencedetect on Wyatt studio WAVs
    acts = (
        StudioAct(
            act_num=1,
            title="Act 1 · Global Trade Margin Crisis & LoomPulse AI",
            wav_name="act1_problem.wav",
            cuts=(
                VisualCut(SLIDES_DIR / "slide_01.png", 0.48, "gentle_in"),
                VisualCut(SLIDES_DIR / "slide_02.png", 0.52, "gentle_out"),
            ),
            cues=(
                SubtitleCueSpec(
                    0.55,
                    4.45,
                    "Cross-border merchants lose up to 22% of gross margin every year",
                ),
                SubtitleCueSpec(
                    4.50,
                    7.35,
                    "to HS code misclassification,",
                ),
                SubtitleCueSpec(
                    7.90,
                    12.55,
                    "sudden tariff shocks, and fragmented global customs rules.",
                ),
                SubtitleCueSpec(
                    13.05,
                    19.15,
                    "Meet LoomPulse AI — built by Elidot on 10 Microsoft Azure services.",
                ),
            ),
        ),
        StudioAct(
            act_num=2,
            title="Act 2 · Live 8-Corridor Tariff & Origin-Shift Simulator",
            wav_name="act2_simulator.wav",
            cuts=(
                VisualCut(MATERIALS_DIR / "ui_01_tariff_simulator.png", 0.62, "gentle_in"),
                VisualCut(SLIDES_DIR / "slide_03.png", 0.38, "gentle_out"),
            ),
            cues=(
                SubtitleCueSpec(
                    0.60,
                    4.85,
                    "Drop in a product specification or supplier quote.",
                ),
                SubtitleCueSpec(
                    5.55,
                    10.05,
                    "Powered by Azure AI Foundry and Azure AI Search,",
                ),
                SubtitleCueSpec(
                    10.35,
                    14.55,
                    "LoomPulse instantly classifies 10-digit HS codes,",
                ),
                SubtitleCueSpec(
                    14.78,
                    19.18,
                    "stress-tests landed margins across 8 global corridors,",
                ),
                SubtitleCueSpec(
                    19.40,
                    23.02,
                    "and quantifies origin-shift savings in seconds.",
                ),
            ),
        ),
        StudioAct(
            act_num=3,
            title="Act 3 · Autonomous LLM Compliance, Dossier & 10-Service Azure Cloud",
            wav_name="act3_compliance_azure.wav",
            cuts=(
                VisualCut(MATERIALS_DIR / "ui_02_compliance_auditor.png", 0.34, "pan_right"),
                VisualCut(MATERIALS_DIR / "ui_04_dossier_batch_audit.png", 0.30, "gentle_out"),
                VisualCut(MATERIALS_DIR / "ui_03_azure_console.png", 0.36, "gentle_in"),
            ),
            cues=(
                SubtitleCueSpec(
                    0.65,
                    7.05,
                    "Our autonomous regulatory engine audits EU GPSR, US CPSIA,",
                ),
                SubtitleCueSpec(
                    7.30,
                    14.20,
                    "UKCA, GCC G-Mark, and Japan PSE rules simultaneously,",
                ),
                SubtitleCueSpec(
                    14.55,
                    17.50,
                    "generating audit-ready customs dossiers",
                ),
                SubtitleCueSpec(
                    17.75,
                    24.22,
                    "backed by Azure Cosmos DB, Service Bus, Key Vault, and Container Apps.",
                ),
            ),
        ),
        StudioAct(
            act_num=4,
            title="Act 4 · Unit Economics, Path to $10.8M ARR & Microsoft Co-Sell",
            wav_name="act4_outro.wav",
            cuts=(
                VisualCut(SLIDES_DIR / "slide_07.png", 0.48, "static_subtle"),
                VisualCut(SLIDES_DIR / "slide_12.png", 0.52, "gentle_in"),
            ),
            cues=(
                SubtitleCueSpec(
                    0.50,
                    4.40,
                    "LoomPulse AI turns days of costly customs brokerage",
                ),
                SubtitleCueSpec(
                    4.45,
                    8.05,
                    "into sub-second margin intelligence",
                ),
                SubtitleCueSpec(
                    8.25,
                    10.70,
                    "for millions of global commerce teams.",
                ),
                SubtitleCueSpec(
                    11.65,
                    14.55,
                    "Thank you to the Microsoft Imagine Cup judges.",
                ),
            ),
        ),
    )

    for act in acts:
        wav_path = STUDIO_AUDIO_DIR / act.wav_name
        if not wav_path.is_file():
            raise FileNotFoundError(f"Missing ZONOS3-Mini studio audio track: {wav_path}")
        for cut in act.cuts:
            if not cut.image_path.is_file():
                raise FileNotFoundError(f"Missing video visual asset: {cut.image_path}")

    with tempfile.TemporaryDirectory(prefix="loompulse_studio_vid_v3_") as tmp_dir:
        tmp = pathlib.Path(tmp_dir)
        log_path = tmp / "ffmpeg.log"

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

            print(f"[STUDIO-VIDEO] {act.title} ({act.wav_name}) -> {act_dur:.2f}s across {len(act.cuts)} cuts")

            total_w = sum(c.weight for c in act.cuts)
            for idx, cut in enumerate(act.cuts, start=1):
                cut_dur = act_dur * (cut.weight / total_w)
                cut_mp4 = tmp / f"act_{act.act_num:02d}_cut_{idx:02d}.mp4"
                _render_cut_video(cut, cut_dur, cut_mp4, log_path)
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

        # Restrained Swiss institutional ambient pad (-29 dB beneath Wyatt studio narration)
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

        # Burn single-line Swiss minimalist subtitles into the dedicated 64px #111111 bottom bar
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
                "[1:a]volume=1.0[vo];[2:a]volume=0.14[bg];[vo][bg]amix=inputs=2:duration=first:dropout_transition=2:normalize=0,alimiter=limit=0.92[aout]",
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
        f"[STUDIO-VIDEO-OK] {OUTPUT_MP4.name} | {v_stream['width']}x{v_stream['height']} {v_stream['codec_name']} | "
        f"audio={a_stream['codec_name']} {a_stream['sample_rate']}Hz | duration={final_dur:.2f}s | "
        f"{' | '.join(vol_lines)}"
    )
    assert int(v_stream["width"]) == 1920 and int(v_stream["height"]) == 1080
    assert final_dur >= 75.0, f"Video unexpectedly short: {final_dur:.2f}s"


if __name__ == "__main__":
    main()
