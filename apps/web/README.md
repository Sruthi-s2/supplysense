# web

The SupplySense web app: React + TypeScript, built with Vite.

The browser always talks to the gateway at http://localhost:8000. The gateway handles `/auth` (login) and
`/api` (core API), and passes every other address to this app. The browser never holds a token, only the
gateway's session cookie.

```
src/
  main.tsx              starts React with the router
  App.tsx               signed in or not; which company to open
  api.ts                calls to the gateway (/auth/session, /api/me, ...)
  components/
    SignIn.tsx          sign-in page
    AppShell.tsx        top bar (company switcher, assistant button, sign out) and module menu
    CompanyHome.tsx     a company's home page, with the person's roles there
    NoCompany.tsx       signed in without a company (or platform admin)
  styles.css
```

## Run with the local stack

Docker builds and serves the app; Node is not needed on your machine.

```bash
cd deploy/local
docker compose up -d --build
```

Open http://localhost:8000.

## Develop with live reload (optional, needs Node 22)

```bash
cd apps/web
npm install
npm run dev
```

Open http://localhost:5173. Changes appear as you save. `/auth` and `/api` are passed to the gateway on port 8000,
so the local stack must be running. Sign in once at http://localhost:8000 first: the session cookie belongs to
`localhost`, so it also works on port 5173.

## Tests

```bash
npm test
```
