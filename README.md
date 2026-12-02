<<<<<<< HEAD
# Personal Finance Tracker

The web app now supports **device-only offline mode** as an installable PWA. Its runtime data is encrypted in browser IndexedDB, and its dashboard, accounts, transactions, budgets, goals, recurring transactions, assistant, reports, and backup tools do not require the FastAPI server.

Each browser profile or APK installation has a separate vault. There is no automatic cloud or cross-device sync. Move data between devices using an encrypted backup and its separate passphrase.

The FastAPI backend and Expo app remain in the repository as earlier project components; they are not required by the device-only web build.

## Phase 1

Phase 1 provides the repository foundation, owner authentication, web login, Android login foundation, PostgreSQL/SQLite configuration, Docker support, and protected API tests.

## Phase 2

Phase 2 provides accounts, opening balances, income and expense postings, internal transfers, refunds, void reversals, ledger entries, account statements, and idempotent financial writes.

## Phase 3

Phase 3 provides default and custom categories, category-type validation, transaction search/filter/sort, dashboard totals, category distribution, account balances, and recent transactions.

## Phase 4

Phase 4 provides weekly and monthly budgets, category and overall budget usage, 75/90/100-percent alerts, recurring rules, missed-occurrence generation, and duplicate-safe posting.

## Phase 5

Phase 5 provides financial analytics, savings calculations, account/category distributions, monthly trends, savings goals with non-duplicated contributions, and Excel/PDF report exports.

## Phase 6

The AI assistant uses deterministic Python calculations and optional Ollama or OpenAI-compatible providers. It provides conversation history, ownership-isolated query logs, verified values, evidence, chart specifications and processing privacy indicators.

## Phase 7

Android SQLite and web IndexedDB foundations provide an offline sync queue. The backend exposes cursor-based pull and idempotent push operations.

## Phase 8

Encrypted local backups, checksum verification, restore validation and notification preferences are implemented. The project includes Docker configuration and automated backend tests.

## Requirements

- Python 3.12+
- Node.js 20+
- Docker Desktop
- Android Studio or an Expo-compatible Android device

## Backend

```powershell
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
Copy-Item .env.example .env
python scripts\create_owner.py
uvicorn app.main:app --reload
```

API documentation: <http://localhost:8000/docs>

Run migrations:

```powershell
cd backend
alembic upgrade head
```

Run tests:

```powershell
cd backend
.venv\Scripts\pytest
```

## Offline web app / PWA

```powershell
cd D:\Chandhivisha\Expense_Tracker\web
npm install
npm run build
```

For phone use without Android Studio, deploy the generated `web\dist` folder as a static HTTPS site (for example, drag the folder to Netlify Drop at <https://app.netlify.com/drop>). Open the resulting HTTPS URL in Android Chrome, let it load once, then use Chrome's menu to **Install app** or **Add to Home screen**. No Wi-Fi port or backend is needed. The service worker caches the app shell and static assets for offline launches after the first successful load.

If you still want an APK, a ZIP-to-APK converter must preserve IndexedDB data between launches and support Web Crypto (`crypto.subtle`) and IndexedDB. This is not verified for every converter; test vault creation and reopening in airplane mode before relying on it.

On first launch, create a local vault with an email and a unique password of at least 12 characters. The password cannot be reset; keep a separate encrypted backup in a safe place. Backup export asks for a separate passphrase, which is also required to restore the file. Restoring replaces the current device vault's financial records.

Data remains in the APK's WebView storage and is not shared with the desktop browser or other phones. Uninstalling or clearing app storage can permanently remove the vault, so export backups regularly.

For local browser development only:

```powershell
cd D:\Chandhivisha\Expense_Tracker\web
npm run dev
```

The offline web app does not call the backend. The backend setup below is retained for the legacy API project and is not needed to build or package the offline web app.

## Legacy Expo Android app

Set `EXPO_PUBLIC_API_URL` to the machine-reachable backend URL, for example `http://10.0.2.2:8000` for the Android emulator.

```powershell
cd mobile
npm start
npm run android
```

Tokens are stored with Expo SecureStore in Android.

## Docker

```powershell
docker compose up --build
```

The API will run on port `8000` and PostgreSQL on port `5432`. Replace the development JWT secret before storing real financial data.
=======
# personal-finance-tracker
>>>>>>> origin/main
