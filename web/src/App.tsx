import { useEffect, useState } from "react";
import { SIGNED_OUT } from "./api.ts";
import { Login } from "./Login.tsx";
import { Wardrobe } from "./Wardrobe.tsx";

/** Cứ mở tủ đồ; API báo chưa đăng nhập (hoặc hết phiên) thì chuyển sang màn hình đăng nhập. */
export function App() {
  const [signedIn, setSignedIn] = useState(true);

  useEffect(() => {
    const onSignedOut = () => setSignedIn(false);
    window.addEventListener(SIGNED_OUT, onSignedOut);
    return () => window.removeEventListener(SIGNED_OUT, onSignedOut);
  }, []);

  return signedIn ? <Wardrobe /> : <Login onSignedIn={() => setSignedIn(true)} />;
}
