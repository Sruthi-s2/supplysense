import {
  ArrowRight,
  BadgeCheck,
  Bot,
  Building2,
  CalendarClock,
  Check,
  CheckCircle2,
  Copy,
  Eye,
  FileScan,
  Handshake,
  HandCoins,
  KeyRound,
  Lock,
  type LucideIcon,
  MailCheck,
  Package,
  PlayCircle,
  ReceiptText,
  ScrollText,
  ShieldCheck,
  ShoppingCart,
  Sparkles,
  UserCheck,
  Users,
  X,
} from "lucide-react";
import { type FormEvent, type ReactNode, useEffect, useState } from "react";

import { ApiError, type DemoAccount, type DemoRequestInput, publicApi, signIn } from "@/api";
import { Logo } from "@/components/Logo";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";

// The public front door. There is no self sign-up: a business requests a demo, the platform team onboards the
// company, and its owner invites the team. Visitors can also open a read-only demo company.

const BUY_FLOW = ["Purchase order", "Goods received", "Supplier invoice", "Three-way match", "Payment"];
const SELL_FLOW = ["Sales order", "Shipment", "Customer invoice", "Collections", "Cash in"];

const STEPS: { icon: LucideIcon; title: string; text: string }[] = [
  { icon: Handshake, title: "One deal, both sides",
    text: "Buyer and seller work on the same order, delivery and invoice. A purchase order you send arrives at your supplier as their sales order." },
  { icon: Bot, title: "Agents watch and prepare",
    text: "Every morning the agents check overdue invoices, matching exceptions, low stock and new orders, then prepare what should happen next." },
  { icon: UserCheck, title: "You approve, they act",
    text: "Nothing changes until a person with the right role approves. Every step the agents take is recorded and can be replayed." },
];

const AGENTS: { icon: LucideIcon; name: string; job: string; example: string; tone: string }[] = [
  { icon: HandCoins, name: "Collections agent", tone: "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400",
    job: "Ranks overdue customers by late-payment risk and prepares reminders.",
    example: "“Blue Door Cafe is 17 days late. Send a reminder?”" },
  { icon: ReceiptText, name: "Payables agent", tone: "bg-violet-500/10 text-violet-600 dark:text-violet-400",
    job: "Explains three-way-match exceptions and prepares approvals or disputes.",
    example: "“Price is 6% over the PO. Raise a dispute?”" },
  { icon: ShoppingCart, name: "Procurement agent", tone: "bg-amber-500/10 text-amber-600 dark:text-amber-400",
    job: "Watches stock against reorder points and drafts purchase orders.",
    example: "“Holiday blend is below 20 bags. Draft a PO?”" },
  { icon: Package, name: "Sales agent", tone: "bg-sky-500/10 text-sky-600 dark:text-sky-400",
    job: "Checks new customer orders against stock before you accept them.",
    example: "“Corner Cup's order can ship in full today.”" },
  { icon: FileScan, name: "Document agent", tone: "bg-rose-500/10 text-rose-600 dark:text-rose-400",
    job: "Reads a supplier's PDF invoice and fills in the bill for you to check.",
    example: "“Read 12 lines from INV-2231. Review and save.”" },
];

const SECURITY: { icon: LucideIcon; title: string; text: string }[] = [
  { icon: Building2, title: "Each company sealed off",
    text: "Row-level security in the database: a company's rows are invisible to every other company, even if the app had a bug." },
  { icon: KeyRound, title: "Enterprise sign-in",
    text: "Keycloak, the login server, handles passwords and sessions. The browser never holds a token." },
  { icon: Lock, title: "Agents have your permissions, never more",
    text: "An agent acts with the signed-in person's own access. Scheduled routines can only read." },
  { icon: BadgeCheck, title: "Roles and limits",
    text: "Owner, buyer, AP, AR, sales, viewer. Approval limits per role, set by each company." },
  { icon: Sparkles, title: "Your choice of AI model",
    text: "A local model by default, so data stays in your environment. Cloud models only if the owner opts in." },
  { icon: ScrollText, title: "Every action on record",
    text: "Each agent run keeps its trace and who approved what. Operations are monitored on live dashboards." },
];

