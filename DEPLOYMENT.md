# Deploy Rollcall

## Render

1. Push this project to a GitHub repository that you control. Do not commit `Images_Attendance/`, `Attendance.csv`, or `Attendance.json`; they contain biometric or attendance data.
2. In Render, choose **New → Blueprint**, select the repository, and apply the included `render.yaml`.
3. When prompted, set `TEACHER_PIN` to a long, unique secret. Render generates `SECRET_KEY`. Keep both values private.
4. Wait for the build and deploy to finish. Render shows the public `https://…onrender.com` address in the service dashboard.
5. Before using check-in, securely copy the enrolled student photos to the persistent disk at `/var/data/Images_Attendance/`. Use one clear, front-facing `.jpg`, `.jpeg`, `.png`, or `.bmp` per student; the filename (without extension) is the roster name. Do not upload student photos to the Git repository.
6. Open the public HTTPS address, allow camera access, and test with an enrolled student. Check that the teacher view reports the expected roster and attendance.

The Blueprint uses a paid Render web service and persistent disk. Free web services may sleep and do not provide persistent disks, so they are not suitable for reliable attendance records. Persistent storage preserves the CSV/JSON and image directory across deploys; keep independent backups as well.

The teacher reset action requires the configured PIN. The teacher dashboard itself contains student names and attendance records, so restrict the service behind an organization login/access gateway before using real student data. Face matching is not liveness detection and can be fooled by a photo; do not treat it as strong identity verification.

For local development, run `TEACHER_PIN='your-local-pin' python3 app.py` and open `http://127.0.0.1:5001`. Set `PORT` to use another port. The local attendance files are kept beside the project unless `ATTENDANCE_DATA_DIR` is set.
