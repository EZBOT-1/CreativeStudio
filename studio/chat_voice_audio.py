"""Synthesize a short reply using the installed Windows speech voices."""
import base64
import os
from pathlib import Path
import subprocess
import tempfile
import wave


SCRIPT = """
$ErrorActionPreference = 'Stop'
[Console]::InputEncoding = [System.Text.UTF8Encoding]::new($false)
$words = [Console]::In.ReadToEnd()
Add-Type -AssemblyName System.Speech
$speaker = [System.Speech.Synthesis.SpeechSynthesizer]::new()
try {
    $language = $speaker.Voice.Culture.TwoLetterISOLanguageName
    $voices = @($speaker.GetInstalledVoices() | Where-Object {
        $_.Enabled -and $_.VoiceInfo.Culture.TwoLetterISOLanguageName -eq $language
    })
    $preferred = $voices | Where-Object { $_.VoiceInfo.Name -match 'Zira|Aria|Jenny|Sonia' } | Select-Object -First 1
    if ($preferred) {
        try { $speaker.SelectVoice($preferred.VoiceInfo.Name) } catch {}
    }
    $speaker.Rate = 1
    $speaker.SetOutputToWaveFile($env:CREATIVE_VOICE_OUTPUT)
    $speaker.Speak($words)
} finally {
    $speaker.Dispose()
}
"""


def reply_audio(text):
    if not isinstance(text, str) or not text.strip() or len(text)>1200:
        raise ValueError('Speak a reply between 1 and 1,200 characters.')
    if os.name != 'nt':
        raise RuntimeError('Spoken replies require an installed Windows speech voice.')
    shell = Path(os.environ.get('WINDIR', r'C:\Windows'))/'System32/WindowsPowerShell/v1.0/powershell.exe'
    with tempfile.TemporaryDirectory(prefix='creative-studio-voice-') as folder:
        output = Path(folder)/'reply.wav'
        try:
            result = subprocess.run([shell, '-NoProfile', '-NonInteractive', '-Command', SCRIPT],
                input=text.encode('utf-8'), capture_output=True, timeout=25,
                env={**os.environ, 'CREATIVE_VOICE_OUTPUT': str(output)}, creationflags=subprocess.CREATE_NO_WINDOW)
        except subprocess.TimeoutExpired as error:
            raise RuntimeError('Windows speech synthesis timed out.') from error
        if result.returncode or not output.is_file():
            raise RuntimeError('Install a Windows speech voice in Settings to hear replies.')
        with wave.open(str(output), 'rb') as audio:
            if audio.getnframes() < 100:
                raise RuntimeError('Windows did not return playable speech.')
        return base64.b64encode(output.read_bytes()).decode('ascii')
