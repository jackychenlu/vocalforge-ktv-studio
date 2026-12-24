import os
import subprocess
from pathlib import Path
from typing import Callable

from services.task_result import TaskResult

PITCH_SAMPLE_RATE = 44100


def pitch_label(semitones: int) -> str:
    return f"{'升' if semitones > 0 else '降'} {abs(semitones)} key" if semitones else "原 key"


class FfmpegService:
    def __init__(
        self,
        ffmpeg_exe: Path,
        log_fn: Callable,
        subp_flags: int = 0,
        debug_log_fn: Callable | None = None,
    ):
        self.ffmpeg_exe = ffmpeg_exe
        self.log = log_fn
        self.subp_flags = subp_flags
        self.dlog = debug_log_fn if debug_log_fn is not None else lambda msg: None
        self._has_rubberband: bool | None = None

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _run(self, cmd: list[str], label: str) -> subprocess.CompletedProcess:
        """Run an FFmpeg command, capturing stderr so errors are never silently lost."""
        safe_parts = []
        for x in cmd:
            if " " in x or "=" in x or "," in x:
                safe_parts.append(f'"{x}"')
            else:
                safe_parts.append(x)
        self.dlog(f"[{label}-CMD] " + " ".join(safe_parts))

        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=self.subp_flags,
        )
        for line in result.stderr.splitlines():
            if line.strip():
                self.dlog(f"[{label}-FF ] {line}")
        self.dlog(f"[{label}-RC ] {result.returncode}")
        return result

    def _pitch_filter(self, semitones: int, voice: bool) -> str:
        """回傳接在音軌濾鏡前面的升降 key 片段（含結尾逗號）；不改速度。0 則回傳空字串。"""
        if not semitones:
            return ""
        if self._has_rubberband is None:
            self._has_rubberband = " rubberband " in self._run(
                [str(self.ffmpeg_exe), "-hide_banner", "-filters"], "FILTERS"
            ).stdout
        ratio = 2 ** (semitones / 12)
        if self._has_rubberband:
            # 保留共振峰，人聲升降 key 後才不會變成卡通音
            formant = ":formant=preserved" if voice else ""
            return f"rubberband=pitch={ratio:.6f}{formant},"
        self.log("  ⚠️ 目前的 FFmpeg 沒有 rubberband，改用較簡單的變調方式，音質會差一些。")
        return (
            f"aresample={PITCH_SAMPLE_RATE},asetrate={PITCH_SAMPLE_RATE * ratio:.0f},"
            f"aresample={PITCH_SAMPLE_RATE},atempo={1 / ratio:.6f},"
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def extract_audio(self, video_path: str, output_mp3: str) -> TaskResult:
        cmd = [
            str(self.ffmpeg_exe), "-y", "-i", str(video_path),
            "-vn", "-acodec", "libmp3lame", "-ab", "320k", str(output_mp3),
        ]
        result = self._run(cmd, "AUDIO")
        if result.returncode != 0:
            err = result.stderr.strip()[-200:]
            return TaskResult(success=False, error=err or f"exit {result.returncode}")
        return TaskResult(success=True, path=str(output_mp3))

    def merge_stems(self, stems: list[str], output: str) -> TaskResult:
        n = len(stems)
        inputs: list[str] = []
        for f in stems:
            inputs.extend(["-i", str(f)])
        filter_str = "".join(f"[{i}:a]" for i in range(n))
        # normalize=0：各音軌直接相加才是原本的音量；預設會除以音軌數，伴奏會小聲約 10 dB
        filter_str += f"amix=inputs={n}:duration=first:normalize=0,alimiter=limit=0.97:level=false[out]"
        cmd = [str(self.ffmpeg_exe), "-y"] + inputs + [
            "-filter_complex", filter_str, "-map", "[out]", "-b:a", "320k", str(output),
        ]
        result = self._run(cmd, "MERGE")
        if result.returncode != 0:
            err = result.stderr.strip()[-200:]
            return TaskResult(success=False, error=err or f"exit {result.returncode}")
        return TaskResult(success=True, path=str(output))

    def build_ktv_video(
        self,
        video: str,
        vocal: str,
        instrumental: str,
        subtitle: str | None,
        output: str,
        fmt: str,
        track_mode: str,
        vocal_mix: float,
        force_1080p: bool,
        pitch_shift: int = 0,
    ) -> TaskResult:
        vfmt = fmt.upper()
        instrumental_mix = 1.0 - vocal_mix
        vocal_pct = int(round(vocal_mix * 100))
        inst_pct = int(round(instrumental_mix * 100))

        self.log(f"🎬 正在合成 {vfmt} 伴唱帶（音軌模式：{'雙音軌' if track_mode == 'dual' else '左伴唱/右人聲'}）...")
        if track_mode == "dual":
            self.log(f"🎚️ 導唱混合比例：人聲 {vocal_pct}% / 伴奏 {inst_pct}%")
        else:
            self.log("🎚️ 目前為左伴唱／右人聲模式，混合比例設定不套用於此模式。")
        if pitch_shift:
            self.log(f"🎼 伴奏與人聲一起{pitch_label(pitch_shift)}，速度不變。")
        if force_1080p:
            self.log("🖼️ 已啟用強制等比輸出 1080p，必要時會補黑邊。")

        # Validate subtitle path
        if subtitle:
            if os.path.exists(subtitle):
                self.log(f"💬 將自動封裝 YouTube CC 字幕：{os.path.basename(subtitle)}")
                self.dlog(f"[KTV-SUB ] path={subtitle}  size={os.path.getsize(subtitle)}")
            else:
                self.dlog(f"[KTV-SUB ] subtitle path NOT FOUND, skipping: {subtitle}")
                self.log(f"  ⚠️ 字幕檔不存在，跳過封裝：{subtitle}")
                subtitle = None
        else:
            self.dlog("[KTV-SUB ] no subtitle (None)")

        missing = []
        if not os.path.exists(video):
            missing.append(f"影片檔: {os.path.basename(video)}")
        if not os.path.exists(vocal):
            missing.append(f"人聲檔: {os.path.basename(vocal)}")
        if not os.path.exists(instrumental):
            missing.append(f"伴奏檔: {os.path.basename(instrumental)}")
        if missing:
            self.log("  ❌ 合成失敗，缺少必要檔案：\n    - " + "\n    - ".join(missing))
            return TaskResult(success=False, error="missing_files")

        cmd = [str(self.ffmpeg_exe), "-y", "-i", str(video)]
        vocal_pitch = self._pitch_filter(pitch_shift, voice=True)
        inst_pitch = self._pitch_filter(pitch_shift, voice=False)
        key_title = f"，{pitch_label(pitch_shift)}" if pitch_shift else ""

        if track_mode == "lr":
            cmd += ["-i", str(instrumental), "-i", str(vocal)]
            audio_filter = (
                f"[1:a]{inst_pitch}pan=mono|c0=c0[inst_mono];"
                f"[2:a]{vocal_pitch}pan=mono|c0=c0[voc_mono];"
                "[inst_mono][voc_mono]amerge=inputs=2[lr]"
            )
            audio_maps = [
                "-map", "0:v",
                "-map", "[lr]",
                "-metadata:s:a:0", f"title=左伴唱／右人聲{key_title}",
                "-ac", "2",
            ]
        else:
            cmd += ["-i", str(vocal), "-i", str(instrumental)]
            mix = f"amix=inputs=2:duration=first:weights='{vocal_mix:.2f} {instrumental_mix:.2f}'[mix]"
            if pitch_shift:
                audio_filter = (
                    f"[1:a]{vocal_pitch}anull[voc];"
                    f"[2:a]{inst_pitch}asplit=2[inst][inst_only];"
                    f"[voc][inst]{mix}"
                )
                inst_map = "[inst_only]"
            else:
                audio_filter = f"[1:a][2:a]{mix}"
                inst_map = "2:a"
            audio_maps = [
                "-map", "0:v",
                "-map", "[mix]",
                "-map", inst_map,
                "-metadata:s:a:0", f"title=導唱 (人聲{vocal_pct}% + 伴奏{inst_pct}%{key_title})",
                "-metadata:s:a:1", f"title=伴唱 (純伴奏{key_title})",
            ]

        # Count -i flags now to get correct subtitle input index
        subtitle_input_index = sum(1 for x in cmd if x == "-i")
        self.dlog(f"[KTV-SUB ] subtitle_input_index={subtitle_input_index}  has_subtitle={bool(subtitle)}")

        if subtitle:
            cmd += ["-i", str(subtitle)]

        cmd += ["-filter_complex", audio_filter, *audio_maps, "-c:a", "aac", "-b:a", "320k"]

        if subtitle:
            cmd += [
                "-map", f"{subtitle_input_index}:0",
                "-disposition:s:0", "default",
                "-metadata:s:s:0", "title=YouTube CC",
            ]
            if vfmt == "MP4":
                cmd += ["-c:s", "mov_text"]
            else:
                cmd += ["-c:s", "srt"]

        if force_1080p:
            cmd += [
                "-vf", (
                    "scale=1920:1080:force_original_aspect_ratio=decrease,"
                    "pad=1920:1080:(ow-iw)/2:(oh-ih)/2,setsar=1"
                ),
                "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
            ]
        else:
            cmd += ["-c:v", "copy"]

        if vfmt == "MP4":
            cmd += ["-movflags", "+faststart"]

        cmd += [str(output)]

        result = self._run(cmd, "KTV")
        if result.returncode != 0:
            # Surface the last meaningful FFmpeg error line
            err_lines = [line for line in result.stderr.splitlines() if line.strip()]
            err_msg = err_lines[-1] if err_lines else f"exit code {result.returncode}"
            self.log(f"  ❌ {vfmt} 合成出錯: {err_msg[:200]}")
            return TaskResult(success=False, error=err_msg)

        self.log(f"  ✅ {vfmt} 合成完成: {os.path.basename(output)}")
        return TaskResult(success=True, path=str(output))