const ONBOARDING: { icon: LucideIcon; title: string; text: string }[] = [
  { icon: MailCheck, title: "Request a demo", text: "Tell us about your business. We reply within one business day." },
  { icon: PlayCircle, title: "Walkthrough", text: "We show SupplySense with your own buying and selling flow." },
  { icon: Building2, title: "We set up your company", text: "Your workspace is created and your owner gets an email to choose a password." },
  { icon: Users, title: "Your owner invites the team", text: "Buyers, AP, AR and sales each get the access their role needs." },
];

function scrollToDemo() {
  document.getElementById("request-demo")?.scrollIntoView({ behavior: "smooth", block: "start" });
}

export function LandingPage() {
  const [demo, setDemo] = useState<DemoAccount>({ available: false });
  const [showDemo, setShowDemo] = useState(false);
  const [showSignIn, setShowSignIn] = useState(false);

  useEffect(() => {
    publicApi.demoAccount().then(setDemo).catch(() => setDemo({ available: false }));
  }, []);

  return (
    <div className="min-h-svh bg-background text-foreground">
      <header className="sticky top-0 z-30 border-b bg-background/80 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-6xl items-center gap-6 px-6">
          <Logo className="text-lg" />
          <nav aria-label="Sections" className="hidden gap-6 text-sm text-muted-foreground md:flex">
            <a href="#how-it-works" className="hover:text-foreground">How it works</a>
            <a href="#agents" className="hover:text-foreground">AI agents</a>
            <a href="#security" className="hover:text-foreground">Security</a>
            <a href="#get-started" className="hover:text-foreground">Getting started</a>
          </nav>
          <div className="ml-auto flex items-center gap-2">
            <Button variant="ghost" onClick={() => setShowSignIn(true)}>Sign in</Button>
            <Button onClick={scrollToDemo}>Request a demo</Button>
          </div>
        </div>
      </header>

      <main>
        {/* Hero ------------------------------------------------------------------------------------------- */}
        <section className="relative overflow-hidden">
          <div aria-hidden="true" className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_top_right,color-mix(in_oklch,var(--color-primary)_18%,transparent),transparent_60%)]" />
          <div aria-hidden="true" className="pointer-events-none absolute inset-0 bg-[linear-gradient(to_right,var(--color-border)_1px,transparent_1px),linear-gradient(to_bottom,var(--color-border)_1px,transparent_1px)] bg-[size:48px_48px] opacity-40 [mask-image:radial-gradient(ellipse_at_center,black,transparent_75%)]" />
          <div className="relative mx-auto grid max-w-6xl items-center gap-12 px-6 py-20 lg:grid-cols-[1.1fr_1fr] lg:py-28">
            <div className="space-y-7">
              <p className="inline-flex items-center gap-2 rounded-full border bg-card px-3 py-1 text-xs font-medium text-muted-foreground shadow-sm">
                <Sparkles className="size-3.5 text-primary" aria-hidden="true" />
                Agentic AI for procure-to-pay and order-to-cash
              </p>
              <h1 className="text-4xl leading-[1.08] font-semibold tracking-tight text-balance sm:text-5xl lg:text-6xl">
                From purchase order to payment, with AI agents that do the legwork.
              </h1>
              <p className="max-w-xl text-lg text-muted-foreground text-pretty">
                SupplySense runs the money side of your supply chain: buying, selling, matching and getting paid.
                Its agents prepare the work. Your team approves every action.
              </p>
              <div className="flex flex-wrap gap-3">
                <Button size="lg" onClick={scrollToDemo}>
                  Request a demo <ArrowRight aria-hidden="true" />
                </Button>
                {demo.available && (
                  <Button size="lg" variant="outline" onClick={() => setShowDemo(true)}>
                    <Eye aria-hidden="true" /> Try the live demo
                  </Button>
                )}
              </div>
              <p className="flex flex-wrap gap-x-5 gap-y-1 text-sm text-muted-foreground">
                {["Human approval on every action", "Each company's data sealed off", "Local AI by default"].map((point) => (
                  <span key={point} className="inline-flex items-center gap-1.5">
                    <Check className="size-4 text-emerald-600" aria-hidden="true" /> {point}
                  </span>
                ))}
              </p>
            </div>
            <HeroApproval />
          </div>
        </section>

        {/* The two flows ---------------------------------------------------------------------------------- */}
        <section aria-labelledby="flows" className="border-y bg-muted/40">
          <div className="mx-auto max-w-6xl space-y-6 px-6 py-14">
            <h2 id="flows" className="text-center text-sm font-medium tracking-wide text-muted-foreground uppercase">
              Two flows, one workspace
            </h2>
            <div className="grid gap-4 md:grid-cols-2">
              <FlowLane title="Buy · procure-to-pay" steps={BUY_FLOW} tone="bg-violet-500" />
              <FlowLane title="Sell · order-to-cash" steps={SELL_FLOW} tone="bg-emerald-500" />
            </div>
          </div>
        </section>

        {/* How it works ----------------------------------------------------------------------------------- */}
        <section id="how-it-works" className="mx-auto max-w-6xl scroll-mt-20 px-6 py-20">
          <SectionTitle eyebrow="How it works" title="Your team decides. The agents do the preparation." />
          <ol className="mt-12 grid gap-6 md:grid-cols-3">
            {STEPS.map(({ icon: Icon, title, text }, index) => (
              <li key={title}>
                <Card className="h-full">
                  <CardContent className="space-y-3 pt-2">
                    <div className="flex items-center gap-3">
                      <span className="inline-flex size-10 items-center justify-center rounded-xl bg-primary/10 text-primary">
                        <Icon className="size-5" aria-hidden="true" />
                      </span>
                      <span className="text-sm font-medium text-muted-foreground">Step {index + 1}</span>
                    </div>
                    <h3 className="text-lg font-semibold">{title}</h3>
                    <p className="text-sm text-muted-foreground">{text}</p>
                  </CardContent>
                </Card>
              </li>
            ))}
          </ol>
        </section>

        {/* Agents ----------------------------------------------------------------------------------------- */}
        <section id="agents" className="scroll-mt-20 border-y bg-muted/40">
          <div className="mx-auto max-w-6xl px-6 py-20">
            <SectionTitle eyebrow="Your AI team" title="Five specialists, one supervisor"
                          text="Ask in plain words. The supervisor hands your question to the right specialist, or you can talk to one directly." />
            <ul className="mt-12 grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
              {AGENTS.map(({ icon: Icon, name, job, example, tone }) => (
                <li key={name}>
                  <Card className="h-full transition-shadow hover:shadow-md">
                    <CardContent className="flex h-full flex-col gap-3 pt-2">
                      <span className={`inline-flex size-10 items-center justify-center rounded-xl ${tone}`}>
                        <Icon className="size-5" aria-hidden="true" />
                      </span>
                      <h3 className="font-semibold">{name}</h3>
                      <p className="text-sm text-muted-foreground">{job}</p>
                      <p className="mt-auto rounded-lg bg-muted px-3 py-2 text-xs italic">{example}</p>
                    </CardContent>
                  </Card>
                </li>
              ))}
            </ul>
          </div>
        </section>

        {/* Human approval --------------------------------------------------------------------------------- */}
        <section id="approval" className="mx-auto grid max-w-6xl scroll-mt-20 items-center gap-12 px-6 py-20 lg:grid-cols-2">
          <div className="space-y-5">
            <SectionTitle align="left" eyebrow="Human in the loop" title="Agents propose. People approve." />
            <p className="text-muted-foreground">
              When an agent wants to change something, such as sending a reminder, approving a bill or drafting a
              purchase order, it stops and asks. Only someone whose role allows that action can approve it, within
              the company's limits.
            </p>
            <ul className="space-y-3 text-sm">
              {[
                "Each run is paused at the exact step that needs a decision",
                "Approve or reject with one click, from the chat or Agent Studio",
                "The approval is checked again by the core system, with your own permissions",
                "The whole trace stays on record: who asked, what the agent did, who approved",
              ].map((line) => (
                <li key={line} className="flex gap-2">
                  <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-primary" aria-hidden="true" /> {line}
                </li>
              ))}
            </ul>
          </div>
          <TraceMock />
        </section>

        {/* Security --------------------------------------------------------------------------------------- */}
        <section id="security" className="scroll-mt-20 bg-foreground text-background">
          <div className="mx-auto max-w-6xl px-6 py-20">
            <div className="mx-auto max-w-2xl space-y-3 text-center">
              <p className="inline-flex items-center gap-2 text-sm font-medium opacity-70">
                <ShieldCheck className="size-4" aria-hidden="true" /> Security
              </p>
              <h2 className="text-3xl font-semibold tracking-tight sm:text-4xl">Built for financial data from day one</h2>
            </div>
            <ul className="mt-12 grid gap-x-10 gap-y-8 sm:grid-cols-2 lg:grid-cols-3">
              {SECURITY.map(({ icon: Icon, title, text }) => (
                <li key={title} className="space-y-2">
                  <Icon className="size-6 opacity-80" aria-hidden="true" />
                  <h3 className="font-semibold">{title}</h3>
                  <p className="text-sm opacity-70">{text}</p>
                </li>
              ))}
            </ul>
          </div>
        </section>

        {/* Getting started -------------------------------------------------------------------------------- */}
        <section id="get-started" className="mx-auto max-w-6xl scroll-mt-20 px-6 py-20">
          <SectionTitle eyebrow="Getting started" title="Every company is set up with you"
                        text="There is no self sign-up. We onboard each business properly, so your team starts with the right roles from the first day." />
          <ol className="mt-12 grid gap-6 md:grid-cols-4">
            {ONBOARDING.map(({ icon: Icon, title, text }, index) => (
              <li key={title} className="relative space-y-2">
                <span className="inline-flex size-10 items-center justify-center rounded-full border-2 border-primary bg-background text-sm font-semibold text-primary">
                  {index + 1}
                </span>
                <h3 className="flex items-center gap-2 font-semibold">
                  <Icon className="size-4 text-muted-foreground" aria-hidden="true" /> {title}
                </h3>
                <p className="text-sm text-muted-foreground">{text}</p>
              </li>
            ))}
          </ol>
        </section>

        {/* Request a demo --------------------------------------------------------------------------------- */}
        <section id="request-demo" className="scroll-mt-20 border-t bg-muted/40">
          <div className="mx-auto grid max-w-6xl gap-12 px-6 py-20 lg:grid-cols-[1fr_1.2fr]">
            <div className="space-y-4">
              <SectionTitle align="left" eyebrow="Request a demo" title="See SupplySense with your own flow" />
              <p className="text-muted-foreground">
                Leave your details and we will set up a walkthrough. After the demo we create your company and invite
                your owner.
              </p>
              {demo.available && (
                <Button variant="outline" onClick={() => setShowDemo(true)}>
                  <Eye aria-hidden="true" /> Or look around the live demo now
                </Button>
              )}
            </div>
            <DemoRequestForm />
          </div>
        </section>
      </main>

      <footer className="border-t">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-6 py-8 text-sm text-muted-foreground">
          <Logo />
          <p>Procure-to-pay and order-to-cash for small and mid-size businesses.</p>
          <Button variant="link" className="px-0" onClick={() => setShowSignIn(true)}>Sign in</Button>
        </div>
      </footer>

      <LiveDemoDialog account={demo} open={showDemo} onOpenChange={setShowDemo} />
      <SignInDialog open={showSignIn} onOpenChange={setShowSignIn}
                    onRequestDemo={() => { setShowSignIn(false); scrollToDemo(); }} />
    </div>
  );
}

