import { ArrowRight, FileCheck2, Handshake, ShieldCheck } from "lucide-react";

import { signIn } from "@/api";
import { Logo } from "@/components/Logo";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";

const POINTS = [
  { icon: Handshake, title: "One deal, both sides", text: "Buyers and sellers work on the same order, delivery and invoice." },
  { icon: FileCheck2, title: "Invoices that match", text: "Orders, deliveries and invoices are checked against each other." },
  { icon: ShieldCheck, title: "Your data stays yours", text: "Every company sees only its own records." },
];

export function SignIn() {
  return (
    <div className="grid min-h-svh lg:grid-cols-2">
      <section className="flex flex-col justify-between bg-primary p-10 text-primary-foreground max-lg:hidden">
        <span className="text-lg font-semibold tracking-tight">SupplySense</span>
        <div className="max-w-md space-y-8">
          <h1 className="text-4xl leading-tight font-semibold tracking-tight">
            Buy, sell and get paid in one workspace.
          </h1>
          <ul className="space-y-5">
            {POINTS.map(({ icon: Icon, title, text }) => (
              <li key={title} className="flex gap-3">
                <Icon className="mt-0.5 size-5 shrink-0 opacity-90" aria-hidden="true" />
                <div>
                  <p className="font-medium">{title}</p>
                  <p className="text-sm opacity-80">{text}</p>
                </div>
              </li>
            ))}
          </ul>
        </div>
        <p className="text-sm opacity-70">For small and mid-size businesses.</p>
      </section>

      <main className="flex items-center justify-center p-6">
        <Card className="w-full max-w-sm border-0 shadow-none lg:border lg:shadow-sm">
          <CardContent className="flex flex-col gap-6 py-4">
            <Logo className="text-xl" />
            <div className="space-y-1">
              <h2 className="text-2xl font-semibold tracking-tight">Welcome back</h2>
              <p className="text-sm text-muted-foreground">Sign in with your SupplySense account.</p>
            </div>
            <Button size="lg" onClick={() => signIn()}>
              Sign in <ArrowRight aria-hidden="true" />
            </Button>
            <p className="text-xs text-muted-foreground">
              You will continue on the secure sign-in page and come back here automatically.
            </p>
          </CardContent>
        </Card>
      </main>
    </div>
  );
}
