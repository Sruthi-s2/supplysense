# web

The SupplySense web app: React + TypeScript, built with Vite.

The browser always talks to the gateway at http://localhost:8000. The gateway handles `/auth` (login) and
`/api` (core API), and passes every other address to this app. The browser never holds a token, only the
gateway's session cookie.

Built with **shadcn/ui** components (Radix UI underneath) and **Tailwind CSS**, the stack many modern SaaS
products use. shadcn/ui components are copied into `src/components/ui/`, so they belong to this repository and
can be adjusted freely.

```
src/
  main.tsx                starts React with the router; applies light or dark mode
  App.tsx                 signed in or not; which company to open
  api.ts                  calls to the gateway (/auth/session, /api/me, ...)
  styles.css              Tailwind and the SupplySense theme (colours for light and dark mode)
  lib/                    small helpers (class names, theme)
  hooks/                  shared React hooks
  components/
    ui/                   shadcn/ui building blocks (button, card, sidebar, dropdown menu, sheet, ...)
    SignIn.tsx            sign-in page
    AppShell.tsx          sidebar (company switcher, modules, account menu) and top bar
    CompanySwitcher.tsx   choose which company to work in
    UserMenu.tsx          account menu: appearance (light, dark, system) and sign out
    AssistantPanel.tsx    "Ask SupplySense" panel, available on every company screen
    CompanyHome.tsx       a company's home page: key figures, items needing attention, your access
    NoCompany.tsx         platform admin home, or a person without a company yet
    navigation.ts         the module menu, grouped as Buy, Sell, Money and Setup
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
