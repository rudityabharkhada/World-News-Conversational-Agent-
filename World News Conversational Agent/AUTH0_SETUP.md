# Auth0 Setup for World News Agent

This project supports Auth0 authentication in both the React frontend and the FastAPI backend.

## 1. Create Backend API in Auth0

1. Go to Auth0 Dashboard.
2. Open **Applications → APIs**.
3. Click **Create API**.
4. Use:

```text
Name: Agent Service API
Identifier: https://api.stateful-agent.com
Signing Algorithm: RS256
```

5. Open the created API → **Settings**.
6. Enable:

```text
Enable RBAC: ON
Add Permissions in the Access Token: ON
```

7. Save.

## 2. Create React SPA Application

1. Open **Applications → Applications**.
2. Click **Create Application**.
3. Use:

```text
Name: Chat Agent
Type: Single Page Web Application
```

4. Open the app → **Settings**.
5. Copy:

```text
Domain
Client ID
```

6. Add these URLs:

```text
Allowed Callback URLs: http://localhost:5173
Allowed Logout URLs: http://localhost:5173
Allowed Web Origins: http://localhost:5173
Allowed Origins (CORS): http://localhost:5173
```

7. Save.

## 3. Authorize the SPA to call the API

1. In the **Chat Agent** application, open the **APIs** tab.
2. Find **Agent Service API**.
3. Click **Edit**.
4. Set **User Access** to **Authorized**.
5. Set **Client Access** to **Authorized**.
6. Save.

## 4. Create Roles

Go to **User Management → Roles** and create:

```text
admin
user
```

Create users from **User Management → Users** and assign:

```text
admin role → admin test user
user role → normal chat user
```

Admin users are intentionally blocked from chat. User-role accounts can use the agent.

## 5. Add Post Login Action for Role Claims

Go to **Actions → Library → Create Action**.

Use:

```text
Name: Add user roles to access token
Trigger: Login / Post Login
Runtime: Node 22 or latest recommended
```

Paste:

```javascript
exports.onExecutePostLogin = async (event, api) => {
  const namespace = 'https://stateful-agent.com';

  if (event.authorization && event.authorization.roles) {
    api.accessToken.setCustomClaim(
      `${namespace}/roles`,
      event.authorization.roles
    );

    api.idToken.setCustomClaim(
      `${namespace}/roles`,
      event.authorization.roles
    );
  }
};
```

Click **Save Draft**, then **Deploy**.

Then go to **Actions → Triggers → Post Login**, drag this action between **Start** and **Complete**, and click **Apply**.

## 6. Backend `.env`

In `backend/.env`:

```env
AUTH0_DOMAIN=your-tenant-region.auth0.com
AUTH0_CLIENT_ID=your_spa_client_id_here
AUTH0_AUDIENCE=https://api.stateful-agent.com
API_AUDIENCE=https://api.stateful-agent.com
AUTH0_ALLOW_DEV_FALLBACK=False
AUTH0_ROLE_NAMESPACE=https://stateful-agent.com
AUTH0_ROLES_CLAIM=https://stateful-agent.com/roles
```

## 7. Frontend `.env`

In `frontend/.env`:

```env
VITE_API_BASE_URL=http://localhost:8000
VITE_AUTH0_DOMAIN=your-tenant-region.auth0.com
VITE_AUTH0_CLIENT_ID=your_spa_client_id_here
VITE_AUTH0_AUDIENCE=https://api.stateful-agent.com
VITE_AUTH0_ROLES_CLAIM=https://stateful-agent.com/roles
```

## 8. Install and Run

Backend:

```powershell
cd backend
uv sync
uv run uvicorn app.main:app --reload --port 8000
```

Frontend:

```powershell
cd frontend
npm install
npm run dev
```

## 9. Test

1. Open `http://localhost:5173`.
2. Click **Log On**.
3. Login as a user with role `user`.
4. Chat UI should open.
5. Logout.
6. Login as `admin`.
7. Admin message should appear and chat UI should not open.

Backend token validation test:

```powershell
curl http://localhost:8000/me -H "Authorization: Bearer YOUR_ACCESS_TOKEN"
```
