# =========================================================
# INDIANODE SMART BGM ENGINE — PRODUCTION FINAL
# Robust • Auto-analysis • Auto-duck • Auto-quality loop
# Works for:
#   ✓ speech (podcast/interview)
#   ✓ ambient/noise (wind/traffic/temple)
#   ✓ silent video
#   ✓ mixed speech + noise
#   ✓ prompt + video + audio combined
# =========================================================

import os
import sys
import uuid
import shutil
import subprocess
import torch
import torchaudio
import numpy as np
import time
import math
from pydub import AudioSegment
from faster_whisper import WhisperModel
from audiocraft.models import MusicGen
from scene_analyzer import detect_scene
# =========================================================
# CONFIG
# =========================================================

FFMPEG = "/usr/bin/ffmpeg"
SR = 48000

TARGET_MASTER = -14      # final loudness
VOICE_PRIORITY_DB = 14  # speech must be 14dB louder than music
MAX_RETRIES = 5

VIDEO_IN  = sys.argv[1]
VIDEO_OUT = sys.argv[2]
USER_PROMPT = sys.argv[3] if len(sys.argv) > 3 else ""

JOB = uuid.uuid4().hex[:8]

VOICE_WAV = f"voice_{JOB}.wav"
BGM_WAV   = f"bgm_{JOB}.wav"
MIX_WAV   = f"mix_{JOB}.wav"
TEMP_MP4  = f"temp_{JOB}.mp4"


# =========================================================
# DEVICE + MODELS
# =========================================================

device = "cuda" if torch.cuda.is_available() else "cpu"
print("🚀 Device:", device)

WHISPER = WhisperModel("medium", device=device)
MUSIC_MODEL = MusicGen.get_pretrained("facebook/musicgen-medium")

# Silero VAD (speech detection only — NOT whisper)
vad_model, utils = torch.hub.load('snakers4/silero-vad', 'silero_vad')
(get_speech_timestamps, _, read_audio, _, _) = utils


# =========================================================
# UTILS
# =========================================================

def run(cmd):
    subprocess.run(cmd, check=True)

def duration(path):
    r = subprocess.run(
        ["ffprobe","-v","error","-show_entries","format=duration",
         "-of","default=noprint_wrappers=1:nokey=1",path],
        capture_output=True,text=True)
    return float(r.stdout.strip())

def mean_db(path):
    r = subprocess.run(
        [FFMPEG,"-i",path,"-af","volumedetect","-f","null","-"],
        stderr=subprocess.PIPE,text=True)

    for line in r.stderr.splitlines():
        if "mean_volume" in line:
            return float(line.split(":")[1].replace(" dB",""))

    return -40
# ===================== NEW (ONLY ADDITION) =====================
def has_audio_stream(path):
    r = subprocess.run(
        ["ffprobe","-v","error","-select_streams","a",
         "-show_entries","stream=index",
         "-of","csv=p=0",path],
        capture_output=True,text=True)
    return bool(r.stdout.strip())
# ===============================================================
# =========================================================
# STEP 4A — FRAME EXTRACTION FOR CV
# =========================================================
def extract_frames():
    os.makedirs("frames", exist_ok=True)

    run([
        FFMPEG,
        "-y",
        "-i", VIDEO_IN,
        "-vf", "fps=0.33",   # 1 frame every 3 sec
        "frames/frame_%03d.jpg"
    ])


# =========================================================
# STEP 1 — EXTRACT AUDIO
# =========================================================

#def extract_audio():
#    run([FFMPEG,"-y","-i",VIDEO_IN,"-vn","-ac","1","-ar","16000",VOICE_WAV])
def extract_audio():

    if not has_audio_stream(VIDEO_IN):
        print("🔇 no audio stream detected → silent video")
        return

    run([FFMPEG,"-y","-i",VIDEO_IN,"-vn","-ac","1","-ar","16000",VOICE_WAV])


# =========================================================
# STEP 2 — AUDIO TYPE DETECTION (NO WHISPER HERE)
# =========================================================

