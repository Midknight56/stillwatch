param([Parameter(Mandatory)][string]$OutputDir)

$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$synth = [System.Speech.Synthesis.SpeechSynthesizer]::new()
$format = [System.Speech.AudioFormat.SpeechAudioFormatInfo]::new(
    16000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,
    [System.Speech.AudioFormat.AudioChannel]::Mono)
try {
    foreach ($row in (Import-Csv -LiteralPath (Join-Path $PSScriptRoot 'sentences.csv'))) {
        if ($row.engine -ne 'windows') { continue }
        $synth.SelectVoice($row.voice)
        $synth.Rate = [int]$row.rate
        $synth.SetOutputToWaveFile((Join-Path $OutputDir ($row.id + '.wav')), $format)
        $synth.Speak($row.text)
        $synth.SetOutputToNull()
    }
} finally {
    $synth.Dispose()
}
