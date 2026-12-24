import { useState } from "react";
import { Link } from "react-router-dom";
import { BedDouble, Building2, LayoutGrid, Map as MapIcon, Minus, Plus } from "lucide-react";

type Section = "map" | "buildings" | "rooms" | "dorms";
type Pin = { id: string; label: string; kind: "building" | "dorm"; x: number; y: number };

// Координаты меток — в процентах от изображения карты.
const pins: Pin[] = [
  { id: "a", label: "Корпус А", kind: "building", x: 25, y: 22 },
  { id: "b", label: "Корпус Б", kind: "building", x: 27.5, y: 59 },
  { id: "v", label: "Корпус В", kind: "building", x: 64.5, y: 35.5 },
  { id: "d3", label: "Общежитие №3", kind: "dorm", x: 79, y: 9.5 },
];

const sections: { id: Section; label: string; icon: typeof MapIcon }[] = [
  { id: "map", label: "Карта кампуса", icon: MapIcon },
  { id: "buildings", label: "Корпуса", icon: Building2 },
  { id: "rooms", label: "Аудитории", icon: LayoutGrid },
  { id: "dorms", label: "Общежития", icon: BedDouble },
];

export function CampusPage() {
  const [section, setSection] = useState<Section>("map");
  const [zoom, setZoom] = useState(1);
  const [selected, setSelected] = useState<string | null>(null);

  const visible = (pin: Pin) => section === "map" || (section === "buildings" && pin.kind === "building") || (section === "dorms" && pin.kind === "dorm");
  const chosen = pins.find((pin) => pin.id === selected && visible(pin));

  function choose(next: Section) { setSection(next); setSelected(null); }

  return <div className="page-wrap campus">
    <div className="campus-side">
      <h1 className="page-heading">Кампус<br />Московского<br />Политеха</h1>
      <p className="lead">Интерактивная карта, корпуса, аудитории и общежития</p>
      <div className="side-menu" role="tablist" aria-label="Разделы кампуса">
        {sections.map(({ id, label, icon: Icon }) =>
          <button key={id} role="tab" aria-selected={section === id} className={`side-menu-item ${section === id ? "active" : ""}`} onClick={() => choose(id)}>
            <Icon size={26} strokeWidth={1.5} /><span>{label}</span>
          </button>)}
      </div>
      {section === "rooms" && <div className="campus-hint">
        <b>Ищете аудиторию?</b>
        <p>Назовите номер, например В-302, — ассистент подскажет корпус и как пройти.</p>
        <Link to="/chat" state={{ prefill: "Где находится аудитория В-302?" }} className="text-link">Спросить ассистента</Link>
      </div>}
      {chosen && <div className="campus-hint" aria-live="polite">
        <b>{chosen.label}</b>
        <p>Что внутри и как пройти — спросите ассистента.</p>
        <Link to="/chat" state={{ prefill: `Как пройти в «${chosen.label}»?` }} className="text-link">Спросить про {chosen.label}</Link>
      </div>}
    </div>

    <div className="map-card">
      <div className="map-viewport">
        <div className="map-stage" style={{ transform: `scale(${zoom})` }}>
          <img src="/images/campus-map.jpg" alt="Изометрическая карта кампуса: корпуса А, Б, В и общежитие №3" width={1410} height={963} draggable={false} />
          {pins.map((pin) => <button key={pin.id} className={`map-pin ${chosen?.id === pin.id ? "selected" : ""}`} disabled={!visible(pin)}
            style={{ left: `${pin.x}%`, top: `${pin.y}%` }} onClick={() => setSelected(pin.id)} aria-label={pin.label} aria-pressed={chosen?.id === pin.id} />)}
        </div>
        <div className="zoom-controls">
          <button onClick={() => setZoom((value) => Math.min(2, +(value + 0.25).toFixed(2)))} disabled={zoom >= 2} aria-label="Приблизить"><Plus size={26} /></button>
          <button onClick={() => setZoom((value) => Math.max(1, +(value - 0.25).toFixed(2)))} disabled={zoom <= 1} aria-label="Отдалить"><Minus size={26} /></button>
        </div>
      </div>
    </div>
  </div>;
}
