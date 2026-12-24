import { useEffect, useState } from "react";
import { SIGNED_OUT } from "./api.ts";
import { Login } from "./Login.tsx";
import { Today } from "./Today.tsx";
import { Wardrobe } from "./Wardrobe.tsx";

type Tab = "today" | "wardrobe";

/** Cứ mở app; API báo chưa đăng nhập (hoặc hết phiên) thì chuyển sang màn hình đăng nhập. */
export function App() {
  const [signedIn, setSignedIn] = useState(true);
  const [tab, setTab] = useState<Tab>("today");

  useEffect(() => {
    const onSignedOut = () => setSignedIn(false);
    window.addEventListener(SIGNED_OUT, onSignedOut);
    return () => window.removeEventListener(SIGNED_OUT, onSignedOut);
  }, []);

  if (!signedIn) return <Login onSignedIn={() => setSignedIn(true)} />;

  function open(next: Tab) {
    setTab(next);
    window.scrollTo(0, 0);
  }

  return (
    <>
      {tab === "today" ? <Today onOpenWardrobe={() => open("wardrobe")} /> : <Wardrobe />}
      <nav className="tabs" aria-label="Màn hình">
        <button type="button" aria-current={tab === "today" ? "page" : undefined} onClick={() => open("today")}>Hôm nay</button>
        <button type="button" aria-current={tab === "wardrobe" ? "page" : undefined} onClick={() => open("wardrobe")}>Tủ đồ</button>
      </nav>
    </>
  );
}
