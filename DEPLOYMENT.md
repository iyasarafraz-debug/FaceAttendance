# Deploy Rollcall

## Render

1. Create a Supabase project. In **SQL Editor**, create the `students` and `attendance` tables with the columns used by the app:

   ```sql
   create table public.students (
     id uuid primary key default gen_random_uuid(),
     name text not null,
     photo_path text not null,
     active boolean not null default true,
     created_at timestamptz not null default now()
   );

   create unique index students_name_case_insensitive
     on public.students (lower(name));

   create table public.attendance (
     id uuid primary key default gen_random_uuid(),
     student_id uuid not null references public.students(id),
     attendance_date date not null,
     checked_in_at timestamptz not null default now(),
     unique (student_id, attendance_date)
   );

   alter table public.students enable row level security;
   alter table public.attendance enable row level security;
   grant all on public.students, public.attendance to service_role;
   ```

2. In Supabase **Storage**, create a private bucket named `student-photos`. Flask uploads and downloads photos using the server-side Supabase key; the browser never receives that key.
3. Add `SUPABASE_URL` and `SUPABASE_KEY` to Render’s service environment. Get the URL from Supabase **Settings → API Keys → Data API** and use a `sb_secret_…` key from **Secret keys**. Never use a secret key in browser code or commit it to Git.
4. Push this project to a GitHub repository that you control. Do not commit `Images_Attendance/`, `Attendance.csv`, or `Attendance.json`; they contain biometric or attendance data.
5. In Render, choose **New → Blueprint**, select the repository, and apply the included `render.yaml`. Set `TEACHER_PIN` to a new, long, unique secret and keep it private. Render generates `SECRET_KEY`.
6. Wait for the build and deploy to finish. Render shows the public `https://…onrender.com` address in the service dashboard.
7. Open the app and enter the teacher PIN when prompted. Use **Add students to the roster** to upload up to 10 clear, front-facing `.jpg`, `.jpeg`, `.png`, or `.bmp` images at a time; each filename (without extension) becomes the roster name. Names already enrolled cannot be uploaded again.
8. Allow camera access and test with an enrolled student. Check that the teacher view reports the expected roster and attendance.

Existing local files are not imported automatically. After deployment, upload roster photos again through the teacher page. If you need historical records from `Attendance.csv`, migrate them into the Supabase tables before relying on all-records history.

The deployment uses OpenCV's LBPH face recognizer with the headless OpenCV wheel. This avoids compiling the `dlib` dependency used by `face-recognition`, which can exceed Render's build memory limit. LBPH is less robust than `face-recognition` embeddings: use consistent, clear, front-facing enrollment photos and test recognition with your class before relying on attendance.

Attendance and roster records are stored in Supabase; enrollment photos are stored in the private `student-photos` bucket. Back up the Supabase database and Storage bucket according to your institution’s retention requirements.

Teacher dashboard reads, image uploads, and the reset action require `TEACHER_PIN`. Keep the app and its secret key private; Supabase’s server-side secret key bypasses Row Level Security. The student check-in route is public and face matching is not liveness detection, so it can be fooled by a photo and should not be treated as strong identity verification. Restrict the service behind an organization login/access gateway before using real student data.

For local development, set `SUPABASE_URL`, `SUPABASE_KEY`, and `TEACHER_PIN` in your shell environment, then run `python3 app.py` and open `http://127.0.0.1:5001`. Set `PORT` to use another port. `ATTENDANCE_TIMEZONE` defaults to `Asia/Kolkata`; change it if your class uses a different timezone.
