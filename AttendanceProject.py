from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

try:
    import face_recognition
except ImportError:
    face_recognition = None

BASE_DIR = Path(__file__).resolve().parent
IMAGE_DIR = BASE_DIR / "Images_Attendance"
ATTENDANCE_FILE = BASE_DIR / "Attendance.csv"


def load_known_faces():
    if not IMAGE_DIR.is_dir():
        raise SystemExit(
            f"Missing image directory: {IMAGE_DIR}. Add one image per person to Images_Attendance."
        )

    encodings = []
    names = []
    lbph_samples = []
    lbph_labels = []
    lbph = cv2.face.LBPHFaceRecognizer_create() if hasattr(cv2, "face") else None
    detector = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")

    for image_path in sorted(IMAGE_DIR.iterdir(), key=lambda path: path.name.lower()):
        if image_path.suffix.lower() not in {".jpg", ".jpeg", ".png", ".bmp"}:
            continue
        image = cv2.imread(str(image_path))
        if image is None:
            print(f"Skipping unreadable image: {image_path.name}")
            continue

        rgb_image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        if face_recognition is not None:
            face_encodings = face_recognition.face_encodings(rgb_image)
            if not face_encodings:
                print(f"Skipping {image_path.name}: no face detected")
                continue
            encodings.append(face_encodings[0])
            names.append(image_path.stem)
        elif lbph is not None:
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
            locations = detector.detectMultiScale(gray, 1.1, 5, minSize=(40, 40))
            if len(locations) == 0:
                print(f"Skipping {image_path.name}: no face detected")
                continue
            label = len(names)
            names.append(image_path.stem)
            for x, y, width, height in locations:
                lbph_samples.append(cv2.resize(gray[y:y + height, x:x + width], (200, 200)))
                lbph_labels.append(label)

    if face_recognition is not None:
        if not encodings:
            raise SystemExit("No usable face images found. Add clear, front-facing photos to Images_Attendance.")
        return encodings, names, None, detector

    if lbph is None:
        raise SystemExit("Install opencv-contrib-python or face-recognition to enable face matching.")
    if not lbph_samples:
        raise SystemExit("No usable face images found. Add clear, front-facing photos to Images_Attendance.")
    lbph.train(lbph_samples, np.array(lbph_labels))
    return None, names, lbph, detector


def mark_attendance(name):
    now = datetime.now()
    names = set()

    if ATTENDANCE_FILE.exists():
        with ATTENDANCE_FILE.open("r", newline="", encoding="utf-8") as file:
            for line in file:
                if line.strip():
                    names.add(line.split(",", 1)[0].strip())
    else:
        names = set()

    if name not in names:
        with ATTENDANCE_FILE.open("a", newline="", encoding="utf-8") as file:
            if ATTENDANCE_FILE.stat().st_size == 0:
                file.write("Name,Time,Date\n")
            file.write(f'{name},{now.strftime("%H:%M:%S")},{now.strftime("%d/%m/%Y")}\n')


def main():
    known_encodings, known_names, lbph, detector = load_known_faces()
    print("Known faces:", known_names)

    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        raise SystemExit("Could not open the webcam. Check camera permissions and that no other app is using it.")

    try:
        while True:
            success, image = cap.read()
            if not success:
                print("Could not read a frame from the webcam")
                break

            if face_recognition is not None:
                small_image = cv2.resize(image, (0, 0), fx=0.25, fy=0.25)
                rgb_small = cv2.cvtColor(small_image, cv2.COLOR_BGR2RGB)
                face_locations = face_recognition.face_locations(rgb_small)
                face_encodings = face_recognition.face_encodings(rgb_small, face_locations)

                for face_encoding, face_location in zip(face_encodings, face_locations):
                    distances = face_recognition.face_distance(known_encodings, face_encoding)
                    match_index = int(np.argmin(distances))

                    if distances[match_index] <= 0.5:
                        name = known_names[match_index].upper()
                        y1, x2, y2, x1 = (coordinate * 4 for coordinate in face_location)
                        cv2.rectangle(image, (x1, y1), (x2, y2), (0, 255, 0), 2)
                        cv2.rectangle(image, (x1, y2 - 35), (x2, y2), (0, 255, 0), cv2.FILLED)
                        cv2.putText(image, name, (x1 + 6, y2 - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
                        mark_attendance(name)
            else:
                gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
                locations = detector.detectMultiScale(gray, 1.1, 5, minSize=(40, 40))
                for x, y, width, height in locations:
                    sample = cv2.resize(gray[y:y + height, x:x + width], (200, 200))
                    match_index, confidence = lbph.predict(sample)
                    if confidence <= 70:
                        name = known_names[match_index].upper()
                        cv2.rectangle(image, (x, y), (x + width, y + height), (0, 255, 0), 2)
                        cv2.rectangle(image, (x, y + height - 35), (x + width, y + height), (0, 255, 0), cv2.FILLED)
                        cv2.putText(image, name, (x + 6, y + height - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
                        mark_attendance(name)

            cv2.imshow("Face Attendance (press Enter or Esc to exit)", image)
            key = cv2.waitKey(10) & 0xFF
            if key in (13, 27):
                break
    finally:
        cap.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()