function SectionTitle({ eyebrow, title, text, align = "center" }: {
  eyebrow: string;
  title: string;
  text?: string;
  align?: "center" | "left";
}) {
  return (
    <div className={align === "center" ? "mx-auto max-w-2xl space-y-3 text-center" : "space-y-3"}>
      <p className="text-sm font-medium text-primary">{eyebrow}</p>
      <h2 className="text-3xl font-semibold tracking-tight text-balance sm:text-4xl">{title}</h2>
      {text && <p className="text-muted-foreground text-pretty">{text}</p>}
    </div>
  );
}

function FlowLane({ title, steps, tone }: { title: string; steps: string[]; tone: string }) {
  return (
    <Card className="gap-4 p-5">
      <p className="text-sm font-semibold">{title}</p>
      <ol className="flex flex-wrap items-center gap-x-2 gap-y-2 text-sm">
        {steps.map((step, index) => (
          <li key={step} className="flex items-center gap-2">
            <span className="inline-flex items-center gap-1.5 rounded-full border bg-background px-2.5 py-1">
              <span className={`size-1.5 rounded-full ${tone}`} aria-hidden="true" /> {step}
            </span>
            {index < steps.length - 1 && <ArrowRight className="size-3.5 text-muted-foreground" aria-hidden="true" />}
          </li>
        ))}
      </ol>
    </Card>
  );
}

