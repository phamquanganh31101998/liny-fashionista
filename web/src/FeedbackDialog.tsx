import { type FormEvent, useRef, useState } from "react";
import { type FeedbackKind, sendFeedback } from "./api.ts";
import { Sheet } from "./Sheet.tsx";

const KINDS: Record<FeedbackKind, string> = { bug: "Báo lỗi", idea: "Góp ý" };

export function FeedbackDialog({ onClose }: { onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [kind, setKind] = useState<FeedbackKind>("idea");
  const [message, setMessage] = useState("");
  const [state, setState] = useState<"writing" | "sending" | "sent">("writing");
  const [error, setError] = useState<string | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setState("sending");
    setError(null);
    try {
      await sendFeedback(kind, message.trim());
      setState("sent");
    } catch (cause) {
      setError((cause as Error).message);
      setState("writing");
    }
  }

  return (
    <Sheet ref={dialog} label="Góp ý về app" onClose={onClose}>
      <h2>Góp ý về app</h2>
      <button type="button" className="close" onClick={() => dialog.current?.close()}>Đóng</button>
      {state === "sent" ? (
        <p role="status">Đã nhận, cảm ơn bạn!</p>
      ) : (
        <form onSubmit={(event) => void submit(event)}>
          <div role="group" className="options" aria-label="Loại góp ý">
            {(Object.keys(KINDS) as FeedbackKind[]).map((name) => (
              <button key={name} type="button" aria-pressed={kind === name} onClick={() => setKind(name)}>{KINDS[name]}</button>
            ))}
          </div>
          <label>
            {kind === "bug" ? "Bạn đang làm gì thì bị lỗi?" : "Bạn muốn app thêm hay đổi gì?"}
            <textarea rows={5} required maxLength={2000} value={message} onChange={(event) => setMessage(event.target.value)} />
          </label>
          {error && <p className="error" role="alert">{error}</p>}
          <button type="submit" className="primary" disabled={state === "sending" || !message.trim()}>
            {state === "sending" ? "Đang gửi…" : "Gửi"}
          </button>
        </form>
      )}
    </Sheet>
  );
}
