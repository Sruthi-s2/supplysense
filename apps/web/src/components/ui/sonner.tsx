import { Toaster as Sonner, type ToasterProps } from "sonner";

// shadcn/ui's toaster, reading SupplySense's own light/dark setting (the "dark" class on <html>).
export function Toaster(props: ToasterProps) {
  const dark = document.documentElement.classList.contains("dark");
  return (
    <Sonner
      theme={dark ? "dark" : "light"}
      className="toaster group"
      style={
        {
          "--normal-bg": "var(--popover)",
          "--normal-text": "var(--popover-foreground)",
          "--normal-border": "var(--border)",
        } as React.CSSProperties
      }
      {...props}
    />
  );
}
