"""Split one genuine native capture at the documented chapter transition.
Keep the same session, profile, source SHA and visual settings in both MP4s.
"""
import json
from pathlib import Path
import subprocess
import sys

def main():
    report_path, source, output = map(Path, sys.argv[1:])
    report=json.loads(report_path.read_text())
    output.mkdir(parents=True,exist_ok=True)
    split=next((float(row["approx_video_seconds"]) for row in report.get("timeline",[]) if row["chapter"].startswith("03 •")),None)
    duration=float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",str(source)],text=True))
    if split is None or not 1<split<duration-1:
        raise RuntimeError("No verified main/workspace chapter boundary; do not label incomplete footage as two complete tours")
    sections=[("PokeMMO-Companion-Main-Window.mp4",0,split),("PokeMMO-Companion-Dynamic-Toolbar.mp4",split,duration-split)]
    for name,start,length in sections:
        subprocess.run(["ffmpeg","-hide_banner","-loglevel","error","-y","-ss",str(start),"-i",str(source),"-t",str(length),"-an","-c:v","libx264","-preset","veryfast","-crf","20","-pix_fmt","yuv420p","-movflags","+faststart",str(output/name)],check=True)
    report["video_chapters"]={"source_commit":report["source_commit"],"split_seconds":split,"original_duration_seconds":duration,"files":[{"name":name,"start_seconds":start,"duration_seconds":length} for name,start,length in sections],"source":"one continuous native recording, split at actual chapter boundary"}
    report_path.write_text(json.dumps(report,indent=2))
if __name__=="__main__":main()
