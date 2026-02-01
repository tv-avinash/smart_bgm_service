from celery_app import celery_app
import subprocess
import os

BASE_DIR = os.path.dirname(__file__)
PYTHON = os.path.join(BASE_DIR, "smart_venv/bin/python3.10")
PIPELINE = os.path.join(BASE_DIR, "bgm_video_pipeline.py")


@celery_app.task(name="bgm.process")
def process_video_task(input_path, output_path):
    subprocess.run(
        [PYTHON, PIPELINE, input_path, output_path],
        check=True
    )
    return output_path

