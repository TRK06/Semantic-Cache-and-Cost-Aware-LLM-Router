import { useMemo, useState } from 'react';
import { TrendingDown } from 'lucide-react';
import type { DailyPoint, SavingsSummary } from '../api/types';
import { Card, money } from './ui';

const pct=(value: number) => `${value.toFixed(value>0 && value<10 ? 1 : 0)}%`;
const day=(iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString(undefined,{month:'short',day:'numeric'});

/** Two-part bar: where the savings came from. 2px surface gap between segments, legend + direct values. */
function SavingsSplit({summary}: {summary: SavingsSummary}) {
  const total=summary.total_savings_usd;
  const parts=[
    {key:'cache',label:'Cache hits (no model call)',value:summary.cache_savings_usd},
    {key:'routing',label:'Routing to a cheaper model',value:summary.routing_savings_usd},
  ];
  return <div className="savings-split">
    <div className="savings-split-bar" role="img"
      aria-label={parts.map((part) => `${part.label}: ${money(part.value)}`).join('; ')}>
      {total>0 ? parts.filter((part) => part.value>0).map((part) =>
        <span key={part.key} className={`savings-seg seg-${part.key}`} style={{flex:`${(100*part.value/total).toFixed(3)} 1 0%`}}
          title={`${part.label}: ${money(part.value)} (${pct(100*part.value/total)})`} />)
        : <span className="savings-seg seg-empty" />}
    </div>
    <ul className="savings-legend">
      {parts.map((part) => <li key={part.key}>
        <span className={`legend-swatch seg-${part.key}`} aria-hidden="true" />
        <span>{part.label}</span>
        <strong>{money(part.value)}</strong>
        <small>{total>0 ? pct(100*part.value/total) : '–'}</small>
      </li>)}
    </ul>
  </div>;
}

/** Cumulative savings over time: one series, crosshair + tooltip on hover, data table fallback. */
function CumulativeSavings({daily}: {daily: DailyPoint[]}) {
  const points=useMemo(() => {
    let running=0;
    return [...daily].sort((a,b) => a.date.localeCompare(b.date)).map((point) => {
      running+=point.estimated_savings_usd ?? 0;
      return {date:point.date,saved:point.estimated_savings_usd ?? 0,cumulative:running,requests:point.requests};
    });
  },[daily]);
  const [hover,setHover]=useState<number | null>(null);
  if (!points.length) return <p className="fine-print">Savings appear here once requests are recorded.</p>;

  const max=Math.max(...points.map((p) => p.cumulative),1e-12);
  const W=600, H=170;
  const x=(i: number) => points.length===1 ? W/2 : (i/(points.length-1))*W;
  const y=(v: number) => H-(v/max)*(H-12);
  const line=points.map((p,i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(p.cumulative).toFixed(1)}`).join(' ');
  const area=`${line} L${x(points.length-1).toFixed(1)},${H} L${x(0).toFixed(1)},${H} Z`;
  const active=hover===null ? points.length-1 : hover;
  const a=points[active];
  const left=`${(x(active)/W)*100}%`;

  const onMove=(event: React.PointerEvent<HTMLDivElement>) => {
    const rect=event.currentTarget.getBoundingClientRect();
    const fraction=Math.min(1,Math.max(0,(event.clientX-rect.left)/rect.width));
    setHover(points.length===1 ? 0 : Math.round(fraction*(points.length-1)));
  };

  return <div className="cumulative">
    <div className="cumulative-plot" onPointerMove={onMove} onPointerLeave={() => setHover(null)}
      role="img" aria-label={`Cumulative estimated savings reached ${money(points[points.length-1].cumulative)} on ${day(points[points.length-1].date)}`}>
      <span className="cumulative-ymax">{money(max)}</span>
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" aria-hidden="true">
        <line x1="0" x2={W} y1={H/2} y2={H/2} className="grid" vectorEffect="non-scaling-stroke" />
        <line x1="0" x2={W} y1={H-0.5} y2={H-0.5} className="baseline" vectorEffect="non-scaling-stroke" />
        {points.length>1 && <path d={area} className="area" />}
        {points.length>1 && <path d={line} className="line" vectorEffect="non-scaling-stroke" />}
        {hover!==null && <line x1={x(active)} x2={x(active)} y1="0" y2={H} className="crosshair" vectorEffect="non-scaling-stroke" />}
      </svg>
      <span className="cumulative-marker" style={{left,top:`${(y(a.cumulative)/H)*100}%`}} />
      <div className={`chart-tooltip ${x(active)>W*0.7 ? 'flip' : ''}`} style={{left}}>
        <strong>{day(a.date)}</strong>
        <span>Saved that day <b>{money(a.saved)}</b></span>
        <span>Total so far <b>{money(a.cumulative)}</b></span>
        <span>{a.requests} requests</span>
      </div>
    </div>
    <div className="cumulative-axis"><span>{day(points[0].date)}</span>{points.length>1 && <span>{day(points[points.length-1].date)}</span>}</div>
    <details className="chart-table">
      <summary>Show data table</summary>
      <table><thead><tr><th>Date</th><th>Requests</th><th>Saved that day</th><th>Cumulative</th></tr></thead>
        <tbody>{points.map((p) => <tr key={p.date}><td>{p.date}</td><td>{p.requests}</td><td>{money(p.saved)}</td><td>{money(p.cumulative)}</td></tr>)}</tbody></table>
    </details>
  </div>;
}

export function SavingsPanel({summary,daily}: {summary: SavingsSummary;daily: DailyPoint[]}) {
  return <Card className="savings-panel">
    <div className="savings-hero">
      <span className="savings-icon"><TrendingDown size={18} /></span>
      <span className="eyebrow">ESTIMATED SAVINGS</span>
      <div className="savings-number">{money(summary.total_savings_usd)}</div>
      <p><strong>{pct(summary.savings_percent)} cheaper</strong> than sending every request to <span className="mono">{summary.baseline_model}</span>.
        Spent {money(summary.actual_estimated_cost_usd)} instead of {money(summary.baseline_cost_usd)}.</p>
      <SavingsSplit summary={summary} />
      <p className="fine-print">Estimates from configured prices; not an invoice.</p>
    </div>
    <div className="savings-chart">
      <div className="savings-chart-head"><strong>Cumulative savings</strong><span>Running total by day</span></div>
      <CumulativeSavings daily={daily} />
    </div>
  </Card>;
}
