import os, re, time, base64, subprocess, urllib.parse, requests
import pandas as pd
from PIL import Image
from io import BytesIO
from gtts import gTTS

SHEET_ID = "12AxWuEQnaY6pIX5aX-Il2UPDMz5Nmqwx8eDyNtsuXqo"
VOICE_FILE_ID = "1nS16o_D1xAxVS3QMzLnYACnBtktxbfyF"
WEB_APP_URL = os.environ["APPS_SCRIPT_URL"]

print("1. Sheet padh rahe hain...")
df = pd.read_csv(f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/export?format=csv")
df.columns = [c.strip() for c in df.columns]
ready_rows = df[df["Status"].astype(str).str.strip().str.upper() == "SCRIPT_READY"]
print(f"SCRIPT_READY rows mili: {len(ready_rows)}")

if len(ready_rows) == 0:
    print("Koi SCRIPT_READY row nahi mili!")
    exit(0)

print("2. Voice sample download ho rahi hai...")
session = requests.Session()
voice_resp = session.get(f"https://drive.usercontent.google.com/download?id={VOICE_FILE_ID}&export=download&confirm=t", timeout=60)
with open("raw_voice.wav", "wb") as f:
    f.write(voice_resp.content)

subprocess.run([
    "ffmpeg", "-y", "-i", "raw_voice.wav", "-t", "10",
    "-af", "highpass=f=85,lowpass=f=7800,afftdn=nf=-28,loudnorm",
    "-ac", "1", "-ar", "22050", "clean_ref.wav"
], check=True)

def download_scene_image(desc, seed_val, out_path):
    prompt = urllib.parse.quote(f"Cinematic documentary realistic photography, Indian heritage, dramatic lighting, no faces: {desc}")
    url = f"https://image.pollinations.ai/prompt/{prompt}?width=1280&height=768&nologo=true&seed={seed_val}"
    for attempt in range(3):
        try:
            r = requests.get(url, timeout=45)
            if r.status_code == 200 and "image" in r.headers.get("Content-Type", ""):
                im = Image.open(BytesIO(r.content)).convert("RGB")
                im = im.crop((0, 0, im.width, im.height - 48))
                im.save(out_path, "JPEG", quality=95)
                return
        except Exception as e:
            print(f"Image retry {attempt+1}: {e}")
            time.sleep(3)
    Image.new("RGB", (1280, 720), (20, 24, 32)).save(out_path, "JPEG", quality=90)

for _, row in ready_rows.iterrows():
    ep_no = str(row["Episode NO"]).strip().replace(" ", "_")
    raw_script = str(row["Full_Script"]).strip().replace("**", "")
    print(f"3. Video banana shuru: {ep_no}")

    pairs = re.findall(r'\[SCENE_IMG:\s*(.*?)\]\s*\[VOICE:\s*(.*?)\]', raw_script, re.DOTALL)
    if not pairs:
        sents = [x.strip() for x in re.split(r'(?<=[.!?।])\s+', raw_script) if x.strip()]
        pairs = [(sents[i][:150], " ".join(sents[i:i+3])) for i in range(0, len(sents), 3)]

    print(f"Total scenes mile: {len(pairs)}")
    clips = []
    for i, (img_desc, voice_line) in enumerate(pairs):
        clean_text = re.sub(r'\[.*?\]', '', voice_line).strip()
        if not clean_text:
            continue
        print(f"Scene {i+1}/{len(pairs)} render ho raha hai...")

        base_mp3, final_wav, part_img, part_mp4 = f"base_{i}.mp3", f"voice_{i}.wav", f"img_{i}.jpg", f"clip_{i}.mp4"

        gTTS(text=clean_text, lang="hi", slow=False).save(base_mp3)

        os.makedirs(f"vc_{i}", exist_ok=True)
        subprocess.run([
            "python", "seed-vc/inference.py", "--source", base_mp3, "--target", "clean_ref.wav",
            "--output", f"vc_{i}", "--diffusion-steps", "3", "--length-adjust", "1.0", "--inference-cfg-rate", "0.7"
        ], check=True)

        vc_wav = [f"vc_{i}/{fn}" for fn in os.listdir(f"vc_{i}") if fn.endswith(".wav")][0]
        subprocess.run(["ffmpeg", "-y", "-i", vc_wav, "-af", "highpass=f=80,afftdn=nf=-25,loudnorm", "-ar", "44100", "-ac", "2", final_wav], check=True)

        dur = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", final_wav]).decode().strip())
        frames = int(dur * 25) + 5

        download_scene_image(img_desc, i + 100, part_img)

        subprocess.run([
            "ffmpeg", "-y", "-loop", "1", "-framerate", "25", "-i", part_img, "-i", final_wav,
            "-vf", f"scale=1920:1080,zoompan=z='1.0+0.10*(on/{frames})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1280x720:fps=25,format=yuv420p",
            "-c:v", "libx264", "-profile:v", "main", "-r", "25", "-preset", "fast",
            "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2", "-shortest", part_mp4
        ], check=True)
        clips.append(part_mp4)

    with open("clips.txt", "w") as f:
        for c in clips:
            f.write(f"file '{c}'\n")

    out_mp4 = f"{ep_no}.mp4"
    subprocess.run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "clips.txt",
        "-c:v", "libx264", "-profile:v", "main", "-pix_fmt", "yuv420p", "-r", "25",
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2", "-movflags", "+faststart", out_mp4
    ], check=True)

    print(f"4. {out_mp4} ko Google Drive par bhej rahe hain...")
    with open(out_mp4, "rb") as vf:
        b64_video = base64.b64encode(vf.read()).decode("utf-8")

    resp = requests.post(WEB_APP_URL, json={"fileName": out_mp4, "fileBase64": b64_video}, timeout=120)
    print(f"Upload Response for {out_mp4}: {resp.text[:300]}")