// An illustration of what an approval looks like in the product (not live data).
function HeroApproval() {
  return (
    <div aria-hidden="true" className="relative">
      <div className="absolute -inset-4 -z-10 rounded-3xl bg-primary/10 blur-2xl" />
      <Card className="gap-0 overflow-hidden p-0 shadow-xl">
        <div className="flex items-center gap-3 border-b px-5 py-4">
          <span className="inline-flex size-9 items-center justify-center rounded-xl bg-emerald-500/10 text-emerald-600">
            <HandCoins className="size-5" />
          </span>
          <div className="min-w-0">
            <p className="text-sm font-semibold">Collections agent</p>
            <p className="flex items-center gap-1 text-xs text-muted-foreground">
              <CalendarClock className="size-3" /> Morning routine · 08:00
            </p>
          </div>
          <span className="ml-auto rounded-full bg-amber-500/15 px-2.5 py-0.5 text-xs font-medium text-amber-700 dark:text-amber-400">
            Needs approval
          </span>
        </div>
        <div className="space-y-4 px-5 py-5">
          <p className="text-sm">
            3 customers are past due, <span className="font-semibold">USD 12,480</span> in total. I prepared a polite
            reminder for each, highest risk first.
          </p>
          <ul className="space-y-2 text-sm">
            {[["Blue Door Cafe", "17 days late", "High risk"], ["Corner Cup Cafes", "9 days late", "Medium"],
              ["Harbour Foods", "4 days late", "Low"]].map(([name, late, risk]) => (
              <li key={name} className="flex items-center justify-between rounded-lg border px-3 py-2">
                <span className="font-medium">{name}</span>
                <span className="text-xs text-muted-foreground">{late} · {risk}</span>
              </li>
            ))}
          </ul>
          <div className="flex gap-2">
            <span className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-md bg-primary px-3 py-2 text-sm font-medium text-primary-foreground">
              <Check className="size-4" /> Approve & send
            </span>
            <span className="inline-flex items-center justify-center gap-1.5 rounded-md border px-3 py-2 text-sm font-medium">
              <X className="size-4" /> Reject
            </span>
          </div>
        </div>
      </Card>
    </div>
  );
}

