import os, re, json, subprocess, urllib.request, urllib.parse, base64
import asyncio
import edge_tts
import gspread
from google.oauth2.service_account import Credentials

# 1. Google Sheet se pehla SCRIPT_READY episode padhein
creds_dict = json.loads(os.environ["GCP_CREDENTIALS"])
creds = Credentials.from_service_account_info(creds_dict, scopes=["https://www.googleapis.com/auth/spreadsheets"])
gc = gspread.authorize(creds)
sheet = gc.open_by_key("12AxWuEQnaY6pIX5aX-Il2UPDMz5Nmqwx8eDyNtsuXqo").sheet1
rows = sheet.get_all_values()

target_row = None
for idx in range(2, len(rows)):
    if rows[idx][4].strip() == "SCRIPT_READY":
        target_row = idx + 1
        ep_no = rows[idx][0].strip()
        raw_script = rows[idx][3].strip()
        break

if not target_row:
    print("Koi SCRIPT_READY episode nahi mila.")
    exit(0)

os.makedirs("build", exist_ok=True)
scenes = re.findall(r"\[SCENE_IMG:\s*(.*?)\]\s*\[VOICE:\s*(.*?)\]", raw_script, re.DOTALL)
print(f"{ep_no} ke {len(scenes)} scenes 1080p fast render ho rahe hain...")

# 2. Fast Studio Hindi Voice (edge-tts) + 1920x1080 HD Image + Smooth Zoom Motion
async def generate_voice(text, out_mp3):
    communicate = edge_tts.Communicate(text, voice="hi-IN-MadhurNeural", rate="+5%")
    await communicate.save(out_mp3)

clip_list = []
for i, (img_prompt, voice_text) in enumerate(scenes, start=1):
    print(f"Scene {i}/{len(scenes)} ban raha hai...")
    mp3_path = f"build/audio_{i}.mp3"
    img_path = f"build/img_{i}.jpg"
    clip_path = f"build/clip_{i}.mp4"

    # A. Crisp Hindi Documentary Voice (~2 sec per scene)
    asyncio.run(generate_voice(voice_text.strip(), mp3_path))

    # B. Full HD 1920x1080 Documentary Image
    encoded_prompt = urllib.parse.quote(img_prompt.strip() + ", cinematic lighting, realistic 35mm documentary still, 16:9")
    img_url = f"https://image.pollinations.ai/prompt/{encoded_prompt}?width=1920&height=1080&nologo=true&seed={i*101}"
    urllib.request.urlretrieve(img_url, img_path)

    # C. Smooth Ken Burns Zoom + 1080p High-Bitrate Clip
    dur = float(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", mp3_path
    ]).decode().strip())
    total_frames = int(dur * 30) + 15

    subprocess.run([
        "ffmpeg", "-y", "-loop", "1", "-i", img_path, "-i", mp3_path,
        "-vf", f"scale=1920:1080,zoompan=z='min(zoom+0.0008,1.12)':d={total_frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=1920x1080,fps=30",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-shortest", clip_path
    ], check=True)
    clip_list.append(f"file 'clip_{i}.mp4'")

# 3. Saare scenes ko jod kar final 1080p MP4 banayein
with open("build/list.txt", "w") as f:
    f.write("\n".join(clip_list))

final_filename = ep_no.replace(" ", "_") + ".mp4"
subprocess.run([
    "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "build/list.txt",
    "-c", "copy", final_filename
], check=True)

# 4. Google Drive (Apps Script Web App) par bhejein
print(f"{final_filename} ko Google Drive par bhej rahe hain...")
with open(final_filename, "rb") as vf:
    b64_data = base64.b64encode(vf.read()).decode("utf-8")

req_data = json.dumps({"fileName": final_filename, "fileBase64": b64_data}).encode("utf-8")
req = urllib.request.Request(os.environ["APPS_SCRIPT_URL"], data=req_data, headers={"Content-Type": "application/json"})
resp = urllib.request.urlopen(req).read().decode("utf-8")
