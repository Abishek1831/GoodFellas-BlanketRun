# 🧣 Blanket Run
### Winter Drive Coordination & Volunteer Claim Management

Blanket Run is a winter donation coordination platform that helps volunteers manage blanket distribution in a simple and organised way.

It solves a common coordination problem: when multiple volunteers try to collect the last available donation bundle at the same time, duplicate reservations can occur. Blanket Run prevents this using database-level concurrency control, ensuring that each bundle has only one active claim.

---

## 🎯 The Problem

During winter donation drives, shelters and community organisations depend on volunteers to distribute essential supplies.

However, coordinating available bundles through spreadsheets or chat messages can create problems:

- Multiple volunteers may try to claim the same bundle.
- Donation inventory can become inconsistent.
- Coordinators may struggle to track reserved and delivered supplies.
- Cancelled reservations may not be communicated properly.

## 💡 Our Solution

Blanket Run provides a centralised dashboard for tracking donation bundles and coordinating volunteers.

Volunteers can:
- View available donation bundles.
- Claim bundles for distribution.
- Cancel existing reservations.
- Mark reserved bundles as delivered.
- View updated inventory information.

The system ensures that two volunteers cannot successfully claim the same final available bundle.

---

## ⭐ Key Features

- **Live Inventory Tracking:** Displays available, reserved and delivered bundle counts.
- **Volunteer Coordination:** Provides separate volunteer panels for Asha and Ravi.
- **Concurrent Claim Handling:** Prevents duplicate active reservations.
- **Claim Cancellation:** Releases reserved bundles for other volunteers.
- **Delivery Tracking:** Updates bundle status after delivery.
- **Activity History:** Maintains a record of claim-related activities.
- **Demo Reset:** Restores the predefined last-bundle scenario for testing.

---

## ⚙️ How the Race Condition Demo Works

The main technical demonstration is a simultaneous claim attempt.

1. The demo starts with 6 bundles: 5 delivered and 1 available.
2. Asha and Ravi attempt to claim the same final available bundle.
3. Both requests are sent concurrently.
4. The database allows only one active claim.

**Expected result:**

| Response | Meaning |
|---|---|
| HTTP 201 | Claim successfully created |
| HTTP 409 | Bundle already claimed |

The inventory then shows:

| Status | Count |
|---|---:|
| Available | 0 |
| Reserved | 1 |
| Delivered | 5 |
| Total | 6 |

The winning volunteer can cancel the reservation, allowing the other volunteer to claim and deliver the bundle.

---

## 🏗️ Technology Stack

| Component | Technology |
|---|---|
| Frontend | HTML, CSS, JavaScript |
| Backend | Python |
| API Framework | AWS Chalice |
| Database | SQLite |
| Concurrency Control | SQLite transactions and partial unique index |
| Testing | Pytest and Python HTTP race script |

---

## 🧩 Architecture

```text
             Volunteer Browser
                    |
                    v
          Frontend (HTML/CSS/JS)
                    |
                    v
             HTTP Requests
                    |
                    v
          AWS Chalice Local API
                 (app.py)
                    |
                    v
          Claim Service
        (chalicelib/store.py)
                    |
                    v
              SQLite DB
           (blanketrun.db)
```

### Concurrency Protection

Blanket Run uses a SQLite partial unique index to enforce one live claim per bundle.

```sql
CREATE UNIQUE INDEX one_live_claim_per_bundle
ON claims(bundle_id)
WHERE status IN ('reserved', 'delivered');
```

The backend also uses write transactions to coordinate simultaneous claim operations.

Inventory counts are derived from the `claims` table whenever `GET /board` is requested. No separate stock counter is maintained.

After every write operation, including a conflict response, the frontend fetches the latest board data.

---

## ☁️ Where AWS Fits

- **AWS Chalice:** AWS open-source Python framework used to build the backend API.
- **Local execution:** The application runs using `chalice local`.
- **SQLite:** Stores donation reservations and claim history locally.
- **Cloud deployment:** The official SQLite submission build is not deployed to AWS cloud infrastructure.

