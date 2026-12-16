"""Optional final-mix processing for the continuous editorial pilot."""
import re
import subprocess

# Leave headroom for the AAC encode. The measured dBTP is the decoded output,
# not the limiter setting or the isolated voice channel.
_FINAL_NORMALIZE = "loudnorm=I=-16:TP=-1.9:LRA=11,aresample=48000"


def final_mix_graph(voice, bed, normalize):
    """Build a fixed FFmpeg graph. The existing soundtrack window owns its gain/timing."""
    if not bed:
        filters = ",highpass=f=65," + _FINAL_NORMALIZE if normalize else ""
        return [voice + filters + "[audio]"]
    voice_filters = ",highpass=f=65" if normalize else ""
    graph = [
        voice + voice_filters + ",asplit=2[program_voice][duck_key]",
        bed.removesuffix("[bed]") + ",apad[bed]",
        "[bed][duck_key]sidechaincompress=threshold=0.025:ratio=3:"
        "attack=25:release=280:detection=rms[ducked_bed]",
    ]
    tail = _FINAL_NORMALIZE if normalize else "alimiter=limit=0.94:level=false:latency=true"
    graph.append("[program_voice][ducked_bed]amix=inputs=2:duration=first:normalize=0,"
                 + tail + "[audio]")
    return graph


def measure_final_audio(path):
    """Best-effort decoded AAC EBU R128 measurements; never make a valid export fail."""
    try:
        proc = subprocess.run(
            ["ffmpeg", "-nostdin", "-hide_banner", "-i", str(path), "-map", "0:a:0",
             "-vn", "-af", "ebur128=peak=true:framelog=verbose", "-f", "null", "-"],
            capture_output=True, text=True, check=True, timeout=35,
        )
        summary = proc.stderr.rsplit("Summary:", 1)[-1]
        loudness = re.search(r"Integrated loudness:\s+I:\s*(-?\d+(?:\.\d+)?)\s+LUFS", summary)
        peak = re.search(r"True peak:\s+Peak:\s*(-?\d+(?:\.\d+)?)\s+dBFS", summary)
        if loudness and peak:
            return {"integrated_lufs": float(loudness.group(1)), "true_peak_dbtp": float(peak.group(1))}
    except (OSError, subprocess.SubprocessError):
        pass
    return None
