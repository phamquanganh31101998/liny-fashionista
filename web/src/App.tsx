import { useEffect, useState } from "react";
import { SIGNED_OUT } from "./api.ts";
import { Categories } from "./Categories.tsx";
import { History } from "./History.tsx";
import { Login } from "./Login.tsx";
import { Today } from "./Today.tsx";
import { Wardrobe } from "./Wardrobe.tsx";

const TABS = { today: "Hôm nay", wardrobe: "Tủ đồ", categories: "Phân loại", history: "Lịch sử" };

type Tab = keyof typeof TABS;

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
      {tab === "today" && <Today onOpenWardrobe={() => open("wardrobe")} />}
      {tab === "wardrobe" && <Wardrobe />}
      {tab === "categories" && <Categories />}
      {tab === "history" && <History />}
      <nav className="tabs" aria-label="Màn hình">
        {(Object.keys(TABS) as Tab[]).map((name) => (
          <button key={name} type="button" aria-current={tab === name ? "page" : undefined} onClick={() => open(name)}>{TABS[name]}</button>
        ))}
      </nav>
    </>
  );
}
