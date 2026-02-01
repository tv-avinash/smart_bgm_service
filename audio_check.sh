#!/bin/bash
# ======================================================
# INDIANODE AUDIO QA TOOL
# One-command audio health check
# ======================================================

JOB=$1

VOICE="voice_${JOB}.wav"
BGM="bgm_${JOB}.wav"
MIX="mix_${JOB}.wav"

echo ""
echo "==========================================="
echo "🔍 INDIANODE AUDIO QUALITY CHECK"
echo "JOB: $JOB"
echo "==========================================="

echo ""
echo "📏 DURATIONS"
echo "-------------------------------------------"
ffprobe -v quiet -show_entries format=duration -of csv=p=0 "$VOICE"
ffprobe -v quiet -show_entries format=duration -of csv=p=0 "$BGM"
ffprobe -v quiet -show_entries format=duration -of csv=p=0 "$MIX"

echo ""
echo "🎤 VOICE LOUDNESS"
echo "-------------------------------------------"
ffmpeg -i "$VOICE" -af volumedetect -f null - 2>&1 | grep -E "mean_volume|max_volume"

echo ""
echo "🎵 BGM LOUDNESS"
echo "-------------------------------------------"
ffmpeg -i "$BGM" -af volumedetect -f null - 2>&1 | grep -E "mean_volume|max_volume"

echo ""
echo "🎧 FINAL MIX LOUDNESS"
echo "-------------------------------------------"
ffmpeg -i "$MIX" -af volumedetect -f null - 2>&1 | grep -E "mean_volume|max_volume"

echo ""
echo "🔇 SILENCE CHECK (should be NONE)"
echo "-------------------------------------------"
ffmpeg -i "$MIX" -af silencedetect=noise=-40dB:d=2 -f null - 2>&1 | grep silence

echo ""
echo "📊 LAST 5s CHECK (music present?)"
echo "-------------------------------------------"
ffmpeg -sseof -5 -i "$MIX" -af volumedetect -f null - 2>&1 | grep mean_volume

echo ""
echo "📈 GENERATING WAVEFORMS..."
echo "-------------------------------------------"
ffmpeg -y -i "$VOICE" -filter_complex showwavespic=s=1600x250 -frames:v 1 voice_wave.png -update 1 >/dev/null 2>&1
ffmpeg -y -i "$BGM"   -filter_complex showwavespic=s=1600x250 -frames:v 1 bgm_wave.png   -update 1 >/dev/null 2>&1
ffmpeg -y -i "$MIX"   -filter_complex showwavespic=s=1600x250 -frames:v 1 mix_wave.png   -update 1 >/dev/null 2>&1

echo ""
echo "✅ Waveforms saved:"
echo "   voice_wave.png"
echo "   bgm_wave.png"
echo "   mix_wave.png"

echo ""
echo "==========================================="
echo "✅ AUDIO TEST COMPLETE"
echo "==========================================="
