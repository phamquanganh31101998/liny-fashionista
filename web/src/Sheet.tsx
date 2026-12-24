import { type ReactNode, type RefObject, useEffect } from "react";

type Props = { ref: RefObject<HTMLDialogElement | null>; label: string; onClose: () => void; children: ReactNode };

/** Tấm trượt từ dưới lên. Đóng bằng `ref.current.close()`, chạm ra ngoài hoặc phím Esc. */
export function Sheet({ ref, label, onClose, children }: Props) {
  useEffect(() => {
    if (!ref.current?.open) ref.current?.showModal();
  }, [ref]);

  return (
    <dialog
      ref={ref}
      aria-label={label}
      onClose={onClose}
      onClick={(event) => {
        if (event.target === ref.current) ref.current.close();
      }}
    >
      <div className="sheet">{children}</div>
    </dialog>
  );
}
