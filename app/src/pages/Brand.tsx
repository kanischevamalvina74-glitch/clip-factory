import type { Settings } from "../types";
import { Inspector } from "./Editor";

export default function BrandPage({ settings, onSaved }: { settings: Settings | null; onSaved: (s: Settings) => void }) {
  return (
    <div className="page pad narrow">
      <h1>Бренд</h1>
      <p className="muted">Цвета, шрифт и логотип применяются ко всем роликам при рендере.</p>
      <div className="panel">
        <Inspector settings={settings} onSaved={onSaved} />
      </div>
    </div>
  );
}
