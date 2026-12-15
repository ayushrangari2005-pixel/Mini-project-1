# CONNECT — Nanded Community Portal

A beginner-friendly Flask + SQLite college mini-project for community complaint reporting and collaboration in Nanded.

## Requirements
- Windows 10/11
- Python 3.10+ (Python 3.11 or 3.12 recommended)
- VS Code (optional, but recommended)
- Internet is not required for the core site or rule-based AI fallback.

## Install and run (Windows)

1. Extract the complete `CONNECT_Nanded_Complete` folder. Do not merge it into an older project folder.
2. In VS Code, choose **File → Open Folder** and open `CONNECT_Nanded_Complete` (the folder containing `app.py`).
3. Run `SETUP_CONNECT.bat` once. It checks the included `.venv`; if that environment contains paths tied to another computer, it rebuilds it locally.
4. If VS Code does not select it automatically, choose `.venv\Scripts\python.exe` as the Python interpreter. The included `.vscode` settings already point to it.
5. Open `app.py` and click the Python **Run Python File** button. Both portals should open in separate browser tabs.

Alternative: double-click `Start_CONNECT.bat`. It checks the environment and starts the same application.

- Citizen portal: http://127.0.0.1:5000/
- Admin portal: http://127.0.0.1:5000/admin/login

Keep the terminal open while using the site. Stop the server with `Ctrl+C`.

## Demo admin login
- Email: `admin@connect-nanded.local`
- Password: `NandedAdmin!2026`

These defaults are created automatically the first time the app initializes its database. If an admin row already exists, the app will not overwrite its password. To reset the demo admin credentials for a fresh local demo, stop Flask, back up any data you need, delete `instance/connect_nanded.sqlite3`, then run `py app.py` again. **Deleting this file deletes all local accounts and complaints.** For a real deployment, set `CONNECT_SECRET_KEY`, `CONNECT_ADMIN_EMAIL`, and `CONNECT_ADMIN_PASSWORD` as environment variables before first initialization; do not use demo credentials publicly.

## What works
- Citizen sign-up, sign-in, logout, and password hashing (PBKDF2-HMAC-SHA256).
- One SQLite database for citizen accounts, admin account, complaints, and complaint history.
- Nine homepage categories in the specified order. The first five open complaint submission; the last four are visible and non-clickable, without status labels.
- Complaint IDs, server-side validation, optional PNG/JPG/JPEG/WEBP photo upload (max 5 MB), and confirmation after database commit.
- Citizen complaint history and ownership checks on complaint details and uploaded photos.
- Separate admin login, dashboard counts, search/filter, photo viewing, department assignment, statuses, remarks, and history.
- Rule-based AI fallback. If `OPENAI_API_KEY` is set, the app attempts an OpenAI-compatible chat-completions request and falls back to rules if the call fails.

## AI configuration
The application reads API settings from environment variables. The `.env.example` is a reference only; Flask does not automatically load `.env`. Set environment variables in the terminal/session before launching if you want to enable the API. Without a key, the rule-based fallback is used honestly.

## Notes and limitations
- This is a local college demo, not production-hardened public infrastructure. Before public deployment, configure a strong secret, use HTTPS, add CSRF protection/rate limiting, malware scanning for uploads, and production server settings.
- Sessions persist for up to seven days after sign-in unless logged out or the browser clears cookies.
- Photo uploads are stored locally under `static/uploads` and referenced from the SQLite database.
- The admin email/password above are predictable demo credentials. Change them before any public deployment.
