import { useEffect, useRef, useState } from "react";
import type { Category } from "./api.ts";
import { Sheet } from "./Sheet.tsx";

type Props = {
  files: File[];
  categories: Category[];
  /** null: để AI phân loại. */
  onChoose: (categoryId: string | null) => void;
  onClose: () => void;
};

const MAX_PREVIEWS = 4;

/** Hiện sau khi chụp hoặc chọn ảnh: để AI phân loại, hay tự chọn loại. */
export function UploadSheet({ files, categories, onChoose, onClose }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [choosing, setChoosing] = useState(false);
  const [previews, setPreviews] = useState<string[]>([]);

  useEffect(() => {
    const urls = files.slice(0, MAX_PREVIEWS).map((file) => URL.createObjectURL(file));
    setPreviews(urls);
    return () => urls.forEach((url) => URL.revokeObjectURL(url));
  }, [files]);

  function choose(categoryId: string | null) {
    onChoose(categoryId);
    dialog.current?.close();
  }

  const more = files.length - MAX_PREVIEWS;
  return (
    <Sheet ref={dialog} label="Thêm đồ" onClose={onClose}>
      <h2>{files.length === 1 ? "Thêm món này vào tủ" : `Thêm ${files.length} món vào tủ`}</h2>
      <div className="previews">
        {previews.map((url) => <img key={url} src={url} alt="" />)}
        {more > 0 && <span>+{more}</span>}
      </div>

      {choosing ? (
        <>
          <p>{files.length === 1 ? "Món này là loại gì?" : `Cả ${files.length} món sẽ vào cùng một loại:`}</p>
          <div className="options">
            {categories.map(({ id, name }) => <button key={id} type="button" onClick={() => choose(id)}>{name}</button>)}
          </div>
          <button type="button" className="plain" onClick={() => setChoosing(false)}>Quay lại</button>
        </>
      ) : (
        <>
          <button type="button" className="primary" onClick={() => choose(null)}>Để AI phân loại</button>
          <button type="button" className="secondary" disabled={categories.length === 0} onClick={() => setChoosing(true)}>Tự chọn loại</button>
          <button type="button" className="plain" onClick={() => dialog.current?.close()}>Huỷ</button>
        </>
      )}
    </Sheet>
  );
}