function TraceMock() {
  const steps: [string, string, string][] = [
    ["bg-primary", "Supervisor", "Hands “Why is the Highland bill blocked?” to the Payables agent"],
    ["bg-violet-500", "Payables agent", "Reads the match: price 6% above the purchase order"],
    ["bg-violet-500", "Payables agent", "Proposes a dispute for USD 37.00"],
    ["bg-amber-500", "Waiting for you", "Approval needed: AP role, within limit"],
    ["bg-emerald-500", "Approved by Maya", "Dispute raised; the supplier sees it in their workspace"],
  ];
  return (
    <Card aria-hidden="true" className="gap-0 p-6 shadow-lg">
      <p className="mb-4 text-sm font-semibold">Run trace</p>
      <ol className="space-y-4">
        {steps.map(([dot, who, what], index) => (
          <li key={index} className="relative flex gap-3 pl-1">
            {index < steps.length - 1 && <span className="absolute top-4 left-[9px] h-full w-px bg-muted-foreground/25" />}
            <span className={`relative mt-1.5 size-2.5 shrink-0 rounded-full ring-4 ring-background ${dot}`} />
            <div>
              <p className="text-sm font-medium">{who}</p>
              <p className="text-sm text-muted-foreground">{what}</p>
            </div>
          </li>
        ))}
      </ol>
    </Card>
  );
}

