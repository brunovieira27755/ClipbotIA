"""Exercise Faster-Whisper audio decoding without weights, network, or customer data."""
import math
import struct
import subprocess
import tempfile
import wave
from pathlib import Path

from faster_whisper.audio import decode_audio


def main():
    with tempfile.TemporaryDirectory(prefix="rabbit_worker_audio_") as tmp:
        wav_path = Path(tmp) / "signal.wav"
        aac_path = Path(tmp) / "signal.m4a"
        input_rate = 22050
        with wave.open(str(wav_path), "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(input_rate)
            wav.writeframes(b"".join(
                struct.pack("<h", round(10000 * math.sin(2 * math.pi * 440 * i / input_rate)))
                for i in range(input_rate)
            ))
        subprocess.run(
            ["ffmpeg", "-v", "error", "-nostdin", "-i", str(wav_path),
             "-c:a", "aac", "-b:a", "48k", str(aac_path)],
            check=True, timeout=30,
        )
        for signal in (wav_path, aac_path):
            decoded = decode_audio(str(signal), sampling_rate=16000)
            # Resampling/container buffering can add a small number of samples.
            if not (15000 <= len(decoded) <= 17000 and abs(decoded).max() > 0.05):
                raise RuntimeError("Faster-Whisper não decodificou o sinal de teste esperado")
        print("Faster-Whisper offline decode verified: WAV and AAC, mono 16 kHz.")


if __name__ == "__main__":
    main()
