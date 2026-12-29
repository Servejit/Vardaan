# Vardaan — Login Foundation

This repository currently contains only the Streamlit login and account-access foundation. Dashboard and trading features will be built again from scratch in a later phase.

## Required Streamlit secrets

Configure these under **App → Settings → Secrets**:

```toml
SUPABASE_URL = "https://YOUR_PROJECT.supabase.co"
SUPABASE_KEY = "YOUR_SUPABASE_ANON_KEY"
SUPABASE_SERVICE_KEY = "YOUR_SUPABASE_SERVICE_ROLE_KEY"
```

Keep secret values private. Do not commit a secrets file.

## Run locally

```bash
pip install -r requirements.txt
streamlit run app.py
```

The app uses Supabase Auth and the `profiles` table for account access. Keep the existing Supabase project, Auth configuration, and profile records; repository cleanup does not delete or modify Supabase data.
