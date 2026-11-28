import { signIn } from "../api";

export function SignIn() {
  return (
    <main className="sign-in">
      <div className="sign-in-card">
        <div className="brand brand-large">SupplySense</div>
        <p className="sign-in-tagline">Buy, sell and get paid: one workspace for every business you work with.</p>
        <button className="button button-primary" onClick={() => signIn()}>
          Sign in
        </button>
        <p className="muted small">You will be taken to the SupplySense sign-in page and brought back here.</p>
      </div>
    </main>
  );
}
