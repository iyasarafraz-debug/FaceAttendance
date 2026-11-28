

# Deploy Rollcall

## Render

1. Push this project to a GitHub repository that you control. Do not commit `Images_Attendance/`, `Attendance.csv`, or `Attendance.json`; they contain biometric or attendance data.
2. In Render, choose **New → Blueprint**, select the repository, and apply the included `render.yaml`.
3. When prompted, set `TEACHER_PIN` to a long, unique secret. Render generates `SECRET_KEY`. Keep both values private.
4. Wait for the build and deploy to finish. Render shows the public `https://…onrender.com` address in the service dashboard.
5. Before using check-in, open the teacher Overview and use **Add students to the roster** to upload photos directly to `/tmp/rollcall-data/Images_Attendance/`. Upload up to 10 clear, front-facing `.jpg`, `.jpeg`, `.png`, or `.bmp` images at a time; each filename (without extension) becomes the roster name. The teacher PIN is required. Names already on the roster cannot be uploaded again; choose a different filename for another student. Do not upload student photos to the Git repository.
6. Open the public HTTPS address, allow camera access, and test with an enrolled student. Check that the teacher view reports the expected roster and attendance.

The included Blueprint uses a free Render web service and stores files under `/tmp/rollcall-data`. This is suitable for a small demo roster, but the free service can sleep and its temporary filesystem can be cleared on restart or deploy. Uploaded photos and attendance records may disappear; download or otherwise back up any data you need to keep. For reliable long-term attendance, use a persistent disk or an external database/object store.

The deployment uses OpenCV's LBPH face recognizer with the headless OpenCV wheel. This avoids compiling the `dlib` dependency used by `face-recognition`, which can exceed Render's build memory limit. LBPH is less robust than `face-recognition` embeddings: use consistent, clear, front-facing enrollment photos and test recognition with your class before relying on attendance.

Image uploads and the teacher reset action require the configured PIN. The teacher dashboard itself contains student names and attendance records, so restrict the service behind an organization login/access gateway before using real student data. Face matching is not liveness detection and can be fooled by a photo; do not treat it as strong identity verification.

For local development, run `TEACHER_PIN='your-local-pin' python3 app.py` and open `http://127.0.0.1:5001`. Set `PORT` to use another port. The local attendance files are kept beside the project unless `ATTENDANCE_DATA_DIR` is set.
