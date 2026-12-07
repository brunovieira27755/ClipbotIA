"""Clip-relative soundtrack window and speech-first FFmpeg mix."""
import math


def window(settings, duration):
    """Return actual applied seconds; omit a bed outside a shorter final clip."""
    saved=settings.get("music_mix") or {}
    if not isinstance(saved,dict):
        raise ValueError("Configuração de trilha inválida")
    start=float(saved.get("start_s",0))
    end=saved.get("end_s")
    end=float(end) if end is not None else duration
    volume=int(saved.get("volume_pct",12))
    if not (math.isfinite(start) and math.isfinite(end) and math.isfinite(duration)
            and 0<=start<90 and 5<=volume<=30):
        raise ValueError("Configuração de trilha inválida")
    stop=min(end,duration)
    if stop-start<.08:
        return None
    # Whole milliseconds keep the reported and filtered start in agreement.
    start_ms=round(start*1000)
    stop_ms=round(stop*1000)
    return {"start_s":start_ms/1000,"end_s":stop_ms/1000,"volume_pct":volume,
            "ducking":True}


def filters(voice, music_input, plan, duration, voice_channels=None):
    """Mix the looped source at the chosen time, with fades and voice ducking."""
    start,stop=plan["start_s"],plan["end_s"]
    length=stop-start
    fade_in=min(.25,length*.25)
    fade_out=min(.40,length*.30)
    delay=round(start*1000)
    if voice_channels==1:
        # Default mono-to-stereo rematrix attenuates a centered voice by 3 dB.
        voice+=",pan=stereo|FL=c0|FR=c0"
    stereo="aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo"
    return [
        voice+","+stereo+",asplit=2[voice][speech_key]",
        (f"[{music_input}:a:0]{stereo},atrim=duration={length:.3f},asetpts=N/SR/TB,"
         f"volume={plan['volume_pct']/100:.2f},afade=t=in:st=0:d={fade_in:.4f},"
         f"afade=t=out:st={length-fade_out:.4f}:d={fade_out:.4f},"
         f"adelay={delay}:all=1,apad=whole_dur={duration:.3f}[bed]"),
        "[bed][speech_key]sidechaincompress=threshold=0.028:ratio=6:attack=18:release=360:detection=rms[ducked]",
        "[voice][ducked]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.94:level=0:latency=1[audio]",
    ]
