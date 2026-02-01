from fastapi import FastAPI, UploadFile, File, Form
from fastapi.responses import FileResponse, JSONResponse
import subprocess
import uuid
import os
import shutil
from celery import Celery


BASE_DIR = "/tmp/bgm_jobs"

PIPELINE_PY = "/home/supersu/smart_bgm_service/bgm_video_pipeline.py"
PYTHON_BIN = "/home/supersu/smart_bgm_service/smart_venv/bin/python3.10"

REDIS_BROKER = "redis://localhost:6379/2"
REDIS_BACKEND = "redis://localhost:6379/3"

app = FastAPI(root_path="/api/bgm")


# =================================================
# CELERY
# =================================================

celery_app = Celery(
    "smart_bgm",
    broker=REDIS_BROKER,
    backend=REDIS_BACKEND,
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    worker_prefetch_multiplier=1,
    task_acks_late=True,
    task_default_queue="bgm",   # ⭐ FORCE DEFAULT QUEUE
)


# =================================================
def run(cmd):
    subprocess.run(cmd, check=True)


# =================================================
# TASK
# =================================================
@celery_app.task(name="bgm.process")
def process_job(job_id, input_path, output_path, intent):

    try:
        run([
            PYTHON_BIN,
            PIPELINE_PY,
            input_path,
            output_path,
            intent or ""
        ])

        with open(f"{BASE_DIR}/{job_id}/status.txt", "w") as f:
            f.write("SUCCESS")

    except Exception as e:
        print("JOB FAILED:", e)
        with open(f"{BASE_DIR}/{job_id}/status.txt", "w") as f:
            f.write("FAILED")


# =================================================
# PROCESS
# =================================================
@app.post("/process")
async def process_video(
    file: UploadFile = File(...),
    intent: str = Form("")
):

    job_id = str(uuid.uuid4())

    job_dir = f"{BASE_DIR}/{job_id}"
    os.makedirs(job_dir, exist_ok=True)

    input_path = f"{job_dir}/input.mp4"
    output_path = f"{job_dir}/output.mp4"

    with open(input_path, "wb") as f:
        shutil.copyfileobj(file.file, f)

    with open(f"{job_dir}/status.txt", "w") as f:
        f.write("PROCESSING")

    # ⭐ ALWAYS send to bgm queue
    process_job.apply_async(
        args=[job_id, input_path, output_path, intent],
        queue="bgm"
    )

    return {"job_id": job_id}


# =================================================
# STATUS
# =================================================
@app.get("/status/{job_id}")
def status(job_id: str):

    status_file = f"{BASE_DIR}/{job_id}/status.txt"

    if not os.path.exists(status_file):
        return {"status": "NOT_FOUND"}

    with open(status_file) as f:
        return {"status": f.read()}


# =================================================
# DOWNLOAD
# =================================================
@app.get("/download/{job_id}")
def download(job_id: str):

    path = f"{BASE_DIR}/{job_id}/output.mp4"

    if not os.path.exists(path):
        return JSONResponse({"error": "not ready"}, status_code=404)

    return FileResponse(
        path,
        media_type="application/octet-stream",
        filename="bgm_output.mp4",
        headers={
            "Content-Disposition": "attachment; filename=bgm_output.mp4"
        }
    )

