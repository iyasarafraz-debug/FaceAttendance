import os
import hmac
import secrets
import threading
from pathlib import Path

import cv2
import numpy as np
from flask import Flask, jsonify, render_template, request
from postgrest.exceptions import APIError
from storage3.utils import StorageException
from werkzeug.utils import secure_filename

import AttendanceProject as attendance
import supabase_backend as backend

BASE_DIR = Path(__file__).resolve().parent
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp"}

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.config["MAX_CONTENT_LENGTH"] = 64 * 1024 * 1024
TEACHER_PIN = os.environ.get("TEACHER_PIN")

_face_model = None
_roster_lock = threading.Lock()
MAX_UPLOAD_COUNT = 10
MAX_IMAGE_SIZE = 8 * 1024 * 1024
MAX_IMAGE_PIXELS = 20_000_000


class ModelUnavailableError(Exception):
    pass


def get_face_model():
    global _face_model
    if _face_model is None:
        try:
            _face_model = attendance.load_known_faces(backend.get_roster_images())
        except SystemExit as error:
            raise ModelUnavailableError(str(error)) from error
    return _face_model


def get_roster():
    return backend.get_roster()


def teacher_pin_error():
    if not TEACHER_PIN:
        return jsonify(error="Teacher management is disabled. Configure TEACHER_PIN on the server."), 503
    supplied_pin = request.headers.get("X-Teacher-Pin", "").encode("utf-8")
    if not hmac.compare_digest(supplied_pin, TEACHER_PIN.encode("utf-8")):
        return jsonify(error="The teacher PIN is incorrect."), 403
    return None


def validate_enrollment_image(filename, image_bytes):
    extension = Path(filename).suffix.lower()
    if extension not in IMAGE_EXTENSIONS:
        return None, "Use a JPG, JPEG, PNG, or BMP image."
    if not image_bytes:
        return None, "The image file is empty."

    image = cv2.imdecode(np.frombuffer(image_bytes, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        return None, "The file is not a readable image."
    height, width = image.shape[:2]
    if height * width > MAX_IMAGE_PIXELS:
        return None, "The image dimensions are too large."

    if attendance.face_recognition is not None:
        rgb_image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        face_encodings = attendance.face_recognition.face_encodings(rgb_image)
        if not face_encodings:
            return None, "No face was detected. Use a clear, front-facing photo."
        if len(face_encodings) > 1:
            return None, "More than one face was detected. Upload a photo with only one person."
    else:
        gray_image = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        detector = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
        faces = detector.detectMultiScale(gray_image, 1.1, 5, minSize=(40, 40))
        if len(faces) == 0:
            return None, "No face was detected. Use a clear, front-facing photo."
        if len(faces) > 1:
            return None, "More than one face was detected. Upload a photo with only one person."
    return image, None


@app.get("/")
def index():
    return render_template("index.html")


@app.errorhandler(413)
def request_too_large(_error):
    return jsonify(error="The upload exceeds the size limit. Each image must be 8 MB or smaller."), 413


@app.errorhandler(backend.SupabaseConfigurationError)
def supabase_configuration_error(error):
    return jsonify(error=str(error)), 503


@app.errorhandler(backend.DuplicateStudentError)
def duplicate_student_error(error):
    return jsonify(error=str(error)), 409


@app.errorhandler(backend.StudentNotFoundError)
def student_not_found_error(error):
    return jsonify(error=str(error)), 409


@app.errorhandler(APIError)
def supabase_database_error(error):
    app.logger.exception("Supabase database request failed")
    return jsonify(
        error="Supabase database request failed. Check the table setup and Render logs."
    ), 502


@app.errorhandler(StorageException)
def supabase_storage_error(error):
    app.logger.exception("Supabase Storage request failed")
    return jsonify(
        error="Supabase photo storage failed. Check the private student-photos bucket and Render logs."
    ), 502


@app.get("/api/overview")
def overview():
    pin_error = teacher_pin_error()
    if pin_error:
        return pin_error

    today = backend.today()
    today_records = backend.read_attendance_records(today)
    roster = get_roster()
    return jsonify(
        date=today.strftime("%d/%m/%Y"),
        roster=roster,
        records=today_records,
        present=len(today_records),
        total=len(roster),
    )


@app.get("/api/attendance")
def attendance_records():
    pin_error = teacher_pin_error()
    if pin_error:
        return pin_error

    date_filter = request.args.get("date", "today")
    records = backend.read_attendance_records(
        backend.today() if date_filter == "today" else None
    )
    return jsonify(records=records)


@app.post("/api/attendance/reset")
def reset_attendance():
    pin_error = teacher_pin_error()
    if pin_error:
        return pin_error

    removed_count = backend.reset_today_attendance()
    return jsonify(
        removed=removed_count,
        message=f"Cleared {removed_count} attendance record(s) for today. Previous days are unchanged.",
    )


@app.post("/api/roster/upload")
def upload_roster_images():
    pin_error = teacher_pin_error()
    if pin_error:
        return pin_error

    uploads = request.files.getlist("images")
    if not uploads or all(not uploaded.filename for uploaded in uploads):
        return jsonify(error="Choose one or more student photos to upload."), 400
    if len(uploads) > MAX_UPLOAD_COUNT:
        return jsonify(error=f"Upload no more than {MAX_UPLOAD_COUNT} images at a time."), 400

    prepared = []
    seen_names = set()
    for uploaded in uploads:
        if not uploaded.filename:
            continue
        filename = secure_filename(uploaded.filename)
        if not filename or Path(filename).stem in {"", ".", ".."}:
            return jsonify(error="Each image needs a valid student name in its filename."), 400
        if Path(filename).suffix.lower() not in IMAGE_EXTENSIONS:
            return jsonify(error=f"{filename}: use a JPG, JPEG, PNG, or BMP image."), 400
        image_bytes = uploaded.read(MAX_IMAGE_SIZE + 1)
        if len(image_bytes) > MAX_IMAGE_SIZE:
            return jsonify(error=f"{filename}: image files must be 8 MB or smaller."), 413
        _, validation_error = validate_enrollment_image(filename, image_bytes)
        if validation_error:
            return jsonify(error=f"{filename}: {validation_error}"), 422

        name_key = Path(filename).stem.casefold()
        if name_key in seen_names:
            return jsonify(error=f"More than one selected image has the name “{Path(filename).stem}”."), 409
        seen_names.add(name_key)
        prepared.append((filename, image_bytes))

    if not prepared:
        return jsonify(error="Choose one or more student photos to upload."), 400

    with _roster_lock:
        added = backend.add_students(
            [(Path(filename).stem, filename, image_bytes) for filename, image_bytes in prepared]
        )

    global _face_model
    _face_model = None
    return jsonify(
        added=added,
        roster=get_roster(),
        message=f"Added {len(added)} student photo(s) to the roster.",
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

    marked = backend.mark_attendance(matched_name)
    return jsonify(
        matched=True,
        name=matched_name,
        marked=marked,
        message="Attendance marked." if marked else "You're already marked present today.",
        confidence=round(float(confidence), 3),
    )


if __name__ == "__main__":
    app.run(host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "5001")), debug=False)
