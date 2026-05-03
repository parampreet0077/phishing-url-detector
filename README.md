# PhishGuard - Phishing URL Detection Tool

PhishGuard is a Flask, Tkinter, and machine-learning project for checking whether a URL looks safe, suspicious, or phishing. The repository is organized into a clean full-stack structure for a GitHub portfolio.

## Project Structure

```text
PhishGuard/
|-- frontend/
|   |-- templates/
|   |   |-- index.html
|   |   `-- admin.html
|   |-- static/
|   |   |-- style.css
|   |   |-- script.js
|   |   `-- images/
|   |       `-- hero.png
|   `-- desktop/
|       `-- main.py
|-- backend/
|   |-- app.py
|   |-- config.py
|   |-- predictor.py
|   |-- feature_extractor.py
|   |-- model_trainer.py
|   |-- report_logger.py
|   |-- contact.json
|   |-- requirements.txt
|   |-- .env.example
|   `-- models/
|       `-- phishguard_model.pkl
|-- database/
|   |-- dataset.csv
|   |-- dataset_generator.py
|   `-- scan_log.csv
`-- README.md
```

## Setup

Use Python 3.9 or newer.

```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install -r backend\requirements.txt
```

Optional environment variables are documented in `backend/.env.example`. The app also runs with defaults.

## Run Backend And Web Frontend

Start the Flask server:

```powershell
python backend\app.py
```

Open:

```text
http://localhost:5000
```

Admin panel:

```text
http://localhost:5000/admin
```

Default admin login:

```text
Username: param
Password: param4400
```

## Run Desktop Frontend

```powershell
python frontend\desktop\main.py
```

The desktop UI uses the same backend prediction modules and the model stored at `backend/models/phishguard_model.pkl`.

## Database Setup

This project uses CSV files instead of an external database server.

- `database/dataset.csv`: labeled training URLs.
- `database/scan_log.csv`: scan history written by the desktop app.
- `database/dataset_generator.py`: script to regenerate sample training data.

Regenerate the dataset:

```powershell
python database\dataset_generator.py
```

Retrain the model:

```powershell
python backend\model_trainer.py
```

The trained model is saved to:

```text
backend/models/phishguard_model.pkl
```

## API Routes

- `GET /` - public web scanner page.
- `POST /scan` - scan a URL with JSON input: `{ "url": "https://example.com" }`.
- `GET /admin` - admin login page.
- `POST /admin` - admin login submission.
- `POST /update-contact` - update contact info after admin login.
- `GET /logout` - clear admin session.

## Notes

Path handling is centralized in `backend/config.py`, so the app can be run from the project root without broken imports or missing data files. The old duplicate image and quick-start text file were removed because the README now contains the run instructions.
