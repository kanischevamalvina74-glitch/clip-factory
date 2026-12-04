import { useEffect, useState } from "react";
import { api } from "../api";
import { TEMPLATE_LABELS } from "../types";
import type { TemplateId } from "../types";

export default function TemplatesPage() {
  const [list, setList] = useState<{ id: string; description: string }[]>([]);
  useEffect(() => {
    api.templates().then(setList).catch(() => undefined);
  }, []);
  return (
    <div className="page pad">
      <h1>Шаблоны</h1>
      <p className="muted">Каждая сцена ролика строится по одному из шаблонов. ИИ выбирает их сам, в редакторе можно сменить.</p>
      <div className="tpl-grid">
        {list.map((t) => (
          <div key={t.id} className="tpl">
            <div className={`tpl-art tpl-${t.id}`} />
            <div className="tpl-name">{TEMPLATE_LABELS[t.id as TemplateId] ?? t.id}</div>
            <div className="muted small">{t.description}</div>
          </div>
        ))}
      </div>
    </div>
  );
}
