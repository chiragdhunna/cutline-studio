param([string]$Output = '.cutline/demo-voice')
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$folder = New-Item -ItemType Directory -Force -Path $Output
$lines = @(
    'The best part of this climb is the moment the road goes quiet.',
    'We left before sunrise, with one bottle and no idea how cold it was.',
    'After the last switchback, the whole valley opened up beneath us.',
    'On the descent, all I could hear was the wind and the freewheel.'
)
$voice = [System.Speech.Synthesis.SpeechSynthesizer]::new()
try {
    $voice.SelectVoice('Microsoft David Desktop')
    $voice.Rate = -1
    for ($i = 0; $i -lt $lines.Length; $i++) {
        $voice.SetOutputToWaveFile((Join-Path $folder.FullName "$($i + 1).wav"))
        $voice.Speak($lines[$i])
        $voice.SetOutputToNull()
    }
} finally {
    $voice.Dispose()
}
