# Infera frontend

The Phase 1 React application runs from this directory. It uses Supabase Auth
for email/password registration and login, and the FastAPI `/api/v1` endpoints
for organization registration and approval, workspace capabilities, and
organization invitations.

## Configure

Create or update `frontend/.env` with:

```env
VITE_API_BASE_URL=http://localhost:8000/api/v1
VITE_SUPABASE_URL=https://your-project.supabase.co
VITE_SUPABASE_ANON_KEY=your-supabase-publishable-or-anon-key
```

Vite reads environment files from this directory. Use only a Supabase
publishable/anon key here. Never put a service-role key or database credential
in frontend environment variables.

Configure Supabase Auth email confirmation and allowed redirect URLs in the
Supabase project settings. The client persists sessions and refreshes access
tokens through the Supabase SDK.

## Run

```powershell
cd frontend
npm install
npm run dev
```

Build and lint with `npm run build` and `npm run lint`.

## Phase 1 scope

Available pages are Sign In, Organization Registration and Status, Invitation
Acceptance, Platform Administration, Overview, Team Members, Organization
Settings, and My Profile. Knowledge Assistant, Document Library, Ingestion &
Indexing, Retrieval Playground, Evaluation Lab, and AI Agents are marked Coming
Soon.

Organization workspace access is granted only after registration approval or
invitation acceptance. Organization administrators create manual invitation
links; links are shown only when generated and are not returned in invitation
history. Platform administrators are identified by the backend capability
response, not by frontend role data.

The invitation validation API currently returns the organization name and
expiration, but not the invited email or assigned role. The invitation page
discloses this limitation, asks invitees to use their invited address, and lets
the backend enforce the email and assigned role during acceptance.

Configure Supabase Auth confirmation redirects to the frontend origin, and
allow `/register-organization` and `/accept-invitation` as redirect paths.