const EMPTY_FORM = { name: "", email: "", company_name: "", job_title: "", team_size: "", message: "", website: "" };

export function DemoRequestForm() {
  const [form, setForm] = useState(EMPTY_FORM);
  const [sending, setSending] = useState(false);
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const set = (field: keyof typeof EMPTY_FORM) =>
    (event: { target: { value: string } }) => setForm((current) => ({ ...current, [field]: event.target.value }));

  async function submit(event: FormEvent) {
    event.preventDefault();
    setSending(true);
    setError(null);
    const input: DemoRequestInput = {
      name: form.name, email: form.email, company_name: form.company_name,
      ...(form.job_title ? { job_title: form.job_title } : {}),
      ...(form.team_size ? { team_size: form.team_size as DemoRequestInput["team_size"] } : {}),
      ...(form.message ? { message: form.message } : {}),
      ...(form.website ? { website: form.website } : {}),
    };
    try {
      await publicApi.requestDemo(input);
      setSent(true);
    } catch (failure) {
      setError(failure instanceof ApiError ? failure.message : "Could not send your request. Please try again.");
    } finally {
      setSending(false);
    }
  }

  if (sent) {
    return (
      <Card role="status" className="items-center justify-center gap-3 p-10 text-center">
        <CheckCircle2 className="size-10 text-emerald-600" aria-hidden="true" />
        <h3 className="text-xl font-semibold">Thank you, {form.name.split(" ")[0]}!</h3>
        <p className="max-w-sm text-sm text-muted-foreground">
          We received your request for {form.company_name} and will contact you at {form.email} within one business day.
        </p>
      </Card>
    );
  }

  return (
    <Card className="p-6">
      <form onSubmit={(event) => void submit(event)} className="grid gap-4 sm:grid-cols-2">
        <Field id="demo-name" label="Your name">
          <Input id="demo-name" required maxLength={200} value={form.name} onChange={set("name")} autoComplete="name" />
        </Field>
        <Field id="demo-email" label="Work email">
          <Input id="demo-email" required type="email" maxLength={320} value={form.email} onChange={set("email")}
                 autoComplete="email" />
        </Field>
        <Field id="demo-company" label="Company">
          <Input id="demo-company" required maxLength={200} value={form.company_name} onChange={set("company_name")}
                 autoComplete="organization" />
        </Field>
        <Field id="demo-title" label="Job title (optional)">
          <Input id="demo-title" maxLength={200} value={form.job_title} onChange={set("job_title")}
                 autoComplete="organization-title" />
        </Field>
        <Field id="demo-size" label="Team size (optional)" className="sm:col-span-2">
          <select id="demo-size" value={form.team_size} onChange={set("team_size")}
                  className="h-9 w-full rounded-md border border-input bg-transparent px-3 text-sm shadow-xs">
            <option value="">Choose…</option>
            <option value="1-10">1–10 people</option>
            <option value="11-50">11–50 people</option>
            <option value="51-200">51–200 people</option>
            <option value="200+">More than 200</option>
          </select>
        </Field>
        <Field id="demo-message" label="What would you like to see? (optional)" className="sm:col-span-2">
          <Textarea id="demo-message" rows={3} maxLength={2000} value={form.message} onChange={set("message")} />
        </Field>
        {/* Hidden from people (and screen readers); bots fill it in and are ignored. */}
        <div aria-hidden="true" className="absolute -left-[9999px] h-0 w-0 overflow-hidden">
          <label htmlFor="demo-website">Website</label>
          <input id="demo-website" tabIndex={-1} autoComplete="off" value={form.website} onChange={set("website")} />
        </div>
        {error && <p role="alert" className="text-sm text-destructive sm:col-span-2">{error}</p>}
        <div className="flex flex-wrap items-center gap-3 sm:col-span-2">
          <Button type="submit" size="lg" disabled={sending}>
            {sending ? "Sending…" : "Request a demo"} <ArrowRight aria-hidden="true" />
          </Button>
          <p className="text-xs text-muted-foreground">We only use your details to contact you about SupplySense.</p>
        </div>
      </form>
    </Card>
  );
}