def detect_audio_type():
    if not os.path.exists(VOICE_WAV):
        return "silent"

    wav = read_audio(VOICE_WAV, sampling_rate=16000)
    speech = get_speech_timestamps(wav, vad_model, sampling_rate=16000)

    total = len(wav)/16000
    speech_sec = sum((s["end"]-s["start"])/16000 for s in speech)

    ratio = speech_sec/total if total else 0

    print("🧠 speech ratio:", round(ratio,3))

    if ratio > 0.15:
        return "speech"
    if mean_db(VOICE_WAV) < -38:
        return "silent"
    return "ambient"


# =========================================================
# STEP 3 — TRANSCRIBE ONLY IF SPEECH
# =========================================================

def transcript_if_needed(audio_type):

    if audio_type != "speech":
        return ""

    segs,_ = WHISPER.transcribe(VOICE_WAV)
    text = " ".join(s.text for s in segs)[:1200]

    print("🧠 transcript extracted")
    return text


# =========================================================
# STEP 4 — VIDEO ENERGY
# =========================================================

def analyze_video_energy():

    r = subprocess.run(
        [FFMPEG,"-i",VIDEO_IN,"-vf","signalstats","-f","null","-"],
        stderr=subprocess.PIPE,text=True)

    changes = r.stderr.count("Parsed_signalstats")

    if changes < 40:
        return "calm"
    if changes < 120:
        return "medium"
    return "energetic"


# =========================================================
# STEP 5 — PROMPT BUILDER
# =========================================================

def build_prompt(audio_type, transcript, energy,scene):

    p = "Professional cinematic background score. Real instruments."

    if audio_type == "speech":
        p += " Soft supportive underscore so dialogue stays clear."

    if audio_type == "ambient":
        p += " Wide immersive emotional soundtrack."

    if audio_type == "silent":
        p += " Full rich cinematic score."

    if energy == "calm":
        p += " Slow emotional."
    elif energy == "medium":
        p += " Warm ambient."
    else:
        p += " Energetic modern percussion."

    # NEW — scene context from CV
    if scene:
        p += " Scene: " + scene + "."


    if transcript:
        p += " Context: " + transcript[:200]

    if USER_PROMPT:
        p += " Style: " + USER_PROMPT

    print("🎼 FINAL PROMPT:", p)

    return p


# =========================================================
# STEP 6 — GENERATE FULL LENGTH MUSIC
# =========================================================


def generate_music(prompt, total_sec):

    MUSIC_MODEL.set_generation_params(duration=20)

    final = None
    target_ms = int(total_sec*1000)

    print("\n🎼 ===== MUSIC GENERATION START =====")

    while final is None or len(final) < target_ms:

        loop_start = time.time()

        # ---------------- generate ----------------
        t = time.time()
        with torch.no_grad():
            wav = MUSIC_MODEL.generate([prompt])
        print(f"⏱ generate(): {time.time()-t:.2f}s")

        # ---------------- save ----------------
        t = time.time()
        torchaudio.save("tmp.wav", wav[0].cpu(), SR)
        print(f"⏱ save tmp.wav: {time.time()-t:.3f}s")

        # ---------------- load ----------------
        t = time.time()
        seg = AudioSegment.from_wav("tmp.wav")
        print(f"⏱ load wav: {time.time()-t:.3f}s")

        # ---------------- delete ----------------
        t = time.time()
        os.remove("tmp.wav")
        print(f"⏱ remove tmp: {time.time()-t:.3f}s")

        # ---------------- append ----------------
        t = time.time()
        final = seg if final is None else final.append(seg, crossfade=1000)
        print(f"⏱ append: {time.time()-t:.3f}s")

        print(f"⏱ loop total: {time.time()-loop_start:.2f}s\n")

    print("🎯 exporting final BGM...")
    t = time.time()
    final.export(BGM_WAV,"wav")
    print(f"⏱ export final: {time.time()-t:.2f}s")

    print("🎼 ===== MUSIC GENERATION END =====\n")


# =========================================================
# STEP 7 — SMART MIX + DUCKING
# =========================================================

