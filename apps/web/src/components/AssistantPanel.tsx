import { Sparkles } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle, SheetTrigger } from "@/components/ui/sheet";

const EXAMPLES = [
  "Which invoices are overdue this week?",
  "Why didn't invoice INV-101 match its purchase order?",
  "Draft a friendly reminder for our oldest unpaid invoice.",
];

// The assistant is available on every screen. Answers come in a later step (RAG, local or cloud LLM, guardrails).
export function AssistantPanel({ companyName }: { companyName: string }) {
  return (
    <Sheet>
      <SheetTrigger asChild>
        <Button variant="outline" size="sm">
          <Sparkles aria-hidden="true" /> Ask SupplySense
        </Button>
      </SheetTrigger>
      <SheetContent className="w-full sm:max-w-md">
        <SheetHeader>
          <SheetTitle className="flex items-center gap-2">
            <Sparkles className="size-4 text-primary" aria-hidden="true" /> Ask SupplySense
          </SheetTitle>
          <SheetDescription>
            Answers only from the data of {companyName}. Coming in a later step.
          </SheetDescription>
        </SheetHeader>
        <div className="space-y-2 px-4">
          <p className="text-xs font-medium text-muted-foreground">You will be able to ask things like</p>
          {EXAMPLES.map((example) => (
            <div key={example} className="rounded-lg border bg-muted/40 px-3 py-2 text-sm">
              {example}
            </div>
          ))}
        </div>
      </SheetContent>
    </Sheet>
  );
}
