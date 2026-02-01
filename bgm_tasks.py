from celery_app import celery_app
from bgm_video_pipeline import process   # import directly

@celery_app.task(name="bgm.process")
def process_video_task(input_path, output_path):
    return process(input_path, output_path)

