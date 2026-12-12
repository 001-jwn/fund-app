import { useState } from "react";
import {
  BROKER_DISCLOSURE_NOTE,
  BROKERS,
  buildBrokerStockUrl,
  getBrokerById,
  openInBrokerLabel,
} from "./brokers";

export function BrokerPicker({ brokerId, onChange }) {
  const [open, setOpen] = useState(false);
  const broker = getBrokerById(brokerId);
  return (
    <div className="broker-picker">
      <button
        type="button"
        className="broker-pill"
        aria-expanded={open}
        aria-haspopup="listbox"
        onClick={() => setOpen((value) => !value)}
      >
        {`Broker: ${broker.label} ▾`}
      </button>
      {open ? (
        <ul className="broker-menu" role="listbox" aria-label="Choose a broker">
          {BROKERS.map((item) => {
            const selected = item.id === broker.id;
            return (
              <li key={item.id}>
                <button
                  type="button"
                  role="option"
                  aria-selected={selected}
                  onClick={() => {
                    onChange(item.id);
                    setOpen(false);
                  }}
                >
                  {item.label}
                </button>
              </li>
            );
          })}
        </ul>
      ) : null}
    </div>
  );
}

export function BrokerOpenLink({ brokerId, ticker }) {
  const url = buildBrokerStockUrl(brokerId, ticker);
  if (!url || !url.startsWith("https://")) return null;
  return (
    <div className="broker-open-block">
      <a className="broker-open" href={url} target="_blank" rel="noopener noreferrer">
        {openInBrokerLabel(brokerId)}
      </a>
      <p className="broker-note">{BROKER_DISCLOSURE_NOTE}</p>
    </div>
  );
}