function Field({ id, label, className, children }: { id: string; label: string; className?: string; children: ReactNode }) {
  return (
    <div className={`space-y-1.5 ${className ?? ""}`}>
      <Label htmlFor={id}>{label}</Label>
      {children}
    </div>
  );
}

// "Sign in" first says who it is for: the people of a company that uses SupplySense. Businesses that are not on
// SupplySense yet are pointed to "Request a demo"; the SupplySense team has a quiet link of its own.
function SignInDialog({ open, onOpenChange, onRequestDemo }: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onRequestDemo: () => void;
}) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Sign in to SupplySense</DialogTitle>
          <DialogDescription>Choose where you work.</DialogDescription>
        </DialogHeader>
        <button type="button" onClick={() => signIn("/")}
                className="group flex w-full items-center gap-4 rounded-xl border-2 border-primary/30 bg-primary/5 p-4 text-left transition hover:border-primary hover:bg-primary/10">
          <span className="inline-flex size-11 shrink-0 items-center justify-center rounded-xl bg-primary text-primary-foreground">
            <Building2 className="size-5" aria-hidden="true" />
          </span>
          <span className="min-w-0 flex-1">
            <span className="block font-semibold">Company workspace</span>
            <span className="block text-sm text-muted-foreground">
              For owners, buyers, finance and sales teams at businesses using SupplySense.
            </span>
          </span>
          <ArrowRight className="size-4 shrink-0 text-primary transition group-hover:translate-x-0.5" aria-hidden="true" />
        </button>
        <div className="rounded-xl border border-dashed p-4 text-sm">
          <p className="font-medium">Your business is not on SupplySense yet?</p>
          <p className="text-muted-foreground">Accounts are created when we onboard your company.</p>
          <Button variant="link" className="h-auto px-0" onClick={onRequestDemo}>Request a demo</Button>
        </div>
        <p className="text-center text-xs text-muted-foreground">
          SupplySense team?{" "}
          <button type="button" className="underline underline-offset-2 hover:text-foreground" onClick={() => signIn("/")}>
            Staff sign-in
          </button>
        </p>
      </DialogContent>
    </Dialog>
  );
}

function LiveDemoDialog({ account, open, onOpenChange }: {
  account: DemoAccount;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const [copied, setCopied] = useState<string | null>(null);
  if (!account.available) return null;

  async function copy(label: string, value: string) {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(label);
    } catch {
      setCopied(null);
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Try the live demo</DialogTitle>
          <DialogDescription>
            Look around Ember Roasters, a demo coffee roaster with real orders, invoices and AI agents. The demo is
            read-only: you can open every page and ask the agents, but nothing can be changed.
          </DialogDescription>
        </DialogHeader>
        <dl className="grid grid-cols-[auto_1fr_auto] items-center gap-x-3 gap-y-2 rounded-lg border bg-muted/50 p-4 text-sm">
          {([["Username", account.username], ["Password", account.password]] as const).map(([label, value]) => (
            <div key={label} className="contents">
              <dt className="text-muted-foreground">{label}</dt>
              <dd className="font-mono font-medium">{value}</dd>
              <Button size="icon" variant="ghost" aria-label={`Copy ${label.toLowerCase()}`} onClick={() => void copy(label, value)}>
                {copied === label ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
              </Button>
            </div>
          ))}
        </dl>
        <DialogFooter>
          <Button onClick={() => signIn("/", account.username)}>
            Open the demo <ArrowRight aria-hidden="true" />
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
