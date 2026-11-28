"""글 읽기(기본 목소리): 윈도우에 들어 있는 음성(한국어는 Microsoft Heami). 인터넷·받을 것 없음.

PowerShell 의 System.Speech 로 16kHz 모노 WAV 를 만든다. 글은 파일로 넘겨(따옴표·특수 문자 걱정 없음) 읽는다.
보이스 모델로 바꿀 때는 이 소리를 core/voice.convert 에 넣는다.
"""

from __future__ import annotations

import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

_LIST = r"""
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$s.GetInstalledVoices() | Where-Object { $_.Enabled } | ForEach-Object { $_.VoiceInfo.Name + "`t" + $_.VoiceInfo.Culture.Name }
"""

_SPEAK = r"""
param([string]$TextFile, [string]$OutFile, [string]$Voice, [int]$Rate)
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
if ($Voice) { $s.SelectVoice($Voice) }
$s.Rate = $Rate
$fmt = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
$s.SetOutputToWaveFile($OutFile, $fmt)
$s.Speak([System.IO.File]::ReadAllText($TextFile, [System.Text.Encoding]::UTF8))
$s.Dispose()
"""


def _ps(script: str, args: list[str], timeout: float = 600) -> subprocess.CompletedProcess:
    with tempfile.TemporaryDirectory(prefix="mh-tts-") as tmp:
        ps1 = Path(tmp) / "run.ps1"
        ps1.write_text(script, encoding="utf-8-sig")
        return subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps1), *args],
                              capture_output=True, timeout=timeout, creationflags=_NO_WINDOW)


def voices() -> list[dict]:
    """[{"name": "Microsoft Heami Desktop", "lang": "ko-KR"}, ...] 한국어가 먼저"""
    r = _ps(_LIST, [], timeout=30)
    out = []
    for line in r.stdout.decode("utf-8", "replace").splitlines():
        if "\t" in line:
            name, lang = line.strip().split("\t", 1)
            out.append({"name": name, "lang": lang})
    return sorted(out, key=lambda v: (not v["lang"].startswith("ko"), v["name"]))


def speak(text: str, voice: str = "", rate: int = 0) -> np.ndarray:
    """글 → 16kHz 모노 float32. rate: -10(느림)~10(빠름)"""
    with tempfile.TemporaryDirectory(prefix="mh-tts-") as tmp:
        txt, wav = Path(tmp) / "text.txt", Path(tmp) / "out.wav"
        txt.write_text(text, encoding="utf-8")
        r = _ps(_SPEAK, ["-TextFile", str(txt), "-OutFile", str(wav), "-Voice", voice, "-Rate", str(int(rate))])
        if r.returncode != 0 or not wav.is_file():
            raise RuntimeError(r.stderr.decode("utf-8", "replace")[-400:])
        with wave.open(str(wav)) as w:
            data = np.frombuffer(w.readframes(w.getnframes()), np.int16)
    return data.astype(np.float32) / 32768.0
