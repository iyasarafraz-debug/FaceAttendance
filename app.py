import os
import hmac
import secrets
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
from flask import Flask, jsonify, render_template, request, session

import AttendanceProject as attendance

BASE_DIR = Path(__file__).resolve().parent
IMAGE_DIR = attendance.IMAGE_DIR
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp"}

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
TEACHER_PIN = os.environ.get("TEACHER_PIN")

_face_model = None


class ModelUnavailableError(Exception):
    pass


def get_face_model():
    global _face_model
    if _face_model is None:
        try:
            _face_model = attendance.load_known_faces()
        except SystemExit as error:
            raise ModelUnavailableError(str(error)) from error
    return _face_model


def read_attendance():
    return attendance.read_attendance_records()


def get_roster():
    if not IMAGE_DIR.is_dir():
        return []
    return sorted(
        (path.stem for path in IMAGE_DIR.iterdir() if path.suffix.lower() in IMAGE_EXTENSIONS),
        key=str.casefold,
    )


@app.get("/")
def index():
    return render_template("index.html")


@app.errorhandler(413)
def request_too_large(_error):
    return jsonify(error="The camera image is too large. Please try again."), 413


@app.get("/api/overview")
def overview():
    today = datetime.now().strftime("%d/%m/%Y")
    today_records = [row for row in read_attendance() if row["date"] == today]
    return jsonify(
        date=today,
        roster=get_roster(),
        records=today_records,
        present=len(today_records),
        total=len(get_roster()),
    )


@app.get("/api/attendance")
def attendance_records():
    date_filter = request.args.get("date", "today")
    records = read_attendance()
    if date_filter == "today":
        today = datetime.now().strftime("%d/%m/%Y")
        records = [row for row in records if row["date"] == today]
    return jsonify(records=records)


@app.post("/api/attendance/reset")
def reset_attendance():
    if not TEACHER_PIN:
        return jsonify(error="Teacher reset is disabled. Configure TEACHER_PIN on the server."), 503
    supplied_pin = request.headers.get("X-Teacher-Pin", "").encode("utf-8")
    if not hmac.compare_digest(supplied_pin, TEACHER_PIN.encode("utf-8")):
        return jsonify(error="The teacher PIN is incorrect."), 403

    removed_count = attendance.reset_today_attendance()
    return jsonify(
        removed=removed_count,
        message=f"Cleared {removed_count} attendance record(s) for today. Previous days are unchanged.",
    )


@app.post("/api/recognize")
def recognize():
    uploaded_image = request.files.get("image")
    if uploaded_image is None:
        return jsonify(error="Choose a camera frame to check in."), 400

    image_bytes = np.frombuffer(uploaded_image.read(), dtype=np.uint8)
    if image_bytes.size == 0:
        return jsonify(error="The camera frame is empty. Please try again."), 400
    image = cv2.imdecode(image_bytes, cv2.IMREAD_COLOR)
    if image is None:
        return jsonify(error="The camera frame could not be read. Please try again."), 400

    try:
        known_encodings, known_names, lbph, detector = get_face_model()
    except ModelUnavailableError as error:
        return jsonify(error=str(error)), 503

    matched_name = None
    confidence = None
    if attendance.face_recognition is not None:
        rgb_image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        locations = attendance.face_recognition.face_locations(rgb_image)
        encodings = attendance.face_recognition.face_encodings(rgb_image, locations)
        if not encodings:
            return jsonify(error="No face detected. Center your face and try again."), 422

        distances = attendance.face_recognition.face_distance(known_encodings, encodings[0])
        best_match = int(np.argmin(distances))
        confidence = float(distances[best_match])
        if confidence <= 0.5:
            matched_name = known_names[best_match]
    else:
        gray_image = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        locations = detector.detectMultiScale(gray_image, 1.1, 5, minSize=(40, 40))
        if len(locations) == 0:
            return jsonify(error="No face detected. Center your face and try again."), 422

        predictions = []
        for x, y, width, height in locations:
            sample = cv2.resize(gray_image[y:y + height, x:x + width], (200, 200))
            label, score = lbph.predict(sample)
            predictions.append((label, score))
        best_match, confidence = min(predictions, key=lambda prediction: prediction[1])
        if confidence <= 70:
            matched_name = known_names[best_match]

    if matched_name is None:
        return jsonify(matched=False, message="We couldn't match that face to the class roster. Try again in good lighting.")

    marked = attendance.mark_attendance(matched_name)
    return jsonify(
        matched=True,
        name=matched_name,
        marked=marked,
        message="Attendance marked." if marked else "You're already marked present today.",
        confidence=round(float(confidence), 3),
    )


if __name__ == "__main__":
    app.run(host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "5001")), debug=False)
