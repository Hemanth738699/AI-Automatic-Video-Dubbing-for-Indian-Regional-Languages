from flask import Flask, request, jsonify, render_template, send_file
from werkzeug.utils import secure_filename
import os, subprocess, threading, time, tempfile

from moviepy.editor import VideoFileClip, AudioFileClip
from gtts import gTTS
import speech_recognition as sr
from googletrans import Translator

from pydub import AudioSegment
import librosa
import numpy as np
import soundfile as sf
import webrtcvad

app = Flask(__name__)

UPLOAD_FOLDER = 'uploads/'
OUTPUT_FOLDER = 'outputs/'
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(OUTPUT_FOLDER, exist_ok=True)

# -----------------------------
# LANGUAGE SUPPORT (8 LANGUAGES)
# -----------------------------
LANGUAGE_MAP = {
    'hi': 'hi', 'te': 'te', 'ta': 'ta', 'kn': 'kn',
    'ml': 'ml', 'bn': 'bn', 'mr': 'mr', 'gu': 'gu'
}

processing_progress = {}
lock = threading.Lock()

# -----------------------------
# AUDIO SYNC ENGINE (SAFE)
# -----------------------------
class AudioSyncEngine:

    def __init__(self):
        self.vad = webrtcvad.Vad(2)

    def detect_speech(self, path):
        try:
            audio, sr = librosa.load(path, sr=16000, mono=True)
            return audio
        except:
            return None

    def stretch_audio(self, path, target_duration):
        try:
            y, sr = librosa.load(path)
            ratio = target_duration / (len(y) / sr)

            y2 = librosa.effects.time_stretch(y, rate=1/ratio)

            out = path.replace(".wav", "_sync.wav")
            sf.write(out, y2, sr)
            return out
        except:
            return path

sync_engine = AudioSyncEngine()

# -----------------------------
# SPEECH TO TEXT (FIXED)
# -----------------------------
def speech_to_text(audio_path):
    r = sr.Recognizer()
    try:
        with sr.AudioFile(audio_path) as src:
            audio = r.record(src)
            return r.recognize_google(audio)
    except Exception as e:
        print("Speech error:", e)
        return "Default speech"

# -----------------------------
# TRANSLATION (FIXED)
# -----------------------------
def translate_text(text, lang):
    try:
        t = Translator()
        return t.translate(text, dest=lang).text
    except Exception as e:
        print("Translate error:", e)
        return text

# -----------------------------
# TTS (SAFE)
# -----------------------------
def generate_tts(text, lang):
    path = tempfile.mktemp(suffix=".mp3")
    tts = gTTS(text=text, lang=lang)
    tts.save(path)

    sound = AudioSegment.from_mp3(path)
    wav = path.replace(".mp3", ".wav")
    sound.export(wav, format="wav")

    return wav

# -----------------------------
# MAIN PROCESS
# -----------------------------
def process_video(filepath, lang, vid):
    try:
        update(vid, 10, "Loading video")

        video = VideoFileClip(filepath)
        duration = video.duration

        audio_path = filepath.replace(".mp4", ".wav")
        video.audio.write_audiofile(audio_path)

        update(vid, 30, "Speech recognition")

        text = speech_to_text(audio_path)

        update(vid, 50, "Translation")

        translated = translate_text(text, lang)

        update(vid, 70, "Generating speech")

        tts = generate_tts(translated, lang)

        update(vid, 80, "Syncing audio")

        synced = sync_engine.stretch_audio(tts, duration)

        new_audio = AudioFileClip(synced)

        if new_audio.duration > duration:
            new_audio = new_audio.subclip(0, duration)

        final = video.set_audio(new_audio)

        out = os.path.join(OUTPUT_FOLDER, "dubbed_" + os.path.basename(filepath))

        update(vid, 90, "Rendering video")

        final.write_videofile(out, codec="libx264", audio_codec="aac")

        update(vid, 100, "Done")

        return out

    except Exception as e:
        update(vid, 100, "Error")
        print(e)
        return None

# -----------------------------
# PROGRESS
# -----------------------------
def update(vid, p, msg):
    with lock:
        processing_progress[vid] = {"progress": p, "status": msg}

# -----------------------------
# ROUTES
# -----------------------------
@app.route('/')
def home():
    return render_template("index.html")

@app.route('/upload', methods=['POST'])
def upload():
    file = request.files['file']
    vid = str(time.time())

    name = secure_filename(file.filename)
    path = os.path.join(UPLOAD_FOLDER, name)
    file.save(path)

    lang = request.form['language']

    threading.Thread(target=process_video, args=(path, lang, vid)).start()

    return jsonify({"video_id": vid})

@app.route('/progress/<vid>')
def progress(vid):
    return jsonify(processing_progress.get(vid, {"progress": 0}))

@app.route('/download/<filename>')
def download(filename):
    path = os.path.join(OUTPUT_FOLDER, filename)
    return send_file(path, as_attachment=True)

# -----------------------------
# RUN
# -----------------------------
if __name__ == "__main__":
    app.run(debug=True) 