from pathlib import Path

import cv2

try:
    import face_recognition
except ImportError:
    face_recognition = None

BASE_DIR = Path(__file__).resolve().parent
IMAGE_DIR = BASE_DIR / "Images_Attendance"


def load_face(image_name):
    image_path = IMAGE_DIR / image_name
    if not image_path.is_file():
        raise SystemExit(f"Missing test image: {image_path}")

    image_rgb = face_recognition.load_image_file(str(image_path))
    locations = face_recognition.face_locations(image_rgb)
    encodings = face_recognition.face_encodings(image_rgb, locations)
    if not locations or not encodings:
        raise SystemExit(f"No face detected in {image_path.name}")
    return image_rgb, locations[0], encodings[0]


def main():
    if face_recognition is None:
        raise SystemExit(
            "Missing dependency 'face_recognition'. Install it with: "
            "python3 -m pip install -r requirements.txt"
        )

    known_image, known_location, known_encoding = load_face("modi-image-for-InUth.jpg")
    test_image, test_location, test_encoding = load_face("narendra-modi.jpg")

    for image, location in ((known_image, known_location), (test_image, test_location)):
        top, right, bottom, left = location
        cv2.rectangle(image, (left, top), (right, bottom), (155, 0, 255), 2)

    result = face_recognition.compare_faces([known_encoding], test_encoding)[0]
    distance = face_recognition.face_distance([known_encoding], test_encoding)[0]
    print("Match:", result, "Distance:", round(float(distance), 2))

    cv2.putText(
        test_image,
        f"{result} {round(float(distance), 2)}",
        (50, 50),
        cv2.FONT_HERSHEY_SIMPLEX,
        1,
        (0, 0, 255),
        2,
    )

    cv2.imshow("known", cv2.cvtColor(known_image, cv2.COLOR_RGB2BGR))
    cv2.imshow("test", cv2.cvtColor(test_image, cv2.COLOR_RGB2BGR))
    cv2.waitKey(0)
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
