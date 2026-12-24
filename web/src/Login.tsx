import { type FormEvent, useState } from "react";
import { login } from "./api.ts";

export function Login({ onSignedIn }: { onSignedIn: () => void }) {
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setSending(true);
    setError(null);
    try {
      await login(String(form.get("username")), String(form.get("password")));
      onSignedIn();
    } catch (cause) {
      setError((cause as Error).message);
      setSending(false);
    }
  }

  return (
    <main className="login">
      <img src="/icon.svg" alt="" />
      <h1>Tủ đồ</h1>
      <form onSubmit={(event) => void submit(event)}>
        <label>
          Tên đăng nhập
          <input name="username" required maxLength={50} autoComplete="username" autoCapitalize="none" autoCorrect="off" spellCheck={false} />
        </label>
        <label>
          Mật khẩu
          <input name="password" type="password" required maxLength={200} autoComplete="current-password" />
        </label>
        {error && <p className="error" role="alert">{error}</p>}
        <button type="submit" className="primary" disabled={sending}>{sending ? "Đang đăng nhập…" : "Đăng nhập"}</button>
      </form>
    </main>
  );
}