The current build does not use AWS Lambda, Amazon API Gateway or Amazon DynamoDB as deployed services.

---

## 📁 Project Structure

```text
Blanket-Run/
│
├── app.py
├── requirements.txt
├── requirements-dev.txt
├── CONTRACT.md
│
├── .chalice/
│   └── config.json
│
├── chalicelib/
│   ├── __init__.py
│   ├── db.py
│   ├── schema.sql
│   ├── seed.py
│   ├── store.py
│   └── index.html
│
├── scripts/
│   └── race_http.py
│
├── tests/
│
├── README.md
├── WRITEUP.md
└── DEMO_SCRIPT.md
```

---

## 🚀 Getting Started

### Prerequisites

- Python 3.10–3.12
- Git
- Windows PowerShell or a compatible terminal

### 1. Clone the repository

```bash
git clone https://github.com/Abishek1831/GoodFellas-BlanketRun.git

cd GoodFellas-BlanketRun
```

### 2. Create a virtual environment

```powershell
python -m venv .venv
```

### 3. Activate the environment

Windows PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
```

macOS / Linux:

```bash
source .venv/bin/activate
```

### 4. Install dependencies

```bash
pip install -r requirements.txt -r requirements-dev.txt
```

### 5. Start the application

```powershell
chalice local --stage dev --port 8001 --no-autoreload
```

### 6. Open the application

Visit:

```text
http://127.0.0.1:8001/
```

On first startup, the application creates and seeds `blanketrun.db` with the `last_bundle` scenario.

**Windows notes:**
- Use `127.0.0.1` instead of `localhost` to avoid IPv6 fallback delays.
- Use `--no-autoreload` to prevent database file changes from triggering unexpected server restarts.
- If port 8001 is occupied, select another available port and use it consistently.

---

## 🧪 Testing

### Run automated tests

```bash
pytest -q
```

### Run the concurrent HTTP race test

Start the local Chalice server first, then open another terminal and run:

```bash
python scripts/race_http.py http://127.0.0.1:8001
```

The test checks whether competing volunteers receive the expected claim and conflict responses.

---

## 🖥️ Development Mock Mode

The frontend also provides an in-memory mock mode for UI development.

Open:

```text
chalicelib/index.html?mock=1
```

Mock mode does not require the Python backend or SQLite database.

**Important:** Mock mode is only for frontend testing. Use the real Chalice local server for backend demonstrations and API testing.

---

## 📹 Demo

The demonstration covers:

1. Resetting the last-bundle scenario.
2. Showing the initial inventory.
3. Running the simultaneous volunteer claim.
4. Demonstrating the HTTP 201 and HTTP 409 responses.
5. Cancelling the successful reservation.
6. Allowing the other volunteer to claim the bundle.
7. Marking the bundle as delivered.

See [DEMO_SCRIPT.md](DEMO_SCRIPT.md) for the demonstration narration and shot list.

---

## ⚠️ Current Limitations

- Uses predefined volunteer identities (`v_asha` and `v_ravi`).
- Does not include user registration or authentication.
- Uses local SQLite storage without managed cloud backups.
- Runs as a single local application instance.
- Does not include maps, routing or live inventory feeds.
- Does not automatically poll for inventory changes.

---

## 🔮 Future Scope

- Cloud deployment using AWS Lambda and Amazon API Gateway.
- Migration to Amazon DynamoDB for managed cloud storage.
- Volunteer authentication and role management.
- Real-time inventory updates.
- Location-based shelter and pickup coordination.
- Improved reporting for donation coordinators.

---

## 👥 Team

**Team GoodFellas**

Built for **WeMakeDevs Winter Hacks – Bharat Builds Tour**.

---

## 📌 Project Information

**Project:** Blanket Run  
**Category:** Community Support / Winter Donation Coordination  
**Backend:** AWS Chalice (local execution)  
**Database:** SQLite  
**Repository:** [GoodFellas-BlanketRun](https://github.com/Abishek1831/GoodFellas-BlanketRun)

**Our goal:** Make winter donation distribution more organised, reliable and transparent, one bundle at a time.
