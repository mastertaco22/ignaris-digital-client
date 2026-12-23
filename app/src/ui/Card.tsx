import type { CSSProperties, MouseEventHandler, PointerEventHandler } from 'react';
import { card as lookup, img, icon, type CardDef } from '../api';

interface FaceProps {
  name?: string; def?: CardDef; small?: boolean; className?: string; style?: CSSProperties; title?: string; 'data-uid'?: number;
  onClick?: MouseEventHandler; onMouseEnter?: MouseEventHandler; onContextMenu?: MouseEventHandler; onPointerDown?: PointerEventHandler;
}

/** A card face: the card image from Card Studio (or its stand-in), or, for a card without an image yet, a frame drawn from its data. */
export function CardFace({ name, def, small = true, className = '', style, ...rest }: FaceProps) {
  const c = def || lookup(name);
  if (!c) return <div className={`card card-drawn ${className}`} style={style} {...rest}><div className="cd-top"><b>{name}</b></div></div>;
  const src = img(c, small);
  if (src) return <div className={`card t-${c.type} ${className}`} style={style} data-name={c.rulesName} {...rest}><img src={src} alt={c.name} draggable={false} loading="lazy" /></div>;
  return (
    <div className={`card card-drawn t-${c.type} ${className}`} style={style} data-name={c.rulesName} {...rest}>
      <div className="cd-top"><span className="hex ring"><span>{c.level ?? ''}</span></span><b>{c.name}</b><img src={icon(c.type)} alt="" /></div>
      <div className="cd-art" /><div className="cd-text">{c.effect || ''}</div>
      {c.hp != null && <div className="cd-stats"><span>HP {c.hp}</span><span>ATK {c.atk}</span></div>}
    </div>
  );
}

export function CardBack({ className = '', style, big = false }: { className?: string; style?: CSSProperties; big?: boolean }) {
  return <div className={`card card-back ${big ? 'big' : ''} ${className}`} style={style} />;
}

/** Sparr shards drifting upward (decoration). */
export function Shards({ n = 40 }: { n?: number }) {
  return (
    <div className="shards">
      {Array.from({ length: n }, (_, k) => {
        const r = (x: number) => ((Math.sin(k * 999 + x * 77) + 1) / 2);
        return <i key={k} style={{ left: `${r(1) * 100}%`, top: `${40 + r(2) * 60}%`, ['--d' as string]: `${7 + r(3) * 9}s`, ['--delay' as string]: `${-r(4) * 12}s`, ['--dx' as string]: `${(r(5) - .5) * 120}px` }} />;
      })}
    </div>
  );
}