def mix(audio_type, gain_db):

    bgm = AudioSegment.from_wav(BGM_WAV).set_frame_rate(SR).set_channels(2)

    # ================= SAFE SILENT HANDLING =================
    if audio_type == "silent" or not os.path.exists(VOICE_WAV):
        print("🔇 silent mix → bgm only")
        out = bgm.apply_gain(TARGET_MASTER - bgm.dBFS)
        out.export(MIX_WAV, "wav")
        return
    # =======================================================

    voice = AudioSegment.from_wav(VOICE_WAV).set_frame_rate(SR).set_channels(2)

    voice_db = voice.dBFS
    bgm_db   = bgm.dBFS

    print(f"🎤 voice:{voice_db:.2f}  🎵 bgm:{bgm_db:.2f}")

    # ================= FIXED PROFESSIONAL DUCKING =================
    if audio_type == "speech":

       # desired duck
       target = voice_db - VOICE_PRIORITY_DB

       # 🔥 NEW — clamp so bgm never becomes too quiet
       MIN_BGM_DB = -32   # floor so music still audible

       target = max(target, MIN_BGM_DB)

       diff = target - bgm_db

       bgm = bgm.apply_gain(diff + gain_db)

       print(f"🔽 bgm set to {target:.2f} dB  (gain {diff:.2f})")

    else:
        AMBIENT_BOOST = +4
        bgm = bgm + AMBIENT_BOOST + gain_db
    # ============================================================

    out = voice.overlay(bgm)

    out = out.apply_gain(TARGET_MASTER - out.dBFS)

    out.export(MIX_WAV, "wav")


# =========================================================
# STEP 8 — QUALITY LOOP (TRUE CHECK)
# =========================================================

def quality_loop(audio_type):

    gain = 0

    for i in range(MAX_RETRIES):

        print("🔁 attempt", i+1)

        mix(audio_type, gain)

        mix_db = mean_db(MIX_WAV)

        ok_master = -16 < mix_db < -12

        # ================= SAFE SILENT HANDLING =================
        # no voice file OR silent → only check loudness
        if audio_type == "silent" or not os.path.exists(VOICE_WAV):
            print(f"🔊 mix:{mix_db:.2f} (silent mode)")

            if ok_master:
                print("✅ mix accepted")
                return

            gain -= 2
            continue
        # =======================================================

        voice_db = AudioSegment.from_wav(VOICE_WAV).dBFS
        bgm_db   = AudioSegment.from_wav(BGM_WAV).dBFS

        diff = voice_db - bgm_db

        print(f"🔊 mix:{mix_db:.2f} diff:{diff:.2f}")

        ok_speech = diff >= 10

        if ok_master and ok_speech:
            print("✅ mix accepted")
            return

        gain -= 2

    print("⚠ using best attempt")


# =========================================================
# STEP 9 — MERGE FINAL (TEMP → FINAL)
# =========================================================

def merge():

    run([
        FFMPEG,"-y",
        "-i",VIDEO_IN,
        "-i",MIX_WAV,
        "-map","0:v",
        "-map","1:a",
        "-c:v","copy",
        "-c:a","aac","-preset","ultrafast", 
        "-b:a","192k",
        TEMP_MP4
    ])

    shutil.move(TEMP_MP4, VIDEO_OUT)


# =========================================================
# MAIN
# =========================================================

def process():

    extract_audio()

    audio_type = detect_audio_type()

    transcript = transcript_if_needed(audio_type)
    # ================= NEW CV STEP =================
    extract_frames()              # ← Step 3 runs HERE automatically
    scene = detect_scene()
    print("🖼 detected scene:", scene)
    # ==============================================
    energy = analyze_video_energy()

    prompt = build_prompt(audio_type, transcript, energy,scene)

    generate_music(prompt, duration(VIDEO_IN)+1)

    quality_loop(audio_type)

    merge()
    shutil.rmtree("frames", ignore_errors=True)  # cleanu
    print("🎉 DONE →", VIDEO_OUT)


if __name__ == "__main__":
    process()

